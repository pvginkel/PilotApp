"""A person's overrule of the week's usage halt (F135.2; DB Quota Overrule,
assertions 179 and 267): the allowance under the second limit, run-out at it,
made only while the week's halt holds and only as it offers, one at a time. And
one made ahead of the next halt, and taken back (F135.11; DB 710 to 712)."""

import threading
from collections.abc import Callable
from datetime import UTC, datetime, timedelta

import pytest
from dependency_injector import providers
from flask import Flask
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.database import scoped_session
from app.exceptions import InvalidOperationException, RecordNotFoundException
from app.models import QuotaOverrule, UsageReading, User, WindowShare
from app.models.reference import OverruleKind, UsageWindow, UserKind
from app.services.auth_service import AuthContext
from app.services.container import ServiceContainer
from app.services.controller_shapes import ControllerUsageReading
from app.services.usage_halts import overrule
from app.services.usage_service import UsageService
from tests.services.usage_halts.support import HALTS
from tests.support.locks import in_thread
from tests.support.supervisor import wait_until

ADA = AuthContext(
    subject="subject-ada", email=None, name="Ada Example", roles={"editor"}
)
"""The `person` fixture, signed in."""

BEN = AuthContext(
    subject="subject-ben", email=None, name="Ben Example", roles={"editor"}
)

NEWCOMER = AuthContext(
    subject="subject-newcomer", email=None, name="Nia Newcomer", roles={"editor"}
)
"""A person at their first sign-in, with no handle yet."""

ALLOWANCE = OverruleKind.ALLOWANCE
RUN_OUT = OverruleKind.RUN_OUT

RECEIVED_AT = datetime(2026, 10, 6, 18, tzinfo=UTC)


def _record(
    db: Session,
    *,
    week: float | None,
    five_hour: float | None = 0.1,
    stale: bool = False,
    received_at: datetime = RECEIVED_AT,
) -> UsageReading:
    """A Usage Reading, fresh unless `stale`, with a Window Share for each
    window given one."""
    reading = UsageReading(taken_at=received_at, received_at=received_at, stale=stale)
    db.add(reading)
    db.flush()
    for window, share in (
        (UsageWindow.SEVEN_DAY, week),
        (UsageWindow.FIVE_HOUR, five_hour),
    ):
        if share is not None:
            db.add(
                WindowShare(
                    reading_id=reading.id,
                    window_code=window,
                    share=share,
                    resets_at=RECEIVED_AT + timedelta(days=1),
                )
            )
    db.flush()
    return reading


class _Watcher:
    """The usage watcher, as an overrule made or taken back calls it."""

    def __init__(self) -> None:
        self.overruled_calls = 0
        self.preapproved_calls = 0

    def overruled(self) -> None:
        self.overruled_calls += 1

    def preapproved(self) -> None:
        self.preapproved_calls += 1


@pytest.fixture
def watcher(container: ServiceContainer) -> _Watcher:
    watcher = _Watcher()
    container.usage_watcher.override(providers.Object(watcher))
    return watcher


@pytest.fixture
def make(
    container: ServiceContainer, watcher: _Watcher
) -> Callable[..., QuotaOverrule]:
    """Make an overrule, uncommitted: a refusal leaves the test's rows."""

    def made(kind: OverruleKind, auth: AuthContext = ADA) -> QuotaOverrule:
        return container.quota_overrule_service().make(auth, kind)

    return made


