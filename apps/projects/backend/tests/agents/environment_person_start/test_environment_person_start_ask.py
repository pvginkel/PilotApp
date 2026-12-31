"""Pilot's start of an environment for a person (F183.1, F183.3 to F183.5, F183.7; DB 683): the room made for it never stops one a person is in now or a Session of Pilot's holds (`TestTheRoom`); a request's ask is answered once KubeCoder accepted the start (`TestTheAsk`), and every end is told to every person (`TestTheEndIsTold`). The answer's and the event's shape is a surface, the browser's (the root's `docs/change-discipline.md`): `TestTheAsk` and `TestTheEndIsTold` pin it whole."""

import json
import threading
from collections.abc import Generator
from queue import Empty
from typing import Any

import pytest
from flask import Flask
from sqlalchemy.orm import Session
from werkzeug.wrappers import Request, Response

from app.agents.environment_answers import (
    DELETED,
    UNANSWERED,
    PersonStarted,
    PersonStartFailed,
)
from app.agents.environment_person_start import ForPerson, StartUnderWay
from app.agents.environment_service import EnvironmentService
from app.database import scoped_session
from app.models.reference import SessionState
from app.schemas.environments import PersonStartSchema
from app.services.container import ServiceContainer
from app.services.environment_pages import START_ENDED
from app.services.fake_controller_records import FakeControllerProblem
from app.services.sse_connection_manager import SSEConnection
from tests.agents.environment_person_start.support import (
    CAP,
    ERROR,
    NEWER,
    OLDER,
    ROOM_LOGGER,
    START,
    _hours_ago,
    _person_start,
    _starts,
    _waiting,
)
from tests.support.environments import (
    ENV,
    agent_session,
    idle_pool_environment,
    invented_project,
    reported_environment,
)
from tests.support.fake_controller import (
    ControllerClient,
    ServedFakeController,
    client_of,
)
from tests.support.people import put_person
from tests.support.supervisor import WAIT_SECONDS, listening, wait_until

OTHER = "env-b"


class TestTheRoom:
    """Room at the node's cap made as a work item's start makes it, never
    taking one a person is in now or a Session of Pilot's holds (F183.5)."""

    @pytest.fixture
    def environments(
        self, container: ServiceContainer, controller_client: ControllerClient
    ) -> EnvironmentService:
        """The container's core, its room built afresh for the test."""
        container.environment_room.reset()
        return container.environment_service()

    def _start(self, environments: EnvironmentService) -> PersonStartFailed:
        """A person's start of ENV, stopped, at the cap: its failure."""
        with pytest.raises(PersonStartFailed) as raised:
            environments.start(ENV, ForPerson(StartUnderWay(ENV)))
        return raised.value

    def test_one_of_yours_someone_is_in_now_is_never_stopped(
        self,
        environments: EnvironmentService,
        fake_controller: ServedFakeController,
    ) -> None:
        """A work item's start would stop it, the only one (the room's
        `test_one_with_a_window_connected_is_stopped_where_it_is_the_only_one`)."""
        fake_controller.add_environment(OLDER, status="running")
        fake_controller.last_use(OLDER, in_use=True)
        fake_controller.add_environment(ENV, status="stopped")
        fake_controller.capped()

        assert self._start(environments).reason == CAP
        assert fake_controller.environment(OLDER).status == "running"

    @pytest.mark.parametrize("branch", ["pool", "yours"])
    @pytest.mark.parametrize(
        "state", [SessionState.RUNNING, SessionState.STARTING, SessionState.HELD]
    )
    def test_one_a_session_of_pilots_holds_is_never_stopped(
        self,
        environments: EnvironmentService,
        fake_controller: ServedFakeController,
        session: Session,
        branch: str,
        state: SessionState,
    ) -> None:
        """A turn in flight or a held start, in either branch of the pick."""
        if branch == "pool":
            idle_pool_environment(session, fake_controller, OTHER)
        else:
            fake_controller.add_environment(OTHER, status="running")
            fake_controller.last_use(OTHER, at=_hours_ago(5))
            reported_environment(session, OTHER, started=False)
        agent_session(session, invented_project(session), state, OTHER)
        fake_controller.add_environment(ENV, status="stopped")
        fake_controller.capped()

        assert self._start(environments).reason == CAP
        assert fake_controller.environment(OTHER).status == "running"

    def test_one_of_the_pool_idle_under_the_claim_is_stopped_first(
        self,
        environments: EnvironmentService,
        fake_controller: ServedFakeController,
        session: Session,
    ) -> None:
        idle_pool_environment(session, fake_controller, OTHER)
        fake_controller.add_environment(OLDER, status="running")
        fake_controller.last_use(OLDER, at=_hours_ago(5))
        fake_controller.add_environment(ENV, status="stopped")
        fake_controller.capped()

        started = environments.start(ENV, ForPerson(StartUnderWay(ENV)))

        assert started.status == "running"
        assert fake_controller.environment(OTHER).status == "stopped"
        assert fake_controller.environment(OLDER).status == "running"

    def test_of_yours_the_one_used_longest_ago_is_stopped_by_its_last_use(
        self,
        environments: EnvironmentService,
        fake_controller: ServedFakeController,
        session: Session,
    ) -> None:
        """KubeCoder used the older last, but Pilot started it for a person
        since: the newer is the one used longest ago, and its stop is logged
        with that use."""
        fake_controller.add_environment(OLDER, status="running")
        fake_controller.last_use(OLDER, at=_hours_ago(5))
        reported_environment(session, OLDER, started=False, for_person=_hours_ago(0.5))
        newer_used = _hours_ago(1)
        fake_controller.add_environment(NEWER, status="running")
        fake_controller.last_use(NEWER, at=newer_used)
        fake_controller.add_environment(ENV, status="stopped")
        fake_controller.capped()

        with listening(ROOM_LOGGER) as log:
            started = environments.start(ENV, ForPerson(StartUnderWay(ENV)))

        assert started.status == "running"
        assert fake_controller.environment(NEWER).status == "stopped"
        assert fake_controller.environment(OLDER).status == "running"
        assert log.matching(r"Stopped environment .*") == [
            f"Stopped environment {NEWER} to make room at the node's cap, last "
            f"used {newer_used.isoformat()}"
        ]


