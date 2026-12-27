"""The projects' first layer: a draft made from the plus or by a call (F46.1,
F47.1, F150.9), and Create project, which opens it (F48); with the project's
row held and the transition written, which every change of its standing
takes (DB 170) (`ProjectService`)."""

import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime

import pilot_dsl as dsl
from sqlalchemy import ColumnElement, exists, or_, select
from sqlalchemy.orm import Session

from app.database import scoped_savepoint
from app.engine.attachments import AttachService
from app.engine.bus import EngineBus, ManifestChanged, ProjectChanged
from app.engine.documents import DocumentService
from app.engine.permalinks import as_id
from app.engine.record import RecordService
from app.engine.views import ViewService
from app.exceptions import InvalidOperationException, RecordNotFoundException
from app.models import (
    Chat,
    Document,
    Project,
    ProjectMember,
    ProjectTransition,
    Turn,
    User,
)
from app.models.reference import (
    ChatKind,
    CloseCause,
    DocumentRole,
    ProjectState,
    TransitionKind,
    UserKind,
)
from app.services.auth_service import AuthContext
from app.services.chat_close_service import ChatCloseService
from app.services.halt_file_service import HaltFileService
from app.services.job_service import JobService
from app.services.people_service import PeopleService
from app.services.session_start_service import SessionStartService
from app.services.session_use import SessionUses
from app.services.step_estimate import StepEstimates
from app.services.timeline_service import TimelineService


@dataclass(frozen=True)
class _Creation:
    """What Create project takes from a draft it can create: the slug its
    front matter names, its text as it stands, and the first message to its
    definition chat, the opening's words, and that message's author."""

    slug: str
    text: str
    words: str
    author: User


_VERBS = {
    TransitionKind.FINISHED: "finish",
    TransitionKind.REOPENED: "reopen",
    TransitionKind.ARCHIVED: "archive",
    TransitionKind.BROUGHT_BACK: "bring back",
    TransitionKind.AUTOPILOT_ON: "turn auto pilot on for",
    TransitionKind.AUTOPILOT_OFF: "turn auto pilot off for",
    TransitionKind.PAUSED: "pause",
    TransitionKind.RESUMED: "resume",
    TransitionKind.OPENED: "create",
    TransitionKind.ADOPTED: "adopt",
    TransitionKind.UNATTENDED_ON: "turn the unattended flag on for",
    TransitionKind.UNATTENDED_OFF: "take over",
}
"""What a person does with each kind, as a refusal names it."""

ARCHIVED_REFUSAL = "it is archived, and an archived project takes Bring back alone"

ADOPTED_REFUSAL = "it is adopted, and an adopted project stays as it was born"

WRITING_REFUSAL = "Pilot is writing"
"""Create project's refusal while a Turn of the definition chat is in flight
(F48.1): it waits for the turn's end."""

NOTHING_DRAFTED_REFUSAL = "nothing is drafted"

NO_SLUG_REFUSAL = "the draft names no slug"

NOBODY_TO_REACH_REFUSAL = (
    "it has nobody to reach: name a person for it, or start it attended"
)
"""Why a call that would start a draft unattended with no member is refused
(F151.6; DB 341)."""

ID_SLUG_PROBLEM = "reads as a project's id"
"""Why Create project refuses a slug that reads as an id: an address that
does is one (`ProjectService.at_address`)."""


