"""/api/projects/ui/environments: the fleet's environments as Pilot last read them
(F176.3, F177.12), Pilot's start of one for a person (F183.1, F176.7,
F177.6), an environment's folders (F176.6), the Environments popup's acts and
Create's repositories (F177.6, F177.7, F177.10, F177.11) and the facts of
Pilot's warnings (F177.9)."""

import threading
from collections.abc import Generator
from datetime import datetime

import pytest
from flask import Flask
from flask.testing import FlaskClient
from sqlalchemy.orm import Session

from app.agents.calls import UNANSWERED
from app.agents.controller_shapes import ControllerEnvironment, EnvironmentStatus
from app.agents.fleet_view import FleetView
from app.database import scoped_session
from app.models import Project
from app.models.reference import SessionState
from app.services.container import ServiceContainer
from tests.support.agents import no_answer, unanswered
from tests.support.environments import (
    ENV,
    agent_session,
    committed_column,
    environment_copy,
    invented_project,
    pool_environment,
    store_environment,
)
from tests.support.fake_controller import ControllerClient, ServedFakeController
from tests.support.sign_in import sign_in
from tests.support.supervisor import wait_until

ENVIRONMENTS = "/api/projects/ui/environments"
START = f"{ENVIRONMENTS}/{ENV}/start"
FOLDERS = f"{ENVIRONMENTS}/{ENV}/folders"


def _refused(client: FlaskClient) -> None:
    sign_in(client, "someone", roles=[])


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
        listed = controller_client.environments.list_environments().items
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
                    "editor": {"state": "none", "opens": None},
                }
            ],
        }

    def test_it_answers_each_editors_state_and_what_it_opens_and_nothing_else(
        self,
        client: FlaskClient,
        fleet_view: FleetView,
        controller_client: ControllerClient,
        fake_controller: ServedFakeController,
    ) -> None:
        """Its address in the cluster and its token stay off the browser, and
        the backend asks for no token (F193.2, F193.4)."""
        fake_controller.add_environment(ENV, status="running")
        fake_controller.set_editor(
            ENV, address="10.42.3.17:44558", token="an-editor-token"
        )
        listed = controller_client.environments.list_environments().items
        fleet_view.listed([e for e in listed if isinstance(e, ControllerEnvironment)])

        response = client.get(ENVIRONMENTS)

        (environment,) = response.get_json()["environments"]
        assert environment["editor"] == {"state": "running", "opens": "/work/Example"}
        assert "10.42.3.17" not in response.text
        assert "an-editor-token" not in response.text
        assert fake_controller.calls == ["GET /environments"]

    def test_before_pilots_first_read_it_answers_nothing_read(
        self, client: FlaskClient, fleet_view: FleetView
    ) -> None:
        response = client.get(ENVIRONMENTS)

        assert response.status_code == 200
        assert response.get_json() == {"read": False, "environments": []}

    @no_answer
    def test_one_that_agents_does_not_answer_fails_as_a_call_without_an_answer(
        self,
        client: FlaskClient,
        container: ServiceContainer,
        fleet_view: FleetView,
        arrived: bool,
    ) -> None:
        with unanswered(container, "fleet", arrived=arrived):
            assert client.get(ENVIRONMENTS).status_code == 502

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

    @pytest.mark.parametrize("refused", [False, True])
    def test_it_is_a_touch_of_pilots_whatever_comes_of_the_start(
        self,
        committed_app: Flask,
        committed_controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        refused: bool,
    ) -> None:
        """The record has a copy of the environment from then on, by its name."""
        fake_controller.add_environment(ENV, name="RecipeBox-2", status="stopped")
        if refused:
            fake_controller.capped()

        committed_app.test_client().post(START)

        _start_ended()
        with scoped_session(committed_app.container) as db:
            copy = environment_copy(db)
            assert copy is not None and copy.name == "RecipeBox-2"

    def test_one_that_kubecoder_has_not_leaves_no_copy(
        self,
        committed_app: Flask,
        committed_controller_client: ControllerClient,
    ) -> None:
        response = committed_app.test_client().post(START)

        assert response.get_json()["state"] == "failed"
        with scoped_session(committed_app.container) as db:
            assert environment_copy(db) is None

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

    @no_answer
    def test_one_that_agents_does_not_answer_is_answered_failed_and_can_be_asked_again(
        self,
        committed_app: Flask,
        committed_controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        arrived: bool,
    ) -> None:
        fake_controller.add_environment(ENV, status="stopped")
        client = committed_app.test_client()

        with unanswered(committed_app.container, "start_for_person", arrived=arrived):
            response = client.post(START)

        assert response.get_json() == _answer("failed", reason=UNANSWERED)
        _start_ended()
        committed_app.container.controller_outage().probe_answered()
        again = client.post(START)
        _start_ended()

        assert again.get_json()["state"] in ("accepted", "running")
        assert fake_controller.environment(ENV).status == "running"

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
    @pytest.mark.parametrize("status", ["running", "stopped"])
    def test_it_answers_the_folders_whatever_its_status(
        self,
        client: FlaskClient,
        controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        status: EnvironmentStatus,
    ) -> None:
        fake_controller.add_environment(ENV, repo="example/RecipeBox", status=status)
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
        response = client.get(FOLDERS)

        assert response.status_code == 200
        assert response.get_json() == {
            "folders": None,
            "reason": f"environment {ENV!r} not found",
            "detail": None,
        }

    def test_without_editor_it_is_refused(self, client: FlaskClient) -> None:
        _refused(client)

        assert client.get(FOLDERS).status_code == 403

    def test_without_a_token_it_is_unauthenticated(
        self, oidc_client: FlaskClient
    ) -> None:
        assert oidc_client.get(FOLDERS).status_code == 401


