"""The usage halts (design 4 §6, *The halts*; F135.1, F135.4, F135.8; DB 266): the week's and the
five-hour's, decided from the latest Usage Reading at their limits, a window left out holding
none, a five-hour limit of 0 none, a stale window lifted one minute past its reset; when each
began; whether a hard-stop halt holds."""

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import update
from sqlalchemy.orm import Session

from app.app_config import HaltSetting
from app.models import QuotaOverrule, User, WindowShare
from app.models.reference import OverruleKind, UsageWindow
from app.services import usage_halts as usage_halts_module
from app.services.usage_halts import Halt, Offer
from app.services.usage_service import Usage
from tests.services.usage_halts.support import (
    COOPERATIVE,
    FIVE_HOUR,
    FIVE_HOUR_RESETS_AT,
    HALTS,
    HARD,
    RECEIVED_AT,
    WEEK,
    WEEK_RESETS_AT,
    _Clock,
    _halts,
    _overrule,
    _record,
)

ALLOWANCE = OverruleKind.ALLOWANCE


RUN_OUT = OverruleKind.RUN_OUT


NO_NEW_WORK = HaltSetting.NO_NEW_WORK


class TestHolding:
    def test_none_holds_before_the_first_reading(self, session: Session) -> None:
        assert HALTS.holding(session) == ()
        assert HALTS.halted(session) is None
        assert HALTS.halts(session) == []

    @pytest.mark.parametrize(
        ("week", "holding"),
        [(0.8999, ()), (0.9, (WEEK,)), (1.2, (WEEK,))],
    )
    def test_the_weeks_halt_holds_at_or_over_the_first_limit(
        self, session: Session, week: float, holding: tuple[UsageWindow, ...]
    ) -> None:
        _record(session, week=week, five_hour=0.1)

        assert HALTS.holding(session) == holding

    @pytest.mark.parametrize(
        ("five_hour", "holding"),
        [(0.7499, ()), (0.75, (FIVE_HOUR,)), (1.0, (FIVE_HOUR,))],
    )
    def test_the_five_hour_halt_holds_at_or_over_its_limit(
        self, session: Session, five_hour: float, holding: tuple[UsageWindow, ...]
    ) -> None:
        _record(session, week=0.5, five_hour=five_hour)

        assert HALTS.holding(session) == holding

    def test_both_hold_the_weeks_first(self, session: Session) -> None:
        _record(session, week=0.95, five_hour=0.8)

        assert HALTS.holding(session) == (WEEK, FIVE_HOUR)
        assert HALTS.halted(session) == WEEK

    @pytest.mark.parametrize(
        ("week", "five_hour", "holding"),
        [(None, 0.8, (FIVE_HOUR,)), (0.95, None, (WEEK,)), (None, None, ())],
    )
    def test_a_window_the_reading_leaves_out_holds_no_halt(
        self,
        session: Session,
        week: float | None,
        five_hour: float | None,
        holding: tuple[UsageWindow, ...],
    ) -> None:
        _record(session, week=0.95, five_hour=0.8, received_at=RECEIVED_AT)
        _record(
            session,
            week=week,
            five_hour=five_hour,
            received_at=RECEIVED_AT + timedelta(minutes=10),
        )

        assert HALTS.holding(session) == holding

    def test_a_five_hour_limit_of_0_holds_none(self, session: Session) -> None:
        _record(session, week=0.5, five_hour=1.3)

        assert _halts(five_hour_limit=0).holding(session) == ()

    def test_a_lower_share_lifts_the_halt_a_lower_one_still_over_holds_it(
        self, session: Session
    ) -> None:
        _record(session, week=0.95, five_hour=0.8)
        _record(
            session,
            week=0.92,
            five_hour=0.2,
            received_at=RECEIVED_AT + timedelta(minutes=10),
        )
        assert HALTS.holding(session) == (WEEK,)

        _record(
            session,
            week=0.04,
            five_hour=0.2,
            received_at=RECEIVED_AT + timedelta(minutes=20),
        )

        assert HALTS.holding(session) == ()

    @pytest.mark.parametrize("window", [WEEK, FIVE_HOUR])
    @pytest.mark.parametrize(
        ("past_reset", "stale", "holds"),
        [
            (timedelta(seconds=59), True, True),
            (timedelta(minutes=1), True, False),
            (timedelta(hours=3), True, False),
            # A fresh reading decides, whatever the clock.
            (timedelta(hours=3), False, True),
        ],
    )
    def test_a_stale_window_counts_as_reset_a_minute_past_its_reset(
        self,
        session: Session,
        clock: type[_Clock],
        window: UsageWindow,
        past_reset: timedelta,
        stale: bool,
        holds: bool,
    ) -> None:
        resets_at = RECEIVED_AT + timedelta(hours=2)
        _record(
            session,
            week=0.95 if window is WEEK else 0.1,
            five_hour=0.8 if window is FIVE_HOUR else 0.1,
            stale=stale,
            week_resets_at=resets_at,
            five_hour_resets_at=resets_at,
        )

        clock.at = resets_at + past_reset

        assert HALTS.holding(session) == ((window,) if holds else ())

    def test_each_stale_window_lifts_at_its_own_reset(
        self, session: Session, clock: type[_Clock]
    ) -> None:
        _record(session, week=0.95, five_hour=0.8, stale=True)

        clock.at = FIVE_HOUR_RESETS_AT + timedelta(minutes=1)

        assert HALTS.holding(session) == (WEEK,)


