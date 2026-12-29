"""/api/projects/testing: the brain's acts through a project's open chat (TEST-6)."""

import uuid
from datetime import UTC, datetime
from typing import Any

import pytest
from flask.testing import FlaskClient
from sqlalchemy.orm import Session

from app import models
from app.models import Environment, Project, Turn, User
from app.models.reference import ProjectState, SessionState, TurnCause
from app.services.container import ServiceContainer
from app.services.session_record_service import read_records
from tests.api.testing_record.support import (
    _chat_answers_path,
    _chat_cancellations_path,
    _chat_finish_path,
    _chat_stops_path,
    _items_path,
    _make,
    _place,
    _timeline_item,
)
from tests.support.chats import ChatWriter, open_chat

CHAT_DECISION = """```decision id=D1
options:
  - Dome
  - Tunnel
```
"""


@pytest.mark.usefixtures("person")
class TestCreateChatAnswer:
    @pytest.fixture
    def placed(
        self, client: FlaskClient, session: Session, environment: Environment
    ) -> tuple[str, str]:
        """A project with a decision on its timeline, and the item's id."""
        project_id = _make(client, environment_id=environment.id)
        return project_id, _place(client, project_id, "decision", CHAT_DECISION)

    def _chat(
        self,
        session: Session,
        container: ServiceContainer,
        project_id: str,
        person: User,
        *,
        running: bool = True,
    ) -> models.Session:
        """The project's chat open, a message of `person`'s in flight while
        `running`, committed so that a refused call's rollback keeps it."""
        chat = open_chat(session, session.get_one(Project, uuid.UUID(project_id)))
        ChatWriter(session, container.session_record_service(), chat).message(
            person, "The dome."
        )
        if running:
            chat.state_code = SessionState.RUNNING
        session.commit()
        return chat

    def test_the_answer_is_recorded_through_the_chat_its_effect_the_place_in_the_chat_goes_to(
        self,
        client: FlaskClient,
        session: Session,
        container: ServiceContainer,
        person: User,
        placed: tuple[str, str],
    ) -> None:
        project_id, item_id = placed
        chat = self._chat(session, container, project_id, person)

        response = client.post(
            _chat_answers_path(project_id),
            json={
                "block": f"{item_id}/D1",
                "value": "Dome",
                "for": "ada",
                "note": "The dome, it stands up in five minutes.",
                "tool_use_id": "toolu_01",
            },
        )

        assert response.status_code == 201
        assert response.get_json() == {"effect": "Answered · D1 · Which tent?"}
        [record] = [
            stored.record
            for stored in read_records(session, chat.id, limit=10)
            if stored.record.kind_code == "server"
        ]
        assert record.payload["toolUseId"] == "toolu_01"
        [block] = [
            part["block"]
            for part in _timeline_item(client, project_id, item_id)["body"]
            if part["type"] == "block"
        ]
        assert (block["answer"], block["via"], block["note"]) == (
            "Dome",
            "chat",
            "The dome, it stands up in five minutes.",
        )
        assert block["in_chat"] == {"chat": str(chat.id), "seq": record.seq}

    def test_an_unknown_project_block_or_person_is_not_found(
        self,
        client: FlaskClient,
        session: Session,
        container: ServiceContainer,
        person: User,
        placed: tuple[str, str],
    ) -> None:
        project_id, item_id = placed
        self._chat(session, container, project_id, person)
        body = {"block": f"{item_id}/D1", "value": "Dome", "for": "ada"}

        unknown = client.post(_chat_answers_path(uuid.uuid4()), json=body)
        no_block = client.post(
            _chat_answers_path(project_id), json={**body, "block": f"{item_id}/D9"}
        )
        nobody = client.post(
            _chat_answers_path(project_id), json={**body, "for": "zed"}
        )

        assert (unknown.status_code, no_block.status_code, nobody.status_code) == (
            404,
            404,
            404,
        )

    def test_a_project_with_no_chat_open_or_none_in_flight_conflicts(
        self,
        client: FlaskClient,
        session: Session,
        container: ServiceContainer,
        person: User,
        placed: tuple[str, str],
    ) -> None:
        project_id, item_id = placed
        body = {"block": f"{item_id}/D1", "value": "Dome", "for": "ada"}

        closed = client.post(_chat_answers_path(project_id), json=body)
        self._chat(session, container, project_id, person, running=False)
        idle = client.post(_chat_answers_path(project_id), json=body)

        assert (closed.status_code, idle.status_code) == (409, 409)
        assert closed.get_json()["error"].endswith(
            "because the project has no chat open"
        )
        assert idle.get_json()["error"].endswith(
            "because its chat has no turn in flight"
        )

    @pytest.mark.parametrize(
        "body",
        [
            {"block": "D1", "value": "Dome", "for": "ada"},
            {"block": "{item}/D1", "value": "", "for": "ada"},
            {"block": "{item}/D1", "value": "Dome"},
            {"block": "{item}/D1", "value": "Dome", "for": "ada", "by": "ada"},
        ],
        ids=["not-a-blocks-id", "no-answer", "no-person", "an-unknown-field"],
    )
    def test_a_body_that_is_not_an_answer_is_invalid(
        self, client: FlaskClient, placed: tuple[str, str], body: dict[str, Any]
    ) -> None:
        project_id, item_id = placed
        body = {**body, "block": body["block"].replace("{item}", item_id)}

        response = client.post(_chat_answers_path(project_id), json=body)

        assert response.status_code == 400


