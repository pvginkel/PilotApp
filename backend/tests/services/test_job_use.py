"""The use of Pilot's own background jobs: whether its project's pause lets a
start of it through, where it starts, its brief, the
Blocks a move of it hands, what its failed start asks for, and its create's
scope, a job of a trigger but a wait's on the 5-minute prompt cache; its
project's row locked before its Session's, a pass's turn end exclusively;
its work status and its timeline's row told to the browsers (design 7
decision 4; D083; F50, F59; F80.2; P-191)."""

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app import models
from app.database import scoped_session
from app.engine.bus import EngineEvent, ProjectChanged, TreeHashMoved, WorkMoved
from app.models import Environment, Item, Project, Turn, User
from app.models.reference import (
    ProjectState,
    RecordKind,
    SessionState,
    TurnCause,
    WorkTrigger,
)
from app.services.brief_frame import PLAN_SKILL
from app.services.container import ServiceContainer
from app.services.handing import Sides
from app.services.job_use import JobUse
from app.services.session_use import ServerTurn
from app.services.start_gate import WorkSlots
from app.utils import after_commit as after_commit_module
from app.utils.after_commit import clear_after_commit_callbacks
from tests.support.pilot_notes import a_turn, noted
from tests.support.statements import row_locks, sent
from tests.support.uses import turn_end

OFFERED = """---
title: Put the key into OpenBao
---

```action id=A1
```
"""


def _session(
    db: DbSession, project: Project, *, token: str = "1" * 64
) -> models.Session:
    run = models.Session(
        project_id=project.id,
        kind_code="job",
        cwd="/work/PilotProjects",
        token_hash=token,
        state_code=SessionState.STARTING,
    )
    db.add(run)
    db.flush()
    return run


def _job(
    container: ServiceContainer, project: Project, trigger: WorkTrigger
) -> models.Session:
    """A job's Session placed with its Work of trigger `trigger`."""
    run = _session(container.db_session(), project)
    container.record_service().place_work(project, run, "A job", trigger=trigger)
    return run


class TestLetThrough:
    def test_the_pause_lets_a_setups_start_through(
        self, container: ServiceContainer, project: Project
    ) -> None:
        run = _job(container, project, WorkTrigger.SETUP)

        assert JobUse(container).let_through(container.db_session(), run) is True

    @pytest.mark.parametrize("registered", [True, False])
    def test_it_lets_the_job_after_a_worker_turn_through_where_its_run_left_a_document(
        self,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        registered: bool,
    ) -> None:
        db = container.db_session()
        worker = _session(db, project)
        worker.kind_code, worker.environment_id = "work", environment.id
        db.flush()
        container.record_service().place_work(project, worker, "Fixing the stock")
        if registered:
            container.document_service().register(
                project, worker, "/work/Soup/notes.md"
            )
        run = _session(db, project, token="2" * 64)
        container.record_service().place_work(
            project,
            run,
            "A job",
            trigger=WorkTrigger.WORKER_TURN_ENDED,
            trigger_item_id=worker.id,
        )

        assert JobUse(container).let_through(db, run) is registered

    @pytest.mark.parametrize("trigger", [WorkTrigger.WAIT_FIRED, WorkTrigger.ITEM_DONE])
    def test_it_lets_no_other_jobs_start_through(
        self, container: ServiceContainer, project: Project, trigger: WorkTrigger
    ) -> None:
        run = _job(container, project, trigger)

        assert JobUse(container).let_through(container.db_session(), run) is False