class DraftLayer:
    """Makes a draft, and creates the project from it."""

    def __init__(
        self,
        db: Session,
        engine_bus: EngineBus,
        people_service: PeopleService,
        record_service: RecordService,
        view_service: ViewService,
        timeline_service: TimelineService,
        session_start_service: SessionStartService,
        chat_close_service: ChatCloseService,
        document_service: DocumentService,
        attach_service: AttachService,
        job_service: JobService,
        halt_file_service: HaltFileService,
        step_estimates: StepEstimates,
        base_url: str,
        session_uses: SessionUses,
    ) -> None:
        """
        Args:
            base_url: The app's public address, which a project's `url`
                starts with
        """
        self.db = db
        self.engine_bus = engine_bus
        self.session_uses = session_uses
        self.people_service = people_service
        self.record_service = record_service
        self.view_service = view_service
        self.timeline_service = timeline_service
        self.session_start_service = session_start_service
        self.chat_close_service = chat_close_service
        self.document_service = document_service
        self.attach_service = attach_service
        self.job_service = job_service
        self.halt_file_service = halt_file_service
        self.step_estimates = step_estimates
        self.base_url = base_url

    def create(self, auth: AuthContext) -> Project:
        """The caller's draft, now, which its first message starts (F46.1):
        its creator its first member (F127), its draft, `project.md`, born
        empty (F47.1), in the project list as a draft. Once committed the
        `manifest` event writes its folder, `draft-<number>`, into the store's
        tree, which its definition chat's start waits for (F50).

        Raises:
            InvalidOperationException: the caller has not chosen a handle.
        """
        person = self.people_service.require_person(auth, "start a new project")
        return self._draft(person, [person.id], "")

    def create_by_call(
        self,
        service_user: User,
        title: str | None,
        for_handle: str | None,
        *,
        autopilot: bool = False,
        unattended: bool = False,
    ) -> Project:
        """A call's draft, now, which its brief starts (F150.9; DB 339):
        `service_user` its creator and no member of it; its members, from its
        `created_at`, the person `for_handle` names and every person whose
        `join_calls` is on, nobody where there is neither; its draft born with
        `title` in its front matter, the project's name until Pilot writes its
        own (F47.1). `autopilot` and `unattended` write `autopilot_on` and
        `unattended_on` at its `created_at`, by `service_user`, in that order
        (F4, F151; DB 340). It is in the project list and the store's tree as
        the plus's draft is.

        Raises:
            RecordNotFoundException: no person has the handle `for_handle`.
            InvalidOperationException: `unattended` with nobody to be its
                member (F151.6; DB 341), and nothing is written.
        """
        joining: ColumnElement[bool] = User.join_calls.is_(True)
        if for_handle is not None:
            named = self.db.scalar(
                select(User.id).where(
                    User.handle == for_handle, User.kind_code == UserKind.PERSON
                )
            )
            if named is None:
                raise RecordNotFoundException("Person", for_handle)
            joining = or_(joining, User.id == named)
        # `join_calls` is true on Pilot's row and a service user's too, and
        # is read for a person alone (DB decision 77).
        members = self.db.scalars(
            select(User.id)
            .where(User.kind_code == UserKind.PERSON, joining)
            .order_by(User.handle)
        ).all()
        if unattended and not members:
            raise InvalidOperationException(
                "start an unattended project", NOBODY_TO_REACH_REFUSAL
            )
        births = [
            kind
            for kind, written in (
                (TransitionKind.AUTOPILOT_ON, autopilot),
                (TransitionKind.UNATTENDED_ON, unattended),
            )
            if written
        ]
        return self._draft(
            service_user,
            members,
            "" if title is None else dsl.with_title("", title),
            births,
        )

    def _draft(
        self,
        creator: User,
        members: Sequence[uuid.UUID],
        text: str,
        births: Sequence[TransitionKind] = (),
    ) -> Project:
        """A draft by `creator`, now, `members` its members from its
        `created_at`, its draft, `project.md`, born with `text`, and the
        transitions of `births`, in their order, by `creator` at its
        `created_at`."""
        at = datetime.now(UTC)
        project = Project(created_by_user_id=creator.id, created_at=at)
        self.db.add(project)
        self.db.flush()
        self.db.add_all(
            ProjectMember(project_id=project.id, user_id=member, joined_at=at)
            for member in members
        )
        self.db.flush()
        for kind in births:
            self._write(project, creator, at, kind)
        self.document_service.bear_draft(project, text)
        self.engine_bus.emit(ProjectChanged(project.id))
        self.engine_bus.emit(ManifestChanged())
        return project

    def create_as_pilot(self, project_id: uuid.UUID) -> str | None:
        """Pilot's Create project of an unattended draft, as the button's
        (`_create`), in the caller's transaction, which holds the project's
        row `FOR UPDATE`: the server's at a turn's end of its definition chat
        (F151.2; DB 342). None once created; refused, nothing is written, the
        savepoint letting go of whatever Create wrote before its refusal, and
        the refusal is answered in Create's words, "Cannot create <name>
        because <cause>"."""
        project = self._locked(project_id)
        try:
            with scoped_savepoint(self.db):
                self._create(project, self._pilot())
        except InvalidOperationException as refused:
            return refused.message
        return None

    def _create(self, project: Project, person: User) -> None:
        """Create project (F48), by `person`, now, under the project's row: the
        draft opened, `opened`, its slug the one its front matter names (DB
        decision 1), then paused by Pilot (`paused`, DB Project Transition;
        D083), so that its work waits for a person's resume once its plan is
        ready, its setup let through (`pause_lets_through`), unless it stays
        unattended, which Pilot's own Create leaves it (F48.3, F151.2; DB
        342); the
        handbook and the journal born empty beside the draft (F129.2,
        F169.1); the opening first on the timeline, the first message to the
        definition chat verbatim by its author (F18), the draft as it stands
        copied onto it, then every attachment hung on nothing (F18.1, F36.6);
        the setup after it, Pilot's first background job (F49), whose session is
        created once the project's new folder is on disk; and the definition
        chat closed, `created` (F48.2, F130.2), so that the next message
        starts the project's chat. A person's Create of an unattended draft
        switches the flag off with it (`_taken_over`), its project paused as
        any. Once committed the `manifest` event moves
        the project's folder from `draft-<number>` to `<slug>`.

        Refused while Pilot writes, while nothing is drafted or while the
        draft has no valid slug, never for an ask it leaves open (F48.1);
        for a project that is no draft, or is archived; and while no
        controller is configured or Pilot has no store, which the setup
        needs.
        """
        # Pilot's writing is read under the open chat's lock: a message's
        # send under way holds it from before its Turn to its commit.
        self.chat_close_service.open_chat(self.db, project)
        creation = self._creation(project)
        if isinstance(creation, str):
            raise InvalidOperationException(
                _operation(project, TransitionKind.OPENED), creation
            )
        at = datetime.now(UTC)
        self._write(project, person, at, TransitionKind.OPENED)
        # In the flush that opens it: `ck_projects_unopened_slug`.
        project.slug = creation.slug
        self.db.flush()
        if not project.unattended or person.kind_code is UserKind.PERSON:
            self._write(project, self._pilot(), at, TransitionKind.PAUSED)
        # After the pause: the ready box is found by Pilot's pause standing
        # right after `opened` (`TimelineService._ready_after`).
        self._taken_over(project, person, at)
        self.document_service.bear_handbook(project)
        self.document_service.bear_journal(project)
        opening = self.document_service.bear_opening(
            project,
            f"{creation.author.name} started this project",
            creation.author,
            creation.words,
        )
        self.attach_service.attach_draft(opening, creation.text)
        self.attach_service.hang_unhung(opening)
        self.job_service.setup(project, at, _operation(project, TransitionKind.OPENED))
        self.chat_close_service.close_open(self.db, project, CloseCause.CREATED, at)
        self.view_service.timeline_moved(project)
        self.engine_bus.emit(ManifestChanged())

    def _taken_over(self, project: Project, person: User, at: datetime) -> None:
        """`unattended_off` by `person` at `at`, the last transition of its
        instant, where `person` is a person whose Create, Finish or Reopen
        meets the unattended flag on (DB 340): their lifecycle from then, as
        the menu's take-over makes it. Pilot's own leave the flag on."""
        if project.unattended and person.kind_code is UserKind.PERSON:
            self._write(project, person, at, TransitionKind.UNATTENDED_OFF)

    def _pilot(self) -> User:
        return self.db.scalars(
            select(User).where(User.kind_code == UserKind.AGENT)
        ).one()

    def _creation(self, project: Project) -> _Creation | str:
        """What Create project takes from the project, or why it is refused
        now: its standing, then Pilot writing in its definition chat, then
        nothing drafted — the draft as empty as the Draft tab reads it, or
        no message to its definition chat — then a slug the draft does not
        name, or one the record refuses or another project has (F48.1)."""
        refusal = _refusal(project, TransitionKind.OPENED)
        if refusal is not None:
            return refusal
        if self._writing(project):
            return WRITING_REFUSAL
        text = self.db.scalars(
            select(Document.published_text).where(
                Document.project_id == project.id,
                Document.role_code == DocumentRole.DRAFT,
            )
        ).one()
        # The draft is born published (`bear_draft`).
        assert text is not None
        first = self.db.scalars(
            select(Turn)
            .join(Chat, Chat.id == Turn.session_id)
            .where(
                Chat.project_id == project.id,
                Chat.kind_code == ChatKind.DEFINITION,
                Turn.author_user_id.is_not(None),
            )
            .order_by(Turn.id)
            .limit(1)
        ).one_or_none()
        parsed = dsl.parse(text)
        if first is None or (parsed.title is None and not dsl.body(text)):
            return NOTHING_DRAFTED_REFUSAL
        slug = parsed.front_matter.slug
        if slug is None:
            return NO_SLUG_REFUSAL
        problem = dsl.slug_problem(
            slug,
            set(
                self.db.scalars(
                    select(Project.slug).where(
                        Project.id != project.id, Project.slug.is_not(None)
                    )
                )
            ),
        )
        if problem is None and as_id(slug) is not None:
            problem = ID_SLUG_PROBLEM
        if problem is not None:
            return f"the draft's slug `{slug}` {problem}"
        # A person's Turn has their words (`ck_turns_words`).
        assert first.author_user_id is not None and first.words is not None
        return _Creation(
            slug=slug,
            text=text,
            words=first.words,
            author=self.db.get_one(User, first.author_user_id),
        )

    def _writing(self, project: Project) -> bool:
        """Whether a Turn of the project's open chat is in flight: Pilot
        answering, its start held or under way included (F35)."""
        return bool(
            self.db.scalar(
                select(
                    exists().where(
                        Chat.project_id == project.id,
                        Chat.closed_at.is_(None),
                        Turn.session_id == Chat.id,
                        Turn.ended_at.is_(None),
                    )
                )
            )
        )

    def _locked(self, project_id: uuid.UUID, *, exclusive: bool = False) -> Project:
        """The project, its row held until the transaction ends, so that two
        changes of its standing never interleave, read as the lock found it;
        `exclusive` for a change whose closes hold it so
        (`RecordService._closing`), the switch's Yes. A change that stops the
        project's sessions holds it shared, and closes its archive question
        under the question's document row alone
        (`RecordService.close_archive_question`).

        Raises:
            RecordNotFoundException: no project has the id.
        """
        project = self.db.scalars(
            select(Project)
            .where(Project.id == project_id)
            .with_for_update(key_share=not exclusive)
            .execution_options(populate_existing=True)
        ).one_or_none()
        if project is None:
            raise RecordNotFoundException("Project", str(project_id))
        return project

    def _write(
        self, project: Project, person: User, at: datetime, kind: TransitionKind
    ) -> None:
        """The transition, and the cache it changes (DB 170)."""
        self.db.add(
            ProjectTransition(
                project_id=project.id, kind_code=kind, at=at, by_user_id=person.id
            )
        )
        # One flush each: at one instant, the ids keep the transitions' order.
        self.db.flush()
        match kind:
            case TransitionKind.FINISHED:
                project.state_code = ProjectState.FINISHED
            case TransitionKind.ARCHIVED:
                project.archived = True
            case TransitionKind.BROUGHT_BACK:
                project.archived = False
            case TransitionKind.AUTOPILOT_ON:
                project.autopilot = True
            case TransitionKind.AUTOPILOT_OFF:
                project.autopilot = False
            case TransitionKind.REOPENED | TransitionKind.OPENED:
                project.state_code = ProjectState.OPEN
            case TransitionKind.PAUSED:
                project.paused = True
            case TransitionKind.RESUMED:
                project.paused = False
            case TransitionKind.UNATTENDED_ON:
                project.unattended = True
            case TransitionKind.UNATTENDED_OFF:
                project.unattended = False


