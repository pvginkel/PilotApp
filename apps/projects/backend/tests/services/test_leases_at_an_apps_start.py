"""An app that ends before Agents has its last list, or that gets no answer to it: Agents
goes by the list before, in its timers too, and so frees nothing that is held. The apps are
whole ones."""

from collections.abc import Iterator
from datetime import UTC, datetime
from typing import Literal

import pytest

from app.agents.models import Environment as AgentsEnvironment
from app.database import scoped_session
from app.models import Item, Project
from app.models import Session as AgentSession
from app.models.reference import SessionState
from app.services.container import ServiceContainer
from app.services.controller_problems import ControllerUnreachable
from app.services.fake_controller_records import CLIENT_NAME
from tests.support.agents import no_answer, unanswered
from tests.support.app_runs import AppRun, AppRuns
from tests.support.environments import REPO, invented_project, past_due
from tests.support.fake_controller import (
    FAKE_CONTROLLER_TOKEN,
    ServedFakeController,
)
from tests.support.leases import (
    KEPT_RUNNING,
    Record,
    by_reason,
    held_at_agents,
    leases,
)
from tests.support.supervisor import wait_until

RUN = "badge"
CONTINUATION = "its continuation"
"""The work items, whose environment is the first one's, `RUN`."""


@pytest.fixture(autouse=True)
def _ample(ample_checks: None) -> None:
    """The whole apps' checks have the time that they take."""


@pytest.fixture
def fake() -> Iterator[ServedFakeController]:
    served = ServedFakeController(keepalive_seconds=0.2)
    served.add_environment(
        RUN, name=RUN, repo=REPO, status="running", managed_by=CLIENT_NAME
    )
    try:
        yield served
    finally:
        served.close()


def _app(
    app_runs: AppRuns,
    fake: ServedFakeController,
    first: Literal["timers", "loops"] | None = None,
) -> AppRun:
    return app_runs.start(
        first=first,
        controller_url=fake.url,
        controller_token=FAKE_CONTROLLER_TOKEN,
        scheduler_tick_seconds=3600,
    )


def _places_the_run(container: ServiceContainer) -> None:
    """In the environment that the fleet's list has told of. It is of the pool once Agents
    has the lease, since the app's first round of its timers would else find it free."""
    wait_until(
        lambda: container.agents().known_environment(RUN) is not None,
        "the fleet's first list",
    )
    container.environment_copies().touch(RUN)
    with scoped_session(container) as db:
        row = db.get_one(AgentsEnvironment, RUN)
        row.server_created_at = row.server_started_at = datetime.now(UTC)
        Record(db, container, invented_project(db)).work(
            RUN, SessionState.RUNNING, KEPT_RUNNING
        )
    wait_until(
        lambda: held_at_agents(container).keys() == {RUN}, "Agents has the run's lease"
    )
    with scoped_session(container) as db:
        db.get_one(AgentsEnvironment, RUN).pooled = True


def _ends_the_run(container: ServiceContainer, *, continued: bool) -> None:
    """Done, and with it its continuation placed there, in one commit."""
    with scoped_session(container) as db:
        project = db.query(Project).one()
        record = Record(db, container, project)
        item = db.query(Item).filter_by(title=RUN).one()
        record.close(item)
        db.get_one(AgentSession, item.id).state_code = SessionState.IDLE
        if continued:
            record.work(CONTINUATION, SessionState.RUNNING, KEPT_RUNNING, env_id=RUN)


def _acts(fake: ServedFakeController) -> list[str]:
    """What KubeCoder was asked to do to the environment."""
    return [
        call
        for call in fake.calls
        if f"/environments/{RUN}" in call and not call.startswith("GET ")
    ]


class TestBetweenTheCommitAndTheList:
    @pytest.mark.parametrize("first", ["timers", "loops"])
    def test_the_next_apps_timers_leave_what_the_last_list_holds(
        self,
        app_runs: AppRuns,
        fake: ServedFakeController,
        first: Literal["timers", "loops"],
    ) -> None:
        run = _app(app_runs, fake)
        _places_the_run(run.container)
        with run.ended(behind="lease_registrations"):
            _ends_the_run(run.container, continued=True)
        with run.on_its_own() as db:
            assert by_reason(leases(db)) == {RUN: (RUN, KEPT_RUNNING)}
            row = db.get_one(AgentsEnvironment, RUN)
            row.stop_due_at = row.delete_due_at = past_due()

        container = _app(app_runs, fake, first).container

        wait_until(
            lambda: held_at_agents(container).keys() == {CONTINUATION},
            "the next app's first list",
        )
        with scoped_session(container) as db:
            container.environment_pool().run_delete_timer(db)
            container.environment_upkeep().run(db)
        assert _acts(fake) == []

    def test_what_is_free_is_freed_once_the_next_app_has_said_so(
        self, app_runs: AppRuns, fake: ServedFakeController
    ) -> None:
        run = _app(app_runs, fake)
        _places_the_run(run.container)
        with run.ended(behind="lease_registrations"):
            _ends_the_run(run.container, continued=False)

        container = _app(app_runs, fake, "timers").container
        assert _acts(fake) == []
        wait_until(lambda: held_at_agents(container) == {}, "the next app's first list")

        with scoped_session(container) as db:
            container.environment_pool().run_delete_timer(db)
        assert _acts(fake) == [f"POST /environments/{RUN}/rename"]


class TestWithoutAnAnswer:
    @no_answer
    def test_the_timers_leave_what_the_last_list_holds(
        self, app_runs: AppRuns, fake: ServedFakeController, arrived: bool
    ) -> None:
        container = _app(app_runs, fake).container
        _places_the_run(container)
        with unanswered(container, "take_leases", arrived=arrived) as lost:
            _ends_the_run(container, continued=True)
            with pytest.raises(ControllerUnreachable):
                container.lease_sender().send()
            assert lost
            with scoped_session(container) as db:
                row = db.get_one(AgentsEnvironment, RUN)
                row.stop_due_at = row.delete_due_at = past_due()
            with scoped_session(container) as db:
                container.environment_pool().run_delete_timer(db)
                container.environment_upkeep().run(db)

        assert _acts(fake) == []
