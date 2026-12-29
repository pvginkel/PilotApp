"""The usage halts, the week's and the five-hour's, decided from the latest
Usage Reading and never stored (design 4 §6, *The halts*; F135.1, F135.4,
F135.8; DB 266). A reading here is one that carries figures: one recorded for
the usage endpoint's answer alone is passed over, as if it had not come.

The week's halt holds while the latest reading's `seven_day` share is at or
over the first limit and no Quota Overrule holds; the five-hour halt while its
`five_hour` share is at or over the five-hour limit, a limit of 0 holding
none. A window the reading leaves out holds no halt. A window whose reading is
stale counts as reset one minute past its `resets_at`, its halt lifted until a
reading decides again. The halts hold work items alone, the gate's first
condition (design 2 §8.2).

The week's halt offers one overrule (F135.2; DB 179): under the second limit
the allowance, its target the share plus the allowance, at most the second
limit; at or over it run-out, its target the wall; at the wall none, where a
run-out would be spent the moment it is made (D101). An overrule ends at the
first reading at or over its target, or lower than the reading before it, or
when a stale reading's week is a minute past its `resets_at` (DB 268).

One overrule may be made ahead of the next halt, a pre-approval (F135.11; DB
710), and waits (DB 711). At the reading that would bring the halt it takes
hold in its place, so that the halt never holds; where that reading is at or
over its target already, it ends unused, and the halt holds. It lapses at a
lower reading and at a stale week's reset, as one that holds ends (DB 712). A
reading is committed before the watcher decides on it, so the halts read in
between are lifted by the pre-approval about to take hold.

The week's halt's notification may stand on a device (DB 642) while no
overrule was made after the latest week's halt began, whether it holds or has
ended by itself, one made ahead that never took hold among them: derived from
the overrules and the readings at each read.

Each window's halt setting says what its halt does to the work items
(F135.6): every setting holds their starts; the cooperative stop writes the
halt file where one runs (`HaltFileService`); the hard stop stops every one
running, as Stop stops one, by Pilot, its nudge owed (DB 269).

The watcher decides them again at each recorded reading, which the usage
service hands it once its commit is done, at each overrule made or taken back,
and at each tick of the scheduler, whose timer finds a stale window's minute
passed: the one clock the halts go by. Each decision first writes, in one
transaction, what the latest reading makes of the overrule that holds, then of
the one that waits (`UsageHalts.decide`). At a halt's turn the gate is asked
again, the halt files are swept, the nudges owed are sent where nothing holds
them any more, and every person's connections hear the conditions; at a reading
while a halt holds, and whenever an overrule is made, is taken back, takes hold
or ends, they hear them too. They hear the week's usage, which the usage ring
shows, at each decision that finds it moved: another reading, a stale week that
counts as reset, or other overrules open. At a reading while a turn that died
at the quota wall owes its nudge, the nudges are sent too: the reading may
decide the wall or bring the quota back (`quota_wall`). At every decision while
a hard-stop halt holds and a work item runs, the hard stop is asked for: one
the gate let through before the halt is stopped at the next. Each process
decides from the same readings; the halts and the usage it last told of are its
own.
"""

import logging
import threading
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import TYPE_CHECKING

from sqlalchemy import and_, func, or_, select, text
from sqlalchemy.orm import Session

from app.app_config import HaltSetting
from app.models import QuotaOverrule, UsageReading, WindowShare
from app.models import Session as AgentSession
from app.models.reference import OverruleKind, SessionState, UsageWindow
from app.services.start_gate import WORK_KIND
from app.services.supervisor import Supervisor
from app.services.usage_service import (
    Usage,
    UsageService,
    WindowFigure,
    carries_figures,
    recorded,
)

if TYPE_CHECKING:
    from app.services.container import ServiceContainer

logger = logging.getLogger(__name__)

TIMER = "usage-halts"

WALL = 1.0
"""A run-out's target: the week's whole quota."""

LIFT_AFTER = timedelta(minutes=1)
"""How long past its `resets_at` a stale reading's window counts as reset: the
margin for clock skew (F135.8)."""

WINDOWS = (UsageWindow.SEVEN_DAY, UsageWindow.FIVE_HOUR)
"""The halts' windows in their order, the week's first, as the gate and the
gold bar read them."""

