"""The copies of the environments in whole apps: KubeCoder's stream reaches Agents' rows,
Agents' events reach the copies, and an app that ends in between misses nothing."""

from typing import Any

import pytest
from sqlalchemy import Delete, Update, delete, select, update

from app.agents.models import Environment as AgentsEnvironment
from app.database import scoped_session
from app.models import FOLLOWED_APPS, Environment, StandaloneChatRun
from app.models.reference import SessionState
from app.services.container import ServiceContainer
from tests.support.app_runs import AppRun, AppRuns
from tests.support.environments import ENV, chat_run, named_alone
from tests.support.fake_controller import (
    FAKE_CONTROLLER_TOKEN,
    ServedFakeController,
)
from tests.support.supervisor import wait_until

pytestmark = pytest.mark.usefixtures("ample_checks")


def _start(app_runs: AppRuns, fake: ServedFakeController) -> AppRun:
    return app_runs.start(
        controller_url=fake.url, controller_token=FAKE_CONTROLLER_TOKEN
    )


def _copy(container: ServiceContainer, env_id: str = ENV) -> tuple[Any, ...] | None:
    with scoped_session(container) as db:
        copy = db.get(Environment, env_id)
        return None if copy is None else (copy.name, copy.last_state)


def _agents(container: ServiceContainer) -> dict[str, tuple[Any, ...]]:
    with scoped_session(container) as db:
        return {
            row.id: (row.name, row.last_state)
            for row in db.scalars(select(AgentsEnvironment))
        }


def test_agents_has_the_whole_fleet_and_this_app_what_it_touched(
    app_runs: AppRuns, fake_controller: ServedFakeController
) -> None:
    fake_controller.add_environment(ENV, name="Alpha", status="running")
    fake_controller.add_environment("env-b", name="Untouched", status="stopped")
    container = _start(app_runs, fake_controller).container
    wait_until(lambda: len(_agents(container)) == 2, "the fleet's list")

    container.environment_copies().touch(ENV)
    kubecoder = container.controller_environments()
    kubecoder.rename_environment(ENV, "Renamed")
    kubecoder.rename_environment("env-b", "Renamed too")
    fake_controller.set_status(ENV, "stopped")

    wait_until(lambda: _copy(container) == ("Renamed", "stopped"), "the copy")
    assert _agents(container) == {
        ENV: ("Renamed", "stopped"),
        "env-b": ("Renamed too", "stopped"),
    }
    assert _copy(container, "env-b") is None


def test_a_copy_of_no_environment_of_the_fleet_is_gone_from_the_next_list_on(
    app_runs: AppRuns, fake_controller: ServedFakeController
) -> None:
    fake_controller.add_environment("env-b", name="Beta", status="running")
    run = app_runs.start()
    with scoped_session(run.container) as db:
        db.add_all([named_alone(ENV, ENV), named_alone("env-b", "env-b")])
    run.stop()

    container = _start(app_runs, fake_controller).container

    wait_until(lambda: _copy(container) == (ENV, "gone"), "gone")
    wait_until(lambda: _copy(container, "env-b") == ("Beta", "running"), "filled")


@pytest.mark.parametrize(
    "behind", ["agents.environments", "environments"], ids=["agents", "the-copy"]
)
def test_a_stop_reaches_the_copy_and_the_session_there_once_the_app_is_back(
    app_runs: AppRuns, fake_controller: ServedFakeController, behind: str
) -> None:
    """Of an app that ended between Agents' word of it and the copy, or between the copy
    and what the stop does to the chat's run."""
    fake_controller.add_environment(ENV, name="Alpha", status="running")
    run = _start(app_runs, fake_controller)
    run.container.environment_copies().touch(ENV)
    with scoped_session(run.container) as db:
        chat_run_id = chat_run(db, SessionState.IDLE).id
    with run.ended(behind=behind):
        fake_controller.set_status(ENV, "stopped")

    container = _start(app_runs, fake_controller).container

    def closed() -> bool:
        with scoped_session(container) as db:
            return db.get_one(StandaloneChatRun, chat_run_id).closed_at is not None

    wait_until(closed, "the chat's run closed")
    assert _copy(container) == ("Alpha", "stopped")


@pytest.mark.parametrize(
    "number",
    [
        pytest.param(delete(FOLLOWED_APPS.table), id="with-no-number"),
        pytest.param(
            update(FOLLOWED_APPS.table).values(last_event=1000), id="with-a-refused-one"
        ),
    ],
)
def test_an_app_that_begins_to_follow_has_each_copy_as_the_environment_stands(
    app_runs: AppRuns, fake_controller: ServedFakeController, number: Delete | Update
) -> None:
    """The event of a change from before it begins is never given to it."""
    fake_controller.add_environment(ENV, name="Alpha", status="running")
    run = _start(app_runs, fake_controller)
    wait_until(lambda: ENV in _agents(run.container), "the fleet's list")
    run.container.environment_copies().touch(ENV)
    with run.ended(behind="agents.environments"):
        fake_controller.set_status(ENV, "stopped")
    with run.on_its_own() as db:
        db.execute(number)

    # With no controller, so that nothing but Agents' rows can say how it stands.
    container = app_runs.start().container

    assert _agents(container) == {ENV: ("Alpha", "stopped")}
    wait_until(lambda: _copy(container) == ("Alpha", "stopped"), "the copy")
