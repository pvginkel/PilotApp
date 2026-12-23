"""The items waiting on a person, which a tab's badge counts (F1.4, F94.5),
and a work item's status, as its line and head show it: what a timeline
reads of its items' state, and the project's list, its events and its
notifications read too (`TimelineService`)."""

import uuid
from collections.abc import Collection
from dataclasses import dataclass
from datetime import UTC, datetime
from functools import cache
from typing import Any

from sqlalchemy import ColumnElement, ScalarSelect, Select, and_, bindparam, or_, select
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.orm import Session, aliased, defer

from app.engine.documents import OPENING, PROSE
from app.engine.record_close import NOTICE, TURN_ENDED
from app.engine.record_work_items import waiting_on_documents
from app.models import (
    Environment,
    Item,
    ItemKind,
    ProgressStep,
    Project,
    ProjectMember,
    Turn,
    User,
    Work,
)
from app.models import Session as AgentSession
from app.models.reference import RecordKind, SessionState, UsageWindow, WorkTrigger
from app.schemas.links import EnvironmentNameSchema
from app.schemas.pilot_work import ProgressStepSchema
from app.schemas.timeline_parts import UserSchema
from app.schemas.timeline_work import (
    CurrentLineSchema,
    EstimateSchema,
    LimitWaitSchema,
    RetriedSchema,
    StopCause,
    WorkSchema,
)
from app.services.nudge_clock import clock_wait
from app.services.people_service import initials
from app.services.project_uses import project_id_of
from app.services.relay_service import ENVIRONMENT_STOPPED
from app.services.session_record_service import last_record
from app.services.session_use import SessionUses
from app.services.start_gate import (
    JOB_KIND,
    WORK_KIND,
    Held,
    WorkSlots,
    conversing,
    held_reason,
    let_through,
    queued,
)
from app.services.step_estimate import StepEstimates
from app.services.store_update_service import stopped_for_update, unlifted
from app.services.usage_halts import UsageHalts
from app.services.working_on_reading import Reading

WORK = "work"
WAIT = "wait"

_STOPPED = (SessionState.STOPPED, SessionState.FAILED)
"""The states in which a work item waits on a person: stopped, or failed to
start (F1.4, F125), unless its nudge is owed (DB 225, 269)."""

_HALT_STOPS = {
    UsageWindow.SEVEN_DAY: StopCause.WEEK_HALT,
    UsageWindow.FIVE_HOUR: StopCause.FIVE_HOUR_HALT,
    None: StopCause.USAGE_LIMIT,
}
"""A hard-stopped work item's cause by the halt that holds a work item now,
the week's first: none once both lifted (decision 66)."""


@dataclass(frozen=True)
class Badge:
    """The items waiting on a person in one project, whether one is urgent,
    and how many of them are folded on the timeline (F1.4, F12.3)."""

    count: int
    urgent: bool
    folded: int


def waiting_on(person: User | None, reading: Reading) -> ColumnElement[bool]:
    """The items waiting on `person` (F94.5, DB 225): F94.5's set, `for`
    nobody or for them, Pilot's as `reading` reads them. Before a person has
    chosen their handle, every `for` item is another's."""
    addressed: ColumnElement[bool] = Item.for_user_id.is_(None)
    if person is not None:
        addressed = or_(addressed, Item.for_user_id == person.id)
    return and_(waiting(reading), addressed)


def waiting_on_a_member(reading: Reading) -> ColumnElement[bool]:
    """The items waiting on a member of their project (DB 225, 228): F94.5's
    set, Pilot's as `reading` reads them, `for` nobody while the project has
    a member, or for one of its members."""
    member = (
        select(ProjectMember.id)
        .where(
            ProjectMember.project_id == Item.project_id,
            ProjectMember.left_at.is_(None),
            or_(Item.for_user_id.is_(None), ProjectMember.user_id == Item.for_user_id),
        )
        .correlate(Item)
    )
    return and_(waiting(reading), member.exists())


