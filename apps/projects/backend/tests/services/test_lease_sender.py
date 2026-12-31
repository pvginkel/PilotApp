"""When the list of the leases goes to Agents, and what becomes of them where it can't, or
where an app ends on the way. The apps are whole ones, with no controller."""

import threading
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from typing import Any, Literal

import pytest
from flask import Flask
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session

from app.agents.calls import LeasesAnswer
from app.agents.models import LeaseHolder
from app.database import scoped_session
from app.models import Item, LeaseRegistration, Project
from app.models import Session as AgentSession
from app.models.reference import SessionState
from app.services.container import ServiceContainer
from app.services.controller_problems import ControllerUnreachable
from app.services.lease_sender import EVERY_SECONDS, HOLDER, LEASES, LeaseSender
from tests.support.agents import no_answer, unanswered
from tests.support.app_runs import AppRun, AppRuns
from tests.support.environments import invented_project
from tests.support.leases import (
    KEPT_RUNNING,
    RESERVED,
    On,
    Record,
    by_reason,
    leases,
    registered,
)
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


def _held(container: ServiceContainer) -> dict[str, On]:
    """What Agents has."""
    with scoped_session(container) as db:
        return by_reason(leases(db))


def _registered(container: ServiceContainer) -> dict[str, On]:
    with scoped_session(container) as db:
        return by_reason(registered(db))


def _last_list(container: ServiceContainer) -> int:
    with scoped_session(container) as db:
        return db.get_one(LeaseHolder, HOLDER).last_list


def _wait_for(container: ServiceContainer, *titles: str) -> None:
    wait_until(lambda: _held(container).keys() == set(titles), f"Agents has {titles}")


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
        assert _held(container) == _registered(container)

        _stop(container)

        wait_until(
            lambda: _held(container) == {"badge": ("badge", RESERVED)}, "the stop there"
        )
        _done(container, "badge")
        _wait_for(container)
        assert _registered(container) == {}

    def test_what_changed_while_no_app_ran_is_there_at_the_next_start(
        self, app_runs: AppRuns
    ) -> None:
        run = app_runs.start(scheduler_tick_seconds=3600)
        _place(run.container, "badge")
        _wait_for(run.container, "badge")
        run.stop()
        with _on_its_own(run) as db:
            db.query(AgentSession).one().state_code = SessionState.STOPPED

        container = app_runs.start(scheduler_tick_seconds=3600).container

        wait_until(
            lambda: _held(container) == {"badge": ("badge", RESERVED)}, "the stop there"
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
        before = _last_list(container)
        lifecycle.fire_startup()
        reconciled(supervisor)
        wait_until(lambda: _last_list(container) > before, "the first lists")
        _settled(lambda: _last_list(container))
        # Nothing asks for this one: the sender follows no session here.
        _place(container, "badge")
        first = _last_list(container)

        seconds[0] += EVERY_SECONDS - 1
        assert _settled(lambda: _last_list(container)) == first
        seconds[0] += 1

        _wait_for(container, "badge")

    def test_an_app_that_never_started_sends_none(self, committed_app: Flask) -> None:
        container = committed_app.container
        before = _last_list(container)
        container.lease_sender().follow(container.session_maker())

        _place(container, "badge")

        assert (_held(container), _last_list(container)) == ({}, before)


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

        assert _held(container) == {}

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
        assert _held(container) == {"badge": ("badge", KEPT_RUNNING)}
        container.lease_sender().send()
        assert _held(container) == {"continued": ("badge", KEPT_RUNNING)}

    def test_what_cannot_be_read_is_not_sent_and_nothing_is_freed(
        self, container: ServiceContainer
    ) -> None:
        _place(container, "badge")
        container.lease_sender().send()
        before = _last_list(container)

        with _unreadable(container), pytest.raises(Exception, match="holds"):
            container.lease_sender().send()

        assert _held(container).keys() == {"badge"}
        assert _last_list(container) == before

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

        assert _registered(container).keys() == {"badge"}
        assert _held(container).keys() == ({"badge"} if arrived else set())
        assert container.lease_sender().send().taken
        assert _held(container).keys() == {"badge"}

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
                assert _held(container).keys() == {"badge"}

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
        assert _held(new.container).keys() == {"garden"}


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
        with _on_its_own(run) as db:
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

        with _on_its_own(run) as db:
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


@contextmanager
def _on_its_own(run: AppRun) -> Iterator[Session]:
    """A session on the database of an app that is over."""
    engine = create_engine(run._url)
    try:
        with Session(engine) as db:
            yield db
            db.commit()
    finally:
        engine.dispose()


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
