"""The projects as a service reads them, beside what the same record says at the address
that the old set of tools calls."""

import uuid
from typing import Any

import pytest
from flask import Flask
from flask.testing import FlaskClient
from sqlalchemy.orm import Session

from app.database import scoped_session
from app.models import Environment, User
from app.services.container import ServiceContainer
from tests.api.projects.support import BASE_URL, _adopted, _make, _running
from tests.conftest_infrastructure import wait_for_the_sign_in_check
from tests.support.core import OwnCore, RunningCore
from tests.support.people import put_person

LIST = "/api/projects/list"

OLD_LIST = "/api/projects/projects"


def _listed(client: FlaskClient, **asked: Any) -> list[dict[str, Any]]:
    answer = client.get(LIST, **asked)
    assert answer.status_code == 200
    projects: list[dict[str, Any]] = answer.get_json()["projects"]
    return projects


@pytest.fixture
def projects(
    container: ServiceContainer,
    session: Session,
    environment: Environment,
    person: User,
    service_user: User,
) -> dict[str, uuid.UUID]:
    """One of each state, in the order they were made, one of them archived and the
    adopted one too."""
    put_person(container, "ben", "Ben Example")
    made = {
        "draft": _make(container, state="draft"),
        "running": _make(container, name="Recipe box"),
        "idle": _make(container, name="Bike log", members=["ben"]),
        "finished": _make(container, name="Fair stand", state="finished"),
        "archived": _make(container, name="Photo album", archived=True),
        "adopted": _adopted(container),
    }
    _running(container, session, made["running"], environment, "Refine the cards")
    session.commit()
    return made


class TestListProjects:
    def test_every_project_but_the_archived(
        self, client: FlaskClient, projects: dict[str, uuid.UUID]
    ) -> None:
        listed = _listed(client)

        assert [
            (row["id"], row["name"], row["state"], row["status"]) for row in listed
        ] == [
            (str(projects["draft"]), None, "draft", None),
            (str(projects["running"]), "Recipe box", "open", "running"),
            (str(projects["idle"]), "Bike log", "open", "idle"),
            (str(projects["finished"]), "Fair stand", "finished", None),
        ]

    def test_the_archived_alone(
        self, client: FlaskClient, projects: dict[str, uuid.UUID]
    ) -> None:
        listed = _listed(client, query_string={"archived": "true"})

        assert [(row["id"], row["state"], row["status"]) for row in listed] == [
            (str(projects["archived"]), "open", "idle"),
            (str(projects["adopted"]), "adopted", None),
        ]

    @pytest.mark.parametrize("archived", ["true", "false"])
    def test_all_that_the_old_tool_says_can_be_said_from_it(
        self,
        client: FlaskClient,
        projects: dict[str, uuid.UUID],
        archived: str,
    ) -> None:
        old = client.get(OLD_LIST, query_string={"archived": archived}).get_json()

        listed = _listed(client, query_string={"archived": archived})

        # And its link beside it, and nothing of who is asking.
        assert listed == [
            {
                "id": row["id"],
                "link": f"{BASE_URL}/projects/{row['address']}",
                "folder": row["address"],
                "name": row["name"],
                "state": row["state"],
                "status": row["status"],
            }
            for row in old["projects"]
        ]
        assert listed

    def test_what_names_a_project_here_names_it_to_the_next_call(
        self,
        client: FlaskClient,
        container: ServiceContainer,
        projects: dict[str, uuid.UUID],
    ) -> None:
        for row in _listed(client):
            for name in (row["id"], row["link"], row["folder"]):
                assert str(container.project_service().at_address(name).id) == row["id"]

    def test_two_services_get_the_same(
        self,
        oidc_client: FlaskClient,
        core: RunningCore,
        projects: dict[str, uuid.UUID],
    ) -> None:
        fleets, ferrys = (
            _listed(
                oidc_client,
                headers={"Authorization": f"Bearer {core.service_token(service)}"},
            )
            for service in ("subject-fleet", "the-ferry")
        )

        assert fleets == ferrys
        assert len(fleets) == 4

    def test_it_asks_core_nothing_about_who_calls(
        self, own_core: OwnCore, app_of_own_core: Flask
    ) -> None:
        core = own_core.start(own_core.database())
        app = app_of_own_core
        app.container.auth_service().startup()
        wait_for_the_sign_in_check(app.container.auth_service())
        with scoped_session(app.container):
            put_person(app.container, "ada", "Ada Example")
            made = _make(app.container, name="Recipe box")
        token = core.service_token("the-ferry")
        own_core.stop()

        listed = _listed(
            app.test_client(), headers={"Authorization": f"Bearer {token}"}
        )

        assert [row["id"] for row in listed] == [str(made)]

    def test_a_value_that_it_does_not_take_is_refused_in_words(
        self, client: FlaskClient
    ) -> None:
        answer = client.get(LIST, query_string={"archived": "maybe"})

        assert answer.status_code == 400
        body = answer.get_json()
        assert body["code"] == "VALIDATION_FAILED"
        assert body["error"] == (
            "archived: Input should be a valid boolean, unable to interpret input"
        )
