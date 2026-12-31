"""An environment stopped or gone under a Session between its turns, as the
fleet stream reports it (design 7 decision 2; DB 675; F183.9): a chat's open
run closes at the report, its close's record naming its environment stopped;
a turn in flight is the relay's; a restart, a running environment and a
project's Session are reached by nothing."""

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from flask import Flask
from sqlalchemy.orm import Session as DbSession

from app import models
from app.agents.calls import GONE
from app.database import scoped_session
from app.models import Environment, StandaloneChat, StandaloneChatRun
from app.models.reference import RecordKind, SessionState
from app.services.chat_close_service import CLOSED
from app.services.container import ServiceContainer
from app.services.environment_stops import STOPS_JOB, EnvironmentStops
from app.services.session_record_service import read_records
from app.services.session_use import SessionUse
from app.services.supervisor import LoopHandle
from app.utils.after_commit import clear_after_commit_callbacks
from tests.support.environments import (
    ENV,
    agent_session,
    chat_run,
    environment_rows,
)
from tests.support.supervisor import Supervise, wait_until
from tests.support.turns import turn_in_flight

OTHER = "env-b"


@pytest.fixture(autouse=True)
def _no_callbacks() -> None:
    clear_after_commit_callbacks()


@pytest.fixture
def started(
    container: ServiceContainer, supervise: Supervise, monkeypatch: pytest.MonkeyPatch
) -> tuple[EnvironmentStops, list[str | None]]:
    """The stops on a supervisor of its own, and the keys of the loops that they
    start, in order."""
    supervisor, _ = supervise(container)
    stops = EnvironmentStops(container=container, supervisor=supervisor)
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
    """The environment's copy as Agents' word of it `state` leaves it, before the loop
    runs."""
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


class TestTheLoops:
    """A stop that an environment's copy comes to say runs its loop
    (`EnvironmentCopies`); a start of the app runs the loop over every one."""

    def test_a_stop_starts_its_environments_loop(
        self, started: tuple[EnvironmentStops, list[str | None]]
    ) -> None:
        stops, keys = started

        stops.stopped(ENV)

        assert keys == [ENV]

    def test_a_start_of_the_app_reaches_the_sessions_of_every_stopped_one(
        self, committed_app: Flask, supervise: Supervise
    ) -> None:
        """An app that ended behind the commit of a copy, before the loop ran."""
        container: ServiceContainer = committed_app.container
        with scoped_session(container) as db:
            runs = [chat_run(db, SessionState.IDLE, env) for env in (ENV, OTHER)]
            _reads(db, ENV, "stopped")
            _reads(db, OTHER, GONE)
            ids = [run.id for run in runs]
        supervisor, coordinator = supervise(container)
        EnvironmentStops(container=container, supervisor=supervisor)

        coordinator.fire_startup()

        def closed() -> bool:
            with scoped_session(container) as db:
                return all(
                    db.get_one(StandaloneChatRun, run_id).closed_at for run_id in ids
                )

        wait_until(closed, "every open run there closed")


class TestTheRun:
    """Each Session between its turns there its use has the stop reach is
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
        session.add_all(environment_rows(ENV, "Env-A"))
        session.flush()
        agent_session(session, project, SessionState.IDLE)
        _reads(session, ENV, "stopped")

        _run(stops)

        assert reached == []
