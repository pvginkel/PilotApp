"""The suite's apps that run one after the other (tests/support/app_runs.py): one that is
ended between two transactions leaves what it had committed and nothing else, its
callbacks, its open transactions, its locks, its threads and its calls to KubeCoder
included; and another one starts on the same database, its timers or its loops
first, with what the test wrote there while none ran."""

import threading
from collections.abc import Callable

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.models import EVENTS
from app.database import scoped_session
from app.exceptions import InvalidOperationException
from app.models import FOLLOWED_APPS, User
from app.models.reference import UserKind
from app.services.container import ServiceContainer
from app.utils.after_commit import after_commit
from tests.support.app_runs import AppEnded, AppRun, AppRuns
from tests.support.fake_controller import FAKE_CONTROLLER_TOKEN, ServedFakeController
from tests.support.locks import in_thread
from tests.support.supervisor import wait_until


def _make_user(session: Session, handle: str, slot: int) -> None:
    session.add(
        User(
            kind_code=UserKind.PERSON,
            subject=f"subject-{handle}",
            handle=handle,
            name=handle.title(),
            avatar_slot=slot,
        )
    )
    session.flush()


def _handles(run: AppRun) -> set[str]:
    with scoped_session(run.container) as session:
        return set(session.scalars(select(User.handle)))


class TestAnAppThatEnds:
    def test_behind_a_commit_has_that_and_does_nothing_behind_it(
        self, app_runs: AppRuns
    ) -> None:
        run = app_runs.start()
        there = _handles(run)
        called: list[str] = []
        with run.ended(behind="users"):
            with scoped_session(run.container) as session:
                after_commit(lambda: called.append("behind the commit"))
                _make_user(session, "ada", 1)
            called.append("behind the transaction")

        assert called == []
        with pytest.raises(AppEnded):
            _handles(run)
        assert _handles(app_runs.start()) == there | {"ada"}

    def test_before_a_commit_has_nothing_of_it(self, app_runs: AppRuns) -> None:
        run = app_runs.start()
        there = _handles(run)
        with run.ended(before="users"), scoped_session(run.container) as session:
            _make_user(session, "ada", 1)

        assert _handles(app_runs.start()) == there

    def test_takes_no_other_commit_for_its_end(self, app_runs: AppRuns) -> None:
        run = app_runs.start()
        with run.ended(behind="agents.app_events"):
            with scoped_session(run.container) as session:
                _make_user(session, "ada", 1)
            with scoped_session(run.container) as session:
                EVENTS.save(session, "tree_felled", {})

        assert "ada" in _handles(app_runs.start())

    def test_ends_what_its_other_threads_have_open(self, app_runs: AppRuns) -> None:
        run = app_runs.start()
        holds, ended = threading.Event(), threading.Event()

        def holds_a_row() -> None:
            with scoped_session(run.container) as session:
                _make_user(session, "ben", 2)
                holds.set()
                ended.wait()

        other = in_thread(holds_a_row)
        holds.wait()
        with run.ended(behind="users"), scoped_session(run.container) as session:
            _make_user(session, "ada", 1)

        next_run = app_runs.start()
        # The row that the other thread held would keep this waiting.
        with scoped_session(next_run.container) as session:
            _make_user(session, "ben", 2)
        ended.set()
        with pytest.raises(AppEnded):
            other.result()

    def test_leaves_no_job_running(self, app_runs: AppRuns) -> None:
        run = app_runs.start()
        wait_until(lambda: "job-agents" in _threads(), "a job")

        run.end()

        assert not {name for name in _threads() if name.startswith("job-")}

    def test_calls_kubecoder_no_more(
        self, app_runs: AppRuns, fake_controller: ServedFakeController
    ) -> None:
        run = app_runs.start(
            controller_url=fake_controller.url, controller_token=FAKE_CONTROLLER_TOKEN
        )
        client = run.container.controller_environments()
        assert client.list_environments() is not None

        run.end()

        with pytest.raises(AppEnded):
            client.list_environments()


class TestBeforeAnAppStarts:
    def test_what_the_test_writes_is_there_for_it(self, app_runs: AppRuns) -> None:
        with app_runs.on_its_own() as session:
            _make_user(session, "ada", 1)

        assert "ada" in _handles(app_runs.start())

    def test_nothing_is_written_so_beside_one_that_runs(
        self, app_runs: AppRuns
    ) -> None:
        run = app_runs.start()
        with pytest.raises(AssertionError, match="an app is running"):
            with app_runs.on_its_own():
                pass

        run.stop()
        with app_runs.on_its_own() as session:
            _make_user(session, "ada", 1)


def _threads() -> set[str]:
    return {thread.name for thread in threading.enumerate()}


@pytest.mark.parametrize("first", ["timers", "loops"])
def test_the_one_that_is_to_be_first_is(app_runs: AppRuns, first: str) -> None:
    order: list[str] = []

    def notes(what: str) -> Callable[[Session], None]:
        def note(session: Session) -> None:
            session.execute(select(FOLLOWED_APPS.table))
            order.append(what)

        return note

    def plug_in(container: ServiceContainer) -> None:
        supervisor = container.supervisor()
        supervisor.register_job(
            "probe", needs_controller=False, reconcile=notes("loops")
        )
        supervisor.register_timer("probe", notes("timers"), needs_controller=False)

    run = app_runs.start(first=first, plug_in=plug_in, scheduler_tick_seconds=3600)
    wait_until(lambda: len(order) == 2, "both")

    assert order == [first, *({"timers", "loops"} - {first})]
    with pytest.raises(InvalidOperationException):
        run.container.supervisor().register_job("late", needs_controller=False)
