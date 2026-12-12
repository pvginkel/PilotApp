"""The projects as the signed-in person reads them, the project list's tabs
and a project's head, its status among them (F1, F2, F3, F141.1), and the
project an address names; a draft made from the plus (F46.1, F47.1), and
Create project, which opens it (F48); and what they change of a project's
standing, its transitions and their membership (F4.1, F5, F6, F127, F128,
F141.2)."""

import uuid
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime

import pilot_dsl as dsl
from sqlalchemy import ColumnElement, exists, false, func, or_, select
from sqlalchemy.orm import Session

from app.database import scoped_savepoint
from app.engine.attachments import AttachService
from app.engine.bus import EngineBus, ManifestChanged, ProjectChanged
from app.engine.documents import (
    ARCHIVE,
    ARCHIVE_BLOCK,
    KEEP,
    OPENING,
    DocumentService,
)
from app.engine.paths import DRAFT_FOLDER, DRAFT_NUMBER_MAX, folder
from app.engine.record import RecordService, autopilot_may_take
from app.engine.views import ViewService
from app.exceptions import InvalidOperationException, RecordNotFoundException
from app.models import (
    Chat,
    Document,
    Environment,
    Item,
    ItemKind,
    PlanNote,
    PlanTask,
    ProgressStep,
    Project,
    ProjectMember,
    ProjectTransition,
    Turn,
    User,
    Work,
)
from app.models import Session as AgentSession
from app.models.reference import (
    ChatKind,
    CloseCause,
    DocumentRole,
    ProgressState,
    ProjectState,
    SessionState,
    TaskStatus,
    TransitionKind,
    UserKind,
)
from app.schemas.projects import ProjectStatus
from app.services.auth_service import AuthContext
from app.services.chat_close_service import ChatCloseService
from app.services.halt_file_service import HaltFileService
from app.services.handing import hand_over, sides
from app.services.job_service import JobService
from app.services.people_service import PeopleService
from app.services.session_start_service import STOPPABLE, SessionStartService
from app.services.session_use import SessionUses
from app.services.step_estimate import (
    StepEstimates,
    WorkEstimate,
    project_estimate,
)
from app.services.timeline_service import (
    WAIT,
    Badge,
    TimelineService,
    waiting_on_a_member,
)
from app.services.working_on import Reading
from app.utils.after_commit import after_commit


@dataclass(frozen=True)
class PlanProgress:
    """The steps done and in progress, of the steps in the plan."""

    done: int
    total: int
    in_progress: tuple[str, ...]


@dataclass(frozen=True)
class ProjectTab:
    project: Project
    finished_at: datetime | None
    status: ProjectStatus | None
    member: bool
    progress: PlanProgress
    badge: Badge


@dataclass(frozen=True)
class PlanStep:
    task: PlanTask
    notes: tuple[PlanNote, ...]


@dataclass(frozen=True)
class RunningWork:
    """A work item whose Session Finish and Archive stop."""

    id: uuid.UUID
    seq: int
    title: str | None
    environment: str | None
    """Its Session's environment, by name; none while the Session has none."""
    in_progress: tuple[str, ...]
    """The labels of its run's steps in progress, in its list's order, as its
    progress button names them (F145.2)."""
    estimate: WorkEstimate | None
    """What its badge shows; none where it shows nothing (F156.8)."""


@dataclass(frozen=True)
class FinishedWith:
    """The settings a finished project ran with, as at its finish, its latest
    (F150.7): the Finish switches auto pilot off at its instant (DB 171), and
    a person's the unattended flag (DB 340), so the row's own read off."""

    autopilot: bool
    unattended: bool