_WORDS = {
    UsageWindow.SEVEN_DAY: "The week's halt",
    UsageWindow.FIVE_HOUR: "The five-hour halt",
}

_PAGE = 64
"""The readings one fetch of `_since`'s walk takes, newest first."""


@dataclass(frozen=True)
class Offer:
    """The overrule the week's halt offers."""

    kind: OverruleKind
    target: float | None
    """The allowance's: the week's share at which it would end; None for
    run-out, whose target is the wall."""


@dataclass(frozen=True)
class Halt:
    """A halt that holds now."""

    window: UsageWindow
    share: float
    """The window's share in the latest reading."""
    since: datetime
    """When it began, as this server received the readings."""
    taken_at: datetime
    """When the latest reading's figures were taken: the age its line shows
    while the reading is stale."""
    stale: bool
    """Whether the latest reading is stale, KubeCoder unable to refresh it: a
    fresh one is current to within the poll, whatever its `taken_at`, and its
    line shows no age (design 4 §6, *The age*; D102)."""
    offer: Offer | None
    """The week's: the overrule it offers; None for the five-hour halt, and for
    the week's at the wall."""
    setting: HaltSetting
    """What it does to the work items: its window's halt setting (F135.6)."""


@dataclass(frozen=True)
class Ahead:
    """What may be made ahead of the week's next halt (F135.11; DB 710)."""

    share: float
    """The week's share that halt would come at: the target of the allowance
    that holds, else the first limit."""
    offers: tuple[Offer, ...]
    """The allowance, its target that share plus the allowance, where the share
    is under the second limit; and run-out, at any."""
    given: QuotaOverrule | None
    """The overrule made ahead that waits for it (DB 711)."""


@dataclass(frozen=True)
class Week:
    """The week's usage as it stands, which the usage ring shows (F196.2)."""

    share: float | None
    """The week's share in the latest reading; None before the first, where that
    reading leaves the week out, and once its week counts as reset."""
    stops_at: float | None
    """The week's share the work next stops at: the first limit; the target of
    the allowance that holds; or that of the one made ahead of its halt, from
    then on. None once running the quota out is given, at a halt or ahead."""
    usage: Usage | None
    """The latest reading's figures; None before the first."""
    ahead: Ahead | None
    """What may be made ahead of the next halt; None where nothing may."""


@dataclass(frozen=True)
class WeekMark:
    """What `Week` is derived from: while it is the same, so is the week's
    usage."""

    reading_id: int
    has_reset: bool
    holding_id: int | None
    waiting_id: int | None


_OPEN = QuotaOverrule.ended_at.is_(None)
"""An overrule open: it holds, or it waits."""


def overrule(db: Session) -> QuotaOverrule | None:
    """The Quota Overrule that holds, if one does (DB 267)."""
    return db.scalars(
        select(QuotaOverrule).where(_OPEN, QuotaOverrule.took_hold_at.is_not(None))
    ).one_or_none()


def _target(made: QuotaOverrule) -> float:
    """The week's share at which the overrule ends."""
    return WALL if made.target is None else made.target


def _end(db: Session, made: QuotaOverrule, at: datetime) -> None:
    """The overrule ended at `at`, before another takes hold or waits in its
    place: at most one does (DB 267, 711)."""
    made.ended_at = at
    db.flush()


def lock_overrules(db: Session) -> None:
    """Hold the overrules to the transaction's end: one press or one decision
    at a time writes them, each reading what the one before it left (DB 267,
    711)."""
    db.execute(text("LOCK TABLE quota_overrules IN SHARE ROW EXCLUSIVE MODE"))


@dataclass(frozen=True)
class _Latest:
    """The latest reading that carries figures, and the overrules open as it
    was read."""

    reading_id: int
    received_at: datetime
    usage: Usage
    holding: QuotaOverrule | None
    """The one that holds (DB 267)."""
    waiting: QuotaOverrule | None
    """The one made ahead that waits (DB 711)."""


