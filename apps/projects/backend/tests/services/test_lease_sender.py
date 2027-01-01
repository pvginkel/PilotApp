"""When the list of the leases goes to Agents, and what becomes of them where it can't, or
where an app ends on the way. The apps are whole ones, with no controller."""

import threading
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from typing import Any, Literal

import pytest
from flask import Flask
from sqlalchemy import text

from app.agents.calls import LeasesAnswer
from app.database import scoped_session
from app.models import Item, LeaseRegistration, Project
from app.models import Session as AgentSession
from app.models.reference import SessionState, StoreUpdateAct
from app.services.container import ServiceContainer
from app.services.controller_problems import ControllerUnreachable
from app.services.lease_sender import EVERY_SECONDS, LEASES, LeaseSender
from app.services.standalone_chat_use import run_chat
from tests.support.agents import no_answer, unanswered
from tests.support.app_runs import AppRuns
from tests.support.environments import invented_project, store_environment
from tests.support.leases import (
    KEPT_RUNNING,
    RESERVED,
    Record,
    by_reason,
    held_at_agents,
    held_here,
    last_list,
    leases,
    registered,
)
from tests.support.store_updates import hold
from tests.support.supervisor import (
    WAIT_SECONDS,
    Supervise,
    listening,
    reconciled,
    wait_until,
)

SENDER = "app.services.supervisor"

LONG_AGO = datetime.now(UTC) - timedelta(days=2000)


@contextmanager
def _record(container: ServiceContainer) -> Iterator[Record]:
    """The record in a transaction, with a project."""
    with scoped_session(container) as db:
        project = db.query(Project).one_or_none() or invented_project(db)
        yield Record(db, container, project)


def _place(
    container: ServiceContainer, title: str, state: SessionState = SessionState.RUNNING
) -> None:
    with _record(container) as record:
        record.work(title, state, KEPT_RUNNING)


def _stop(container: ServiceContainer) -> None:
    with scoped_session(container) as db:
        db.query(AgentSession).one().state_code = SessionState.STOPPED


def _done(container: ServiceContainer, title: str) -> None:
    with scoped_session(container) as db:
        item = db.query(Item).filter_by(title=title).one()
        item.done_at, item.done_cause_code = datetime.now(UTC), "cancelled"
        db.get_one(AgentSession, item.id).state_code = SessionState.IDLE


def _wait_for(container: ServiceContainer, *titles: str) -> None:
    wait_until(
        lambda: held_at_agents(container).keys() == set(titles), f"Agents has {titles}"
    )


def _leave_a_mark(container: ServiceContainer, title: str) -> None:
    """A chat at rest whose registration stands ahead of a message that never comes."""
    with _record(container) as record:
        run = record.chat(title, SessionState.IDLE, None)
        chat_id = run_chat(record.db, run.id).id
    with scoped_session(container) as db:
        container.lease_registrations().step(db, ahead_for=chat_id)


@contextmanager
def _unreadable(container: ServiceContainer) -> Iterator[None]:
    """What the leases are worked out from can't be read."""
    with scoped_session(container) as db:
        db.execute(text("ALTER TABLE holds RENAME TO unread"))
    try:
        yield
    finally:
        with scoped_session(container) as db:
            db.execute(text("ALTER TABLE unread RENAME TO holds"))


