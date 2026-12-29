"""/api/projects/ui/items: what the signed-in person does to a timeline's items — mark
an action Done, mark a document Done, a notice Read, a review Reviewed, and undo (F14,
F17, F32.4), none of it on a document Pilot is working on or a block it holds (DB 295)."""

import uuid
from collections.abc import Iterator
from datetime import UTC, datetime
from typing import Any

import pytest
from dependency_injector import providers
from flask.testing import FlaskClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import models
from app.engine.paths import tree_path
from app.models import Document, Item, PilotNote, Project, User, Work
from app.services.container import ServiceContainer
from tests.api.items.support import (
    ACTION,
    DECISION,
    ITEMS,
    NOTICE,
    RECOMMENDED,
    _bear,
    _block,
    _done,
    _entry,
    _error,
    _sign_in,
)
from tests.support.debriefs import placed_notice
from tests.support.people import put_person
from tests.support.pilot_notes import a_turn, noted
from tests.support.starts import configured_starts
from tests.support.supervisor import Supervise

UNREADY = """---
title: Camp chores
---

```question id=Q1
```

```question id=Q2
default: The lake
```
"""


@pytest.mark.usefixtures("person")
class TestMarkActionDone:
    def test_done_and_its_paste_back_are_recorded(
        self,
        client: FlaskClient,
        container: ServiceContainer,
        session: Session,
        camp: Project,
        run: models.Session,
        person: User,
    ) -> None:
        item = _bear(container, camp, run, "action", ACTION)
        _sign_in(client)

        response = client.post(
            f"{ITEMS}/{item.id}/blocks/A1/done", json={"note": "Stored at kv/camp"}
        )

        assert response.status_code == 204
        block = _block(session, item, "A1")
        assert (block.by, block.note) == ("ada", "Stored at kv/camp")
        assert block.done is not None
        assert _done(item) == ("answered", person.id)

    def test_the_paste_back_may_be_left_out(
        self,
        client: FlaskClient,
        container: ServiceContainer,
        session: Session,
        camp: Project,
        run: models.Session,
    ) -> None:
        item = _bear(container, camp, run, "action", ACTION)
        _sign_in(client)

        response = client.post(f"{ITEMS}/{item.id}/blocks/A1/done", json={})

        assert response.status_code == 204
        assert _block(session, item, "A1").note is None

    @pytest.mark.parametrize("body", [{"note": 3}, {"note": "Done", "answer": "Dome"}])
    def test_a_body_that_is_no_done_is_invalid(
        self,
        client: FlaskClient,
        container: ServiceContainer,
        camp: Project,
        run: models.Session,
        body: dict[str, Any],
    ) -> None:
        item = _bear(container, camp, run, "action", ACTION)
        _sign_in(client)

        response = client.post(f"{ITEMS}/{item.id}/blocks/A1/done", json=body)

        assert response.status_code == 400
        assert item.done_at is None

    def test_an_unknown_item_is_not_found(self, client: FlaskClient) -> None:
        unknown = uuid.uuid4()
        _sign_in(client)

        response = client.post(f"{ITEMS}/{unknown}/blocks/A1/done", json={})

        assert response.status_code == 404
        assert _error(response) == f"Item {unknown} was not found"

    def test_a_block_the_item_lacks_is_not_found(
        self,
        client: FlaskClient,
        container: ServiceContainer,
        camp: Project,
        run: models.Session,
    ) -> None:
        item = _bear(container, camp, run, "action", ACTION)
        _sign_in(client)

        response = client.post(f"{ITEMS}/{item.id}/blocks/A9/done", json={})

        assert response.status_code == 404
        assert _error(response) == f"Block {item.id}/A9 was not found"

    def test_done_on_a_block_that_is_no_action_conflicts(
        self,
        client: FlaskClient,
        container: ServiceContainer,
        camp: Project,
        run: models.Session,
    ) -> None:
        item = _bear(container, camp, run, "decision", DECISION)
        _sign_in(client)

        response = client.post(f"{ITEMS}/{item.id}/blocks/D1/done", json={})

        assert response.status_code == 409
        assert _error(response).endswith("block D1 is a decision, not an action")

    def test_a_caller_without_a_handle_conflicts(
        self,
        client: FlaskClient,
        container: ServiceContainer,
        camp: Project,
        run: models.Session,
    ) -> None:
        item = _bear(container, camp, run, "action", ACTION)
        _sign_in(client, subject="subject-newcomer")

        response = client.post(f"{ITEMS}/{item.id}/blocks/A1/done", json={})

        assert response.status_code == 409
        assert _error(response).endswith("you have not chosen your handle yet")

    def test_without_editor_it_is_refused(
        self,
        client: FlaskClient,
        container: ServiceContainer,
        camp: Project,
        run: models.Session,
    ) -> None:
        item = _bear(container, camp, run, "action", ACTION)
        _sign_in(client, roles=())

        response = client.post(f"{ITEMS}/{item.id}/blocks/A1/done", json={})

        assert response.status_code == 403

    def test_without_a_token_it_is_unauthenticated(
        self, oidc_client: FlaskClient
    ) -> None:
        response = oidc_client.post(f"{ITEMS}/{uuid.uuid4()}/blocks/A1/done", json={})

        assert response.status_code == 401