def waiting(reading: Reading) -> ColumnElement[bool]:
    """F94.5's set, whoever an item is for: open; a prose item but the
    opening, a notice only when it is urgent (F23.2, F10.3), and none that
    is Pilot's as `reading` reads it (DB 225, 296; `Reading.pilots`): a
    registered document awaiting its read, under its pass or its
    clarification, or with every open block held; a work item stopped or
    failed, a job only until it is retried, and neither while its nudge is
    owed: one a usage halt's hard stop stopped (DB 225, 269), or one whose
    turn died at the quota wall; never a wait (F27.5), nor a debrief's notice
    (F26.14)."""
    return and_(
        Item.done_at.is_(None),
        or_(
            and_(
                _form() == PROSE,
                Item.kind_code != OPENING,
                or_(Item.kind_code != NOTICE, Item.urgent),
                ~reading.pilots(),
            ),
            waiting_work(),
        ),
    )


def waiting_work() -> ColumnElement[bool]:
    """The work items of F94.5's set, open or done: stopped or failed, a job
    only until it is retried, and neither while its nudge is owed (DB 225,
    269)."""
    state = (
        select(AgentSession.state_code)
        .where(AgentSession.id == Item.id)
        .correlate(Item)
        .scalar_subquery()
    )
    retried = (
        select(Work.id)
        .where(Work.id == Item.id, Work.retried_by_id.is_not(None))
        .correlate(Item)
        .exists()
    )
    owed = (
        select(AgentSession.id)
        .where(AgentSession.id == Item.id, AgentSession.nudge_owed_at.is_not(None))
        .correlate(Item)
        .exists()
    )
    return and_(_form() == WORK, state.in_(_STOPPED), ~retried, ~owed)


def _form() -> ScalarSelect[str]:
    """The form of the correlated Item's kind."""
    return (
        select(ItemKind.form)
        .where(ItemKind.code == Item.kind_code)
        .correlate(Item)
        .scalar_subquery()
    )


@cache
def _work_rows() -> Select[
    AgentSession,
    str,
    str,
    Work,
    bool,
    User,
    datetime,
    bool,
    bool,
]:
    """`work_status`'s rows, built once, of the work items bound as `ids`:
    each Session with its Environment's id and name, its Work, its Project's
    pause, the User who stopped it, the creation of the job its Retry
    placed, whether its item is done with a debrief, and whether it is done
    at its turn's end. The Work's debrief is left unread: the line shows
    none of it."""
    stopper = aliased(User)
    retry = aliased(AgentSession)
    return (
        select(
            AgentSession,
            Environment.id,
            Environment.name,
            Work,
            Project.paused,
            stopper,
            retry.created_at,
            and_(Item.done_at.is_not(None), Work.debrief.is_not(None)),
            Item.done_cause_code == TURN_ENDED,
        )
        .join(Work, Work.id == AgentSession.id)
        .join(Item, Item.id == AgentSession.id)
        .outerjoin(Environment, Environment.id == AgentSession.environment_id)
        .join(Project, Project.id == AgentSession.project_id)
        .outerjoin(stopper, stopper.id == AgentSession.stopped_by_user_id)
        .outerjoin(retry, retry.id == Work.retried_by_id)
        .where(AgentSession.id.in_(bindparam("ids", expanding=True)))
        .options(defer(Work.debrief))
    )


