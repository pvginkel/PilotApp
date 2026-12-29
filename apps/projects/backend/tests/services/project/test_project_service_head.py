"""A project's head, the settings a finished project ran with, its badge's estimate and the read a page makes each minute while a badge shows (F156.8)."""

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app.config import Settings
from app.exceptions import RecordNotFoundException
from app.models import (
    Environment,
    Item,
    PlanNote,
    PlanTask,
    ProgressStep,
    ProjectMember,
    User,
    Work,
)
from app.models.reference import (
    ProgressState,
    ProjectState,
    SessionState,
    TaskStatus,
    TransitionKind,
)
from app.schemas.projects import ProjectStatus
from app.schemas.timeline_work import LongerThanUsual
from app.services.container import ServiceContainer
from app.services.project_draft import ADOPTED_REFUSAL
from app.services.project_service import FinishedWith, HeadWork, PlanProgress
from tests.services.project.support import (
    ADA,
    NEWCOMER,
    _adopted,
    _ben,
    _confirmations,
    _make,
    _pilot,
    _run,
    _tasks,
)
from tests.support.estimates import listed, timed
from tests.support.people import put_person
from tests.support.statements import sent

pytestmark = pytest.mark.usefixtures("store")


@pytest.mark.usefixtures("person")
class TestHead:
    def test_the_projects_standing(self, container: ServiceContainer) -> None:
        made = _make(
            container,
            name="Recipe box",
            ticket="RB-12",
            repo="pvginkel/RecipeBox",
            autopilot=True,
        )

        head = container.project_service().head(ADA, made.id)

        assert head.project is made
        assert (
            made.name,
            made.ticket,
            made.repo,
            made.state_code,
            made.archived,
            made.autopilot,
        ) == (
            "Recipe box",
            "RB-12",
            "pvginkel/RecipeBox",
            ProjectState.OPEN,
            False,
            True,
        )

    def test_an_adopted_projects_head_is_read(
        self, container: ServiceContainer, person: User, service_user: User
    ) -> None:
        adopted = _adopted(container)

        head = container.project_service().head(ADA, adopted.id)

        assert (adopted.state_code, adopted.archived) == (ProjectState.ADOPTED, True)
        assert (head.status, head.member, head.members) == (None, False, ())
        assert head.creator is None
        assert (head.steps, head.running_work, head.open_items) == ((), (), 0)
        assert head.finished_with is None
        assert head.create_refusal == ADOPTED_REFUSAL
        assert head.url.endswith(f"/projects/draft-{adopted.number}")

    @pytest.mark.parametrize(
        ("spec", "status"),
        [
            ({"paused": True}, ProjectStatus.PAUSED),
            ({"tasks": _tasks("done")}, ProjectStatus.DONE),
            ({"state": "draft"}, None),
            ({"state": "finished"}, None),
        ],
    )
    def test_the_projects_status(
        self,
        container: ServiceContainer,
        spec: dict[str, Any],
        status: ProjectStatus | None,
    ) -> None:
        made = _make(container, name="Camp", **spec)

        assert container.project_service().head(ADA, made.id).status is status

    def test_a_running_work_item_is_the_heads_status(
        self,
        container: ServiceContainer,
        session: DbSession,
        environment: Environment,
    ) -> None:
        made = _make(container, name="Camp")
        _run(container, session, made, environment, SessionState.RUNNING)

        head = container.project_service().head(ADA, made.id)

        assert head.status is ProjectStatus.RUNNING

    def test_the_members_in_the_order_they_joined(
        self, container: ServiceContainer, session: DbSession
    ) -> None:
        ada = session.scalars(select(User).where(User.handle == "ada")).one()
        ben = _ben(container)
        cleo = put_person(container, "cleo", "Cleo Example")
        made = _make(container, name="Shared", members=["ben", "ada", "cleo"])
        memberships = {
            member.user_id: member
            for member in session.scalars(
                select(ProjectMember).where(ProjectMember.project_id == made.id)
            )
        }
        # Ben leaves and joins again, after the others: a new row.
        memberships[ben.id].left_at = made.created_at + timedelta(hours=1)
        session.add(
            ProjectMember(
                project_id=made.id,
                user_id=ben.id,
                joined_at=made.created_at + timedelta(hours=2),
            )
        )
        session.flush()

        head = container.project_service().head(ADA, made.id)

        assert [person.id for person in head.members] == [ada.id, cleo.id, ben.id]

    def test_a_member_who_left_is_not_shown(
        self, container: ServiceContainer, session: DbSession
    ) -> None:
        _ben(container)
        made = _make(container, name="Shared", members=["ada", "ben"])
        for member in session.scalars(
            select(ProjectMember).where(ProjectMember.project_id == made.id)
        ):
            member.left_at = made.created_at + timedelta(hours=1)
        session.flush()

        head = container.project_service().head(ADA, made.id)

        assert (head.members, head.member) == ((), False)

    def test_whether_the_caller_is_a_member(self, container: ServiceContainer) -> None:
        _ben(container)
        mine = _make(container, name="Mine", members=["ben", "ada"])
        theirs = _make(container, name="Theirs", members=["ben"])
        service = container.project_service()

        assert service.head(ADA, mine.id).member is True
        assert service.head(ADA, theirs.id).member is False
        assert service.head(NEWCOMER, mine.id).member is False

    def test_the_plus_names_the_person_who_pressed_it_its_creator(
        self, container: ServiceContainer, person: User
    ) -> None:
        service = container.project_service()
        draft = service.create(ADA)

        head = service.head(ADA, draft.id)

        assert head.creator is person
        assert head.members == (person,)

    def test_a_creator_who_left_is_still_named(
        self, container: ServiceContainer, session: DbSession, person: User
    ) -> None:
        ben = _ben(container)
        made = _make(container, name="Shared", members=["ada", "ben"])
        session.scalars(
            select(ProjectMember).where(
                ProjectMember.project_id == made.id,
                ProjectMember.user_id == person.id,
            )
        ).one().left_at = made.created_at + timedelta(hours=1)
        session.flush()

        head = container.project_service().head(ADA, made.id)

        assert (head.creator, head.members, head.member) == (person, (ben,), False)

    def test_a_calls_draft_names_no_creator_whoever_its_members_are(
        self,
        container: ServiceContainer,
        session: DbSession,
        person: User,
        service_user: User,
    ) -> None:
        service = container.project_service()
        draft = service.create_by_call(service_user, None, "ada")
        ben = _ben(container)
        session.add(
            ProjectMember(
                project_id=draft.id,
                user_id=ben.id,
                joined_at=draft.created_at + timedelta(hours=1),
            )
        )
        session.flush()

        head = service.head(ADA, draft.id)

        assert draft.created_by_user_id == service_user.id
        assert (head.creator, head.members) == (None, (person, ben))

    def test_the_steps_in_order_with_their_open_notes(
        self, container: ServiceContainer, session: DbSession
    ) -> None:
        made = _make(
            container,
            name="Planned",
            tasks=[
                {"id": "scope", "title": "Agree the scope", "status": "done"},
                {
                    "id": "build",
                    "title": "Build it",
                    "status": "in_progress",
                    "notes": [
                        {"id": "n1", "summary": "First", "content": "One"},
                        {"id": "n2", "summary": "Second", "content": "Two"},
                        {"id": "n3", "summary": "Struck", "content": "Three"},
                    ],
                },
                {"id": "spike", "title": "Try a spike", "status": "pending"},
                {"id": "ship", "title": "Ship it", "status": "pending"},
            ],
        )
        spike = session.get_one(PlanTask, (made.id, "spike"))
        spike.position, spike.removed_at = None, made.created_at
        session.scalars(
            select(PlanNote).where(
                PlanNote.project_id == made.id, PlanNote.note_id == "n3"
            )
        ).one().deleted_at = made.created_at
        session.flush()

        head = container.project_service().head(ADA, made.id)

        assert [
            (
                step.task.task_id,
                step.task.status_code,
                [(note.note_id, note.summary, note.content) for note in step.notes],
            )
            for step in head.steps
        ] == [
            ("scope", TaskStatus.DONE, []),
            (
                "build",
                TaskStatus.IN_PROGRESS,
                [("n1", "First", "One"), ("n2", "Second", "Two")],
            ),
            ("ship", TaskStatus.PENDING, []),
        ]
        assert head.progress == PlanProgress(done=1, total=3, in_progress=("Build it",))

    def test_the_plans_own_open_notes(
        self, container: ServiceContainer, session: DbSession
    ) -> None:
        made = _make(
            container,
            name="Planned",
            tasks=_tasks("pending"),
            notes=[
                {"id": "print", "summary": "Print view", "content": "No task yet."},
                {"id": "gone", "summary": "Struck", "content": "Gone."},
            ],
        )
        session.scalars(
            select(PlanNote).where(
                PlanNote.project_id == made.id, PlanNote.note_id == "gone"
            )
        ).one().deleted_at = made.created_at
        session.flush()

        head = container.project_service().head(ADA, made.id)

        assert [(note.note_id, note.summary, note.content) for note in head.notes] == [
            ("print", "Print view", "No task yet.")
        ]
        assert head.steps[0].notes == ()

    def test_the_open_items_leave_out_the_opening_and_the_done(
        self, container: ServiceContainer, session: DbSession, environment: Environment
    ) -> None:
        made = _make(
            container, name="Busy", open_items=3, environment_id=environment.id
        )
        ada = session.scalars(select(User).where(User.handle == "ada")).one()
        container.document_service().bear_opening(made, "Busy", ada, "# Busy\n")
        first = session.scalars(
            select(Item).where(Item.project_id == made.id, Item.title == "Notice 1")
        ).one()
        container.record_service().read(first, ada)

        head = container.project_service().head(ADA, made.id)

        assert head.open_items == 2

    def test_the_open_confirmations_the_switch_would_answer_are_counted(
        self, container: ServiceContainer, session: DbSession, environment: Environment
    ) -> None:
        made = _make(container, name="Camp")
        run = _run(container, session, made, environment, SessionState.RUNNING)
        _, rider, _ = _confirmations(
            container, session, run, "auto-pilot-off", "rider", "standing-grant"
        )
        _confirmations(container, session, run, "irreversible")
        service = container.project_service()
        assert service.head(ADA, made.id).autopilot_may_take == 2

        ada = session.scalars(select(User).where(User.handle == "ada")).one()
        container.record_service().answer(rider, "C1", ada, "No")

        assert service.head(ADA, made.id).autopilot_may_take == 1

    def test_the_running_work_is_named_and_the_other_open_items_counted(
        self, container: ServiceContainer, session: DbSession, environment: Environment
    ) -> None:
        """The Finish dialog's lines (F5.1): the sessions that stop, by their
        work items' titles, and the items that close unanswered without them."""
        made = _make(
            container, name="Busy", open_items=2, environment_id=environment.id
        )
        running = [
            _run(container, session, made, environment, state)
            for state in (
                SessionState.RUNNING,
                SessionState.STARTING,
                SessionState.HELD,
            )
        ]
        _run(container, session, made, environment, SessionState.STOPPED)
        _run(container, session, made, environment, SessionState.RUNNING, "chat")

        head = container.project_service().head(ADA, made.id)

        assert head.running_work == tuple(
            HeadWork(
                id=run.id,
                seq=session.get_one(Item, run.id).seq,
                title="Build the camp",
                environment=environment.name,
                state=run.state_code,
                pilots_own=False,
                in_progress=(),
                steps_done=0,
                steps_total=0,
                estimate=None,
            )
            for run in running
        )
        assert [work.seq for work in head.running_work] == sorted(
            work.seq for work in head.running_work
        )
        # The stopped work item waits on you, and closes unanswered.
        assert head.open_items == 3

    def test_a_draft_has_no_plan_and_no_items(
        self, container: ServiceContainer
    ) -> None:
        draft = _make(container, state="draft")

        head = container.project_service().head(ADA, draft.id)

        assert (draft.name, head.steps, head.notes, head.open_items) == (
            None,
            (),
            (),
            0,
        )
        assert head.progress == PlanProgress(done=0, total=0, in_progress=())

    def test_a_work_item_whose_session_has_no_environment_names_none(
        self, container: ServiceContainer, session: DbSession, environment: Environment
    ) -> None:
        made = _make(container, name="Busy", environment_id=environment.id)
        held = _run(container, session, made, environment, SessionState.HELD)
        held.environment_id = None
        session.flush()

        [work] = container.project_service().head(ADA, made.id).running_work

        assert (work.id, work.environment) == (held.id, None)

    def test_the_url_is_the_projects_page_at_its_address(
        self, container: ServiceContainer, test_settings: Settings
    ) -> None:
        draft = _make(container, state="draft")
        camp = _make(container, name="Camp")
        service = container.project_service()

        assert service.head(ADA, draft.id).url == (
            f"{test_settings.baseurl}/projects/draft-{draft.number}"
        )
        assert service.head(ADA, camp.id).url == (
            f"{test_settings.baseurl}/projects/{camp.slug}"
        )

    def test_an_unknown_project_is_not_found(self, container: ServiceContainer) -> None:
        unknown = uuid.uuid4()

        with pytest.raises(RecordNotFoundException) as raised:
            container.project_service().head(ADA, unknown)

        assert raised.value.message == f"Project {unknown} was not found"