OFFER = "I can store the key in OpenBao myself."


@pytest.fixture
def placing(container: ServiceContainer, supervise: Supervise) -> Iterator[None]:
    """The routes' session start configured, through which the press places
    Pilot's job."""
    container.session_start_service.override(
        providers.Object(configured_starts(container, supervise))
    )
    try:
        yield
    finally:
        container.session_start_service.reset_last_overriding()


def _offered(
    session: Session, container: ServiceContainer, camp: Project, run: models.Session
) -> tuple[Item, PilotNote]:
    """An action with Pilot's note on it offering work."""
    item = _bear(container, camp, run, "action", ACTION)
    return item, noted(session, item, "A1", a_turn(session, run), offer=OFFER)


@pytest.mark.usefixtures("person")
class TestTakeOffer:
    """The press of the offer of Pilot's note on an action (F168.7; DB 629)."""

    @pytest.mark.usefixtures("placing")
    def test_the_press_places_pilots_job_and_the_action_stays(
        self,
        client: FlaskClient,
        container: ServiceContainer,
        session: Session,
        camp: Project,
        run: models.Session,
        person: User,
    ) -> None:
        item, note = _offered(session, container, camp, run)
        _sign_in(client)

        response = client.post(
            f"{ITEMS}/{item.id}/blocks/A1/offer", json={"note_id": note.id}
        )

        assert response.status_code == 204
        session.refresh(note)
        assert note.offer_taken_by_user_id == person.id
        job = session.scalars(select(Work).where(Work.trigger_note_id == note.id)).one()
        entry = _entry(client, camp, item)
        assert entry["job"]["id"] == str(job.id)
        assert entry["job"]["title"] == "Starting the work offered on A1"
        (block,) = (part["block"] for part in entry["body"] if part["type"] == "block")
        assert block["pilots_note"]["offer_taken"] is True
        assert (_block(session, item, "A1").done, item.done_at) == (None, None)

    def test_a_second_press_conflicts(
        self,
        client: FlaskClient,
        container: ServiceContainer,
        session: Session,
        camp: Project,
        run: models.Session,
        person: User,
    ) -> None:
        item, note = _offered(session, container, camp, run)
        note.offer_taken_at, note.offer_taken_by_user_id = datetime.now(UTC), person.id
        session.flush()
        _sign_in(client)

        response = client.post(
            f"{ITEMS}/{item.id}/blocks/A1/offer", json={"note_id": note.id}
        )

        assert response.status_code == 409
        path = tree_path(camp, session.get_one(Document, item.id).path)
        assert _error(response) == (
            f"Cannot take the offer on A1 of {path} because the offer on A1 was"
            " taken already"
        )

    def test_a_note_the_block_lacks_is_not_found(
        self,
        client: FlaskClient,
        container: ServiceContainer,
        session: Session,
        camp: Project,
        run: models.Session,
    ) -> None:
        item, note = _offered(session, container, camp, run)
        _sign_in(client)

        response = client.post(
            f"{ITEMS}/{item.id}/blocks/A1/offer", json={"note_id": note.id + 1}
        )

        assert response.status_code == 404
        assert _error(response) == (
            f"Pilot Note {item.id}/A1/{note.id + 1} was not found"
        )

    @pytest.mark.parametrize("body", [{}, {"note_id": "A1"}, {"note_id": 1, "x": 1}])
    def test_a_body_that_names_no_note_is_invalid(
        self,
        client: FlaskClient,
        container: ServiceContainer,
        session: Session,
        camp: Project,
        run: models.Session,
        body: dict[str, Any],
    ) -> None:
        item, _ = _offered(session, container, camp, run)
        _sign_in(client)

        response = client.post(f"{ITEMS}/{item.id}/blocks/A1/offer", json=body)

        assert response.status_code == 400

    def test_without_editor_it_is_refused(
        self,
        client: FlaskClient,
        container: ServiceContainer,
        session: Session,
        camp: Project,
        run: models.Session,
    ) -> None:
        item, note = _offered(session, container, camp, run)
        _sign_in(client, roles=())

        response = client.post(
            f"{ITEMS}/{item.id}/blocks/A1/offer", json={"note_id": note.id}
        )

        assert response.status_code == 403

    def test_without_a_token_it_is_unauthenticated(
        self, oidc_client: FlaskClient
    ) -> None:
        response = oidc_client.post(
            f"{ITEMS}/{uuid.uuid4()}/blocks/A1/offer", json={"note_id": 1}
        )

        assert response.status_code == 401


