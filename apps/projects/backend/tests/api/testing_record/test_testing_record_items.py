"""/api/projects/testing/items: the record's states the UI cannot make (TEST-6): the
items a project's session adds, what a member was shown, an agent's saves of them and
the files it attaches."""

import uuid
from typing import Any

import pytest
from flask.testing import FlaskClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import models
from app.models import (
    Attachment,
    Document,
    Environment,
    Item,
    ItemAttachment,
    ItemSighting,
    ProjectMember,
    User,
    Work,
)
from app.models.reference import SessionState
from tests.api.testing_record.support import (
    AT,
    PROJECTS,
    TASKS,
    _attachments_path,
    _count,
    _draft_attachments_path,
    _file,
    _items_path,
    _make,
    _place,
    _saves_path,
    _timeline,
    _timeline_item,
    _within,
)


def _sightings_path(project_id: uuid.UUID | str) -> str:
    return f"{PROJECTS}/{project_id}/sightings"


DECISION = """```decision id=D1
options:
  - Dome: up in five minutes
  - Tunnel
recommend: Dome
```
"""


def _decision(answer_lines: str) -> str:
    return f"""---
title: Which tent?
---

```decision id=D1
options:
  - Dome
  - Tunnel
{answer_lines}```
"""


@pytest.mark.usefixtures("person", "ben")
class TestCreateItem:
    @pytest.mark.parametrize(
        ("kind", "text", "expected"),
        [
            pytest.param(
                "decision",
                DECISION,
                {
                    "kind": "decision",
                    "title": "Which tent?",
                    "body": [
                        {
                            "type": "block",
                            "block": {
                                "options": [
                                    {
                                        "label": "Dome",
                                        "text": "up in five minutes",
                                        "recommended": True,
                                    },
                                    {
                                        "label": "Tunnel",
                                        "text": None,
                                        "recommended": False,
                                    },
                                ],
                                "answer": None,
                            },
                        }
                    ],
                },
                id="a decision with a recommended option",
            ),
            pytest.param(
                "decision",
                "```decision id=D1\nproposal: Take the dome\n```\n",
                {
                    "kind": "decision",
                    "body": [
                        {
                            "type": "block",
                            "block": {"proposal": "Take the dome", "options": []},
                        }
                    ],
                },
                id="a decision with a proposal",
            ),
            pytest.param(
                "decision",
                "```decision id=C1\ntype: confirmation\nproposal: Push the release"
                "\nbecause: auto-pilot-off\n```\n",
                {
                    "kind": "confirmation",
                    "body": [
                        {
                            "type": "block",
                            "block": {
                                "confirmation": True,
                                "proposal": "Push the release",
                                "because": {"code": "auto-pilot-off"},
                            },
                        }
                    ],
                },
                id="a confirmation",
            ),
            pytest.param(
                "question",
                "```question id=Q1\ndefault: The lake\n```\n",
                {
                    "kind": "question",
                    "body": [
                        {
                            "type": "block",
                            "block": {"kind": "question", "default": "The lake"},
                        }
                    ],
                },
                id="a question with a default",
            ),
            pytest.param(
                "action",
                "```action id=A1\noptions:\n  - Works\n  - Doesn't\n```\n",
                {
                    "kind": "action",
                    "body": [
                        {
                            "type": "block",
                            "block": {
                                "kind": "action",
                                "options": [
                                    {
                                        "label": "Works",
                                        "text": None,
                                        "recommended": False,
                                    },
                                    {
                                        "label": "Doesn't",
                                        "text": None,
                                        "recommended": False,
                                    },
                                ],
                            },
                        }
                    ],
                },
                id="an action with options",
            ),
            pytest.param(
                "action",
                "Put the key into OpenBao.\n\n```action id=A1\n```\n",
                {
                    "kind": "action",
                    "body": [
                        {"type": "prose", "markdown": "Put the key into OpenBao."},
                        {"type": "block", "block": {"kind": "action", "options": []}},
                    ],
                },
                id="an action without options",
            ),
            pytest.param(
                "notice",
                "Blue and green.\n",
                {
                    "kind": "notice",
                    "urgent": False,
                    "for_user": None,
                    "done": None,
                    "body": [{"type": "prose", "markdown": "Blue and green."}],
                },
                id="a notice",
            ),
            pytest.param(
                "notice",
                "---\nurgent: true\n---\n\nA storm comes.\n",
                {"kind": "notice", "urgent": True},
                id="an urgent item",
            ),
            pytest.param(
                "notice",
                "---\nfor: ben\n---\n\nYour bike is ready.\n",
                {"for_user": {"kind": "person", "handle": "ben"}},
                id="an item for the second user",
            ),
            pytest.param(
                "decision",
                _decision(f"answer: Dome\nby: agent\nat: {AT}\n"),
                {
                    "body": [
                        {
                            "type": "block",
                            "block": {"answer": "Dome", "by": {"kind": "agent"}},
                        }
                    ]
                },
                id="a block Pilot settled",
            ),
            pytest.param(
                "decision",
                _decision(f"answer: deferred\nto: build\nby: agent\nat: {AT}\n"),
                {
                    "body": [
                        {
                            "type": "block",
                            "block": {
                                "answer": "deferred",
                                "by": {"kind": "agent"},
                                "deferral": {"to": "build", "title": "Build the camp"},
                            },
                        }
                    ]
                },
                id="a block Pilot deferred",
            ),
        ],
    )
    def test_an_item_of_each_kind_reads_on_the_timeline(
        self,
        client: FlaskClient,
        environment: Environment,
        kind: str,
        text: str,
        expected: dict[str, Any],
    ) -> None:
        project_id = _make(
            client,
            name="Camp",
            members=["ada", "ben"],
            tasks=TASKS,
            environment_id=environment.id,
        )

        item_id = _place(client, project_id, kind, text)

        item = _timeline_item(client, project_id, item_id)
        body = item["body"]
        assert _within(
            {**item, "body": dict(enumerate(body))},
            {**expected, "body": dict(enumerate(expected.get("body", [])))},
        ), item
        assert len(body) == len(expected.get("body", body))

    def test_the_item_is_the_sessions_and_takes_its_title(
        self, client: FlaskClient, session: Session, environment: Environment
    ) -> None:
        project_id = _make(client, environment_id=environment.id)

        item_id = _place(client, project_id, "notice", "Blue and green.\n")

        item = session.get_one(Item, uuid.UUID(item_id))
        assert item.created_by_session_id is not None
        assert session.get_one(Document, item.id).published_text == (
            "---\ntitle: Which tent?\n---\nBlue and green.\n"
        )

    @pytest.mark.parametrize(
        "body",
        [
            {"kind": "opening", "title": "Camp", "text": "Hi"},
            {"kind": "work", "title": "Camp", "text": "Hi"},
            {"kind": "notice", "title": "", "text": "Hi"},
            {"kind": "notice", "title": "Camp"},
        ],
    )
    def test_a_body_out_of_the_record_is_invalid(
        self, client: FlaskClient, environment: Environment, body: dict[str, str]
    ) -> None:
        project_id = _make(client, environment_id=environment.id)

        assert client.post(_items_path(project_id), json=body).status_code == 400

    def test_an_unknown_project_is_not_found(self, client: FlaskClient) -> None:
        response = client.post(
            _items_path(uuid.uuid4()),
            json={"kind": "notice", "title": "Camp", "text": "Hi"},
        )

        assert response.status_code == 404

    def test_a_project_without_a_session_conflicts(
        self, client: FlaskClient, session: Session
    ) -> None:
        project_id = _make(client)

        response = client.post(
            _items_path(project_id),
            json={"kind": "notice", "title": "Camp", "text": "Hi"},
        )

        assert response.status_code == 409
        assert response.get_json()["error"] == (
            f"Cannot add an item to project {project_id} because the project has "
            "no session: make it with an environment_id"
        )
        assert _count(session, Item) == 1

    def test_an_item_by_pilot_is_added_by_a_job_of_the_projects_needing_no_session(
        self, client: FlaskClient, session: Session
    ) -> None:
        project_id = _make(client)

        response = client.post(
            _items_path(project_id),
            json={
                "kind": "question",
                "title": "Which lake?",
                "text": "```question id=Q1\n```\n",
                "by_pilot": True,
            },
        )

        assert response.status_code == 201, response.get_json()
        item = session.get_one(Item, uuid.UUID(response.get_json()["id"]))
        added_by = session.get_one(models.Session, item.created_by_session_id)
        assert (added_by.kind_code, added_by.project_id, added_by.state_code) == (
            "job",
            item.project_id,
            SessionState.IDLE,
        )
        assert session.get(Work, added_by.id) is None

    def test_a_text_with_a_fault_conflicts(
        self, client: FlaskClient, session: Session, environment: Environment
    ) -> None:
        project_id = _make(client, environment_id=environment.id)

        response = client.post(
            _items_path(project_id),
            json={
                "kind": "decision",
                "title": "Camp",
                "text": "```decision id=D1\nnope: 1\n```\n",
            },
        )

        assert response.status_code == 409
        assert _count(session, Item) == 1


