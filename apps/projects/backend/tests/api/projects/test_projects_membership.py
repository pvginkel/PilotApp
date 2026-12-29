"""/api/projects/ui/projects: what a person changes of a project's membership (F4.1, F5,
F6, F127, F128)."""

import uuid

import pytest
from flask.testing import FlaskClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import ProjectMember, User
from app.services.container import ServiceContainer
from tests.api.projects.support import PROJECTS, _adopted, _make, _sign_in


def _open_memberships(session: Session, project_id: uuid.UUID, person: User) -> int:
    return len(
        session.scalars(
            select(ProjectMember).where(
                ProjectMember.project_id == project_id,
                ProjectMember.user_id == person.id,
                ProjectMember.left_at.is_(None),
            )
        ).all()
    )


@pytest.mark.usefixtures("person")
class TestJoinProject:
    def test_joining_answers_the_head_with_the_caller_a_member(
        self,
        client: FlaskClient,
        container: ServiceContainer,
        session: Session,
        person: User,
    ) -> None:
        container.test_data_service().person("ben", "Ben Example")
        recipes = _make(container, name="Recipe box", members=["ben"])
        _sign_in(client)

        response = client.post(f"{PROJECTS}/{recipes}/membership")

        assert response.status_code == 201
        body = response.get_json()
        assert body["member"] is True
        assert [member["handle"] for member in body["members"]] == ["ben", "ada"]
        assert body["creator"]["handle"] == "ben"
        assert _open_memberships(session, recipes, person) == 1

    def test_a_member_joining_again_is_a_conflict(
        self, client: FlaskClient, container: ServiceContainer
    ) -> None:
        recipes = _make(container, name="Recipe box")
        _sign_in(client)

        response = client.post(f"{PROJECTS}/{recipes}/membership")

        assert response.status_code == 409
        assert response.get_json()["error"] == (
            "Cannot join Recipe box because you are a member already"
        )

    def test_an_archived_project_is_a_conflict(
        self, client: FlaskClient, container: ServiceContainer
    ) -> None:
        container.test_data_service().person("ben", "Ben Example")
        recipes = _make(container, name="Recipe box", members=["ben"], archived=True)
        _sign_in(client)

        assert client.post(f"{PROJECTS}/{recipes}/membership").status_code == 409

    def test_an_adopted_project_is_a_conflict(
        self, client: FlaskClient, container: ServiceContainer, service_user: User
    ) -> None:
        """DB 584: it has no member."""
        adopted = _adopted(container)
        _sign_in(client)

        response = client.post(f"{PROJECTS}/{adopted}/membership")

        assert response.status_code == 409
        assert response.get_json()["error"] == (
            "Cannot join The first menus because it is adopted, and an adopted"
            " project stays as it was born"
        )

    def test_a_caller_without_a_handle_is_a_conflict(
        self, client: FlaskClient, container: ServiceContainer
    ) -> None:
        recipes = _make(container, name="Recipe box")
        _sign_in(client, subject="subject-newcomer")

        response = client.post(f"{PROJECTS}/{recipes}/membership")

        assert response.status_code == 409
        assert response.get_json()["error"] == (
            "Cannot join Recipe box because you have not chosen your handle yet"
        )

    def test_an_unknown_project_is_not_found(self, client: FlaskClient) -> None:
        _sign_in(client)

        response = client.post(f"{PROJECTS}/{uuid.uuid4()}/membership")

        assert response.status_code == 404

    def test_without_editor_it_is_refused(
        self, client: FlaskClient, container: ServiceContainer
    ) -> None:
        recipes = _make(container, name="Recipe box")
        _sign_in(client, roles=())

        assert client.post(f"{PROJECTS}/{recipes}/membership").status_code == 403

    def test_without_a_token_it_is_unauthenticated(
        self, oidc_client: FlaskClient
    ) -> None:
        response = oidc_client.post(f"{PROJECTS}/{uuid.uuid4()}/membership")

        assert response.status_code == 401


@pytest.mark.usefixtures("person")
class TestLeaveProject:
    def test_leaving_answers_the_head_with_the_caller_no_member(
        self,
        client: FlaskClient,
        container: ServiceContainer,
        session: Session,
        person: User,
    ) -> None:
        container.test_data_service().person("ben", "Ben Example")
        recipes = _make(container, name="Recipe box", members=["ben", "ada"])
        _sign_in(client)

        response = client.delete(f"{PROJECTS}/{recipes}/membership")

        assert response.status_code == 200
        body = response.get_json()
        assert body["member"] is False
        assert [member["handle"] for member in body["members"]] == ["ben"]
        assert body["creator"]["handle"] == "ben"
        assert _open_memberships(session, recipes, person) == 0

    def test_the_creator_leaving_is_still_named_with_their_own_slot(
        self, client: FlaskClient, container: ServiceContainer
    ) -> None:
        container.test_data_service().person("ben", "Ben Example")
        recipes = _make(container, name="Recipe box", members=["ada", "ben"])
        _sign_in(client)

        response = client.delete(f"{PROJECTS}/{recipes}/membership")

        assert response.status_code == 200
        body = response.get_json()
        assert [member["handle"] for member in body["members"]] == ["ben"]
        assert body["creator"] == {
            "handle": "ada",
            "name": "Ada Example",
            "initials": "AE",
            "avatar_slot": 1,
        }

    def test_a_person_who_is_no_member_leaving_is_a_conflict(
        self, client: FlaskClient, container: ServiceContainer
    ) -> None:
        container.test_data_service().person("ben", "Ben Example")
        recipes = _make(container, name="Recipe box", members=["ben"])
        _sign_in(client)

        response = client.delete(f"{PROJECTS}/{recipes}/membership")

        assert response.status_code == 409
        assert response.get_json()["error"] == (
            "Cannot leave Recipe box because you are no member"
        )

    def test_an_archived_project_is_a_conflict(
        self, client: FlaskClient, container: ServiceContainer
    ) -> None:
        recipes = _make(container, name="Recipe box", archived=True)
        _sign_in(client)

        assert client.delete(f"{PROJECTS}/{recipes}/membership").status_code == 409

    def test_a_caller_without_a_handle_is_a_conflict(
        self, client: FlaskClient, container: ServiceContainer
    ) -> None:
        recipes = _make(container, name="Recipe box")
        _sign_in(client, subject="subject-newcomer")

        response = client.delete(f"{PROJECTS}/{recipes}/membership")

        assert response.status_code == 409
        assert response.get_json()["error"] == (
            "Cannot leave Recipe box because you have not chosen your handle yet"
        )

    def test_an_unknown_project_is_not_found(self, client: FlaskClient) -> None:
        _sign_in(client)

        response = client.delete(f"{PROJECTS}/{uuid.uuid4()}/membership")

        assert response.status_code == 404

    def test_without_editor_it_is_refused(
        self, client: FlaskClient, container: ServiceContainer
    ) -> None:
        recipes = _make(container, name="Recipe box")
        _sign_in(client, roles=())

        assert client.delete(f"{PROJECTS}/{recipes}/membership").status_code == 403

    def test_without_a_token_it_is_unauthenticated(
        self, oidc_client: FlaskClient
    ) -> None:
        response = oidc_client.delete(f"{PROJECTS}/{uuid.uuid4()}/membership")

        assert response.status_code == 401