def _latest(db: Session) -> _Latest | None:
    """The latest reading that carries figures, with the overrules open; None
    before the first. One statement reads both, so that no overrule that took
    hold or ended at a later reading is read with this one."""
    newest = (
        select(UsageReading.id)
        .where(carries_figures())
        .order_by(UsageReading.id.desc())
        .limit(1)
        .correlate(None)
        .scalar_subquery()
    )
    rows = db.execute(
        select(UsageReading, QuotaOverrule)
        .outerjoin(QuotaOverrule, _OPEN)
        .where(UsageReading.id == newest)
        # A session that read an open one before has it as it stood then.
        .execution_options(populate_existing=True)
    ).all()
    if not rows:
        return None
    reading = rows[0][0]
    reading_id, received_at = reading.id, reading.received_at
    open_ones = [made for _, made in rows if made is not None]
    return _Latest(
        reading_id,
        received_at,
        recorded(db, reading_id),
        next((made for made in open_ones if made.took_hold_at is not None), None),
        next((made for made in open_ones if made.took_hold_at is None), None),
    )


def _lifted(latest: _Latest) -> bool:
    """Whether an overrule lifts the week's halt that the latest reading
    brings: one that holds, or the one that waits, which takes hold at that
    reading unless it is at its target already. The reading is committed before
    the watcher decides on it (`UsageHalts.decide`), so whoever asks in between
    finds the halt lifted by the one still waiting."""
    if latest.holding is not None:
        return True
    figure = latest.usage.windows[UsageWindow.SEVEN_DAY]
    return latest.waiting is not None and figure.share < _target(latest.waiting)


def _has_reset(usage: Usage, figure: WindowFigure, now: datetime) -> bool:
    """Whether the window of `figure` counts as reset: `usage` is stale, and
    the window a minute past its `resets_at` (F135.8)."""
    return usage.stale and now >= figure.resets_at + LIFT_AFTER


def _week_has_reset(usage: Usage, now: datetime) -> bool:
    """Whether the week `usage` carries counts as reset."""
    figure = usage.windows.get(UsageWindow.SEVEN_DAY)
    return figure is not None and _has_reset(usage, figure, now)


def _lifts(db: Session, end: datetime) -> list[tuple[datetime, datetime | None]]:
    """The overrules that had taken hold by `end`, each from when it did until
    its end, None while it holds, in that order."""
    rows = db.execute(
        select(QuotaOverrule.took_hold_at, QuotaOverrule.ended_at)
        .where(QuotaOverrule.took_hold_at <= end)
        .order_by(QuotaOverrule.took_hold_at)
    )
    return [(row.took_hold_at, row.ended_at) for row in rows]


def _unlifted(
    at: datetime, lifts: list[tuple[datetime, datetime | None]]
) -> datetime | None:
    """The first moment from `at` on that none of `lifts` lifted the week's
    halt; None where one lifts it still."""
    for took_hold_at, ended_at in lifts:
        if took_hold_at > at:
            break
        if ended_at is None:
            return None
        at = max(at, ended_at)
    return at


@dataclass(frozen=True)
class _SinceEnd:
    """What the readings from the last overrule's end were read to say."""

    ended_at: datetime
    through: int
    """The latest reading read."""
    held: bool
    """Whether the week's halt held at the end or after it, by the readings
    through `through`."""


