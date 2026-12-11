"""/api/environments: the fleet's environments as Pilot last read them
(F176.3, F177.12), Pilot's start of one for a person (F183.1, F176.7,
F177.6) and an environment's folders (F176.6)."""

import threading
from collections.abc import Generator
from datetime import datetime

import pytest
from flask import Flask
from flask.testing import FlaskClient

from app.services.container import ServiceContainer
from app.services.controller_client import ControllerClient, ControllerEnvironment
from app.services.environment_person_start import UNANSWERED
from app.services.fleet_view import FleetView
from tests.support.environments import ENV, committed_column
from tests.support.fake_controller import ServedFakeController
from tests.support.supervisor import wait_until

ENVIRONMENTS = "/api/environments"
START = f"{ENVIRONMENTS}/{ENV}/start"
FOLDERS = f"{ENVIRONMENTS}/{ENV}/folders"


def _refused(client: FlaskClient) -> None:
    client.post("/api/testing/auth/session", json={"subject": "someone", "roles": []})


def _answer(state: str, **failure: str) -> dict[str, str | None]:
    return {
        "env_id": ENV,
        "state": state,
        "reason": None,
        "status": None,
        "title": None,
        "detail": None,
    } | failure


@pytest.fixture
def fleet_view(container: ServiceContainer) -> Generator[FleetView]:
    """The container's view, built afresh for the test: the singleton keeps
    what an earlier test's list gave it."""
    container.fleet_view.reset()
    yield container.fleet_view()
    container.fleet_view.reset()


class TestGetEnvironments:
    def test_it_answers_the_fleet_as_pilot_last_read_it(
        self,
        client: FlaskClient,
        fleet_view: FleetView,
        controller_client: ControllerClient,
        fake_controller: ServedFakeController,
    ) -> None:
        fake_controller.add_environment(
            ENV, name="RecipeBox-2", repo="example/RecipeBox", managed_by="pilot"
        )
        listed = controller_client.list_environments().items
        fleet_view.listed([e for e in listed if isinstance(e, ControllerEnvironment)])

        response = client.get(ENVIRONMENTS)

        assert response.status_code == 200
        assert response.get_json() == {
            "read": True,
            "environments": [
                {
                    "env_id": ENV,
                    "name": "RecipeBox-2",
                    "repo": "example/RecipeBox",
                    "ref": "main",
                    "profile": "default",
                    "managed_by": "pilot",
                    "status": "stopped",
                    "mode": "normal",
                    "status_reason": None,
                    "issues": [],
                    "setup": None,
                    "ports": [],
                    "services": [],
                }
            ],
        }

    def test_before_pilots_first_read_it_answers_nothing_read(
        self, client: FlaskClient, fleet_view: FleetView
    ) -> None:
        response = client.get(ENVIRONMENTS)

        assert response.status_code == 200
        assert response.get_json() == {"read": False, "environments": []}

    def test_without_editor_it_is_refused(self, client: FlaskClient) -> None:
        _refused(client)

        assert client.get(ENVIRONMENTS).status_code == 403

    def test_without_a_token_it_is_unauthenticated(
        self, oidc_client: FlaskClient
    ) -> None:
        assert oidc_client.get(ENVIRONMENTS).status_code == 401


def _start_ended() -> None:
    """Wait until no start's thread runs: the test's database outlives it."""
    wait_until(
        lambda: (
            not any(
                thread.name.startswith("person-start-")
                for thread in threading.enumerate()
            )
        ),
        "the start's end",
    )


class TestStartEnvironment:
    def test_one_found_running_is_answered_running_and_its_use_stamped(
        self,
        committed_app: Flask,
        committed_controller_client: ControllerClient,
        fake_controller: ServedFakeController,
    ) -> None:
        fake_controller.add_environment(ENV, status="running")

        response = committed_app.test_client().post(START)

        assert response.status_code == 200
        assert response.get_json() == _answer("running")
        stamped = committed_column(committed_app.container, "started_for_person_at")
        assert isinstance(stamped, datetime)
        assert committed_column(committed_app.container, "server_started_at") is None
        _start_ended()

    def test_one_stopped_is_answered_once_kubecoder_accepted_it(
        self,
        committed_app: Flask,
        committed_controller_client: ControllerClient,
        fake_controller: ServedFakeController,
    ) -> None:
        fake_controller.add_environment(ENV, status="stopped")
        fake_controller.settle_starts(ENV, None)

        response = committed_app.test_client().post(START)

        assert response.status_code == 200
        assert response.get_json() == _answer("accepted")
        fake_controller.set_status(ENV, "running")
        _start_ended()

    def test_one_refused_is_answered_failed_with_the_refusal(
        self,
        committed_app: Flask,
        committed_controller_client: ControllerClient,
        fake_controller: ServedFakeController,
    ) -> None:
        cap = "node example-node is at its environment limit"
        fake_controller.add_environment(ENV, status="stopped")
        fake_controller.capped()

        response = committed_app.test_client().post(START)

        assert response.status_code == 200
        assert response.get_json() == _answer("failed", reason=cap, title=cap)
        _start_ended()

    def test_while_the_controller_does_not_answer_it_is_answered_failed_at_once(
        self,
        committed_app: Flask,
        committed_controller_client: ControllerClient,
        fake_controller: ServedFakeController,
    ) -> None:
        fake_controller.add_environment(ENV, status="stopped")
        committed_app.container.controller_outage().call_unanswered()

        response = committed_app.test_client().post(START)

        assert response.status_code == 200
        assert response.get_json() == _answer("failed", reason=UNANSWERED)

    def test_without_editor_it_is_refused(
        self, client: FlaskClient, fake_controller: ServedFakeController
    ) -> None:
        _refused(client)

        assert client.post(START).status_code == 403
        assert fake_controller.calls == []

    def test_without_a_token_it_is_unauthenticated(
        self, oidc_client: FlaskClient
    ) -> None:
        assert oidc_client.post(START).status_code == 401


class TestGetEnvironmentFolders:
    def test_it_answers_the_folders_of_one_running(
        self,
        client: FlaskClient,
        controller_client: ControllerClient,
        fake_controller: ServedFakeController,
    ) -> None:
        fake_controller.add_environment(ENV, repo="example/RecipeBox", status="running")
        fake_controller.set_folders(ENV, ["RecipeBox", "RecipeBoxSpecs"])

        response = client.get(FOLDERS)

        assert response.status_code == 200
        assert response.get_json() == {
            "folders": ["/work/RecipeBox", "/work/RecipeBoxSpecs"],
            "reason": None,
            "detail": None,
        }

    def test_a_failed_read_is_answered_with_the_controllers_words(
        self,
        client: FlaskClient,
        controller_client: ControllerClient,
        fake_controller: ServedFakeController,
    ) -> None:
        fake_controller.add_environment(ENV, status="stopped")

        response = client.get(FOLDERS)

        assert response.status_code == 200
        assert response.get_json() == {
            "folders": None,
            "reason": f"{ENV} is stopped, not running",
            "detail": None,
        }

    def test_without_editor_it_is_refused(self, client: FlaskClient) -> None:
        _refused(client)

        assert client.get(FOLDERS).status_code == 403

    def test_without_a_token_it_is_unauthenticated(
        self, oidc_client: FlaskClient
    ) -> None:
        assert oidc_client.get(FOLDERS).status_code == 401
