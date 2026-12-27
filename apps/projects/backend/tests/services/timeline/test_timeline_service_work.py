"""A project's timeline as a screen draws it: its finish, its work items' lines, the conversations that stand beside its items, and a wait as its card, its line and its button draw it (F27)."""

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select, update
from sqlalchemy.orm import Session as DbSession

from app import models
from app.models import (
    Block,
    ClarificationRun,
    Document,
    Environment,
    Item,
    Project,
    ProjectTransition,
    Turn,
    User,
    Wait,
    WaitFiring,
    Work,
    WriterQuestion,
)
from app.models.reference import (
    SessionState,
    TransitionKind,
    TurnCause,
    UserKind,
    WorkTrigger,
)
from app.services.container import ServiceContainer
from app.services.wait_service import ReportedTransition
from tests.services.timeline.support import (
    ADA,
    ADA_USER,
    ASKED,
    NOTICE,
    PILOT,
    REPLIED,
    _bear,
    _items,
    _job,
    _make,
    _pilot,
    _run,
    _stamp,
    _turn,
    _work,
)
from tests.support.chats import open_conversation


@pytest.mark.usefixtures("person")
class TestTimeline:
    def _questioned(
        self, container: ServiceContainer, db: DbSession, environment: Environment
    ) -> tuple[Project, Item, models.Session]:
        """A registered document whose writer a pass asked about Q3 and then
        Q1, Q2 left unasked."""
        project = _make(container)
        run = _run(db, project, environment)
        container.record_service().place_work(project, run, "Writing the refinement")
        documents = container.document_service()
        item = documents.register(project, run, "/work/Camp/docs/refinement.md").item
        documents.publish_read(
            db.get_one(Document, item.id),
            "```question id=Q1\n```\n\n```question id=Q2\n```\n\n"
            "```question id=Q3\n```\n",
            run.id,
        )
        job = models.Session(
            project_id=project.id,
            kind_code="job",
            cwd="/work/PilotProjects",
            token_hash="9" * 64,
            state_code=SessionState.IDLE,
        )
        db.add(job)
        db.flush()
        container.record_service().place_work(
            project,
            job,
            "Pre-ruling docs/2",
            trigger=WorkTrigger.WORKER_TURN_ENDED,
            trigger_item_id=run.id,
        )
        turn = Turn(
            session_id=job.id,
            seq=1,
            message="Pre-rule.",
            started_at=ASKED,
            cause_code=TurnCause.BRIEF,
        )
        db.add(turn)
        db.flush()
        for local_id, question, at in (
            ("Q3", "Which lake?", ASKED),
            ("Q1", "Which site?", datetime(2026, 9, 24, 14, 3, tzinfo=UTC)),
        ):
            db.add(
                WriterQuestion(
                    turn_id=turn.id,
                    block_id=db.scalars(
                        select(Block.id).where(
                            Block.document_id == item.id, Block.local_id == local_id
                        )
                    ).one(),
                    question=question,
                    asked_at=at,
                )
            )
        db.flush()
        return project, item, job

    def _replied(
        self,
        container: ServiceContainer,
        db: DbSession,
        project: Project,
        environment: Environment,
        job: models.Session,
        reply: str,
    ) -> None:
        clarifying = _run(db, project, environment)
        container.record_service().place_work(
            project, clarifying, "Clarify refinement.md"
        )
        db.add(
            ClarificationRun(
                id=clarifying.id, pass_id=job.id, reply=reply, replied_at=REPLIED
            )
        )
        db.flush()

    def test_a_finished_project_has_the_time_of_its_latest_finish(
        self, container: ServiceContainer
    ) -> None:
        project = _make(container, state="finished")

        timeline = container.timeline_service().timeline(project.id)

        assert timeline.finished_at is not None
        assert timeline.finished_at == project.created_at

    def test_a_project_finished_again_has_the_time_of_its_second_finish(
        self, container: ServiceContainer, session: DbSession, person: User
    ) -> None:
        project = _make(container)
        transition = container.project_service().transition
        transition(ADA, project.id, TransitionKind.FINISHED)
        transition(ADA, project.id, TransitionKind.REOPENED)
        transition(ADA, project.id, TransitionKind.FINISHED)
        first, second = session.scalars(
            select(ProjectTransition.at)
            .where(
                ProjectTransition.project_id == project.id,
                ProjectTransition.kind_code == TransitionKind.FINISHED,
            )
            .order_by(ProjectTransition.at)
        ).all()

        timeline = container.timeline_service().timeline(project.id)

        assert first < second
        assert timeline.finished_at == second

    def test_a_reopened_project_has_no_finish(
        self, container: ServiceContainer, person: User
    ) -> None:
        project = _make(container)
        transition = container.project_service().transition
        transition(ADA, project.id, TransitionKind.FINISHED)
        transition(ADA, project.id, TransitionKind.REOPENED)

        timeline = container.timeline_service().timeline(project.id)

        assert timeline.finished_at is None
        assert timeline.archive_question is None

    def test_a_finished_project_has_the_archive_question_of_its_latest_finish(
        self, container: ServiceContainer, person: User
    ) -> None:
        project = _make(container)
        transition = container.project_service().transition
        transition(ADA, project.id, TransitionKind.FINISHED)
        transition(ADA, project.id, TransitionKind.REOPENED)
        transition(ADA, project.id, TransitionKind.FINISHED)

        timeline = container.timeline_service().timeline(project.id)

        first, second = [
            item for item in timeline.items if item.kind == "archive_question"
        ]
        assert (first.done is None, second.done is None) == (False, True)
        assert timeline.archive_question == second.id

    def test_its_archive_question_answered_archive_or_kept_stays_its_finishs(
        self, container: ServiceContainer, person: User
    ) -> None:
        project = _make(container)
        transition = container.project_service().transition
        transition(ADA, project.id, TransitionKind.FINISHED)
        transition(ADA, project.id, TransitionKind.ARCHIVED)

        archived = container.timeline_service().timeline(project.id)
        transition(ADA, project.id, TransitionKind.BROUGHT_BACK)
        brought_back = container.timeline_service().timeline(project.id)

        [question] = [
            item for item in archived.items if item.kind == "archive_question"
        ]
        assert question.done is not None
        assert archived.archive_question == question.id
        assert brought_back.archive_question == question.id

    def test_a_finish_and_archive_has_none_an_earlier_finishs_question_not_its(
        self, container: ServiceContainer, session: DbSession, person: User
    ) -> None:
        project = _make(container)
        transition = container.project_service().transition
        transition(ADA, project.id, TransitionKind.FINISHED)
        transition(ADA, project.id, TransitionKind.REOPENED)
        pilot = session.scalars(
            select(User).where(User.kind_code == UserKind.AGENT)
        ).one()
        container.project_service().finish_and_archive(pilot, person, project.id)

        archived = container.timeline_service().timeline(project.id)
        transition(ADA, project.id, TransitionKind.BROUGHT_BACK)
        brought_back = container.timeline_service().timeline(project.id)

        assert archived.finished_at is not None
        [question] = [
            item for item in archived.items if item.kind == "archive_question"
        ]
        assert question.done is not None
        assert archived.archive_question is None
        assert brought_back.finished_at == archived.finished_at
        assert brought_back.archive_question is None

    def test_a_work_item_carries_its_session_as_its_line_and_head_show_it(
        self,
        container: ServiceContainer,
        session: DbSession,
        environment: Environment,
    ) -> None:
        project = _make(container)
        work = _work(session, project, environment, SessionState.RUNNING)
        run = session.get_one(models.Session, work.id)
        run.started_at = datetime(2026, 10, 24, 9, 0, tzinfo=UTC)
        run.current_line = {
            "state": "working",
            "since": "2026-10-24T09:01:00+00:00",
            "step": {"tool": "Read", "input": {"file_path": "/work/Camp/plan.json"}},
        }
        session.flush()

        _opening, item = container.timeline_service().timeline(project.id).items

        assert item.work is not None
        assert item.work.model_dump() == {
            "state": SessionState.RUNNING,
            "current_line": {
                "state": "working",
                "since": datetime(2026, 10, 24, 9, 1, tzinfo=UTC),
                "step": {
                    "tool": "Read",
                    "input": {"file_path": "/work/Camp/plan.json"},
                },
                "agent": None,
                "task": None,
                "text": None,
            },
            "environment": {"id": environment.id, "name": "Example-1"},
            "started_at": datetime(2026, 10, 24, 9, 0, tzinfo=UTC),
            "error": None,
            "autopilot": False,
            "pilots_own": False,
            "setup": False,
            "held_reason": None,
            "held_running": None,
            "note": None,
            "waiting_on_documents": False,
            "stopped_at": None,
            "stopped_by": None,
            "stopped_cause": None,
            "nudge_owed": False,
            "limit_wait": None,
            "retried": None,
            "progress": [],
            "debriefed": False,
            "estimate": None,
        }

    def test_a_job_is_pilots_own_work(
        self,
        container: ServiceContainer,
        session: DbSession,
        environment: Environment,
    ) -> None:
        """F26.3, F59.1: its line shows no environment chip and no Stop /
        Resume, though its session runs in the store."""
        project = _make(container)
        run = _run(session, project, environment, SessionState.RUNNING)
        run.kind_code = "job"
        session.flush()
        container.record_service().place_work(
            project, run, "Setting up the project", trigger=WorkTrigger.SETUP
        )
        _work(session, project, environment, SessionState.RUNNING)

        _opening, job, worker = container.timeline_service().timeline(project.id).items

        assert job.work is not None and worker.work is not None
        assert (job.work.pilots_own, worker.work.pilots_own) == (True, False)
        assert job.work.environment is not None

    def test_a_work_item_coming_up_has_the_servers_words_and_no_start_yet(
        self,
        container: ServiceContainer,
        session: DbSession,
        environment: Environment,
    ) -> None:
        project = _make(container)
        work = _work(session, project, environment, SessionState.STARTING)
        session.get_one(models.Session, work.id).current_line = {
            "state": "starting",
            "since": "2026-10-24T09:00:00+00:00",
            "text": "Starting Example-1…",
        }
        session.flush()

        _opening, item = container.timeline_service().timeline(project.id).items

        assert item.work is not None
        assert (item.work.state, item.work.started_at) == (SessionState.STARTING, None)
        assert item.work.current_line is not None
        assert item.work.current_line.model_dump() == {
            "state": "starting",
            "since": datetime(2026, 10, 24, 9, 0, tzinfo=UTC),
            "step": None,
            "agent": None,
            "task": None,
            "text": "Starting Example-1…",
        }

    def test_a_line_waiting_on_a_sub_agent_names_it(
        self,
        container: ServiceContainer,
        session: DbSession,
        environment: Environment,
    ) -> None:
        project = _make(container)
        work = _work(session, project, environment, SessionState.RUNNING)
        call = {"subagent_type": "Explore", "description": "Survey the tent makers"}
        session.get_one(models.Session, work.id).current_line = {
            "state": "waiting",
            "since": "2026-10-24T09:00:00+00:00",
            "step": {"tool": "Task", "input": call},
            "agent": {"type": "Explore", "description": "Survey the tent makers"},
        }
        session.flush()

        _opening, item = container.timeline_service().timeline(project.id).items

        assert item.work is not None and item.work.current_line is not None
        line = item.work.current_line
        assert line.state == "waiting"
        assert line.step is not None
        assert (line.step.tool, line.step.input) == ("Task", call)
        assert line.agent is not None
        assert (line.agent.type, line.agent.description) == (
            "Explore",
            "Survey the tent makers",
        )

    def test_a_line_waiting_on_a_background_task_names_it(
        self,
        container: ServiceContainer,
        session: DbSession,
        environment: Environment,
    ) -> None:
        project = _make(container)
        work = _work(session, project, environment, SessionState.RUNNING)
        task = {"type": "local_bash", "description": "Wait for the nightly import"}
        session.get_one(models.Session, work.id).current_line = {
            "state": "background",
            "since": "2026-10-24T09:00:00+00:00",
            "task": task,
            "tasks": [{"id": "t0example1", **task, "backgrounded": True}],
        }
        session.flush()

        _opening, item = container.timeline_service().timeline(project.id).items

        assert item.work is not None and item.work.current_line is not None
        assert item.work.current_line.model_dump() == {
            "state": "background",
            "since": datetime(2026, 10, 24, 9, 0, tzinfo=UTC),
            "step": None,
            "agent": None,
            "task": task,
            "text": None,
        }

    def test_a_work_item_between_turns_has_no_line(
        self,
        container: ServiceContainer,
        session: DbSession,
        environment: Environment,
    ) -> None:
        project = _make(container)
        _work(session, project, environment, SessionState.STOPPED)

        _opening, item = container.timeline_service().timeline(project.id).items

        assert item.work is not None
        assert (item.work.state, item.work.current_line) == (SessionState.STOPPED, None)

    def test_a_failed_start_has_the_sessions_error(
        self,
        container: ServiceContainer,
        session: DbSession,
        environment: Environment,
    ) -> None:
        project = _make(container)
        work = _work(session, project, environment, SessionState.FAILED)
        run = session.get_one(models.Session, work.id)
        run.error = "The environment limit is reached"
        _turn(session, run, 1)

        _opening, item = container.timeline_service().timeline(project.id).items

        assert item.work is not None
        assert item.work.error == "The environment limit is reached"

    def test_a_failed_turn_has_its_latest_turns_error(
        self,
        container: ServiceContainer,
        session: DbSession,
        environment: Environment,
    ) -> None:
        project = _make(container)
        work = _work(session, project, environment, SessionState.FAILED)
        run = session.get_one(models.Session, work.id)
        _turn(session, run, 1, "An earlier turn's error")
        _turn(session, run, 2, "The tests failed.")
        other = _work(session, project, environment, SessionState.FAILED)
        _turn(session, session.get_one(models.Session, other.id), 1, "Its own error")

        _opening, item, other_item = (
            container.timeline_service().timeline(project.id).items
        )

        assert item.work is not None and other_item.work is not None
        assert (item.work.error, other_item.work.error) == (
            "The tests failed.",
            "Its own error",
        )

    @pytest.mark.parametrize(
        "state", [SessionState.STOPPED, SessionState.IDLE, SessionState.RUNNING]
    )
    def test_an_item_that_is_not_failed_has_no_error(
        self,
        container: ServiceContainer,
        session: DbSession,
        environment: Environment,
        state: SessionState,
    ) -> None:
        project = _make(container)
        work = _work(session, project, environment, state)
        run = session.get_one(models.Session, work.id)
        run.error = "A start's error"
        _turn(session, run, 1, "A turn's error")

        _opening, item = container.timeline_service().timeline(project.id).items

        assert item.work is not None
        assert item.work.error is None

    def test_a_work_item_keeps_the_switch_it_was_briefed_under(
        self,
        container: ServiceContainer,
        session: DbSession,
        environment: Environment,
    ) -> None:
        project = _make(container)
        _work(session, project, environment, SessionState.RUNNING, autopilot=True)
        _work(session, project, environment, SessionState.RUNNING)

        _opening, briefed_on, briefed_off = (
            container.timeline_service().timeline(project.id).items
        )

        assert project.autopilot is False
        assert briefed_on.work is not None and briefed_off.work is not None
        assert (briefed_on.work.autopilot, briefed_off.work.autopilot) == (True, False)