@pytest.mark.usefixtures("person")
class TestCreateChatCancellation:
    def _placed(self, client: FlaskClient, environment: Environment) -> tuple[str, str]:
        """A project with a decision a job of Pilot's own added, and the
        item's id."""
        project_id = _make(client, environment_id=environment.id)
        response = client.post(
            _items_path(project_id),
            json={
                "kind": "decision",
                "title": "Which tent?",
                "text": CHAT_DECISION,
                "by_pilot": True,
            },
        )
        assert response.status_code == 201, response.get_json()
        return project_id, response.get_json()["id"]

    def _chat(
        self,
        session: Session,
        container: ServiceContainer,
        project_id: str,
        person: User,
    ) -> models.Session:
        """The project's chat open, a message of `person`'s in flight,
        committed so that a refused call's rollback keeps it."""
        chat = open_chat(session, session.get_one(Project, uuid.UUID(project_id)))
        ChatWriter(session, container.session_record_service(), chat).message(
            person, "Never mind the tent."
        )
        chat.state_code = SessionState.RUNNING
        session.commit()
        return chat

    def test_the_ask_is_called_off_through_the_chat_done_cancelled_with_no_undo(
        self,
        client: FlaskClient,
        session: Session,
        container: ServiceContainer,
        person: User,
        environment: Environment,
    ) -> None:
        project_id, item_id = self._placed(client, environment)
        chat = self._chat(session, container, project_id, person)

        response = client.post(
            _chat_cancellations_path(project_id),
            json={"item": item_id, "for": "ada", "tool_use_id": "toolu_01"},
        )

        assert response.status_code == 201
        assert response.get_json() == {"effect": "Cancelled · Which tent?"}
        [record] = [
            stored.record
            for stored in read_records(session, chat.id, limit=10)
            if stored.record.kind_code == "server"
        ]
        assert record.payload["toolUseId"] == "toolu_01"
        done = _timeline_item(client, project_id, item_id)["done"]
        assert (done["cause"], done["by"]["handle"], done["undo"]) == (
            "cancelled",
            "ada",
            False,
        )

    def test_an_unknown_project_item_or_person_is_not_found(
        self,
        client: FlaskClient,
        session: Session,
        container: ServiceContainer,
        person: User,
        environment: Environment,
    ) -> None:
        project_id, item_id = self._placed(client, environment)
        self._chat(session, container, project_id, person)
        body = {"item": item_id, "for": "ada"}

        unknown = client.post(_chat_cancellations_path(uuid.uuid4()), json=body)
        no_item = client.post(
            _chat_cancellations_path(project_id),
            json={**body, "item": str(uuid.uuid4())},
        )
        nobody = client.post(
            _chat_cancellations_path(project_id), json={**body, "for": "zed"}
        )

        assert (unknown.status_code, no_item.status_code, nobody.status_code) == (
            404,
            404,
            404,
        )

    def test_a_project_with_no_chat_open_and_an_ask_the_record_refuses_conflict(
        self,
        client: FlaskClient,
        session: Session,
        container: ServiceContainer,
        person: User,
        environment: Environment,
    ) -> None:
        project_id, item_id = self._placed(client, environment)
        theirs = _place(client, project_id, "decision", CHAT_DECISION)
        body = {"item": item_id, "for": "ada"}

        closed = client.post(_chat_cancellations_path(project_id), json=body)
        self._chat(session, container, project_id, person)
        refused = client.post(
            _chat_cancellations_path(project_id), json={**body, "item": theirs}
        )

        assert (closed.status_code, refused.status_code) == (409, 409)
        assert closed.get_json()["error"].endswith(
            "because the project has no chat open"
        )
        assert refused.get_json()["error"].endswith("because it is no ask Pilot added")

    @pytest.mark.parametrize(
        "body",
        [{"item": "D1", "for": "ada"}, {"item": "{item}"}],
        ids=["not-an-items-id", "no-person"],
    )
    def test_a_body_that_is_not_an_item_and_a_handle_is_invalid(
        self, client: FlaskClient, environment: Environment, body: dict[str, Any]
    ) -> None:
        project_id, item_id = self._placed(client, environment)
        body = {**body, "item": body["item"].replace("{item}", item_id)}

        response = client.post(_chat_cancellations_path(project_id), json=body)

        assert response.status_code == 400


