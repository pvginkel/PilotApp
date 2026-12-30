"""The projects as the signed-in person reads them, the project list's tabs, a project's status among them (F1, F2, F3, F141.1; DB 227, 228), and the project an address names."""

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app import models
from app.config import Settings
from app.engine.permalinks import project_link
from app.exceptions import RecordNotFoundException
from app.models import (
    Environment,
    Item,
    PlanTask,
    Project,
    ProjectMember,
    ProjectTransition,
    User,
)
from app.models.reference import ProjectState, SessionState, TaskStatus, TransitionKind
from app.schemas.projects import ProjectStatus
from app.services.container import ServiceContainer
from app.services.project_service import (
    Activity,
    PlanProgress,
    plan_progress,
    project_status,
)
from app.services.timeline_status import Badge
from app.services.working_on_reading import Reading
from tests.services.project.support import (
    ADA,
    NEWCOMER,
    _adopted,
    _ben,
    _chat,
    _create,
    _drafted,
    _make,
    _run,
    _tasks,
)
from tests.support.chats import open_conversation

pytestmark = pytest.mark.usefixtures("store")


def _task(task_id: str, status: TaskStatus) -> PlanTask:
    return PlanTask(task_id=task_id, title=task_id.capitalize(), status_code=status)


def _wait(
    container: ServiceContainer,
    session: DbSession,
    project: Project,
    run: models.Session,
) -> Item:
    wait = Item(
        project_id=project.id,
        seq=container.document_service().next_seq(project),
        kind_code="timed_wait",
        title="The site opens",
        created_by_session_id=run.id,
    )
    session.add(wait)
    session.flush()
    return wait


QUIET = Activity(running=False, work_running=False, waiting=False, wait_open=False)


class TestProjectStatus:
    """The order assertion 228 reads the status in (F141.1)."""

    @pytest.mark.parametrize(
        ("standing", "activity", "progress", "status"),
        [
            ({"state_code": ProjectState.DRAFT}, QUIET, (0, 0), None),
            (
                {"state_code": ProjectState.FINISHED},
                Activity(running=True, work_running=True, waiting=True, wait_open=True),
                (2, 2),
                None,
            ),
            ({"paused": True}, QUIET, (2, 2), ProjectStatus.PAUSED),
            (
                {"paused": True},
                Activity(
                    running=True, work_running=False, waiting=True, wait_open=True
                ),
                (0, 1),
                ProjectStatus.PAUSING,
            ),
            (
                {},
                Activity(running=True, work_running=True, waiting=True, wait_open=True),
                (2, 2),
                ProjectStatus.RUNNING,
            ),
            (
                {},
                Activity(
                    running=False, work_running=False, waiting=True, wait_open=True
                ),
                (2, 2),
                ProjectStatus.WAITING_ON_YOU,
            ),
            (
                {},
                Activity(
                    running=False, work_running=False, waiting=False, wait_open=True
                ),
                (2, 2),
                ProjectStatus.WAITING_ON_EVENT,
            ),
            ({}, QUIET, (2, 2), ProjectStatus.DONE),
            ({}, QUIET, (1, 2), ProjectStatus.IDLE),
            ({}, QUIET, (0, 0), ProjectStatus.IDLE),
            (
                {},
                Activity(
                    running=True, work_running=False, waiting=False, wait_open=False
                ),
                (1, 2),
                ProjectStatus.IDLE,
            ),
        ],
        ids=[
            "draft",
            "finished",
            "paused",
            "pausing",
            "running",
            "waiting-on-you",
            "waiting-on-an-event",
            "done",
            "idle",
            "no-plan-is-not-done",
            "a-chat-running-is-not-work-running",
        ],
    )
    def test_the_first_that_holds(
        self,
        standing: dict[str, Any],
        activity: Activity,
        progress: tuple[int, int],
        status: ProjectStatus | None,
    ) -> None:
        project = Project(
            state_code=standing.get("state_code", ProjectState.OPEN),
            paused=standing.get("paused", False),
        )
        done, total = progress

        assert (
            project_status(project, activity, PlanProgress(done, total, ())) is status
        )


class TestPlanProgress:
    def test_counts_the_steps_done_and_names_those_in_progress_in_order(
        self,
    ) -> None:
        steps = [
            _task("scope", TaskStatus.DONE),
            _task("build", TaskStatus.IN_PROGRESS),
            _task("import", TaskStatus.PENDING),
            _task("test", TaskStatus.IN_PROGRESS),
        ]

        assert plan_progress(steps) == PlanProgress(
            done=1, total=4, in_progress=("Build", "Test")
        )

    def test_no_steps_is_no_progress(self) -> None:
        assert plan_progress([]) == PlanProgress(done=0, total=0, in_progress=())


