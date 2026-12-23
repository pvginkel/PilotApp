"""The week's usage as the usage ring shows it (F196.2): its share, and where the work next stops, the
ring's notch, in each of its cases."""

from datetime import datetime, timedelta

import pytest
from sqlalchemy.orm import Session

from app.models import User
from app.models.reference import OverruleKind
from tests.services.usage_halts.support import (
    HALTS,
    RECEIVED_AT,
    WEEK_RESETS_AT,
    _Clock,
    _overrule,
    _record,
)

ALLOWANCE = OverruleKind.ALLOWANCE

RUN_OUT = OverruleKind.RUN_OUT

MINUTE = timedelta(minutes=1)


def _at(minutes: float) -> datetime:
    return RECEIVED_AT + minutes * MINUTE


class TestShare:
    def test_none_before_the_first_reading(self, session: Session) -> None:
        week = HALTS.week(session)

        assert (week.share, week.stops_at) == (None, 0.9)
        assert (week.usage, week.ahead) == (None, None)

    @pytest.mark.parametrize("share", [0.0, 0.37, 0.95, 1.02])
    def test_the_latest_readings_whether_a_halt_holds_or_not(
        self, session: Session, share: float
    ) -> None:
        _record(session, week=0.36)
        _record(session, week=share, five_hour=0.8, received_at=_at(10))

        assert HALTS.week(session).share == share

    def test_a_reading_without_figures_is_passed_over(self, session: Session) -> None:
        _record(session, week=0.37)
        _record(session, stale=True, received_at=_at(10), answer={"note": "Heron"})

        week = HALTS.week(session)

        assert week.share == 0.37
        assert week.usage is not None
        assert week.usage.stale is False

    def test_none_where_the_reading_leaves_the_week_out(self, session: Session) -> None:
        _record(session, week=0.37)
        _record(session, five_hour=0.2, received_at=_at(10))

        assert HALTS.week(session).share is None

    @pytest.mark.parametrize(
        ("stale", "past_reset", "share"),
        [
            (True, timedelta(seconds=59), 0.37),
            (True, MINUTE, None),
            (False, MINUTE, 0.37),
        ],
    )
    def test_a_stale_readings_stands_until_its_week_counts_as_reset(
        self,
        session: Session,
        clock: type[_Clock],
        stale: bool,
        past_reset: timedelta,
        share: float | None,
    ) -> None:
        _record(session, week=0.37, stale=stale)
        clock.at = WEEK_RESETS_AT + past_reset

        assert HALTS.week(session).share == share


class TestStopsAt:
    """The ring's notch; None is none."""

    @pytest.mark.parametrize("share", [0.37, 0.8999])
    def test_at_the_first_limit(self, session: Session, share: float) -> None:
        _record(session, week=share)

        assert HALTS.week(session).stops_at == 0.9

    @pytest.mark.parametrize("share", [0.9, 0.93, 1.0])
    def test_at_the_first_limit_while_the_weeks_halt_holds(
        self, session: Session, person: User, share: float
    ) -> None:
        """An allowance that ended before it moves it no more."""
        _overrule(session, person, target=0.95, made_at=_at(-20), ended_at=_at(-10))
        _record(session, week=share)

        assert HALTS.week(session).stops_at == 0.9

    def test_at_the_target_of_the_allowance_that_holds(
        self, session: Session, person: User
    ) -> None:
        _record(session, week=0.92)
        _overrule(session, person, target=0.97)

        assert HALTS.week(session).stops_at == 0.97

    @pytest.mark.parametrize("held", [False, True])
    def test_nowhere_while_the_quota_is_being_run_out(
        self, session: Session, person: User, held: bool
    ) -> None:
        """Made at the halt, or ahead of it and taken hold in its place."""
        _record(session, week=0.37 if held else 0.99)
        given = _overrule(session, person, kind=RUN_OUT, target=None, ahead=held)
        if held:
            _record(session, week=0.91, received_at=_at(20))
            HALTS.decide(session)
            assert given.took_hold_at is not None

        assert HALTS.week(session).stops_at is None

    @pytest.mark.parametrize(
        ("kind", "target"), [(ALLOWANCE, 0.95), (RUN_OUT, None)], ids=str
    )
    def test_the_one_made_ahead_moves_it_from_the_moment_it_is_given(
        self, session: Session, person: User, kind: OverruleKind, target: float | None
    ) -> None:
        _record(session, week=0.37)
        given = _overrule(session, person, kind=kind, target=target, ahead=True)
        waiting = HALTS.week(session).stops_at
        _record(session, week=0.91, received_at=_at(20))
        at_the_halt = HALTS.week(session).stops_at
        HALTS.decide(session)
        assert given.took_hold_at is not None

        assert (waiting, at_the_halt, HALTS.week(session).stops_at) == (target,) * 3

    @pytest.mark.parametrize(
        ("kind", "target"), [(ALLOWANCE, 0.98), (RUN_OUT, None)], ids=str
    )
    def test_one_that_waits_behind_an_allowance_moves_it_on(
        self, session: Session, person: User, kind: OverruleKind, target: float | None
    ) -> None:
        _record(session, week=0.92)
        _overrule(session, person, target=0.95)
        _overrule(session, person, kind=kind, target=target, ahead=True)

        assert HALTS.week(session).stops_at == target

    def test_one_taken_back_leaves_it_where_it_was(
        self, session: Session, person: User
    ) -> None:
        _record(session, week=0.92)
        _overrule(session, person, target=0.95)
        _overrule(session, person, target=0.98, ahead=True, ended_at=_at(6))

        assert HALTS.week(session).stops_at == 0.95

    def test_a_halt_that_comes_past_the_one_made_ahead_is_at_the_first_limit(
        self, session: Session, person: User
    ) -> None:
        """Before the decision on that reading as after it."""
        _record(session, week=0.37)
        _overrule(session, person, target=0.95, ahead=True)
        _record(session, week=0.96, received_at=_at(20))
        before = HALTS.week(session).stops_at
        HALTS.decide(session)

        assert (before, HALTS.week(session).stops_at) == (0.9, 0.9)

    def test_once_the_week_counts_as_reset_it_is_at_the_first_limit(
        self, session: Session, person: User, clock: type[_Clock]
    ) -> None:
        """Before the tick that ends the overrules as after it."""
        _record(session, week=0.92, stale=True)
        _overrule(session, person, target=0.97)
        _overrule(session, person, kind=RUN_OUT, target=None, ahead=True)
        clock.at = WEEK_RESETS_AT + MINUTE
        before = HALTS.week(session).stops_at
        HALTS.decide(session)

        assert (before, HALTS.week(session).stops_at) == (0.9, 0.9)

    def test_a_reading_without_the_week_leaves_it(
        self, session: Session, person: User
    ) -> None:
        _record(session, week=0.92)
        _overrule(session, person, target=0.97)
        _record(session, five_hour=0.2, received_at=_at(10))

        assert HALTS.week(session).stops_at == 0.97


class TestAhead:
    def test_it_is_what_may_be_made_ahead(self, session: Session, person: User) -> None:
        _record(session, week=0.37)
        given = _overrule(session, person, target=0.95, ahead=True)

        ahead = HALTS.week(session).ahead

        assert ahead is not None
        assert ahead == HALTS.ahead(session)
        assert ahead.given is given
