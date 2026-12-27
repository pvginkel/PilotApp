"""Whether a usage halt held at any moment of a time that has passed, by the
readings and the overrules as they stood then (`UsageHalts.held_during`; F135.3;
DB 266 to 268)."""

from datetime import datetime, timedelta

import pytest
from sqlalchemy.orm import Session

from app.models import User
from app.models.reference import OverruleKind
from tests.services.usage_halts.support import (
    HALTS,
    RECEIVED_AT,
    _halts,
    _overrule,
    _record,
)


def _at(minutes: float) -> datetime:
    """`minutes` past the first reading's receipt."""
    return RECEIVED_AT + timedelta(minutes=minutes)


class TestHeldDuring:
    """The first reading comes at 0; each time is in minutes past it."""

    def test_before_the_first_reading_none_held(self, session: Session) -> None:
        assert HALTS.held_during(session, _at(0), _at(10)) is False

        _record(session, week=0.95, received_at=_at(20))

        assert HALTS.held_during(session, _at(0), _at(19)) is False

    @pytest.mark.parametrize(
        ("week", "five_hour", "held"),
        [(0.9, 0.1, True), (0.5, 0.75, True), (0.89, 0.74, False), (None, 0.8, True)],
    )
    def test_the_reading_that_was_the_latest_at_its_start_counts(
        self,
        session: Session,
        week: float | None,
        five_hour: float,
        held: bool,
    ) -> None:
        _record(session, week=week, five_hour=five_hour)

        assert HALTS.held_during(session, _at(5), _at(10)) is held

    @pytest.mark.parametrize(
        ("start", "end", "held"),
        [
            (0, 9, False),
            (0, 10, True),
            (12, 13, True),
            (19, 40, True),
            (20, 40, False),
        ],
    )
    def test_a_halt_that_began_or_lifted_in_it_held_at_a_moment_of_it(
        self, session: Session, start: int, end: int, held: bool
    ) -> None:
        """The halt holds from 10 to 20."""
        _record(session, week=0.5, five_hour=0.1)
        _record(session, week=0.5, five_hour=0.8, received_at=_at(10))
        _record(session, week=0.5, five_hour=0.1, received_at=_at(20))

        assert HALTS.held_during(session, _at(start), _at(end)) is held

    def test_a_moment_alone_reads_what_held_then(self, session: Session) -> None:
        _record(session, week=0.95)
        _record(session, week=0.1, received_at=_at(10))

        assert HALTS.held_during(session, _at(9), _at(9)) is True
        assert HALTS.held_during(session, _at(10), _at(10)) is False

    def test_a_stale_readings_halt_held_until_its_window_counted_as_reset(
        self, session: Session
    ) -> None:
        """F135.8: a minute past the reset, 30 here."""
        _record(
            session, five_hour=0.8, stale=True, five_hour_resets_at=_at(30), week=0.1
        )

        assert HALTS.held_during(session, _at(30.5), _at(40)) is True
        assert HALTS.held_during(session, _at(31), _at(40)) is False

    def test_a_reading_with_no_figures_is_passed_over(self, session: Session) -> None:
        _record(session, week=0.95)
        _record(session, answer={"note": "Heron"}, received_at=_at(10))

        assert HALTS.held_during(session, _at(11), _at(12)) is True

    def test_a_five_hour_limit_of_none_holds_none(self, session: Session) -> None:
        _record(session, week=0.1, five_hour=0.9)

        assert _halts(five_hour_limit=0).held_during(session, _at(0), _at(10)) is False

    @pytest.mark.parametrize(
        ("start", "end", "held"),
        [(4, 5, True), (5, 19, False), (5, 20, True), (25, 30, True)],
    )
    def test_an_overrule_lifts_the_weeks_from_when_it_took_hold_until_it_ended(
        self, session: Session, person: User, start: int, end: int, held: bool
    ) -> None:
        """The overrule holds from 5 to 20, the week over its limit
        throughout."""
        _record(session, week=0.92)
        _record(session, week=0.93, received_at=_at(10))
        _overrule(session, person, made_at=_at(5), ended_at=_at(20))

        assert HALTS.held_during(session, _at(start), _at(end)) is held

    def test_one_that_holds_still_lifts_the_weeks_alone(
        self, session: Session, person: User
    ) -> None:
        _record(session, week=0.92, five_hour=0.1)
        _overrule(session, person, made_at=_at(5))
        lifted = HALTS.held_during(session, _at(6), _at(60))
        _record(session, week=0.92, five_hour=0.8, received_at=_at(10))

        assert lifted is False
        assert HALTS.held_during(session, _at(6), _at(60)) is True

    def test_one_made_ahead_counts_from_the_reading_it_took_hold_at(
        self, session: Session, person: User
    ) -> None:
        """F135.11: given at 5, it takes hold at the reading that would have
        brought the halt, at 10, so that no halt held in between."""
        _record(session, week=0.5)
        made = _overrule(session, person, made_at=_at(5), ahead=True, ended_at=_at(30))
        _record(session, week=0.92, received_at=_at(10))
        unused = HALTS.held_during(session, _at(0), _at(20))
        made.took_hold_at = _at(10)
        session.flush()

        # Ended with no time of taking hold, it lifted nothing.
        assert unused is True
        assert HALTS.held_during(session, _at(0), _at(29)) is False

    def test_one_that_follows_another_with_no_gap_leaves_none_held(
        self, session: Session, person: User
    ) -> None:
        """The first ends as the watcher decides on the reading the second
        took hold at."""
        _record(session, week=0.92)
        _overrule(session, person, target=0.95, made_at=_at(0), ended_at=_at(10.1))
        _record(session, week=0.95, received_at=_at(10))
        _overrule(
            session,
            person,
            kind=OverruleKind.RUN_OUT,
            target=None,
            made_at=_at(10),
        )

        assert HALTS.held_during(session, _at(1), _at(60)) is False
