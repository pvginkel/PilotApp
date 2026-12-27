"""An overrule made ahead of the week's next halt, a pre-approval (F135.11; DB 710 to 712): what may
be made ahead, and for which halt; its taking hold in the halt's place, the halt lifted from the
reading's commit on; its end, unused; and what it does to when a halt began (DB 266) and to the
week's halt's notification (DB 642)."""

from datetime import datetime, timedelta

import pytest
from flask import Flask
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.app_config import HaltSetting
from app.database import scoped_session
from app.models import QuotaOverrule, User
from app.models.reference import OverruleKind, UserKind
from app.services.container import ServiceContainer
from app.services.usage_halts import Ahead, Offer, overrule
from tests.services.usage_halts.support import (
    FIVE_HOUR,
    HALTS,
    RECEIVED_AT,
    WEEK,
    WEEK_RESETS_AT,
    _Clock,
    _halts,
    _overrule,
    _record,
)
from tests.support.locks import in_thread, lock_waits
from tests.support.supervisor import wait_until

ALLOWANCE = OverruleKind.ALLOWANCE


RUN_OUT = OverruleKind.RUN_OUT


MINUTE = timedelta(minutes=1)


def _at(minutes: float) -> datetime:
    return RECEIVED_AT + minutes * MINUTE


def _ended(made: QuotaOverrule) -> tuple[bool, bool]:
    """Whether the overrule took hold, and whether it ended."""
    return made.took_hold_at is not None, made.ended_at is not None


class TestAhead:
    """What may be made ahead now, and of which halt (DB 710)."""

    @pytest.mark.parametrize("week", [0.0, 0.37, 0.8999])
    def test_the_next_halt_is_at_the_first_limit(
        self, session: Session, week: float
    ) -> None:
        _record(session, week=week)

        assert HALTS.ahead(session) == Ahead(
            0.9, (Offer(ALLOWANCE, 0.95), Offer(RUN_OUT, None)), None
        )

    @pytest.mark.parametrize(
        ("target", "offers"),
        [
            # 98%, the second limit: 100% held to it.
            (0.95, (Offer(ALLOWANCE, 0.98), Offer(RUN_OUT, None))),
            (0.92, (Offer(ALLOWANCE, 0.97), Offer(RUN_OUT, None))),
            # At the second limit run-out is all there is.
            (0.98, (Offer(RUN_OUT, None),)),
        ],
    )
    def test_while_an_allowance_holds_it_is_at_its_target(
        self,
        session: Session,
        person: User,
        target: float,
        offers: tuple[Offer, ...],
    ) -> None:
        _record(session, week=0.91)
        _overrule(session, person, target=target)

        assert HALTS.ahead(session) == Ahead(target, offers, None)

    def test_the_one_that_waits_is_the_one_given(
        self, session: Session, person: User
    ) -> None:
        _record(session, week=0.91)
        _overrule(session, person, target=0.95)
        given = _overrule(session, person, target=0.98, ahead=True)

        ahead = HALTS.ahead(session)

        assert ahead is not None and ahead.given is given

    def test_none_while_the_weeks_halt_holds(self, session: Session) -> None:
        _record(session, week=0.9)

        assert HALTS.ahead(session) is None

    def test_none_while_the_quota_is_being_run_out(
        self, session: Session, person: User
    ) -> None:
        _record(session, week=0.98)
        _overrule(session, person, kind=RUN_OUT, target=None)

        assert HALTS.ahead(session) is None

    def test_none_before_the_first_reading(self, session: Session) -> None:
        assert HALTS.ahead(session) is None

    def test_none_where_the_reading_leaves_the_week_out(self, session: Session) -> None:
        _record(session, week=0.37)
        _record(session, five_hour=0.2, received_at=_at(10))

        assert HALTS.ahead(session) is None

    @pytest.mark.parametrize(
        ("stale", "past_reset", "offered"),
        [
            (True, timedelta(seconds=59), True),
            (True, MINUTE, False),
            # A fresh reading decides, whatever the clock.
            (False, MINUTE, True),
        ],
    )
    def test_none_once_a_stale_readings_week_counts_as_reset(
        self,
        session: Session,
        clock: type[_Clock],
        stale: bool,
        past_reset: timedelta,
        offered: bool,
    ) -> None:
        _record(session, week=0.37, stale=stale)
        clock.at = WEEK_RESETS_AT + past_reset

        assert (HALTS.ahead(session) is not None) is offered

    def test_the_five_hours_halt_keeps_none_from_being_made(
        self, session: Session
    ) -> None:
        _record(session, week=0.37, five_hour=0.8)

        assert HALTS.holding(session) == (FIVE_HOUR,)
        assert HALTS.ahead(session) is not None