def work_status(
    db: Session,
    item_ids: Collection[uuid.UUID],
    *,
    unreachable: bool,
    halts: UsageHalts,
    slots: WorkSlots,
    estimates: StepEstimates,
    uses: SessionUses,
) -> dict[uuid.UUID, WorkSchema]:
    """The work status of each work item among `item_ids`, as its line and
    head show it, the controller `unreachable` or not; an item of another kind
    is left out. A failed one's error is its latest Turn's, else its
    Session's: a turn's failure is its Turn's, a start's the Session's (DB
    Session `error?`). A held one's reason is the gate's as it reads now, of
    the reasons its use's gate takes (`uses`), a
    work item's usage halt read for it (`halts`), the slot's with the count
    that closed it (`slots`), a job's pause read for whether it lets the job
    through (`let_through`) and its queue read for it (`queued`), a work
    item's conversation for it (`conversing`), a job's the store's update
    (`unlifted`). A stopped one's stop is when and by whom, a Resume keeping
    both on the Session (DB Session `stopped_at?`, `stopped_by?`); one no one
    stopped has the cause its environment's stop under it left as its last
    record, one a usage halt's hard stop stopped, its nudge owed, the halt
    that holds a work item now (`halts`; decision 66), and a job the store's
    update stopped that update, derived from its stop (DB 280). One whose
    turn ended on a `halted:` line, its nudge owed, has for its held
    reason what holds that nudge now, read as the gate reads a start's halt,
    pause and the store's update, and with none of them holding it, the reset
    or the next try it waits for by the clock where a usage limit cut its run
    off (`clock_wait`; D381); one Finish closed owes none, its nudge never
    sent to a done item. One whose start has no environment yet has
    none (DB 107). A job's is Pilot's own (F59.1), the setup's and its
    Retries' the setup (F49); a retried one's names the job its Retry
    placed, created at the press. Its progress is its list of
    steps, in order, each with its why (F145.1). One Pilot closed for good has
    its reason as its note (DB 346). One done at its turn's end that waits on
    its documents says so, which its done line's Close takes (DB 345, 651;
    `waiting_on_documents`). One done whose session gave its debrief
    says so, and one still open never does (DB 329). One that runs has the
    time it still takes as it reads now (`estimates`), read for those that
    run alone (F156.8)."""
    if not item_ids:
        return {}
    rows = db.execute(_work_rows(), {"ids": list(item_ids)}).all()
    progress: dict[uuid.UUID, list[ProgressStepSchema]] = {}
    for step in db.scalars(
        select(ProgressStep)
        .where(ProgressStep.work_id.in_(list(item_ids)))
        .order_by(ProgressStep.work_id, ProgressStep.position)
    ):
        progress.setdefault(step.work_id, []).append(
            ProgressStepSchema(
                code=step.code, label=step.label, state=step.state_code, why=step.why
            )
        )
    failed = [
        session.id for session, *_ in rows if session.state_code is SessionState.FAILED
    ]
    turn_errors: dict[uuid.UUID, str | None] = (
        dict(
            db.execute(
                select(Turn.session_id, Turn.error)
                .where(Turn.session_id.in_(failed))
                .ext(distinct_on(Turn.session_id))
                .order_by(Turn.session_id, Turn.seq.desc())
            ).all()
        )
        if failed
        else {}
    )
    stopped = [
        session for session, *_ in rows if session.state_code is SessionState.STOPPED
    ]
    hard_stopped = [
        session.id for session in stopped if session.nudge_owed_at is not None
    ]
    waiting = {
        project_id_of(session)
        for session, *_ in rows
        if session.state_code is SessionState.HELD and session.kind_code == WORK_KIND
    }
    owed_ends = [
        session.id
        for session, *_ in rows
        if session.state_code is SessionState.IDLE and session.nudge_owed_at is not None
    ]
    halted_ends = set(owed_ends) - set(
        db.scalars(
            select(Item.id).where(Item.id.in_(owed_ends), Item.done_at.is_not(None))
        )
        if owed_ends
        else ()
    )
    halted = halts.halted(db) if waiting or hard_stopped or halted_ends else None
    updating = (
        any(
            session.kind_code == JOB_KIND
            and (session.state_code is SessionState.HELD or session.id in halted_ends)
            for session, *_ in rows
        )
        and unlifted(db) is not None
    )
    by_pilot = [
        session.id
        for session in stopped
        if session.kind_code == JOB_KIND and session.stopped_by_user_id is not None
    ]
    causes = (
        dict.fromkeys(hard_stopped, _HALT_STOPS[halted])
        | {
            session.id: _stop_cause(db, session.id)
            for session in stopped
            if session.stopped_by_user_id is None
        }
        | dict.fromkeys(
            db.scalars(
                select(AgentSession.id).where(
                    AgentSession.id.in_(by_pilot), stopped_for_update()
                )
            )
            if by_pilot
            else (),
            StopCause.STORE_UPDATE,
        )
    )
    filled = slots.filled(db, waiting) if waiting else {}
    on_documents = waiting_on_documents(
        db, [session.id for session, *_, turn_ended in rows if turn_ended]
    )
    left = estimates.of(
        db,
        [
            session.id
            for session, *_ in rows
            if session.state_code is SessionState.RUNNING
        ],
        datetime.now(UTC),
    )
    behind = queued(
        db,
        [
            session.id
            for session, *_ in rows
            if session.state_code is SessionState.HELD and session.kind_code == JOB_KIND
        ],
    )
    through = let_through(
        db,
        [
            session.id
            for session, _, _, _, paused, *_ in rows
            if session.state_code is SessionState.HELD
            and session.kind_code == JOB_KIND
            and paused
        ],
    )
    resuming = conversing(
        db,
        [
            session.id
            for session, *_ in rows
            if session.state_code is SessionState.HELD
            and session.kind_code == WORK_KIND
        ],
    )
    held: dict[uuid.UUID, Held] = {}
    limits: dict[uuid.UUID, LimitWaitSchema] = {}
    for session, _, _, _, paused, *_ in rows:
        if session.id in halted_ends:
            reason = held_reason(
                gate=uses.of(session).gate(db, session),
                halted=halted,
                paused=paused,
                let_through=False,
                updating=updating,
                unreachable=False,
                filled=None,
                queued=False,
                conversing=False,
            )
            wait = clock_wait(db, session, halts) if reason is None else None
            if wait is not None and wait.limit is not None:
                limits[session.id] = LimitWaitSchema(kind=wait.limit, at=wait.at)
        elif session.state_code is SessionState.HELD:
            reason = held_reason(
                gate=uses.of(session).gate(db, session),
                halted=halted,
                paused=paused,
                let_through=session.id in through,
                updating=updating,
                unreachable=unreachable,
                filled=filled.get(project_id_of(session)),
                queued=session.id in behind,
                conversing=session.id in resuming,
            )
        else:
            continue
        if reason is not None:
            held[session.id] = reason
    return {
        session.id: WorkSchema(
            state=session.state_code,
            current_line=_current_line(session.current_line),
            environment=(
                None if env_id is None else EnvironmentNameSchema(id=env_id, name=name)
            ),
            started_at=session.started_at,
            error=(
                turn_errors.get(session.id) or session.error
                if session.state_code is SessionState.FAILED
                else None
            ),
            autopilot=work.autopilot,
            pilots_own=session.kind_code == JOB_KIND,
            setup=work.trigger_code is WorkTrigger.SETUP,
            held_reason=held[session.id].reason if session.id in held else None,
            held_running=held[session.id].running if session.id in held else None,
            note=work.done_note,
            waiting_on_documents=session.id in on_documents,
            stopped_at=(
                session.stopped_at
                if session.state_code is SessionState.STOPPED
                else None
            ),
            stopped_by=(
                _user_schema(stopped_by)
                if session.state_code is SessionState.STOPPED and stopped_by is not None
                else None
            ),
            stopped_cause=causes.get(session.id),
            nudge_owed=(
                session.id in halted_ends
                if session.state_code is SessionState.IDLE
                else session.nudge_owed_at is not None
            ),
            limit_wait=limits.get(session.id),
            retried=(
                None
                if work.retried_by_id is None
                else RetriedSchema(id=work.retried_by_id, at=retried_at)
            ),
            progress=progress.get(session.id, []),
            debriefed=debriefed,
            estimate=(
                EstimateSchema.model_validate(left[session.id], from_attributes=True)
                if session.id in left
                else None
            ),
        )
        for (
            session,
            env_id,
            name,
            work,
            _,
            stopped_by,
            retried_at,
            debriefed,
            _,
        ) in rows
    }


def _stop_cause(db: Session, session_id: uuid.UUID) -> StopCause | None:
    """The cause of the Session's stop when its environment was stopped under
    its turn: its last record is the `server` record that ended the turn
    naming it (design 2 §9.6); None for any other stop."""
    last = last_record(db, session_id)
    if last is None or last.record.kind_code != RecordKind.SERVER:
        return None
    payload = last.record.payload
    if payload.get("type") != ENVIRONMENT_STOPPED:
        return None
    return StopCause(payload["cause"])


def _user_schema(user: User) -> UserSchema:
    return UserSchema(
        kind=user.kind_code,
        handle=user.handle,
        name=user.name,
        initials=initials(user.name),
        avatar_slot=user.avatar_slot,
    )


def _current_line(line: dict[str, Any] | None) -> CurrentLineSchema | None:
    """The stored current line, whose keys but `state` and `since` are absent
    where they do not apply (design 2 §9.5)."""
    if line is None:
        return None
    return CurrentLineSchema.model_validate(
        {
            "state": line["state"],
            "since": line["since"],
            "step": line.get("step"),
            "agent": line.get("agent"),
            "task": line.get("task"),
            "text": line.get("text"),
        }
    )
