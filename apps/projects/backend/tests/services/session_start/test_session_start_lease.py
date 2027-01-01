"""A start and its lease: nothing of it is done at KubeCoder before Agents has answered a
list with that, whichever way it comes to its environment. On real commits, since a list is
of what is committed."""

import threading
import uuid
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import Any

import pytest
from flask import Flask
from sqlalchemy import delete, select
from sqlalchemy.orm import Session as DbSession

from app.agents.models import Environment as AgentsEnvironment
from app.database import scoped_session
from app.models import Environment, Hold, Project, User
from app.models.reference import HoldKind, SessionState
from app.services.container import ServiceContainer
from app.services.session_start_service import SessionStartService
from app.utils.after_commit import clear_after_commit_callbacks
from tests.services.session_start.support import (
    CWD,
    NAMED,
    SLUG,
    _chat,
    _committed,
    _committed_project,
    _free,
    _not_pilots,
    _place_in,
    _Recording,
    _release,
    _run,
    _services,
    _start_work,
)
from tests.services.standalone_chat.support import _chats, _person_start
from tests.support.agents import no_answer, unanswered
from tests.support.fake_sidecar import STORE_ENVIRONMENT_ID
from tests.support.leases import KEPT_RUNNING, On, held_at_agents, send_leases
from tests.support.locks import in_thread
from tests.support.supervisor import WAIT_SECONDS, Supervise

TITLE = "Renaming the badge"


class _Starts:
    """The starts on a project, each of which a test runs by hand."""

    def __init__(
        self, container: ServiceContainer, fake: _Recording, supervise: Supervise
    ) -> None:
        self.container = container
        self.fake = fake
        self.starts: SessionStartService = _services(container, supervise)[0]
        self.project = _committed_project(container)

    def written(
        self, write: "Callable[[_Starts, DbSession, Project], uuid.UUID]"
    ) -> uuid.UUID:
        """The Session of the start that `write` writes, committed and still to run;
        nothing has been asked of KubeCoder for it."""
        with scoped_session(self.container) as db:
            run_id = write(self, db, db.get_one(Project, self.project))
            clear_after_commit_callbacks()
        assert self.state(run_id) == SessionState.STARTING
        self.fake.calls.clear()
        return run_id

    def run(self, run_id: uuid.UUID) -> None:
        _run(self.starts, _committed(self.container, run_id))

    def state(self, run_id: uuid.UUID) -> SessionState:
        return _committed(self.container, run_id).state_code


@pytest.fixture
def starts(
    committed_app: Flask, committed_fake: _Recording, supervise: Supervise
) -> _Starts:
    return _Starts(committed_app.container, committed_fake, supervise)


def _takes_a_free_one(starts: _Starts, db: DbSession, project: Project) -> uuid.UUID:
    _free(db, starts.fake)
    return _start_work(starts.starts, db, project).id


def _has_one_made(starts: _Starts, db: DbSession, project: Project) -> uuid.UUID:
    return _start_work(starts.starts, db, project).id


def _placed_by_name(starts: _Starts, db: DbSession, project: Project) -> uuid.UUID:
    _not_pilots(starts.fake)
    return _place_in(starts.starts, db, project).id


def _goes_on(starts: _Starts, db: DbSession, project: Project) -> uuid.UUID:
    run_id = _placed_by_name(starts, db, project)
    starts.starts.stop(db, run_id, db.get_one(User, project.created_by_user_id))
    return starts.starts.resume(db, run_id).id


def _a_chats(starts: _Starts, db: DbSession, project: Project) -> uuid.UUID:
    _not_pilots(starts.fake)
    starts.fake.put_file(NAMED, f"{CWD}/README.md", b"# Example\n")
    _person_start(starts.container)
    chats = _chats(starts.container, (starts.starts, starts.container.relay_service()))
    ada = db.get_one(User, project.created_by_user_id)
    return chats.first_send(ada, TITLE, NAMED, CWD).session_id


EVERY_WAY = pytest.mark.parametrize(
    ("write", "env_id"),
    [
        pytest.param(_takes_a_free_one, None, id="takes-a-free-one"),
        pytest.param(_has_one_made, None, id="has-one-made"),
        pytest.param(_placed_by_name, NAMED, id="placed-by-name"),
        pytest.param(_goes_on, NAMED, id="goes-on"),
        pytest.param(_a_chats, NAMED, id="a-chats"),
    ],
)
"""How a start comes to its environment, and the one that it has as it begins."""