@pytest.mark.usefixtures("person")
class TestListed:
    @pytest.mark.parametrize("archived", [False, True])
    def test_what_every_viewers_tabs_have_and_the_address_of_its_page(
        self,
        container: ServiceContainer,
        session: DbSession,
        environment: Environment,
        archived: bool,
    ) -> None:
        for state in ("draft", "finished"):
            _make(container, name=state, state=state, archived=archived)
        _make(container, tasks=_tasks("done", "pending"), archived=archived)
        running = _make(container, archived=archived)
        _run(container, session, running, environment, SessionState.RUNNING)
        _make(container, archived=not archived)

        listed = container.project_service().listed(archived)

        tabs = container.project_service().tabs(ADA, archived)
        assert [(each.project, each.status, each.progress) for each in listed] == [
            (tab.project, tab.status, tab.progress) for tab in tabs
        ]
        assert len({each.status for each in listed}) == 3
        assert [each.url for each in listed] == [
            project_link("http://localhost:3500", tab.project) for tab in tabs
        ]


@pytest.mark.usefixtures("person", "store")
class TestOne:
    def test_what_every_viewer_has_of_it_is_what_its_head_says(
        self,
        container: ServiceContainer,
        session: DbSession,
        environment: models.Environment,
    ) -> None:
        _ben(container)
        made = _make(
            container,
            name="Camp",
            members=["ben", "ada"],
            autopilot=True,
            tasks=_tasks("done", "in_progress"),
            open_items=2,
            environment_id=environment.id,
        )
        for state in SessionState:
            _run(container, session, made, environment, state)
        service = container.project_service()

        one = service.one(made, Reading(session))

        head = service.head(ADA, made.id)
        assert (one.project, one.finished_with, one.status, one.members) == (
            made,
            head.finished_with,
            head.status,
            head.members,
        )
        assert (one.progress, one.open_items, one.url) == (
            head.progress,
            head.open_items,
            head.url,
        )
        assert [member.handle for member in one.members] == ["ben", "ada"]
        # The notices, and the work that is idle, stopped, ended and failed.
        assert one.open_items == 2 + 4
        assert (one.autopilot, one.unattended) == (True, False)

    def test_a_finished_ones_switches_are_those_at_its_finish(
        self, container: ServiceContainer, session: DbSession
    ) -> None:
        made = _make(container, name="Camp", autopilot=True, unattended=True)
        service = container.project_service()
        service.transition(ADA, made.id, TransitionKind.FINISHED)
        assert (made.autopilot, made.unattended) == (False, False)

        one = service.one(made, Reading(session))

        assert (one.autopilot, one.unattended) == (True, True)


class TestLink:
    def test_it_is_that_of_its_page(
        self, container: ServiceContainer, project: Project
    ) -> None:
        assert container.project_service().link(project) == (
            f"http://localhost:3500/projects/draft-{project.number}"
        )


