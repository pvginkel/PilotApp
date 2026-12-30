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

from sqlalchemy import func, or_, select

from app.engine.documents import OPENING
from app.engine.permalinks import addressed, on_stage, project_link, read
from app.engine.record import autopilot_may_take
from app.exceptions import RecordNotFoundException
from app.models import (
    Environment,
    Item,
    ItemKind,
    PlanNote,
    PlanTask,
    ProgressStep,
    Project,
    ProjectMember,
    ProjectTransition,
    User,
    Work,
)
from app.models import Session as AgentSession
from app.models.reference import (
    ProgressState,
    ProjectState,
    SessionState,
    TaskStatus,
    TransitionKind,
    UserKind,
)
from app.schemas.projects import ProjectStatus
from app.services.auth_service import AuthContext
from app.services.project_standing import StandingLayer
from app.services.session_start_stops import STOPPABLE
from app.services.start_gate import JOB_KIND
from app.services.step_estimate import WorkEstimate, project_estimate
from app.services.timeline_status import (
    WAIT,
    Badge,
    waiting_on_a_member,
    waiting_work,
)
from app.services.working_on_reading import Reading


@dataclass(frozen=True)
class PlanProgress:
    """The steps done and in progress, of the steps in the plan."""

    done: int
    total: int
    in_progress: tuple[str, ...]


@dataclass(frozen=True)
class ListedProject:
    """A project in a list, as every viewer has it."""

    project: Project
    progress: PlanProgress
    status: ProjectStatus | None
    url: str
    """The project's page in the app."""


@dataclass(frozen=True)
class FinishedWith:
    """The settings a finished project ran with, as at its finish, its latest
    (F150.7): the Finish switches auto pilot off at its instant (DB 171), and
    a person's the unattended flag (DB 340), so the row's own read off."""

    autopilot: bool
    unattended: bool


@dataclass(frozen=True)
class OneProject(ListedProject):
    """A project by itself, as every viewer has it."""

    finished_with: FinishedWith | None
    """Its settings as at its finish; none unless it is finished."""
    members: tuple[User, ...]
    """In the order they joined."""
    open_items: int
    """Its open items, neither the opening nor a work item whose Session runs,
    starts or is held at the gate among them."""

    @property
    def autopilot(self) -> bool:
        """Whether auto pilot is on; of a finished project, whether it was at
        its finish (F150.7)."""
        return (self.finished_with or self.project).autopilot

    @property
    def unattended(self) -> bool:
        """Whether it is unattended; of a finished project, whether it was at
        its finish (F150.7)."""
        return (self.finished_with or self.project).unattended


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
class HeadWork:
    """A work item on the project's head: one whose Session Finish and
    Archive stop, or one stopped or failed that waits on a person (F94.5)."""

    id: uuid.UUID
    seq: int
    title: str | None
    environment: str | None
    """Its Session's environment, by name; none while the Session has none."""
    state: SessionState
    """Its Session's state."""
    pilots_own: bool
    """Whether it is one of Pilot's jobs (F59.1)."""
    in_progress: tuple[str, ...]
    """The labels of its run's steps in progress, in its list's order, as its
    progress button names them (F145.2)."""
    steps_done: int
    steps_total: int
    """The steps on its run's list, done and in all (F145.1): none while it
    has published none, and for a job, whose run publishes none."""
    estimate: WorkEstimate | None
    """What its badge shows; none where it shows nothing (F156.8)."""


@dataclass(frozen=True)
class _Steps:
    """A work item's list of steps, as its head entry counts it."""

    in_progress: tuple[str, ...]
    done: int
    total: int


_NO_STEPS = _Steps(in_progress=(), done=0, total=0)


@dataclass(frozen=True)
class ProjectHead:
    project: Project
    finished_with: FinishedWith | None
    """Its settings as at its finish; none unless it is finished."""
    status: ProjectStatus | None
    member: bool
    members: tuple[User, ...]
    creator: User | None
    """The person who created the project, member or not; none where a
    service user did: a call's draft and an adopted project."""
    progress: PlanProgress
    steps: tuple[PlanStep, ...]
    notes: tuple[PlanNote, ...]
    running_work: tuple[HeadWork, ...]
    stopped_work: tuple[HeadWork, ...]
    """Its open work items stopped or failed that wait on a person, F94.5's
    set: a work item is for no one, so they read the same to every caller."""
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