@pytest.mark.usefixtures("person")
class TestMarks:
    """Done on a document, Read on a notice, Reviewed on a review."""

    @pytest.mark.parametrize(
        ("kind", "text", "mark"),
        [
            ("notice", NOTICE, "read"),
            ("review", NOTICE, "reviewed"),
            ("document", RECOMMENDED, "done"),
        ],
    )
    def test_the_mark_is_recorded(
        self,
        client: FlaskClient,
        container: ServiceContainer,
        camp: Project,
        run: models.Session,
        person: User,
        kind: str,
        text: str,
        mark: str,
    ) -> None:
        item = _bear(container, camp, run, kind, text)
        _sign_in(client)

        response = client.post(f"{ITEMS}/{item.id}/{mark}")

        assert response.status_code == 204
        assert response.data == b""
        assert _done(item) == ("marked", person.id)

    def test_done_answers_the_recommendations(
        self,
        client: FlaskClient,
        container: ServiceContainer,
        session: Session,
        camp: Project,
        run: models.Session,
    ) -> None:
        item = _bear(container, camp, run, "document", RECOMMENDED)
        _sign_in(client)

        client.post(f"{ITEMS}/{item.id}/done")

        assert [
            (block.answer, block.by, block.via)
            for block in (_block(session, item, "D1"), _block(session, item, "Q1"))
        ] == [("Dome", "ada", "recommended"), ("The lake", "ada", "recommended")]

    @pytest.mark.parametrize(
        ("kind", "text", "mark", "cause"),
        [
            ("review", NOTICE, "read", "a review item is not marked Read"),
            ("notice", NOTICE, "reviewed", "a notice item is not marked Reviewed"),
            ("decision", DECISION, "done", "a decision item is not done by Done"),
            (
                "document",
                UNREADY,
                "done",
                "these blocks have neither an answer nor a recommendation: Q1",
            ),
        ],
    )
    def test_a_mark_the_record_refuses_conflicts(
        self,
        client: FlaskClient,
        container: ServiceContainer,
        camp: Project,
        run: models.Session,
        kind: str,
        text: str,
        mark: str,
        cause: str,
    ) -> None:
        item = _bear(container, camp, run, kind, text)
        _sign_in(client)

        response = client.post(f"{ITEMS}/{item.id}/{mark}")

        assert response.status_code == 409
        assert _error(response).endswith(cause)
        assert item.done_at is None

    @pytest.mark.parametrize("mark", ["read", "reviewed", "done"])
    def test_an_unknown_item_is_not_found(self, client: FlaskClient, mark: str) -> None:
        unknown = uuid.uuid4()
        _sign_in(client)

        response = client.post(f"{ITEMS}/{unknown}/{mark}")

        assert response.status_code == 404
        assert _error(response) == f"Item {unknown} was not found"

    @pytest.mark.parametrize("mark", ["read", "reviewed", "done"])
    def test_a_caller_without_a_handle_conflicts(
        self,
        client: FlaskClient,
        container: ServiceContainer,
        camp: Project,
        run: models.Session,
        mark: str,
    ) -> None:
        item = _bear(container, camp, run, "notice", NOTICE)
        _sign_in(client, subject="subject-newcomer")

        response = client.post(f"{ITEMS}/{item.id}/{mark}")

        assert response.status_code == 409
        assert _error(response).endswith("you have not chosen your handle yet")

    @pytest.mark.parametrize("mark", ["read", "reviewed", "done"])
    def test_without_editor_it_is_refused(
        self,
        client: FlaskClient,
        container: ServiceContainer,
        camp: Project,
        run: models.Session,
        mark: str,
    ) -> None:
        item = _bear(container, camp, run, "notice", NOTICE)
        _sign_in(client, roles=())

        assert client.post(f"{ITEMS}/{item.id}/{mark}").status_code == 403

    @pytest.mark.parametrize("mark", ["read", "reviewed", "done"])
    def test_without_a_token_it_is_unauthenticated(
        self, oidc_client: FlaskClient, mark: str
    ) -> None:
        assert oidc_client.post(f"{ITEMS}/{uuid.uuid4()}/{mark}").status_code == 401


