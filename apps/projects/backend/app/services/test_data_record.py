"""The dev seed's first layer, the record a spec makes through `/api/projects/testing/`
as people and a project's session make it (TEST-6, D027):
environments, projects in every standing with their plan, the items a
project's session adds, an agent's saves and attachments, Pilot's Done and the
end of its turn, and the sessions they are made by (`TestDataService`)."""

import hashlib
import json
import uuid
from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import exists, func, select, update
from sqlalchemy.orm import Session

from app.agents.calls import Agents
from app.engine.attachments import AttachService, Copy
from app.engine.documents import DocumentService
from app.engine.ingest import Ingested, IngestService
from app.engine.paths import tree_path
from app.engine.plan import PlanService
from app.engine.record import RecordService
from app.engine.tree import TreeService
from app.engine.views import ViewService
from app.exceptions import (
    InvalidOperationException,
    RecordNotFoundException,
    ResourceConflictException,
    ValidationException,
)
from app.models import (
    FOLLOWED_APPS,
    Attachment,
    Document,
    Environment,
    Item,
    ItemSighting,
    Project,
    ProjectMember,
    ProjectTransition,
    StoreUpdate,
    Turn,
    User,
)
from app.models import Session as AgentSession
from app.models.reference import (
    DocumentRole,
    ProjectState,
    SessionState,
    StoreUpdateAct,
    TransitionKind,
    TurnCause,
    UserKind,
)
from app.schemas.testing_record import (
    CopiedPeopleSchema,
    InventedFileSchema,
    InventedNoteSchema,
    InventedPlanSaveSchema,
    InventedProjectCreateSchema,
    InventedTaskSchema,
)
from app.services.core_following import CORE
from app.services.environment_copies import EnvironmentCopies
from app.services.environment_store import STORE_REPOSITORY, recorded_store
from app.services.job_service import JobService
from app.services.pilot_store_brain import JOB
from app.services.pilot_store_service import PilotStoreService
from app.services.pilot_work_service import PilotWorkService
from app.services.scenario_service import ScenarioService
from app.services.session_scope import STORE_REPO
from app.services.session_start_service import SessionStartService
from app.services.session_use import SessionUses
from app.services.wait_service import WaitService

NOTICE_TEXT = "# {title}\n"
"""An open item a spec asks for: a notice, open until read."""

SAVING_BRIEF = "An invented turn that saves the project's documents, made for a test."
"""The Turn of the project's session a spec's saves land in, until its end."""