class TestMake:
    def test_the_allowance_targets_the_share_plus_the_allowance_and_lifts_the_halt(
        self,
        container: ServiceContainer,
        session: Session,
        person: User,
        watcher: _Watcher,
    ) -> None:
        _record(session, week=0.91)
        before = datetime.now(UTC)

        with scoped_session(container):
            made = container.quota_overrule_service().make(ADA, ALLOWANCE)

        assert made.kind_code is ALLOWANCE
        assert made.target == 0.96
        assert made.made_by_user_id == person.id
        assert before <= made.made_at <= datetime.now(UTC)
        assert (made.took_hold_at, made.ended_at) == (made.made_at, None)
        assert overrule(session) is made
        assert container.usage_halts().holding(session) == ()
        # Told once the commit is done.
        assert (watcher.overruled_calls, watcher.preapproved_calls) == (1, 0)

    def test_nothing_is_told_before_the_commit(
        self,
        session: Session,
        person: User,
        watcher: _Watcher,
        make: Callable[..., QuotaOverrule],
    ) -> None:
        _record(session, week=0.91)

        make(ALLOWANCE)

        assert watcher.overruled_calls == 0

    @pytest.mark.parametrize("week", [0.95, 0.9799])
    def test_the_allowances_target_is_held_to_the_second_limit(
        self,
        session: Session,
        person: User,
        make: Callable[..., QuotaOverrule],
        week: float,
    ) -> None:
        _record(session, week=week)

        assert make(ALLOWANCE).target == 0.98

    @pytest.mark.parametrize("week", [0.98, 0.9999])
    def test_run_out_at_or_over_the_second_limit_has_no_target(
        self,
        session: Session,
        person: User,
        make: Callable[..., QuotaOverrule],
        week: float,
    ) -> None:
        _record(session, week=week)

        made = make(RUN_OUT)

        assert (made.kind_code, made.target) == (RUN_OUT, None)

    @pytest.mark.parametrize(
        ("week", "five_hour"),
        [(0.89, 0.1), (None, 0.1), (0.5, 0.9)],
        ids=["under-the-first-limit", "the-week-left-out", "the-five-hours-alone"],
    )
    def test_it_is_refused_while_the_weeks_halt_does_not_hold(
        self,
        session: Session,
        person: User,
        make: Callable[..., QuotaOverrule],
        week: float | None,
        five_hour: float,
    ) -> None:
        _record(session, week=week, five_hour=five_hour)

        with pytest.raises(InvalidOperationException) as refused:
            make(ALLOWANCE)

        assert refused.value.message == (
            "Cannot add the week's allowance because the week's halt does not hold"
        )

    @pytest.mark.parametrize(
        ("week", "kind", "operation"),
        [
            (1.0, RUN_OUT, "run out the week's quota"),
            (1.04, ALLOWANCE, "add the week's allowance"),
        ],
    )
    def test_it_is_refused_at_the_wall(
        self,
        session: Session,
        person: User,
        make: Callable[..., QuotaOverrule],
        week: float,
        kind: OverruleKind,
        operation: str,
    ) -> None:
        _record(session, week=week)

        with pytest.raises(InvalidOperationException) as refused:
            make(kind)

        assert refused.value.message == (
            f"Cannot {operation} because the week's share is at the wall, where "
            "no overrule is offered"
        )
        assert session.scalars(select(QuotaOverrule)).all() == []

    def test_it_is_refused_before_the_first_reading(
        self, person: User, make: Callable[..., QuotaOverrule]
    ) -> None:
        with pytest.raises(InvalidOperationException) as refused:
            make(RUN_OUT)

        assert refused.value.message == (
            "Cannot run out the week's quota because the week's halt does not hold"
        )

    def test_it_is_refused_while_another_holds(
        self,
        session: Session,
        person: User,
        make: Callable[..., QuotaOverrule],
    ) -> None:
        _record(session, week=0.91)
        make(ALLOWANCE)

        with pytest.raises(InvalidOperationException) as refused:
            make(ALLOWANCE)

        assert refused.value.message == (
            "Cannot add the week's allowance because an overrule holds already"
        )

    @pytest.mark.parametrize(
        ("week", "kind", "message"),
        [
            (
                0.98,
                ALLOWANCE,
                "Cannot add the week's allowance because the week's share is at "
                "the second limit, where only run-out is offered",
            ),
            (
                0.97,
                RUN_OUT,
                "Cannot run out the week's quota because the week's share is "
                "under the second limit, where the allowance is offered",
            ),
        ],
    )
    def test_the_kind_the_halt_does_not_offer_is_refused(
        self,
        session: Session,
        person: User,
        make: Callable[..., QuotaOverrule],
        week: float,
        kind: OverruleKind,
        message: str,
    ) -> None:
        _record(session, week=week)

        with pytest.raises(InvalidOperationException) as refused:
            make(kind)

        assert refused.value.message == message
        assert overrule(session) is None

    def test_a_caller_without_a_handle_is_refused(
        self, session: Session, make: Callable[..., QuotaOverrule]
    ) -> None:
        _record(session, week=0.91)

        with pytest.raises(InvalidOperationException) as refused:
            make(ALLOWANCE, NEWCOMER)

        assert refused.value.message == (
            "Cannot add the week's allowance because you have not chosen your "
            "handle yet"
        )