DONE = {"done": True, "reason": None, "detail": None}

_ACTS = [
    ("post", f"{ENVIRONMENTS}/{ENV}/stop", "running", "stopped"),
    ("post", f"{ENVIRONMENTS}/{ENV}/kill", "starting", "stopped"),
    ("post", f"{ENVIRONMENTS}/{ENV}/restart", "running", "running"),
    ("post", f"{ENVIRONMENTS}/{ENV}/reset", "stopped", "running"),
]


class TestActs:
    @pytest.mark.parametrize(
        ("method", "path", "status", "after"),
        _ACTS,
        ids=["stop", "kill", "restart", "reset"],
    )
    def test_an_act_is_passed_to_the_controller_and_answered_done(
        self,
        client: FlaskClient,
        controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        method: str,
        path: str,
        status: EnvironmentStatus,
        after: str,
    ) -> None:
        fake_controller.add_environment(ENV, status=status)

        response = getattr(client, method)(path)

        assert response.status_code == 200
        assert response.get_json() == DONE
        assert fake_controller.environment(ENV).status == after
        assert f"POST {path.removeprefix('/api/projects/ui')}" in fake_controller.calls

    def test_a_refusal_is_answered_with_the_controllers_words(
        self,
        client: FlaskClient,
        controller_client: ControllerClient,
        fake_controller: ServedFakeController,
    ) -> None:
        fake_controller.add_environment(ENV, status="stopped")

        response = client.post(f"{ENVIRONMENTS}/{ENV}/restart")

        assert response.status_code == 200
        assert response.get_json() == {
            "done": False,
            "reason": f"{ENV} is stopped, not running",
            "detail": None,
        }

    def test_delete_deletes_it_and_one_already_gone_is_done(
        self,
        client: FlaskClient,
        controller_client: ControllerClient,
        fake_controller: ServedFakeController,
    ) -> None:
        fake_controller.add_environment(ENV, status="stopped")

        assert client.delete(f"{ENVIRONMENTS}/{ENV}").get_json() == DONE
        assert client.delete(f"{ENVIRONMENTS}/{ENV}").get_json() == DONE
        assert fake_controller.calls.count(f"DELETE /environments/{ENV}") == 2

    def test_rename_sends_the_name_as_typed(
        self,
        client: FlaskClient,
        controller_client: ControllerClient,
        fake_controller: ServedFakeController,
    ) -> None:
        fake_controller.add_environment(ENV, status="running")

        response = client.post(
            f"{ENVIRONMENTS}/{ENV}/rename", json={"name": " RecipeBox-2 "}
        )

        assert response.get_json() == DONE
        assert fake_controller.environment(ENV).name == "RecipeBox-2"

    def test_a_rename_with_no_name_is_a_bad_request(
        self, client: FlaskClient, fake_controller: ServedFakeController
    ) -> None:
        response = client.post(f"{ENVIRONMENTS}/{ENV}/rename", json={})

        assert response.status_code == 400
        assert fake_controller.calls == []

    @pytest.mark.parametrize(
        ("method", "path"),
        [
            ("post", f"{ENVIRONMENTS}/{ENV}/stop"),
            ("post", f"{ENVIRONMENTS}/{ENV}/kill"),
            ("post", f"{ENVIRONMENTS}/{ENV}/restart"),
            ("post", f"{ENVIRONMENTS}/{ENV}/reset"),
            ("delete", f"{ENVIRONMENTS}/{ENV}"),
            ("post", f"{ENVIRONMENTS}/{ENV}/rename"),
            ("post", ENVIRONMENTS),
            ("get", f"{ENVIRONMENTS}/repositories"),
            ("get", f"{ENVIRONMENTS}/{ENV}/warnings"),
        ],
    )
    def test_without_editor_each_is_refused(
        self,
        client: FlaskClient,
        fake_controller: ServedFakeController,
        method: str,
        path: str,
    ) -> None:
        _refused(client)

        assert getattr(client, method)(path, json={}).status_code == 403
        assert fake_controller.calls == []

    @pytest.mark.parametrize(
        ("method", "path"),
        [
            ("post", f"{ENVIRONMENTS}/{ENV}/stop"),
            ("delete", f"{ENVIRONMENTS}/{ENV}"),
            ("post", ENVIRONMENTS),
            ("get", f"{ENVIRONMENTS}/repositories"),
            ("get", f"{ENVIRONMENTS}/{ENV}/warnings"),
        ],
    )
    def test_without_a_token_each_is_unauthenticated(
        self, oidc_client: FlaskClient, method: str, path: str
    ) -> None:
        assert getattr(oidc_client, method)(path, json={}).status_code == 401


