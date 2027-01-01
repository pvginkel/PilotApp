"""An app that ends behind each step of a start in a tree made afresh: the next one goes on
from what Agents has saved, in the same environment and with no second reset. What KubeCoder
had answered and nobody had saved is made once more. The apps are whole ones."""

import uuid
from collections.abc import Callable, Iterator
from contextlib import AbstractContextManager
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app.agents.models import Environment as AgentsEnvironment
from app.agents.models import Lease
from app.database import scoped_session
from app.models import Session as AgentSession
from app.models.reference import ProjectState, SessionState
from app.services.container import ServiceContainer
from app.services.fake_controller_records import CLIENT_NAME
from tests.services.session_start.support import (
    FREE,
    REPO,
    SLUG,
    _committed_work,
    _Recording,
)
from tests.support.app_runs import AppRun, AppRuns
from tests.support.environments import invented_project
from tests.support.fake_controller import FAKE_CONTROLLER_TOKEN
from tests.support.supervisor import wait_until


@pytest.fixture(autouse=True)
def _ample(ample_checks: None) -> None:
    """The whole apps' checks have the time that they take."""


@pytest.fixture
def fake() -> Iterator[_Recording]:
    served = _Recording(keepalive_seconds=0.2)
    try:
        yield served
    finally:
        served.close()


def _app(app_runs: AppRuns, fake: _Recording, **first: Any) -> AppRun:
    return app_runs.start(
        controller_url=fake.url,
        controller_token=FAKE_CONTROLLER_TOKEN,
        scheduler_tick_seconds=3600,
        **first,
    )


def _project(container: ServiceContainer) -> uuid.UUID:
    with scoped_session(container) as db:
        project = invented_project(db)
        project.slug, project.state_code = SLUG, ProjectState.OPEN
        db.flush()
        return project.id


def _has_a_free_one(container: ServiceContainer, fake: _Recording) -> None:
    """Of the pool once the first round of the timers is over, which would take its
    name."""
    wait_until(
        lambda: container.agents().known_environment(FREE) is not None,
        "the fleet's first list",
    )
    with scoped_session(container) as db:
        row = db.get_one(AgentsEnvironment, FREE)
        row.server_created_at = datetime.now(UTC) - timedelta(days=1)
        row.pooled = True


type Step = Callable[[AppRun], AbstractContextManager[None]]

_AGENTS = {
    "its-answer": ("give_environment", True),
    "its-save": ("bring_up_environment", False),
    "the-bring-up": ("bring_up_environment", True),
}


def _step(name: str) -> Step:
    """Where the app ends: behind the call to Agents that the name is of, or within it."""

    def ends(run: AppRun) -> AbstractContextManager[None]:
        container = run.container
        if name in _AGENTS:
            call, behind = _AGENTS[name]
            return run.ended_at(container.agents(), call, behind=behind)
        if name == "the-giving":
            return run.ended_at(container.environment_pool(), "name")
        if name == "the-reset-unsaved":
            return run.ended_at(
                container.controller_environments(), "reset_environment", behind=True
            )
        if name == "the-create-unsaved":
            return run.ended_at(container.environment_pool(), "record_created")
        assert name == "the-resets-begin"
        return run.ended_at(container.environment_service(), "settle")

    return ends


def _next_app_runs_it(
    app_runs: AppRuns, fake: _Recording, run: AppRun, run_id: uuid.UUID
) -> str:
    """The environment in which the next app's start sends the brief, its timers' first
    round before it."""
    with run.on_its_own() as db:
        assert db.get_one(AgentSession, run_id).state_code == SessionState.STARTING
    container = _app(app_runs, fake, first="timers").container

    def session(db: DbSession) -> AgentSession:
        return db.get_one(AgentSession, run_id)

    def is_running() -> bool:
        with scoped_session(container) as db:
            return bool(session(db).state_code == SessionState.RUNNING)

    wait_until(is_running, "the start gone on")
    with scoped_session(container) as db:
        env_id = session(db).environment_id
        assert env_id is not None
        assert list(db.scalars(select(Lease.environment_id))) == [env_id]
        return env_id


class TestBehindEachStep:
    @pytest.mark.parametrize(
        ("step", "resets"),
        [
            ("the-giving", 1),
            ("its-answer", 1),
            ("its-save", 1),
            # KubeCoder had answered, and nobody saved it.
            ("the-reset-unsaved", 2),
            ("the-resets-begin", 1),
            ("the-bring-up", 1),
        ],
    )
    def test_of_one_that_was_free(
        self, app_runs: AppRuns, fake: _Recording, step: str, resets: int
    ) -> None:
        fake.add_environment(
            FREE, name=FREE, repo=REPO, status="stopped", managed_by=CLIENT_NAME
        )
        run = _app(app_runs, fake, first="timers")
        project_id = _project(run.container)
        _has_a_free_one(run.container, fake)
        with _step(step)(run):
            run_id = _committed_work(
                run.container.session_start_service(), run.container, project_id
            )

        assert _next_app_runs_it(app_runs, fake, run, run_id) == FREE

        assert fake.created == []
        assert fake.environment(FREE).resets == resets
        assert fake.environment(FREE).name == SLUG

    @pytest.mark.parametrize(
        ("step", "created"),
        [
            # KubeCoder had answered, and nobody saved it.
            ("the-create-unsaved", 2),
            ("its-answer", 1),
            ("its-save", 1),
            ("the-bring-up", 1),
        ],
    )
    def test_of_one_that_is_created(
        self, app_runs: AppRuns, fake: _Recording, step: str, created: int
    ) -> None:
        run = _app(app_runs, fake, first="timers")
        project_id = _project(run.container)
        with _step(step)(run):
            run_id = _committed_work(
                run.container.session_start_service(), run.container, project_id
            )

        env_id = _next_app_runs_it(app_runs, fake, run, run_id)

        assert len(fake.created) == created
        assert env_id == fake.created[-1]
        assert fake.environment(env_id).resets == 0