class UsageHalts:
    """The halts' limits and settings, the halts that hold at them, and the
    week's overrule (DB 266, 179, 268, 269)."""

    def __init__(
        self,
        *,
        week_limit: float,
        week_allowance: float,
        week_second_limit: float,
        five_hour_limit: float,
        week_halt: HaltSetting,
        five_hour_halt: HaltSetting,
    ) -> None:
        """The halts at these limits.

        Args:
            week_limit: The week's share at or over which the week's halt
                holds (WEEK_FIRST_LIMIT)
            week_allowance: What the allowance adds to the week's share for
                its target (WEEK_ALLOWANCE)
            week_second_limit: The allowance's highest target, and the share
                at or over which run-out is offered in its place
                (WEEK_SECOND_LIMIT)
            five_hour_limit: The five-hour share at or over which the
                five-hour halt holds; 0 holds none (FIVE_HOUR_LIMIT)
            week_halt: What the week's halt does to the work items
                (WEEK_HALT)
            five_hour_halt: What the five-hour halt does to them
                (FIVE_HOUR_HALT)
        """
        self._limits = {
            UsageWindow.SEVEN_DAY: week_limit,
            UsageWindow.FIVE_HOUR: five_hour_limit,
        }
        self._settings = {
            UsageWindow.SEVEN_DAY: week_halt,
            UsageWindow.FIVE_HOUR: five_hour_halt,
        }
        self._allowance = week_allowance
        self._second_limit = week_second_limit
        self._since_end: _SinceEnd | None = None

    def set_settings(
        self, *, week_halt: HaltSetting, five_hour_halt: HaltSetting
    ) -> None:
        """Give each window's halt its setting on the running app, where
        only the boot gives it otherwise: the testing endpoint's
        (`/api/projects/testing/halt-settings`)."""
        self._settings = {
            UsageWindow.SEVEN_DAY: week_halt,
            UsageWindow.FIVE_HOUR: five_hour_halt,
        }

    def holding(self, db: Session) -> tuple[UsageWindow, ...]:
        """The windows whose halt holds now, the week's first."""
        latest = _latest(db)
        return () if latest is None else self._holding(latest, datetime.now(UTC))

    def halted(self, db: Session) -> UsageWindow | None:
        """The window whose halt holds a work item's start now, the week's
        while both hold; None while neither does."""
        holding = self.holding(db)
        return holding[0] if holding else None

    def stopping(self, db: Session) -> bool:
        """Whether a halt whose setting is the hard stop holds now: every
        running work item is to be stopped (F135.6; DB 269)."""
        return self.stops(self.holding(db))

    def stops(self, windows: Iterable[UsageWindow]) -> bool:
        """Whether the halt of one of `windows` has the hard stop for its
        setting."""
        return any(
            self._settings[window] is HaltSetting.HARD_STOP for window in windows
        )

    def held_during(self, db: Session, start: datetime, end: datetime) -> bool:
        """Whether a halt held at any moment from `start` through `end`, by the
        readings and the overrules as they stood then: a window at or over its
        limit in the reading that was the latest, until that one, if stale,
        counted the window as reset, and for the week while no overrule that
        had taken hold lifted it."""
        at_start = (
            select(UsageReading.id)
            .where(UsageReading.received_at <= start, carries_figures())
            .order_by(UsageReading.id.desc())
            .limit(1)
            .scalar_subquery()
        )
        read = (
            select(
                UsageReading.id,
                UsageReading.stale,
                func.greatest(UsageReading.received_at, start).label("since"),
                # When the next reading took its place as the latest.
                func.lead(UsageReading.received_at)
                .over(order_by=UsageReading.id)
                .label("until"),
            )
            .where(
                UsageReading.id >= func.coalesce(at_start, 0),
                UsageReading.received_at <= end,
                carries_figures(),
            )
            .subquery()
        )
        reached = or_(
            *(
                and_(WindowShare.window_code == window, WindowShare.share >= limit)
                for window, limit in self._limits.items()
                if limit != 0
            )
        )
        lifts = _lifts(db, end)
        for row in db.execute(
            select(WindowShare.window_code, WindowShare.resets_at, read)
            .join(read, read.c.id == WindowShare.reading_id)
            .where(reached)
        ):
            since: datetime | None = row.since
            if row.window_code is UsageWindow.SEVEN_DAY:
                since = _unlifted(row.since, lifts)
            if (
                since is not None
                and since <= end
                and (row.until is None or since < row.until)
                and not (row.stale and since >= row.resets_at + LIFT_AFTER)
            ):
                return True
        return False

    def halts(self, db: Session) -> list[Halt]:
        """Each halt that holds now, the week's first, with the share it holds
        at, when it began, the age of the reading and whether it is stale, the
        week's offer, and its setting."""
        # Each read up to the latest as this one reads it: a reading recorded
        # between two statements is the next decision's.
        latest = _latest(db)
        if latest is None:
            return []
        usage = latest.usage
        return [
            Halt(
                window,
                usage.windows[window].share,
                self._since(db, window, latest.reading_id),
                usage.taken_at,
                usage.stale,
                self._offer(usage.windows[window].share)
                if window is UsageWindow.SEVEN_DAY
                else None,
                self._settings[window],
            )
            for window in self._holding(latest, datetime.now(UTC))
        ]

    def week_halt_stands(self, db: Session) -> bool:
        """Whether the week's halt's notification may stand on a device (DB
        642): no Quota Overrule made after the latest week's halt began,
        whether that halt still holds or has ended.

        No halt begins while an overrule is open: one that holds lifts it, and
        one that waits takes hold in its place or ends. So with no overrule the
        notification may stand; with one open it may not; with every one ended,
        it may once the halt held at the last end or after, since none was made
        after that end.
        """
        overrules = db.execute(
            select(
                func.bool_or(_OPEN).label("open"),
                func.max(QuotaOverrule.ended_at).label("last_end"),
            )
        ).one()
        if overrules.open is None:
            return True
        return not overrules.open and self._held_since(db, overrules.last_end)

    def offer(self, db: Session) -> Offer | None:
        """The overrule the week's halt offers now; None while it does not
        hold, an overrule holding among the reasons, and while the week's
        share is at the wall."""
        latest = _latest(db)
        if latest is None or UsageWindow.SEVEN_DAY not in self._holding(
            latest, datetime.now(UTC)
        ):
            return None
        return self._offer(latest.usage.windows[UsageWindow.SEVEN_DAY].share)

    def ahead(self, db: Session) -> Ahead | None:
        """What may be made ahead of the week's next halt now (DB 710); None
        while the week's halt holds, while the quota is being run out, and
        while no reading shows the week's share as it stands: none came, the
        latest leaves the week out, or its week counts as reset."""
        latest = _latest(db)
        return None if latest is None else self._ahead(latest, datetime.now(UTC))

    def week(self, db: Session) -> Week:
        """The week's usage as it stands now, with what may be made ahead of the
        next halt, all of one reading."""
        latest = _latest(db)
        if latest is None:
            return Week(None, self._limits[UsageWindow.SEVEN_DAY], None, None)
        now = datetime.now(UTC)
        figure = latest.usage.windows.get(UsageWindow.SEVEN_DAY)
        return Week(
            None
            if figure is None or _week_has_reset(latest.usage, now)
            else figure.share,
            self._stops_at(latest, now),
            latest.usage,
            self._ahead(latest, now),
        )

    def week_mark(self, db: Session) -> WeekMark | None:
        """What the week's usage is derived from now; None before the first
        reading."""
        latest = _latest(db)
        if latest is None:
            return None
        return WeekMark(
            latest.reading_id,
            _week_has_reset(latest.usage, datetime.now(UTC)),
            None if latest.holding is None else latest.holding.id,
            None if latest.waiting is None else latest.waiting.id,
        )

    def _stops_at(self, latest: _Latest, now: datetime) -> float | None:
        """The week's share the work next stops at, None for nowhere (F196.2)."""
        made = latest.waiting or latest.holding
        if (
            made is None
            # The overrules open end at the next decision, unused or spent.
            or _week_has_reset(latest.usage, now)
            or UsageWindow.SEVEN_DAY in self._holding(latest, now)
        ):
            return self._limits[UsageWindow.SEVEN_DAY]
        return made.target

    def _ahead(self, latest: _Latest, now: datetime) -> Ahead | None:
        """What may be made ahead of the week's next halt at the latest reading
        (`ahead`)."""
        if (
            UsageWindow.SEVEN_DAY not in latest.usage.windows
            or _week_has_reset(latest.usage, now)
            or UsageWindow.SEVEN_DAY in self._holding(latest, now)
        ):
            return None
        share: float | None = self._limits[UsageWindow.SEVEN_DAY]
        if latest.holding is not None:
            share = latest.holding.target
        if share is None:
            # Run-out holds: no halt comes before the wall.
            return None
        run_out = Offer(OverruleKind.RUN_OUT, None)
        return Ahead(
            share,
            (self._allowance_from(share), run_out)
            if share < self._second_limit
            else (run_out,),
            latest.waiting,
        )

    def decide(self, db: Session) -> bool:
        """Write what the latest reading makes of the open overrules (DB 268,
        712), in the caller's transaction, which holds them from here: first
        the end of the one that holds, once it is spent; then the one that
        waits, lapsed, or, where the week's halt would now hold, taking hold
        in its place or, the reading at or over its target, ended unused.

        Returns:
            Whether one ended or took hold
        """
        if not db.scalar(select(select(QuotaOverrule.id).where(_OPEN).exists())):
            return False
        lock_overrules(db)
        latest = _latest(db)
        # An overrule is made at a reading.
        assert latest is not None
        figure = latest.usage.windows.get(UsageWindow.SEVEN_DAY)
        if figure is None:
            return False
        now = datetime.now(UTC)
        holding, waiting = latest.holding, latest.waiting
        moved = False
        if holding is not None and self._spent(db, latest, figure, holding, now):
            _end(db, holding, now)
            logger.info(
                "Quota overrule %d (%s) ended: the week's share reached its "
                "target or turned lower, or its stale week reset",
                holding.id,
                holding.kind_code,
            )
            holding, moved = None, True
        if waiting is None:
            return moved
        if self._turned(db, latest, figure, waiting, now):
            _end(db, waiting, now)
            why = "lapsed: the week's share turned lower, or its stale week reset"
        elif holding is not None or not self._reaches(
            latest.usage, UsageWindow.SEVEN_DAY, now
        ):
            return moved
        elif figure.share >= _target(waiting):
            _end(db, waiting, now)
            why = "ended unused: the week's share is at its target already"
        else:
            waiting.took_hold_at = latest.received_at
            db.flush()
            why = "took hold in the week's halt's place"
        logger.info(
            "Quota overrule %d (%s), made ahead, %s", waiting.id, waiting.kind_code, why
        )
        return True

    def _spent(
        self,
        db: Session,
        latest: _Latest,
        figure: WindowFigure,
        holding: QuotaOverrule,
        now: datetime,
    ) -> bool:
        """Whether the latest reading, its week's figure `figure`, spends the
        overrule that holds (DB 268): at or over its target, or the week
        turned since it was made."""
        return figure.share >= _target(holding) or self._turned(
            db, latest, figure, holding, now
        )

    def _turned(
        self,
        db: Session,
        latest: _Latest,
        figure: WindowFigure,
        made: QuotaOverrule,
        now: datetime,
    ) -> bool:
        """Whether the week turned since the overrule was `made`, by the latest
        reading, its week's figure `figure`: a stale week a minute past its
        reset, or, received since, a share lower than the reading before's (DB
        274)."""
        if _has_reset(latest.usage, figure, now):
            return True
        # A reading received before the overrule was made is one it was made
        # at. `UsageService.receive` stamps `received_at` under the table lock
        # the presses of `QuotaOverruleService` take too, so the two order as
        # their commits.
        if latest.received_at <= made.made_at:
            return False
        before = db.scalar(
            select(WindowShare.share)
            .join(UsageReading, UsageReading.id == WindowShare.reading_id)
            .where(
                WindowShare.window_code == UsageWindow.SEVEN_DAY,
                UsageReading.id < latest.reading_id,
            )
            .order_by(UsageReading.id.desc())
            .limit(1)
        )
        return before is not None and figure.share < before

    def _offer(self, share: float) -> Offer | None:
        if share >= WALL:
            # Nothing runs at the wall: a run-out made there would be spent at
            # the watcher's next decision (DB 268), the halt back at once (D101).
            return None
        if share < self._second_limit:
            return self._allowance_from(share)
        return Offer(OverruleKind.RUN_OUT, None)

    def _allowance_from(self, share: float) -> Offer:
        """The allowance from a halt at `share`, under the second limit."""
        # Summed in decimal: a share is a percent ÷ 100, and a binary sum can
        # land a rounding error over the reading that reaches it (0.90 + 0.05 is
        # 0.9500000000000001).
        target = float(Decimal(repr(share)) + Decimal(repr(self._allowance)))
        return Offer(OverruleKind.ALLOWANCE, min(target, self._second_limit))

    def _holding(self, latest: _Latest, now: datetime) -> tuple[UsageWindow, ...]:
        """The windows whose halt holds at the latest reading: those whose halt
        it brings, but the week's where an overrule lifts it."""
        return tuple(
            window
            for window in WINDOWS
            if self._reaches(latest.usage, window, now)
            and not (window is UsageWindow.SEVEN_DAY and _lifted(latest))
        )

    def _reaches(self, usage: Usage, window: UsageWindow, now: datetime) -> bool:
        """Whether `usage` brings the halt of `window`, which an overrule may
        yet lift: it is at or over its limit, and does not count as reset."""
        figure = usage.windows.get(window)
        limit = self._limits[window]
        return (
            figure is not None
            and limit != 0
            and figure.share >= limit
            and not _has_reset(usage, figure, now)
        )

    def _held_since(self, db: Session, ended_at: datetime) -> bool:
        """Whether the week's halt held at `ended_at`, the last overrule's end,
        or after it: at the reading that was the latest then, or at one
        received after, each at or over the limit and, if stale, not a minute
        past its reset when it was first the latest after the end.

        The readings are never changed, and each is committed after every one
        before it (`UsageService.receive` holds the table's lock), so what the
        readings through one said is kept, and a later read reads only those
        after it; for another end than the one kept they are read from it on.
        """
        known = self._since_end
        if known is not None and known.ended_at == ended_at:
            if known.held:
                return True
            through = known.through
            read = UsageReading.id > through
        else:
            through = 0
            at_end = (
                select(UsageReading.id)
                .where(UsageReading.received_at <= ended_at, carries_figures())
                .order_by(UsageReading.id.desc())
                .limit(1)
                .scalar_subquery()
            )
            read = UsageReading.id >= func.coalesce(at_end, 0)
        holding = and_(
            WindowShare.share >= self._limits[UsageWindow.SEVEN_DAY],
            or_(
                UsageReading.stale.is_(False),
                func.greatest(UsageReading.received_at, ended_at)
                < WindowShare.resets_at + LIFT_AFTER,
            ),
        )
        read_through = db.execute(
            select(
                func.max(UsageReading.id).label("last"),
                func.bool_or(holding).label("held"),
            )
            .select_from(UsageReading)
            .outerjoin(
                WindowShare,
                and_(
                    WindowShare.reading_id == UsageReading.id,
                    WindowShare.window_code == UsageWindow.SEVEN_DAY,
                ),
            )
            .where(read)
        ).one()
        last: int | None = read_through.last
        found = _SinceEnd(
            ended_at, through if last is None else last, read_through.held is True
        )
        self._since_end = found
        return found.held

    def _since(self, db: Session, window: UsageWindow, through: int) -> datetime:
        """When the halt of `window`, which the Usage Reading `through` holds,
        began: the receipt of the earliest of the readings that held it over
        their time as the latest, unbroken up to `through` — each at or over
        the limit, and a stale one not past its minute when the next was
        received — or, for the week, the end of an overrule that held since, at
        which it held again."""
        limit = self._limits[window]
        result = db.execute(
            select(
                UsageReading.received_at,
                UsageReading.stale,
                WindowShare.share,
                WindowShare.resets_at,
            )
            .outerjoin(
                WindowShare,
                and_(
                    WindowShare.reading_id == UsageReading.id,
                    WindowShare.window_code == window,
                ),
            )
            .where(UsageReading.id <= through, carries_figures())
            .order_by(UsageReading.id.desc())
            .execution_options(yield_per=_PAGE)
        )
        since: datetime | None = None
        try:
            for received_at, stale, share, resets_at in result:
                if share is None or share < limit:
                    break
                if since is not None and stale and since >= resets_at + LIFT_AFTER:
                    break
                since = received_at
        finally:
            result.close()
        # The reading `through` holds the halt.
        assert since is not None
        if window is UsageWindow.SEVEN_DAY:
            ended = db.scalar(
                select(func.max(QuotaOverrule.ended_at)).where(
                    QuotaOverrule.took_hold_at.is_not(None)
                )
            )
            if ended is not None and ended > since:
                return ended
        return since