class TestScope:
    """A job of a trigger but a wait's runs on the 5-minute prompt cache; a
    wait's run keeps Claude Code's own (P-191)."""

    @pytest.mark.parametrize(
        "trigger",
        [WorkTrigger.SETUP, WorkTrigger.WORKER_TURN_ENDED, WorkTrigger.ITEM_DONE],
    )
    @pytest.mark.parametrize("state", [ProjectState.OPEN, ProjectState.FINISHED])
    def test_a_jobs_create_runs_on_the_five_minute_prompt_cache(
        self,
        container: ServiceContainer,
        project: Project,
        trigger: WorkTrigger,
        state: ProjectState,
    ) -> None:
        project.state_code, project.slug = state, "soup-club"
        run = _job(container, project, trigger)

        box = JobUse(container).scope(container.db_session(), run).box

        assert box is not None
        assert box.env == (
            "PILOT_PROJECT=/work/Projects/soup-club",
            f"PILOT_SESSION={run.id}",
            "CLAUDE_CODE_PROMPT_CACHE_TTL=5m",
        )

    def test_an_offers_job_runs_on_the_five_minute_prompt_cache(
        self, container: ServiceContainer, project: Project
    ) -> None:
        """The job a taken offer places, as the job after an item's close
        (F168.7)."""
        db = container.db_session()
        project.state_code, project.slug = ProjectState.OPEN, "soup-club"
        writer = models.Session(
            project_id=project.id,
            kind_code="chat",
            cwd="/work/PilotProjects",
            token_hash="2" * 64,
            state_code=SessionState.RUNNING,
        )
        db.add(writer)
        db.flush()
        item = container.document_service().bear_item(
            project, "action", "Put the key into OpenBao", writer, OFFERED
        )
        note = noted(db, item, "A1", a_turn(db, writer), offer="I can store it")
        run = _session(db, project)
        container.record_service().place_work(
            project,
            run,
            "A job",
            trigger=WorkTrigger.OFFER_TAKEN,
            trigger_note_id=note.id,
        )

        box = JobUse(container).scope(db, run).box

        assert box is not None
        assert box.env[-1] == "CLAUDE_CODE_PROMPT_CACHE_TTL=5m"

    def test_a_waits_run_keeps_claude_codes_own(
        self, container: ServiceContainer, project: Project
    ) -> None:
        run = _job(container, project, WorkTrigger.WAIT_FIRED)

        box = JobUse(container).scope(container.db_session(), run).box

        assert box is not None
        assert not any(
            entry.startswith("CLAUDE_CODE_PROMPT_CACHE_TTL=") for entry in box.env
        )


class TestWhereItStarts:
    def test_it_takes_the_store_and_never_the_pools(
        self, container: ServiceContainer, project: Project
    ) -> None:
        run = _job(container, project, WorkTrigger.SETUP)

        assert JobUse(container).in_store(container.db_session(), run) is True
        assert JobUse(container).pool(container.db_session(), run) is None


class TestGate:
    def test_its_projects_pause_holds_it(
        self, container: ServiceContainer, project: Project
    ) -> None:
        db = container.db_session()
        run = _job(container, project, WorkTrigger.ITEM_DONE)
        running = JobUse(container).paused(db, run)
        project.paused = True

        assert (running, JobUse(container).paused(db, run)) == (False, True)

    def test_the_slot_counts_it_not(
        self, container: ServiceContainer, project: Project
    ) -> None:
        run = _job(container, project, WorkTrigger.ITEM_DONE)
        slots = WorkSlots(work_max=0, project_max=0)

        assert JobUse(container).filled(container.db_session(), run, slots) is None


class TestBrief:
    """A job is placed with no Turn: its brief is its first, composed as the
    record stands at the instant given (F59)."""

    def test_a_job_with_no_turn_is_briefed_at_the_instant(
        self, container: ServiceContainer, project: Project, person: User
    ) -> None:
        db = container.db_session()
        project.state_code, project.slug = ProjectState.OPEN, "soup-club"
        container.document_service().bear_opening(
            project, "Ada Example started this project", person, "Soup?"
        )
        run = _job(container, project, WorkTrigger.SETUP)
        at = datetime(2026, 12, 10, 9, 30, tzinfo=UTC)

        JobUse(container).brief(db, run, at)

        [turn] = db.scalars(select(Turn).where(Turn.session_id == run.id)).all()
        assert (turn.seq, turn.cause_code, turn.started_at) == (1, TurnCause.BRIEF, at)
        assert turn.message.startswith(PLAN_SKILL)
        assert (run.turns, run.turn_started_at) == (1, at)

    def test_a_job_with_a_turn_is_left_as_it_is(
        self, container: ServiceContainer, project: Project
    ) -> None:
        db = container.db_session()
        run = _job(container, project, WorkTrigger.SETUP)
        at = datetime(2026, 12, 10, 9, 30, tzinfo=UTC)
        db.add(
            Turn(
                session_id=run.id,
                seq=1,
                message="continue",
                started_at=at,
                cause_code=TurnCause.RESUME,
            )
        )
        run.turns, run.turn_started_at = 1, at
        db.flush()

        JobUse(container).brief(db, run, at + timedelta(minutes=5))

        [turn] = db.scalars(select(Turn).where(Turn.session_id == run.id)).all()
        assert (turn.message, run.turn_started_at) == ("continue", at)


class TestAMoveOfIt:
    def test_it_hands_its_projects_blocks(
        self, container: ServiceContainer, project: Project
    ) -> None:
        run = _job(container, project, WorkTrigger.ITEM_DONE)

        assert JobUse(container).sides(container.db_session(), run) == Sides(
            project.id, frozenset()
        )

    def test_its_failed_start_ends_its_run(
        self, container: ServiceContainer, project: Project
    ) -> None:
        """The run's end itself: `TestPassEndsOffItsTurnsEnd` and
        `TestQuotaWallsPass` in the start's tests."""
        use = JobUse(container)
        run = _job(container, project, WorkTrigger.WORKER_TURN_ENDED)

        assert (
            use.start_failed(container.db_session(), run, "Failed", None)
            == use._run_ended
        )