@pytest.mark.usefixtures("person")
class TestReadSightings:
    def test_what_the_persons_open_membership_was_shown(
        self, client: FlaskClient, session: Session
    ) -> None:
        project_id = _make(client)
        response = client.post(
            _items_path(project_id),
            json={
                "kind": "decision",
                "title": "Which tent?",
                "text": DECISION,
                "by_pilot": True,
            },
        )
        item_id = response.get_json()["id"]
        member = session.scalars(
            select(ProjectMember).where(
                ProjectMember.project_id == uuid.UUID(project_id)
            )
        ).one()

        assert client.get(
            _sightings_path(project_id), query_string={"handle": "ada"}
        ).get_json() == {"item_ids": []}

        session.add(ItemSighting(member_id=member.id, item_id=uuid.UUID(item_id)))
        session.flush()
        response = client.get(
            _sightings_path(project_id), query_string={"handle": "ada"}
        )

        assert response.status_code == 200
        assert response.get_json() == {"item_ids": [item_id]}

    @pytest.mark.parametrize("handle", ["nobody", "ben"])
    def test_a_person_no_member_of_the_project_is_not_found(
        self, client: FlaskClient, ben: User, handle: str
    ) -> None:
        response = client.get(
            _sightings_path(_make(client)), query_string={"handle": handle}
        )

        assert response.status_code == 404

    def test_without_a_handle_it_is_refused(self, client: FlaskClient) -> None:
        response = client.get(_sightings_path(_make(client)))

        assert response.status_code == 400