@pytest.fixture
def give(
    container: ServiceContainer, watcher: _Watcher
) -> Callable[..., QuotaOverrule]:
    """Make an overrule ahead of the halt at `halt`, uncommitted."""

    def given(
        kind: OverruleKind, halt: float = 0.9, auth: AuthContext = ADA
    ) -> QuotaOverrule:
        return container.quota_overrule_service().make_ahead(auth, kind, halt)

    return given


class TestMakeAhead:
    @pytest.mark.parametrize(("kind", "target"), [(ALLOWANCE, 0.95), (RUN_OUT, None)])
    def test_it_waits_its_target_counted_from_the_halts_share(
        self,
        container: ServiceContainer,
        session: Session,
        person: User,
        watcher: _Watcher,
        kind: OverruleKind,
        target: float | None,
    ) -> None:
        _record(session, week=0.37)
        before = datetime.now(UTC)

        with scoped_session(container):
            made = container.quota_overrule_service().make_ahead(ADA, kind, 0.9)
            # Nothing is told before the commit.
            assert watcher.preapproved_calls == 0

        assert (made.kind_code, made.target) == (kind, target)
        assert made.made_by_user_id == person.id
        assert before <= made.made_at <= datetime.now(UTC)
        assert (made.took_hold_at, made.ended_at) == (None, None)
        assert overrule(session) is None
        assert (watcher.overruled_calls, watcher.preapproved_calls) == (0, 1)

    @pytest.mark.parametrize(("kind", "target"), [(ALLOWANCE, 0.98), (RUN_OUT, None)])
    def test_behind_an_allowance_that_holds_it_is_for_the_halt_at_its_target(
        self,
        session: Session,
        person: User,
        make: Callable[..., QuotaOverrule],
        give: Callable[..., QuotaOverrule],
        kind: OverruleKind,
        target: float | None,
    ) -> None:
        _record(session, week=0.9)
        holding = make(ALLOWANCE)

        made = give(kind, 0.95)

        assert (made.target, made.took_hold_at) == (target, None)
        assert overrule(session) is holding

    def test_behind_an_allowance_to_the_second_limit_it_is_run_out_alone(
        self,
        session: Session,
        person: User,
        make: Callable[..., QuotaOverrule],
        give: Callable[..., QuotaOverrule],
    ) -> None:
        _record(session, week=0.95)
        make(ALLOWANCE)

        with pytest.raises(InvalidOperationException) as refused:
            give(ALLOWANCE, 0.98)

        assert refused.value.message == (
            "Cannot pre-approve the week's allowance because the week's next halt "
            "is at the second limit, where only run-out is offered"
        )
        assert give(RUN_OUT, 0.98).target is None

    @pytest.mark.parametrize(
        ("first", "second"),
        [(ALLOWANCE, RUN_OUT), (RUN_OUT, ALLOWANCE), (ALLOWANCE, ALLOWANCE)],
    )
    def test_one_given_takes_the_place_of_the_one_that_waits(
        self,
        session: Session,
        person: User,
        give: Callable[..., QuotaOverrule],
        first: OverruleKind,
        second: OverruleKind,
    ) -> None:
        _record(session, week=0.37)
        gave_way = give(first)

        made = give(second)

        assert (gave_way.took_hold_at, gave_way.ended_at) == (None, made.made_at)
        ahead = HALTS.ahead(session)
        assert ahead is not None and ahead.given is made

    @pytest.mark.parametrize(
        ("kind", "operation"),
        [
            (ALLOWANCE, "pre-approve the week's allowance"),
            (RUN_OUT, "pre-approve running out the week's quota"),
        ],
    )
    def test_it_is_refused_once_the_weeks_halt_holds(
        self,
        session: Session,
        person: User,
        give: Callable[..., QuotaOverrule],
        kind: OverruleKind,
        operation: str,
    ) -> None:
        _record(session, week=0.91)

        with pytest.raises(InvalidOperationException) as refused:
            give(kind)

        assert refused.value.message == (
            f"Cannot {operation} because the week's halt holds"
        )
        assert session.scalars(select(QuotaOverrule)).all() == []

    def test_it_is_refused_while_the_quota_is_being_run_out(
        self,
        session: Session,
        person: User,
        make: Callable[..., QuotaOverrule],
        give: Callable[..., QuotaOverrule],
    ) -> None:
        _record(session, week=0.98)
        make(RUN_OUT)

        with pytest.raises(InvalidOperationException) as refused:
            give(RUN_OUT, 0.98)

        assert refused.value.message == (
            "Cannot pre-approve running out the week's quota because the week's "
            "quota is being run out already"
        )

    @pytest.mark.parametrize("reading", ["none", "the-week-left-out", "its-week-reset"])
    def test_it_is_refused_where_no_reading_shows_the_weeks_share(
        self,
        session: Session,
        person: User,
        give: Callable[..., QuotaOverrule],
        reading: str,
    ) -> None:
        if reading == "the-week-left-out":
            _record(session, week=None)
        if reading == "its-week-reset":
            _record(
                session,
                week=0.37,
                stale=True,
                received_at=datetime.now(UTC) - timedelta(days=1, minutes=1),
            )

        with pytest.raises(InvalidOperationException) as refused:
            give(ALLOWANCE)

        assert refused.value.message == (
            "Cannot pre-approve the week's allowance because no reading shows the "
            "week's share as it stands"
        )

    def test_it_is_refused_for_a_halt_that_moved(
        self,
        session: Session,
        person: User,
        make: Callable[..., QuotaOverrule],
        give: Callable[..., QuotaOverrule],
    ) -> None:
        """Drawn for the halt at the first limit, pressed once the halt came
        and an allowance lifted it."""
        _record(session, week=0.9)
        make(ALLOWANCE)

        with pytest.raises(InvalidOperationException) as refused:
            give(ALLOWANCE, 0.9)

        assert refused.value.message == (
            "Cannot pre-approve the week's allowance because the week's next halt "
            "is at 95%, not at 90%"
        )

    def test_a_reading_not_yet_decided_on_is_decided_first(
        self,
        session: Session,
        person: User,
        make: Callable[..., QuotaOverrule],
        give: Callable[..., QuotaOverrule],
    ) -> None:
        """The reading took the allowance to its target and the one that
        waited took over: the halt it was for is past."""
        _record(session, week=0.9)
        holding = make(ALLOWANCE)
        given = give(ALLOWANCE, 0.95)
        received_at = datetime.now(UTC)
        _record(session, week=0.95, received_at=received_at)

        with pytest.raises(InvalidOperationException) as refused:
            give(RUN_OUT, 0.95)

        assert refused.value.message == (
            "Cannot pre-approve running out the week's quota because the week's "
            "next halt is at 98%, not at 95%"
        )
        assert holding.ended_at is not None
        assert (given.took_hold_at, given.ended_at) == (received_at, None)

    def test_a_caller_without_a_handle_is_refused(
        self, session: Session, give: Callable[..., QuotaOverrule]
    ) -> None:
        _record(session, week=0.37)

        with pytest.raises(InvalidOperationException) as refused:
            give(ALLOWANCE, auth=NEWCOMER)

        assert refused.value.message == (
            "Cannot pre-approve the week's allowance because you have not chosen "
            "your handle yet"
        )


