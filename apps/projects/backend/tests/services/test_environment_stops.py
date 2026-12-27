"""An environment stopped or gone under a Session between its turns, as the
fleet stream reports it (design 7 decision 2; DB 675; F183.9): a chat's open
run closes at the report, its close's record naming its environment stopped;
a turn in flight is the relay's; a restart, a running environment and a
project's Session are reached by nothing."""

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy.orm import Session as DbSession

from app import models
from app.models import Environment, StandaloneChat, StandaloneChatRun
from app.models.reference import RecordKind, SessionState
from app.services.chat_close_service import CLOSED
from app.services.container import ServiceContainer
from app.services.controller_client import ControllerClient
from app.services.controller_shapes import EnvironmentStatus
from app.services.environment_service import GONE
from app.services.environment_stops import STOPS_JOB, EnvironmentStops
from app.services.fleet_consumer import FleetConsumer
from app.services.session_record_service import read_records
from app.services.session_use import SessionUse
from app.services.supervisor import LoopHandle
from app.utils.after_commit import clear_after_commit_callbacks
from tests.support.environments import ENV, agent_session, chat_run
from tests.support.fake_controller import ServedFakeController
from tests.support.supervisor import Supervise
from tests.support.turns import turn_in_flight

OTHER = "env-b"


@pytest.fixture(autouse=True)
def _no_callbacks() -> None:
    clear_after_commit_callbacks()


@pytest.fixture
def started(
    container: ServiceContainer, supervise: Supervise, monkeypatch: pytest.MonkeyPatch
) -> tuple[EnvironmentStops, list[str | None]]:
    """The listener on a supervisor of its own, and the keys of the loops a
    report starts, in order."""
    supervisor, _ = supervise(container)
    fleet = FleetConsumer(
        container=container,
        supervisor=supervisor,
        controller_outage=container.controller_outage(),
    )
    stops = EnvironmentStops(
        container=container, supervisor=supervisor, fleet_consumer=fleet
    )
    keys: list[str | None] = []

    def start_loop(job: str, run: Any, key: str | None = None, **_: Any) -> bool:
        assert job == STOPS_JOB
        keys.append(key)
        return True

    monkeypatch.setattr(supervisor, "start_loop", start_loop)
    return stops, keys


@pytest.fixture
def stops(started: tuple[EnvironmentStops, list[str | None]]) -> EnvironmentStops:
    return started[0]


def _reads(db: DbSession, env_id: str, state: str) -> None:
    """The environment's row as the fleet consumer writes a report of it
    `state` before it tells its listeners."""
    db.get_one(Environment, env_id).last_state = state
    db.flush()


def _run(stops: EnvironmentStops, env_id: str | None = ENV) -> None:
    stops.run(env_id, LoopHandle(f"{STOPS_JOB}:{env_id}"))


def _closed_at(db: DbSession, run: models.Session) -> datetime | None:
    return db.get_one(StandaloneChatRun, run.id, populate_existing=True).closed_at


def _server(db: DbSession, run: models.Session) -> list[object]:
    return [
        stored.record.payload
        for stored in read_records(db, run.id, kind=RecordKind.SERVER, limit=50)
    ]


class TestTheReport:
    """A frame of an environment stopped or gone runs its loop; a list runs
    the loop over every environment."""

    @pytest.mark.parametrize("status", ["stopping", "stopped", "deleting"])
    def test_a_stop_starts_its_environments_loop(
        self,
        started: tuple[EnvironmentStops, list[str | None]],
        fake_controller: ServedFakeController,
        controller_client: ControllerClient,
        status: EnvironmentStatus,
    ) -> None:
        stops, keys = started
        fake_controller.add_environment(ENV, status=status)

        stops.changed(ENV, controller_client.get_environment(ENV))

        assert keys == [ENV]

    def test_a_departure_starts_its_environments_loop(
        self, started: tuple[EnvironmentStops, list[str | None]]
    ) -> None:
        stops, keys = started

        stops.changed(ENV, None)

        assert keys == [ENV]

    @pytest.mark.parametrize("status", ["provisioning", "starting", "running", "error"])
    def test_a_restart_or_a_running_one_starts_none(
        self,
        started: tuple[EnvironmentStops, list[str | None]],
        fake_controller: ServedFakeController,
        controller_client: ControllerClient,
        status: EnvironmentStatus,
    ) -> None:
        stops, keys = started
        fake_controller.add_environment(ENV, status=status)

        stops.changed(ENV, controller_client.get_environment(ENV))

        assert keys == []

    def test_a_list_starts_the_loop_over_every_environment(
        self, started: tuple[EnvironmentStops, list[str | None]]
    ) -> None:
        stops, keys = started

        stops.listed([])

        assert keys == [None]