class TestTakingHold:
    """The one that waits at the reading that would bring its halt (DB 712)."""

    @pytest.mark.parametrize(
        ("kind", "target", "week"),
        [
            (ALLOWANCE, 0.95, 0.9),
            (ALLOWANCE, 0.95, 0.9499),
            (RUN_OUT, None, 0.9),
            (RUN_OUT, None, 0.9999),
        ],
    )
    def test_it_takes_hold_in_the_halts_place(
        self,
        session: Session,
        person: User,
        kind: OverruleKind,
        target: float | None,
        week: float,
    ) -> None:
        _record(session, week=0.37)
        given = _overrule(session, person, kind=kind, target=target, ahead=True)
        _record(session, week=week, received_at=_at(20))

        assert HALTS.decide(session) is True

        assert (given.took_hold_at, given.ended_at) == (_at(20), None)
        assert overrule(session) is given
        assert HALTS.holding(session) == ()

    @pytest.mark.parametrize("week_halt", list(HaltSetting))
    def test_the_halt_does_not_hold_between_the_readings_commit_and_the_decision(
        self, session: Session, person: User, week_halt: HaltSetting
    ) -> None:
        """Whoever asks then, the gate, a turn's end, the halt file's sweep,
        the hard stop or the conditions, hears what holds after it."""
        halts = _halts(week_halt=week_halt)
        _record(session, week=0.37)
        given = _overrule(session, person, target=0.95, ahead=True)
        _record(session, week=0.92, received_at=_at(20))

        def asked() -> list[object]:
            return [
                halts.holding(session),
                halts.halted(session),
                halts.stopping(session),
                halts.halts(session),
                halts.offer(session),
                halts.week_halt_stands(session),
            ]

        before = asked()

        assert before == [(), None, False, [], None, False]
        assert given.took_hold_at is None
        halts.decide(session)
        assert asked() == before

    def test_the_five_hours_halt_holds_beside_it(
        self, session: Session, person: User
    ) -> None:
        _record(session, week=0.37)
        _overrule(session, person, target=0.95, ahead=True)
        _record(session, week=0.92, five_hour=0.8, received_at=_at(20))

        assert HALTS.holding(session) == (FIVE_HOUR,)
        HALTS.decide(session)
        assert HALTS.holding(session) == (FIVE_HOUR,)

    def test_behind_an_allowance_it_takes_over_at_its_target(
        self, session: Session, person: User
    ) -> None:
        """One decision: the one that holds ends, and the one that waits takes
        hold."""
        _record(session, week=0.91)
        holding = _overrule(session, person, target=0.95)
        given = _overrule(session, person, target=0.98, ahead=True)
        _record(session, week=0.94, received_at=_at(20))
        assert HALTS.decide(session) is False

        _record(session, week=0.95, received_at=_at(30))
        assert HALTS.holding(session) == ()
        assert HALTS.decide(session) is True

        assert holding.ended_at is not None
        assert (given.took_hold_at, given.ended_at) == (_at(30), None)
        assert HALTS.holding(session) == ()

    def test_once_it_holds_it_ends_as_any_overrule(
        self, session: Session, person: User
    ) -> None:
        _record(session, week=0.37)
        given = _overrule(session, person, target=0.95, ahead=True)
        _record(session, week=0.9, received_at=_at(20))
        HALTS.decide(session)
        assert HALTS.decide(session) is False

        _record(session, week=0.95, received_at=_at(30))
        HALTS.decide(session)

        assert given.ended_at is not None
        [halt] = HALTS.halts(session)
        # The halt it lifted holds again at its end, its next offer from the
        # share as it stands.
        assert (halt.since, halt.offer) == (given.ended_at, Offer(ALLOWANCE, 0.98))

    @pytest.mark.parametrize(
        ("kind", "target", "week"),
        [(ALLOWANCE, 0.95, 0.95), (ALLOWANCE, 0.95, 0.97), (RUN_OUT, None, 1.0)],
    )
    def test_a_reading_at_or_over_its_target_ends_it_unused_and_the_halt_holds(
        self,
        session: Session,
        person: User,
        kind: OverruleKind,
        target: float | None,
        week: float,
    ) -> None:
        _record(session, week=0.37)
        given = _overrule(session, person, kind=kind, target=target, ahead=True)
        _record(session, week=week, received_at=_at(20))
        assert HALTS.holding(session) == (WEEK,)

        assert HALTS.decide(session) is True

        assert _ended(given) == (False, True)
        [halt] = HALTS.halts(session)
        # At the reading, not at the end of one that never held.
        assert (halt.window, halt.since) == (WEEK, _at(20))
        assert HALTS.week_halt_stands(session) is True

    def test_a_reading_past_both_targets_ends_both_and_the_halt_holds(
        self, session: Session, person: User
    ) -> None:
        _record(session, week=0.91)
        holding = _overrule(session, person, target=0.95)
        given = _overrule(session, person, target=0.98, ahead=True)
        _record(session, week=0.99, received_at=_at(20))

        assert HALTS.decide(session) is True

        assert (_ended(holding), _ended(given)) == ((True, True), (False, True))
        [halt] = HALTS.halts(session)
        assert halt.since == holding.ended_at

    @pytest.mark.parametrize("behind", [False, True])
    def test_it_waits_while_no_halt_comes(
        self, session: Session, person: User, behind: bool
    ) -> None:
        _record(session, week=0.91 if behind else 0.37)
        if behind:
            _overrule(session, person, target=0.95)
        given = _overrule(session, person, target=0.98, ahead=True)
        _record(session, week=0.94 if behind else 0.89, received_at=_at(20))

        assert HALTS.decide(session) is False

        assert _ended(given) == (False, False)