@pytest.mark.usefixtures("person")
class TestCreateSave:
    def test_a_save_with_a_fault_is_held_and_the_item_a_concept(
        self, client: FlaskClient, environment: Environment
    ) -> None:
        project_id = _make(client, environment_id=environment.id)
        item_id = _place(client, project_id, "notice", "Blue and green.\n")

        response = client.post(_saves_path(item_id), json={"text": "Red.\n"})

        assert response.status_code == 200
        assert response.get_json() == {
            "held": True,
            "faults": [
                {
                    "line": None,
                    "message": "the item has no title: give it `title` in the front "
                    "matter or a first heading",
                }
            ],
        }
        item = _timeline_item(client, project_id, item_id)
        assert (item["concept"], item["body"]) == (
            True,
            [{"type": "prose", "markdown": "Blue and green.", "section": None}],
        )

    def test_a_clean_save_is_published(
        self, client: FlaskClient, environment: Environment
    ) -> None:
        project_id = _make(client, environment_id=environment.id)
        item_id = _place(client, project_id, "notice", "Blue and green.\n")
        client.post(_saves_path(item_id), json={"text": "Red.\n"})

        response = client.post(
            _saves_path(item_id), json={"text": "---\ntitle: Palette\n---\nRed.\n"}
        )

        assert response.get_json() == {"held": False, "faults": []}
        item = _timeline_item(client, project_id, item_id)
        assert (item["concept"], item["title"], item["body"]) == (
            False,
            "Palette",
            [{"type": "prose", "markdown": "Red.", "section": None}],
        )

    def test_a_save_of_the_opening_is_reverted(
        self, client: FlaskClient, environment: Environment
    ) -> None:
        project_id = _make(client, environment_id=environment.id, opening="Let's camp.")
        opening = _timeline(client, project_id)[0]

        response = client.post(_saves_path(opening["id"]), json={"text": "Let's not."})

        body = response.get_json()
        assert (body["held"], len(body["faults"])) == (False, 1)
        assert _timeline(client, project_id)[0]["words"] == "Let's camp."

    def test_a_body_without_a_text_is_invalid(
        self, client: FlaskClient, environment: Environment
    ) -> None:
        project_id = _make(client, environment_id=environment.id)
        item_id = _place(client, project_id, "notice", "Blue and green.\n")

        assert client.post(_saves_path(item_id), json={}).status_code == 400

    def test_an_unknown_item_is_not_found(self, client: FlaskClient) -> None:
        response = client.post(_saves_path(uuid.uuid4()), json={"text": "Red."})

        assert response.status_code == 404

    def test_an_archived_projects_item_is_not_found(
        self, client: FlaskClient, session: Session, environment: Environment
    ) -> None:
        project_id = _make(client, archived=True, environment_id=environment.id)
        opening = session.scalars(
            select(Item).where(Item.project_id == uuid.UUID(project_id))
        ).one()

        response = client.post(_saves_path(opening.id), json={"text": "Red."})

        assert response.status_code == 404

    def test_a_project_without_a_session_conflicts(
        self, client: FlaskClient, session: Session
    ) -> None:
        project_id = _make(client)
        opening = session.scalars(
            select(Item).where(Item.project_id == uuid.UUID(project_id))
        ).one()

        response = client.post(_saves_path(opening.id), json={"text": "Red."})

        assert response.status_code == 409