def _refusal(project: Project, kind: TransitionKind) -> str | None:
    """Why the project's standing does not allow a transition of `kind`, or
    none: a kind follows from the standing it leaves (DB 170), nothing
    follows an adopted project's birth, Bring back included, and `adopted`
    follows nothing, nor does `unattended_on`, a call's at its draft's birth
    alone (DB 340), an archived
    project takes Bring back alone (D012), `unattended_off` follows the flag
    on in any state (DB 340), and auto pilot is an open project's
    (F2.6, F4.1), as the pause is (F141.2); Create project opens a draft
    alone, what its draft allows aside (`ProjectService._creation`)."""
    if project.state_code is ProjectState.ADOPTED:
        return ADOPTED_REFUSAL
    if kind is TransitionKind.ADOPTED:
        return "a project is adopted at its birth alone"
    if kind is TransitionKind.UNATTENDED_ON:
        return "a call starts a project unattended at its birth alone"
    if kind is TransitionKind.BROUGHT_BACK:
        return None if project.archived else "it is not archived"
    if project.archived:
        return ARCHIVED_REFUSAL
    if kind is TransitionKind.UNATTENDED_OFF and not project.unattended:
        return "it is not unattended"
    state = project.state_code
    if kind is TransitionKind.OPENED and state is not ProjectState.DRAFT:
        return "it is no draft"
    if kind is TransitionKind.FINISHED:
        if state is ProjectState.DRAFT:
            return "it is a draft"
        if state is ProjectState.FINISHED:
            return "it is finished already"
    if kind is TransitionKind.REOPENED and state is not ProjectState.FINISHED:
        return "it is not finished"
    if kind in (TransitionKind.AUTOPILOT_ON, TransitionKind.PAUSED):
        if state is ProjectState.DRAFT:
            return "it is a draft"
        if state is ProjectState.FINISHED:
            return "it is finished"
    if kind is TransitionKind.AUTOPILOT_ON and project.autopilot:
        return "auto pilot is on already"
    if kind is TransitionKind.AUTOPILOT_OFF and not project.autopilot:
        return "auto pilot is off already"
    if kind is TransitionKind.PAUSED and project.paused:
        return "it is paused already"
    if kind is TransitionKind.RESUMED and not project.paused:
        return "it is not paused"
    return None


def project_name(project: Project) -> str:
    """The project as a refusal or an effect line names it."""
    return project.name or "the untitled project"


def _operation(project: Project, kind: TransitionKind) -> str:
    return f"{_VERBS[kind]} {project_name(project)}"