class TestTakeBack:
    @pytest.fixture
    def take_back(
        self, container: ServiceContainer, watcher: _Watcher
    ) -> Callable[..., None]:
        def taken(made: QuotaOverrule, auth: AuthContext = ADA) -> None:
            container.quota_overrule_service().take_back(auth, made.id)

        return taken

    def test_whoever_wants_takes_back_the_one_that_waits(
        self,
        container: ServiceContainer,
        session: Session,
        person: User,
        watcher: _Watcher,
        give: Callable[..., QuotaOverrule],
    ) -> None:
        session.add(
            User(
                kind_code=UserKind.PERSON,
                subject=BEN.subject,
                handle="ben",
                name="Ben Example",
                avatar_slot=2,
            )
        )
        _record(session, week=0.37)
        given = give(ALLOWANCE)
        before = datetime.now(UTC)

        with scoped_session(container):
            container.quota_overrule_service().take_back(BEN, given.id)

        assert given.took_hold_at is None
        assert given.ended_at is not None and given.ended_at >= before
        ahead = HALTS.ahead(session)
        assert ahead is not None and ahead.given is None
        assert watcher.preapproved_calls == 1

    def test_the_allowance_it_waits_behind_goes_on(
        self,
        session: Session,
        person: User,
        make: Callable[..., QuotaOverrule],
        give: Callable[..., QuotaOverrule],
        take_back: Callable[..., None],
    ) -> None:
        _record(session, week=0.9)
        holding = make(ALLOWANCE)
        given = give(RUN_OUT, 0.95)

        take_back(given)

        assert overrule(session) is holding
        assert given.ended_at is not None

    def test_one_that_took_hold_is_refused(
        self,
        session: Session,
        person: User,
        give: Callable[..., QuotaOverrule],
        take_back: Callable[..., None],
    ) -> None:
        """At the reading that brings its halt, whether the watcher came to
        that reading or not."""
        _record(session, week=0.37)
        given = give(ALLOWANCE)
        _record(session, week=0.9, received_at=datetime.now(UTC))

        for _ in range(2):
            with pytest.raises(InvalidOperationException) as refused:
                take_back(given)

            assert refused.value.message == (
                "Cannot take back the pre-approval because it has taken hold"
            )
        assert overrule(session) is given
        assert given.ended_at is None

    def test_one_made_while_the_halt_held_is_refused(
        self,
        session: Session,
        person: User,
        make: Callable[..., QuotaOverrule],
        take_back: Callable[..., None],
    ) -> None:
        _record(session, week=0.91)
        made = make(ALLOWANCE)

        with pytest.raises(InvalidOperationException) as refused:
            take_back(made)

        assert refused.value.message == (
            "Cannot take back the pre-approval because it has taken hold"
        )
        assert made.ended_at is None

    @pytest.mark.parametrize("why", ["taken back", "gave way", "lapsed"])
    def test_one_that_ended_is_refused_and_the_one_given_since_stays(
        self,
        session: Session,
        person: User,
        give: Callable[..., QuotaOverrule],
        take_back: Callable[..., None],
        why: str,
    ) -> None:
        _record(session, week=0.37)
        ended = give(ALLOWANCE)
        if why == "taken back":
            take_back(ended)
        if why == "lapsed":
            _record(session, week=0.02, received_at=datetime.now(UTC))
            HALTS.decide(session)
        since = give(RUN_OUT)

        with pytest.raises(InvalidOperationException) as refused:
            take_back(ended)

        assert refused.value.message == (
            "Cannot take back the pre-approval because it waits no longer"
        )
        assert since.ended_at is None

    def test_an_id_of_none_is_not_found(
        self, container: ServiceContainer, person: User, watcher: _Watcher
    ) -> None:
        with pytest.raises(RecordNotFoundException) as refused:
            container.quota_overrule_service().take_back(ADA, 4040)

        assert refused.value.message == "Quota overrule 4040 was not found"

    def test_a_caller_without_a_handle_is_refused(
        self,
        session: Session,
        person: User,
        give: Callable[..., QuotaOverrule],
        take_back: Callable[..., None],
    ) -> None:
        _record(session, week=0.37)
        given = give(ALLOWANCE)

        with pytest.raises(InvalidOperationException) as refused:
            take_back(given, NEWCOMER)

        assert refused.value.message == (
            "Cannot take back the pre-approval because you have not chosen your "
            "handle yet"
        )
        assert given.ended_at is None


