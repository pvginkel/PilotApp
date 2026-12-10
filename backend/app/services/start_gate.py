"""The gate every start passes (design 2 §13.4, §13.5, §8.2, D11; design 5
D3; design 7 decision 3; F141.5, F143.4, F59.2, F135, F144.2; DB 229, 243,
266, 282).

Which of its reasons can hold a start is the start's use's
(`SessionUse.gate`); the gate reads them in its own order. A start is held
while a usage halt holds (`UsageHalts`), the week's or the five-hour's; while
its project is paused, a setup's never, a Retry's included, which runs under
the pause Create project writes (D083); while a Store Update is unlifted
(`store_update_service.unlifted`), the hold on the store's work; while the
controller is unreachable; while no slot is free: the work items running or
starting across every Project number the cross-project maximum, or those of
its Project the per-project one; while another job of its Project is before
it (`queued`); and while another Session runs or starts on the conversation
it resumes, in its Environment (`carried`; DB 183): a run's continuation and
its clarification run each wait for the other's turn to end. Where more than
one holds, the halt comes first, the week's before the five-hour's, then the
pause, then the store's update, then the outage — the halts, the update and
the outage the gold bar's —, then the slot, then the queue, then the
conversation.

The slot is counted under one app-wide lock (`WorkSlots.lock`), so two starts
never both take its last place, and the conversation is read under it, so two
runs of one conversation never both start. A start and an end of a use the
slot holds move the count: its end may open the gate, and either may move a
held one's count. An end of a use the queue holds may open the gate for its
Project's next.
"""

import uuid
from collections.abc import Callable, Collection
from dataclasses import dataclass
from functools import cache

from sqlalchemy import Select, and_, bindparam, exists, func, or_, select
from sqlalchemy.orm import Session, aliased

from app.models import Item, Work
from app.models import Session as AgentSession
from app.models.reference import SessionState, UsageWindow, WorkTrigger
from app.schemas.timeline import HeldReason
from app.utils.after_commit import after_commit

CHAT_KIND = "chat"

CONVERSATION_KIND = "conversation"
"""The Session Kind of a Conversation, a session outside Pilot's with Pilot
(DB decision 77)."""

WORK_KIND = "work"
"""The Session Kind the slot counts: a work item's, never a Chat's or a
job's (DB 243)."""

JOB_KIND = "job"
"""The Session Kind of Pilot's own background jobs (F59)."""

STORE_KINDS = (JOB_KIND, CHAT_KIND, CONVERSATION_KIND)
"""The Session Kinds the store's update stops, and holds the starts of (DB
229, 279)."""

COUNTED = (SessionState.RUNNING, SessionState.STARTING)
"""The states a work item holds a slot in."""

HALTED = {
    UsageWindow.SEVEN_DAY: HeldReason.WEEK_HALT,
    UsageWindow.FIVE_HOUR: HeldReason.FIVE_HOUR_HALT,
}
"""Why a work item's start is held, by the window whose halt holds it."""

HALTS = frozenset(HALTED.values())
"""The usage halts' reasons."""

SLOT_LOCK = 243
"""The key of the slot's advisory lock, the app's one advisory lock on a single
key: a member's notification lock takes two (`notification_reconcile_service`)."""

type SlotListener = Callable[[], None]


@dataclass(frozen=True)
class Held:
    """Why the gate holds a start."""

    reason: HeldReason
    running: int | None = None
    """The slot's: the running work items of the maximum that closed it;
    None for any other reason."""