@pytest.mark.usefixtures("person")
class TestTabs:
    def test_every_unarchived_project_in_the_order_made(
        self, container: ServiceContainer
    ) -> None:
        first = _make(container, name="First", ticket="AB-1")
        draft = _make(container, name="Second", state="draft")
        finished = _make(container, name="Third", state="finished")
        _make(container, name="Gone", archived=True)

        tabs = container.project_service().tabs(ADA, archived=False)

        assert [
            (
                tab.project.id,
                tab.project.name,
                tab.project.ticket,
                tab.project.state_code,
            )
            for tab in tabs
        ] == [
            (first.id, "First", "AB-1", ProjectState.OPEN),
            (draft.id, "Second", None, ProjectState.DRAFT),
            (finished.id, "Third", None, ProjectState.FINISHED),
        ]

    def test_the_archived_projects_are_a_list_of_their_own(
        self, container: ServiceContainer
    ) -> None:
        _make(container, name="Kept")
        draft = _make(container, name="Old draft", state="draft", archived=True)
        done = _make(container, name="Old work", state="finished", archived=True)

        tabs = container.project_service().tabs(ADA, archived=True)

        assert [tab.project.id for tab in tabs] == [draft.id, done.id]
        assert tabs[1].finished_at is not None

    def test_an_adopted_project_is_listed_with_the_archived_ones(
        self, container: ServiceContainer, service_user: User
    ) -> None:
        """F128.2."""
        _make(container, name="Kept")
        adopted = _adopted(container)

        (tab,) = container.project_service().tabs(ADA, archived=True)

        assert (tab.project.id, tab.project.state_code, tab.project.name) == (
            adopted.id,
            ProjectState.ADOPTED,
            "The first menus",
        )
        assert (tab.status, tab.member, tab.finished_at) == (None, False, None)
        assert tab.badge == Badge(0, False, 0)
        assert [
            listed.project.name
            for listed in container.project_service().tabs(ADA, archived=False)
        ] == ["Kept"]

    def test_a_tab_says_whether_the_caller_is_a_member(
        self, container: ServiceContainer, session: DbSession
    ) -> None:
        _ben(container)
        theirs = _make(container, name="Theirs", members=["ben"])
        shared = _make(container, name="Shared", members=["ben", "ada"])
        left = _make(container, name="Left", members=["ada", "ben"])
        ada = session.scalars(select(User).where(User.handle == "ada")).one()
        session.scalars(
            select(ProjectMember).where(
                ProjectMember.project_id == left.id, ProjectMember.user_id == ada.id
            )
        ).one().left_at = left.created_at + timedelta(hours=1)
        session.flush()

        tabs = container.project_service().tabs(ADA, archived=False)

        assert {tab.project.id: tab.member for tab in tabs} == {
            theirs.id: False,
            shared.id: True,
            left.id: False,
        }

    def test_before_the_handle_no_project_is_the_callers(
        self, container: ServiceContainer
    ) -> None:
        _make(container, name="Mine")

        tabs = container.project_service().tabs(NEWCOMER, archived=False)

        assert [tab.member for tab in tabs] == [False]

    def test_a_finished_project_has_the_date_of_its_latest_finish(
        self, container: ServiceContainer, session: DbSession
    ) -> None:
        finished = _make(container, name="Twice", state="finished")
        later = finished.created_at + timedelta(days=2)
        ada = session.scalars(select(User).where(User.handle == "ada")).one()
        session.add_all(
            ProjectTransition(
                project_id=finished.id, kind_code=kind, at=at, by_user_id=ada.id
            )
            for kind, at in (
                (TransitionKind.REOPENED, later - timedelta(days=1)),
                (TransitionKind.FINISHED, later),
            )
        )
        session.flush()

        (tab,) = container.project_service().tabs(ADA, archived=False)

        assert tab.finished_at == later

    def test_a_reopened_project_has_no_finished_date(
        self, container: ServiceContainer, session: DbSession
    ) -> None:
        reopened = _make(container, name="Again", state="finished")
        ada = session.scalars(select(User).where(User.handle == "ada")).one()
        session.add(
            ProjectTransition(
                project_id=reopened.id,
                kind_code=TransitionKind.REOPENED,
                at=reopened.created_at + timedelta(days=1),
                by_user_id=ada.id,
            )
        )
        reopened.state_code = ProjectState.OPEN
        session.flush()

        (tab,) = container.project_service().tabs(ADA, archived=False)

        assert tab.finished_at is None

    def test_a_tab_has_its_plans_progress_removed_steps_left_out(
        self, container: ServiceContainer, session: DbSession
    ) -> None:
        planned = _make(
            container,
            name="Planned",
            tasks=_tasks("done", "in_progress", "pending", "in_progress", "done"),
        )
        removed = session.get_one(PlanTask, (planned.id, "t5"))
        removed.position, removed.removed_at = None, planned.created_at
        unplanned = _make(container, name="Unplanned")
        session.flush()

        tabs = container.project_service().tabs(ADA, archived=False)

        assert {tab.project.id: tab.progress for tab in tabs} == {
            planned.id: PlanProgress(done=1, total=4, in_progress=("Step 2", "Step 4")),
            unplanned.id: PlanProgress(done=0, total=0, in_progress=()),
        }

    def test_a_tab_has_its_badge_for_the_caller(
        self,
        container: ServiceContainer,
        session: DbSession,
        environment: Environment,
    ) -> None:
        waiting = _make(container, name="Waiting")
        quiet = _make(container, name="Quiet")
        run = models.Session(
            project_id=waiting.id,
            environment_id=environment.id,
            kind_code="work",
            cwd="/work/Waiting",
            token_hash="2" * 64,
            state_code=SessionState.IDLE,
        )
        session.add(run)
        session.flush()
        container.document_service().bear_item(
            waiting, "question", "Where?", run, "---\nurgent: true\n---\n"
        )

        tabs = container.project_service().tabs(ADA, archived=False)

        assert {tab.project.id: tab.badge for tab in tabs} == {
            waiting.id: Badge(1, True, 0),
            quiet.id: Badge(0, False, 0),
        }

    def test_a_tab_has_the_projects_status_read_from_the_record(
        self,
        container: ServiceContainer,
        session: DbSession,
        environment: Environment,
    ) -> None:
        running = _make(container, name="Running", tasks=_tasks("done"))
        _run(container, session, running, environment, SessionState.RUNNING)
        stopped = _make(container, name="Stopped")
        _run(container, session, stopped, environment, SessionState.STOPPED)
        waiting = _make(container, name="Waiting")
        idle = _run(container, session, waiting, environment, SessionState.IDLE)
        _wait(container, session, waiting, idle)
        done = _make(container, name="Done", tasks=_tasks("done", "done"))
        quiet = _make(container, name="Quiet", tasks=_tasks("done", "pending"))
        pausing = _make(container, name="Pausing", paused=True)
        _run(container, session, pausing, environment, SessionState.RUNNING, "chat")
        paused = _make(container, name="Paused", paused=True)
        _run(container, session, paused, environment, SessionState.STOPPED)
        # A usage halt's hard stop's: its nudge owed, it waits on no one (DB
        # 225, 269).
        hard_stopped = _make(container, name="Hard stopped")
        _run(
            container, session, hard_stopped, environment, SessionState.STOPPED
        ).nudge_owed_at = datetime.now(UTC)
        session.flush()
        draft = _make(container, name="Draft", state="draft")
        finished = _make(container, name="Finished", state="finished")

        tabs = container.project_service().tabs(ADA, archived=False)

        assert {tab.project.id: tab.status for tab in tabs} == {
            running.id: ProjectStatus.RUNNING,
            stopped.id: ProjectStatus.WAITING_ON_YOU,
            waiting.id: ProjectStatus.WAITING_ON_EVENT,
            done.id: ProjectStatus.DONE,
            quiet.id: ProjectStatus.IDLE,
            pausing.id: ProjectStatus.PAUSING,
            paused.id: ProjectStatus.PAUSED,
            hard_stopped.id: ProjectStatus.IDLE,
            draft.id: None,
            finished.id: None,
        }

    def test_a_running_conversation_counts_as_a_running_chat_does(
        self,
        container: ServiceContainer,
        session: DbSession,
        environment: Environment,
    ) -> None:
        """A paused project is pausing while one runs, and no project is
        running for it (DB 228; F150.12)."""
        pausing = _make(container, name="Pausing", paused=True)
        open_conversation(session, pausing, environment, state=SessionState.RUNNING)
        paused = _make(container, name="Paused", paused=True)
        open_conversation(session, paused, environment, state=SessionState.IDLE)
        talking = _make(container, name="Talking")
        open_conversation(session, talking, environment, state=SessionState.RUNNING)
        chatting = _make(container, name="Chatting")
        _chat(container, session, chatting, environment, SessionState.RUNNING)
        service = container.project_service()

        tabs = service.tabs(ADA, archived=False)

        statuses = {
            pausing.id: ProjectStatus.PAUSING,
            paused.id: ProjectStatus.PAUSED,
            talking.id: ProjectStatus.IDLE,
            chatting.id: ProjectStatus.IDLE,
        }
        assert {tab.project.id: tab.status for tab in tabs} == statuses
        assert {
            project_id: service.head(ADA, project_id).status for project_id in statuses
        } == statuses

    def test_the_status_waits_on_a_member_whoever_reads_it(
        self,
        container: ServiceContainer,
        session: DbSession,
        environment: Environment,
    ) -> None:
        """F94.5's set, any member's (DB 225, 228): an item for nobody or for
        a member, where the badge counts the caller's own (F1.4)."""
        _ben(container)
        for_ben = _make(container, name="For Ben", members=["ada", "ben"])
        not_for_a_member = _make(container, name="For no member")
        nobodys = _make(container, name="Nobody's")
        for project in (for_ben, not_for_a_member):
            run = _run(container, session, project, environment, SessionState.IDLE)
            container.document_service().bear_item(
                project, "question", "Where?", run, "---\nfor: ben\n---\n"
            )
        run = _run(container, session, nobodys, environment, SessionState.IDLE)
        container.document_service().bear_item(nobodys, "question", "Where?", run)
        container.project_service().leave(ADA, nobodys.id)

        tabs = container.project_service().tabs(ADA, archived=False)

        assert {tab.project.id: (tab.status, tab.badge.count) for tab in tabs} == {
            for_ben.id: (ProjectStatus.WAITING_ON_YOU, 0),
            not_for_a_member.id: (ProjectStatus.IDLE, 0),
            nobodys.id: (ProjectStatus.IDLE, 1),
        }

    def test_an_archived_projects_tab_has_its_status(
        self, container: ServiceContainer
    ) -> None:
        paused = _make(container, name="Paused", paused=True, archived=True)
        draft = _make(container, name="Draft", state="draft", archived=True)

        tabs = container.project_service().tabs(ADA, archived=True)

        assert {tab.project.id: tab.status for tab in tabs} == {
            paused.id: ProjectStatus.PAUSED,
            draft.id: None,
        }

    def test_no_project_is_an_empty_list(self, container: ServiceContainer) -> None:
        assert container.project_service().tabs(ADA, archived=False) == []


