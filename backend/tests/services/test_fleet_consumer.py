"""The fleet consumer: the Environment rows kept current from the fleet stream
(design 2 §13.1; F73.1), the stream down the controller unreachable (§13.4),
and the usage readings recorded from it (design 4 §6; DB 274). Each test runs it as the supervisor does, on a database of its own,
against the fake controller."""

import threading
from collections.abc import Callable, Generator
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from flask import Flask
from sqlalchemy import select
from werkzeug.wrappers import Request, Response

from app.database import scoped_session
from app.models import Environment, UsageReading, WindowShare
from app.models.reference import UsageWindow
from app.services.container import ServiceContainer
from app.services.controller_client import ControllerClient
from app.services.controller_shapes import (
    ControllerEnvironment,
    HeadlessCreateRequest,
    ReportedSession,
    SessionView,
)
from app.services.fleet_consumer import (
    FLEET_JOB,
    FLEET_STREAM_CONNECTED,
    GONE,
    FleetConsumer,
    FleetListener,
)
from app.services.usage_service import READING_AGE
from app.utils.lifecycle_coordinator import LifecycleCoordinator
from tests.support.fake_controller import ServedFakeController, client_of
from tests.support.supervisor import (
    LogWaiter,
    Supervise,
    listening,
    metric_value,
    wait_until,
)

CONSUMER_LOGGER = "app.services.fleet_consumer"
SUPERVISOR_LOGGER = "app.services.supervisor"
USAGE_LOGGER = "app.services.usage_service"

TAKEN_AT = datetime(2026, 10, 8, 23, 40, tzinfo=UTC)
WEEK_RESETS_AT = datetime(2026, 10, 9, 7, tzinfo=UTC)


@pytest.fixture
def fleet_log() -> Generator[LogWaiter]:
    with listening(CONSUMER_LOGGER, SUPERVISOR_LOGGER, USAGE_LOGGER) as waiter:
        yield waiter


type Consume = Callable[..., tuple[FleetConsumer, LifecycleCoordinator]]


@pytest.fixture
def consume(committed_app: Flask, supervise: Supervise) -> Consume:
    """Starts a fleet consumer on ``committed_app`` as STARTUP does, and waits
    until it has applied its first list."""

    def start(
        *,
        backoff: tuple[float, float] = (0.05, 0.2),
        listeners: tuple[FleetListener, ...] = (),
    ) -> tuple[FleetConsumer, LifecycleCoordinator]:
        supervisor, coordinator = supervise(committed_app.container, backoff=backoff)
        consumer = FleetConsumer(
            container=committed_app.container,
            supervisor=supervisor,
            controller_outage=committed_app.container.controller_outage(),
        )
        for listener in listeners:
            consumer.subscribe(listener)
        coordinator.fire_startup()
        wait_until(_connected, "connected")
        return consumer, coordinator

    return start


def _connected() -> bool:
    return metric_value(FLEET_STREAM_CONNECTED) == 1


def _add(container: ServiceContainer, *rows: Environment) -> None:
    with scoped_session(container) as db:
        db.add_all(rows)


def _columns(container: ServiceContainer, env_id: str) -> dict[str, Any] | None:
    """The environment's row as committed; None with no row."""
    with scoped_session(container) as db:
        row = db.scalars(select(Environment).where(Environment.id == env_id)).first()
        if row is None:
            return None
        return {
            "name": row.name,
            "repo": row.repo,
            "last_state": row.last_state,
            "last_seen_at": row.last_seen_at,
            "exempt": row.exempt,
            "server_started_at": row.server_started_at,
            "started_pod_at": row.started_pod_at,
            "stop_due_at": row.stop_due_at,
        }


def _column(container: ServiceContainer, env_id: str, column: str) -> Any:
    columns = _columns(container, env_id)
    assert columns is not None
    return columns[column]


class _Heard:
    """A listener that keeps what it hears: the ids, the status a frame
    gave, and the thread it heard it in."""

    def __init__(self) -> None:
        self.heard: list[tuple[Any, ...]] = []

    def listed(self, environments: list[ControllerEnvironment]) -> None:
        ids = [environment.env_id for environment in environments]
        self.heard.append(("listed", ids, threading.current_thread().name))

    def changed(self, env_id: str, environment: ControllerEnvironment | None) -> None:
        status = None if environment is None else environment.status
        self.heard.append(("changed", env_id, status, threading.current_thread().name))


