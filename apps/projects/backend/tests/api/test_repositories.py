"""/api/projects/repositories: where each repository of the fleet sits, read from the
controller at each call, with its find (F173.3)."""

from collections.abc import Iterator

import pytest
from dependency_injector import providers
from flask.testing import FlaskClient

from app.agents.repository_index_service import RepositoryIndexService
from app.models import User
from app.services.container import ServiceContainer
from app.services.controller_outage import ControllerOutage
from tests.support.agents import no_answer, unanswered
from tests.support.fake_controller import ControllerClient, ServedFakeController
from tests.support.sign_in import sign_in

REPOSITORIES = "/api/projects/repositories"


@pytest.fixture
def configured(
    container: ServiceContainer,
    controller_outage: ControllerOutage,
    controller_client: ControllerClient,
) -> Iterator[None]:
    """The route's index on a controller configured, the fake one, on an
    outage of the test's own."""
    container.repository_index_service.override(
        providers.Factory(
            RepositoryIndexService,
            controller_environments=container.controller_environments.provider,
            controller_configured=True,
        )
    )
    try:
        yield
    finally:
        container.repository_index_service.reset_last_overriding()


@pytest.fixture
def fleet(fake_controller: ServedFakeController) -> ServedFakeController:
    """Two environments of RecipeBox, one of them cloning its spec repo, and
    one of the spec repo itself; and one the controller cannot read."""
    fake_controller.add_environment(
        "env-1",
        name="RecipeBox-1",
        repo="example/RecipeBox",
        status="running",
        managed_by="pilot",
        extras=[
            {
                "url": "git@github.com:example/RecipeBoxSpecs.git",
                "dir": "/work/RecipeBoxSpecs",
                "shared": True,
            }
        ],
    )
    fake_controller.add_environment("env-2", repo="example/RecipeBoxSpecs")
    fake_controller.add_environment("env-3", repo="example/Ledger")
    fake_controller.unprojectable("env-3")
    return fake_controller


@pytest.mark.usefixtures("configured")
class TestGetRepositoryIndex:
    def test_it_answers_every_repository_with_the_environments_that_hold_it(
        self, client: FlaskClient, fleet: ServedFakeController
    ) -> None:
        response = client.get(REPOSITORIES)

        assert response.status_code == 200
        assert response.get_json() == {
            "repositories": [
                {
                    "repo": "example/RecipeBox",
                    "holders": [
                        {
                            "repo": "example/RecipeBox",
                            "own": True,
                            "environments": [
                                {
                                    "env_id": "env-1",
                                    "name": "RecipeBox-1",
                                    "status": "running",
                                    "managed_by": "pilot",
                                    "dir": "/work/RecipeBox",
                                    "shared": False,
                                }
                            ],
                        }
                    ],
                },
                {
                    "repo": "example/RecipeBoxSpecs",
                    "holders": [
                        {
                            "repo": "example/RecipeBoxSpecs",
                            "own": True,
                            "environments": [
                                {
                                    "env_id": "env-2",
                                    "name": None,
                                    "status": "stopped",
                                    "managed_by": None,
                                    "dir": "/work/RecipeBoxSpecs",
                                    "shared": False,
                                }
                            ],
                        },
                        {
                            "repo": "example/RecipeBox",
                            "own": False,
                            "environments": [
                                {
                                    "env_id": "env-1",
                                    "name": "RecipeBox-1",
                                    "status": "running",
                                    "managed_by": "pilot",
                                    "dir": "/work/RecipeBoxSpecs",
                                    "shared": True,
                                }
                            ],
                        },
                    ],
                },
            ],
            "unprojectable": ["env-3"],
        }

    @pytest.mark.parametrize(
        ("q", "found"),
        [
            ("SPECS", ["example/RecipeBoxSpecs"]),
            ("example/recipe", ["example/RecipeBox", "example/RecipeBoxSpecs"]),
            ("nothing", []),
        ],
    )
    def test_q_keeps_the_repositories_whose_name_holds_it(
        self,
        client: FlaskClient,
        fleet: ServedFakeController,
        q: str,
        found: list[str],
    ) -> None:
        response = client.get(REPOSITORIES, query_string={"q": q})

        assert response.status_code == 200
        body = response.get_json()
        assert [entry["repo"] for entry in body["repositories"]] == found
        assert body["unprojectable"] == ["env-3"]

    def test_the_service_user_reads_it(
        self, client: FlaskClient, fleet: ServedFakeController, service_user: User
    ) -> None:
        sign_in(client, service_user.subject)

        response = client.get(REPOSITORIES)

        assert response.status_code == 200
        assert len(response.get_json()["repositories"]) == 2

    def test_a_controller_that_does_not_answer_fails_it_with_the_reason(
        self,
        client: FlaskClient,
        fleet: ServedFakeController,
        controller_outage: ControllerOutage,
    ) -> None:
        fleet.outage(answer="ingress")

        response = client.get(REPOSITORIES)

        assert response.status_code == 502
        body = response.get_json()
        assert body["code"] == "EXTERNAL_SERVICE_ERROR"
        assert body["error"].startswith(
            "Cannot list the controller's environments because external "
            "service failed: the controller did not answer"
        )
        assert controller_outage.holds

    @no_answer
    def test_one_that_agents_does_not_answer_fails_it_too(
        self,
        client: FlaskClient,
        container: ServiceContainer,
        fleet: ServedFakeController,
        arrived: bool,
    ) -> None:
        with unanswered(container, "repository_index", arrived=arrived):
            response = client.get(REPOSITORIES)

        assert response.status_code == 502
        assert response.get_json()["code"] == "EXTERNAL_SERVICE_ERROR"

    def test_without_editor_it_is_refused(self, client: FlaskClient) -> None:
        sign_in(client, "someone", roles=[])

        assert client.get(REPOSITORIES).status_code == 403


class TestGetRepositoryIndexUnconfigured:
    def test_with_no_controller_configured_it_refuses_saying_so(
        self, client: FlaskClient
    ) -> None:
        response = client.get(REPOSITORIES)

        assert response.status_code == 409
        assert response.get_json()["error"] == (
            "Cannot read the index of the fleet's repositories because no "
            "controller is configured"
        )

    def test_without_a_token_it_is_unauthenticated(
        self, oidc_client: FlaskClient
    ) -> None:
        assert oidc_client.get(REPOSITORIES).status_code == 401
