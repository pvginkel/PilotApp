"""/api/projects/ui/items: an item's document read on its own (F28, F13.3) and a done
work item's debrief, and what the signed-in person does to a timeline's items: answer a
block (F14, F17, F32.4), none of it on a document Pilot is working on or a block it
holds (DB 295)."""

import uuid
from datetime import UTC, datetime
from typing import Any

import pytest
from flask.testing import FlaskClient
from sqlalchemy.orm import Session

from app import models
from app.engine.paths import tree_path
from app.models import DebriefEntry, Document, Environment, Item, Project, User, Work
from app.schemas.timeline import ItemDocumentSchema
from app.services.container import ServiceContainer
from tests.api.items.support import (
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
from tests.support.debriefs import FIGURES
from tests.support.unrouted_requests import UnroutedRequests


@pytest.mark.usefixtures("person")
class TestGetItemDocument:
    def test_a_document_is_answered_as_read_and_never_validated_again(
        self,
        client: FlaskClient,
        container: ServiceContainer,
        camp: Project,
        run: models.Session,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        item = _bear(container, camp, run, "document", RECOMMENDED)
        _sign_in(client)
        expected = container.timeline_service().item_document(item.id)

        def validated_again(*_: object, **__: object) -> None:
            raise AssertionError("the document was validated again")

        monkeypatch.setattr(ItemDocumentSchema, "model_validate", validated_again)
        monkeypatch.setattr(ItemDocumentSchema, "model_validate_json", validated_again)
        response = client.get(f"{ITEMS}/{item.id}/document")

        assert response.status_code == 200
        assert response.get_json() == expected.model_dump(mode="json")

    def test_a_document_reads_as_its_timeline_entry_with_its_project(
        self,
        client: FlaskClient,
        container: ServiceContainer,
        session: Session,
        camp: Project,
        run: models.Session,
    ) -> None:
        item = _bear(container, camp, run, "document", RECOMMENDED)
        _sign_in(client)

        response = client.get(f"{ITEMS}/{item.id}/document")

        assert response.status_code == 200
        assert response.get_json() == {
            **_entry(client, camp, item),
            "project_id": str(camp.id),
            "text": session.get_one(Document, item.id).published_text,
        }

    def test_a_document_done_by_done_reads_as_done_fixed_it(
        self,
        client: FlaskClient,
        container: ServiceContainer,
        session: Session,
        camp: Project,
        run: models.Session,
        environment: Environment,
    ) -> None:
        item = _bear(container, camp, run, "document", RECOMMENDED)
        _sign_in(client)
        client.post(f"{ITEMS}/{item.id}/done")
        at_done = client.get(f"{ITEMS}/{item.id}/document").get_json()
        document = session.get_one(Document, item.id)
        assert document.published_text is not None
        container.ingest_service().ingest(
            tree_path(camp, document.path),
            f"{document.published_text}\nA lantern too.\n".encode(),
            container.tree_service().hash(camp, document),
            environment,
            run,
        )

        read = client.get(f"{ITEMS}/{item.id}/document").get_json()

        assert read["body"] == at_done["body"]
        assert read["text"] == at_done["text"]
        assert "A lantern too." not in read["text"]
        assert _entry(client, camp, item)["body"][-1]["markdown"] == "A lantern too."
        assert read["done"]["cause"] == "marked"

    def test_an_unknown_item_is_not_found(self, client: FlaskClient) -> None:
        unknown = uuid.uuid4()
        _sign_in(client)

        response = client.get(f"{ITEMS}/{unknown}/document")

        assert response.status_code == 404
        assert _error(response) == f"Document of item {unknown} was not found"

    def test_work_has_no_document(
        self,
        client: FlaskClient,
        session: Session,
        camp: Project,
        run: models.Session,
    ) -> None:
        session.add(
            Item(
                id=run.id,
                project_id=camp.id,
                seq=2,
                kind_code="work",
                title="Build the camp",
                created_by_session_id=run.id,
            )
        )
        session.flush()
        _sign_in(client)

        response = client.get(f"{ITEMS}/{run.id}/document")

        assert response.status_code == 404
        assert _error(response) == f"Document of item {run.id} was not found"

    def test_an_id_that_is_no_uuid_is_not_found(
        self, client: FlaskClient, unrouted_requests: UnroutedRequests
    ) -> None:
        _sign_in(client)

        assert client.get(f"{ITEMS}/camp/document").status_code == 404
        unrouted_requests.expect_no_id("camp")

    def test_without_editor_it_is_refused(
        self,
        client: FlaskClient,
        container: ServiceContainer,
        camp: Project,
        run: models.Session,
    ) -> None:
        item = _bear(container, camp, run, "notice", NOTICE)
        _sign_in(client, roles=())

        assert client.get(f"{ITEMS}/{item.id}/document").status_code == 403

    def test_without_a_token_it_is_unauthenticated(
        self, oidc_client: FlaskClient
    ) -> None:
        assert oidc_client.get(f"{ITEMS}/{uuid.uuid4()}/document").status_code == 401


def _debriefed(
    container: ServiceContainer,
    session: Session,
    camp: Project,
    run: models.Session,
    *,
    done: bool,
) -> None:
    """The run's work item, its debrief given with two entries, the loop's
    figures and Pilot's lines on it, its turn ended where `done`."""
    container.record_service().place_work(
        camp, run, "Build the camp", repo="example/Camp"
    )
    work = session.get_one(Work, run.id)
    work.debrief = "It went well, if slowly."
    work.debrief_figures = FIGURES
    work.debrief_notable = "Its first stop."
    session.add_all(
        [
            DebriefEntry(
                work_id=run.id,
                position=1,
                section="P1 · The client",
                round=1,
                role="code-writer",
                duration=540,
                words="Fine.",
            ),
            DebriefEntry(
                work_id=run.id,
                position=2,
                section="Completion check",
                round=2,
                role="sweep",
                duration=600,
                passed=False,
                why="The sweep went red",
            ),
        ]
    )
    session.flush()
    if done:
        container.record_service().work_done(
            run.id, datetime(2026, 11, 14, 9, 30, tzinfo=UTC)
        )


@pytest.mark.usefixtures("person")
class TestGetItemDebrief:
    def test_a_done_work_items_debrief_is_answered_in_its_sections(
        self,
        client: FlaskClient,
        container: ServiceContainer,
        session: Session,
        camp: Project,
        run: models.Session,
    ) -> None:
        _debriefed(container, session, camp, run, done=True)
        _sign_in(client)

        response = client.get(f"{ITEMS}/{run.id}/debrief")

        assert (response.status_code, response.get_json()) == (
            200,
            {
                "debrief": "It went well, if slowly.",
                "sections": [
                    {
                        "name": "P1 · The client",
                        "rounds": 1,
                        "duration": 540,
                        "entries": [
                            {
                                "round": 1,
                                "role": "code-writer",
                                "duration": 540,
                                "words": "Fine.",
                                "passed": None,
                                "why": None,
                            }
                        ],
                    },
                    {
                        "name": "Completion check",
                        "rounds": 1,
                        "duration": 600,
                        "entries": [
                            {
                                "round": 2,
                                "role": "sweep",
                                "duration": 600,
                                "words": None,
                                "passed": False,
                                "why": "The sweep went red",
                            }
                        ],
                    },
                ],
            },
        )

    def test_an_open_work_item_and_an_unknown_id_have_none(
        self,
        client: FlaskClient,
        container: ServiceContainer,
        session: Session,
        camp: Project,
        run: models.Session,
    ) -> None:
        """DB 329: no work item shows its debrief while it runs."""
        _debriefed(container, session, camp, run, done=False)
        _sign_in(client)

        for item_id in (run.id, uuid.uuid4()):
            response = client.get(f"{ITEMS}/{item_id}/debrief")

            assert response.status_code == 404
            assert _error(response) == f"Debrief of work item {item_id} was not found"

    def test_an_id_that_is_no_uuid_is_not_found(
        self, client: FlaskClient, unrouted_requests: UnroutedRequests
    ) -> None:
        _sign_in(client)

        assert client.get(f"{ITEMS}/camp/debrief").status_code == 404
        unrouted_requests.expect_no_id("camp")

    def test_without_editor_it_is_refused(
        self,
        client: FlaskClient,
        container: ServiceContainer,
        session: Session,
        camp: Project,
        run: models.Session,
    ) -> None:
        _debriefed(container, session, camp, run, done=True)
        _sign_in(client, roles=())

        assert client.get(f"{ITEMS}/{run.id}/debrief").status_code == 403

    def test_without_a_token_it_is_unauthenticated(
        self, oidc_client: FlaskClient
    ) -> None:
        assert oidc_client.get(f"{ITEMS}/{uuid.uuid4()}/debrief").status_code == 401


@pytest.mark.usefixtures("person")
class TestAnswerBlock:
    def test_the_answer_and_its_note_are_recorded(
        self,
        client: FlaskClient,
        container: ServiceContainer,
        session: Session,
        camp: Project,
        run: models.Session,
        person: User,
    ) -> None:
        item = _bear(container, camp, run, "decision", DECISION)
        _sign_in(client)

        response = client.post(
            f"{ITEMS}/{item.id}/blocks/D1/answer",
            json={"answer": "Tunnel", "note": "More room."},
        )

        assert response.status_code == 204
        assert response.data == b""
        block = _block(session, item, "D1")
        assert (block.answer, block.by, block.note) == ("Tunnel", "ada", "More room.")
        assert _done(item) == ("answered", person.id)

    def test_the_note_may_be_left_out(
        self,
        client: FlaskClient,
        container: ServiceContainer,
        session: Session,
        camp: Project,
        run: models.Session,
    ) -> None:
        item = _bear(container, camp, run, "decision", DECISION)
        _sign_in(client)

        response = client.post(
            f"{ITEMS}/{item.id}/blocks/D1/answer", json={"answer": "Dome"}
        )

        assert response.status_code == 204
        assert (
            _block(session, item, "D1").answer,
            _block(session, item, "D1").note,
        ) == (
            "Dome",
            None,
        )

    @pytest.mark.parametrize(
        "body",
        [
            {},
            {"answer": None},
            {"answer": 3},
            {"answer": "Dome", "note": 3},
            {"answer": "Dome", "via": "chat"},
            {"answer": "deferred", "to": "plan"},
        ],
    )
    def test_a_body_that_is_no_answer_is_invalid(
        self,
        client: FlaskClient,
        container: ServiceContainer,
        camp: Project,
        run: models.Session,
        body: dict[str, Any],
    ) -> None:
        item = _bear(container, camp, run, "decision", DECISION)
        _sign_in(client)

        response = client.post(f"{ITEMS}/{item.id}/blocks/D1/answer", json=body)

        assert response.status_code == 400
        assert item.done_at is None

    def test_an_unknown_item_is_not_found(self, client: FlaskClient) -> None:
        unknown = uuid.uuid4()
        _sign_in(client)

        response = client.post(
            f"{ITEMS}/{unknown}/blocks/D1/answer", json={"answer": "Dome"}
        )

        assert response.status_code == 404
        assert _error(response) == f"Item {unknown} was not found"

    def test_an_id_that_is_no_uuid_is_not_found(
        self, client: FlaskClient, unrouted_requests: UnroutedRequests
    ) -> None:
        _sign_in(client)

        response = client.post(
            f"{ITEMS}/tent/blocks/D1/answer", json={"answer": "Dome"}
        )

        assert response.status_code == 404
        unrouted_requests.expect_no_id("tent")

    def test_a_block_the_item_lacks_is_not_found(
        self,
        client: FlaskClient,
        container: ServiceContainer,
        camp: Project,
        run: models.Session,
    ) -> None:
        item = _bear(container, camp, run, "decision", DECISION)
        _sign_in(client)

        response = client.post(
            f"{ITEMS}/{item.id}/blocks/D9/answer", json={"answer": "Dome"}
        )

        assert response.status_code == 404
        assert _error(response) == f"Block {item.id}/D9 was not found"

    def test_an_answer_the_record_refuses_conflicts(
        self,
        client: FlaskClient,
        container: ServiceContainer,
        camp: Project,
        run: models.Session,
    ) -> None:
        item = _bear(container, camp, run, "decision", DECISION)
        _sign_in(client)
        client.post(f"{ITEMS}/{item.id}/blocks/D1/answer", json={"answer": "Dome"})

        response = client.post(
            f"{ITEMS}/{item.id}/blocks/D1/answer", json={"answer": "Tunnel"}
        )

        assert response.status_code == 409
        assert _error(response).endswith("the item is done")

    def test_a_blank_answer_conflicts(
        self,
        client: FlaskClient,
        container: ServiceContainer,
        camp: Project,
        run: models.Session,
    ) -> None:
        item = _bear(container, camp, run, "decision", DECISION)
        _sign_in(client)

        response = client.post(
            f"{ITEMS}/{item.id}/blocks/D1/answer", json={"answer": "  "}
        )

        assert response.status_code == 409
        assert _error(response).endswith("the answer is blank")

    def test_a_caller_without_a_handle_conflicts(
        self,
        client: FlaskClient,
        container: ServiceContainer,
        camp: Project,
        run: models.Session,
    ) -> None:
        item = _bear(container, camp, run, "decision", DECISION)
        _sign_in(client, subject="subject-newcomer")

        response = client.post(
            f"{ITEMS}/{item.id}/blocks/D1/answer", json={"answer": "Dome"}
        )

        assert response.status_code == 409
        assert _error(response).endswith("you have not chosen your handle yet")

    def test_without_editor_it_is_refused(
        self,
        client: FlaskClient,
        container: ServiceContainer,
        camp: Project,
        run: models.Session,
    ) -> None:
        item = _bear(container, camp, run, "decision", DECISION)
        _sign_in(client, roles=())

        response = client.post(
            f"{ITEMS}/{item.id}/blocks/D1/answer", json={"answer": "Dome"}
        )

        assert response.status_code == 403
        assert item.done_at is None

    def test_without_a_token_it_is_unauthenticated(
        self, oidc_client: FlaskClient
    ) -> None:
        response = oidc_client.post(
            f"{ITEMS}/{uuid.uuid4()}/blocks/D1/answer", json={"answer": "Dome"}
        )

        assert response.status_code == 401


@pytest.mark.usefixtures("person")
class TestAnswerArchiveQuestion:
    """The archive question's buttons through the answer route (F5.6; DB 265)."""

    def _question(self, client: FlaskClient, camp: Project) -> dict[str, Any]:
        response = client.post(
            f"/api/projects/ui/projects/{camp.id}/transitions",
            json={"kind": "finished"},
        )
        assert response.status_code == 201
        items = client.get(f"/api/projects/ui/projects/{camp.id}/timeline").get_json()[
            "items"
        ]
        question: dict[str, Any] = items[-1]
        assert question["kind"] == "archive_question"
        return question

    def test_archive_answers_it_and_archives_the_project(
        self, client: FlaskClient, camp: Project
    ) -> None:
        _sign_in(client)
        question = self._question(client, camp)

        response = client.post(
            f"{ITEMS}/{question['id']}/blocks/D1/answer", json={"answer": "Archive"}
        )

        assert response.status_code == 204
        head = client.get(f"/api/projects/ui/projects/{camp.id}").get_json()
        assert (head["state"], head["archived"]) == ("finished", True)
        (entry,) = [
            entry
            for entry in client.get(
                f"/api/projects/ui/projects/{camp.id}/timeline"
            ).get_json()["items"]
            if entry["id"] == question["id"]
        ]
        assert (entry["done"]["cause"], entry["done"]["undo"]) == ("answered", False)

    def test_keep_answers_it_with_no_undo_and_the_project_stays(
        self, client: FlaskClient, camp: Project
    ) -> None:
        _sign_in(client)
        question = self._question(client, camp)

        response = client.post(
            f"{ITEMS}/{question['id']}/blocks/D1/answer", json={"answer": "Keep"}
        )

        assert response.status_code == 204
        head = client.get(f"/api/projects/ui/projects/{camp.id}").get_json()
        assert (head["state"], head["archived"], head["open_items"]) == (
            "finished",
            False,
            0,
        )
        undo = client.post(f"{ITEMS}/{question['id']}/undo")
        assert undo.status_code == 409
        assert "an archive question offers no undo" in _error(undo)

    def test_any_other_answer_is_refused(
        self, client: FlaskClient, camp: Project
    ) -> None:
        _sign_in(client)
        question = self._question(client, camp)

        response = client.post(
            f"{ITEMS}/{question['id']}/blocks/D1/answer", json={"answer": "Later"}
        )

        assert response.status_code == 409
        assert "an archive question is answered Archive or Keep" in _error(response)
