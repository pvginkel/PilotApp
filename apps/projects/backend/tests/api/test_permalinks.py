"""POST /api/projects/ui/permalinks/read: what links of Pilot's name, many in one read
(F185, F186)."""

import json
from datetime import UTC, datetime

import pytest
from flask.testing import FlaskClient
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app import models
from app.models import Attachment, Item, Project
from app.models.reference import AttachmentSource, ProjectState
from app.schemas.permalinks import LINKS_MAX
from app.services.container import ServiceContainer

READ = "/api/projects/ui/permalinks/read"
CAMP = "http://localhost:3500/projects/camp"

DECISION = """---
title: Which tent?
---

## Size

Four of us.

```decision id=D1
options:
  - Dome
  - Tunnel
```
"""


@pytest.fixture
def camp(
    session: DbSession,
    container: ServiceContainer,
    project: Project,
    project_session: models.Session,
) -> Project:
    """An open project, `camp`: a plan with a task and a note, a decision
    and an attachment."""
    documents = container.document_service()
    documents.bear_draft(project, "# Camp\n")
    project.slug = "camp"
    project.state_code = ProjectState.OPEN
    container.plan_service().save(
        project,
        json.dumps(
            {
                "ticket": None,
                "repo": None,
                "tasks": [
                    {
                        "id": "t1",
                        "title": "Book the site",
                        "status": "done",
                        "notes": [
                            {"id": "n1", "summary": "Lake", "content": "It is wet."}
                        ],
                    }
                ],
                "notes": [],
            }
        ).encode(),
    )
    documents.bear_item(project, "decision", "Which tent?", project_session, DECISION)
    container.attachment_store().put(
        Attachment(
            project_id=project.id,
            batch=1,
            title="Map",
            filename="map.pdf",
            content_type="application/pdf",
            source_code=AttachmentSource.DRAFT,
            copied_at=datetime.now(UTC),
        ),
        b"%PDF",
    )
    session.flush()
    return project