class TestWhenAListGoesOut:
    def test_at_the_start_and_behind_every_change(self, app_runs: AppRuns) -> None:
        run = app_runs.start(scheduler_tick_seconds=3600)
        container = run.container
        _place(container, "badge")
        _wait_for(container, "badge")
        assert held_at_agents(container) == held_here(container)

        _stop(container)

        wait_until(
            lambda: held_at_agents(container) == {"badge": ("badge", RESERVED)},
            "the stop there",
        )
        _done(container, "badge")
        _wait_for(container)
        assert held_here(container) == {}

    def test_what_changed_while_no_app_ran_is_there_at_the_next_start(
        self, app_runs: AppRuns
    ) -> None:
        run = app_runs.start(scheduler_tick_seconds=3600)
        _place(run.container, "badge")
        _wait_for(run.container, "badge")
        run.stop()
        with run.on_its_own() as db:
            db.query(AgentSession).one().state_code = SessionState.STOPPED

        container = app_runs.start(scheduler_tick_seconds=3600).container

        wait_until(
            lambda: held_at_agents(container) == {"badge": ("badge", RESERVED)},
            "the stop there",
        )

    def test_every_few_minutes(
        self, committed_app: Flask, supervise: Supervise
    ) -> None:
        container = committed_app.container
        supervisor, lifecycle = supervise(container, tick=0.01)
        seconds = [1000.0]
        LeaseSender(
            supervisor,
            container.lease_registrations(),
            container.agents(),
            clock=lambda: seconds[0],
        )
        before = last_list(container)
        lifecycle.fire_startup()
        reconciled(supervisor)
        wait_until(lambda: last_list(container) > before, "the start's list")
        # Nothing asks for this one: the sender follows no session here.
        _place(container, "badge")
        first = last_list(container)

        seconds[0] += EVERY_SECONDS - 1
        assert _settled(lambda: last_list(container)) == first
        seconds[0] += 1

        _wait_for(container, "badge")

    def test_a_mark_that_is_left_over_goes_at_the_start_and_every_few_minutes(
        self, committed_app: Flask, supervise: Supervise
    ) -> None:
        container = committed_app.container
        supervisor, lifecycle = supervise(container, tick=0.01)
        seconds = [1000.0]
        sender = LeaseSender(
            supervisor,
            container.lease_registrations(),
            container.agents(),
            clock=lambda: seconds[0],
        )
        _leave_a_mark(container, "before the start")
        lifecycle.fire_startup()
        wait_until(lambda: held_here(container) == {}, "the start's look")

        _leave_a_mark(container, "since")
        before = last_list(container)
        sender.ask()
        wait_until(lambda: last_list(container) > before, "a list that was asked for")
        assert held_here(container).keys() == {"since"}
        seconds[0] += EVERY_SECONDS

        wait_until(lambda: held_here(container) == {}, "the timer's look")

    def test_a_look_that_could_not_read_the_record_is_made_again(
        self, committed_app: Flask, supervise: Supervise
    ) -> None:
        container = committed_app.container
        supervisor, lifecycle = supervise(container)
        LeaseSender(supervisor, container.lease_registrations(), container.agents())
        _leave_a_mark(container, "badge")
        with listening(SENDER) as log, _unreadable(container):
            lifecycle.fire_startup()
            log.wait_for(rf"Loop {LEASES} raised; restarting in .*")

        wait_until(lambda: held_here(container) == {}, "the look")

    def test_an_app_that_never_started_sends_none(self, committed_app: Flask) -> None:
        container = committed_app.container
        before = last_list(container)
        container.lease_sender().follow(container.session_maker())

        _place(container, "badge")

        assert (held_at_agents(container), last_list(container)) == ({}, before)


class TestSend:
    @pytest.fixture
    def container(self, committed_app: Flask) -> ServiceContainer:
        container: ServiceContainer = committed_app.container
        return container

    def test_it_is_answered_with_each_lease_and_its_environment(
        self, container: ServiceContainer
    ) -> None:
        _place(container, "badge")

        answer = container.lease_sender().send()

        assert answer.taken
        assert list(answer.leases.values()) == ["badge"]

    def test_an_empty_list_takes_all(self, container: ServiceContainer) -> None:
        _place(container, "badge")
        container.lease_sender().send()
        _done(container, "badge")

        assert container.lease_sender().send().leases == {}

        assert held_at_agents(container) == {}

    def test_one_lease_takes_the_place_of_another_in_one_list(
        self, container: ServiceContainer
    ) -> None:
        """A run's last document closed and its continuation placed, in one commit."""
        _place(container, "badge")
        container.lease_sender().send()
        with _record(container) as record:
            item = record.db.query(Item).filter_by(title="badge").one()
            record.close(item)
            record.db.get_one(AgentSession, item.id).state_code = SessionState.IDLE
            record.work(
                "continued", SessionState.STARTING, KEPT_RUNNING, env_id="badge"
            )

        # Up to the list the old one stands, and behind it the new one does.
        assert held_at_agents(container) == {"badge": ("badge", KEPT_RUNNING)}
        container.lease_sender().send()
        assert held_at_agents(container) == {"continued": ("badge", KEPT_RUNNING)}

    def test_what_cannot_be_read_is_not_sent_and_nothing_is_freed(
        self, container: ServiceContainer
    ) -> None:
        _place(container, "badge")
        container.lease_sender().send()
        before = last_list(container)

        with _unreadable(container), pytest.raises(Exception, match="holds"):
            container.lease_sender().send()

        assert held_at_agents(container).keys() == {"badge"}
        assert last_list(container) == before

    @no_answer
    def test_with_no_answer_the_next_list_makes_it_good(
        self, container: ServiceContainer, arrived: bool
    ) -> None:
        _place(container, "badge")

        with (
            unanswered(container, "take_leases", arrived=arrived),
            pytest.raises(ControllerUnreachable),
        ):
            container.lease_sender().send()

        assert held_here(container).keys() == {"badge"}
        assert held_at_agents(container).keys() == ({"badge"} if arrived else set())
        assert container.lease_sender().send().taken
        assert held_at_agents(container).keys() == {"badge"}

    def test_one_long_ago_stays_from_list_to_list(
        self, container: ServiceContainer
    ) -> None:
        with _record(container) as record:
            run = record.work("badge", SessionState.STOPPED, RESERVED)
            record.db.get_one(Item, run.id).created_at = LONG_AGO
        [first] = container.lease_sender().send().leases

        [kept] = container.lease_sender().send().leases

        assert kept == first
        with scoped_session(container) as db:
            assert [lease.since for lease in leases(db)] == [LONG_AGO]