class _Refusing(ServedFakeController):
    """The fake, whose start is refused with `problem`."""

    def __init__(self, problem: FakeControllerProblem) -> None:
        super().__init__(keepalive_seconds=0.2)
        self.problem = problem

    def _start(self, request: Request, env_id: str) -> Response:
        raise self.problem


class _HeldStart(ServedFakeController):
    """The fake, whose start answers only once `release` is set."""

    def __init__(self) -> None:
        super().__init__(keepalive_seconds=0.2)
        self.release = threading.Event()

    def _start(self, request: Request, env_id: str) -> Response:
        self.release.wait(WAIT_SECONDS)
        return super()._start(request, env_id)


def _start_ended() -> None:
    """Wait until no start's thread runs, one an answer left under way: the
    test's database outlives it."""
    wait_until(
        lambda: (
            not any(
                thread.name.startswith("person-start-")
                for thread in threading.enumerate()
            )
        ),
        "the start's end",
    )


def _as_read(start: PersonStarted) -> dict[str, Any]:
    """The start as the page reads it."""
    return PersonStartSchema.model_validate(start).model_dump(mode="json")


def _answer(state: str, **failure: Any) -> dict[str, Any]:
    """The start as an answer or the event gives it, with what `failure`
    sets."""
    return {
        "env_id": ENV,
        "state": state,
        "reason": None,
        "status": None,
        "title": None,
        "detail": None,
    } | failure