@pytest.mark.usefixtures("person")
class TestSentAgain:
    """A close the same person sends a second time answers as the first did
    and changes nothing (slice 041's R1): a browser sends a request again on
    a new connection."""

    @pytest.mark.parametrize(
        ("kind", "text", "path", "body"),
        [
            ("decision", DECISION, "blocks/D1/answer", {"answer": "Dome"}),
            ("action", ACTION, "blocks/A1/done", {"note": "key-1"}),
            ("document", RECOMMENDED, "done", None),
            ("notice", NOTICE, "read", None),
            ("review", NOTICE, "reviewed", None),
        ],
    )
    def test_every_close_sent_again_is_answered_as_the_first(
        self,
        client: FlaskClient,
        container: ServiceContainer,
        session: Session,
        camp: Project,
        run: models.Session,
        person: User,
        kind: str,
        text: str,
        path: str,
        body: dict[str, str] | None,
    ) -> None:
        item = _bear(container, camp, run, kind, text)
        _sign_in(client)
        assert client.post(f"{ITEMS}/{item.id}/{path}", json=body).status_code == 204
        published = session.get_one(Document, item.id).published_text
        done = item.done_at

        response = client.post(f"{ITEMS}/{item.id}/{path}", json=body)

        assert response.status_code == 204
        assert response.data == b""
        assert session.get_one(Document, item.id).published_text == published
        assert (item.done_at, item.done_by_user_id) == (done, person.id)

    def test_archive_sent_again_on_the_archive_question_is_answered_as_the_first(
        self, client: FlaskClient, camp: Project
    ) -> None:
        _sign_in(client)
        response = client.post(
            f"/api/projects/ui/projects/{camp.id}/transitions",
            json={"kind": "finished"},
        )
        assert response.status_code == 201
        timeline = client.get(
            f"/api/projects/ui/projects/{camp.id}/timeline"
        ).get_json()
        answer = f"{ITEMS}/{timeline['items'][-1]['id']}/blocks/D1/answer"
        assert client.post(answer, json={"answer": "Archive"}).status_code == 204
        before = client.get(f"/api/projects/ui/projects/{camp.id}").get_json()

        response = client.post(answer, json={"answer": "Archive"})

        assert response.status_code == 204
        assert response.data == b""
        after = client.get(f"/api/projects/ui/projects/{camp.id}").get_json()
        assert (after["state"], after["archived"]) == ("finished", True)
        assert after == before


@pytest.mark.usefixtures("person")
class TestDebriefNoticeRead:
    """A member's Read of the debrief's notice, and its Undo (DB 613)."""

    def test_read_closes_it_as_theirs_and_undo_reopens_it(
        self,
        client: FlaskClient,
        container: ServiceContainer,
        session: Session,
        camp: Project,
        run: models.Session,
        person: User,
    ) -> None:
        container.record_service().place_work(camp, run, "Pitching the tent")
        notice = placed_notice(session, container, camp, run)
        _sign_in(client)

        read = client.post(f"{ITEMS}/{notice.id}/read")
        done = _entry(client, camp, notice)["done"]
        undone = client.post(f"{ITEMS}/{notice.id}/undo")

        assert (read.status_code, undone.status_code) == (204, 204)
        assert (done["cause"], done["by"]["handle"], done["undo"]) == (
            "marked",
            "ada",
            True,
        )
        assert _entry(client, camp, notice)["done"] is None
        assert _done(notice) == (None, None)