class TestAStartsLease:
    @EVERY_WAY
    def test_kubecoder_is_asked_nothing_before_agents_has_it(
        self,
        starts: _Starts,
        write: Callable[[_Starts, DbSession, Project], uuid.UUID],
        env_id: str | None,
    ) -> None:
        run_id = starts.written(write)

        with _held_up(starts.container) as answer:
            running = in_thread(lambda: starts.run(run_id))
            assert answer.is_ready.wait(WAIT_SECONDS)
            assert starts.fake.calls == []
            assert answer.lease == (env_id, KEPT_RUNNING)
            answer.goes_on.set()
            running.result()

        assert starts.state(run_id) == SessionState.RUNNING
        assert starts.fake.calls != []

    @no_answer
    @EVERY_WAY
    def test_without_an_answer_it_is_held_and_goes_on_behind_one(
        self,
        starts: _Starts,
        write: Callable[[_Starts, DbSession, Project], uuid.UUID],
        env_id: str | None,
        arrived: bool,
    ) -> None:
        run_id = starts.written(write)

        with unanswered(starts.container, "take_leases", arrived=arrived) as lost:
            starts.run(run_id)

        assert len(lost) == 1
        assert starts.fake.calls == []
        assert starts.state(run_id) == SessionState.HELD
        with scoped_session(starts.container) as db:
            hold = db.scalars(select(Hold).where(Hold.session_id == run_id)).one()
            assert (hold.kind_code, hold.ended_at) == (HoldKind.OUTAGE, None)

        starts.container.controller_outage().probe_answered()
        _release(starts.starts)
        starts.run(run_id)

        assert starts.state(run_id) == SessionState.RUNNING

    def test_one_that_is_stopped_meanwhile_asks_nothing(self, starts: _Starts) -> None:
        run_id = starts.written(_placed_by_name)

        with _held_up(starts.container) as answer:
            running = in_thread(lambda: starts.run(run_id))
            assert answer.is_ready.wait(WAIT_SECONDS)
            with scoped_session(starts.container) as db:
                ada = db.scalars(select(User).where(User.handle == "ada")).one()
                starts.starts.stop(db, run_id, ada)
            answer.goes_on.set()
            running.result()

        assert starts.state(run_id) == SessionState.STOPPED
        assert starts.fake.calls == []

    def test_one_in_the_store_goes_under_the_stores_lease(
        self, starts: _Starts
    ) -> None:
        def in_the_store(_: _Starts, db: DbSession, project: Project) -> uuid.UUID:
            starts.fake.add_environment(STORE_ENVIRONMENT_ID, status="running")
            for folder in (CWD, f"/work/Projects/{SLUG}"):
                starts.fake.put_file(STORE_ENVIRONMENT_ID, f"{folder}/a.md", b"")
            store = db.get_one(Environment, STORE_ENVIRONMENT_ID)
            return _chat(db, project, store, SessionState.STARTING).id

        run_id = starts.written(in_the_store)
        # As the app's first list has it, which the store's own lease is in.
        send_leases(starts.container)

        with unanswered(starts.container, "take_leases", arrived=False) as lost:
            starts.run(run_id)

        assert lost == []
        assert starts.state(run_id) == SessionState.RUNNING


class TestAnEnvironmentThatAgentsLacks:
    """Its lease is left out of the list, which ends the wait."""

    def test_the_start_asks_for_it_and_has_the_lease_before_it_goes_on(
        self, starts: _Starts
    ) -> None:
        run_id = starts.written(_placed_by_name)
        _forget(starts.container)
        begun: list[On | None] = []
        starts.fake.during_start = lambda: begun.append(_its_lease(starts.container))

        starts.run(run_id)

        assert starts.fake.calls[0] == f"GET /environments/{NAMED}"
        assert begun == [(NAMED, KEPT_RUNNING)]
        assert starts.state(run_id) == SessionState.RUNNING

    def test_where_kubecoder_has_none_either_it_fails_in_kubecoders_words(
        self, starts: _Starts
    ) -> None:
        run_id = starts.written(_placed_by_name)
        _forget(starts.container)
        starts.fake.remove_environment(NAMED)

        starts.run(run_id)

        assert starts.state(run_id) == SessionState.FAILED
        assert _committed(starts.container, run_id).error == (
            f"Cannot read environment {NAMED} because external service failed: the"
            f" controller answered 404 not-found: no environment {NAMED}"
        )

    def test_where_kubecoder_fails_it_fails_as_any_start_does(
        self, starts: _Starts
    ) -> None:
        run_id = starts.written(_placed_by_name)
        _forget(starts.container)
        starts.fake.serve_status(NAMED, "unheard-of")

        starts.run(run_id)

        assert starts.state(run_id) == SessionState.FAILED
        assert starts.fake.calls == [f"GET /environments/{NAMED}"]


class _Answer:
    """An answer of Agents' to a list that is held up on its way back."""

    def __init__(self) -> None:
        self.is_ready = threading.Event()
        self.goes_on = threading.Event()
        self.lease: On | None = None


@contextmanager
def _held_up(container: ServiceContainer) -> Iterator[_Answer]:
    agents = container.agents()
    take = agents.take_leases
    answer = _Answer()

    def held_up(*args: Any) -> Any:
        leases = take(*args)
        answer.lease = _its_lease(container)
        answer.is_ready.set()
        assert answer.goes_on.wait(WAIT_SECONDS)
        return leases

    setattr(agents, "take_leases", held_up)  # noqa: B010
    try:
        yield answer
    finally:
        answer.goes_on.set()
        delattr(agents, "take_leases")


def _its_lease(container: ServiceContainer) -> On | None:
    """The lease of the start that Agents has now."""
    return held_at_agents(container).get(TITLE)


def _forget(container: ServiceContainer) -> None:
    """Agents has none of the environment that the start was placed in."""
    with scoped_session(container) as db:
        db.execute(delete(AgentsEnvironment).where(AgentsEnvironment.id == NAMED))