def held_reason(
    *,
    gate: frozenset[HeldReason],
    halted: UsageWindow | None,
    paused: bool,
    setup: bool,
    updating: bool,
    unreachable: bool,
    filled: int | None,
    queued: bool,
    conversing: bool,
) -> Held | None:
    """Why the gate holds a start of a use whose reasons are `gate`
    (`SessionUse.gate`), where the halt of the window `halted` holds,
    None while neither does (`UsageHalts.halted`), in a project `paused` or
    not, a setup's start or not (`SessionUse.setup`), a Store Update unlifted
    (`updating`) or not, the controller `unreachable` or not, where `filled`
    running work items leave no slot (`WorkSlots.filled`), None while one is
    free, another job of its project is before it (`queued`) or not, and
    another Session carries the conversation it resumes (`conversing`) or
    not; None while the gate is open."""
    if halted is not None and HALTED[halted] in gate:
        return Held(HALTED[halted])
    if paused and HeldReason.PAUSED in gate and not setup:
        return Held(HeldReason.PAUSED)
    if updating and HeldReason.STORE_UPDATE in gate:
        return Held(HeldReason.STORE_UPDATE)
    if unreachable and HeldReason.CONTROLLER_UNREACHABLE in gate:
        return Held(HeldReason.CONTROLLER_UNREACHABLE)
    if filled is not None and HeldReason.SLOT in gate:
        return Held(HeldReason.SLOT, filled)
    if queued and HeldReason.QUEUE in gate:
        return Held(HeldReason.QUEUE)
    if conversing and HeldReason.CONVERSATION in gate:
        return Held(HeldReason.CONVERSATION)
    return None


def setups(db: Session, session_ids: Collection[uuid.UUID]) -> set[uuid.UUID]:
    """The setups among `session_ids` (F49), a Retry's included: the jobs of
    the Work Trigger `setup`, which the pause holds not."""
    if not session_ids:
        return set()
    return set(
        db.scalars(
            select(Work.id).where(
                Work.id.in_(list(session_ids)),
                Work.trigger_code == WorkTrigger.SETUP,
            )
        )
    )


def carried(db: Session, session: AgentSession) -> bool:
    """Whether another Session runs or starts now on the conversation the
    work item `session` resumes, in its Environment, which holds the
    conversation (DB 183), so that `session` waits for that Session's turn to
    end; never for no conversation, a fresh start's."""
    if session.conversation_id is None:
        return False
    return bool(
        db.scalar(
            select(
                exists().where(
                    AgentSession.conversation_id == session.conversation_id,
                    AgentSession.environment_id == session.environment_id,
                    AgentSession.id != session.id,
                    AgentSession.state_code.in_(COUNTED),
                )
            )
        )
    )


@cache
def _conversing() -> Select[uuid.UUID]:
    """`conversing`'s statement, built once, of the Sessions bound as `ids`."""
    other = aliased(AgentSession)
    return select(AgentSession.id).where(
        AgentSession.id.in_(bindparam("ids", expanding=True)),
        AgentSession.kind_code == WORK_KIND,
        select(other.id)
        .where(
            other.conversation_id == AgentSession.conversation_id,
            other.environment_id == AgentSession.environment_id,
            other.id != AgentSession.id,
            other.state_code.in_(COUNTED),
        )
        .correlate(AgentSession)
        .exists(),
    )


def conversing(db: Session, session_ids: Collection[uuid.UUID]) -> set[uuid.UUID]:
    """The work items among `session_ids` whose conversation another Session
    runs or starts on now (`carried`), as a screen reads them."""
    if not session_ids:
        return set()
    return set(db.scalars(_conversing(), {"ids": list(session_ids)}))


def queued(db: Session, session_ids: Collection[uuid.UUID]) -> set[uuid.UUID]:
    """The held jobs among `session_ids` that wait their turn (F59.2): another
    job of their Project is starting or running, or is held at an earlier
    place on the timeline, its work item's `seq`. A Chat never counts, nor a
    job stopped, failed or done.

    A job's `seq` is taken under its Project's row as it is placed, after
    every job of its Project already held, and a job before another holds it
    held or starting alike. So of a Project's jobs only the earliest held,
    starting or running ever goes on, whichever transactions read the queue
    at once, with no lock of the queue's own."""
    if not session_ids:
        return set()
    return set(db.scalars(_queued(), {"ids": list(session_ids)}))


