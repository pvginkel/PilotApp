"""How work items stand now, as Pilot's other apps and the tools hear it: each
in one of seven states, since when it is in it and why, for any number of them
at once.

It is read from the record at every read and kept nowhere, as the line of a
work item is, whose status (`work_status`) says all of it but the time: the
Session's state, what holds it, who or what stopped it and the error it ended
in. Two things tell the states apart from that status. A work item that is
done waits on a person while a document of its run is theirs, and is done
otherwise. And work whose turn stopped halfway, at a usage limit or a pause,
is held until Pilot carries it on, and never said to run.
"""

import uuid
from collections.abc import Collection
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import assert_never

from sqlalchemy import and_, func, select
from sqlalchemy.orm import Session

from app.engine.permalinks import item_path, project_link
from app.models import Block, Hold, Item, Project, User, Work
from app.models import Session as AgentSession
from app.models.reference import SessionState, UserKind
from app.schemas.timeline_work import HeldReason, StopCause, WorkSchema
from app.services.timeline_service import TimelineService
from app.services.working_on import runs_documents
from app.services.working_on_reading import Reading


class WorkState(StrEnum):
    """How a work item stands."""

    QUEUED = "queued"
    """Its start waits for its turn: for a slot, behind another job of its
    project or for another run on its conversation; or it is about to begin."""
    HELD = "held"
    """Something else keeps its start, or Pilot has still to carry it on after
    its turn stopped halfway."""
    RUNNING = "running"
    """It starts or runs, between two of its turns too."""
    WAITING_ON_PERSON = "waiting_on_person"
    """Its turn has ended, and a document of its run is a person's, to answer
    or to close."""
    STOPPED = "stopped"
    FAILED = "failed"
    DONE = "done"


class WorkWhy(StrEnum):
    """Why a work item stands as it does, where neither the gate's reason
    (`HeldReason`), nor what stopped it (`StopCause`), nor its Done Cause says
    it."""

    STOPPED_BY_PERSON = "stopped_by_person"
    STOPPED_BY_PILOT = "stopped_by_pilot"
    INTERRUPTED_OUTSIDE_PILOT = "interrupted_outside_pilot"
    """Its turn was interrupted at its environment, which leaves nobody and no
    cause on the record."""
    WAITING_FOR_PILOT = "waiting_for_pilot"
    """Nothing that has a name keeps it any more, and Pilot has still to carry
    it on."""
    ERROR = "error"


_ITS_TURN = (None, HeldReason.SLOT, HeldReason.QUEUE, HeldReason.CONVERSATION)
"""Why a start waits for its turn; none where the gate has just let it go."""


@dataclass(frozen=True)
class Why:
    code: str
    running: int | None = None
    """How many work items run, where it waits for a slot."""
    by: str | None = None
    """The handle of who stopped it or closed it, Pilot's among them."""
    error: str | None = None
    """What it failed on, in the words of its turn or of its start."""


@dataclass(frozen=True)
class WorkNow:
    """A work item as it stands now, but for its documents and their asks."""

    item: Item
    project: Project
    link: str
    project_link: str
    """Its full link, and its project's."""
    state: WorkState
    since: datetime
    why: Why | None
    """None where it runs, waits on a person or is about to begin. None too
    where its Session ended and nothing closed it."""
    status: WorkSchema
    """What its line shows of it."""

    @property
    def carried_on(self) -> bool:
        """Whether Pilot carries it on by itself: its nudge is owed, which no
        done one gets."""
        return self.status.nudge_owed and self.item.done_at is None


