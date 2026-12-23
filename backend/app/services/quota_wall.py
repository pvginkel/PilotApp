"""The quota wall (F135.3; the ruling on the wall, 2026-10-30; DB 232, 266).

A turn dies at the quota wall when Claude refuses it for the subscription's
quota; Pilot does nothing there (decision 66). A work item's or a job's
Session found ended so owes the nudge, sent once there is quota again; a
Chat's never does. Two signals tell the wall, both required. The turn's own
recorded stream shows it: a `rate_limit_event` line that gives a window the
`status` `rejected` (design 4 §2), or the `result` line's limit error, an
error the API answered `429` or Claude words as a limit reached. And a reading
confirms it: a window's share at or over 1 in the Usage Reading at the turn's
end, the latest received by then, or in one after it, through the first fresh
one. That fresh one confirms it too where a window dropped since the end: the
quota is back, as after a turn that died shortly before the week's reset, no
reading having shown the wall.

The Session's `nudge_owed_at` is its turn's end from the moment its stream
shows the wall, so the wait for the deciding reading holds across a restart:
a `failed` Session with its nudge owed is at the wall, its nudge sent once a
reading confirmed the wall and there is quota again. The first fresh reading
after the end, none through it confirming the wall, decides the wall missed:
no nudge is owed, and the failed end it is follows then
(`SessionStartService`). A stale one never does, since its figures can be older
than the turn's end, and one that carries no figures, recorded for the usage
endpoint's answer alone, is passed over, as if it had not come. Of the readings,
`id` gives the order in which they were received.

There is quota again when no window of the latest reading is at or over 1, a
stale reading's window counting as reset a minute past its `resets_at`
(F135.8; DB 266).
"""

import re
import uuid
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session, aliased

from app.models import UsageReading, WindowShare
from app.models.reference import RecordKind, UsageWindow
from app.services.session_record_service import read_records
from app.services.usage_halts import LIFT_AFTER, WALL
from app.services.usage_service import Usage, carries_figures, latest, recorded

REJECTED = "rejected"
"""A window's `status` once Claude refuses its calls."""

_LIMIT_STATUS = 429

_LIMIT_WORDS = re.compile(
    r"\blimit reached\b|\bhit your (?:[\w-]+ )?limit\b", re.IGNORECASE
)
"""Claude's words for a usage limit reached, as its `result` line gives
them: "hit your limit", or with the window named, "hit your weekly limit",
as the first real wall's did (P-136)."""

_SIGNS = ("rate_limit_event", "result")
"""The `type`s of the lines that may show the wall."""

_PAGE = 64
"""The records one read of a Turn's lines of a sign takes."""


def shows_wall(line: Any) -> bool:
    """Whether the raw line `claude` printed shows the wall: a
    `rate_limit_event` whose window, the one `rateLimitType` names or one of
    `unifiedWindows`, is `rejected`, or a `result` line's limit error."""
    if not isinstance(line, dict):
        return False
    if line.get("type") == "rate_limit_event":
        info = line.get("rate_limit_info")
        if not isinstance(info, dict):
            return False
        windows = info.get("unifiedWindows")
        statuses = [info.get("status")]
        if isinstance(windows, dict):
            statuses += [
                window.get("status")
                for window in windows.values()
                if isinstance(window, dict)
            ]
        return REJECTED in statuses
    if line.get("type") == "result" and line.get("is_error") is True:
        words = line.get("result")
        return line.get("api_error_status") == _LIMIT_STATUS or (
            isinstance(words, str) and _LIMIT_WORDS.search(words) is not None
        )
    return False


def turn_shows_wall(db: Session, session_id: uuid.UUID, turn_id: int) -> bool:
    """Whether the Turn's recorded stream shows the wall (`shows_wall`)."""
    for sign in _SIGNS:
        after = 0
        while True:
            page = read_records(
                db,
                session_id,
                after=after,
                turn_id=turn_id,
                kind=RecordKind.CLAUDE,
                payload_type=sign,
                limit=_PAGE,
            )
            if any(shows_wall(stored.record.payload) for stored in page):
                return True
            if len(page) < _PAGE:
                break
            after = page[-1].record.seq
    return False


class Verdict(StrEnum):
    """What the readings say of the wall a turn ended at."""

    UNDECIDED = "undecided"
    """No reading confirms it, and no fresh one came since: it waits for one."""
    CONFIRMED = "confirmed"
    """A reading shows the wall, or the quota back since."""
    MISSED = "missed"
    """The first fresh reading came, and none through it confirms it."""


def verdict(db: Session, at: datetime) -> Verdict:
    """What the readings say of the wall a turn ended at `at`: the reading at
    `at` and those after it, through the first fresh one, each one that carries
    figures."""
    end = (
        select(UsageReading.id)
        .where(UsageReading.received_at <= at, carries_figures())
        .order_by(UsageReading.id.desc())
        .limit(1)
        .scalar_subquery()
    )
    after = aliased(UsageReading)
    first_fresh = (
        select(after.id)
        .where(
            after.id > func.coalesce(end, 0),
            after.stale.is_(False),
            carries_figures(after),
        )
        .order_by(after.id)
        .limit(1)
        .scalar_subquery()
    )
    # One statement for both: a reading received by `at` that commits between
    # two would be taken for one after it.
    span = db.execute(select(end.label("end"), first_fresh.label("first_fresh"))).one()
    end_id: int | None = span.end
    fresh_id: int | None = span.first_fresh
    shown = select(WindowShare.id).where(
        WindowShare.reading_id >= (end_id or 0), WindowShare.share >= WALL
    )
    if fresh_id is not None:
        shown = shown.where(WindowShare.reading_id <= fresh_id)
    if db.scalar(select(shown.exists())):
        return Verdict.CONFIRMED
    if fresh_id is None:
        return Verdict.UNDECIDED
    if end_id is not None and _dropped(recorded(db, end_id), recorded(db, fresh_id)):
        return Verdict.CONFIRMED
    return Verdict.MISSED


def _dropped(before: Usage, after: Usage) -> bool:
    """Whether a window dropped from `before` to `after`: its share lower, or
    the five-hour window gone, which has reset, since the usage endpoint leaves
    it out while none is open."""
    for window, figure in before.windows.items():
        now = after.windows.get(window)
        if now is None:
            if window is UsageWindow.FIVE_HOUR:
                return True
        elif now.share < figure.share:
            return True
    return False


def quota_back(db: Session) -> bool:
    """Whether there is quota again: no window of the latest reading at or
    over 1, a stale one's past its minute counting as reset; True before the
    first reading."""
    usage = latest(db)
    if usage is None:
        return True
    now = datetime.now(UTC)
    return not any(
        figure.share >= WALL
        and not (usage.stale and now >= figure.resets_at + LIFT_AFTER)
        for figure in usage.windows.values()
    )
