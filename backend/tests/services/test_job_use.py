"""The use of Pilot's own background jobs: whether a start of it is a setup's,
which its project's pause lets through, and its create's scope, a job of a
trigger but a wait's on the 5-minute prompt cache (design 7 decision 4; D083;
F50; P-191)."""

import pytest
from sqlalchemy.orm import Session as DbSession

from app import models
from app.models import Project
from app.models.reference import ProjectState, SessionState, WorkTrigger
from app.services.container import ServiceContainer
from app.services.job_use import JobUse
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

        assert JobUse().setup(container.db_session(), run) is True

    @pytest.mark.parametrize("trigger", [WorkTrigger.WAIT_FIRED, WorkTrigger.ITEM_DONE])
    def test_another_jobs_start_is_none(
        self, container: ServiceContainer, project: Project, trigger: WorkTrigger
    ) -> None:
        run = _job(container, project, trigger)

        assert JobUse().setup(container.db_session(), run) is False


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

        box = JobUse().scope(container.db_session(), run).box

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

        box = JobUse().scope(db, run).box

        assert box is not None
        assert box.env[-1] == "CLAUDE_CODE_PROMPT_CACHE_TTL=5m"

    def test_a_waits_run_keeps_claude_codes_own(
        self, container: ServiceContainer, project: Project
    ) -> None:
        run = _job(container, project, WorkTrigger.WAIT_FIRED)

        box = JobUse().scope(container.db_session(), run).box

        assert box is not None
        assert not any(
            entry.startswith("CLAUDE_CODE_PROMPT_CACHE_TTL=") for entry in box.env
        )