@pytest.mark.usefixtures("person", "starts")
class TestAtAddress:
    """The project an address names (H3): its id, a draft's `draft-<number>`
    for good, or its slug."""

    def test_a_slug(self, container: ServiceContainer) -> None:
        recipes = _make(container, name="Recipe box")
        _make(container, name="Bike log")
        assert recipes.slug is not None

        assert container.project_service().at_address(recipes.slug) is recipes

    def test_a_drafts_name_before_and_after_create(
        self, container: ServiceContainer, session: DbSession, person: User
    ) -> None:
        draft = _drafted(container, session, person)
        name = f"draft-{draft.number}"
        assert container.project_service().at_address(name) is draft

        _create(container, draft.id)

        assert container.project_service().at_address(name) is draft
        assert container.project_service().at_address("camp-site") is draft

    @pytest.mark.parametrize("state", ["open", "draft"])
    def test_an_id(self, container: ServiceContainer, state: str) -> None:
        project = _make(container, name="Camp", state=state)

        assert container.project_service().at_address(str(project.id)) is project

    @pytest.mark.parametrize(
        "address",
        [
            pytest.param("recipe-box", id="slug"),
            pytest.param("draft-999999", id="draft"),
            pytest.param("draft-3000000000", id="draft-past-every-number"),
            pytest.param("draft-" + "9" * 5000, id="draft-past-int"),
            pytest.param("draft-07", id="draft-not-its-name"),
            pytest.param(str(uuid.UUID(int=7)), id="id"),
        ],
    )
    def test_an_address_no_project_is_at(
        self, container: ServiceContainer, address: str
    ) -> None:
        _make(container, name="Bike log")

        with pytest.raises(RecordNotFoundException) as raised:
            container.project_service().at_address(address)

        assert raised.value.message == f"Project {address} was not found"

    @pytest.mark.parametrize(
        "path",
        [
            pytest.param("", id="the-project"),
            pytest.param("/", id="the-project-with-a-slash"),
            pytest.param("/items/3-the-palette", id="an-item"),
            pytest.param("/items/99/blocks/D2", id="a-thing-it-has-not"),
            pytest.param("/plan/t5?at=1#top", id="a-query-and-a-fragment"),
        ],
    )
    def test_a_link_names_the_project_of_its_folder(
        self, container: ServiceContainer, test_settings: Settings, path: str
    ) -> None:
        """F185.5: the folder alone names it, the path after it read for
        nothing."""
        recipes = _make(container, name="Recipe box")
        _make(container, name="Bike log")
        link = f"{test_settings.baseurl}/projects/{recipes.slug}{path}"

        assert container.project_service().at_address(link) is recipes

    def test_a_links_draft_folder_names_its_project_after_create(
        self,
        container: ServiceContainer,
        session: DbSession,
        person: User,
        test_settings: Settings,
    ) -> None:
        draft = _drafted(container, session, person)
        link = f"{test_settings.baseurl}/projects/draft-{draft.number}/project"
        _create(container, draft.id)

        assert container.project_service().at_address(link) is draft

    @pytest.mark.parametrize(
        "link",
        [
            pytest.param(
                "https://pilot.example.com/projects/bike-log", id="another-stage"
            ),
            pytest.param("{base}/projects/recipe-box", id="no-project-of-the-folder"),
            pytest.param("{base}/projects/", id="no-folder"),
            pytest.param("{base}/settings", id="no-projects-page"),
        ],
    )
    def test_a_link_that_names_no_project_is_not_found(
        self, container: ServiceContainer, test_settings: Settings, link: str
    ) -> None:
        _make(container, name="Bike log")
        address = link.format(base=test_settings.baseurl)

        with pytest.raises(RecordNotFoundException) as raised:
            container.project_service().at_address(address)

        assert raised.value.message == f"Project {address} was not found"