class TestCreateChatStop:
    REASON = "Replaced by the building that takes the latrine in"

    def _placed(
        self,
        client: FlaskClient,
        session: Session,
        container: ServiceContainer,
        person: User,
        environment: Environment,
        *,
        chat: bool = True,
    ) -> tuple[str, str]:
        """A project with a stopped work item, its chat open with a message
        of `person`'s in flight, committed so that a refused call's rollback
        keeps them; the project's id and the work item's."""
        project_id = _make(client, environment_id=environment.id)
        project = session.get_one(Project, uuid.UUID(project_id))
        now = datetime.now(UTC)
        run = models.Session(
            project_id=project.id,
            kind_code="work",
            cwd="/work/Camp",
            token_hash=uuid.uuid4().hex,
            state_code=SessionState.STOPPED,
            turns=1,
            turn_started_at=now,
            turn_ended_at=now,
        )
        session.add(run)
        session.flush()
        session.add(
            Turn(
                session_id=run.id,
                seq=1,
                message="Go.",
                started_at=now,
                ended_at=now,
                cause_code=TurnCause.BRIEF,
            )
        )
        container.record_service().place_work(project, run, "Building the camp")
        if chat:
            opened = open_chat(session, project)
            ChatWriter(session, container.session_record_service(), opened).message(
                person, "The other one builds it."
            )
            opened.state_code = SessionState.RUNNING
        session.commit()
        return project_id, str(run.id)

    def test_with_a_reason_the_work_item_is_closed_for_good_through_the_chat(
        self,
        client: FlaskClient,
        session: Session,
        container: ServiceContainer,
        person: User,
        environment: Environment,
    ) -> None:
        project_id, work_id = self._placed(
            client, session, container, person, environment
        )

        response = client.post(
            _chat_stops_path(project_id),
            json={"item": work_id, "reason": self.REASON, "tool_use_id": "toolu_01"},
        )

        assert response.status_code == 201, response.get_json()
        assert response.get_json() == {"effect": "Closed · Building the camp"}
        entry = _timeline_item(client, project_id, work_id)
        assert (
            entry["done"]["cause"],
            entry["done"]["by"]["kind"],
            entry["done"]["undo"],
            entry["work"]["note"],
        ) == ("cancelled", "agent", False, self.REASON)

    def test_an_unknown_project_or_item_is_not_found(
        self,
        client: FlaskClient,
        session: Session,
        container: ServiceContainer,
        person: User,
        environment: Environment,
    ) -> None:
        project_id, work_id = self._placed(
            client, session, container, person, environment
        )
        body = {"item": work_id, "reason": self.REASON}

        unknown = client.post(_chat_stops_path(uuid.uuid4()), json=body)
        no_item = client.post(
            _chat_stops_path(project_id), json={**body, "item": str(uuid.uuid4())}
        )

        assert (unknown.status_code, no_item.status_code) == (404, 404)

    def test_a_project_with_no_chat_open_and_a_stop_the_record_refuses_conflict(
        self,
        client: FlaskClient,
        session: Session,
        container: ServiceContainer,
        person: User,
        environment: Environment,
    ) -> None:
        closed_id, closed_work = self._placed(
            client, session, container, person, environment, chat=False
        )
        project_id, work_id = self._placed(
            client, session, container, person, environment
        )

        closed = client.post(
            _chat_stops_path(closed_id), json={"item": closed_work, "reason": "Moot"}
        )
        refused = client.post(_chat_stops_path(project_id), json={"item": work_id})

        assert (closed.status_code, refused.status_code) == (409, 409)
        assert closed.get_json()["error"].endswith(
            "because the project has no chat open"
        )
        assert refused.get_json()["error"].endswith("because it is stopped already")

    @pytest.mark.parametrize(
        "body",
        [{"item": "W1"}, {"item": "{item}", "reason": ""}],
        ids=["not-an-items-id", "an-empty-reason"],
    )
    def test_a_body_that_is_not_an_item_and_a_reason_is_invalid(
        self,
        client: FlaskClient,
        session: Session,
        container: ServiceContainer,
        person: User,
        environment: Environment,
        body: dict[str, Any],
    ) -> None:
        project_id, work_id = self._placed(
            client, session, container, person, environment
        )
        body = {**body, "item": body["item"].replace("{item}", work_id)}

        response = client.post(_chat_stops_path(project_id), json=body)

        assert response.status_code == 400


