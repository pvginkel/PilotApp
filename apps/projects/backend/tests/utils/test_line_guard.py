"""The line guard (app/utils/line_guard.py), watching this file's code: a statement
with tables of both sides of the line between Agents' side and the rest is a
crossing, however it is sent, and so is a transaction that has touched both, each
with what was sent and where; one in a function exempt is none, and to the suite's
guard one that a test puts together is none either."""

import threading
from collections.abc import Callable, Iterator
from contextlib import contextmanager

import pytest
from flask import Flask
from sqlalchemy import Engine, func, insert, select, text
from sqlalchemy.orm import Session, registry

from app.agents.models import EVENTS
from app.database import scoped_savepoint, scoped_session
from app.extensions import db
from app.models import FOLLOWED_APPS, User
from app.models.reference import UserKind
from app.utils.line_guard import LineGuard, read_exceptions
from tools.crossing_queries import functions
from tools.crossings import BACKEND, find_modules

_HERE = "tests/utils/test_line_guard.py"

EVENT = EVENTS.table.c
FOLLOWED = FOLLOWED_APPS.table.c


@contextmanager
def _guarding(guard: LineGuard) -> Iterator[LineGuard]:
    guard.install()
    try:
        yield guard
    finally:
        guard.uninstall()


@pytest.fixture
def guard() -> Iterator[LineGuard]:
    with _guarding(LineGuard(watched=(_HERE,), exempt=())) as guard:
        yield guard


@pytest.fixture
def engine(app: Flask) -> Engine:
    with app.app_context():
        return db.engine


def _user() -> User:
    return User(
        kind_code=UserKind.PERSON,
        subject="subject-ada",
        handle="ada",
        name="Ada Example",
        avatar_slot=1,
    )


def _joins(session: Session) -> None:
    session.execute(
        select(FOLLOWED.name).join(EVENTS.table, FOLLOWED.last_event == EVENT.id)
    ).all()


def _asks_within(session: Session) -> None:
    last = select(func.max(EVENT.id)).scalar_subquery()
    session.execute(select(FOLLOWED.name).where(FOLLOWED.last_event < last)).all()


def _sends_text(session: Session) -> None:
    session.execute(text("SELECT 1 FROM users, agents.app_events")).all()


def _sends_text_to_the_driver(session: Session) -> None:
    session.connection().exec_driver_sql("SELECT 1 FROM users, agents.app_events")


def _copies(session: Session) -> None:
    session.execute(
        insert(FOLLOWED_APPS.table).from_select(
            ["name", "last_event"], select(EVENT.kind, EVENT.id)
        )
    )


def _flushes(session: Session) -> None:
    user = _user()
    user.name = select(func.coalesce(func.max(EVENT.kind), "Ada")).scalar_subquery()
    session.add(user)
    session.flush()


class TestAStatement:
    @pytest.mark.parametrize(
        "send",
        [
            _joins,
            _asks_within,
            _sends_text,
            _sends_text_to_the_driver,
            _copies,
            _flushes,
        ],
    )
    def test_with_tables_of_both_sides_is_a_crossing(
        self, guard: LineGuard, session: Session, send: Callable[[Session], None]
    ) -> None:
        send(session)

        [crossing] = guard.drain()
        assert crossing.by == f"{_HERE}:{send.__name__}"
        [sent] = crossing.sent
        assert "agents.app_events" in sent.tables
        assert sent.tables & {"users", "followed_apps"}
        described = crossing.describe()
        assert described.startswith("A statement names tables of both sides of the")
        assert f"{_HERE}:{sent.stack[-1][1]} in {send.__name__}" in described
        assert described.endswith(sent.text)
        assert guard.drain() == []

    def test_of_one_side_is_none(self, guard: LineGuard, session: Session) -> None:
        session.scalars(select(User)).all()
        session.execute(select(EVENTS.table)).all()

        assert guard.drain() == []

    def test_in_a_function_exempt_is_none(self, session: Session) -> None:
        with _guarding(LineGuard((_HERE,), {f"{_HERE}:_joins"})) as guard:
            _joins(session)
            _copies(session)

        assert [crossing.by for crossing in guard.drain()] == [f"{_HERE}:_copies"]

    def test_that_a_test_sends_is_none_to_the_suites_guard(
        self, session: Session
    ) -> None:
        with _guarding(LineGuard()) as guard:
            _joins(session)
        assert guard.drain() == []

        with _guarding(LineGuard(watched=None)) as guard:
            _joins(session)
        assert len(guard.drain()) == 1


def _reads_a_user(session: Session) -> None:
    session.scalars(select(User)).all()


def _saves_an_event(session: Session) -> None:
    EVENTS.save(session, "tree_felled", {"tree": "oak"})


def _touches_both(session: Session) -> None:
    _reads_a_user(session)
    _saves_an_event(session)
    _saves_an_event(session)


