"""A Session's Holds (DB Usage, Hold; assertions 360 to 362 and 559): the
record of what Pilot kept one Session from.

A Hold is one period in which Pilot kept a Session from running for one
reason, of the Hold Kind of that reason. A start the gate keeps `held` is held
for the gate's reason (`start_gate.held_reason`), which the gate gives in its
order. A Session at rest that is owed its nudge is held for the first reason,
in that order, that withholds the nudge (`at_rest`): a usage halt, its
project's pause or a Store Update. One Hold of a Session is open at a time: a
reason that changes ends the Hold and starts the next at the same moment, and
so does a held start taking a rest's place. Each is written in the transaction
that moves its Session, reads the gate for it or reads what keeps it at rest,
under the Session's lock, by whichever process does. The gate and the nudge
decide from what they read themselves, never from a Hold, and a screen reads
the gate's reason at display (decision 53). What Holds do decide is what
becomes of a start's environment. A held start's open one decides whether it
is kept up (`KEEPS_NOTHING_UP`; `lease_registrations`; F171.1). The last one
of a pause or a usage halt, an ended one too, is a part of the start's try, by
which its tree is made afresh once more (`session_start_environment`).
"""

from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Hold, Item, Project
from app.models import Session as AgentSession
from app.models.reference import HoldKind, ProjectState
from app.schemas.timeline_work import HeldReason
from app.services.session_use import SessionUse
from app.services.start_gate import HALTS, Held, held_reason
from app.services.store_update_service import unlifted
from app.services.usage_halts import UsageHalts

KINDS = {
    HeldReason.WEEK_HALT: HoldKind.WEEK_HALT,
    HeldReason.FIVE_HOUR_HALT: HoldKind.FIVE_HOUR_HALT,
    HeldReason.PAUSED: HoldKind.PAUSE,
    HeldReason.STORE_UPDATE: HoldKind.STORE_UPDATE,
    HeldReason.CONTROLLER_UNREACHABLE: HoldKind.OUTAGE,
    HeldReason.SLOT: HoldKind.SLOT,
    HeldReason.QUEUE: HoldKind.QUEUE,
    HeldReason.CONVERSATION: HoldKind.CONVERSATION,
}
"""The Hold Kind of each of the gate's reasons, one to one."""

KEEPS_NOTHING_UP = frozenset(
    {HoldKind.WEEK_HALT, HoldKind.FIVE_HOUR_HALT, HoldKind.PAUSE}
)
"""The kinds under which a held start keeps no environment up: a usage halt or
a pause can last for days, and a full node needs the place for work that can
run. Under any other a start's environment waits for it (F171.1)."""


def turn_hold(
    db: Session, session: AgentSession, held: Held | None, at: datetime
) -> HoldKind | None:
    """Under the Session's lock: its Holds as the gate has it at `at`, kept
    waiting for `held`, None where the gate keeps it no longer. Its open Hold
    of that reason's kind stands; one of another kind ends, and the next
    starts at the same moment (DB 362); with none open, one starts; and with
    no reason the open one ends. Returns the kind that stood before; None
    with none open."""
    kind = None if held is None else KINDS[held.reason]
    standing = db.scalars(
        select(Hold).where(Hold.session_id == session.id, Hold.ended_at.is_(None))
    ).one_or_none()
    before = None if standing is None else standing.kind_code
    if standing is not None:
        if standing.kind_code is kind:
            return before
        # `at` may be read before the Session's lock was taken, or by another
        # process's clock than the one the Hold started by.
        at = max(at, standing.started_at)
        standing.ended_at = at
        # Before the next one's insert: `uq_holds_open_session_id`.
        db.flush()
    if kind is not None:
        db.add(Hold(session_id=session.id, kind_code=kind, started_at=at))
        db.flush()
    return before


def at_rest(
    db: Session, session: AgentSession, halts: UsageHalts, use: SessionUse
) -> Held | None:
    """Why Pilot keeps the Session of the use `use`, at rest, from the nudge
    it is owed: the first, in the gate's order (`held_reason`), of those of a
    usage halt, its project's pause, but for a job it lets through, and a
    Store Update unlifted that its use's gate takes. None where it is owed no
    nudge; where none of the three withholds it, one at the quota wall that
    waits for quota alone among them; and where its nudge goes out no more,
    its item done or its project finished or archived."""
    if session.nudge_owed_at is None:
        return None
    done_at, standing, archived, paused = db.execute(
        select(Item.done_at, Project.state_code, Project.archived, Project.paused)
        .join(Project, Project.id == Item.project_id)
        .where(Item.id == session.id)
    ).one()
    if done_at is not None or archived or standing is ProjectState.FINISHED:
        return None
    gate = use.gate(db, session)
    return held_reason(
        gate=gate,
        halted=None if HALTS.isdisjoint(gate) else halts.halted(db),
        paused=paused,
        let_through=use.let_through(db, session),
        updating=HeldReason.STORE_UPDATE in gate and unlifted(db) is not None,
        unreachable=False,
        filled=None,
        queued=False,
        conversing=False,
    )


def turn_rest(
    db: Session,
    session: AgentSession,
    halts: UsageHalts,
    use: SessionUse,
    at: datetime,
) -> None:
    """Under the lock of a Session of the use `use` the gate does not hold:
    its Holds as what keeps it at rest reads at `at` (`at_rest`), turned as
    `turn_hold` turns them."""
    turn_hold(db, session, at_rest(db, session, halts, use), at)
