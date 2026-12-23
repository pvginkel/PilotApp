"""The subscription's usage, as KubeCoder's controller reads it (design 4 §6;
F135.8, F135.10; DB Usage Reading and Window Share, decision 67).

The fleet consumer hands it every `usage` frame of the fleet stream, one at
each poll and at each connect, so the controller's route is never read. A
reading that carries figures, the usage endpoint's answer or both is recorded
as a Usage Reading, with a Window Share per window and the answer whole, when
it is not older than the latest recorded and its `taken_at`, its `stale` or its
answer differs from that one's (DB 274): so every poll's is kept, and one that
comes again, a failing poll's or a connect's, is not. A window Pilot does not
know is logged and left out. Why a reading is stale is the log's alone.

A reading may carry no figures: the endpoint's answer gave neither window, or
the controller, just started, has read none yet. It is kept for its answer, and
everything here but the comparison above passes over it, as if it had not come:
the latest reading that the halts, the overrules, the nudges and the quota weeks
read is the latest that carries figures (`carries_figures`). Each reading
recorded with figures is told to the listeners, the halts' watcher among them,
once its commit is done.

The answer is kept for an analysis later: nothing halts on it (DB 709). It holds
what the subscription spends, so no log line, error or metric shows any of it.

Two processes at once each receive every reading: the table's lock, held from
the comparison to the commit, lets one of them record it.
"""

import logging
import math
import threading
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

from prometheus_client import Gauge
from sqlalchemy import ColumnElement, and_, func, select, text
from sqlalchemy.orm import Session

from app.database import scoped_session
from app.models import UsageReading, WindowShare
from app.models.reference import UsageWindow
from app.services.controller_shapes import ControllerUsageReading, ControllerUsageWindow
from app.utils.jsonb import storable

if TYPE_CHECKING:
    from app.services.container import ServiceContainer

logger = logging.getLogger(__name__)

type ReadingListener = Callable[[], None]

READING_AGE = Gauge(
    "pilot_usage_reading_age_seconds",
    "How old the usage figures this process holds are: 0 while fresh, current "
    "to within the controller's poll; the seconds since their takenAt while "
    "stale; NaN before the first reading with figures",
)


@dataclass(frozen=True)
class WindowFigure:
    """A window's used share of its quota, and when the window resets."""

    share: float
    """A fraction, unclamped: it may pass 1."""
    resets_at: datetime


@dataclass(frozen=True)
class Usage:
    """A reading's figures: when the poll got them, whether it has failed
    since, and the figure of each window the reading carries."""

    taken_at: datetime
    stale: bool
    """The latest poll got no answer the controller could read: the figures are
    the last such answer's."""
    windows: Mapping[UsageWindow, WindowFigure]


class _Answer(dict[str, Any]):
    """The usage endpoint's answer, on its way to its row: a failed statement's
    error writes its parameters by their `repr`, and the log holds the error."""

    def __repr__(self) -> str:
        return "<the usage endpoint's answer>"


def carries_figures(
    reading: type[UsageReading] = UsageReading,
) -> ColumnElement[bool]:
    """Whether `reading`, the Usage Reading or an alias of it a statement reads,
    carries figures, a Window Share or two: one without was recorded for its
    answer alone, and whatever decides on the usage passes over it."""
    # Its own read of the shares, also in a statement that reads them too.
    return reading.id.in_(select(WindowShare.reading_id).correlate(None))


def latest_reading(db: Session) -> UsageReading | None:
    """The latest Usage Reading recorded that carries figures, the one the
    halts read (DB 274); None before the first."""
    return db.scalars(
        select(UsageReading)
        .where(carries_figures())
        .order_by(UsageReading.id.desc())
        .limit(1)
    ).first()


def latest(db: Session) -> Usage | None:
    """The figures of the latest reading that carries some; None before the
    first."""
    reading = latest_reading(db)
    return None if reading is None else _usage(db, reading)


def recorded(db: Session, reading_id: int) -> Usage:
    """The figures of the Usage Reading `reading_id`, one that carries some."""
    return _usage(db, db.get_one(UsageReading, reading_id))


def answer_with(db: Session, usage: Usage) -> dict[str, Any] | None:
    """The usage endpoint's answer that came with the figures of `usage`, the
    latest reading's: that of the first reading recorded with their `taken_at`,
    fresh or stale, since a later one's may be an answer the controller could
    not read the windows from (F196.4). None where that reading has none."""
    # The readings are never pruned, and their `taken_at` only rises: read from
    # the last of the figures before these on, not from the table's start.
    before = (
        select(func.max(UsageReading.id))
        .where(UsageReading.taken_at < usage.taken_at)
        .scalar_subquery()
    )
    return db.scalars(
        select(UsageReading.answer)
        .where(
            UsageReading.id > func.coalesce(before, 0),
            UsageReading.taken_at == usage.taken_at,
        )
        .order_by(UsageReading.id)
        .limit(1)
    ).first()


def _usage(db: Session, reading: UsageReading) -> Usage:
    shares = db.scalars(
        select(WindowShare).where(WindowShare.reading_id == reading.id)
    ).all()
    # The figures' own time: a reading that carries some has it.
    assert reading.taken_at is not None
    return Usage(
        reading.taken_at,
        reading.stale,
        {
            share.window_code: WindowFigure(share.share, share.resets_at)
            for share in shares
        },
    )