class TestLapse:
    """The one that waits at a drop and at a stale week's reset (DB 712)."""

    @pytest.mark.parametrize(
        ("before", "after"),
        [(0.7, 0.02), (0.7, 0.4), (0.7, 0.69)],
        ids=["the-weeks-reset", "credits-added", "a-little-lower"],
    )
    def test_a_lower_share_lapses_it(
        self, session: Session, person: User, before: float, after: float
    ) -> None:
        _record(session, week=before)
        given = _overrule(session, person, target=0.95, ahead=True)
        _record(session, week=after, received_at=_at(20))

        assert HALTS.decide(session) is True

        assert _ended(given) == (False, True)
        assert HALTS.ahead(session) == Ahead(
            0.9, (Offer(ALLOWANCE, 0.95), Offer(RUN_OUT, None)), None
        )

    def test_it_lapses_with_the_allowance_it_waits_behind(
        self, session: Session, person: User
    ) -> None:
        _record(session, week=0.94)
        holding = _overrule(session, person, target=0.95)
        given = _overrule(session, person, target=0.98, ahead=True)
        _record(session, week=0.92, received_at=_at(20))

        assert HALTS.decide(session) is True

        assert (_ended(holding), _ended(given)) == ((True, True), (False, True))
        # The share still over the first limit, and none to take its place.
        assert HALTS.holding(session) == (WEEK,)

    def test_one_given_after_a_drop_is_not_lapsed_by_it(
        self, session: Session, person: User
    ) -> None:
        _record(session, week=0.7)
        _record(session, week=0.4, received_at=_at(1))
        given = _overrule(session, person, target=0.95, made_at=_at(2), ahead=True)

        assert HALTS.decide(session) is False

        assert _ended(given) == (False, False)

    @pytest.mark.parametrize(
        ("past_reset", "lapsed"),
        [(timedelta(seconds=59), False), (MINUTE, True)],
    )
    @pytest.mark.parametrize("behind", [False, True])
    def test_a_stale_week_a_minute_past_its_reset_lapses_it(
        self,
        session: Session,
        clock: type[_Clock],
        person: User,
        past_reset: timedelta,
        lapsed: bool,
        behind: bool,
    ) -> None:
        _record(session, week=0.91 if behind else 0.37, stale=True)
        if behind:
            _overrule(session, person, target=0.95)
        given = _overrule(session, person, target=0.98, ahead=True)
        clock.at = WEEK_RESETS_AT + past_reset

        assert HALTS.decide(session) is lapsed

        assert _ended(given) == (False, lapsed)
        assert HALTS.holding(session) == ()

    @pytest.mark.parametrize(
        ("five_hour", "answer"),
        [(0.2, None), (None, {"note": "Heron"})],
        ids=["the-week-left-out", "no-figures"],
    )
    def test_a_reading_without_the_weeks_share_leaves_it(
        self,
        session: Session,
        person: User,
        five_hour: float | None,
        answer: dict[str, str] | None,
    ) -> None:
        _record(session, week=0.7)
        given = _overrule(session, person, target=0.95, ahead=True)
        _record(session, five_hour=five_hour, answer=answer, received_at=_at(20))

        assert HALTS.decide(session) is False
        assert _ended(given) == (False, False)

        # Read past, a drop is one from the share before it.
        _record(session, week=0.6, received_at=_at(30))
        assert HALTS.decide(session) is True
        assert _ended(given) == (False, True)