@pytest.mark.usefixtures("person")
class TestCreateAttachments:
    def test_one_file_hangs_as_the_projects_first_batch_and_streams(
        self, client: FlaskClient, environment: Environment
    ) -> None:
        project_id = _make(client, environment_id=environment.id)
        item_id = _place(client, project_id, "notice", "Blue and green.\n")

        response = client.post(
            _attachments_path(item_id),
            json={"files": [_file("sketch.md", b"# Sketch\n")]},
        )

        assert response.status_code == 201
        body = response.get_json()
        assert (body["batch"], len(body["ids"])) == (1, 1)
        streamed = client.get(f"/api/projects/ui/attachments/{body['ids'][0]}")
        assert (streamed.status_code, streamed.data) == (200, b"# Sketch\n")

    def test_files_of_one_call_share_a_batch_the_next_call_the_next(
        self, client: FlaskClient, session: Session, environment: Environment
    ) -> None:
        project_id = _make(client, environment_id=environment.id)
        item_id = _place(client, project_id, "notice", "Blue and green.\n")

        first = client.post(
            _attachments_path(item_id),
            json={"files": [_file("a.md", b"A"), _file("b.png", b"B")]},
        ).get_json()
        second = client.post(
            _attachments_path(item_id), json={"files": [_file("a.md", b"C")]}
        ).get_json()

        assert (first["batch"], second["batch"]) == (1, 2)
        assert [
            session.get_one(Attachment, uuid.UUID(attachment_id)).filename
            for attachment_id in first["ids"]
        ] == ["a.md", "b.png"]

    @pytest.mark.parametrize(
        "body",
        [
            pytest.param({}, id="no files"),
            pytest.param({"files": []}, id="an empty list"),
            pytest.param({"files": [_file("docs/a.md", b"A")]}, id="a slash"),
            pytest.param({"files": [_file(".", b"A")]}, id="dot"),
            pytest.param({"files": [_file("..", b"A")]}, id="dot dot"),
            pytest.param({"files": [_file("", b"A")]}, id="no name"),
            pytest.param({"files": [_file("a\x00.md", b"A")]}, id="a NUL"),
            pytest.param(
                {"files": [_file("a.md", b"A"), _file("a.md", b"B")]},
                id="a name twice",
            ),
            pytest.param({"files": [_file("a.md", b"A", title="")]}, id="no title"),
            pytest.param(
                {"files": [_file("a.md", b"A", content_type="")]}, id="no type"
            ),
            pytest.param(
                {"files": [_file("a.md", b"A", content="QQ")]}, id="unpadded base64"
            ),
            pytest.param(
                {"files": [_file("a.md", b"A", content="!!!!")]}, id="not base64"
            ),
        ],
    )
    def test_a_body_out_of_the_record_is_invalid(
        self,
        client: FlaskClient,
        session: Session,
        environment: Environment,
        body: dict[str, Any],
    ) -> None:
        project_id = _make(client, environment_id=environment.id)
        item_id = _place(client, project_id, "notice", "Blue and green.\n")

        response = client.post(_attachments_path(item_id), json=body)

        assert response.status_code == 400
        assert _count(session, Attachment) == 0

    def test_a_file_of_16_mib_is_taken_and_one_byte_more_refused(
        self, client: FlaskClient, session: Session, environment: Environment
    ) -> None:
        project_id = _make(client, environment_id=environment.id)
        item_id = _place(client, project_id, "notice", "Blue and green.\n")
        cap = 16 * 1024 * 1024

        over = client.post(
            _attachments_path(item_id),
            json={"files": [_file("big.bin", bytes(cap + 1))]},
        )
        at = client.post(
            _attachments_path(item_id), json={"files": [_file("big.bin", bytes(cap))]}
        )

        assert (over.status_code, at.status_code) == (400, 201)
        assert session.scalars(select(Attachment.size)).one() == cap

    def test_an_unknown_item_is_not_found(self, client: FlaskClient) -> None:
        response = client.post(
            _attachments_path(uuid.uuid4()), json={"files": [_file("a.md", b"A")]}
        )

        assert response.status_code == 404

    def test_a_project_without_a_session_conflicts(
        self, client: FlaskClient, session: Session
    ) -> None:
        project_id = _make(client)
        opening = session.scalars(
            select(Item).where(Item.project_id == uuid.UUID(project_id))
        ).one()

        response = client.post(
            _attachments_path(opening.id), json={"files": [_file("a.md", b"A")]}
        )

        assert response.status_code == 409