class UsageService:
    """The usage readings received, recorded, and the latest held."""

    def __init__(self, container: "ServiceContainer") -> None:
        """Hold no reading yet, with no listener, and read the gauge from
        this instance.

        Args:
            container: Gives each reading's record its database session
        """
        self._container = container
        self._lock = threading.Lock()
        self._held: Usage | None = None
        self._listeners: list[ReadingListener] = []
        READING_AGE.set_function(self._age)

    def subscribe(self, listener: ReadingListener) -> None:
        """Call `listener` once each reading with figures this service records
        has committed."""
        self._listeners.append(listener)

    def receive(self, reading: ControllerUsageReading) -> None:
        """Record the reading the controller served when it is one to record,
        and hold its figures unless they are older than the latest recorded;
        a reading recorded with figures tells the listeners once its commit is
        done."""
        usage = _figures(reading)
        if usage is None and reading.answer is None:
            logger.info(
                "Usage reading without figures or an answer (%s): the latest "
                "recorded stands",
                reading.stale_reason,
            )
            return
        answer = None if reading.answer is None else _Answer(storable(reading.answer))
        recorded: int | None = None
        with scoped_session(self._container) as db:
            db.execute(text("LOCK TABLE usage_readings IN EXCLUSIVE MODE"))
            # Stamped under the lock, which a Quota Overrule's make takes too:
            # a reading's receipt and an overrule's making order as their
            # commits, as the overrule's end reads them (DB 268).
            received_at = datetime.now(UTC)
            # A reading without a `taken_at` has no age: the one before it does.
            last_taken_at = db.scalar(
                select(UsageReading.taken_at)
                .where(UsageReading.taken_at.is_not(None))
                .order_by(UsageReading.id.desc())
                .limit(1)
            )
            if (
                reading.taken_at is not None
                and last_taken_at is not None
                and reading.taken_at < last_taken_at
            ):
                logger.info(
                    "Usage reading %s: older than the latest recorded, taken at "
                    "%s, and ignored",
                    _named(reading),
                    last_taken_at.isoformat(),
                )
                return
            if _is_latest(db, reading, answer):
                logger.info(
                    "Usage reading %s: unchanged since the latest recorded",
                    _named(reading),
                )
            else:
                recorded = _record(db, reading, usage, answer, received_at)
                logger.info(
                    "Usage reading %d recorded, %s: %s%s",
                    recorded,
                    _named(reading),
                    "no figures" if usage is None else _shares(usage),
                    f"; stale ({reading.stale_reason})" if reading.stale else "",
                )
        if usage is None:
            return
        with self._lock:
            self._held = usage
        if recorded is not None:
            for listener in self._listeners:
                listener()

    def _age(self) -> float:
        with self._lock:
            held = self._held
        if held is None:
            return math.nan
        if not held.stale:
            return 0.0
        return (datetime.now(UTC) - held.taken_at).total_seconds()


def _figures(reading: ControllerUsageReading) -> Usage | None:
    """The figures of the windows Pilot knows, None where the reading carries
    none; a window Pilot does not know is logged."""
    windows: dict[UsageWindow, WindowFigure] = {}
    for window in reading.windows:
        if isinstance(window, ControllerUsageWindow):
            windows[UsageWindow(window.window)] = WindowFigure(
                window.share, window.resets_at
            )
        else:
            logger.warning(
                "Usage window %s is one Pilot does not know: left out", window.window
            )
    if reading.taken_at is None or not windows:
        return None
    return Usage(reading.taken_at, reading.stale, windows)


def _is_latest(
    db: Session, reading: ControllerUsageReading, answer: _Answer | None
) -> bool:
    """Whether the reading is the latest recorded again (DB 274). PostgreSQL
    compares the answers, each as `jsonb` holds it."""
    return bool(
        db.scalar(
            select(
                and_(
                    UsageReading.taken_at.is_not_distinct_from(reading.taken_at),
                    UsageReading.stale == reading.stale,
                    UsageReading.answer.is_not_distinct_from(answer),
                )
            )
            .order_by(UsageReading.id.desc())
            .limit(1)
        )
    )


def _record(
    db: Session,
    reading: ControllerUsageReading,
    usage: Usage | None,
    answer: _Answer | None,
    received_at: datetime,
) -> int:
    row = UsageReading(
        taken_at=reading.taken_at,
        received_at=received_at,
        stale=reading.stale,
        answer=answer,
    )
    db.add(row)
    db.flush()
    if usage is not None:
        db.add_all(
            WindowShare(
                reading_id=row.id,
                window_code=window,
                share=figure.share,
                resets_at=figure.resets_at,
            )
            for window, figure in usage.windows.items()
        )
    return row.id


def _named(reading: ControllerUsageReading) -> str:
    """How the log names a reading: when its figures were taken, and whether
    the endpoint's answer came with it."""
    taken = (
        "before any figures"
        if reading.taken_at is None
        else f"taken at {reading.taken_at.isoformat()}"
    )
    return f"{taken}, {'without' if reading.answer is None else 'with'} an answer"


def _shares(usage: Usage) -> str:
    return ", ".join(
        f"{window} {figure.share} to {figure.resets_at.isoformat()}"
        for window, figure in usage.windows.items()
    )