@pytest.mark.usefixtures("person")
class TestHeadFinishedWith:
    """The settings a finished project ran with, as at its latest finish,
    read from its transitions: its Finish switched auto pilot off, and a
    person's the unattended flag (F150.7; DB 171, 340)."""

    @pytest.mark.parametrize("state", ["draft", "open"])
    def test_a_project_not_finished_has_none(
        self, container: ServiceContainer, state: str
    ) -> None:
        made = _make(
            container, name="Camp", state=state, autopilot=True, unattended=True
        )

        assert container.project_service().head(ADA, made.id).finished_with is None

    @pytest.mark.parametrize("autopilot", [True, False], ids=["on", "off"])
    def test_auto_pilot_reads_as_at_the_finish(
        self, container: ServiceContainer, autopilot: bool
    ) -> None:
        made = _make(container, name="Camp", autopilot=autopilot)
        service = container.project_service()

        service.transition(ADA, made.id, TransitionKind.FINISHED)

        assert made.autopilot is False
        assert service.head(ADA, made.id).finished_with == FinishedWith(
            autopilot=autopilot, unattended=False
        )

    def test_a_persons_finish_of_an_unattended_project_reads_it_unattended(
        self, container: ServiceContainer
    ) -> None:
        made = _make(container, name="Camp", unattended=True)
        service = container.project_service()

        service.transition(ADA, made.id, TransitionKind.FINISHED)

        assert made.unattended is False
        assert service.head(ADA, made.id).finished_with == FinishedWith(
            autopilot=False, unattended=True
        )

    @pytest.mark.parametrize("taken_over", [False, True], ids=["kept", "taken-over"])
    def test_pilots_finish_of_an_unattended_project_reads_it_unattended(
        self, container: ServiceContainer, session: DbSession, taken_over: bool
    ) -> None:
        """A take-over from the menu after the finish leaves it so."""
        made = _make(container, name="Camp", unattended=True, autopilot=True)
        service = container.project_service()
        service.transition_as(_pilot(session), made.id, TransitionKind.FINISHED)

        if taken_over:
            service.transition(ADA, made.id, TransitionKind.UNATTENDED_OFF)

        assert made.unattended is not taken_over
        assert service.head(ADA, made.id).finished_with == FinishedWith(
            autopilot=True, unattended=True
        )

    def test_the_latest_finish_is_read(
        self, container: ServiceContainer, session: DbSession
    ) -> None:
        """Reopened and finished again, what the reopen switched off is not
        read as at the second finish."""
        made = _make(container, name="Camp", unattended=True, autopilot=True)
        service = container.project_service()
        service.transition_as(_pilot(session), made.id, TransitionKind.FINISHED)
        first = service.head(ADA, made.id).finished_with

        service.transition(ADA, made.id, TransitionKind.REOPENED)
        service.transition(ADA, made.id, TransitionKind.FINISHED)

        assert (first, service.head(ADA, made.id).finished_with) == (
            FinishedWith(autopilot=True, unattended=True),
            FinishedWith(autopilot=False, unattended=False),
        )

    def test_auto_pilot_turned_on_after_a_reopen_is_read_at_the_latest_finish(
        self, container: ServiceContainer
    ) -> None:
        made = _make(container, name="Camp")
        service = container.project_service()
        service.transition(ADA, made.id, TransitionKind.FINISHED)
        service.transition(ADA, made.id, TransitionKind.REOPENED)
        service.transition(ADA, made.id, TransitionKind.AUTOPILOT_ON)

        service.transition(ADA, made.id, TransitionKind.FINISHED)

        assert service.head(ADA, made.id).finished_with == FinishedWith(
            autopilot=True, unattended=False
        )

    def test_finish_and_archive_reads_as_at_its_finish(
        self, container: ServiceContainer, session: DbSession, person: User
    ) -> None:
        made = _make(container, name="Camp", unattended=True, autopilot=True)
        service = container.project_service()

        service.finish_and_archive(_pilot(session), person, made.id)

        assert (made.state_code, made.archived, made.autopilot) == (
            ProjectState.FINISHED,
            True,
            False,
        )
        assert service.head(ADA, made.id).finished_with == FinishedWith(
            autopilot=True, unattended=True
        )