@pytest.mark.usefixtures("person")
class TestCreateChatFinish:
    def _chat(
        self,
        session: Session,
        container: ServiceContainer,
        project_id: str,
        person: User,
        *,
        running: bool = True,
    ) -> models.Session:
        """The project's chat open, a message of `person`'s in flight while
        `running`, committed so that a refused call's rollback keeps it."""
        chat = open_chat(session, session.get_one(Project, uuid.UUID(project_id)))
        ChatWriter(session, container.session_record_service(), chat).message(
            person, "We are done."
        )
        if running:
            chat.state_code = SessionState.RUNNING
        session.commit()
        return chat

    def test_with_archive_the_project_is_finished_and_archived_no_question_placed(
        self,
        client: FlaskClient,
        session: Session,
        container: ServiceContainer,
        person: User,
        environment: Environment,
    ) -> None:
        project_id = _make(client, name="Camp", environment_id=environment.id)
        chat = self._chat(session, container, project_id, person)

        response = client.post(
            _chat_finish_path(project_id),
            json={"archive": True, "tool_use_id": "toolu_01"},
        )

        assert response.status_code == 201
        assert response.get_json() == {"effect": "Finished and archived · Camp"}
        [record] = [
            stored.record
            for stored in read_records(session, chat.id, limit=10)
            if stored.record.kind_code == "server"
        ]
        assert record.payload["toolUseId"] == "toolu_01"
        project = session.get_one(Project, uuid.UUID(project_id))
        assert (project.state_code, project.archived) == (ProjectState.FINISHED, True)
        kinds = [
            item["kind"]
            for item in client.get(
                f"/api/projects/ui/projects/{project_id}/timeline"
            ).get_json()["items"]
        ]
        assert "archive_question" not in kinds

    def test_without_it_the_project_is_finished_and_asked_whether_to_archive(
        self,
        client: FlaskClient,
        session: Session,
        container: ServiceContainer,
        person: User,
        environment: Environment,
    ) -> None:
        project_id = _make(client, name="Camp", environment_id=environment.id)
        self._chat(session, container, project_id, person)

        response = client.post(_chat_finish_path(project_id), json={})

        assert response.status_code == 201
        assert response.get_json() == {"effect": "Finished · Camp"}
        project = session.get_one(Project, uuid.UUID(project_id))
        assert (project.state_code, project.archived) == (ProjectState.FINISHED, False)
        timeline = client.get(
            f"/api/projects/ui/projects/{project_id}/timeline"
        ).get_json()
        assert timeline["items"][-1]["kind"] == "archive_question"

    def test_an_unknown_project_is_not_found(self, client: FlaskClient) -> None:
        response = client.post(_chat_finish_path(uuid.uuid4()), json={})

        assert response.status_code == 404

    def test_no_chat_open_none_in_flight_or_an_archived_project_conflicts(
        self,
        client: FlaskClient,
        session: Session,
        container: ServiceContainer,
        person: User,
        environment: Environment,
    ) -> None:
        project_id = _make(client, environment_id=environment.id)

        closed = client.post(_chat_finish_path(project_id), json={})
        chat = self._chat(session, container, project_id, person, running=False)
        idle = client.post(_chat_finish_path(project_id), json={})
        chat.state_code = SessionState.RUNNING
        session.get_one(Project, uuid.UUID(project_id)).archived = True
        session.commit()
        archived = client.post(_chat_finish_path(project_id), json={})

        assert (closed.status_code, idle.status_code, archived.status_code) == (
            409,
            409,
            409,
        )
        assert closed.get_json()["error"].endswith(
            "because the project has no chat open"
        )
        assert idle.get_json()["error"].endswith(
            "because its chat has no turn in flight"
        )
        assert archived.get_json()["error"].endswith(
            "because it is archived, and an archived project takes Bring back alone"
        )

    @pytest.mark.parametrize(
        "body",
        [{"archive": "soon"}, {"archive": True, "by": "ada"}],
        ids=["not-a-flag", "an-unknown-field"],
    )
    def test_a_body_that_is_not_a_finish_is_invalid(
        self, client: FlaskClient, environment: Environment, body: dict[str, Any]
    ) -> None:
        project_id = _make(client, environment_id=environment.id)

        response = client.post(_chat_finish_path(project_id), json=body)

        assert response.status_code == 400