class UsageWatcher:
    """The halts' turns, told as they turn (design 2 §8.2, *The usage
    watcher*), and the week's usage, as it moves."""

    def __init__(
        self,
        container: "ServiceContainer",
        supervisor: Supervisor,
        usage_service: UsageService,
        usage_halts: UsageHalts,
    ) -> None:
        """Hear every reading with figures the usage service records, and
        register the stale fallback's timer.

        Args:
            container: Gives each decision its database session, and the gate
                and the conditions a turn moves
            supervisor: Runs the timer on the scheduler's tick
            usage_service: Tells of each reading it records
            usage_halts: Decides the halts
        """
        self._container = container
        self._halts = usage_halts
        self._lock = threading.Lock()
        self._told: tuple[UsageWindow, ...] = ()
        self._told_week: WeekMark | None = None
        usage_service.subscribe(self.reevaluate)
        supervisor.register_timer(TIMER, self.run_timer, needs_controller=False)

    def reevaluate(self) -> None:
        """At a reading recorded: decide the halts from it, telling of a turn,
        of an overrule that took hold or ended, and of the figures a halt that
        holds shows."""
        self._decide_apart(recorded=True)

    def overruled(self) -> None:
        """At an overrule made while the week's halt held, once its commit is
        done: the halt lifted, the gate asked again and the conditions told,
        whatever this process last told."""
        self._decide_apart(made=True)

    def preapproved(self) -> None:
        """At an overrule made ahead of the week's next halt, or one taken
        back, once its commit is done: the conditions told, though no halt
        turned, since the week's halt's notification may stand no more (DB
        642)."""
        self._decide_apart(ahead=True)

    def run_timer(self, db: Session) -> None:
        """The stale fallback, on the scheduler's tick (F135.8): a stale
        window past its minute lifts its halt and ends the overrules open."""
        self._decide(db)

    def _decide_apart(
        self, *, recorded: bool = False, made: bool = False, ahead: bool = False
    ) -> None:
        # A session of its own, not `scoped_session`: an overrule's request
        # calls this among its after-commit callbacks, which a nested
        # `scoped_session` would run again.
        db: Session = self._container.session_maker()()
        try:
            self._decide(db, recorded=recorded, made=made, ahead=ahead)
        finally:
            db.close()

    def _decide(
        self,
        db: Session,
        *,
        recorded: bool = False,
        made: bool = False,
        ahead: bool = False,
    ) -> None:
        # What becomes of the overrules, its commit, the read and the swap
        # under one lock: of two decisions at once, the later read is the one
        # told, and the gate and the conditions, each on a session of its own,
        # read what was written.
        with self._lock:
            moved = self._halts.decide(db)
            db.commit()
            holding = self._halts.holding(db)
            told, self._told = self._told, holding
            week = self._halts.week_mark(db)
            told_week, self._told_week = self._told_week, week
        for window in WINDOWS:
            if (window in holding) == (window in told):
                continue
            if window in holding:
                logger.warning("%s holds: work items' starts are held", _WORDS[window])
            else:
                logger.info("%s lifted: held work items go on", _WORDS[window])
        turned = holding != told or made
        effects = []
        if self._halts.stops(holding) and _work_runs(db):
            effects.append(self._container.session_start_service().hard_stop)
        if turned:
            effects.append(self._container.session_start_service().release_held)
            effects.append(self._container.halt_file_service().request)
            effects.append(self._container.session_start_service().send_nudges)
        elif recorded and _walled(db):
            effects.append(self._container.session_start_service().send_nudges)
        if turned or moved or ahead or (recorded and holding):
            effects.append(self._container.condition_service().tell)
        if week != told_week:
            effects.append(self._container.week_usage_service().tell)
        # The reads end first: the effects open sessions of their own, which
        # this one's connection, held, would wait for beside it.
        db.commit()
        for effect in effects:
            # An effect that fails keeps the turn from no other.
            try:
                effect()
            except Exception:
                logger.exception("Usage halt effect %r failed", effect)


def _walled(db: Session) -> bool:
    """Whether a Session is `failed` with its nudge owed: its turn died at
    the quota wall."""
    return bool(
        db.scalar(
            select(
                select(AgentSession.id)
                .where(
                    AgentSession.nudge_owed_at.is_not(None),
                    AgentSession.state_code == SessionState.FAILED,
                )
                .exists()
            )
        )
    )


def _work_runs(db: Session) -> bool:
    """Whether a work item's Session is `running`."""
    return bool(
        db.scalar(
            select(
                select(AgentSession.id)
                .where(
                    AgentSession.kind_code == WORK_KIND,
                    AgentSession.state_code == SessionState.RUNNING,
                )
                .exists()
            )
        )
    )
