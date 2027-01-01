"""An app that ends between two transactions of the store's update, Agents' and its own: the
next one goes on with the store that was created, and opens the one that was closed (V30,
V37). The apps are whole ones."""

from collections.abc import Iterator

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app.agents.models import Environment as AgentsEnvironment
from app.agents.models import Lease
from app.database import scoped_session
from app.models import Environment, StoreUpdate
from app.models import Session as AgentSession
from app.models.reference import SessionState, StoreUpdateAct
from app.services.container import ServiceContainer
from app.services.environment_store import STORE_NAME, STORE_REPOSITORY, recorded_store
from tests.support.app_runs import AppRun, AppRuns
from tests.support.environments import chat_run, store_environment
from tests.support.fake_controller import FAKE_CONTROLLER_TOKEN, ServedFakeController
from tests.support.fake_sidecar import STORE_ENVIRONMENT_ID
from tests.support.leases import leases
from tests.support.supervisor import wait_until


@pytest.fixture(autouse=True)
def _ample(ample_checks: None) -> None:
    """The whole apps' checks have the time that they take."""


@pytest.fixture
def fake() -> Iterator[ServedFakeController]:
    served = ServedFakeController(keepalive_seconds=0.2)
    served.add_environment(
        STORE_ENVIRONMENT_ID, name="PilotProjects", status="running", exempt=True
    )
    try:
        yield served
    finally:
        served.close()


def _app(app_runs: AppRuns, fake: ServedFakeController, *, hand_made: bool) -> AppRun:
    """An app on the fleet, with the store that the setting names where that is the
    `hand_made` one."""
    return app_runs.start(
        controller_url=fake.url,
        controller_token=FAKE_CONTROLLER_TOKEN,
        scheduler_tick_seconds=3600,
        store_environment_id=STORE_ENVIRONMENT_ID if hand_made else "",
    )


def _updates(container: ServiceContainer) -> None:
    """An update made, which the app takes up at once."""
    with scoped_session(container):
        made = container.store_update_service().make()
        container.store_updater().made(made)


def _update(db: DbSession) -> StoreUpdate:
    """The update that was made last."""
    return db.scalars(
        select(StoreUpdate).order_by(StoreUpdate.id.desc()).limit(1)
    ).one()


def _wait_until_it_acted(container: ServiceContainer) -> str:
    """The store that the update then has."""

    def acted() -> str | None:
        with scoped_session(container) as db:
            update = _update(db)
            return None if update.acted_at is None else update.environment_id

    wait_until(lambda: acted() is not None, "the update's act")
    store = acted()
    assert store is not None
    return store


class TestTheCreate:
    @pytest.mark.parametrize(
        "ends",
        ["behind-the-create", "behind-the-move", "before-the-switch", "at-the-close"],
    )
    def test_cut_once_agents_has_the_store_the_next_app_goes_on_with_it(
        self, app_runs: AppRuns, fake: ServedFakeController, ends: str
    ) -> None:
        """It creates no second one, and moves what the store that it replaces had."""
        run = _app(app_runs, fake, hand_made=True)
        container = run.container
        wait_until(
            lambda: (
                container.agents().known_environment(STORE_ENVIRONMENT_ID) is not None
            ),
            "the fleet's first list",
        )
        container.environment_copies().touch(STORE_ENVIRONMENT_ID)
        with scoped_session(container) as db:
            run_id = chat_run(db, SessionState.STOPPED, STORE_ENVIRONMENT_ID).id
        end = {
            "behind-the-create": lambda: run.ended_at(
                container.agents(), "create_for_holder", behind=True
            ),
            "behind-the-move": lambda: run.ended_at(
                container.agents(), "move_everything", behind=True
            ),
            "before-the-switch": lambda: run.ended_at(
                container.store_updater(), "_take_place"
            ),
            "at-the-close": lambda: run.ended_at(container.agents(), "wait_until_up"),
        }[ends]

        with end():
            _updates(container)

        with run.on_its_own() as db:
            [made] = db.scalars(
                select(AgentsEnvironment).where(AgentsEnvironment.name == STORE_NAME)
            )
            # Agents has it under the lease of the store that is to be.
            assert db.scalar(select(Lease).where(Lease.environment_id == made.id))
            named = _update(db).environment_id
            assert named == (made.id if ends == "at-the-close" else None)
            env_id = made.id
        after = _app(app_runs, fake, hand_made=True).container

        assert _wait_until_it_acted(after) == env_id
        assert fake.calls.count("POST /environments") == 1
        with scoped_session(after) as db:
            assert recorded_store(db) == env_id
            assert db.get_one(AgentSession, run_id).environment_id == env_id
            copy = db.get_one(Environment, env_id)
            assert (copy.name, copy.repo) == (STORE_NAME, STORE_REPOSITORY)

    def test_cut_before_agents_saved_it_it_fails_on_the_name(
        self, app_runs: AppRuns, fake: ServedFakeController
    ) -> None:
        """P-557: KubeCoder has the store, and nobody knows that it is the store."""
        run = _app(app_runs, fake, hand_made=False)
        container = run.container

        with run.ended_at(
            container.controller_environments(), "create_environment", behind=True
        ):
            _updates(container)
        after = _app(app_runs, fake, hand_made=False).container

        def error() -> str | None:
            with scoped_session(after) as db:
                return _update(db).error

        wait_until(lambda: error() is not None, "the create refused")
        refused = error()
        assert refused is not None and "name-conflict" in refused
        with scoped_session(after) as db:
            assert recorded_store(db) is None


class TestTheLift:
    @pytest.mark.parametrize("behind", [False, True], ids=["before", "behind"])
    def test_cut_at_the_opening_the_next_app_opens_the_store_and_lifts(
        self, app_runs: AppRuns, fake: ServedFakeController, behind: bool
    ) -> None:
        run = _app(app_runs, fake, hand_made=False)
        container = run.container
        with scoped_session(container) as db:
            store_environment(db)
        _updates(container)
        assert _wait_until_it_acted(container) == STORE_ENVIRONMENT_ID

        with run.ended_at(container.agents(), "open_for_starts", behind=behind):
            with scoped_session(container):
                container.store_update_service().request_lift()
            container.store_updater()._wake()

        with run.on_its_own() as db:
            assert _update(db).lifted_at is None
            closed = db.get_one(AgentsEnvironment, STORE_ENVIRONMENT_ID)
            assert (closed.closed_for_starts_at is None) is behind
        after = _app(app_runs, fake, hand_made=False).container

        def is_lifted() -> bool:
            with scoped_session(after) as db:
                return _update(db).lifted_at is not None

        wait_until(is_lifted, "the lift")
        with scoped_session(after) as db:
            row = db.get_one(AgentsEnvironment, STORE_ENVIRONMENT_ID)
            assert row.closed_for_starts_at is None
            assert [lease.environment_id for lease in leases(db)] == [
                STORE_ENVIRONMENT_ID
            ]
            assert _update(db).act_code is StoreUpdateAct.RESET