@dataclass(frozen=True)
class ProjectHead:
    project: Project
    finished_with: FinishedWith | None
    """Its settings as at its finish; none unless it is finished."""
    status: ProjectStatus | None
    member: bool
    members: tuple[User, ...]
    progress: PlanProgress
    steps: tuple[PlanStep, ...]
    notes: tuple[PlanNote, ...]
    running_work: tuple[RunningWork, ...]
    estimate: WorkEstimate | None
    """The time its running work still takes, as its head shows it: one of
    `running_work`'s (F156.8)."""
    open_items: int
    autopilot_may_take: int
    """The open confirmations the switch answers (F4.2; DB decision 58)."""
    create_refusal: str | None
    """Why Create project cannot be pressed now; none when it can (F48.1)."""
    url: str
    """The project's page in the app."""


@dataclass(frozen=True)
class ProjectEstimates:
    """A project's estimates as they read now."""

    project: WorkEstimate | None
    """The one its head shows."""
    work_items: tuple[WorkEstimate, ...]
    """Its running work items' that show a badge, in timeline order."""


@dataclass(frozen=True)
class _Creation:
    """What Create project takes from a draft it can create: the slug its
    front matter names, its text as it stands, and the first message to its
    definition chat, the opening's words, and that message's author."""

    slug: str
    text: str
    words: str
    author: User


@dataclass(frozen=True)
class Activity:
    """What of a project runs and waits, as its status reads it (DB 228)."""

    running: bool
    """A Session of the project is `running`, a Chat's and a Conversation's
    included."""
    work_running: bool
    """A Work of the project is `running`: a work item or a job."""
    waiting: bool
    """An open Item waits on a member, F94.5's set (225)."""
    wait_open: bool
    """A Wait of the project is open."""


_QUIET = Activity(running=False, work_running=False, waiting=False, wait_open=False)


def project_status(
    project: Project, activity: Activity, progress: PlanProgress
) -> ProjectStatus | None:
    """The project's status (DB 228): paused, or pausing while a Session of
    it is `running`; then running, waiting on you, waiting on an event, done
    while every step of a plan is done, idle; none for a draft, a finished
    and an adopted project (227). A plan with no step is not done."""
    if project.state_code is not ProjectState.OPEN:
        return None
    if project.paused:
        return ProjectStatus.PAUSING if activity.running else ProjectStatus.PAUSED
    if activity.work_running:
        return ProjectStatus.RUNNING
    if activity.waiting:
        return ProjectStatus.WAITING_ON_YOU
    if activity.wait_open:
        return ProjectStatus.WAITING_ON_EVENT
    if progress.total and progress.done == progress.total:
        return ProjectStatus.DONE
    return ProjectStatus.IDLE


def plan_progress(tasks: Iterable[PlanTask]) -> PlanProgress:
    """The progress of `tasks`, the plan's steps in their order."""
    steps = list(tasks)
    return PlanProgress(
        done=sum(task.status_code is TaskStatus.DONE for task in steps),
        total=len(steps),
        in_progress=tuple(
            task.title for task in steps if task.status_code is TaskStatus.IN_PROGRESS
        ),
    )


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

_CLOSES = {
    TransitionKind.FINISHED: CloseCause.FINISHED,
    TransitionKind.REOPENED: CloseCause.REOPENED,
    TransitionKind.ARCHIVED: CloseCause.ARCHIVED,
}
"""The transitions that close the project's open chat and its open
conversations, with their causes: a chat's box is fixed at its create (DB
decision 57), a conversation's as a chat's (DB 334), and neither is open
while its project is archived (DB decision 60)."""

_STOPS = (TransitionKind.FINISHED, TransitionKind.ARCHIVED, TransitionKind.REOPENED)
"""The transitions that stop the project's running, starting and held
Sessions: in a finished project its read-only chat and conversations alone
run (F5.5; DB 334)."""

_QUESTION_CLOSES = {TransitionKind.ARCHIVED: ARCHIVE, TransitionKind.REOPENED: KEEP}
"""The transitions that close the project's open archive question, with the
answer each gives it (DB 265)."""


