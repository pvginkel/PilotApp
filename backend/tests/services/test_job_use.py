"""The use of Pilot's own background jobs: whether a start of it is a setup's,
which its project's pause lets through, where it starts, its brief, the
Blocks a move of it hands, what its failed start asks for, and its create's
scope, a job of a trigger but a wait's on the 5-minute prompt cache (design 7
decision 4; D083; F50, F59; P-191)."""

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app import models
from app.models import Project, Turn, User
from app.models.reference import ProjectState, SessionState, TurnCause, WorkTrigger
from app.services.brief_service import PLAN_SKILL
from app.services.container import ServiceContainer
from app.services.handing import Sides
from app.services.job_use import JobUse
from app.services.start_gate import WorkSlots
from tests.support.pilot_notes import a_turn, noted

OFFERED = """---
title: Put the key into OpenBao
---

```action id=A1
```
"""


def _session(db: DbSession, project: Project) -> models.Session:
    run = models.Session(
        project_id=project.id,
        kind_code="job",
        cwd="/work/PilotProjects",
        token_hash="1" * 64,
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


class TestSetup:
    def test_a_setups_start_is_a_setups(
        self, container: ServiceContainer, project: Project
    ) -> None:
        run = _job(container, project, WorkTrigger.SETUP)

        assert JobUse(container).setup(container.db_session(), run) is True

    @pytest.mark.parametrize("trigger", [WorkTrigger.WAIT_FIRED, WorkTrigger.ITEM_DONE])
    def test_another_jobs_start_is_none(
        self, container: ServiceContainer, project: Project, trigger: WorkTrigger
    ) -> None:
        run = _job(container, project, trigger)

        assert JobUse(container).setup(container.db_session(), run) is False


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

        assert JobUse.in_store is True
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

        assert use.start_failed(container.db_session(), run) == use._run_ended