class TestTheRun:
    """Each Session between its turns there its use has the report reach is
    handed to its use: a chat's open run closes then (DB 675)."""

    @pytest.mark.parametrize(
        "state", ["stopping", "stopped", "deleting", GONE], ids=str
    )
    @pytest.mark.parametrize(
        "at_rest", [SessionState.IDLE, SessionState.STOPPED, SessionState.FAILED]
    )
    def test_a_chats_open_run_between_its_turns_closes_at_the_report(
        self,
        session: DbSession,
        stops: EnvironmentStops,
        state: str,
        at_rest: SessionState,
    ) -> None:
        run = chat_run(session, at_rest)
        _reads(session, ENV, state)
        before = datetime.now(UTC)

        _run(stops)

        closed_at = _closed_at(session, run)
        assert closed_at is not None and closed_at >= before - timedelta(seconds=1)
        assert _server(session, run) == [
            {"type": CLOSED, "cause": "environment_stopped"}
        ]
        chat = session.get_one(
            StandaloneChat,
            session.get_one(StandaloneChatRun, run.id).standalone_chat_id,
            populate_existing=True,
        )
        # A gone environment's chat stays bound to it (DB 670).
        assert chat.environment_id == ENV

    @pytest.mark.parametrize(
        "state", [SessionState.HELD, SessionState.STARTING, SessionState.RUNNING]
    )
    def test_a_turn_in_flight_is_left_to_its_end(
        self, session: DbSession, stops: EnvironmentStops, state: SessionState
    ) -> None:
        """The relay ends it, and the use closes the run then."""
        run = chat_run(session, state)
        turn_in_flight(session, run)
        _reads(session, ENV, "stopped")

        _run(stops)

        assert _closed_at(session, run) is None

    def test_a_turn_a_person_stopped_still_ending_is_left_to_its_end(
        self, session: DbSession, stops: EnvironmentStops
    ) -> None:
        run = chat_run(session, SessionState.STOPPED)
        turn_in_flight(session, run)
        _reads(session, ENV, "stopped")

        _run(stops)

        assert _closed_at(session, run) is None

    @pytest.mark.parametrize("state", ["provisioning", "starting", "running", "error"])
    def test_a_restart_or_a_running_environment_closes_nothing(
        self, session: DbSession, stops: EnvironmentStops, state: str
    ) -> None:
        """DB 675: a restart under the run leaves it open."""
        run = chat_run(session, SessionState.IDLE)
        _reads(session, ENV, state)

        _run(stops)

        assert _closed_at(session, run) is None

    def test_a_loop_reaches_its_environment_alone_and_a_list_every_one(
        self, session: DbSession, stops: EnvironmentStops
    ) -> None:
        here = chat_run(session, SessionState.IDLE)
        there = chat_run(session, SessionState.IDLE, OTHER)
        _reads(session, ENV, "stopped")
        _reads(session, OTHER, "stopped")

        _run(stops)
        assert _closed_at(session, here) is not None
        assert _closed_at(session, there) is None

        _run(stops, None)
        assert _closed_at(session, there) is not None

    def test_a_closed_run_is_reached_no_more(
        self, session: DbSession, stops: EnvironmentStops
    ) -> None:
        run = chat_run(session, SessionState.IDLE)
        _reads(session, ENV, "stopped")
        _run(stops)
        closed_at = _closed_at(session, run)

        _run(stops)

        assert _closed_at(session, run) == closed_at
        assert len(_server(session, run)) == 1

    def test_a_projects_session_there_is_reached_not(
        self,
        session: DbSession,
        stops: EnvironmentStops,
        project: models.Project,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """A project's uses have the report reach none of their Sessions:
        their next turn meets the environment where it stands."""
        reached: list[uuid.UUID] = []
        monkeypatch.setattr(
            SessionUse,
            "environment_stopped",
            lambda self, db, run, *args: reached.append(run.id),
        )
        session.add(Environment(id=ENV, name="Env-A", exempt=False))
        session.flush()
        agent_session(session, project, SessionState.IDLE)
        _reads(session, ENV, "stopped")

        _run(stops)

        assert reached == []