class WorkNowService:
    def __init__(
        self, db: Session, timeline_service: TimelineService, base_url: str
    ) -> None:
        """`base_url` is the stage's address, which every link is on."""
        self.db = db
        self.timeline_service = timeline_service
        self.base_url = base_url

    def of(
        self, item_ids: Collection[uuid.UUID], reading: Reading
    ) -> dict[uuid.UUID, WorkNow]:
        """How each work item among `item_ids` stands now, by its id, Pilot's
        documents as `reading` reads them; an item of another kind is left
        out."""
        if not item_ids:
            return {}
        rows = self.db.execute(
            select(Item, User.handle, Hold.started_at)
            .join(Work, Work.id == Item.id)
            .outerjoin(User, User.id == Item.done_by_user_id)
            .outerjoin(Hold, and_(Hold.session_id == Item.id, Hold.ended_at.is_(None)))
            .where(Item.id.in_(list(item_ids)))
            .order_by(Item.project_id, Item.seq)
        ).all()
        sessions = {
            session.id: session
            for session in self.db.scalars(
                select(AgentSession).where(AgentSession.id.in_(list(item_ids)))
            )
        }
        projects = {
            project.id: project
            for project in self.db.scalars(
                select(Project).where(
                    Project.id.in_({item.project_id for item, _, _ in rows})
                )
            )
        }
        statuses = self.timeline_service.works([item.id for item, _, _ in rows])
        waits_since = self._waiting_on_person(
            [item for item, _, _ in rows if statuses[item.id].waiting_on_documents],
            reading,
        )
        now = {}
        for item, closed_by, held_since in rows:
            status = statuses[item.id]
            if item.done_at is None:
                state, since, why = _open(sessions[item.id], status, held_since)
            elif item.id in waits_since:
                state, since = WorkState.WAITING_ON_PERSON, waits_since[item.id]
                why = None
            else:
                # An Item is done with its cause (`ck_items_done`).
                assert item.done_cause_code is not None
                state, since = WorkState.DONE, item.done_at
                why = Why(item.done_cause_code, by=closed_by)
            project = projects[item.project_id]
            page = project_link(self.base_url, project)
            now[item.id] = WorkNow(
                item=item,
                project=project,
                link=f"{page}/{item_path(item.seq, item.title, None)}",
                project_link=page,
                state=state,
                since=since,
                why=why,
                status=status,
            )
        return now

    def _waiting_on_person(
        self, items: Collection[Item], reading: Reading
    ) -> dict[uuid.UUID, datetime]:
        """Since when each of the work items `items`, done and waiting on the
        documents of its run, waits on a person; one whose every document is
        Pilot's is left out. A document is a person's until they close it,
        whatever is left to answer in it. It waits since the first of the asks
        in theirs came to them from Pilot, and never from before its own turn's
        end, which it is where none did."""
        if not items:
            return {}
        theirs = {
            work_id: [each for each in documents if each not in reading.found]
            for work_id, documents in runs_documents(
                self.db, [item.id for item in items]
            ).items()
        }
        handed = {
            document_id: at
            for document_id, at in self.db.execute(
                select(Block.document_id, func.min(Block.handed_at))
                .where(
                    Block.document_id.in_(
                        [each for documents in theirs.values() for each in documents]
                    )
                )
                .group_by(Block.document_id)
            )
            if at is not None
        }
        since = {}
        for item in items:
            documents = theirs[item.id]
            if documents and item.done_at is not None:
                first = [handed[each] for each in documents if each in handed]
                since[item.id] = max(item.done_at, min(first, default=item.done_at))
        return since


def _open(
    session: AgentSession, status: WorkSchema, held_since: datetime | None
) -> tuple[WorkState, datetime, Why | None]:
    """How the open work item of `session` stands, since when and why, its line
    showing `status`, its open Hold there since `held_since`, none where it has
    none."""
    state = session.state_code
    if state is SessionState.HELD:
        since = _first(session, held_since, session.turn_started_at)
        if status.held_reason in _ITS_TURN:
            return WorkState.QUEUED, since, _keeps(status)
        return WorkState.HELD, since, _keeps(status)
    if state is SessionState.IDLE and status.nudge_owed:
        # What waits by the clock alone, or for Pilot alone, has no Hold.
        since = _first(session, held_since, session.turn_ended_at)
        return WorkState.HELD, since, _keeps(status) or _carries_on(status)
    if state is SessionState.STARTING:
        # A Resume keeps the `started_at` of the run before it until its turn
        # is sent.
        began = [
            each
            for each in (session.started_at, session.turn_started_at)
            if each is not None
        ]
        return WorkState.RUNNING, max(began, default=session.created_at), None
    if state is SessionState.RUNNING or state is SessionState.IDLE:
        since = _first(session, session.started_at, session.turn_started_at)
        return WorkState.RUNNING, since, None
    if state is SessionState.STOPPED:
        since = _first(session, session.stopped_at, session.turn_ended_at)
        return WorkState.STOPPED, since, _stopped(status)
    if state is SessionState.FAILED:
        since = _first(session, session.turn_ended_at)
        return WorkState.FAILED, since, Why(WorkWhy.ERROR, error=status.error)
    if state is SessionState.ENDED:
        return WorkState.DONE, _first(session, session.ended_at), None
    assert_never(state)


def _first(session: AgentSession, *moments: datetime | None) -> datetime:
    """The first of `moments` that the record has, else the creation of
    `session`, as for one that a testing route made without them."""
    return next((each for each in moments if each is not None), session.created_at)


def _keeps(status: WorkSchema) -> Why | None:
    """What the gate or a rest keeps it for; none where nothing does any more."""
    if status.held_reason is None:
        return None
    return Why(status.held_reason, running=status.held_running)


def _carries_on(status: WorkSchema) -> Why:
    """Why work owed its nudge still rests, with nothing that keeps it: a usage
    limit's reset or Pilot's next try, which has a time, or Pilot alone."""
    return Why(
        WorkWhy.WAITING_FOR_PILOT
        if status.limit_wait is None
        else StopCause.USAGE_LIMIT
    )


def _stopped(status: WorkSchema) -> Why:
    """Its cause, where its environment or Pilot's own reason stopped it, else
    who did, else that nobody of Pilot's did."""
    by = status.stopped_by
    handle = None if by is None else by.handle
    if status.stopped_cause is not None:
        return Why(status.stopped_cause, by=handle)
    if by is None:
        return Why(WorkWhy.INTERRUPTED_OUTSIDE_PILOT)
    if by.kind is UserKind.AGENT:
        return Why(WorkWhy.STOPPED_BY_PILOT, by=handle)
    return Why(WorkWhy.STOPPED_BY_PERSON, by=handle)
