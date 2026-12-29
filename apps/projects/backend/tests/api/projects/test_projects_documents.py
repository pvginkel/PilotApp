"""/api/projects/ui/projects: a project's draft, handbook and journal, and the answers
to the draft's asks in place (F47.4)."""

import uuid
from typing import Any

import pytest
from flask.testing import FlaskClient
from sqlalchemy.orm import Session

from app.models import Environment, Project
from app.models.reference import DocumentRole
from app.services.container import ServiceContainer
from tests.api.projects.support import BASE_URL, PROJECTS, _make, _sign_in
from tests.support.unrouted_requests import UnroutedRequests


@pytest.mark.usefixtures("person")
class TestGetProjectDocuments:
    """The project's draft, `project.md`, its handbook and its journal, read
    only."""

    def test_the_handbook_and_the_journal_born_at_create_read_empty_the_draft_its_name(
        self, client: FlaskClient, container: ServiceContainer, session: Session
    ) -> None:
        camp = _make(container, name="Camp")
        url = f"{BASE_URL}/projects/{session.get_one(Project, camp).slug}"
        _sign_in(client)

        handbook = client.get(f"{PROJECTS}/{camp}/handbook")
        journal = client.get(f"{PROJECTS}/{camp}/journal")
        draft = client.get(f"{PROJECTS}/{camp}/draft")

        assert (handbook.status_code, handbook.get_json()) == (
            200,
            {"link": f"{url}/handbook", "title": None, "body": [], "writing": False},
        )
        assert (journal.status_code, journal.get_json()) == (
            200,
            {"link": f"{url}/journal", "title": None, "body": [], "writing": False},
        )
        assert (draft.status_code, draft.get_json()) == (
            200,
            {"link": f"{url}/project", "title": "Camp", "body": [], "writing": False},
        )

    @pytest.mark.parametrize(
        ("document", "path"),
        [("draft", "project"), ("handbook", "handbook"), ("journal", "journal")],
    )
    def test_a_save_reads_as_drawn_while_pilot_writes_it(
        self,
        client: FlaskClient,
        container: ServiceContainer,
        session: Session,
        environment: Environment,
        document: str,
        path: str,
    ) -> None:
        camp = _make(container, name="Camp", environment_id=environment.id)
        container.test_data_service().save_project_document(
            camp, DocumentRole(document), "# Camp\n\nTwo tents.\n"
        )
        _sign_in(client)

        response = client.get(f"{PROJECTS}/{camp}/{document}")

        assert response.status_code == 200
        assert response.get_json() == {
            "link": f"{BASE_URL}/projects/{session.get_one(Project, camp).slug}/{path}",
            "title": "Camp",
            "body": [{"type": "prose", "markdown": "Two tents.", "section": None}],
            "writing": True,
        }

    @pytest.mark.parametrize("document", ["handbook", "journal"])
    def test_a_drafts_handbook_and_journal_are_not_found(
        self, client: FlaskClient, container: ServiceContainer, document: str
    ) -> None:
        draft = _make(container, state="draft")
        _sign_in(client)

        response = client.get(f"{PROJECTS}/{draft}/{document}")

        assert response.status_code == 404
        assert response.get_json()["error"] == (
            f"{document.capitalize()} of project {draft} was not found"
        )

    @pytest.mark.parametrize("document", ["draft", "handbook", "journal"])
    def test_an_unknown_project_is_not_found(
        self, client: FlaskClient, document: str
    ) -> None:
        _sign_in(client)
        unknown = uuid.uuid4()

        response = client.get(f"{PROJECTS}/{unknown}/{document}")

        assert response.status_code == 404
        assert response.get_json()["error"] == f"Project {unknown} was not found"

    @pytest.mark.parametrize("document", ["draft", "handbook", "journal"])
    def test_an_id_that_is_no_uuid_is_not_found(
        self,
        client: FlaskClient,
        unrouted_requests: UnroutedRequests,
        document: str,
    ) -> None:
        _sign_in(client)

        assert client.get(f"{PROJECTS}/camp/{document}").status_code == 404
        unrouted_requests.expect_no_id("camp")

    @pytest.mark.parametrize("document", ["draft", "handbook", "journal"])
    def test_without_editor_it_is_refused(
        self, client: FlaskClient, container: ServiceContainer, document: str
    ) -> None:
        camp = _make(container, name="Camp")
        _sign_in(client, roles=())

        assert client.get(f"{PROJECTS}/{camp}/{document}").status_code == 403

    @pytest.mark.parametrize("document", ["draft", "handbook", "journal"])
    def test_without_a_token_it_is_unauthenticated(
        self, oidc_client: FlaskClient, document: str
    ) -> None:
        response = oidc_client.get(f"{PROJECTS}/{uuid.uuid4()}/{document}")

        assert response.status_code == 401


DRAFT_ASKS = """---
title: Camp
---

```question id=Q1
default: The lake
```

```action id=A1
```
"""


def _drafted(container: ServiceContainer, environment: Environment) -> uuid.UUID:
    """A draft whose `project.md` Pilot wrote with two asks."""
    draft = _make(container, state="draft", environment_id=environment.id)
    container.test_data_service().save_project_document(
        draft, DocumentRole.DRAFT, DRAFT_ASKS
    )
    return draft