def _born(session: DbSession, item: Item, at: datetime) -> Item:
    item.created_at = at
    session.flush()
    return item


@pytest.mark.usefixtures("person")
class TestConversations:
    """The conversations stand beside the items and are placed over every
    one of them, those the screen draws apart from its rows included
    (F150.24; DB 641)."""

    def test_they_stand_beside_the_items_never_among_them(
        self,
        container: ServiceContainer,
        session: DbSession,
        environment: Environment,
    ) -> None:
        project = _make(container)
        run = open_conversation(session, project, environment)

        timeline = container.timeline_service().timeline(project.id)

        assert [item.kind for item in timeline.items] == ["opening"]
        assert [conversation.id for conversation in timeline.conversations] == [run.id]

    def test_one_of_pilots_jobs_born_after_it_opened_is_the_item_it_stands_before(
        self,
        container: ServiceContainer,
        session: DbSession,
        environment: Environment,
    ) -> None:
        project = _make(container)
        (opening,) = session.scalars(select(Item).where(Item.project_id == project.id))
        _born(session, opening, ASKED - timedelta(hours=1))
        job = _born(
            session, _job(session, project, environment, SessionState.IDLE), REPLIED
        )
        open_conversation(session, project, environment, opened_at=ASKED)

        timeline = container.timeline_service().timeline(project.id)

        assert [item.id for item in timeline.items] == [opening.id, job.id]
        assert [each.before for each in timeline.conversations] == [job.id]

    def test_on_a_finished_project_the_archive_question_is_one_it_stands_before(
        self,
        container: ServiceContainer,
        session: DbSession,
        environment: Environment,
    ) -> None:
        project = _make(container)
        container.project_service().transition(ADA, project.id, TransitionKind.FINISHED)
        *earlier, question = session.scalars(
            select(Item).where(Item.project_id == project.id).order_by(Item.seq)
        ).all()
        for item in earlier:
            _born(session, item, ASKED - timedelta(hours=1))
        before_finish = open_conversation(
            session, project, environment, opened_at=ASKED
        )
        after_finish = open_conversation(
            session,
            project,
            environment,
            opened_at=question.created_at + timedelta(minutes=1),
        )

        timeline = container.timeline_service().timeline(project.id)

        assert timeline.archive_question == question.id
        assert [(each.id, each.before) for each in timeline.conversations] == [
            (before_finish.id, question.id),
            (after_finish.id, None),
        ]