@pytest.mark.usefixtures("person")
class TestHeadEstimate:
    """The head's badge (F156.8): of its running work items', the one with
    the most time left, one longer than usual before any."""

    def test_it_is_the_running_work_item_with_the_most_time_left(
        self,
        container: ServiceContainer,
        session: DbSession,
        environment: Environment,
    ) -> None:
        made = _make(container, name="Camp")
        short = _run(container, session, made, environment, SessionState.RUNNING)
        long = _run(container, session, made, environment, SessionState.RUNNING)
        held = _run(container, session, made, environment, SessionState.HELD)
        timed(session, short.id, "code-writer", 20)
        listed(session, short.id, "code-writer", pending=1)
        listed(session, long.id, "code-writer", pending=3)
        listed(session, held.id, "code-writer", pending=5)

        head = container.project_service().head(ADA, made.id)

        assert [work.id for work in head.running_work] == [short.id, long.id, held.id]
        assert head.estimate is not None
        assert (head.estimate.work_id, head.estimate.minutes) == (long.id, 60)
        assert head.estimate.longer_than_usual is None

    def test_one_longer_than_usual_stands_before_any_time_left(
        self,
        container: ServiceContainer,
        session: DbSession,
        environment: Environment,
    ) -> None:
        made = _make(container, name="Camp")
        outrun = _run(container, session, made, environment, SessionState.RUNNING)
        long = _run(container, session, made, environment, SessionState.RUNNING)
        timed(session, long.id, "code-writer", 20)
        listed(session, outrun.id, "code-writer", running=30)
        listed(session, long.id, "code-writer", pending=3)

        head = container.project_service().head(ADA, made.id)

        assert head.estimate is not None
        assert (
            head.estimate.work_id,
            head.estimate.minutes,
            head.estimate.longer_than_usual,
        ) == (outrun.id, None, LongerThanUsual.OUTRUN)

    def test_each_running_work_item_carries_its_badge_and_its_steps_in_progress(
        self,
        container: ServiceContainer,
        session: DbSession,
        environment: Environment,
    ) -> None:
        """F150.7: what `get_project` hands back of each, the head's badge one
        of them, and no estimate where its badge shows nothing."""
        made = _make(container, name="Camp")
        ahead = _run(container, session, made, environment, SessionState.RUNNING)
        outrun = _run(container, session, made, environment, SessionState.RUNNING)
        held = _run(container, session, made, environment, SessionState.HELD)
        timed(session, ahead.id, "code-writer", 20)
        listed(session, ahead.id, "code-writer", pending=1)
        listed(session, outrun.id, "code-writer", running=30)
        listed(session, held.id, "code-writer", running=5)
        session.add(
            ProgressStep(
                work_id=held.id,
                code="second",
                label="A second step that runs",
                position=2,
                state_code=ProgressState.ACTIVE,
                started_at=datetime.now(UTC),
            )
        )
        session.flush()

        head = container.project_service().head(ADA, made.id)

        assert [(work.id, work.in_progress) for work in head.running_work] == [
            (ahead.id, ()),
            (outrun.id, ("The step that runs",)),
            (held.id, ("The step that runs", "A second step that runs")),
        ]
        first, second, third = (work.estimate for work in head.running_work)
        assert first is not None
        assert (first.minutes, first.longer_than_usual, first.kind) == (20, None, None)
        assert second is head.estimate
        assert third is None

    def test_a_head_none_of_whose_running_work_shows_a_badge_has_none(
        self,
        container: ServiceContainer,
        session: DbSession,
        environment: Environment,
    ) -> None:
        made = _make(container, name="Camp")
        run = _run(container, session, made, environment, SessionState.RUNNING)
        listed(session, run.id, "code-writer", pending=1)

        assert container.project_service().head(ADA, made.id).estimate is None

    def test_a_head_with_no_running_work_reads_no_estimate(
        self, container: ServiceContainer, session: DbSession
    ) -> None:
        made = _make(container, name="Camp")

        with sent(session) as each:
            head = container.project_service().head(ADA, made.id)

        assert head.estimate is None
        assert [text for text in each.texts if "progress_steps" in text] == []