class ProjectService:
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

    def tabs(self, auth: AuthContext, archived: bool) -> list[ProjectTab]:
        """The archived projects, or every other, in the order they were
        created, with what their tabs show to the caller: the project's
        status (F141.1), and the badge counting what waits on them (F1.4)."""
        projects = list(
            self.db.scalars(
                select(Project)
                .where(Project.archived.is_(archived))
                .order_by(Project.number)
            )
        )
        ids = [project.id for project in projects]
        memberships = self._memberships(auth, ids)
        finished = dict(
            self.db.execute(
                select(ProjectTransition.project_id, func.max(ProjectTransition.at))
                .where(
                    ProjectTransition.project_id.in_(ids),
                    ProjectTransition.kind_code == TransitionKind.FINISHED,
                )
                .group_by(ProjectTransition.project_id)
            ).all()
        )
        steps: dict[uuid.UUID, list[PlanTask]] = {}
        for task in self._steps(ids):
            steps.setdefault(task.project_id, []).append(task)
        progress = {
            project.id: plan_progress(steps.get(project.id, [])) for project in projects
        }
        reading = Reading(self.db)
        activities = self._activities(projects, reading)
        badges = self.timeline_service.badges(
            self.people_service.find(auth), ids, reading
        )
        return [
            ProjectTab(
                project=project,
                finished_at=(
                    finished[project.id]
                    if project.state_code is ProjectState.FINISHED
                    else None
                ),
                status=project_status(
                    project,
                    activities.get(project.id, _QUIET),
                    progress[project.id],
                ),
                member=project.id in memberships,
                progress=progress[project.id],
                badge=badges.get(project.id, Badge(0, False)),
            )
            for project in projects
        ]

    def at_address(self, address: str) -> Project:
        """The project at `address`, the name its pages' URLs take: its id,
        else a draft's folder, `draft-<number>`, which goes on naming the
        project once Create project gives it its slug, else its slug. No slug
        starts `draft-` (`ck_projects_slug`), and Create project takes none
        that reads as an id.

        Raises:
            RecordNotFoundException: no project is at the address.
        """
        project_id = _as_id(address)
        draft = DRAFT_FOLDER.fullmatch(address)
        if project_id is not None:
            named = Project.id == project_id
        elif draft is not None:
            digits = draft["number"]
            held = (
                len(digits) <= len(str(DRAFT_NUMBER_MAX))
                and int(digits) <= DRAFT_NUMBER_MAX
            )
            named = Project.number == int(digits) if held else false()
        else:
            named = Project.slug == address
        project = self.db.scalars(select(Project).where(named)).one_or_none()
        if project is None:
            raise RecordNotFoundException("Project", address)
        return project

    def head(self, auth: AuthContext, project_id: uuid.UUID) -> ProjectHead:
        """The project's head as the caller reads it, a finished project's
        settings as at its finish with it (`_finished_with`).

        Raises:
            RecordNotFoundException: no project has the id.
        """
        project = self.db.get(Project, project_id)
        if project is None:
            raise RecordNotFoundException("Project", str(project_id))
        members = tuple(
            self.db.scalars(
                select(User)
                .join(ProjectMember, ProjectMember.user_id == User.id)
                .where(
                    ProjectMember.project_id == project.id,
                    ProjectMember.left_at.is_(None),
                )
                .order_by(ProjectMember.joined_at, ProjectMember.id)
            )
        )
        tasks = self._steps([project.id])
        notes: dict[str | None, list[PlanNote]] = {}
        for note in self.db.scalars(
            select(PlanNote)
            .where(PlanNote.project_id == project.id, PlanNote.deleted_at.is_(None))
            .order_by(PlanNote.id)
        ):
            notes.setdefault(note.plan_task_id, []).append(note)
        running = self.db.execute(
            select(Item.id, Item.seq, Item.title, Environment.name.label("environment"))
            .join(AgentSession, AgentSession.id == Item.id)
            .outerjoin(Environment, Environment.id == AgentSession.environment_id)
            .where(
                Item.project_id == project.id,
                Item.done_at.is_(None),
                AgentSession.state_code.in_(STOPPABLE),
            )
            .order_by(Item.seq)
        ).all()
        running_ids = [row.id for row in running]
        open_items = self.db.scalar(
            select(func.count())
            .select_from(Item)
            .where(
                Item.project_id == project.id,
                Item.done_at.is_(None),
                Item.kind_code != OPENING,
                Item.id.not_in(running_ids),
            )
        )
        may_take = self.db.scalar(
            select(func.count()).select_from(autopilot_may_take(project).subquery())
        )
        progress = plan_progress(tasks)
        creation = self._creation(project)
        estimates = self.step_estimates.of(self.db, running_ids, datetime.now(UTC))
        in_progress = self._in_progress(running_ids)
        running_work = tuple(
            RunningWork(
                id=row.id,
                seq=row.seq,
                title=row.title,
                environment=row.environment,
                in_progress=in_progress.get(row.id, ()),
                estimate=estimates.get(row.id),
            )
            for row in running
        )
        return ProjectHead(
            project=project,
            finished_with=self._finished_with(project),
            status=project_status(
                project,
                self._activities([project], Reading(self.db)).get(project.id, _QUIET),
                progress,
            ),
            member=project.id in self._memberships(auth, [project.id]),
            members=members,
            progress=progress,
            steps=tuple(
                PlanStep(task, tuple(notes.get(task.task_id, []))) for task in tasks
            ),
            notes=tuple(notes.get(None, [])),
            running_work=running_work,
            estimate=project_estimate(estimates.values()),
            open_items=open_items or 0,
            autopilot_may_take=may_take or 0,
            create_refusal=creation if isinstance(creation, str) else None,
            url=f"{self.base_url}/projects/{folder(project)}",
        )

    def _in_progress(
        self, work_ids: Sequence[uuid.UUID]
    ) -> dict[uuid.UUID, tuple[str, ...]]:
        """The labels of each work item's steps in progress, in its list's
        order; a work item with none left out."""
        if not work_ids:
            return {}
        labels: dict[uuid.UUID, list[str]] = {}
        for work_id, label in self.db.execute(
            select(ProgressStep.work_id, ProgressStep.label)
            .where(
                ProgressStep.work_id.in_(work_ids),
                ProgressStep.state_code == ProgressState.ACTIVE,
            )
            .order_by(ProgressStep.work_id, ProgressStep.position)
        ):
            labels.setdefault(work_id, []).append(label)
        return {work_id: tuple(each) for work_id, each in labels.items()}

    def _finished_with(self, project: Project) -> FinishedWith | None:
        """The settings the project ran with as at its latest finish, read
        from its transitions; none unless it is finished (F150.7). Its
        Finish writes `autopilot_off` right after `finished` while auto pilot
        is on (DB 171), and a person's `unattended_off` while the flag is on
        (DB 340); nothing switches either on again on a finished project, and
        the ids keep one instant's order (`_write`). So auto pilot was on if
        an `autopilot_off` follows its latest `finished`, and the flag was on
        if it still is or an `unattended_off` follows it, a later take-over
        from the menu's included."""
        if project.state_code is not ProjectState.FINISHED:
            return None
        latest = (
            select(func.max(ProjectTransition.id))
            .where(
                ProjectTransition.project_id == project.id,
                ProjectTransition.kind_code == TransitionKind.FINISHED,
            )
            .scalar_subquery()
        )
        switched_off = set(
            self.db.scalars(
                select(ProjectTransition.kind_code).where(
                    ProjectTransition.project_id == project.id,
                    ProjectTransition.id > latest,
                    ProjectTransition.kind_code.in_(
                        (TransitionKind.AUTOPILOT_OFF, TransitionKind.UNATTENDED_OFF)
                    ),
                )
            )
        )
        return FinishedWith(
            autopilot=TransitionKind.AUTOPILOT_OFF in switched_off,
            unattended=(
                project.unattended or TransitionKind.UNATTENDED_OFF in switched_off
            ),
        )

    def estimates(self, project_id: uuid.UUID) -> ProjectEstimates:
        """The time the project's running work still takes, as it reads now
        (F156.8): its open work items' whose Session runs, and of those the
        one its head shows. It reads no item's body and no plan.

        Raises:
            RecordNotFoundException: no project has the id.
        """
        if self.db.get(Project, project_id) is None:
            raise RecordNotFoundException("Project", str(project_id))
        running = self.db.scalars(
            select(Item.id)
            .join(AgentSession, AgentSession.id == Item.id)
            .where(
                Item.project_id == project_id,
                Item.done_at.is_(None),
                AgentSession.state_code == SessionState.RUNNING,
            )
            .order_by(Item.seq)
        ).all()
        estimates = self.step_estimates.of(self.db, running, datetime.now(UTC))
        return ProjectEstimates(
            project=project_estimate(estimates.values()),
            work_items=tuple(estimates.values()),
        )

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

    def transition(
        self,
        auth: AuthContext,
        project_id: uuid.UUID,
        kind: TransitionKind,
        *,
        autopilot_yes: bool = False,
    ) -> None:
        """The caller's transition of `kind`, now, the project's caches
        refreshed with it (DB §7.4). `opened` is Create project (`_create`).
        `autopilot_on` with `autopilot_yes`, the switch's dialog's Yes, then
        answers the open confirmations the switch would have taken, as the
        caller's Yes through `autopilot` (F4.2; DB decisions 7, 58).
        Finish is followed at its instant by `autopilot_off` while auto pilot
        is on and by `resumed` while the project is paused (DB 171), stops
        every session of the project that runs, starts or is held, closes the
        open items unanswered (F5.1), and then puts the archive question, the
        finished project's one open item (F5.6; DB 263). Archive closes an
        open archive question as its Archive and Reopen as its Keep, by the
        caller (DB 265).
        Archive stops them too (F128.1), and nothing of either starts after
        it. Finish, Reopen and Archive close the project's open chat,
        `finished`, `reopened` and `archived`, after its sessions are stopped,
        so that the next message starts a chat under the project's new state
        (F5.5; DB decisions 57, 60): Bring back starts none. A finished
        project's auto pilot is off and it is not paused, so Reopen leaves
        both so (F6). Archive keeps the pause, and Bring back returns it
        (F141.2). A pause and a resume move the reason on the project's held
        work items' lines; once either commits the halt files are swept
        (F141.3), and once a resume commits the gate opens for its held
        starts (F141.5). Archive and Bring back raise the `manifest`
        event once committed: the project's folder leaves the store's tree or
        comes back to it (F128.4). The take-over, `unattended_off`, switches
        the unattended flag off and changes nothing else (F151.1); the
        caller's Create, Finish or Reopen of an unattended project writes one
        with it (`_taken_over`).

        Raises:
            RecordNotFoundException: no project has the id.
            InvalidOperationException: the caller has not chosen a handle, or
                the project's standing does not allow `kind` (DB 170), or
                Create project's draft does not (F48.1), or the Yes's close
                of an item of Pilot's own finds no controller or no store
                environment configured to place its job on.
        """
        project = self._locked(project_id, exclusive=autopilot_yes)
        person = self.people_service.require_person(auth, _operation(project, kind))
        self._transition(project, person, kind, autopilot_yes=autopilot_yes)

    def transition_as(
        self, user: User, project_id: uuid.UUID, kind: TransitionKind
    ) -> None:
        """`user`'s transition of `kind`, as `transition` makes the caller's:
        Pilot's Finish through `finish` (F5.4).

        Raises:
            RecordNotFoundException: no project has the id.
            InvalidOperationException: the project's standing does not allow
                `kind` (DB 170).
        """
        self._transition(self._locked(project_id), user, kind)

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

    def finish_and_archive(
        self, finisher: User, archiver: User, project_id: uuid.UUID
    ) -> None:
        """Finish and archive in one act, Pilot's `finish` with `archive`
        (F5.4): `finisher`'s Finish as `transition_as` makes it, but for the
        archive question, which is not placed, followed at the same instant
        by `archiver`'s Archive, with every effect of the menu's Archive
        (F128.1). The transitions' ids keep their order (`_write`).

        Raises:
            RecordNotFoundException: no project has the id.
            InvalidOperationException: the project's standing does not allow
                Finish (DB 170), and then nothing is archived.
        """
        project = self._locked(project_id)
        at = datetime.now(UTC)
        self._transition(
            project, finisher, TransitionKind.FINISHED, at=at, asks_archive=False
        )
        self._transition(project, archiver, TransitionKind.ARCHIVED, at=at)

    def archive_by_its_question(
        self, person: User, question: Item, local_id: str, note: str | None
    ) -> None:
        """Archive on the archive question (F5.6; DB 265): the question
        answered Archive by `person`, with `note`, and the project archived by
        them in the same act, with every effect of the menu's Archive
        (F128.1), under the project's row as every change of its standing.
        Archive on a question `person` answered Archive already, with the
        same `note`, is taken as done and changes nothing.

        Raises:
            RecordNotFoundException: the question has no block `local_id`.
            InvalidOperationException: the question is done otherwise, or the
                project's standing does not allow Archive (DB 170).
        """
        project = self._locked(question.project_id)
        operation = f"answer block {local_id} of item {question.id}"
        if local_id != ARCHIVE_BLOCK:
            raise RecordNotFoundException("Block", f"{question.id}/{local_id}")
        self.db.refresh(question)
        if question.done_at is not None:
            document = self.db.get_one(Document, question.id, populate_existing=True)
            if self.record_service.answered_so(
                document, local_id, person, ARCHIVE, note=note
            ):
                return
            raise InvalidOperationException(operation, "the item is done")
        self.record_service.close_archive_question(project, person, ARCHIVE, note=note)
        self._transition(project, person, TransitionKind.ARCHIVED)

    def _transition(
        self,
        project: Project,
        person: User,
        kind: TransitionKind,
        *,
        autopilot_yes: bool = False,
        at: datetime | None = None,
        asks_archive: bool = True,
    ) -> None:
        """`person`'s transition of `kind` under the project's row, at `at`,
        now where none is given; a Finish puts the archive question unless
        `asks_archive` is off (`finish_and_archive`). A Block that the stops
        of a Finish, an Archive or a Reopen leave to a person is handed at
        `at` (`hand_over`); one of an Item the Finish closes is not."""
        if kind is TransitionKind.OPENED:
            self._create(project, person)
            return
        refusal = _refusal(project, kind)
        if refusal is not None:
            raise InvalidOperationException(_operation(project, kind), refusal)
        if at is None:
            at = datetime.now(UTC)
        paused = project.paused
        if kind in _QUESTION_CLOSES:
            # Before the archived flag, which refuses every close (D012).
            self.record_service.close_archive_question(
                project, person, _QUESTION_CLOSES[kind]
            )
        self._write(project, person, at, kind)
        handing = None
        # Before the closes, which lock the Items after their Sessions.
        if kind in _STOPS:
            handing = sides(self.db, project.id)
            self.session_start_service.stop_project(self.db, project, person, at)
        if kind in _CLOSES:
            self.chat_close_service.close_open(self.db, project, _CLOSES[kind], at)
            self.chat_close_service.close_conversations(
                self.db, project, _CLOSES[kind], at
            )
        if kind is TransitionKind.FINISHED:
            if project.autopilot:
                self._write(project, person, at, TransitionKind.AUTOPILOT_OFF)
            if project.paused:
                self._write(project, person, at, TransitionKind.RESUMED)
            self.record_service.close_unanswered(project, person, at)
            if asks_archive:
                self.document_service.bear_archive_question(project)
        if kind in (TransitionKind.FINISHED, TransitionKind.REOPENED):
            self._taken_over(project, person, at)
        if handing is not None:
            hand_over(self.db, handing, at)
        if kind is TransitionKind.AUTOPILOT_ON and autopilot_yes:
            self.record_service.autopilot_yes(project, person)
        if project.paused != paused:
            self._pause_moved(project)
        if kind is TransitionKind.BROUGHT_BACK:
            # Its Sessions owed their nudge may be held again (`at_rest`).
            after_commit(self.session_start_service.release_held)
        if kind in (
            TransitionKind.PAUSED,
            TransitionKind.RESUMED,
            TransitionKind.UNATTENDED_OFF,
        ):
            # Neither the pause nor the flag is in the store's tree: its
            # timeline is unmoved.
            self.engine_bus.emit(ProjectChanged(project.id))
        else:
            self.view_service.timeline_moved(project)
        if kind in (TransitionKind.ARCHIVED, TransitionKind.BROUGHT_BACK):
            self.engine_bus.emit(ManifestChanged())

    def _create(self, project: Project, person: User) -> None:
        """Create project (F48), by `person`, now, under the project's row: the
        draft opened, `opened`, its slug the one its front matter names (DB
        decision 1), then paused by Pilot (`paused`, DB Project Transition;
        D083), so that its work waits for a person's resume once its plan is
        ready, its setup let through (`setups`), unless it stays unattended,
        which Pilot's own Create leaves it (F48.3, F151.2; DB 342); the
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
        if problem is None and _as_id(slug) is not None:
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

    def join(self, auth: AuthContext, project_id: uuid.UUID) -> None:
        """The caller's new membership of the project, a rejoin a new row
        (F127).

        Raises:
            RecordNotFoundException: no project has the id.
            InvalidOperationException: the caller has not chosen a handle, is
                a member, or the project is archived, an adopted one always
                (DB 584).
        """
        project = self._locked(project_id)
        operation = f"join {project_name(project)}"
        person = self.people_service.require_person(auth, operation)
        if project.archived:
            raise InvalidOperationException(operation, _archived_refusal(project))
        if self._membership(project, person) is not None:
            raise InvalidOperationException(operation, "you are a member already")
        self.db.add(
            ProjectMember(
                project_id=project.id, user_id=person.id, joined_at=datetime.now(UTC)
            )
        )
        self.db.flush()
        self.engine_bus.emit(ProjectChanged(project.id))

    def leave(self, auth: AuthContext, project_id: uuid.UUID) -> None:
        """The caller's membership of the project closed (F127).

        Raises:
            RecordNotFoundException: no project has the id.
            InvalidOperationException: the caller has not chosen a handle, is
                no member, or the project is archived.
        """
        project = self._locked(project_id)
        operation = f"leave {project_name(project)}"
        person = self.people_service.require_person(auth, operation)
        if project.archived:
            raise InvalidOperationException(operation, _archived_refusal(project))
        membership = self._membership(project, person)
        if membership is None:
            raise InvalidOperationException(operation, "you are no member")
        membership.left_at = datetime.now(UTC)
        self.db.flush()
        self.engine_bus.emit(ProjectChanged(project.id))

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

    def _pause_moved(self, project: Project) -> None:
        """The project paused or resumed: the reasons of its held work items
        and of those whose nudge is owed moved (`held_reason`); once the
        transaction commits, the halt file written where its work items run
        or deleted where nothing holds it any more (F141.3), the gate asked
        again, which on a resume lets its held starts go on (F141.5) and
        either way turns their Holds to the reason it then reads (DB 362),
        and on a resume the nudges owed sent (DB 232)."""
        for session in self.db.scalars(
            select(AgentSession).where(
                AgentSession.project_id == project.id,
                or_(
                    AgentSession.state_code == SessionState.HELD,
                    AgentSession.nudge_owed_at.is_not(None),
                ),
            )
        ):
            self.session_uses.of(session).moved(self.db, session)
        after_commit(self.halt_file_service.request)
        after_commit(self.session_start_service.release_held)
        if not project.paused:
            after_commit(self.session_start_service.send_nudges)

    def _activities(
        self, projects: list[Project], reading: Reading
    ) -> dict[uuid.UUID, Activity]:
        """What runs and waits in each open project among `projects`, as its
        status reads it (DB 228), Pilot's items as `reading` reads them; one
        where nothing does is left out."""
        ids = [
            project.id
            for project in projects
            if project.state_code is ProjectState.OPEN
        ]
        if not ids:
            return {}
        running: dict[uuid.UUID, bool] = dict(
            self.db.execute(
                select(AgentSession.project_id, func.bool_or(Work.id.is_not(None)))
                .outerjoin(Work, Work.id == AgentSession.id)
                .where(
                    AgentSession.project_id.in_(ids),
                    AgentSession.state_code == SessionState.RUNNING,
                )
                .group_by(AgentSession.project_id)
            ).all()
        )
        waits = {
            row.project_id: row
            for row in self.db.execute(
                select(
                    Item.project_id,
                    func.bool_or(waiting_on_a_member(reading)).label("waiting"),
                    func.bool_or(ItemKind.form == WAIT).label("wait_open"),
                )
                .join(ItemKind, ItemKind.code == Item.kind_code)
                .where(Item.project_id.in_(ids), Item.done_at.is_(None))
                .group_by(Item.project_id)
            )
        }
        return {
            project_id: Activity(
                running=project_id in running,
                work_running=running.get(project_id, False),
                waiting=project_id in waits and waits[project_id].waiting,
                wait_open=project_id in waits and waits[project_id].wait_open,
            )
            for project_id in running.keys() | waits.keys()
        }

    def _membership(self, project: Project, person: User) -> ProjectMember | None:
        return self.db.scalars(
            select(ProjectMember).where(
                ProjectMember.project_id == project.id,
                ProjectMember.user_id == person.id,
                ProjectMember.left_at.is_(None),
            )
        ).one_or_none()

    def _memberships(
        self, auth: AuthContext, project_ids: list[uuid.UUID]
    ) -> set[uuid.UUID]:
        """Which of the projects the caller is a member of; none before they
        chose their handle."""
        person = self.people_service.find(auth)
        if person is None:
            return set()
        return set(
            self.db.scalars(
                select(ProjectMember.project_id).where(
                    ProjectMember.user_id == person.id,
                    ProjectMember.left_at.is_(None),
                    ProjectMember.project_id.in_(project_ids),
                )
            )
        )

    def _steps(self, project_ids: list[uuid.UUID]) -> list[PlanTask]:
        """The plans' steps, project by project, each plan's in its order."""
        return list(
            self.db.scalars(
                select(PlanTask)
                .where(
                    PlanTask.project_id.in_(project_ids),
                    PlanTask.removed_at.is_(None),
                )
                .order_by(PlanTask.project_id, PlanTask.position)
            )
        )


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


def _archived_refusal(project: Project) -> str:
    """Why an archived project takes no change of its members."""
    if project.state_code is ProjectState.ADOPTED:
        return ADOPTED_REFUSAL
    return ARCHIVED_REFUSAL


def project_name(project: Project) -> str:
    """The project as a refusal or an effect line names it."""
    return project.name or "the untitled project"


def _operation(project: Project, kind: TransitionKind) -> str:
    return f"{_VERBS[kind]} {project_name(project)}"


def _as_id(address: str) -> uuid.UUID | None:
    """The id `address` reads as, none when it reads as no uuid."""
    try:
        return uuid.UUID(address)
    except ValueError:
        return None