class TestCreate:
    def test_it_answers_the_id_of_the_environment_created(
        self,
        client: FlaskClient,
        controller_client: ControllerClient,
        fake_controller: ServedFakeController,
    ) -> None:
        response = client.post(ENVIRONMENTS, json={"repo": "example/RecipeBox"})

        assert response.status_code == 200
        created = response.get_json()
        assert (created["reason"], created["detail"]) == (None, None)
        environment = fake_controller.environment(created["env_id"])
        assert (environment.repo, environment.managed_by) == ("example/RecipeBox", None)

    def test_a_refusal_is_answered_with_the_controllers_words(
        self,
        client: FlaskClient,
        controller_client: ControllerClient,
        fake_controller: ServedFakeController,
    ) -> None:
        fake_controller.not_whitelisted("elsewhere")

        response = client.post(ENVIRONMENTS, json={"repo": "elsewhere/RecipeBox"})

        assert response.status_code == 200
        assert response.get_json() == {
            "env_id": None,
            "reason": "namespace 'elsewhere' is not whitelisted",
            "detail": None,
        }

    def test_one_with_no_repository_is_a_bad_request(
        self, client: FlaskClient, fake_controller: ServedFakeController
    ) -> None:
        assert client.post(ENVIRONMENTS, json={}).status_code == 400
        assert fake_controller.calls == []


class TestGetRepositories:
    def test_with_no_text_it_answers_the_recent_ones(
        self,
        client: FlaskClient,
        controller_client: ControllerClient,
        fake_controller: ServedFakeController,
    ) -> None:
        fake_controller.recent_repositories(
            ["example/ShedMonitor", "example/RecipeBox"]
        )

        response = client.get(f"{ENVIRONMENTS}/repositories")

        assert response.status_code == 200
        assert response.get_json() == {
            "repositories": ["example/ShedMonitor", "example/RecipeBox"],
            "reason": None,
            "detail": None,
        }

    def test_with_text_it_answers_the_search(
        self,
        client: FlaskClient,
        controller_client: ControllerClient,
        fake_controller: ServedFakeController,
    ) -> None:
        fake_controller.repositories(["example/RecipeBox", "example/ShedMonitor"])

        response = client.get(
            f"{ENVIRONMENTS}/repositories", query_string={"q": "shed"}
        )

        assert response.get_json()["repositories"] == ["example/ShedMonitor"]

    def test_a_failed_read_is_answered_with_the_controllers_words(
        self,
        client: FlaskClient,
        controller_client: ControllerClient,
        fake_controller: ServedFakeController,
    ) -> None:
        fake_controller.github_unreachable()

        response = client.get(
            f"{ENVIRONMENTS}/repositories", query_string={"q": "shed"}
        )

        assert response.status_code == 200
        assert response.get_json() == {
            "repositories": None,
            "reason": "GitHub could not be reached",
            "detail": "no whitelisted namespace could be enumerated",
        }


class TestGetEnvironmentWarnings:
    def test_it_answers_the_warnings_facts_from_pilots_record(
        self,
        client: FlaskClient,
        session: Session,
        container: ServiceContainer,
        project: Project,
    ) -> None:
        store_environment(session, ENV, name="pilot-store")
        run = agent_session(session, project, SessionState.RUNNING)
        container.record_service().place_work(project, run, "A job")
        session.flush()

        response = client.get(f"{ENVIRONMENTS}/{ENV}/warnings")

        assert response.status_code == 200
        assert response.get_json() == {
            "running": ["A job"],
            "waiting": [],
            "store": True,
        }

    def test_a_turn_that_has_just_begun_is_there(self, committed_app: Flask) -> None:
        """On real commits: the list of the leases, Agents' answer and what the request
        itself reads each have a transaction of their own, and the request leaves none
        open to the next one on its thread."""
        container: ServiceContainer = committed_app.container
        with scoped_session(container) as db:
            project = invented_project(db)
            pool_environment(db, ENV)
            run = agent_session(db, project, SessionState.STARTING)
            container.record_service().place_work(project, run, "Renaming the badge")

        client = committed_app.test_client()
        answers = [client.get(f"{ENVIRONMENTS}/{ENV}/warnings") for _ in range(2)]

        named = {"running": ["Renaming the badge"], "waiting": [], "store": False}
        assert [answer.get_json() for answer in answers] == [named, named]

    @no_answer
    def test_with_no_answer_of_agents_the_read_fails(
        self, client: FlaskClient, container: ServiceContainer, arrived: bool
    ) -> None:
        """So the popup asks no question that leaves the warnings out."""
        with unanswered(container, "take_leases", arrived=arrived):
            response = client.get(f"{ENVIRONMENTS}/{ENV}/warnings")

        assert response.status_code == 502

    def test_one_pilot_never_touched_warns_of_nothing(
        self, client: FlaskClient
    ) -> None:
        response = client.get(f"{ENVIRONMENTS}/{ENV}/warnings")

        assert response.get_json() == {"running": [], "waiting": [], "store": False}