class TestTheAsk:
    """A request's ask, answered once KubeCoder has accepted the start, at
    once for one found running (F176.7, F177.6): a pick learns from it the
    start's end or that it is under way, the popup's Start KubeCoder's
    acceptance or its refusal (F177.12)."""

    def test_one_found_running_is_answered_running(
        self,
        committed_app: Flask,
        committed_controller_client: ControllerClient,
        fake_controller: ServedFakeController,
    ) -> None:
        fake_controller.add_environment(ENV, status="running")

        answer = _person_start(committed_app.container).ask(ENV)

        assert _as_read(answer) == _answer("running")
        assert _starts(fake_controller) == [START]

    def test_one_stopped_is_answered_once_kubecoder_accepted_it(
        self,
        committed_app: Flask,
        committed_controller_client: ControllerClient,
        fake_controller: ServedFakeController,
    ) -> None:
        fake_controller.add_environment(ENV, status="stopped")
        fake_controller.settle_starts(ENV, None)

        answer = _person_start(committed_app.container).ask(ENV)

        assert _as_read(answer) == _answer("accepted")
        assert fake_controller.environment(ENV).status == "starting"
        fake_controller.set_status(ENV, "running")
        _start_ended()

    def test_a_join_is_answered_as_the_start_under_way_stands(
        self,
        committed_app: Flask,
        committed_controller_client: ControllerClient,
        fake_controller: ServedFakeController,
    ) -> None:
        fake_controller.add_environment(ENV, status="stopped")
        fake_controller.settle_starts(ENV, None)
        person_start = _person_start(committed_app.container)
        person_start.ask(ENV)

        answer = person_start.ask(ENV)

        assert answer.state == "accepted"
        assert _starts(fake_controller) == [START]
        fake_controller.set_status(ENV, "running")
        _start_ended()

    def test_one_failed_after_kubecoder_accepted_it_is_answered_accepted(
        self,
        committed_app: Flask,
        committed_controller_client: ControllerClient,
        fake_controller: ServedFakeController,
    ) -> None:
        """Its end, the failure, is the event's: the popup's Start learns
        only the acceptance."""
        fake_controller.add_environment(ENV, status="stopped")
        fake_controller.settle_starts(
            ENV, "error", {"severity": "error", "title": ERROR}
        )

        answer = _person_start(committed_app.container).ask(ENV)

        assert answer.state == "accepted"
        _start_ended()

    def test_one_refused_is_answered_failed_with_the_refusals_title_and_detail(
        self, committed_app: Flask
    ) -> None:
        """A refusal at the node's cap once room has been tried: the toast's
        cause is its title and detail (F177.12)."""
        container = committed_app.container
        refusing = _Refusing(
            FakeControllerProblem(409, "admission-blocked", CAP, "3 of 3 are taken")
        )
        try:
            client_of(container, refusing)
            refusing.add_environment(ENV, status="stopped")

            answer = _person_start(container).ask(ENV)
        finally:
            refusing.close()

        assert _as_read(answer) == _answer(
            "failed", reason=CAP, title=CAP, detail="3 of 3 are taken"
        )

    def test_one_the_controller_does_not_have_is_answered_it_was_deleted(
        self,
        committed_app: Flask,
        committed_controller_client: ControllerClient,
        fake_controller: ServedFakeController,
    ) -> None:
        answer = _person_start(committed_app.container).ask(ENV)

        assert _as_read(answer) == _answer(
            "failed", reason=DELETED, title=f"no environment {ENV}"
        )

    def test_while_the_outage_holds_it_is_answered_failed_at_once(
        self,
        committed_app: Flask,
        committed_controller_client: ControllerClient,
        fake_controller: ServedFakeController,
    ) -> None:
        container = committed_app.container
        fake_controller.add_environment(ENV, status="stopped")
        container.controller_outage().call_unanswered()

        answer = _person_start(container).ask(ENV)

        assert _as_read(answer) == _answer("failed", reason=UNANSWERED)
        assert fake_controller.calls == []

    def test_a_failure_the_controller_gives_no_reason_for_has_none(
        self, committed_app: Flask
    ) -> None:
        """ "Failed" alone, which the screen says (F176.8, F183.4)."""
        container = committed_app.container
        refusing = _Refusing(FakeControllerProblem(500, "internal", "Internal error"))
        try:
            client_of(container, refusing)
            refusing.add_environment(ENV, status="stopped")

            answer = _person_start(container).ask(ENV)
        finally:
            refusing.close()

        assert _as_read(answer) == _answer("failed")

    def test_one_kubecoder_has_not_accepted_in_time_is_answered_waiting(
        self, committed_app: Flask
    ) -> None:
        """The start carries on, and its end comes as the event."""
        container = committed_app.container
        held = _HeldStart()
        try:
            client_of(container, held)
            held.add_environment(ENV, status="stopped")
            person_start = _person_start(container)

            answer = person_start.ask(ENV, timeout=0.2)
            held.release.set()
            _start_ended()

            assert _as_read(answer) == _answer("waiting")
            assert held.environment(ENV).status == "running"
            assert _starts(held) == [START]
        finally:
            held.release.set()
            held.close()