@pytest.mark.usefixtures("person")
class TestEstimates:
    """The read a page makes each minute while a badge shows (F156.8)."""

    def test_the_projects_running_work_items_in_timeline_order_and_its_heads(
        self,
        container: ServiceContainer,
        session: DbSession,
        environment: Environment,
    ) -> None:
        made = _make(container, name="Camp")
        other = _make(container, name="Soup club")
        first = _run(container, session, made, environment, SessionState.RUNNING)
        second = _run(container, session, made, environment, SessionState.RUNNING)
        bare = _run(container, session, made, environment, SessionState.RUNNING)
        held = _run(container, session, made, environment, SessionState.HELD)
        done = _run(container, session, made, environment, SessionState.RUNNING)
        elsewhere = _run(container, session, other, environment, SessionState.RUNNING)
        timed(session, first.id, "code-writer", 20)
        listed(session, first.id, "code-writer", pending=1)
        listed(session, second.id, "code-writer", running=5, pending=1)
        listed(session, bare.id, "plan-writer", pending=1)
        listed(session, held.id, "code-writer", pending=4)
        listed(session, done.id, "code-writer", pending=5)
        listed(session, elsewhere.id, "code-writer", pending=6)
        item = session.get_one(Item, done.id)
        item.done_at, item.done_cause_code = datetime.now(UTC), "turn_ended"
        session.flush()

        estimates = container.project_service().estimates(made.id)

        assert [
            (estimate.work_id, estimate.minutes, estimate.kind)
            for estimate in estimates.work_items
        ] == [(first.id, 20, None), (second.id, 35, "code-writer")]
        assert estimates.project is estimates.work_items[1]
        head = container.project_service().head(ADA, made.id).estimate
        assert head is not None
        assert (head.work_id, head.minutes) == (second.id, 35)

    def test_a_project_with_no_running_work_has_none(
        self, container: ServiceContainer
    ) -> None:
        made = _make(container, name="Camp")

        estimates = container.project_service().estimates(made.id)

        assert (estimates.project, estimates.work_items) == (None, ())

    def test_it_reads_the_running_work_and_the_estimate_alone(
        self,
        container: ServiceContainer,
        session: DbSession,
        environment: Environment,
    ) -> None:
        """The project, its running work items and the estimate's one
        statement, whatever stands on its timeline, on its work item's list
        and in its kind's history."""
        made = _make(
            container, name="Camp", open_items=3, environment_id=environment.id
        )
        run = _run(container, session, made, environment, SessionState.RUNNING)
        session.get_one(Work, run.id).repo = "example/Camp"
        timed(session, run.id, "code-writer", 20, count=300)
        listed(session, run.id, "code-writer", running=5, pending=99)
        session.expire_all()

        with sent(session) as each:
            estimates = container.project_service().estimates(made.id)

        assert len(estimates.work_items) == 1
        assert len(each.texts) == 3

    def test_an_unknown_project_is_not_found(self, container: ServiceContainer) -> None:
        with pytest.raises(RecordNotFoundException):
            container.project_service().estimates(uuid.uuid4())