class TestFleetConsumer:
    def test_each_connect_subscribes_then_lists_and_applies_the_list(
        self,
        committed_app: Flask,
        committed_controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        consume: Consume,
        fleet_log: LogWaiter,
    ) -> None:
        container = committed_app.container
        fake_controller.add_environment(
            "env-a", name="Alpha", status="running", exempt=True
        )
        fake_controller.add_environment("env-c", status="running")
        _add(
            container,
            Environment(id="env-a", name="Old name", exempt=False),
            Environment(id="env-b", name="Bravo", exempt=False, last_state="running"),
        )
        before = datetime.now(UTC)

        consume()

        assert fake_controller.calls[:2] == ["GET /stream", "GET /environments"]
        a = _columns(container, "env-a")
        assert a is not None
        assert (a["name"], a["last_state"], a["exempt"]) == ("Alpha", "running", True)
        assert a["last_seen_at"] >= before
        # A row the list does not name is gone; a listed one Pilot has no row
        # for gets none.
        assert _column(container, "env-b", "last_state") == GONE
        assert _columns(container, "env-c") is None
        assert fleet_log.matching(r"Fleet stream connected.*") == [
            "Fleet stream connected; 2 environments listed"
        ]

    def test_an_environment_the_list_cannot_describe_keeps_its_row(
        self,
        committed_app: Flask,
        committed_controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        consume: Consume,
    ) -> None:
        container = committed_app.container
        fake_controller.add_environment("env-a", status="running")
        fake_controller.unprojectable("env-a")
        _add(
            container,
            Environment(id="env-a", name="Alpha", exempt=False, last_state="running"),
        )

        consume()

        assert _column(container, "env-a", "last_state") == "running"

    def test_one_listed_in_a_status_pilot_does_not_know_keeps_its_words(
        self,
        committed_app: Flask,
        committed_controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        consume: Consume,
        fleet_log: LogWaiter,
    ) -> None:
        container = committed_app.container
        fake_controller.add_environment("env-a", status="running")
        fake_controller.serve_status("env-a", "hibernating")
        _add(
            container,
            Environment(id="env-a", name="Alpha", exempt=False, last_state="stopped"),
        )

        consumer, _ = consume()

        assert _column(container, "env-a", "last_state") == "hibernating"
        assert consumer.environment("env-a") is None
        assert fleet_log.matching(r"Environment env-a .*") == [
            "Environment env-a is in a status Pilot does not know: hibernating"
        ]
        wait_until(lambda: not container.controller_outage().holds, "the outage off")

    def test_a_status_pilot_does_not_know_leaves_the_stream_up(
        self,
        committed_app: Flask,
        committed_controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        consume: Consume,
        fleet_log: LogWaiter,
    ) -> None:
        container = committed_app.container
        fake_controller.add_environment("env-a", status="running")
        _add(container, Environment(id="env-a", name="Alpha", exempt=False))
        consumer, _ = consume()
        assert consumer.environment("env-a") is not None

        fake_controller.serve_status("env-a", "hibernating")

        wait_until(
            lambda: _column(container, "env-a", "last_state") == "hibernating",
            "the controller's word",
        )
        assert consumer.environment("env-a") is None
        fake_controller.serve_status("env-a", None)
        wait_until(
            lambda: _column(container, "env-a", "last_state") == "running",
            "a status Pilot knows again",
        )
        known = consumer.environment("env-a")
        assert known is not None and known.status == "running"
        assert fleet_log.matching(r"Environment env-a .*") == [
            "Environment env-a is in a status Pilot does not know: hibernating"
        ]
        assert fleet_log.matching(r"Loop fleet raised.*") == []
        assert len(fleet_log.matching(r"Fleet stream connected.*")) == 1
        assert not container.controller_outage().holds

    def test_a_session_pilot_does_not_know_leaves_the_stream_up(
        self,
        committed_app: Flask,
        committed_controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        consume: Consume,
        fleet_log: LogWaiter,
    ) -> None:
        fake_controller.add_environment("env-a", status="running")
        consumer, _ = consume()
        created = committed_controller_client.create_headless_session(
            "env-a", HeadlessCreateRequest(cwd="/work/Example")
        )
        wait_until(lambda: bool(consumer.sessions("env-a")), "the new session set")

        fake_controller.serve_session(
            "env-a", created.name, state="parked", mode="scheduled"
        )

        def view() -> ReportedSession:
            [view] = consumer.sessions("env-a") or ()
            return view

        wait_until(lambda: view().state == "parked", "the controller's words")
        assert not isinstance(view(), SessionView)
        assert (view().name, view().mode, view().working) == (
            created.name,
            "scheduled",
            False,
        )
        assert fleet_log.matching(r"Session .* does not know.*") == [
            f"Session {created.name} of environment env-a is in a state or a mode "
            "Pilot does not know: parked, scheduled"
        ]
        assert fleet_log.matching(r"Loop fleet raised.*") == []
        assert not committed_app.container.controller_outage().holds

    def test_a_state_frame_updates_the_row(
        self,
        committed_app: Flask,
        committed_controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        consume: Consume,
    ) -> None:
        container = committed_app.container
        fake_controller.add_environment("env-a", name="Alpha", status="running")
        _add(container, Environment(id="env-a", name="Alpha", exempt=False))
        consume()
        listed_at = _column(container, "env-a", "last_seen_at")

        fake_controller.set_status("env-a", "stopped")

        wait_until(
            lambda: _column(container, "env-a", "last_state") == "stopped",
            "stopped",
        )
        assert _column(container, "env-a", "last_seen_at") > listed_at

    def test_a_report_fills_the_repository_of_a_row_that_has_none(
        self,
        committed_app: Flask,
        committed_controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        consume: Consume,
    ) -> None:
        """Every environment's repository is kept as KubeCoder reports it, its
        own and never an extra its `config.yaml` lists, on a row written
        before Pilot kept one (DB 644; decision 95)."""
        container = committed_app.container
        fake_controller.add_environment(
            "env-a",
            name="Downloads-2",
            repo="example/Downloads",
            status="running",
            extras=[
                {
                    "url": "https://example.test/example/DownloadsSpecs.git",
                    "dir": "/work/DownloadsSpecs",
                    "shared": False,
                }
            ],
        )
        _add(container, Environment(id="env-a", name="Downloads-2", exempt=False))

        consume()

        assert _column(container, "env-a", "repo") == "example/Downloads"

    def test_a_gone_environment_keeps_its_repository(
        self,
        committed_app: Flask,
        committed_controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        consume: Consume,
    ) -> None:
        """F182.7: a chat names a gone environment by its last name and its
        repository."""
        container = committed_app.container
        fake_controller.add_environment(
            "env-a", name="Downloads-2", repo="example/Downloads", status="running"
        )
        _add(container, Environment(id="env-a", name="Downloads-2", exempt=False))
        consume()

        fake_controller.remove_environment("env-a")

        wait_until(lambda: _column(container, "env-a", "last_state") == GONE, GONE)
        columns = _columns(container, "env-a")
        assert columns is not None
        assert (columns["name"], columns["repo"]) == (
            "Downloads-2",
            "example/Downloads",
        )

    @pytest.mark.parametrize("report", ["stopped", "gone"])
    def test_a_report_leaves_the_claim_as_it_is(
        self,
        committed_app: Flask,
        committed_controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        consume: Consume,
        report: str,
    ) -> None:
        # D12: the claim ends at the tick's or a start's check of the pod, and
        # the consumer writes none of the starter's columns.
        container = committed_app.container
        fake_controller.add_environment("env-a", status="running")
        claim = {
            "server_started_at": datetime.now(UTC) - timedelta(hours=1),
            "started_pod_at": fake_controller.environment("env-a").pod_started_at,
            "stop_due_at": datetime.now(UTC) + timedelta(minutes=5),
        }
        _add(container, Environment(id="env-a", name="Alpha", exempt=False, **claim))
        consume()

        if report == "stopped":
            fake_controller.set_status("env-a", "stopped")
        else:
            fake_controller.remove_environment("env-a")

        wait_until(lambda: _column(container, "env-a", "last_state") == report, report)
        columns = _columns(container, "env-a")
        assert columns is not None
        assert {column: columns[column] for column in claim} == claim

    def test_a_report_of_the_exemption_clears_no_deadline(
        self,
        committed_app: Flask,
        committed_controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        consume: Consume,
    ) -> None:
        container = committed_app.container
        fake_controller.add_environment("env-a", status="running")
        started = datetime.now(UTC) - timedelta(hours=1)
        due = datetime.now(UTC) + timedelta(minutes=5)
        _add(
            container,
            Environment(
                id="env-a",
                name="Alpha",
                exempt=False,
                server_started_at=started,
                stop_due_at=due,
            ),
        )
        consume()

        fake_controller.set_exempt("env-a", True)

        wait_until(lambda: _column(container, "env-a", "exempt"), "exempt")
        assert _column(container, "env-a", "stop_due_at") == due
        assert _column(container, "env-a", "server_started_at") == started

    def test_a_gone_frame_marks_the_row_gone(
        self,
        committed_app: Flask,
        committed_controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        consume: Consume,
    ) -> None:
        container = committed_app.container
        fake_controller.add_environment("env-a", status="running")
        _add(container, Environment(id="env-a", name="Alpha", exempt=False))
        consumer, _ = consume()
        wait_until(lambda: consumer.sessions("env-a") == (), "seeded")

        fake_controller.remove_environment("env-a")

        wait_until(lambda: _column(container, "env-a", "last_state") == GONE, "gone")
        assert consumer.sessions("env-a") is None

    def test_its_listeners_hear_each_list_and_each_environments_frame(
        self,
        committed_app: Flask,
        committed_controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        consume: Consume,
    ) -> None:
        """Each in the loop's thread, once applied: a status Pilot does not
        know and a departure heard as no environment."""
        container = committed_app.container
        fake_controller.add_environment("env-a", status="running")
        fake_controller.add_environment("env-b")
        fake_controller.add_environment("env-c")
        fake_controller.serve_status("env-c", "hibernating")
        _add(container, Environment(id="env-b", name="Beta", exempt=False))
        first, second = _Heard(), _Heard()
        consume(listeners=(first, second))

        fake_controller.set_status("env-b", "starting")
        fake_controller.serve_status("env-a", "hibernating")
        fake_controller.remove_environment("env-b")

        wait_until(lambda: len(second.heard) == 4, "the list and three frames")
        loop = f"job-{FLEET_JOB}"
        assert (
            first.heard
            == second.heard
            == [
                ("listed", ["env-a", "env-b"], loop),
                ("changed", "env-b", "starting", loop),
                ("changed", "env-a", None, loop),
                ("changed", "env-b", None, loop),
            ]
        )
        assert _column(container, "env-b", "last_state") == GONE

    def test_it_keeps_each_environments_latest_session_set(
        self,
        committed_app: Flask,
        committed_controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        consume: Consume,
    ) -> None:
        fake_controller.add_environment("env-a", status="running")
        consumer, _ = consume()
        wait_until(lambda: consumer.sessions("env-a") == (), "seeded")
        assert consumer.sessions("env-x") is None

        created = committed_controller_client.create_headless_session(
            "env-a", HeadlessCreateRequest(cwd="/work/Example")
        )

        wait_until(lambda: bool(consumer.sessions("env-a")), "the new session set")
        [view] = consumer.sessions("env-a") or ()
        assert (view.name, view.mode, view.working) == (created.name, "headless", False)

    def test_it_keeps_each_environments_latest_state(
        self,
        committed_app: Flask,
        committed_controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        consume: Consume,
    ) -> None:
        fake_controller.add_environment("env-a", status="running")
        consumer, _ = consume()
        listed = consumer.environment("env-a")
        assert listed is not None and listed.status == "running"
        assert listed.pod is not None and listed.pod.restart_count == 0
        assert consumer.environment("env-x") is None

        fake_controller.restart("env-a")

        def restarts() -> int | None:
            environment = consumer.environment("env-a")
            if environment is None or environment.pod is None:
                return None
            return environment.pod.restart_count

        wait_until(lambda: restarts() == 1, "the restart's state frame")

        fake_controller.remove_environment("env-a")

        wait_until(lambda: consumer.environment("env-a") is None, "gone")

    def test_it_holds_each_environments_editor_as_last_read(
        self,
        committed_app: Flask,
        committed_controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        consume: Consume,
    ) -> None:
        """From the connect's list, then from the frames (F193.2)."""
        fake_controller.add_environment("env-a", status="running")
        fake_controller.set_editor("env-a", "starting")
        consumer, _ = consume()

        def editor() -> tuple[str, str | None, str, str | None] | None:
            environment = consumer.environment("env-a")
            if environment is None:
                return None
            read = environment.editor
            return (read.state, read.address, read.base_path, read.opens)

        assert editor() == ("starting", None, "/code/env-a", None)

        fake_controller.set_editor("env-a", address="10.42.3.17:44558")

        up = ("running", "10.42.3.17:44558", "/code/env-a", "/work/Example")
        wait_until(lambda: editor() == up, "the editor running")

        fake_controller.set_status("env-a", "stopped")

        down = ("none", None, "/code/env-a", None)
        wait_until(lambda: editor() == down, "the editor down")

    def test_an_editor_state_pilot_does_not_know_leaves_the_stream_up(
        self,
        committed_app: Flask,
        committed_controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        consume: Consume,
        fleet_log: LogWaiter,
    ) -> None:
        """In a frame and in the next connect's list, the environment held as
        any other."""
        container = committed_app.container
        fake_controller.add_environment("env-a", status="running")
        _add(container, Environment(id="env-a", name="Alpha", exempt=False))
        consumer, _ = consume()

        def state() -> str | None:
            environment = consumer.environment("env-a")
            return None if environment is None else environment.editor.state

        fake_controller.set_editor("env-a", "updating")

        wait_until(lambda: state() == "updating", "the frame")
        assert fleet_log.matching(r"Loop fleet raised.*") == []

        fake_controller.drop_streams()

        fleet_log.wait_for(r"Fleet stream connected; 1 environments listed", 2)
        wait_until(lambda: state() == "updating", "the list")
        assert _column(container, "env-a", "last_state") == "running"
        wait_until(lambda: not container.controller_outage().holds, "the outage off")

    def test_the_list_is_applied_before_the_frames_that_came_meanwhile(
        self, committed_app: Flask, consume: Consume
    ) -> None:
        container = committed_app.container
        fake = _ListHook()
        try:
            client_of(container, fake)
            fake.add_environment("env-a", status="running")
            _add(container, Environment(id="env-a", name="Alpha", exempt=False))
            # The environment departs after the list has read it, before the
            # list reaches the consumer: its `gone` frame waits on the stream.
            fake.during_list = lambda: fake.remove_environment("env-a")

            consume()

            wait_until(
                lambda: _column(container, "env-a", "last_state") == GONE, "gone"
            )
        finally:
            fake.close()

    def test_a_dropped_stream_reconnects_and_lists_again(
        self,
        committed_app: Flask,
        committed_controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        consume: Consume,
        fleet_log: LogWaiter,
    ) -> None:
        container = committed_app.container
        fake_controller.add_environment("env-a", status="running")
        _add(container, Environment(id="env-a", name="Alpha", exempt=False))
        consume(backoff=(0.5, 1.0))

        fake_controller.drop_streams()
        # Lost with the stream: only the reconnect's list brings it.
        fake_controller.set_status("env-a", "stopped")

        fleet_log.wait_for(r"Loop fleet raised; restarting in 0.5 s")
        fleet_log.wait_for(r"Fleet stream connected; 1 environments listed", count=2)
        assert _column(container, "env-a", "last_state") == "stopped"
        assert fake_controller.calls.count("GET /environments") == 2
        # The log line comes before the stream's `fleet_stream_up()`.
        wait_until(
            lambda: not container.controller_outage().holds,
            "the outage off at the reconnect",
        )

    @pytest.mark.parametrize("answer", ["none", "ingress"])
    def test_the_stream_down_holds_the_outage_on_until_it_reconnects(
        self,
        committed_app: Flask,
        committed_controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        consume: Consume,
        fleet_log: LogWaiter,
        answer: str,
    ) -> None:
        outage = committed_app.container.controller_outage()
        consume(backoff=(0.1, 0.2))
        assert not outage.holds

        fake_controller.outage(answer=answer)

        fleet_log.wait_for(r"Loop fleet raised; restarting in .*", count=2)
        assert outage.holds
        # The probe's answer turns nothing off while the stream is down.
        outage.probe_answered()
        assert outage.holds
        fake_controller.outage(on=False)
        wait_until(lambda: not outage.holds, "the outage off at the reconnect")
        assert _connected()

    def test_a_stream_that_cannot_open_turns_the_outage_on(
        self,
        committed_app: Flask,
        committed_controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        supervise: Supervise,
        fleet_log: LogWaiter,
    ) -> None:
        container = committed_app.container
        outage = container.controller_outage()
        fake_controller.outage()
        supervisor, coordinator = supervise(container, backoff=(0.1, 0.2))
        FleetConsumer(
            container=container, supervisor=supervisor, controller_outage=outage
        )

        coordinator.fire_startup()

        wait_until(lambda: outage.holds, "the outage on")
        fake_controller.outage(on=False)
        wait_until(_connected, "connected")
        wait_until(lambda: not outage.holds, "the outage off at the connect")

    def test_shutdown_ends_it_and_says_it_is_disconnected(
        self,
        committed_app: Flask,
        committed_controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        consume: Consume,
        fleet_log: LogWaiter,
    ) -> None:
        fake_controller.add_environment("env-a", status="running")
        consumer, coordinator = consume()
        wait_until(lambda: consumer.sessions("env-a") == (), "seeded")

        coordinator.shutdown()

        fleet_log.wait_for(r"Loop fleet ended")
        assert not fleet_log.matching(r"Loop fleet raised.*")
        assert metric_value(FLEET_STREAM_CONNECTED) == 0
        assert not committed_app.container.controller_outage().holds
        assert consumer.sessions("env-a") is None
        assert consumer.environment("env-a") is None

    def test_without_a_controller_it_does_not_connect(
        self,
        committed_app: Flask,
        fake_controller: ServedFakeController,
        supervise: Supervise,
        fleet_log: LogWaiter,
    ) -> None:
        supervisor, coordinator = supervise(
            committed_app.container, controller_configured=False
        )
        FleetConsumer(
            container=committed_app.container,
            supervisor=supervisor,
            controller_outage=committed_app.container.controller_outage(),
        )

        coordinator.fire_startup()

        assert fleet_log.matching(r"No controller configured.*") == [
            "No controller configured (CONTROLLER_URL unset): the jobs and timers "
            "that need one do not start (fleet)"
        ]
        coordinator.shutdown()
        assert fake_controller.calls == []
        assert metric_value(FLEET_STREAM_CONNECTED) == 0


