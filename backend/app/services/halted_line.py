"""The `halted:` line a work item's turn ends on where its run stopped halfway
(F135.3, F141.3; D379, D380).

A run that stops with its work unfinished, for the halt file or for a usage
limit, writes `halted: <where it stopped>` on a line of its own in its turn's
last message, as the text under every worker's brief asks, and copies there
the line the workflow's loop printed. By that line alone its turn's end leaves
it open, its nudge owed (`WorkItemUse.ended`). Any line of the message that
opens on the word counts, its case and the Markdown around it aside; the word
inside a sentence does not.
"""

import re
import uuid
from collections.abc import Iterable
from datetime import UTC, datetime

from sqlalchemy.orm import Session

from app.models.reference import RecordKind
from app.services.session_record_service import read_records

_OPENS = re.compile(
    r"(?:[\s>*_`~#+-]|\d+[.)]\s)*halted[*_`~]*:",
    re.IGNORECASE,
)
"""A line's opening on the word: behind a quote's, a heading's or a list's
mark and an emphasis's or a code span's, which may close before the colon."""

_LIMIT = re.compile(r"\bthe account['’]s usage limit\b", re.IGNORECASE)
"""The workflow's words for a usage limit that cut the work off, in the line
its loop prints: "<where> — the account's usage limit, resets <time>"."""

_RESET = re.compile(
    _LIMIT.pattern + r",\s+resets\s+"
    r"(\d{4}-\d\d-\d\dT\d\d:\d\d(?::\d\d(?:\.\d+)?)?(?:Z|[+-]\d\d:\d\d))",
    re.IGNORECASE,
)
"""The reset the loop's line gives after those words, an ISO time with its
offset, whatever follows on it; "no reset time read" stands in its place where
the loop read none."""


def halted_lines(message: str | None) -> tuple[str, ...]:
    """The lines of a turn's last `message` that open on `halted:`, in order;
    none where the turn did not end on one."""
    return tuple(
        line for line in (message or "").splitlines() if _OPENS.match(line) is not None
    )


def names_limit(lines: Iterable[str]) -> bool:
    """Whether one of the `halted:` `lines` names a usage limit, in the
    workflow's words, as what cut the work off."""
    return any(_LIMIT.search(line) is not None for line in lines)


def named_reset(lines: Iterable[str]) -> datetime | None:
    """The reset of the usage limit that the `halted:` `lines` name, the last
    to come where they give more than one; None where they give none, or none
    that can be read."""
    resets = [
        reset
        for line in lines
        for found in _RESET.finditer(line)
        if (reset := _time(found[1])) is not None
    ]
    return max(resets, default=None)


def _time(text: str) -> datetime | None:
    """The moment the ISO time `text`, written by a worker, gives; None where
    it is none."""
    try:
        return datetime.fromisoformat(text).astimezone(UTC)
    except (ValueError, OverflowError):
        return None


def ended_on(db: Session, session_id: uuid.UUID) -> tuple[str, ...]:
    """The `halted:` lines of the last message of the Session's latest turn to
    end with a `result` (`halted_lines`)."""
    latest = read_records(
        db, session_id, kind=RecordKind.RESULT, limit=1, newest_first=True
    )
    if not latest:
        return ()
    text = latest[0].record.payload.get("result")
    return halted_lines(text if isinstance(text, str) else None)