class TestStopping:
    """Whether a halt whose setting is the hard stop holds (F135.6; DB 269)."""

    @pytest.mark.parametrize(
        ("week", "five_hour", "stopping"),
        [
            (0.95, 0.1, True),
            (0.5, 0.8, False),
            (0.95, 0.8, True),
            (0.5, 0.1, False),
        ],
    )
    def test_only_a_hard_stop_halt_that_holds_stops(
        self, session: Session, week: float, five_hour: float, stopping: bool
    ) -> None:
        _record(session, week=week, five_hour=five_hour)

        assert _halts(week_halt=HARD).stopping(session) is stopping

    @pytest.mark.parametrize("setting", [COOPERATIVE, HaltSetting.NO_NEW_WORK])
    def test_a_halt_of_another_setting_stops_nothing(
        self, session: Session, setting: HaltSetting
    ) -> None:
        _record(session, week=0.95, five_hour=0.8)

        halts = _halts(week_halt=setting, five_hour_halt=setting)
        assert halts.stopping(session) is False

    def test_the_five_hours_hard_stop_stops_at_its_limit(
        self, session: Session
    ) -> None:
        _record(session, week=0.95, five_hour=0.8)

        assert _halts(five_hour_halt=HARD).stopping(session) is True

    def test_none_stops_before_the_first_reading(self, session: Session) -> None:
        assert _halts(week_halt=HARD, five_hour_halt=HARD).stopping(session) is False

    def test_an_overrule_that_holds_lifts_the_weeks_hard_stop(
        self, session: Session, person: User
    ) -> None:
        _record(session, week=0.95, five_hour=0.1)
        _overrule(session, person)

        assert _halts(week_halt=HARD).stopping(session) is False

    def test_stops_reads_each_windows_setting(self) -> None:
        halts = _halts(five_hour_halt=HARD)

        assert (halts.stops([WEEK]), halts.stops([FIVE_HOUR]), halts.stops([])) == (
            False,
            True,
            False,
        )

    def test_settings_set_on_the_running_halts_replace_the_boots(
        self, session: Session
    ) -> None:
        _record(session, week=0.95, five_hour=0.8)
        halts = _halts(week_halt=HARD)

        halts.set_settings(week_halt=NO_NEW_WORK, five_hour_halt=HARD)

        assert (halts.stops([WEEK]), halts.stops([FIVE_HOUR])) == (False, True)
        assert [halt.setting for halt in halts.halts(session)] == [NO_NEW_WORK, HARD]