@pytest.mark.usefixtures("person")
class TestCreateDraftAttachments:
    def test_files_of_a_draft_hang_on_nothing_listed_and_streamed(
        self, client: FlaskClient, session: Session, environment: Environment
    ) -> None:
        draft_id = _make(client, state="draft", environment_id=environment.id)

        response = client.post(
            _draft_attachments_path(draft_id),
            json={"files": [_file("sketch.md", b"# Sketch\n"), _file("b.md", b"B")]},
        )

        assert response.status_code == 201
        body = response.get_json()
        assert (body["batch"], len(body["ids"])) == (1, 2)
        assert _count(session, ItemAttachment) == 0
        timeline = client.get(
            f"/api/projects/ui/projects/{draft_id}/timeline"
        ).get_json()
        assert [
            attachment["filename"] for attachment in timeline["unhung_attachments"]
        ] == ["b.md", "sketch.md"]
        streamed = client.get(f"/api/projects/ui/attachments/{body['ids'][0]}")
        assert (streamed.status_code, streamed.data) == (200, b"# Sketch\n")

    def test_a_project_past_its_draft_conflicts(
        self, client: FlaskClient, session: Session, environment: Environment
    ) -> None:
        project_id = _make(client, environment_id=environment.id)

        response = client.post(
            _draft_attachments_path(project_id), json={"files": [_file("a.md", b"A")]}
        )

        assert response.status_code == 409
        assert _count(session, Attachment) == 0

    def test_an_unknown_project_is_not_found(self, client: FlaskClient) -> None:
        response = client.post(
            _draft_attachments_path(uuid.uuid4()),
            json={"files": [_file("a.md", b"A")]},
        )

        assert response.status_code == 404

    def test_a_body_with_no_file_is_invalid(
        self, client: FlaskClient, environment: Environment
    ) -> None:
        draft_id = _make(client, state="draft", environment_id=environment.id)

        response = client.post(_draft_attachments_path(draft_id), json={"files": []})

        assert response.status_code == 400