def _frames(connection: SSEConnection) -> list[dict[str, Any]]:
    queued = []
    while True:
        try:
            frame = connection.next_frame(timeout=0)
        except Empty:
            return queued
        assert frame is not None
        queued.append(json.loads(frame.removeprefix("data: ")))


def _next(connection: SSEConnection) -> dict[str, Any]:
    """The connection's next frame, which the start's thread sends."""
    frame = connection.next_frame(timeout=WAIT_SECONDS)
    assert frame is not None
    parsed: dict[str, Any] = json.loads(frame.removeprefix("data: "))
    return parsed


def _ended(state: str, **failure: Any) -> dict[str, Any]:
    return {"type": START_ENDED, "payload": _answer(state, **failure)}


class TestTheEndIsTold:
    """Every start's end is told to every person's connections, a pick
    waiting on it longer than a request is held (F183.1)."""

    @pytest.fixture
    def connections(self, committed_app: Flask) -> Generator[list[SSEConnection]]:
        """Ada's connection, then one of a subject no person has."""
        container: ServiceContainer = committed_app.container
        manager = container.sse_connection_manager()
        with scoped_session(container):
            subject = put_person(container, "ada", "Ada Example").subject
        assert subject is not None
        opened = [
            manager.on_connect("ada-1", subject),
            manager.on_connect("newcomer-1", "subject-newcomer"),
        ]
        yield opened
        for connection in opened:
            manager.on_disconnect(connection)

    def test_one_that_comes_up_is_told_running_to_every_person(
        self,
        committed_app: Flask,
        committed_controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        connections: list[SSEConnection],
    ) -> None:
        ada, newcomer = connections
        fake_controller.add_environment(ENV, status="stopped")
        fake_controller.settle_starts(ENV, None)
        _person_start(committed_app.container).start(ENV)
        _waiting(fake_controller)

        fake_controller.set_status(ENV, "running")

        assert _next(ada) == _ended("running")
        assert _frames(newcomer) == []

    def test_one_found_running_is_told_too(
        self,
        committed_app: Flask,
        committed_controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        connections: list[SSEConnection],
    ) -> None:
        ada, _ = connections
        fake_controller.add_environment(ENV, status="running")

        _person_start(committed_app.container).ask(ENV)

        assert _next(ada) == _ended("running")

    def test_one_that_fails_is_told_with_its_reason_and_status(
        self,
        committed_app: Flask,
        committed_controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        connections: list[SSEConnection],
    ) -> None:
        ada, _ = connections
        fake_controller.add_environment(ENV, status="stopped")
        fake_controller.settle_starts(
            ENV, "error", {"severity": "error", "title": ERROR}
        )

        _person_start(committed_app.container).ask(ENV)

        assert _next(ada) == _ended("failed", reason=ERROR, status="error")

    def test_one_refused_is_told_with_the_refusal(
        self,
        committed_app: Flask,
        committed_controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        connections: list[SSEConnection],
    ) -> None:
        ada, _ = connections
        fake_controller.add_environment(ENV, status="stopped")
        fake_controller.capped()

        _person_start(committed_app.container).ask(ENV)

        assert _next(ada) == _ended("failed", reason=CAP, title=CAP)

    def test_a_joined_start_is_told_once(
        self,
        committed_app: Flask,
        committed_controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        connections: list[SSEConnection],
    ) -> None:
        ada, _ = connections
        fake_controller.add_environment(ENV, status="stopped")
        fake_controller.settle_starts(ENV, None)
        person_start = _person_start(committed_app.container)
        first = person_start.start(ENV)
        _waiting(fake_controller)
        person_start.start(ENV)

        fake_controller.set_status(ENV, "running")
        first.ended(WAIT_SECONDS)

        assert _next(ada) == _ended("running")
        assert _frames(ada) == []

    def test_a_failure_at_the_ask_is_the_answers_alone(
        self,
        committed_app: Flask,
        committed_controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        connections: list[SSEConnection],
    ) -> None:
        """No start ran: the asker has its end in the answer."""
        ada, _ = connections
        container = committed_app.container
        fake_controller.add_environment(ENV, status="stopped")
        container.controller_outage().call_unanswered()

        assert _person_start(container).ask(ENV).state == "failed"
        assert _frames(ada) == []