class TestHalts:
    def test_a_halt_carries_its_share_its_age_and_the_receipt_its_run_began(
        self, session: Session
    ) -> None:
        _record(session, week=0.85, five_hour=0.2, received_at=RECEIVED_AT)
        began = RECEIVED_AT + timedelta(minutes=10)
        _record(session, week=0.91, five_hour=0.2, received_at=began)
        latest = _record(
            session,
            week=0.93,
            five_hour=0.8,
            received_at=RECEIVED_AT + timedelta(minutes=20),
        )

        assert HALTS.halts(session) == [
            Halt(
                WEEK,
                0.93,
                began,
                latest.taken_at,
                False,
                Offer(ALLOWANCE, 0.98),
                COOPERATIVE,
            ),
            Halt(
                FIVE_HOUR,
                0.8,
                latest.received_at,
                latest.taken_at,
                False,
                None,
                COOPERATIVE,
            ),
        ]

    @pytest.mark.parametrize("stale", [False, True])
    def test_a_halt_says_whether_its_reading_is_stale(
        self, session: Session, stale: bool
    ) -> None:
        # A week that resets ahead: a stale reading past its minute holds none.
        _record(
            session,
            week=0.95,
            stale=stale,
            week_resets_at=datetime.now(UTC) + timedelta(days=1),
        )

        [halt] = HALTS.halts(session)

        assert halt.stale is stale

    @pytest.mark.parametrize(
        ("week_halt", "five_hour_halt"),
        [(NO_NEW_WORK, HARD), (HARD, COOPERATIVE), (COOPERATIVE, NO_NEW_WORK)],
    )
    def test_a_halt_carries_its_windows_setting(
        self, session: Session, week_halt: HaltSetting, five_hour_halt: HaltSetting
    ) -> None:
        _record(session, week=0.95, five_hour=0.8)
        halts = _halts(week_halt=week_halt, five_hour_halt=five_hour_halt)

        assert [(halt.window, halt.setting) for halt in halts.halts(session)] == [
            (WEEK, week_halt),
            (FIVE_HOUR, five_hour_halt),
        ]

    def test_a_run_reaches_back_to_the_first_reading(self, session: Session) -> None:
        first = _record(session, week=0.9)
        _record(session, week=0.97, received_at=RECEIVED_AT + timedelta(minutes=10))

        assert [halt.since for halt in HALTS.halts(session)] == [first.received_at]

    def test_a_window_left_out_ends_the_run(self, session: Session) -> None:
        _record(session, week=0.95, five_hour=0.8)
        _record(session, five_hour=0.8, received_at=RECEIVED_AT + timedelta(minutes=10))
        again = _record(
            session, week=0.95, received_at=RECEIVED_AT + timedelta(minutes=20)
        )

        assert [halt.since for halt in HALTS.halts(session)] == [again.received_at]

    def test_a_reading_recorded_while_they_are_read_is_the_next_reads(
        self, session: Session, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        held = _record(session, week=0.95)
        read = usage_halts_module.recorded

        def overtaken(db: Session, reading_id: int) -> Usage:
            figures = read(db, reading_id)
            _record(session, week=0.1, received_at=RECEIVED_AT + timedelta(minutes=10))
            return figures

        monkeypatch.setattr(usage_halts_module, "recorded", overtaken)

        assert HALTS.halts(session) == [
            Halt(
                WEEK,
                0.95,
                held.received_at,
                held.taken_at,
                False,
                Offer(ALLOWANCE, 0.98),
                COOPERATIVE,
            )
        ]

    @pytest.mark.parametrize(
        ("next_after_reset", "since_first"),
        [(timedelta(minutes=1), False), (timedelta(seconds=59), True)],
    )
    def test_a_stale_reading_lifted_before_the_next_ends_the_run(
        self, session: Session, next_after_reset: timedelta, since_first: bool
    ) -> None:
        resets_at = RECEIVED_AT + timedelta(hours=1)
        first = _record(session, week=0.95, stale=True, week_resets_at=resets_at)
        # A fresh reading with the same figures: the week did not turn.
        latest = _record(
            session,
            week=0.95,
            received_at=resets_at + next_after_reset,
            week_resets_at=resets_at,
        )

        [halt] = HALTS.halts(session)

        assert halt.since == (first if since_first else latest).received_at


class TestOverrule:
    def test_one_that_holds_lifts_the_weeks_halt_and_not_the_five_hours(
        self, session: Session, person: User
    ) -> None:
        reading = _record(session, week=0.95, five_hour=0.8)
        _overrule(session, person)

        assert HALTS.holding(session) == (FIVE_HOUR,)
        assert HALTS.halted(session) == FIVE_HOUR
        assert HALTS.halts(session) == [
            Halt(
                FIVE_HOUR,
                0.8,
                reading.received_at,
                reading.taken_at,
                False,
                None,
                COOPERATIVE,
            )
        ]
        assert HALTS.offer(session) is None

    def test_a_spent_one_lifts_nothing(self, session: Session, person: User) -> None:
        _record(session, week=0.95)
        _overrule(session, person, ended_at=RECEIVED_AT + timedelta(minutes=8))

        assert HALTS.holding(session) == (WEEK,)

    @pytest.mark.parametrize(
        ("week", "offer"),
        [
            (0.9, Offer(ALLOWANCE, 0.95)),
            # The target held to the second limit.
            (0.95, Offer(ALLOWANCE, 0.98)),
            (0.9799, Offer(ALLOWANCE, 0.98)),
            (0.98, Offer(RUN_OUT, None)),
            (0.9999, Offer(RUN_OUT, None)),
            # At the wall a run-out would be spent the moment it is made.
            (1.0, None),
            (1.03, None),
        ],
    )
    def test_the_weeks_halt_offers_the_allowance_under_the_second_limit_and_run_out_at_it(
        self, session: Session, week: float, offer: Offer | None
    ) -> None:
        _record(session, week=week)

        assert HALTS.offer(session) == offer
        [halt] = HALTS.halts(session)
        assert halt.offer == offer

    @pytest.mark.parametrize("week", [None, 0.89])
    def test_no_overrule_is_offered_while_the_weeks_halt_does_not_hold(
        self, session: Session, week: float | None
    ) -> None:
        _record(session, week=week, five_hour=0.9)

        assert HALTS.offer(session) is None

    def test_none_is_offered_before_the_first_reading(self, session: Session) -> None:
        assert HALTS.offer(session) is None

    def test_the_halt_held_again_at_an_overrules_end_began_then(
        self, session: Session, person: User
    ) -> None:
        _record(session, week=0.95)
        ended = RECEIVED_AT + timedelta(hours=2)
        _overrule(session, person, ended_at=ended)
        _record(session, week=0.98, received_at=ended)

        [halt] = HALTS.halts(session)

        assert halt.since == ended

    def test_an_overrules_end_before_the_halts_run_leaves_its_start(
        self, session: Session, person: User
    ) -> None:
        _overrule(session, person, ended_at=RECEIVED_AT - timedelta(days=1))
        first = _record(session, week=0.95)

        [halt] = HALTS.halts(session)

        assert halt.since == first.received_at


class TestWeekHaltStands:
    """Whether the week's halt's notification may stand (DB 642): no overrule
    made after the latest week's halt began, whether it holds or has ended."""

    def test_with_no_overrule_it_may_stand(self, session: Session) -> None:
        _record(session, week=0.95)

        assert _halts().week_halt_stands(session) is True

    def test_while_an_overrule_holds_it_may_not(
        self, session: Session, person: User
    ) -> None:
        _record(session, week=0.92)
        _overrule(session, person)

        assert _halts().week_halt_stands(session) is False

    def test_an_overrule_ended_with_the_halt_held_at_its_end_lets_the_new_one_stand(
        self, session: Session, person: User
    ) -> None:
        ended = RECEIVED_AT + timedelta(hours=2)
        _record(session, week=0.92)
        _overrule(session, person, target=0.95, ended_at=ended)
        _record(session, week=0.95, received_at=ended)

        assert _halts().week_halt_stands(session) is True

    def test_an_overrule_ended_at_the_weeks_reset_keeps_the_halt_it_overruled_closed(
        self, session: Session, person: User
    ) -> None:
        reset = WEEK_RESETS_AT + timedelta(minutes=1)
        _record(session, week=0.92)
        _overrule(session, person, ended_at=reset)
        _record(session, week=0.02, received_at=reset)
        _record(session, week=0.4, received_at=reset + timedelta(days=3))

        assert _halts().week_halt_stands(session) is False

    def test_a_halt_after_the_overrules_end_stands_once_it_ended_by_itself(
        self, session: Session, person: User
    ) -> None:
        reset = WEEK_RESETS_AT + timedelta(minutes=1)
        _record(session, week=0.92)
        _overrule(session, person, ended_at=reset)
        _record(session, week=0.02, received_at=reset)
        _record(session, week=0.93, received_at=reset + timedelta(days=6))
        _record(session, week=0.01, received_at=reset + timedelta(days=7))

        assert HALTS.holding(session) == ()
        assert _halts().week_halt_stands(session) is True

    def test_a_stale_reading_a_minute_past_its_reset_holds_none_at_the_end(
        self, session: Session, person: User
    ) -> None:
        ended = WEEK_RESETS_AT + timedelta(minutes=2)
        _record(session, week=0.92)
        _overrule(session, person)
        _record(
            session,
            week=0.97,
            stale=True,
            received_at=WEEK_RESETS_AT - timedelta(hours=1),
        )
        session.execute(update(QuotaOverrule).values(ended_at=ended))

        assert _halts().week_halt_stands(session) is False

    def test_a_stale_reading_received_after_the_end_holds_until_its_minute(
        self, session: Session, person: User
    ) -> None:
        ended = RECEIVED_AT + timedelta(hours=1)
        _record(session, week=0.92)
        _overrule(session, person, ended_at=ended)
        _record(session, week=0.5, received_at=ended)
        _record(session, week=0.97, stale=True, received_at=ended + timedelta(hours=1))

        assert _halts().week_halt_stands(session) is True

    def test_only_the_latest_overrule_counts(
        self, session: Session, person: User
    ) -> None:
        first_end = RECEIVED_AT + timedelta(hours=1)
        _record(session, week=0.92)
        _overrule(session, person, ended_at=first_end)
        _record(session, week=0.96, received_at=first_end)
        _overrule(session, person, made_at=first_end + timedelta(minutes=5))

        assert _halts().week_halt_stands(session) is False

    def test_the_readings_read_are_kept_and_only_those_after_them_read_again(
        self, session: Session, person: User
    ) -> None:
        reset = WEEK_RESETS_AT + timedelta(minutes=1)
        halts = _halts()
        _record(session, week=0.92)
        _overrule(session, person, ended_at=reset)
        read = _record(session, week=0.02, received_at=reset)
        assert halts.week_halt_stands(session) is False

        # Never done to a reading: a read that read it again would see it.
        session.execute(
            update(WindowShare)
            .where(WindowShare.reading_id == read.id)
            .values(share=0.95)
        )
        assert halts.week_halt_stands(session) is False
        assert _halts().week_halt_stands(session) is True

        _record(session, week=0.93, received_at=reset + timedelta(days=6))
        assert halts.week_halt_stands(session) is True

    def test_a_later_overrule_is_read_from_its_own_end(
        self, session: Session, person: User
    ) -> None:
        reset = WEEK_RESETS_AT + timedelta(minutes=1)
        halts = _halts()
        _record(session, week=0.92)
        _overrule(session, person, ended_at=reset)
        _record(session, week=0.95, received_at=reset + timedelta(days=6))
        assert halts.week_halt_stands(session) is True

        second_end = reset + timedelta(days=7)
        _overrule(
            session,
            person,
            made_at=reset + timedelta(days=6, minutes=5),
            ended_at=second_end,
        )
        _record(session, week=0.01, received_at=second_end)

        assert halts.week_halt_stands(session) is False


class TestEndSpent:
    def test_none_holds_none_ends(self, session: Session) -> None:
        _record(session, week=0.95)

        assert HALTS.end_spent(session) is None

    @pytest.mark.parametrize(
        ("kind", "target", "week", "spent"),
        [
            (ALLOWANCE, 0.96, 0.9599, False),
            (ALLOWANCE, 0.96, 0.96, True),
            (ALLOWANCE, 0.96, 0.99, True),
            (RUN_OUT, None, 0.9999, False),
            (RUN_OUT, None, 1.0, True),
        ],
    )
    def test_a_reading_at_or_over_its_target_spends_it(
        self,
        session: Session,
        clock: type[_Clock],
        person: User,
        kind: OverruleKind,
        target: float | None,
        week: float,
        spent: bool,
    ) -> None:
        _record(session, week=0.92)
        made = _overrule(session, person, kind=kind, target=target)
        _record(session, week=week, received_at=RECEIVED_AT + timedelta(minutes=10))
        clock.at = RECEIVED_AT + timedelta(minutes=10)

        ended = HALTS.end_spent(session)

        assert ended is (made if spent else None)
        session.refresh(made)
        assert made.ended_at == (clock.at if spent else None)

    @pytest.mark.parametrize(
        ("made_at", "target"), [(0.9, 0.95), (0.91, 0.96), (0.92, 0.97)]
    )
    def test_a_reading_at_the_allowances_offered_target_spends_it(
        self, session: Session, person: User, made_at: float, target: float
    ) -> None:
        _record(session, week=made_at)
        offer = HALTS.offer(session)
        assert offer is not None
        made = _overrule(session, person, target=offer.target)
        _record(session, week=target, received_at=RECEIVED_AT + timedelta(minutes=10))

        assert HALTS.end_spent(session) is made

    def test_a_run_out_made_at_the_wall_is_spent_at_once(
        self, session: Session, person: User
    ) -> None:
        _record(session, week=1.02)
        made = _overrule(session, person, kind=RUN_OUT, target=None)

        assert HALTS.end_spent(session) is made

    def test_a_reading_lower_than_the_one_before_spends_it_under_its_target(
        self, session: Session, person: User
    ) -> None:
        _record(session, week=0.96)
        made = _overrule(session, person)
        _record(session, week=0.955, received_at=RECEIVED_AT + timedelta(minutes=10))

        assert HALTS.end_spent(session) is made
        # The share still over the first limit: the halt holds again.
        assert HALTS.holding(session) == (WEEK,)

    def test_a_lower_reading_the_overrule_was_made_after_spends_nothing(
        self, session: Session, person: User
    ) -> None:
        _record(session, week=0.99)
        _record(session, week=0.96, received_at=RECEIVED_AT + timedelta(minutes=1))
        _overrule(session, person, made_at=RECEIVED_AT + timedelta(minutes=2))

        assert HALTS.end_spent(session) is None

    def test_the_reading_before_is_the_one_before_that_carries_the_week(
        self, session: Session, person: User
    ) -> None:
        _record(session, week=0.96)
        made = _overrule(session, person)
        _record(session, five_hour=0.2, received_at=RECEIVED_AT + timedelta(minutes=10))
        # The latest without the week spends nothing.
        assert HALTS.end_spent(session) is None
        _record(session, week=0.955, received_at=RECEIVED_AT + timedelta(minutes=20))

        assert HALTS.end_spent(session) is made

    @pytest.mark.parametrize(
        ("past_reset", "spent"),
        [(timedelta(seconds=59), False), (timedelta(minutes=1), True)],
    )
    def test_a_stale_week_a_minute_past_its_reset_spends_it(
        self,
        session: Session,
        clock: type[_Clock],
        person: User,
        past_reset: timedelta,
        spent: bool,
    ) -> None:
        _record(session, week=0.95, stale=True)
        made = _overrule(session, person)
        clock.at = WEEK_RESETS_AT + past_reset

        assert HALTS.end_spent(session) is (made if spent else None)

    def test_it_is_ended_once(
        self, session: Session, monkeypatch: pytest.MonkeyPatch, person: User
    ) -> None:
        _record(session, week=0.92)
        made = _overrule(session, person)
        _record(session, week=0.99, received_at=RECEIVED_AT + timedelta(minutes=10))
        # Another decision ends it between this one's read and its write.
        first_end = RECEIVED_AT + timedelta(minutes=11)
        read = usage_halts_module.overrule

        def overtaken(db: Session) -> QuotaOverrule | None:
            holding = read(db)
            db.execute(
                update(QuotaOverrule)
                .where(QuotaOverrule.id == made.id)
                .values(ended_at=first_end)
                .execution_options(synchronize_session=False)
            )
            return holding

        monkeypatch.setattr(usage_halts_module, "overrule", overtaken)

        assert HALTS.end_spent(session) is None
        session.expire_all()
        assert session.get_one(QuotaOverrule, made.id).ended_at == first_end