class _Felled:
    """An event, as a row that a session flushes."""

    def __init__(self) -> None:
        self.kind = "tree_felled"
        self.data = {"tree": "oak"}


@pytest.fixture
def felled() -> Iterator[Callable[[], object]]:
    mapped = registry()
    mapped.map_imperatively(_Felled, EVENTS.table)
    try:
        yield _Felled
    finally:
        mapped.dispose()


class TestATransaction:
    def test_that_has_touched_both_sides_is_a_crossing(
        self, guard: LineGuard, engine: Engine
    ) -> None:
        with Session(engine) as session:
            _touches_both(session)

        [crossing] = guard.drain()
        assert crossing.by == f"{_HERE}:_touches_both"
        of_the_rest, of_agents = crossing.sent
        assert of_the_rest.tables == {"users"}
        assert all(name.startswith("agents.") for name in of_agents.tables)
        described = crossing.describe()
        assert described.startswith("One transaction has touched tables of both sides")
        assert " in _reads_a_user" in described
        assert " in _saves_an_event" in described

    def test_whose_flush_writes_both_is_one(
        self, guard: LineGuard, engine: Engine, felled: Callable[[], object]
    ) -> None:
        def flushes(session: Session) -> None:
            session.flush()

        with Session(engine) as session:
            session.add_all([_user(), felled()])
            flushes(session)

        [crossing] = guard.drain()
        assert crossing.by.endswith(".<locals>.flushes")
        assert {name for sent in crossing.sent for name in sent.tables} == {
            "users",
            "agents.app_events",
        }

    def test_is_found_out_whichever_side_is_first_and_across_savepoints(
        self, guard: LineGuard, engine: Engine
    ) -> None:
        with Session(engine) as session:
            with scoped_savepoint(session):
                _saves_an_event(session)
            with scoped_savepoint(session):
                _reads_a_user(session)

        assert len(guard.drain()) == 1

    def test_where_no_function_has_a_hand_in_both_it_is_the_later_ones(
        self, engine: Engine
    ) -> None:
        """As a request's view and what its commit sends share none."""
        with _guarding(LineGuard(watched=None, exempt=())) as guard:
            with Session(engine) as session:
                for sends in (_reads_a_user, _saves_an_event):
                    thread = threading.Thread(target=sends, args=(session,))
                    thread.start()
                    thread.join()

        [crossing] = guard.drain()
        assert crossing.by == f"{_HERE}:_saves_an_event"

    def test_one_after_the_other_is_none(
        self, guard: LineGuard, engine: Engine
    ) -> None:
        with Session(engine) as session:
            _reads_a_user(session)
            session.commit()
            _saves_an_event(session)
            session.rollback()
            _reads_a_user(session)
        with engine.connect() as one, engine.connect() as other:
            one.execute(select(User)).all()
            other.execute(select(EVENTS.table)).all()

        assert guard.drain() == []

    def test_is_none_where_every_caller_has_the_tests_one(
        self, guard: LineGuard, session: Session
    ) -> None:
        _touches_both(session)

        assert guard.drain() == []

    def test_in_a_function_exempt_is_none_but_one_elsewhere_in_it_is(
        self, engine: Engine
    ) -> None:
        def another(session: Session) -> None:
            _reads_a_user(session)

        exempt = {f"{_HERE}:_touches_both"}
        with (
            _guarding(LineGuard((_HERE,), exempt)) as guard,
            Session(engine) as session,
        ):
            _touches_both(session)
            another(session)

        [crossing] = guard.drain()
        assert crossing.by.endswith(
            ".test_in_a_function_exempt_is_none_but_one_elsewhere_in_it_is"
        )

    def test_is_found_out_behind_one_that_is_let_be(self, engine: Engine) -> None:
        def another(session: Session) -> None:
            _reads_a_user(session)
            _saves_an_event(session)

        def exempt(session: Session) -> None:
            _touches_both(session)
            another(session)

        let_be = {f"{_HERE}:{exempt.__qualname__}", f"{_HERE}:_touches_both"}
        with (
            _guarding(LineGuard((_HERE,), let_be)) as guard,
            Session(engine) as session,
        ):
            exempt(session)

        [crossing] = guard.drain()
        assert crossing.by == f"{_HERE}:{another.__qualname__}"

    def test_that_a_test_puts_together_is_none_to_the_suites_guard(
        self,
        committed_app: Flask,
        line_guard: LineGuard,
        felled: Callable[[], object],
    ) -> None:
        """What it leaves to its end is sent by the app's own code."""
        with scoped_session(committed_app.container) as session:
            session.add_all([_user(), felled()])

        assert line_guard.drain() == []


def test_uninstalled_it_keeps_none(session: Session) -> None:
    guard = LineGuard(watched=None)
    guard.install()
    guard.uninstall()

    _joins(session)

    assert guard.drain() == []


def test_whom_the_list_names_is_a_function_of_the_app() -> None:
    assert read_exceptions() <= functions(BACKEND, find_modules(BACKEND))