class TestReadPermalinks:
    def test_each_link_is_read_in_the_order_asked(
        self, client: FlaskClient, session: DbSession, camp: Project
    ) -> None:
        decision = session.scalars(select(Item).where(Item.project_id == camp.id)).one()
        attachment = session.scalars(
            select(Attachment).where(Attachment.project_id == camp.id)
        ).one()
        project = {
            "id": str(camp.id),
            "address": "camp",
            "name": "Camp",
            "link": CAMP,
        }
        nothing = {
            "item": None,
            "block": None,
            "task": None,
            "note": None,
            "role": None,
            "attachment": None,
        }

        response = client.post(
            READ,
            json={
                "links": [
                    f"{CAMP}/items/1/blocks/D1",
                    f"{CAMP}/plan/t1",
                    f"{CAMP}/plan/notes/n1-an-old-summary",
                    f"{CAMP}/attachments/1/map.pdf",
                    f"{CAMP}/items/7",
                    "https://example.org/projects/camp",
                ]
            },
        )

        assert response.status_code == 200
        assert response.get_json() == {
            "links": [
                {
                    "link": f"{CAMP}/items/1/blocks/D1",
                    "own": True,
                    "project": project,
                    "thing": {
                        **nothing,
                        "kind": "block",
                        "link": f"{CAMP}/items/1-which-tent/blocks/D1-size",
                        "name": "Size",
                        "title": "Size",
                        "excerpt": "Four of us.",
                        "gone": False,
                        "item": {
                            "id": str(decision.id),
                            "seq": 1,
                            "kind": "decision",
                            "icon_kind": "decision",
                        },
                        "block": {
                            "id": "D1",
                            "kind": "decision",
                            "confirmation": False,
                        },
                    },
                },
                {
                    "link": f"{CAMP}/plan/t1",
                    "own": True,
                    "project": project,
                    "thing": {
                        **nothing,
                        "kind": "task",
                        "link": f"{CAMP}/plan/t1-book-the-site",
                        "name": "Book the site",
                        "title": "Book the site",
                        "excerpt": "Lake. It is wet.",
                        "gone": False,
                        "task": {"id": "t1", "status": "done"},
                    },
                },
                {
                    "link": f"{CAMP}/plan/notes/n1-an-old-summary",
                    "own": True,
                    "project": project,
                    "thing": {
                        **nothing,
                        "kind": "note",
                        "link": f"{CAMP}/plan/notes/n1-lake",
                        "name": "Lake",
                        "title": "Lake",
                        "excerpt": "It is wet.",
                        "gone": False,
                        "note": {"id": "n1", "step": "t1"},
                    },
                },
                {
                    "link": f"{CAMP}/attachments/1/map.pdf",
                    "own": True,
                    "project": project,
                    "thing": {
                        **nothing,
                        "kind": "attachment",
                        "link": f"{CAMP}/attachments/1/map.pdf",
                        "name": "Map",
                        "title": "Map",
                        "excerpt": None,
                        "gone": False,
                        "attachment": {
                            "id": str(attachment.id),
                            "content_type": "application/pdf",
                            "size": 4,
                        },
                    },
                },
                {
                    "link": f"{CAMP}/items/7",
                    "own": True,
                    "project": project,
                    "thing": None,
                },
                {
                    "link": "https://example.org/projects/camp",
                    "own": False,
                    "project": None,
                    "thing": None,
                },
            ]
        }

    def test_a_project_document_says_its_role(
        self, client: FlaskClient, camp: Project
    ) -> None:
        body = client.post(READ, json={"links": [f"{CAMP}/project"]}).get_json()

        (read,) = body["links"]
        assert (read["thing"]["kind"], read["thing"]["role"]) == ("document", "draft")

    def test_a_document_item_says_the_kind_its_icon_is_drawn_by(
        self,
        client: FlaskClient,
        container: ServiceContainer,
        camp: Project,
        project_session: models.Session,
    ) -> None:
        """F186.3: its most common ask's, as the timeline draws it."""
        container.document_service().bear_item(
            camp,
            "document",
            "Packing",
            project_session,
            "```action id=A1\n```\n\n```action id=A2\n```\n",
        )

        body = client.post(READ, json={"links": [f"{CAMP}/items/2"]}).get_json()

        (read,) = body["links"]
        assert read["thing"]["item"]["kind"] == "document"
        assert read["thing"]["item"]["icon_kind"] == "action"

    def test_a_documents_box_reads_as_its_document(
        self, client: FlaskClient, session: DbSession, camp: Project
    ) -> None:
        decision = session.scalars(select(Item).where(Item.project_id == camp.id)).one()

        body = client.post(
            READ,
            json={
                "links": [
                    f"{CAMP}/documents/{decision.id}/clarification",
                    f"{CAMP}/items/1",
                ]
            },
        ).get_json()

        box, item = body["links"]
        assert box["thing"] == item["thing"]
        assert box["thing"]["link"] == f"{CAMP}/items/1-which-tent"

    @pytest.mark.parametrize(
        "body",
        [
            {},
            {"links": []},
            {"links": [""]},
            {"links": [3]},
            {"links": "http://localhost:3500/projects/camp"},
            {"links": ["x"] * (LINKS_MAX + 1)},
            {"links": ["x" * 2049]},
        ],
    )
    def test_a_body_that_is_no_list_of_links_is_refused(
        self, client: FlaskClient, body: dict[str, object]
    ) -> None:
        assert client.post(READ, json=body).status_code == 400

    def test_without_editor_it_is_refused(self, client: FlaskClient) -> None:
        client.post(
            "/api/projects/testing/auth/session",
            json={"subject": "someone", "roles": []},
        )

        assert client.post(READ, json={"links": [CAMP]}).status_code == 403

    def test_without_a_token_it_is_unauthenticated(
        self, oidc_client: FlaskClient
    ) -> None:
        assert oidc_client.post(READ, json={"links": [CAMP]}).status_code == 401