type Recorded = tuple[datetime | None, bool, dict[UsageWindow, float]]


def _readings(container: ServiceContainer) -> list[Recorded]:
    """The Usage Readings recorded, oldest first: when taken, whether stale,
    and each window's share."""
    with scoped_session(container) as db:
        readings = db.scalars(select(UsageReading).order_by(UsageReading.id)).all()
        shares = db.scalars(select(WindowShare)).all()
        return [
            (
                reading.taken_at,
                reading.stale,
                {s.window_code: s.share for s in shares if s.reading_id == reading.id},
            )
            for reading in readings
        ]


def _answers(container: ServiceContainer) -> list[dict[str, Any] | None]:
    """The answer of each Usage Reading recorded, oldest first."""
    with scoped_session(container) as db:
        return list(db.scalars(select(UsageReading.answer).order_by(UsageReading.id)))


def _recorded(container: ServiceContainer, count: int) -> list[Recorded]:
    """Wait until `count` readings are recorded; the readings."""
    wait_until(lambda: len(_readings(container)) >= count, f"{count} recorded")
    return _readings(container)


class TestUsageReadings:
    def test_the_connects_seed_is_recorded_and_the_route_is_not_read(
        self,
        committed_app: Flask,
        committed_controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        consume: Consume,
    ) -> None:
        fake_controller.usage(five_hour=0.08, seven_day=0.77, taken_at=TAKEN_AT)

        consume()

        assert _recorded(committed_app.container, 1) == [
            (
                TAKEN_AT,
                False,
                {UsageWindow.FIVE_HOUR: 0.08, UsageWindow.SEVEN_DAY: 0.77},
            )
        ]
        assert "GET /usage" not in fake_controller.calls
        assert metric_value(READING_AGE) == 0

    def test_every_poll_is_recorded_and_its_age_read(
        self,
        committed_app: Flask,
        committed_controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        consume: Consume,
    ) -> None:
        container = committed_app.container
        consume()
        week = UsageWindow.SEVEN_DAY

        fake_controller.usage(seven_day=0.9, taken_at=TAKEN_AT)
        _recorded(container, 1)
        fake_controller.usage(seven_day=0.9, taken_at=TAKEN_AT + timedelta(minutes=10))
        _recorded(container, 2)
        fake_controller.usage_stale("token-expired")
        _recorded(container, 3)
        stale_age = metric_value(READING_AGE)
        fake_controller.usage(seven_day=0.85, taken_at=TAKEN_AT + timedelta(minutes=20))

        assert _recorded(container, 4) == [
            (TAKEN_AT, False, {week: 0.9}),
            (TAKEN_AT + timedelta(minutes=10), False, {week: 0.9}),
            (TAKEN_AT + timedelta(minutes=10), True, {week: 0.9}),
            (TAKEN_AT + timedelta(minutes=20), False, {week: 0.85}),
        ]
        assert (
            stale_age
            >= (datetime.now(UTC) - (TAKEN_AT + timedelta(minutes=10))).total_seconds()
            - 60
        )
        wait_until(lambda: metric_value(READING_AGE) == 0, "fresh again")

    def test_a_restarted_controllers_seed_leaves_the_latest_as_it_is(
        self,
        committed_app: Flask,
        committed_controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        consume: Consume,
        fleet_log: LogWaiter,
    ) -> None:
        container = committed_app.container
        week = UsageWindow.SEVEN_DAY
        fake_controller.usage(seven_day=0.9, taken_at=TAKEN_AT)
        consume(backoff=(0.1, 0.2))
        _recorded(container, 1)

        fake_controller.controller_restarted()

        fleet_log.wait_for(r"Fleet stream connected.*", count=2)
        fleet_log.wait_for(
            r"Usage reading without figures or an answer \(no-reading-yet\): "
            r"the latest recorded stands"
        )
        # An answer it cannot read is kept, and leaves the figures' age alone.
        fake_controller.usage_unreadable({"error": "Heron is resting"})
        _recorded(container, 2)
        assert metric_value(READING_AGE) == 0
        fake_controller.usage(seven_day=0.9, taken_at=TAKEN_AT + timedelta(hours=1))

        assert _recorded(container, 3) == [
            (TAKEN_AT, False, {week: 0.9}),
            (None, True, {}),
            (TAKEN_AT + timedelta(hours=1), False, {week: 0.9}),
        ]
        assert _answers(container) == [None, {"error": "Heron is resting"}, None]

    def test_an_answer_jsonb_refuses_is_kept_once_and_the_stream_stays_up(
        self,
        committed_app: Flask,
        committed_controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        consume: Consume,
        fleet_log: LogWaiter,
    ) -> None:
        container = committed_app.container
        consume()

        for polls in range(3):
            fake_controller.usage_unreadable({"li\x00mits": "He\x00ron"})
            _recorded(container, 1)
            fleet_log.wait_for(
                r"Usage reading before any figures, with an answer: "
                r"unchanged since the latest recorded",
                count=polls,
            )

        assert _answers(container) == [{"li\ufffdmits": "He\ufffdron"}]
        assert fleet_log.matching(r"Loop fleet raised.*") == []
        assert len(fleet_log.matching(r"Fleet stream connected.*")) == 1

    def test_a_reconnects_seed_is_compared_with_the_last_recorded(
        self,
        committed_app: Flask,
        committed_controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        consume: Consume,
        fleet_log: LogWaiter,
    ) -> None:
        container = committed_app.container
        week = UsageWindow.SEVEN_DAY
        fake_controller.usage(seven_day=0.5, taken_at=TAKEN_AT)
        consume(backoff=(0.5, 1.0))
        _recorded(container, 1)

        # Changed while the stream is down: the reconnect's seed brings it.
        fake_controller.drop_streams()
        fake_controller.usage(seven_day=0.6, taken_at=TAKEN_AT + timedelta(minutes=10))
        missed = _recorded(container, 2)
        # Unchanged since: the next reconnect's seed records nothing.
        fake_controller.drop_streams()
        fleet_log.wait_for(r"Usage reading taken at .*: unchanged since .*")
        fake_controller.usage(seven_day=0.7, taken_at=TAKEN_AT + timedelta(minutes=20))

        assert missed[1] == (TAKEN_AT + timedelta(minutes=10), False, {week: 0.6})
        assert [shares[week] for _, _, shares in _recorded(container, 3)] == [
            0.5,
            0.6,
            0.7,
        ]

    @pytest.mark.parametrize(
        ("seeded_at", "recorded_shares"),
        [
            (TAKEN_AT, [0.5, 0.6]),
            (TAKEN_AT + timedelta(minutes=10), [0.5, 0.5, 0.6]),
        ],
        ids=["the-last-recorded", "a-poll-missed"],
    )
    def test_after_a_restart_the_seed_is_compared_with_the_last_recorded(
        self,
        committed_app: Flask,
        committed_controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        consume: Consume,
        fleet_log: LogWaiter,
        seeded_at: datetime,
        recorded_shares: list[float],
    ) -> None:
        # The process before this one recorded the poll taken at TAKEN_AT.
        container = committed_app.container
        with scoped_session(container) as db:
            reading = UsageReading(taken_at=TAKEN_AT, received_at=TAKEN_AT, stale=False)
            db.add(reading)
            db.flush()
            db.add(
                WindowShare(
                    reading_id=reading.id,
                    window_code=UsageWindow.SEVEN_DAY,
                    share=0.5,
                    resets_at=WEEK_RESETS_AT,
                )
            )
        fake_controller.usage(
            seven_day=0.5,
            seven_day_resets_at=WEEK_RESETS_AT,
            taken_at=seeded_at,
        )

        consume()
        fleet_log.wait_for(r"Usage reading (\d+ recorded|taken at .*: unchanged).*")
        fake_controller.usage(seven_day=0.6, taken_at=TAKEN_AT + timedelta(hours=2))

        recorded = _recorded(container, len(recorded_shares))
        assert [shares[UsageWindow.SEVEN_DAY] for _, _, shares in recorded] == (
            recorded_shares
        )

    def test_a_reading_pilot_reads_in_part_leaves_the_stream_up(
        self,
        committed_app: Flask,
        committed_controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        consume: Consume,
        fleet_log: LogWaiter,
    ) -> None:
        container = committed_app.container
        week = UsageWindow.SEVEN_DAY
        fake_controller.usage(
            seven_day=0.5, other_windows={"seven_day_opus": 0.3}, taken_at=TAKEN_AT
        )
        consume()
        _recorded(container, 1)

        fake_controller.usage_stale("quota-endpoint-moved")
        recorded = _recorded(container, 2)
        fake_controller.usage(
            other_windows={"seven_day_opus": 0.4},
            taken_at=TAKEN_AT + timedelta(minutes=20),
        )
        fleet_log.wait_for(r"Usage reading without figures or an answer \(None\): .*")

        assert recorded == [
            (TAKEN_AT, False, {week: 0.5}),
            (TAKEN_AT, True, {week: 0.5}),
        ]
        assert _readings(container) == recorded
        assert len(fleet_log.matching(r".*; stale \(quota-endpoint-moved\)")) == 1
        assert fleet_log.matching(r"Loop fleet raised.*") == []
        assert len(fleet_log.matching(r"Fleet stream connected.*")) == 1
        assert not container.controller_outage().holds


class _ListHook(ServedFakeController):
    """The fake, running `during_list` once after it has read the list it
    answers."""

    def __init__(self) -> None:
        super().__init__(keepalive_seconds=0.2)
        self.during_list: Callable[[], None] | None = None

    def _list_environments(self, request: Request) -> Response:
        response = super()._list_environments(request)
        hook, self.during_list = self.during_list, None
        if hook is not None:
            hook()
        return response