class TestTheLeaseOfAStoreToBe:
    @pytest.fixture
    def container(self, committed_app: Flask) -> ServiceContainer:
        container: ServiceContainer = committed_app.container
        return container

    def test_agents_has_it_and_the_same_one_is_given_again(
        self, container: ServiceContainer
    ) -> None:
        with scoped_session(container) as db:
            hold(db, StoreUpdateAct.CREATE)

        lease_id = container.lease_sender().have_lease_for_a_store()

        with scoped_session(container) as db:
            [lease] = leases(db)
            assert (lease.id, lease.environment_id) == (lease_id, None)
        assert container.lease_sender().have_lease_for_a_store() == lease_id

    def test_with_no_store_to_create_there_is_none(
        self, container: ServiceContainer
    ) -> None:
        with scoped_session(container) as db:
            store_environment(db)

        assert container.lease_sender().have_lease_for_a_store() is None


class TestWhatIsMadeGood:
    """The loop goes on by itself, behind whatever kept a list."""

    def test_a_record_that_could_not_be_read(self, app_runs: AppRuns) -> None:
        container = app_runs.start(scheduler_tick_seconds=3600).container
        _place(container, "badge")
        _wait_for(container, "badge")
        with listening(SENDER) as log:
            with _unreadable(container):
                container.lease_sender().ask()
                log.wait_for(rf"Loop {LEASES} raised; restarting in .*")
                assert held_at_agents(container).keys() == {"badge"}

            _place(container, "garden")
            _wait_for(container, "badge", "garden")

    @no_answer
    def test_an_agents_that_did_not_answer(
        self, app_runs: AppRuns, arrived: bool
    ) -> None:
        container = app_runs.start(scheduler_tick_seconds=3600).container
        with (
            listening(SENDER) as log,
            unanswered(container, "take_leases", arrived=arrived),
        ):
            _place(container, "badge")
            log.wait_for(rf"Loop {LEASES} raised; restarting in .*")

        _wait_for(container, "badge")


class TestTwoProcesses:
    def test_an_older_list_that_is_held_up_never_replaces_a_newer_one(
        self, app_runs: AppRuns
    ) -> None:
        """The one that is on its way out is stuck between its commit and its call, and
        the next one has started beside it."""
        old = app_runs.start(scheduler_tick_seconds=3600)
        _place(old.container, "badge")
        _wait_for(old.container, "badge")
        with _held_up(old.container) as late:
            _place(old.container, "garden")
            assert late.is_waiting.wait(WAIT_SECONDS), "no older list under way"

            new = app_runs.start(scheduler_tick_seconds=3600)
            _done(new.container, "badge")
            _wait_for(new.container, "garden")

            late.goes_on.set()
            wait_until(lambda: late.answer is not None, "the older list answered")

        assert late.answer is not None
        assert not late.answer.taken
        assert held_at_agents(new.container).keys() == {"garden"}


class TestAnAppThatEnds:
    @pytest.mark.parametrize("first", ["timers", "loops"])
    def test_between_the_registrations_commit_and_the_list(
        self, app_runs: AppRuns, first: Literal["timers", "loops"]
    ) -> None:
        run = app_runs.start(scheduler_tick_seconds=3600)
        _place(run.container, "badge")
        _wait_for(run.container, "badge")
        with run.ended(behind="lease_registrations"):
            _place(run.container, "garden")

        # Agents goes by the last list that it has, until the next app's first.
        with run.on_its_own() as db:
            assert by_reason(leases(db)).keys() == {"badge"}
            assert by_reason(registered(db)).keys() == {"badge", "garden"}
            ids = {row.reason: row.id for row in registered(db)}

        container = app_runs.start(first=first, scheduler_tick_seconds=3600).container
        _wait_for(container, "badge", "garden")
        with scoped_session(container) as db:
            assert {row.reason: row.id for row in leases(db)} == ids

    def test_before_the_registrations_commit(self, app_runs: AppRuns) -> None:
        run = app_runs.start(scheduler_tick_seconds=3600)
        with run.ended(before="lease_registrations"):
            _place(run.container, "badge")

        with run.on_its_own() as db:
            assert db.query(LeaseRegistration).all() == []

        _wait_for(app_runs.start().container, "badge")


class _Late:
    """A list that is held up between its registrations' commit and its call."""

    def __init__(self) -> None:
        self.is_waiting = threading.Event()
        self.goes_on = threading.Event()
        self.answer: LeasesAnswer | None = None


@contextmanager
def _held_up(container: ServiceContainer) -> Iterator[_Late]:
    """The container's next list waits until it `goes_on`, and any after it is as ever."""
    agents = container.agents()
    take = agents.take_leases
    late = _Late()

    def held_up(*args: Any) -> LeasesAnswer:
        if late.is_waiting.is_set():
            return take(*args)
        late.is_waiting.set()
        late.goes_on.wait()
        late.answer = take(*args)
        return late.answer

    setattr(agents, "take_leases", held_up)  # noqa: B010
    try:
        yield late
    finally:
        late.goes_on.set()
        delattr(agents, "take_leases")


def _settled(read: Callable[[], int]) -> int:
    """What it reads once it has read the same for a while."""
    ended = threading.Event()
    value = read()
    for _ in range(100):
        ended.wait(0.1)
        now = read()
        if now == value:
            return value
        value = now
    raise AssertionError("it never came to rest")