def _wait_run(
    container: ServiceContainer,
    session: DbSession,
    project: Project,
    wait: Item,
    state: SessionState,
) -> Work:
    """A run of `wait` in `state`, which took its pending firings."""
    job = models.Session(
        project_id=project.id,
        kind_code="job",
        cwd="/work/PilotProjects",
        token_hash=uuid.uuid4().hex * 2,
        state_code=state,
        turns=1,
    )
    session.add(job)
    session.flush()
    work = container.record_service().place_work(
        project,
        job,
        "Checking the wait",
        trigger=WorkTrigger.WAIT_FIRED,
        trigger_item_id=wait.id,
    )
    session.execute(
        update(WaitFiring)
        .where(WaitFiring.wait_id == wait.id, WaitFiring.job_id.is_(None))
        .values(job_id=work.id)
    )
    session.flush()
    return work


_NIGHT_SHIFT = ReportedTransition(
    card="SR-4",
    from_state="In Progress",
    to_state="Done",
    at=datetime(2026, 10, 12, 1, 12, tzinfo=UTC),
    by="pieter",
)


@pytest.mark.usefixtures("person")
class TestWaits:
    """A wait as its card, its line and its button draw it (F27)."""

    def test_a_card_wait_with_its_lists_its_firings_and_its_button(
        self,
        container: ServiceContainer,
        session: DbSession,
        environment: Environment,
        person: User,
    ) -> None:
        project = _make(container)
        run = _run(session, project, environment)
        waits = container.wait_service()
        wait = waits.add_card_wait(
            project,
            run,
            "The night shift takes SR-1 and SR-4",
            ["SR-1", "SR-4"],
            ["Done", "Won't fix"],
            None,
        )
        assert waits.fire_transition(_NIGHT_SHIFT) == 1
        _wait_run(container, session, project, wait, SessionState.IDLE)
        waits.request(wait, person)

        _opening, entry, _run_line = _items(container, project)

        [first, second] = session.scalars(
            select(WaitFiring)
            .where(WaitFiring.wait_id == wait.id)
            .order_by(WaitFiring.seq)
        )
        assert (entry["created_at"], entry["done"]) == (
            wait.created_at.isoformat().replace("+00:00", "Z"),
            None,
        )
        assert entry["wait"] == {
            "cards": ["SR-1", "SR-4"],
            "states": ["Done", "Won't fix"],
            "due_at": None,
            "firings": [
                {
                    "seq": 1,
                    "cause": "transition",
                    "fired_at": _stamp(first.fired_at),
                    "transition": {
                        "card": "SR-4",
                        "from_state": "In Progress",
                        "to_state": "Done",
                        "at": "2026-10-12T01:12:00Z",
                        "by": "pieter",
                    },
                    "requested_by": None,
                    "outcome": "left_open",
                },
                {
                    "seq": 2,
                    "cause": "requested",
                    "fired_at": _stamp(second.fired_at),
                    "transition": None,
                    "requested_by": ADA_USER,
                    "outcome": "pilots_turn",
                },
            ],
            "request": {
                "label": "Check now",
                "open": False,
                "refusal": "Pilot is checking",
            },
            "note": None,
        }

    def test_a_timed_wait_with_its_due_time_and_its_button(
        self,
        container: ServiceContainer,
        session: DbSession,
        environment: Environment,
    ) -> None:
        project = _make(container)
        run = _run(session, project, environment)
        due = datetime.now(UTC).replace(microsecond=0) + timedelta(minutes=7)
        container.wait_service().add_timed_wait(
            project, run, "ESO refreshes", due, None
        )

        _opening, entry = _items(container, project)

        assert entry["wait"] == {
            "cards": None,
            "states": None,
            "due_at": _stamp(due),
            "firings": [],
            "request": {"label": "Skip wait", "open": True, "refusal": None},
            "note": None,
        }

    def test_a_done_wait_has_the_note_its_close_wrote_and_takes_no_request(
        self,
        container: ServiceContainer,
        session: DbSession,
        environment: Environment,
    ) -> None:
        project = _make(container)
        run = _run(session, project, environment)
        waits = container.wait_service()
        wait = waits.add_card_wait(
            project, run, "SR-4 is done", ["SR-4"], ["Done"], None
        )
        assert waits.fire_transition(_NIGHT_SHIFT) == 1
        work = _wait_run(container, session, project, wait, SessionState.RUNNING)
        note = "SR-4 read Done at 09:40; the rollout goes on"

        waits.close(
            project, session.get_one(Wait, wait.id), _pilot(session), work.id, note
        )

        _opening, entry, _run_line = _items(container, project)
        assert (entry["done"]["cause"], entry["done"]["by"], entry["done"]["undo"]) == (
            "marked",
            PILOT,
            False,
        )
        assert (
            entry["wait"]["note"],
            entry["wait"]["request"],
            [firing["outcome"] for firing in entry["wait"]["firings"]],
        ) == (
            note,
            {"label": "Check now", "open": False, "refusal": "the wait is done"},
            ["closed"],
        )

    def test_every_other_item_has_no_wait(
        self,
        container: ServiceContainer,
        session: DbSession,
        environment: Environment,
    ) -> None:
        project = _make(container)
        run = _run(session, project, environment)
        _bear(container, project, run, "notice", "Bring boots", NOTICE)
        _work(session, project, environment, SessionState.RUNNING)

        assert [entry["wait"] for entry in _items(container, project)] == [None] * 3