@cache
def _queued() -> Select[uuid.UUID]:
    """`queued`'s statement, built once, of the Sessions bound as `ids`."""
    item = aliased(Item)
    ahead = aliased(AgentSession)
    ahead_item = aliased(Item)
    before = (
        select(ahead.id)
        .join(ahead_item, ahead_item.id == ahead.id)
        .where(
            ahead.project_id == AgentSession.project_id,
            ahead.kind_code == JOB_KIND,
            ahead.id != AgentSession.id,
            or_(
                ahead.state_code.in_(COUNTED),
                and_(
                    ahead.state_code == SessionState.HELD,
                    ahead_item.seq < item.seq,
                ),
            ),
        )
        .correlate(AgentSession, item)
        .exists()
    )
    return (
        select(AgentSession.id)
        .join(item, item.id == AgentSession.id)
        .where(
            AgentSession.id.in_(bindparam("ids", expanding=True)),
            AgentSession.kind_code == JOB_KIND,
            AgentSession.state_code == SessionState.HELD,
            before,
        )
    )


class WorkSlots:
    """The slot (§13.5): the maxima, the count under its lock, and the event
    of the count's move, which a work item's start and its end raise, and a
    job's end, which moves its Project's queue."""

    def __init__(self, work_max: int, project_max: int) -> None:
        """The slot of the maxima, with no listener yet.

        Args:
            work_max: The running work items across every Project that leave
                no slot (WORK_PARALLELISM_MAX)
            project_max: Those of one Project that leave its work items none
                (PROJECT_PARALLELISM_MAX)
        """
        self._work_max = work_max
        self._project_max = project_max
        self._listeners: list[SlotListener] = []

    def subscribe(self, listener: SlotListener) -> None:
        """Call `listener` once a transaction that began or ended a work
        item's run, or ended a job's, commits."""
        self._listeners.append(listener)

    def lock(self, db: Session) -> None:
        """Hold the slot until the transaction ends: a start that may move a
        work Session to `starting` takes it before it counts, so the count of
        the next waits for its commit. It comes after the Project's and the
        Session's rows and before any Environment's (the start's lock
        order)."""
        db.execute(select(func.pg_advisory_xact_lock(SLOT_LOCK)))

    def filled(
        self, db: Session, project_ids: Collection[uuid.UUID]
    ) -> dict[uuid.UUID, int]:
        """The running work items that leave each Project among `project_ids`
        no slot: those across every Project while they number the
        cross-project maximum, else the Project's own while they number the
        per-project one. A Project with room is left out."""
        running: dict[uuid.UUID, int] = dict(
            db.execute(
                select(AgentSession.project_id, func.count())
                .where(
                    AgentSession.kind_code == WORK_KIND,
                    AgentSession.state_code.in_(COUNTED),
                )
                .group_by(AgentSession.project_id)
            ).all()
        )
        everywhere = sum(running.values())
        if everywhere >= self._work_max:
            return dict.fromkeys(project_ids, everywhere)
        return {
            project_id: running[project_id]
            for project_id in project_ids
            if running.get(project_id, 0) >= self._project_max
        }

    def took(self, gate: frozenset[HeldReason]) -> None:
        """A Session of a use whose reasons are `gate` (`SessionUse.gate`),
        under its lock, moved to `starting` through the gate in the
        transaction: one the slot holds tells the listeners once the
        transaction commits."""
        if HeldReason.SLOT in gate:
            self._moved()

    def left(
        self,
        session: AgentSession,
        before: SessionState,
        gate: frozenset[HeldReason],
    ) -> None:
        """The Session of a use whose reasons are `gate`, under its lock,
        moved from `before` in the transaction: one the slot or the queue
        holds, `running` or `starting` no longer, tells the listeners once the
        transaction commits."""
        if (
            not gate.isdisjoint((HeldReason.SLOT, HeldReason.QUEUE))
            and before in COUNTED
            and session.state_code not in COUNTED
        ):
            self._moved()

    def _moved(self) -> None:
        for listener in self._listeners:
            after_commit(listener)
