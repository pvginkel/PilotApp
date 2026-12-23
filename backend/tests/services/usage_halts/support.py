"""The helpers the usage halts' tests share."""

from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy.orm import Session

from app.app_config import HaltSetting
from app.models import QuotaOverrule, UsageReading, User, WindowShare
from app.models.reference import OverruleKind, UsageWindow
from app.services.usage_halts import UsageHalts

WEEK = UsageWindow.SEVEN_DAY


FIVE_HOUR = UsageWindow.FIVE_HOUR


COOPERATIVE = HaltSetting.COOPERATIVE_STOP


HARD = HaltSetting.HARD_STOP


def _halts(
    *,
    five_hour_limit: float = 0.75,
    week_halt: HaltSetting = COOPERATIVE,
    five_hour_halt: HaltSetting = COOPERATIVE,
) -> UsageHalts:
    """The halts at the default limits and settings, but those given."""
    return UsageHalts(
        week_limit=0.9,
        week_allowance=0.05,
        week_second_limit=0.98,
        five_hour_limit=five_hour_limit,
        week_halt=week_halt,
        five_hour_halt=five_hour_halt,
    )


HALTS = _halts()


RECEIVED_AT = datetime(2026, 10, 8, 9, tzinfo=UTC)


WEEK_RESETS_AT = datetime(2026, 10, 9, 7, tzinfo=UTC)


FIVE_HOUR_RESETS_AT = datetime(2026, 10, 8, 12, tzinfo=UTC)


def _record(
    db: Session,
    *,
    week: float | None = None,
    five_hour: float | None = None,
    stale: bool = False,
    received_at: datetime = RECEIVED_AT,
    week_resets_at: datetime = WEEK_RESETS_AT,
    five_hour_resets_at: datetime = FIVE_HOUR_RESETS_AT,
    answer: dict[str, Any] | None = None,
) -> UsageReading:
    """A Usage Reading recorded at `received_at`, taken a minute before, with a
    Window Share for each window given a share, and the usage endpoint's
    `answer`; with neither window, one recorded for its answer alone."""
    reading = UsageReading(
        taken_at=received_at - timedelta(minutes=1),
        received_at=received_at,
        stale=stale,
        answer=answer,
    )
    db.add(reading)
    db.flush()
    for window, share, resets_at in (
        (WEEK, week, week_resets_at),
        (FIVE_HOUR, five_hour, five_hour_resets_at),
    ):
        if share is not None:
            db.add(
                WindowShare(
                    reading_id=reading.id,
                    window_code=window,
                    share=share,
                    resets_at=resets_at,
                )
            )
    db.flush()
    return reading


def _overrule(
    db: Session,
    person: User,
    *,
    kind: OverruleKind = OverruleKind.ALLOWANCE,
    target: float | None = 0.98,
    made_at: datetime = RECEIVED_AT + timedelta(minutes=5),
    ended_at: datetime | None = None,
    ahead: bool = False,
) -> QuotaOverrule:
    """A Quota Overrule `person` made at `made_at`, by default an allowance
    holding, five minutes after the first reading's receipt; with `ahead`, one
    made ahead of its halt, which has not taken hold."""
    made = QuotaOverrule(
        kind_code=kind,
        made_by_user_id=person.id,
        made_at=made_at,
        took_hold_at=None if ahead else made_at,
        target=target,
        ended_at=ended_at,
    )
    db.add(made)
    db.flush()
    return made


class _Clock:
    """`datetime` with the halts' `now()` at `at`."""

    at = RECEIVED_AT

    @classmethod
    def now(cls, tz: Any = None) -> datetime:
        return cls.at