class ProjectService(StandingLayer):
    def listed(self, archived: bool) -> list[ListedProject]:
        """The archived projects, or every other, in the order they were
        created, each with its status (F141.1): the same whoever asks."""
        return self._listed(archived, Reading(self.db))

    def _listed(self, archived: bool, reading: Reading) -> list[ListedProject]:
        return self._as_listed(
            list(
                self.db.scalars(
                    select(Project)
                    .where(Project.archived.is_(archived))
                    .order_by(Project.number)
                )
            ),
            reading,
        )

    def _as_listed(
        self, projects: list[Project], reading: Reading
    ) -> list[ListedProject]:
        """Each of `projects` as a list has it, Pilot's items as `reading` reads
        them."""
        steps: dict[uuid.UUID, list[PlanTask]] = {}
        for task in self._steps([project.id for project in projects]):
            steps.setdefault(task.project_id, []).append(task)
        activities = self._activities(projects, reading)
        listed = []
        for project in projects:
            progress = plan_progress(steps.get(project.id, []))
            listed.append(
                ListedProject(
                    project=project,
                    progress=progress,
                    status=project_status(
                        project, activities.get(project.id, _QUIET), progress
                    ),
                    url=self.link(project),
                )
            )
        return listed

    def link(self, project: Project) -> str:
        """The project's page in the app, its full link."""
        return project_link(self.base_url, project)

    def tabs(self, auth: AuthContext, archived: bool) -> list[ProjectTab]:
        """The archived projects, or every other, in the order they were
        created, with what their tabs show to the caller: the project's
        status (F141.1), and the badge counting what waits on them (F1.4)."""
        reading = Reading(self.db)
        listed = self._listed(archived, reading)
        ids = [each.project.id for each in listed]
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
        badges = self.timeline_service.badges(
            self.people_service.find(auth), ids, reading
        )
        return [
            ProjectTab(
                project=each.project,
                finished_at=(
                    finished[each.project.id]
                    if each.project.state_code is ProjectState.FINISHED
                    else None
                ),
                status=each.status,
                member=each.project.id in memberships,
                progress=each.progress,
                badge=badges.get(each.project.id, Badge(0, False, 0)),
            )
            for each in listed
        ]

    def at_address(self, address: str) -> Project:
        """The project at `address`: the name its pages' URLs take
        (`addressed`), or a link of the stage's to it or to any thing of it,
        whose folder names it, the path after it read for nothing (F185.5).

        Raises:
            RecordNotFoundException: no project is at the address.
        """
        link = (
            read(address, self.base_url) if on_stage(address, self.base_url) else None
        )
        project = self.db.scalars(
            select(Project).where(addressed(address if link is None else link.folder))
        ).one_or_none()
        if project is None:
            raise RecordNotFoundException("Project", address)
        return project

    def one(self, project: Project, reading: Reading) -> OneProject:
        """`project` by itself, Pilot's items as `reading` reads them: the same
        whoever asks."""
        (listed,) = self._as_listed([project], reading)
        return OneProject(
            project=project,
            progress=listed.progress,
            status=listed.status,
            url=listed.url,
            finished_with=self._finished_with(project),
            members=self._members(project),
            open_items=self._open_items(project),
        )

    def _members(self, project: Project) -> tuple[User, ...]:
        return tuple(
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

    def _open_items(self, project: Project) -> int:
        runs = (
            select(AgentSession.id)
            .where(AgentSession.id == Item.id, AgentSession.state_code.in_(STOPPABLE))
            .correlate(Item)
            .exists()
        )
        counted = self.db.scalar(
            select(func.count())
            .select_from(Item)
            .where(
                Item.project_id == project.id,
                Item.done_at.is_(None),
                Item.kind_code != OPENING,
                ~runs,
            )
        )
        return counted or 0

    def head(self, auth: AuthContext, project_id: uuid.UUID) -> ProjectHead:
        """The project's head as the caller reads it, a finished project's
        settings as at its finish with it (`_finished_with`).

        Raises:
            RecordNotFoundException: no project has the id.
        """
        project = self.db.get(Project, project_id)
        if project is None:
            raise RecordNotFoundException("Project", str(project_id))
        one = self.one(project, Reading(self.db))
        creator = self.db.get_one(User, project.created_by_user_id)
        notes: dict[str | None, list[PlanNote]] = {}
        for note in self.db.scalars(
            select(PlanNote)
            .where(PlanNote.project_id == project.id, PlanNote.deleted_at.is_(None))
            .order_by(PlanNote.id)
        ):
            notes.setdefault(note.plan_task_id, []).append(note)
        work = self.db.execute(
            select(
                Item.id,
                Item.seq,
                Item.title,
                Environment.name.label("environment"),
                AgentSession.state_code,
                (AgentSession.kind_code == JOB_KIND).label("pilots_own"),
            )
            .join(AgentSession, AgentSession.id == Item.id)
            .outerjoin(Environment, Environment.id == AgentSession.environment_id)
            .where(
                Item.project_id == project.id,
                Item.done_at.is_(None),
                or_(AgentSession.state_code.in_(STOPPABLE), waiting_work()),
            )
            .order_by(Item.seq)
        ).all()
        running_ids = [row.id for row in work if row.state_code in STOPPABLE]
        may_take = self.db.scalar(
            select(func.count()).select_from(autopilot_may_take(project).subquery())
        )
        creation = self._creation(project)
        estimates = self.step_estimates.of(self.db, running_ids, datetime.now(UTC))
        lists = self._work_steps([row.id for row in work])
        entries = []
        for row in work:
            listed = lists.get(row.id, _NO_STEPS)
            entries.append(
                HeadWork(
                    id=row.id,
                    seq=row.seq,
                    title=row.title,
                    environment=row.environment,
                    state=row.state_code,
                    pilots_own=row.pilots_own,
                    in_progress=listed.in_progress,
                    steps_done=listed.done,
                    steps_total=listed.total,
                    estimate=estimates.get(row.id),
                )
            )
        return ProjectHead(
            project=project,
            finished_with=one.finished_with,
            status=one.status,
            member=project.id in self._memberships(auth, [project.id]),
            members=one.members,
            creator=creator if creator.kind_code is UserKind.PERSON else None,
            progress=one.progress,
            steps=tuple(
                PlanStep(task, tuple(notes.get(task.task_id, [])))
                for task in self._steps([project.id])
            ),
            notes=tuple(notes.get(None, [])),
            running_work=tuple(entry for entry in entries if entry.state in STOPPABLE),
            stopped_work=tuple(
                entry for entry in entries if entry.state not in STOPPABLE
            ),
            estimate=project_estimate(estimates.values()),
            open_items=one.open_items,
            autopilot_may_take=may_take or 0,
            create_refusal=creation if isinstance(creation, str) else None,
            url=one.url,
        )

    def _work_steps(self, work_ids: Sequence[uuid.UUID]) -> dict[uuid.UUID, _Steps]:
        """Each work item's list of steps: the labels of those in progress,
        in its list's order, and the count of those done and of all; a work
        item with none left out."""
        if not work_ids:
            return {}
        listed: dict[uuid.UUID, list[tuple[str, ProgressState]]] = {}
        for work_id, label, state in self.db.execute(
            select(ProgressStep.work_id, ProgressStep.label, ProgressStep.state_code)
            .where(ProgressStep.work_id.in_(work_ids))
            .order_by(ProgressStep.work_id, ProgressStep.position)
        ):
            listed.setdefault(work_id, []).append((label, state))
        return {
            work_id: _Steps(
                in_progress=tuple(
                    label for label, state in each if state is ProgressState.ACTIVE
                ),
                done=sum(state is ProgressState.DONE for _, state in each),
                total=len(each),
            )
            for work_id, each in listed.items()
        }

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