class TestLocks:
    def test_a_send_and_its_turns_end_take_its_projects_row_shared(
        self, container: ServiceContainer, project: Project
    ) -> None:
        run = _job(container, project, WorkTrigger.ITEM_DONE)
        db = container.db_session()
        use = JobUse(container)

        with sent(db) as statements:
            use.lock(db, run)
            use.lock_turn_end(db, run)

        assert row_locks(statements, "projects") == ["KEY SHARE", "KEY SHARE"]

    def test_a_passs_turn_end_takes_it_exclusively(
        self, container: ServiceContainer, project: Project
    ) -> None:
        # A pass's end places the run's debrief's notice and its
        # clarification run.
        run = _job(container, project, WorkTrigger.WORKER_TURN_ENDED)
        db = container.db_session()

        with sent(db) as statements:
            JobUse(container).lock_turn_end(db, run)

        assert row_locks(statements, "projects") == ["UPDATE"]


class TestWhatTheBrowsersAreTold:
    def test_a_move_tells_its_work_status_and_with_its_state_its_project(
        self,
        container: ServiceContainer,
        session: DbSession,
        project: Project,
        engine_events: list[EngineEvent],
    ) -> None:
        run = _session(session, project)
        use = JobUse(container)

        with scoped_session(container) as db:
            use.moved(db, run)
            use.recorded(db, run, RecordKind.SEND, None)
            use.send_failed(db, run)
        with scoped_session(container) as db:
            use.moved(db, run, state=True)

        assert engine_events == [
            WorkMoved(project.id, run.id),
            WorkMoved(project.id, run.id),
            ProjectChanged(project.id),
        ]

    def test_a_move_of_its_runs_row_tells_its_projects_timeline(
        self,
        container: ServiceContainer,
        session: DbSession,
        project: Project,
        engine_events: list[EngineEvent],
    ) -> None:
        run = _job(container, project, WorkTrigger.ITEM_DONE)
        clear_after_commit_callbacks()

        with scoped_session(container) as db:
            JobUse(container).run_moved(db, run)

        assert engine_events == [
            TreeHashMoved(
                f"draft-{project.number}/timeline.json",
                container.view_service().timeline(project).hash,
            )
        ]


class TestItsTurnsEnd:
    """A save of its own still held at its turn's end gets the server's
    follow-up turn, and its work item is done at its last turn's end, the
    follow-up's when it gets one (F79; design 3 §5.1); a pass stopped by a
    stop made elsewhere owes the debrief's notice of the run it followed (DB
    609). The ends' own outcomes: `TestFollowUpTurn` and
    `TestDebriefNoticeAtThePassEnd` in the relay's tests."""

    HELD = ("Projects/camp-site/notes.md",)

    def test_a_save_still_held_gets_the_follow_up_turn(
        self, container: ServiceContainer, project: Project
    ) -> None:
        db = container.db_session()
        run = _job(container, project, WorkTrigger.SETUP)
        end = turn_end(db, run, held=self.HELD)

        assert JobUse(container).next_turn(db, run, end) == ServerTurn(
            container.brief_service().follow_up(self.HELD), TurnCause.FOLLOW_UP
        )

    def test_its_work_item_is_done_at_its_last_turns_end(
        self, container: ServiceContainer, project: Project
    ) -> None:
        db = container.db_session()
        run = _job(container, project, WorkTrigger.SETUP)
        use = JobUse(container)

        use.ended(db, run, turn_end(db, run, held=self.HELD))
        followed = db.get_one(Item, run.id).done_at
        use.ended(db, run, turn_end(db, run))

        assert followed is None
        assert db.get_one(Item, run.id, populate_existing=True).done_at is not None

    @pytest.mark.parametrize(
        ("trigger", "owed"),
        [(WorkTrigger.WORKER_TURN_ENDED, True), (WorkTrigger.SETUP, False)],
    )
    def test_a_pass_stopped_elsewhere_owes_its_notice_once_this_commits(
        self,
        container: ServiceContainer,
        project: Project,
        trigger: WorkTrigger,
        owed: bool,
    ) -> None:
        db = container.db_session()
        run = _job(container, project, trigger)
        clear_after_commit_callbacks()

        JobUse(container).stopped(db, run)

        waiting = {
            type(callback).__name__ for callback in after_commit_module._callbacks.get()
        }
        clear_after_commit_callbacks()
        assert ("_PassStopped" in waiting) is owed