class TestWeekHaltStands:
    """An overrule made ahead closes the notification of the halt before it, as
    any overrule does (DB 642)."""

    def test_one_given_after_a_halt_that_ended_closes_it(
        self, session: Session, person: User
    ) -> None:
        _record(session, week=0.92)
        _record(session, week=0.02, received_at=_at(20))
        assert _halts().week_halt_stands(session) is True

        _overrule(session, person, target=0.95, made_at=_at(25), ahead=True)

        assert _halts().week_halt_stands(session) is False

    @pytest.mark.parametrize("why", ["taken back", "lapsed"])
    def test_its_end_unused_leaves_it_closed_until_the_next_halt(
        self, session: Session, person: User, why: str
    ) -> None:
        _record(session, week=0.92)
        _record(session, week=0.3, received_at=_at(20))
        _overrule(
            session,
            person,
            target=0.95,
            made_at=_at(25),
            ended_at=_at(30),
            ahead=True,
        )
        if why == "lapsed":
            _record(session, week=0.02, received_at=_at(30))
        halts = _halts()

        assert halts.week_halt_stands(session) is False

        _record(session, week=0.93, received_at=_at(60))
        assert halts.week_halt_stands(session) is True

    def test_one_taken_back_while_an_allowance_holds_leaves_it_closed(
        self, session: Session, person: User
    ) -> None:
        """The latest overrule is then one whose end finds the share over the
        first limit, though the allowance lifts the halt."""
        _record(session, week=0.92)
        holding = _overrule(session, person, target=0.97, made_at=_at(5))
        _overrule(
            session,
            person,
            target=0.98,
            made_at=_at(10),
            ended_at=_at(15),
            ahead=True,
        )
        halts = _halts()
        assert halts.week_halt_stands(session) is False

        # The halt at the allowance's target is a new one, its notification too.
        _record(session, week=0.97, received_at=_at(30))
        assert halts.week_halt_stands(session) is False
        halts.decide(session)
        assert holding.ended_at is not None
        assert halts.holding(session) == (WEEK,)
        assert halts.week_halt_stands(session) is True


class TestSince:
    def test_the_end_of_one_that_never_held_moves_no_halts_beginning(
        self, session: Session, person: User
    ) -> None:
        """Its end comes after the reading that brings the halt."""
        _record(session, week=0.37)
        _overrule(
            session,
            person,
            target=0.95,
            ended_at=_at(21),
            ahead=True,
        )
        _record(session, week=0.96, received_at=_at(20))

        [halt] = HALTS.halts(session)

        assert halt.since == _at(20)


class TestDecisionsAtOnce:
    """Two decisions of one reading, as two processes make them in a roll."""

    def test_the_second_reads_what_the_first_wrote(self, committed_app: Flask) -> None:
        container: ServiceContainer = committed_app.container
        with scoped_session(container) as db:
            person = User(
                kind_code=UserKind.PERSON,
                subject="subject-ada",
                handle="ada",
                name="Ada Example",
                avatar_slot=1,
            )
            db.add(person)
            db.flush()
            _record(db, week=0.91)
            holding_id = _overrule(db, person, target=0.95).id
            given_id = _overrule(db, person, target=0.98, ahead=True).id
            _record(db, week=0.95, received_at=_at(20))

        def decide() -> bool:
            with scoped_session(container) as db:
                return HALTS.decide(db)

        holder: Session = container.session_maker()()
        holder.execute(text("LOCK TABLE quota_overrules IN SHARE ROW EXCLUSIVE MODE"))
        try:
            decisions = [in_thread(decide) for _ in range(2)]
            wait_until(lambda: lock_waits(container) == 2, "both waiting")
        finally:
            holder.rollback()
            holder.close()

        assert sorted(decision.result() for decision in decisions) == [False, True]
        with scoped_session(container) as db:
            assert _ended(db.get_one(QuotaOverrule, holding_id)) == (True, True)
            given = db.get_one(QuotaOverrule, given_id)
            assert (given.took_hold_at, given.ended_at) == (_at(20), None)
