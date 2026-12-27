"""The clock a halted run's nudge waits by, where no usage halt decides when
it goes (F135.3, F135.8; D379, D381).

A work item's turn that ended on a `halted:` line (`halted_line`) owes its
nudge, sent once nothing holds it. The line may name a usage limit that no
halt of Pilot's covered as the turn ended: one Pilot does not follow, or one
its readings had not shown yet. No reading tells when such a limit lifts, so
the nudge goes by the clock: a minute after the reset the line names
(`LIFT_AFTER`), at once where that minute has passed as the turn ends, and
`TRY_AGAIN` after the turn's end where it names none that can be read. A halt
that held as the turn ended decides by its lift, whatever the line names; a
project's pause is no such halt, and its run waits for both.

No run is woken in a loop: a nudge's own turn that ends on the line again
waits `TRY_AGAIN` from its end where the line gives nothing new to wait for,
no limit or a reset that had passed before that turn began, and neither a halt
nor a pause held at any moment of the turn. It had the nudge it waited for,
and another at once would meet the same stop.

The wait is read, at every ask, from the Session's last message, its latest
Turn, the usage readings and the overrules, and its project's transitions. It
is never stored and has no Hold, so it stands as it was after a restart. A
halt or a pause that begins meanwhile holds the nudge beside it.
"""

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import ProjectTransition, Turn
from app.models import Session as AgentSession
from app.models.reference import TransitionKind, TurnCause
from app.schemas.timeline_work import LimitWait
from app.services.halted_line import ended_on, named_reset, names_limit
from app.services.project_uses import project_id_of
from app.services.usage_halts import LIFT_AFTER, UsageHalts

TRY_AGAIN = timedelta(hours=1)
"""How long after its turn's end a run is tried again that no reset tells the
time of (D381)."""


@dataclass(frozen=True)
class ClockWait:
    """What a nudge waits for by the clock."""

    at: datetime
    """The reset the line named, or the time of the next try."""
    limit: LimitWait | None
    """Which of the two it is; None for the next try of a run whose line names
    no limit."""

    def holds(self, now: datetime) -> bool:
        """Whether it holds the nudge at `now`: until its time, a reset's a
        minute later."""
        if self.limit is LimitWait.RESET:
            now -= LIFT_AFTER
        return now < self.at


def clock_wait(
    db: Session, session: AgentSession, halts: UsageHalts
) -> ClockWait | None:
    """What the nudge owed to the Session, `idle`, its turn ended on a
    `halted:` line, waits for by the clock now; None where it waits for
    nothing by it."""
    turn = db.execute(
        select(Turn.started_at, Turn.ended_at, Turn.cause_code)
        .where(Turn.session_id == session.id)
        .order_by(Turn.seq.desc())
        .limit(1)
    ).one()
    # An `idle` Session's turn has ended.
    assert turn.ended_at is not None
    wait = _wait(db, session, halts, turn.started_at, turn.ended_at, turn.cause_code)
    return wait if wait is not None and wait.holds(datetime.now(UTC)) else None


def _wait(
    db: Session,
    session: AgentSession,
    halts: UsageHalts,
    start: datetime,
    end: datetime,
    cause: TurnCause,
) -> ClockWait | None:
    """What the nudge waits for by the clock after the Session's turn from
    `start` to `end`, sent for `cause`, its time come or not."""
    if halts.held_during(db, end, end):
        return None
    lines = ended_on(db, session.id)
    limited = names_limit(lines)
    reset = named_reset(lines)
    again = ClockWait(end + TRY_AGAIN, LimitWait.RETRY if limited else None)
    if limited and reset is None:
        return again
    if (
        cause is TurnCause.NUDGE
        and (reset is None or reset <= start)
        and not halts.held_during(db, start, end)
        and not paused_during(db, project_id_of(session), start, end)
    ):
        return again
    return None if reset is None else ClockWait(reset, LimitWait.RESET)


def paused_during(
    db: Session, project_id: uuid.UUID, start: datetime, end: datetime
) -> bool:
    """Whether the project was paused at any moment from `start` through
    `end`, as its Project Transitions stood then."""
    switches = (
        select(ProjectTransition.kind_code)
        .where(
            ProjectTransition.project_id == project_id,
            ProjectTransition.kind_code.in_(
                (TransitionKind.PAUSED, TransitionKind.RESUMED)
            ),
        )
        .order_by(ProjectTransition.at.desc(), ProjectTransition.id.desc())
    )
    before = db.scalar(switches.where(ProjectTransition.at <= start).limit(1))
    return before is TransitionKind.PAUSED or TransitionKind.PAUSED in db.scalars(
        switches.where(ProjectTransition.at > start, ProjectTransition.at <= end)
    )
