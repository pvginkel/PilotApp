"""The store's first sync call, which makes the copy of its environment: what it asks of
Agents, and what the store's turn keeps true behind that."""

import pytest
from dependency_injector import providers
from flask import Flask

from app.agents.calls import EnvironmentAnswer
from app.database import scoped_session
from app.exceptions import AuthorizationException
from app.models import Environment
from app.services.container import ServiceContainer
from app.services.controller_problems import ControllerUnreachable
from app.services.environment_store import store_turn
from app.services.sync_service import SyncService
from tests.support.agents import no_answer, unanswered
from tests.support.environments import names_the_store, store_environment
from tests.support.fake_controller import ControllerClient, ServedFakeController
from tests.support.fake_sidecar import SYNC_TOKEN
from tests.support.locks import in_thread, lock_waits
from tests.support.supervisor import wait_until

BEARER = f"Bearer {SYNC_TOKEN}"

SETTING_STORE = "example-store-2"
"""The store `STORE_ENVIRONMENT_ID` names, the record naming none."""


def _sync(container: ServiceContainer) -> SyncService:
    service: SyncService = container.sync_service()
    return service


class TestTheFirstCallOfAStore:
    """The store's first call, for whose copy Agents is asked between two transactions,
    on commits that are real, so that the ask holds up no switch. What the store's turn
    is to keep true is read again behind it."""

    @pytest.fixture
    def by_setting(
        self,
        committed_app: Flask,
        committed_controller_client: ControllerClient,
        fake_controller: ServedFakeController,
    ) -> ServiceContainer:
        """The container of an app whose store is the setting's, in the fleet, with no
        copy yet."""
        container: ServiceContainer = committed_app.container
        settings = container.app_config().model_copy(
            update={"controller_url": fake_controller.url, "sync_token": SYNC_TOKEN}
        )
        container.app_config.override(providers.Object(settings))
        names_the_store(container, SETTING_STORE)
        fake_controller.add_environment(SETTING_STORE, name="Store", status="running")
        return container

    def test_it_makes_the_copy_and_holds_the_switch_from_then_on(
        self, by_setting: ServiceContainer
    ) -> None:
        def switch() -> None:
            with by_setting.session_maker()() as db:
                store_turn(db, switch=True)

        with scoped_session(by_setting) as db:
            _sync(by_setting).admit(BEARER, SETTING_STORE, "2")
            assert db.get_one(Environment, SETTING_STORE).name == "Store"
            switched = in_thread(switch)
            wait_until(lambda: lock_waits(by_setting) == 1, "the switch waiting")

        switched.result()

    def test_one_whose_store_was_replaced_while_agents_was_asked_is_refused(
        self, by_setting: ServiceContainer, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        agents = by_setting.agents()
        ask = agents.environment

        def replaced_meanwhile(env_id: str, *, afresh: bool) -> EnvironmentAnswer:
            with by_setting.session_maker()() as db:
                store_turn(db, switch=True)
                store_environment(db)
                db.commit()
            answer: EnvironmentAnswer = ask(env_id, afresh=afresh)
            return answer

        monkeypatch.setattr(agents, "environment", replaced_meanwhile)

        with (
            pytest.raises(AuthorizationException, match="not the store's"),
            scoped_session(by_setting),
        ):
            _sync(by_setting).admit(BEARER, SETTING_STORE, "2")

        with scoped_session(by_setting) as db:
            assert db.get(Environment, SETTING_STORE) is None

    @no_answer
    def test_one_that_agents_does_not_answer_fails_and_the_next_goes_through(
        self, by_setting: ServiceContainer, arrived: bool
    ) -> None:
        with unanswered(by_setting, "environment", arrived=arrived):
            with pytest.raises(ControllerUnreachable), scoped_session(by_setting):
                _sync(by_setting).admit(BEARER, SETTING_STORE, "2")
        with scoped_session(by_setting) as db:
            assert db.get(Environment, SETTING_STORE) is None

        with scoped_session(by_setting) as db:
            _sync(by_setting).admit(BEARER, SETTING_STORE, "2")
            assert db.get_one(Environment, SETTING_STORE).name == "Store"