@pytest.mark.usefixtures("person")
class TestUndo:
    def test_undo_of_an_answer_opens_the_item_and_clears_it(
        self,
        client: FlaskClient,
        container: ServiceContainer,
        session: Session,
        camp: Project,
        run: models.Session,
    ) -> None:
        item = _bear(container, camp, run, "decision", DECISION)
        _sign_in(client)
        client.post(f"{ITEMS}/{item.id}/blocks/D1/answer", json={"answer": "Dome"})

        response = client.post(f"{ITEMS}/{item.id}/undo")

        assert response.status_code == 204
        assert response.data == b""
        assert _done(item) == (None, None)
        assert _block(session, item, "D1").answer is None

    def test_undo_of_another_persons_mark(
        self,
        client: FlaskClient,
        container: ServiceContainer,
        camp: Project,
        run: models.Session,
    ) -> None:
        ben = put_person(container, "ben", "Ben Example")
        item = _bear(container, camp, run, "notice", NOTICE)
        container.record_service().read(item, ben)
        _sign_in(client)

        response = client.post(f"{ITEMS}/{item.id}/undo")

        assert response.status_code == 204
        assert _done(item) == (None, None)

    def test_undo_of_another_persons_answer(
        self,
        client: FlaskClient,
        container: ServiceContainer,
        session: Session,
        camp: Project,
        run: models.Session,
    ) -> None:
        ben = put_person(container, "ben", "Ben Example")
        item = _bear(container, camp, run, "decision", DECISION)
        document = session.get_one(Document, item.id)
        container.record_service().answer(document, "D1", ben, "Dome")
        _sign_in(client)

        response = client.post(f"{ITEMS}/{item.id}/undo")

        assert response.status_code == 204
        assert _done(item) == (None, None)
        assert _block(session, item, "D1").answer is None

    def test_undo_the_record_refuses_conflicts(
        self,
        client: FlaskClient,
        container: ServiceContainer,
        camp: Project,
        run: models.Session,
    ) -> None:
        item = _bear(container, camp, run, "decision", DECISION)
        _sign_in(client)

        response = client.post(f"{ITEMS}/{item.id}/undo")

        assert response.status_code == 409
        assert _error(response).endswith("the item is not done")

    def test_an_unknown_item_is_not_found(self, client: FlaskClient) -> None:
        unknown = uuid.uuid4()
        _sign_in(client)

        response = client.post(f"{ITEMS}/{unknown}/undo")

        assert response.status_code == 404
        assert _error(response) == f"Item {unknown} was not found"

    def test_without_editor_it_is_refused(
        self,
        client: FlaskClient,
        container: ServiceContainer,
        camp: Project,
        run: models.Session,
        person: User,
    ) -> None:
        item = _bear(container, camp, run, "notice", NOTICE)
        container.record_service().read(item, person)
        _sign_in(client, roles=())

        assert client.post(f"{ITEMS}/{item.id}/undo").status_code == 403
        assert item.done_at is not None

    def test_without_a_token_it_is_unauthenticated(
        self, oidc_client: FlaskClient
    ) -> None:
        assert oidc_client.post(f"{ITEMS}/{uuid.uuid4()}/undo").status_code == 401


@pytest.mark.usefixtures("person")
class TestInAnArchivedProject:
    """An archived project takes Bring back alone (D012): every close of its
    items and an Undo conflict, naming the archive."""

    @pytest.mark.parametrize(
        ("kind", "text", "path", "body"),
        [
            ("decision", DECISION, "blocks/D1/answer", {"answer": "Dome"}),
            ("action", ACTION, "blocks/A1/done", {}),
            ("document", RECOMMENDED, "done", None),
            ("notice", NOTICE, "read", None),
            ("review", NOTICE, "reviewed", None),
        ],
    )
    def test_every_close_conflicts(
        self,
        client: FlaskClient,
        container: ServiceContainer,
        session: Session,
        camp: Project,
        run: models.Session,
        kind: str,
        text: str,
        path: str,
        body: dict[str, str] | None,
    ) -> None:
        item = _bear(container, camp, run, kind, text)
        camp.archived = True
        session.flush()
        _sign_in(client)

        response = client.post(f"{ITEMS}/{item.id}/{path}", json=body)

        assert response.status_code == 409
        assert _error(response).endswith("its project is archived")
        assert item.done_at is None

    def test_undo_conflicts(
        self,
        client: FlaskClient,
        container: ServiceContainer,
        session: Session,
        camp: Project,
        run: models.Session,
    ) -> None:
        item = _bear(container, camp, run, "decision", DECISION)
        _sign_in(client)
        client.post(f"{ITEMS}/{item.id}/blocks/D1/answer", json={"answer": "Dome"})
        camp.archived = True
        session.flush()

        response = client.post(f"{ITEMS}/{item.id}/undo")

        assert response.status_code == 409
        assert _error(response).endswith("its project is archived")
        assert item.done_cause_code == "answered"