def _waiting_on(container: ServiceContainer, table: str) -> int:
    # A session of its own: the caller may be inside a `scoped_session`.
    db: Session = container.session_maker()()
    try:
        return (
            db.scalar(
                text(
                    "SELECT count(*) FROM pg_locks l JOIN pg_class c"
                    " ON c.oid = l.relation"
                    " WHERE c.relname = :table AND NOT l.granted"
                ),
                {"table": table},
            )
            or 0
        )
    finally:
        db.close()


@pytest.fixture
def committed(committed_app: Flask) -> ServiceContainer:
    """A container on a database of its own, with Ada and the week halted at
    0.91, committed, and the watcher a stand-in."""
    container: ServiceContainer = committed_app.container
    container.usage_watcher.override(providers.Object(_Watcher()))
    with scoped_session(container) as db:
        db.add(
            User(
                kind_code=UserKind.PERSON,
                subject=ADA.subject,
                handle="ada",
                name="Ada Example",
                avatar_slot=1,
            )
        )
        _record(db, week=0.91)
    return container


class TestConcurrentMakes:
    def test_of_two_at_once_one_is_made_and_the_other_refused(
        self, committed: ServiceContainer
    ) -> None:
        """And no overrule is made ahead of the next halt, whose button the
        second press never was."""
        refusals: list[str] = []

        def make() -> None:
            try:
                with scoped_session(committed):
                    committed.quota_overrule_service().make(ADA, ALLOWANCE)
            except InvalidOperationException as refused:
                refusals.append(refused.message)

        holder: Session = committed.session_maker()()
        holder.execute(text("LOCK TABLE quota_overrules IN SHARE ROW EXCLUSIVE MODE"))
        threads = [threading.Thread(target=make) for _ in range(2)]
        try:
            for thread in threads:
                thread.start()
            wait_until(
                lambda: _waiting_on(committed, "quota_overrules") == 2, "both waiting"
            )
        finally:
            holder.rollback()
            holder.close()
        for thread in threads:
            thread.join()

        assert refusals == [
            "Cannot add the week's allowance because an overrule holds already"
        ]
        with scoped_session(committed) as db:
            assert db.scalar(select(func.count()).select_from(QuotaOverrule)) == 1

    def test_no_reading_comes_between_a_press_and_its_commit(
        self, committed: ServiceContainer
    ) -> None:
        """The reading recorded meanwhile waits for the press, and is received
        after it was made: a drop it shows lapses it (DB 712)."""
        usage = UsageService(container=committed)
        with scoped_session(committed) as db:
            _record(db, week=0.37)

        def receive() -> None:
            usage.receive(
                ControllerUsageReading.model_validate(
                    {
                        "takenAt": datetime.now(UTC).isoformat(),
                        "stale": False,
                        "staleReason": None,
                        "windows": [
                            {
                                "window": "seven_day",
                                "share": 0.02,
                                "resetsAt": datetime.now(UTC).isoformat(),
                            }
                        ],
                    }
                )
            )

        with scoped_session(committed):
            given = committed.quota_overrule_service().make_ahead(ADA, ALLOWANCE, 0.9)
            received = in_thread(receive)
            wait_until(
                lambda: _waiting_on(committed, "usage_readings") == 1, "it waiting"
            )
        received.result()

        with scoped_session(committed) as db:
            assert committed.usage_halts().decide(db) is True
            assert db.get_one(QuotaOverrule, given.id).ended_at is not None