def _draft_block(client: FlaskClient, project_id: uuid.UUID, local_id: str) -> Any:
    body = client.get(f"{PROJECTS}/{project_id}/draft").get_json()["body"]
    return next(
        part["block"]
        for part in body
        if part["type"] == "block" and part["block"]["id"] == local_id
    )


@pytest.mark.usefixtures("person")
class TestAnswerDraftBlock:
    """A person's answer to the draft's ask, in place (F47.4)."""

    def test_the_answer_is_written_into_the_draft(
        self, client: FlaskClient, container: ServiceContainer, environment: Environment
    ) -> None:
        draft = _drafted(container, environment)
        _sign_in(client)

        response = client.post(
            f"{PROJECTS}/{draft}/draft/blocks/Q1/answer",
            json={"answer": "The forest", "note": "Shade."},
        )

        assert response.status_code == 204
        block = _draft_block(client, draft, "Q1")
        assert (
            block["answer"],
            block["by"]["handle"],
            block["via"],
            block["note"],
        ) == (
            "The forest",
            "ada",
            "app",
            "Shade.",
        )

    def test_past_create_project_md_takes_no_answer(
        self, client: FlaskClient, container: ServiceContainer
    ) -> None:
        camp = _make(container, name="Camp")
        _sign_in(client)

        response = client.post(
            f"{PROJECTS}/{camp}/draft/blocks/Q1/answer", json={"answer": "The lake"}
        )

        assert response.status_code == 409
        assert response.get_json()["error"].endswith(
            "because the project is no draft: its `project.md` takes no answer"
        )

    def test_an_unknown_project_or_ask_is_not_found(
        self, client: FlaskClient, container: ServiceContainer, environment: Environment
    ) -> None:
        draft = _drafted(container, environment)
        _sign_in(client)

        unknown = client.post(
            f"{PROJECTS}/{uuid.uuid4()}/draft/blocks/Q1/answer",
            json={"answer": "The lake"},
        )
        no_ask = client.post(
            f"{PROJECTS}/{draft}/draft/blocks/Q9/answer", json={"answer": "The lake"}
        )

        assert (unknown.status_code, no_ask.status_code) == (404, 404)

    def test_a_body_that_is_no_answer_is_refused(
        self, client: FlaskClient, container: ServiceContainer, environment: Environment
    ) -> None:
        draft = _drafted(container, environment)
        _sign_in(client)

        response = client.post(f"{PROJECTS}/{draft}/draft/blocks/Q1/answer", json={})

        assert response.status_code == 400

    def test_without_editor_it_is_refused(
        self, client: FlaskClient, container: ServiceContainer, environment: Environment
    ) -> None:
        draft = _drafted(container, environment)
        _sign_in(client, roles=())

        response = client.post(
            f"{PROJECTS}/{draft}/draft/blocks/Q1/answer", json={"answer": "The lake"}
        )

        assert response.status_code == 403

    def test_without_a_token_it_is_unauthenticated(
        self, oidc_client: FlaskClient
    ) -> None:
        response = oidc_client.post(
            f"{PROJECTS}/{uuid.uuid4()}/draft/blocks/Q1/answer",
            json={"answer": "The lake"},
        )

        assert response.status_code == 401


@pytest.mark.usefixtures("person")
class TestMarkDraftActionDone:
    """Done on the draft's action without options, in place (F47.4)."""

    def test_the_done_is_written_into_the_draft_with_the_paste_back(
        self, client: FlaskClient, container: ServiceContainer, environment: Environment
    ) -> None:
        draft = _drafted(container, environment)
        _sign_in(client)

        response = client.post(
            f"{PROJECTS}/{draft}/draft/blocks/A1/done", json={"note": "Pitched."}
        )

        assert response.status_code == 204
        block = _draft_block(client, draft, "A1")
        assert (block["done"] is not None, block["by"]["handle"], block["note"]) == (
            True,
            "ada",
            "Pitched.",
        )

    def test_a_question_takes_no_done(
        self, client: FlaskClient, container: ServiceContainer, environment: Environment
    ) -> None:
        draft = _drafted(container, environment)
        _sign_in(client)

        response = client.post(f"{PROJECTS}/{draft}/draft/blocks/Q1/done", json={})

        assert response.status_code == 409
        assert response.get_json()["error"].endswith(
            "because block Q1 is a question, not an action"
        )

    def test_past_create_it_is_refused(
        self, client: FlaskClient, container: ServiceContainer
    ) -> None:
        camp = _make(container, name="Camp")
        _sign_in(client)

        response = client.post(f"{PROJECTS}/{camp}/draft/blocks/A1/done", json={})

        assert response.status_code == 409

    def test_an_unknown_project_is_not_found(self, client: FlaskClient) -> None:
        _sign_in(client)

        response = client.post(
            f"{PROJECTS}/{uuid.uuid4()}/draft/blocks/A1/done", json={}
        )

        assert response.status_code == 404

    def test_without_editor_it_is_refused(
        self, client: FlaskClient, container: ServiceContainer, environment: Environment
    ) -> None:
        draft = _drafted(container, environment)
        _sign_in(client, roles=())

        response = client.post(f"{PROJECTS}/{draft}/draft/blocks/A1/done", json={})

        assert response.status_code == 403

    def test_without_a_token_it_is_unauthenticated(
        self, oidc_client: FlaskClient
    ) -> None:
        response = oidc_client.post(
            f"{PROJECTS}/{uuid.uuid4()}/draft/blocks/A1/done", json={}
        )

        assert response.status_code == 401