class RecordLayer:
    """Makes the record people and a project's session make."""

    def __init__(
        self,
        db: Session,
        document_service: DocumentService,
        record_service: RecordService,
        plan_service: PlanService,
        ingest_service: IngestService,
        tree_service: TreeService,
        attach_service: AttachService,
        pilot_work_service: PilotWorkService,
        pilot_store_service: PilotStoreService,
        session_start_service: SessionStartService,
        view_service: ViewService,
        wait_service: WaitService,
        job_service: JobService,
        scenario_service: ScenarioService,
        session_uses: SessionUses,
        agents: Agents,
        environment_copies: EnvironmentCopies,
    ) -> None:
        self.db = db
        self.document_service = document_service
        self.record_service = record_service
        self.plan_service = plan_service
        self.ingest_service = ingest_service
        self.tree_service = tree_service
        self.attach_service = attach_service
        self.pilot_work_service = pilot_work_service
        self.pilot_store_service = pilot_store_service
        self.session_start_service = session_start_service
        self.view_service = view_service
        self.wait_service = wait_service
        self.job_service = job_service
        self.scenario_service = scenario_service
        self.session_uses = session_uses
        self.agents = agents
        self.environment_copies = environment_copies

    def copied_people(self) -> CopiedPeopleSchema:
        """Whom the copy of Core's Users has, and the last event of Core's that was
        handled, read first: whom that event brought is there."""
        followed = FOLLOWED_APPS.table.c
        up_to_event = self.db.scalar(
            select(followed.last_event).where(followed.name == CORE)
        )
        return CopiedPeopleSchema(
            up_to_event=up_to_event,
            handles=list(self.db.scalars(select(User.handle).order_by(User.handle))),
        )

    def environment(
        self, environment_id: str, name: str, *, store: bool = False
    ) -> Environment:
        """An environment Pilot has touched, as a report of the controller's
        left it, Agents' row and the copy of it; with `store`, the store the record names, of
        Pilot's own created from the store's repository, exempt as the store
        is (F170.1), and the store's update that made it, of act `create` and
        lifted.

        Raises:
            ResourceConflictException: an environment has the id.
            InvalidOperationException: `store`, and the record names a store
                already.
        """
        if self.db.get(Environment, environment_id) is not None:
            raise ResourceConflictException("Environment", environment_id)
        if store:
            recorded = recorded_store(self.db)
            if recorded is not None:
                raise InvalidOperationException(
                    f"record {environment_id} as the store",
                    f"the record names the store {recorded} already",
                )
        # Agents' call has a transaction of its own, so this one's reads end first.
        self.db.commit()
        environment = self._invented_environment(
            environment_id, name, own_from=STORE_REPOSITORY if store else None
        )
        if store:
            now = datetime.now(UTC)
            self.db.add(
                StoreUpdate(
                    act_code=StoreUpdateAct.CREATE,
                    environment_id=environment_id,
                    made_at=now,
                    stopped_at=now,
                    acted_at=now,
                    reconciled_at=now,
                    lifted_at=now,
                )
            )
            self.db.flush()
        return environment

    def project(self, spec: InventedProjectCreateSchema) -> Project:
        """A project in the standing `spec` gives, made now by its first
        member: the transitions to that standing, its members in order, its
        draft titled by its name and its plan; past the draft, its handbook,
        born empty as Create project bears it (F129.2), and its opening, the
        first member's words verbatim, titled by its name; with an
        environment, a session there that adds its open items, notices.

        Raises:
            ValidationException: a finished project with auto pilot on, a
                paused project that is not open, a member named twice, open
                items without an environment, or a plan with a fault.
            RecordNotFoundException: a member is no person, or no environment
                has the id.
        """
        operation = "make the project"
        if spec.state is ProjectState.FINISHED and spec.autopilot:
            raise ValidationException(
                f"Cannot {operation} because a finished project has auto pilot off"
            )
        if spec.paused and spec.state is not ProjectState.OPEN:
            raise ValidationException(
                f"Cannot {operation} because only an open project is paused"
            )
        if len(set(spec.members)) < len(spec.members):
            raise ValidationException(
                f"Cannot {operation} because a member is named twice"
            )
        if spec.open_items and spec.environment_id is None:
            raise ValidationException(
                f"Cannot {operation} because its open items need a session's "
                "environment, and no environment_id is given"
            )
        people = [self._invented_member(handle) for handle in spec.members]
        environment = None
        if spec.environment_id is not None:
            environment = self.db.get(Environment, spec.environment_id)
            if environment is None:
                raise RecordNotFoundException("Environment", spec.environment_id)

        now = self.db.scalar(select(func.now()))
        assert now is not None
        project_id = uuid.uuid4()
        draft = spec.state is ProjectState.DRAFT
        project = Project(
            id=project_id,
            slug=None if draft else f"project-{project_id.hex[:12]}",
            state_code=spec.state,
            archived=spec.archived,
            autopilot=spec.autopilot,
            paused=spec.paused,
            unattended=spec.unattended,
            created_by_user_id=people[0].id,
            created_at=now,
        )
        self.db.add(project)
        self.db.flush()
        for person in people:
            self.db.add(
                ProjectMember(project_id=project.id, user_id=person.id, joined_at=now)
            )
            # One flush each: at one instant, the ids keep the joining order.
            self.db.flush()
        kinds = [
            kind
            for kind, written in (
                (TransitionKind.UNATTENDED_ON, spec.unattended),
                (TransitionKind.OPENED, not draft),
                (TransitionKind.FINISHED, spec.state is ProjectState.FINISHED),
                (TransitionKind.AUTOPILOT_ON, spec.autopilot),
                (TransitionKind.PAUSED, spec.paused),
                (TransitionKind.ARCHIVED, spec.archived),
            )
            if written
        ]
        self._transitions(project, people[0], now, *kinds)
        self.document_service.bear_draft(
            project, "" if spec.name is None else f"# {spec.name}\n"
        )
        faults = self.plan_service.save(
            project,
            _invented_plan(spec.ticket, spec.repo, spec.tasks, spec.notes),
        )
        if faults:
            raise ValidationException(
                f"Cannot {operation} because its plan has a fault: "
                + "; ".join(fault.message for fault in faults)
            )
        if not draft:
            self.document_service.bear_handbook(project)
            self.document_service.bear_journal(project)
            self.document_service.bear_opening(
                project,
                "New project" if spec.name is None else spec.name,
                people[0],
                spec.opening,
            )
        if environment is not None:
            session = self._session(project, environment, now)
            for number in range(1, spec.open_items + 1):
                title = f"Notice {number}"
                self.document_service.bear_item(
                    project, "notice", title, session, NOTICE_TEXT.format(title=title)
                )
        return project

    def save_plan(self, project_id: uuid.UUID, spec: InventedPlanSaveSchema) -> None:
        """An agent's save of the project's `plan.json`, taken as the store's
        sync takes it: a step left out is removed and a note left out struck.

        Raises:
            RecordNotFoundException: no project has the id.
            ValidationException: the save has a fault, which changes nothing.
        """
        project = self.db.get(Project, project_id)
        if project is None:
            raise RecordNotFoundException("Project", str(project_id))
        faults = self.plan_service.save(
            project,
            _invented_plan(spec.ticket, spec.repo, spec.tasks, spec.notes),
        )
        if faults:
            raise ValidationException(
                f"Cannot save the plan of project {project_id} because it has a "
                "fault: " + "; ".join(fault.message for fault in faults)
            )

    def item(
        self,
        project_id: uuid.UUID,
        kind: str,
        title: str,
        text: str,
        *,
        by_pilot: bool = False,
    ) -> Item:
        """A prose item of `kind` the project's session adds with `title` and
        `text`, born through the engine's `bear_item`; `by_pilot`, a job of
        Pilot's own adds it instead, one whose turn has ended, as a person's
        close of an item of Pilot's own finds it.

        Raises:
            RecordNotFoundException: no project has the id.
            InvalidOperationException: the project has no session and the item
                is not `by_pilot`, or the text holds a fault.
        """
        project = self.db.get(Project, project_id)
        if project is None:
            raise RecordNotFoundException("Project", str(project_id))
        session = (
            self._job(project)
            if by_pilot
            else self._session_of(project, f"add an item to project {project.id}")
        )
        return self.document_service.bear_item(project, kind, title, session, text)

    def archive_listed(self) -> list[uuid.UUID]:
        """Every project the list shows archived at once, its ids answered:
        the flag alone, no transition written and none of Archive's effects
        run (F128.1), so that `bring_back` of those ids leaves each project as
        it was."""
        return list(
            self.db.scalars(
                update(Project)
                .where(Project.archived.is_(False))
                .values(archived=True)
                .returning(Project.id)
            )
        )

    def bring_back(self, project_ids: Sequence[uuid.UUID]) -> None:
        """The projects listed again by their flag alone, as `archive_listed`
        archived them: no transition written and none of Bring back's
        effects run.

        Raises:
            RecordNotFoundException: an id names no project.
        """
        found = set(
            self.db.scalars(select(Project.id).where(Project.id.in_(project_ids)))
        )
        for project_id in project_ids:
            if project_id not in found:
                raise RecordNotFoundException("Project", str(project_id))
        self.db.execute(
            update(Project).where(Project.id.in_(project_ids)).values(archived=False)
        )

    def sightings(self, project_id: uuid.UUID, handle: str) -> list[uuid.UUID]:
        """The items the person's open membership of the project was alerted
        of, in the order of their ids.

        Raises:
            RecordNotFoundException: No person has the handle, or none of
                theirs is an open membership of the project.
        """
        person = self._invented_member(handle)
        member_id = self.db.scalar(
            select(ProjectMember.id).where(
                ProjectMember.project_id == project_id,
                ProjectMember.user_id == person.id,
                ProjectMember.left_at.is_(None),
            )
        )
        if member_id is None:
            raise RecordNotFoundException(
                "Project membership", f"{handle} in {project_id}"
            )
        return list(
            self.db.scalars(
                select(ItemSighting.item_id)
                .where(ItemSighting.member_id == member_id)
                .order_by(ItemSighting.item_id)
            )
        )

    def save(self, item_id: uuid.UUID, text: str) -> Ingested:
        """An agent's save of the item's file by the project's session in its
        turn, on the tree's current hash, through the ingest the store's sync
        calls: held on a fault, else merged and published.

        Raises:
            RecordNotFoundException: no item has the id, or its project is
                archived, so the store does not sync its file.
            InvalidOperationException: the project has no session.
        """
        item = self.db.get(Item, item_id)
        if item is None:
            raise RecordNotFoundException("Item", str(item_id))
        project = self.db.get_one(Project, item.project_id)
        document = self.db.get_one(Document, item.id)
        session = self._session_of(project, f"save item {item.id}")
        return self._ingest(project, document, session, text)

    def save_project_document(
        self, project_id: uuid.UUID, role: DocumentRole, text: str
    ) -> Ingested:
        """An agent's save of the project's draft, handbook or journal by the
        project's session in its turn, on the tree's current hash, through the ingest
        the store's sync calls: held on a fault, else merged and published.

        Raises:
            RecordNotFoundException: no project has the id, it has no
                document of the role, as a draft has no handbook and no
                journal, or it is archived, so the store does not sync its file.
            InvalidOperationException: the project has no session.
        """
        project = self.db.get(Project, project_id)
        if project is None:
            raise RecordNotFoundException("Project", str(project_id))
        document = self.db.scalars(
            select(Document).where(
                Document.project_id == project.id, Document.role_code == role
            )
        ).one_or_none()
        if document is None:
            raise RecordNotFoundException(
                f"{role.value.capitalize()} of project", str(project.id)
            )
        session = self._session_of(
            project, f"save the {role.value} of project {project.id}"
        )
        return self._ingest(project, document, session, text)

    def mark_done(self, item_id: uuid.UUID) -> None:
        """Pilot's Done on a document it settled or deferred whole, by the
        project's session, as its `mark` takes it: a `done` Version cut and
        the item done by Pilot, its cause `settled` (F65.2, F86.3).

        Raises:
            RecordNotFoundException: no item has the id.
            InvalidOperationException: the project has no session, or the
                record refuses the Done: the item is no document, it is
                done, or a block of it is unanswered.
        """
        item = self.db.get(Item, item_id)
        if item is None:
            raise RecordNotFoundException("Item", str(item_id))
        project = self.db.get_one(Project, item.project_id)
        self._session_of(project, f"mark item {item.id} done")
        pilot = self.db.scalars(
            select(User).where(User.kind_code == UserKind.AGENT)
        ).one()
        self.record_service.done(item, pilot)

    def end_turn(self, project_id: uuid.UUID) -> None:
        """The turn of the project's session ended, as the relay ends it for
        the documents: its Turns in flight ended, the writing columns of the
        documents it was saving cleared and told to the browsers, a `turn`
        Version cut of each whose published text moved since its last
        Version (design 1 §7).

        Raises:
            RecordNotFoundException: no project has the id.
            InvalidOperationException: the project has no session.
        """
        project = self.db.get(Project, project_id)
        if project is None:
            raise RecordNotFoundException("Project", str(project_id))
        session = self._session_of(project, f"end a turn of project {project.id}")
        now = self.db.scalar(select(func.now()))
        for turn in self.db.scalars(
            select(Turn).where(Turn.session_id == session.id, Turn.ended_at.is_(None))
        ):
            turn.ended_at = now
            session.turn_ended_at = now
        self.document_service.turn_ended(session)

    def attach(
        self, item_id: uuid.UUID, files: Sequence[InventedFileSchema]
    ) -> list[Attachment]:
        """`files` hung on the item, copied from the session's working folder
        by the project's session in one call: one batch, the project's next,
        after the item's attachments.

        Raises:
            ValidationException: a file is over 16 MiB.
            RecordNotFoundException: no item has the id.
            InvalidOperationException: the project has no session.
        """
        item = self.db.get(Item, item_id)
        if item is None:
            raise RecordNotFoundException("Item", str(item_id))
        project = self.db.get_one(Project, item.project_id)
        return self._copied(project, item, files, f"attach files to item {item.id}")

    def attach_to_draft(
        self, project_id: uuid.UUID, files: Sequence[InventedFileSchema]
    ) -> list[Attachment]:
        """`files` copied into the draft from the session's working folder by
        the project's session in one call, as its definition chat's
        `attach_file` copies them with no `to` (F36.6): one batch, the
        project's next, hung on nothing.

        Raises:
            ValidationException: a file is over 16 MiB.
            RecordNotFoundException: no project has the id.
            InvalidOperationException: the project is no draft, or has no
                session.
        """
        project = self.db.get(Project, project_id)
        if project is None:
            raise RecordNotFoundException("Project", str(project_id))
        operation = f"attach files to the draft of project {project.id}"
        if project.state_code is not ProjectState.DRAFT:
            raise InvalidOperationException(
                operation, "the project is no draft: a file hangs on nothing in one"
            )
        return self._copied(project, None, files, operation)

    def _copied(
        self,
        project: Project,
        item: Item | None,
        files: Sequence[InventedFileSchema],
        operation: str,
    ) -> list[Attachment]:
        """`files` copied by the project's session in one call, hung on `item`
        or on nothing."""
        session = self._session_of(project, operation)
        # A spec makes the project's sessions with an environment_id.
        assert session.environment_id is not None
        return self.attach_service.attach(
            item,
            session,
            [
                Copy(
                    file.title,
                    file.filename,
                    file.content_type,
                    file.content,
                    f"{session.cwd}/{file.filename}",
                )
                for file in files
            ],
            environment_id=session.environment_id,
        )

    def _invented_environment(
        self, environment_id: str, name: str, *, own_from: str | None = None
    ) -> Environment:
        """The environment put into Agents, and its copy. The caller has no
        transaction open."""
        answer = self.agents.put_environment(environment_id, name, own_from=own_from)
        self.environment_copies.take(self.db, answer)
        return self.db.get_one(Environment, environment_id)

    def _ingest(
        self, project: Project, document: Document, session: AgentSession, text: str
    ) -> Ingested:
        self._saving_turn(session)
        return self.ingest_service.ingest(
            tree_path(project, document.path),
            text.encode(),
            self.tree_service.hash(project, document),
            self.db.get_one(Environment, session.environment_id),
            session,
        )

    def _saving_turn(self, session: AgentSession) -> None:
        """A Turn of `session` in flight, opened when it has none, sent as a
        brief: a save that lands after its session's turn ended writes no
        document (design 1 §7)."""
        in_flight = Turn.session_id == session.id, Turn.ended_at.is_(None)
        if self.db.scalar(select(exists().where(*in_flight))):
            return
        now = self.db.scalar(select(func.now()))
        assert now is not None
        seq = self.db.scalar(
            select(func.coalesce(func.max(Turn.seq), 0) + 1).where(
                Turn.session_id == session.id
            )
        )
        self.db.add(
            Turn(
                session_id=session.id,
                seq=seq,
                message=SAVING_BRIEF,
                started_at=now,
                cause_code=TurnCause.BRIEF,
            )
        )
        session.turns += 1
        session.turn_started_at, session.turn_ended_at = now, None
        self.db.flush()

    def _session_of(self, project: Project, operation: str) -> AgentSession:
        """The project's session started last."""
        session = self.db.scalars(
            select(AgentSession)
            .where(AgentSession.project_id == project.id)
            .order_by(AgentSession.started_at.desc().nulls_last(), AgentSession.id)
            .limit(1)
        ).first()
        if session is None:
            raise InvalidOperationException(
                operation,
                "the project has no session: make it with an environment_id",
            )
        return session

    def _job(self, project: Project) -> AgentSession:
        """A job of Pilot's own of `project`, in the store, idle, with no work
        item of its own."""
        session = AgentSession(
            project_id=project.id,
            kind_code=JOB,
            cwd=STORE_REPO,
            token_hash=hashlib.sha256(uuid.uuid4().bytes).hexdigest(),
            state_code=SessionState.IDLE,
        )
        self.db.add(session)
        self.db.flush()
        return session

    def _invented_member(self, handle: str) -> User:
        person = self.db.scalars(
            select(User).where(User.handle == handle, User.kind_code == UserKind.PERSON)
        ).first()
        if person is None:
            raise RecordNotFoundException("Person", handle)
        return person

    def _session(
        self, project: Project, environment: Environment, now: datetime
    ) -> AgentSession:
        """An idle work session of `project` in `environment`."""
        session = AgentSession(
            project_id=project.id,
            environment_id=environment.id,
            kind_code="work",
            cwd="/work/Invented",
            token_hash=hashlib.sha256(project.id.bytes).hexdigest(),
            state_code=SessionState.IDLE,
            started_at=now,
        )
        self.db.add(session)
        self.db.flush()
        return session

    def _transitions(
        self, project: Project, by: User, at: datetime, *kinds: TransitionKind
    ) -> None:
        """The transitions of `kinds`, in their order, at one instant."""
        for kind in kinds:
            self.db.add(
                ProjectTransition(
                    project_id=project.id, kind_code=kind, at=at, by_user_id=by.id
                )
            )
            # One flush each: at one instant, the ids keep `kinds`' order.
            self.db.flush()


def _plan_json(
    ticket: str | None,
    repo: str | None,
    tasks: list[dict[str, Any]],
    notes: list[dict[str, Any]],
) -> bytes:
    """A save of `plan.json`: the ticket, the repo, the tasks with their
    notes, and the plan's own notes."""
    return json.dumps(
        {"ticket": ticket, "repo": repo, "tasks": tasks, "notes": notes}
    ).encode()


def _invented_plan(
    ticket: str | None,
    repo: str | None,
    tasks: list[InventedTaskSchema],
    notes: list[InventedNoteSchema],
) -> bytes:
    """A save of `plan.json` of an invented plan's steps, with their notes,
    and its own notes."""
    return _plan_json(
        ticket,
        repo,
        [
            {
                "id": task.id,
                "title": task.title,
                "status": task.status.value,
                "notes": [note.model_dump() for note in task.notes],
            }
            for task in tasks
        ],
        [note.model_dump() for note in notes],
    )
