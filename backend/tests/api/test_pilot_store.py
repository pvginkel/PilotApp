"""`pilot-store`'s routes (TD §4.5, F86): the REST calls Pilot's MCP server
makes for the brain's tools, under the session's bearer, outside `/api/`,
pinned as the surface they are."""

import uuid
from collections.abc import Iterator
from datetime import UTC, datetime
from typing import Any

import pytest
from dependency_injector import providers
from flask import Flask
from flask.testing import FlaskClient
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app import models
from app.models import (
    Attachment,
    Block,
    Chat,
    ClaimAssignment,
    Document,
    Effect,
    Environment,
    Item,
    PilotNote,
    Project,
    ResearchAssignment,
    SendAlert,
    Turn,
    User,
    Wait,
    Work,
    WriterQuestion,
)
from app.models.reference import (
    AnswerChannel,
    ChatKind,
    ProjectState,
    SessionState,
    TurnCause,
    WorkTrigger,
)
from app.services.container import ServiceContainer
from app.services.controller_client import ControllerClient
from app.services.pilot_server import token_hash
from app.services.session_record_service import read_records
from app.services.session_scope import GRANTS_FILE
from app.services.session_start_service import SessionStartService
from app.utils.after_commit import clear_after_commit_callbacks
from tests.support.debriefs import give_debrief
from tests.support.fake_controller import ServedFakeController
from tests.support.fake_sidecar import STORE_ENVIRONMENT_ID
from tests.support.grants import grants_file, put_grants, store_grants
from tests.support.starts import configured_starts
from tests.support.supervisor import Supervise

ITEMS = "/tools/pilot-store/items"
ATTACHMENTS = "/tools/pilot-store/attachments"
ANSWERS = "/tools/pilot-store/answers"
MARKS = "/tools/pilot-store/marks"
CANCELLATIONS = "/tools/pilot-store/cancellations"
STOPS = "/tools/pilot-store/stops"
FINISH = "/tools/pilot-store/finish"
WRITER_QUESTIONS = "/tools/pilot-store/writer-questions"
NOTES = "/tools/pilot-store/notes"
NOTABLE = "/tools/pilot-store/notable"
ALERTS = "/tools/pilot-store/alerts"
RESEARCHES = "/tools/pilot-store/researches"

TOKEN = "brain-token"

DECISION = """---
title: Which tent?
---

```decision id=D1
options:
  - Dome
  - Tunnel
recommend: Dome
```
"""

DRAFT = """---
title: Camp
---

```question id=Q1
```
"""

REGISTERED_TEXT = """Two asks about the camp.

```question id=Q1
```

```question id=Q2
```
"""

CLAIM = "answer: Pilot does it\nby: agent\nat: 2026-10-12T09:30:00Z\n"

ONE_BLOCK = {
    "settled": "```question id=Q1\nanswer: deferred\nby: agent\n"
    "at: 2026-10-12T09:30:00Z\nto: plan\n```\n",
    "claimed": f"```action id=A1\n{CLAIM}```\n",
}

CUT_OVER = f"""```action id=A1
{CLAIM}```

```decision id=D1
options:
  - Dome
  - Tunnel
```
"""


DUE = "2099-10-25T18:30:00Z"

CARD_WAIT = {
    "kind": "card_wait",
    "title": "SR-4 lands",
    "cards": ["SR-4"],
    "states": ["Done", "Won't fix"],
}
TIMED_WAIT = {"kind": "timed_wait", "title": "ESO refreshes", "due_at": DUE}

NOTE = "SR-4 read Done at 01:14; the card pass goes on"


def _bearer(token: str = TOKEN) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _brain(
    db: DbSession,
    project: Project,
    environment: Environment,
    kind: str = "chat",
    state: SessionState = SessionState.RUNNING,
) -> models.Session:
    """A Session of `kind` whose bearer is `TOKEN`, its one Turn in flight."""
    now = datetime.now(UTC)
    run = models.Session(
        project_id=project.id,
        environment_id=environment.id,
        kind_code=kind,
        cwd="/work/PilotProjects",
        token_hash=token_hash(TOKEN),
        state_code=state,
        turns=1,
        turn_started_at=now,
    )
    db.add(run)
    db.flush()
    db.add(
        Turn(
            session_id=run.id,
            seq=1,
            message="Go on.",
            started_at=now,
            cause_code=TurnCause.BRIEF,
        )
    )
    db.flush()
    return run


def _decision(
    container: ServiceContainer, project: Project, run: models.Session
) -> Item:
    return container.document_service().bear_item(
        project, "decision", "Which tent?", run, DECISION
    )


def _registered(
    db: DbSession,
    container: ServiceContainer,
    project: Project,
    environment: Environment,
    text: str = REGISTERED_TEXT,
) -> Item:
    worker = models.Session(
        project_id=project.id,
        environment_id=environment.id,
        kind_code="work",
        cwd="/work/Example",
        token_hash=token_hash("worker-token"),
        state_code=SessionState.IDLE,
    )
    db.add(worker)
    db.flush()
    documents = container.document_service()
    item = documents.register(project, worker, "/work/Example/survey.md").item
    documents.publish_read(db.get_one(Document, item.id), text, worker.id)
    return item


def _work(
    db: DbSession, container: ServiceContainer, project: Project
) -> models.Session:
    run = models.Session(
        project_id=project.id,
        kind_code="work",
        cwd="/work/Example",
        token_hash=token_hash("work-token"),
        state_code=SessionState.HELD,
        turns=1,
        turn_started_at=datetime.now(UTC),
    )
    db.add(run)
    db.flush()
    db.add(
        Turn(
            session_id=run.id,
            seq=1,
            message="Go.",
            started_at=datetime.now(UTC),
            cause_code=TurnCause.BRIEF,
        )
    )
    container.record_service().place_work(project, run, "Pitching the tent")
    return run


def _error(response: Any) -> str:
    error: str = response.get_json()["error"]
    return error


class TestPilotStoreRoutes:
    def test_the_surface_is_twelve_routes_outside_the_api(self, app: Flask) -> None:
        routes = sorted(
            (rule.rule, sorted(rule.methods - {"HEAD", "OPTIONS"}))
            for rule in app.url_map.iter_rules()
            if rule.endpoint.startswith("pilot_store.")
        )

        assert routes == [
            (ALERTS, ["POST"]),
            (ANSWERS, ["POST"]),
            (ATTACHMENTS, ["POST"]),
            (CANCELLATIONS, ["POST"]),
            (FINISH, ["POST"]),
            (ITEMS, ["POST"]),
            (MARKS, ["POST"]),
            (NOTABLE, ["POST"]),
            (NOTES, ["POST"]),
            (RESEARCHES, ["POST"]),
            (STOPS, ["POST"]),
            (WRITER_QUESTIONS, ["POST"]),
        ]

    def test_the_routes_are_outside_the_oidc_gate(
        self,
        oidc_app: Flask,
        oidc_client: FlaskClient,
        session: DbSession,
        project: Project,
        environment: Environment,
    ) -> None:
        assert oidc_app.container.config().oidc_enabled
        run = _brain(session, project, environment)
        item = _decision(oidc_app.container, project, run)

        response = oidc_client.post(
            MARKS,
            json={"item": str(item.id), "mark": "read", "for": "ada"},
            headers=_bearer(),
        )

        assert response.status_code == 409


class TestTheGate:
    @pytest.mark.parametrize(
        "route", [ANSWERS, MARKS, STOPS, FINISH, WRITER_QUESTIONS, RESEARCHES]
    )
    def test_no_bearer_is_401_before_the_body_is_read(
        self, client: FlaskClient, route: str
    ) -> None:
        response = client.post(route, json={})

        assert response.status_code == 401
        assert _error(response) == (
            "Cannot call pilot-store because the request carries no bearer"
        )

    def test_a_bearer_no_session_has_is_401(self, client: FlaskClient) -> None:
        response = client.post(FINISH, headers=_bearer("an-unknown-token"))

        assert response.status_code == 401
        assert _error(response) == (
            "Cannot call pilot-store because no session has the request's bearer"
        )

    def test_a_work_items_bearer_is_403(
        self,
        client: FlaskClient,
        session: DbSession,
        project: Project,
        environment: Environment,
    ) -> None:
        run = _brain(session, project, environment, "work")

        response = client.post(FINISH, headers=_bearer())

        assert response.status_code == 403
        assert _error(response) == (
            f"Cannot call pilot-store because session {run.id} is a work session,"
            " not a chat's or a job's"
        )

    def test_a_session_whose_turn_has_ended_is_403(
        self,
        client: FlaskClient,
        session: DbSession,
        project: Project,
        environment: Environment,
    ) -> None:
        run = _brain(session, project, environment, state=SessionState.IDLE)

        response = client.post(FINISH, headers=_bearer())

        assert response.status_code == 403
        assert _error(response) == (
            f"Cannot call pilot-store because session {run.id} has no turn running"
        )


class TestAnswer:
    """`POST /tools/pilot-store/answers`: `answer(block, value, for, note?, to?)`."""

    @pytest.mark.usefixtures("started")
    def test_the_answer_is_200_with_its_effect_line_and_names_the_tool_use(
        self,
        client: FlaskClient,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        person: User,
    ) -> None:
        run = _brain(session, project, environment)
        item = _decision(container, project, run)

        response = client.post(
            ANSWERS,
            json={
                "block": f"{item.id}/D1",
                "value": "Dome",
                "for": "ada",
                "note": "The dome.",
            },
            headers={**_bearer(), "Tool-Use-Id": "toolu_01"},
        )

        assert response.status_code == 200
        assert response.get_json() == {"effect": "Answered · D1 · Which tent?"}
        block = session.scalars(select(Block).where(Block.document_id == item.id)).one()
        assert (block.answer, block.answered_by_user_id, block.via_code) == (
            "Dome",
            person.id,
            AnswerChannel.CHAT,
        )
        [record] = read_records(session, run.id, limit=10)
        assert record.record.payload["toolUseId"] == "toolu_01"

    @pytest.mark.parametrize(
        "body",
        [
            {"block": "D1", "value": "Dome", "for": "ada"},
            {"block": "not-a-uuid/D1", "value": "Dome", "for": "ada"},
            {"block": "{item}/", "value": "Dome", "for": "ada"},
            {"block": "{item}/D 1", "value": "Dome", "for": "ada"},
            {"block": "{item}/D1", "value": "", "for": "ada"},
            {"block": "{item}/D1", "value": "Dome"},
            {"block": "{item}/D1", "value": "Dome", "for_": "ada"},
            {"block": "{item}/D1", "value": "Dome", "for": "ada", "via": "app"},
            {"block": "project.md/", "value": "Dome", "for": "ada"},
            {"block": "project.md/Q 1", "value": "Dome", "for": "ada"},
            {"block": "handbook.md/Q1", "value": "Dome", "for": "ada"},
        ],
        ids=[
            "a-local-id",
            "no-item-id",
            "no-local-id",
            "a-local-id-with-a-space",
            "an-empty-value",
            "no-for",
            "for-by-its-field-name",
            "another-key",
            "a-draft-block-with-no-local-id",
            "a-draft-block-with-a-space",
            "the-handbooks-block",
        ],
    )
    def test_a_body_that_is_not_a_block_an_answer_and_a_handle_is_400(
        self,
        client: FlaskClient,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        body: dict[str, str],
    ) -> None:
        run = _brain(session, project, environment)
        item = _decision(container, project, run)

        response = client.post(
            ANSWERS,
            json={key: value.format(item=item.id) for key, value in body.items()},
            headers=_bearer(),
        )

        assert response.status_code == 400

    def test_a_handle_no_person_has_is_404(
        self,
        client: FlaskClient,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        run = _brain(session, project, environment)
        item = _decision(container, project, run)

        response = client.post(
            ANSWERS,
            json={"block": f"{item.id}/D1", "value": "Dome", "for": "nobody"},
            headers=_bearer(),
        )

        assert response.status_code == 404
        assert _error(response) == "Person nobody was not found"

    def test_an_answer_the_record_refuses_is_409(
        self,
        client: FlaskClient,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        run = _brain(session, project, environment)
        item = _decision(container, project, run)

        response = client.post(
            ANSWERS,
            json={"block": f"{item.id}/D1", "value": "Dome", "for": "ada", "to": "t1"},
            headers=_bearer(),
        )

        assert response.status_code == 409
        assert _error(response).endswith("`to` goes with `deferred` alone")

    def test_in_a_drafts_definition_chat_the_drafts_ask_is_200(
        self,
        client: FlaskClient,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        container.document_service().bear_draft(project, DRAFT)
        run = _brain(session, project, environment)
        session.add(
            Chat(
                id=run.id,
                project_id=project.id,
                session_kind_code="chat",
                kind_code=ChatKind.DEFINITION,
            )
        )
        session.flush()

        response = client.post(
            ANSWERS,
            json={"block": "project.md/Q1", "value": "The lake", "for": "ada"},
            headers=_bearer(),
        )

        assert response.status_code == 200
        assert response.get_json() == {"effect": "Answered · Q1 · Camp"}

    def test_outside_a_drafts_definition_chat_the_drafts_ask_is_409(
        self,
        client: FlaskClient,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        container.document_service().bear_draft(project, DRAFT)
        _brain(session, project, environment, "job")

        response = client.post(
            ANSWERS,
            json={"block": "project.md/Q1", "value": "The lake", "for": "ada"},
            headers=_bearer(),
        )

        assert response.status_code == 409
        assert _error(response).endswith(
            "`project.md` takes answers in its draft's definition chat alone"
        )


class TestMark:
    """`POST /tools/pilot-store/marks`: `mark(item, done | read | reviewed, for?,
    note?)`."""

    def test_a_mark_is_200_with_its_effect_line(
        self,
        client: FlaskClient,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        person: User,
    ) -> None:
        run = _brain(session, project, environment)
        item = container.document_service().bear_item(
            project, "notice", "The lake is open", run, "# The lake is open\n"
        )

        response = client.post(
            MARKS,
            json={"item": str(item.id), "mark": "read", "for": "ada"},
            headers=_bearer(),
        )

        assert response.status_code == 200
        assert response.get_json() == {"effect": "Marked read · The lake is open"}
        session.refresh(item)
        assert item.done_by_user_id == person.id

    @pytest.mark.parametrize(("text", "status"), [("settled", 200), ("claimed", 409)])
    def test_pilots_own_done_takes_a_one_block_document_it_settled_and_no_claim(
        self,
        client: FlaskClient,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        text: str,
        status: int,
    ) -> None:
        _brain(session, project, environment, "job")
        item = _registered(session, container, project, environment, ONE_BLOCK[text])

        response = client.post(
            MARKS, json={"item": str(item.id), "mark": "done"}, headers=_bearer()
        )

        assert response.status_code == status
        if status == 200:
            assert response.get_json() == {"effect": "Marked done · survey.md"}
        else:
            assert _error(response).endswith("these blocks are unanswered: A1")

    @pytest.mark.parametrize(
        "body",
        [
            {"item": "not-a-uuid", "mark": "done"},
            {"item": "{item}", "mark": "answered"},
            {"item": "{item}"},
            {"item": "{item}", "mark": "done", "for": ""},
            {"item": "{item}", "mark": "done", "note": ""},
        ],
        ids=["no-item-id", "another-mark", "no-mark", "an-empty-for", "an-empty-note"],
    )
    def test_a_body_that_is_not_an_item_and_a_mark_is_400(
        self,
        client: FlaskClient,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        body: dict[str, str],
    ) -> None:
        run = _brain(session, project, environment)
        item = _decision(container, project, run)

        response = client.post(
            MARKS,
            json={key: value.format(item=item.id) for key, value in body.items()},
            headers=_bearer(),
        )

        assert response.status_code == 400

    def test_an_item_of_another_project_is_404(
        self,
        client: FlaskClient,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        person: User,
    ) -> None:
        _brain(session, project, environment)
        other = Project(created_by_user_id=person.id)
        session.add(other)
        session.flush()
        theirs = container.document_service().bear_item(
            other,
            "notice",
            "The lake is open",
            _work(session, container, other),
            "# The lake is open\n",
        )

        response = client.post(
            MARKS,
            json={"item": str(theirs.id), "mark": "read", "for": "ada"},
            headers=_bearer(),
        )

        assert response.status_code == 404
        assert _error(response) == f"Item {theirs.id} was not found"

    def test_pilots_done_with_a_note_closes_a_wait(
        self,
        client: FlaskClient,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        run = _brain(session, project, environment, "job")
        item = container.wait_service().add_card_wait(
            project, run, "SR-4 lands", ["SR-4"], ["Done"], None
        )

        response = client.post(
            MARKS,
            json={"item": str(item.id), "mark": "done", "note": NOTE},
            headers=_bearer(),
        )

        assert response.status_code == 200
        assert response.get_json() == {"effect": "Marked done · SR-4 lands"}
        session.refresh(item)
        assert (item.done_cause_code, item.consumed_session_id) == ("marked", run.id)
        assert session.get_one(Wait, item.id).done_note == NOTE

    @pytest.mark.parametrize(
        ("wait", "body", "cause"),
        [
            (
                True,
                {"mark": "done"},
                "a wait's `done` takes a `note`: what was read and when, and the"
                " action after it started",
            ),
            (
                True,
                {"mark": "done", "for": "ada", "note": NOTE},
                "a wait is closed by Pilot's own `done`, with no `for`",
            ),
            (
                False,
                {"mark": "done", "for": "ada", "note": NOTE},
                "a `note` is a wait's, at its `done`",
            ),
        ],
        ids=["wait-without-note", "wait-for-a-person", "note-on-a-decision"],
    )
    def test_a_waits_mark_without_its_note_and_a_note_elsewhere_are_409(
        self,
        client: FlaskClient,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        person: User,
        wait: bool,
        body: dict[str, str],
        cause: str,
    ) -> None:
        run = _brain(session, project, environment, "job")
        item = (
            container.wait_service().add_card_wait(
                project, run, "SR-4 lands", ["SR-4"], ["Done"], None
            )
            if wait
            else _decision(container, project, run)
        )

        response = client.post(
            MARKS, json={"item": str(item.id), **body}, headers=_bearer()
        )

        assert response.status_code == 409
        assert _error(response) == (
            f"Cannot mark item {item.id} {body['mark']} because {cause}"
        )

    def test_read_without_for_is_409(
        self,
        client: FlaskClient,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        run = _brain(session, project, environment)
        item = _decision(container, project, run)

        response = client.post(
            MARKS, json={"item": str(item.id), "mark": "read"}, headers=_bearer()
        )

        assert response.status_code == 409


class TestCancelAsk:
    """`POST /tools/pilot-store/cancellations`: `cancel_ask(item, for)`."""

    def test_a_cancel_is_200_with_its_effect_line(
        self,
        client: FlaskClient,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        person: User,
    ) -> None:
        run = _brain(session, project, environment)
        item = _decision(container, project, run)

        response = client.post(
            CANCELLATIONS,
            json={"item": str(item.id), "for": "ada"},
            headers=_bearer(),
        )

        assert response.status_code == 200
        assert response.get_json() == {"effect": "Cancelled · Which tent?"}
        session.refresh(item)
        assert (item.done_cause_code, item.done_by_user_id) == ("cancelled", person.id)

    @pytest.mark.parametrize(
        "body",
        [
            {"item": "not-a-uuid", "for": "ada"},
            {"item": "{item}"},
            {"item": "{item}", "for": ""},
            {"item": "{item}", "for": "ada", "note": "Obsolete."},
        ],
        ids=["no-item-id", "no-for", "an-empty-for", "a-note"],
    )
    def test_a_body_that_is_not_an_item_and_a_handle_is_400(
        self,
        client: FlaskClient,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        body: dict[str, str],
    ) -> None:
        run = _brain(session, project, environment)
        item = _decision(container, project, run)

        response = client.post(
            CANCELLATIONS,
            json={key: value.format(item=item.id) for key, value in body.items()},
            headers=_bearer(),
        )

        assert response.status_code == 400

    def test_an_unknown_item_and_an_unknown_person_are_404(
        self,
        client: FlaskClient,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        run = _brain(session, project, environment)
        item = _decision(container, project, run)
        # Committed, so that the refused call's rollback keeps it.
        session.commit()
        unknown = "0f8a1c2e-5b7d-4e3a-9c61-2d4f8b0e7a15"

        missing = client.post(
            CANCELLATIONS, json={"item": unknown, "for": "ada"}, headers=_bearer()
        )
        nobody = client.post(
            CANCELLATIONS, json={"item": str(item.id), "for": "zed"}, headers=_bearer()
        )

        assert (missing.status_code, nobody.status_code) == (404, 404)
        assert _error(nobody) == "Person zed was not found"

    def test_a_registered_document_is_409_naming_its_pages_cancel(
        self,
        client: FlaskClient,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        person: User,
    ) -> None:
        _brain(session, project, environment)
        item = _registered(session, container, project, environment)
        session.commit()

        response = client.post(
            CANCELLATIONS,
            json={"item": str(item.id), "for": "ada"},
            headers=_bearer(),
        )

        assert response.status_code == 409
        assert _error(response).endswith(
            "survey.md because a document a work item's run registered is called"
            " off by the Cancel on its page, which ends that run"
        )
        session.refresh(item)
        assert item.done_at is None

    def test_a_notice_and_a_work_item_are_409(
        self,
        client: FlaskClient,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        person: User,
    ) -> None:
        run = _brain(session, project, environment)
        notice = container.document_service().bear_item(
            project, "notice", "The lake is open", run, "# The lake is open\n"
        )
        work = _work(session, container, project)
        session.commit()

        read = client.post(
            CANCELLATIONS,
            json={"item": str(notice.id), "for": "ada"},
            headers=_bearer(),
        )
        running = client.post(
            CANCELLATIONS, json={"item": str(work.id), "for": "ada"}, headers=_bearer()
        )

        assert (read.status_code, running.status_code) == (409, 409)
        assert _error(read).endswith(
            "because a notice asks nothing, and takes its Read"
        )
        assert _error(running) == (
            f"Cannot cancel item {work.id} because a work item is no ask"
        )


class TestStopWork:
    """`POST /tools/pilot-store/stops`: `stop_work(item, reason)`."""

    def test_a_stop_is_200_with_its_effect_line(
        self,
        client: FlaskClient,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        _brain(session, project, environment)
        work = _work(session, container, project)

        response = client.post(STOPS, json={"item": str(work.id)}, headers=_bearer())

        assert response.status_code == 200
        assert response.get_json() == {"effect": "Stopped · Pitching the tent"}
        session.refresh(work)
        assert work.state_code == SessionState.STOPPED

    def test_with_a_reason_it_is_closed_for_good_and_200_with_its_effect_line(
        self,
        client: FlaskClient,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        _brain(session, project, environment)
        work = _work(session, container, project)
        reason = "Replaced by the pitching that takes the groundsheet in"

        response = client.post(
            STOPS, json={"item": str(work.id), "reason": reason}, headers=_bearer()
        )

        assert response.status_code == 200, response.get_json()
        assert response.get_json() == {"effect": "Closed · Pitching the tent"}
        session.refresh(work)
        assert work.state_code == SessionState.STOPPED
        item = session.get_one(Item, work.id, populate_existing=True)
        assert item.done_cause_code == "cancelled"
        assert session.get_one(Work, work.id, populate_existing=True).done_note == (
            reason
        )

    def test_a_close_the_record_refuses_is_409_with_the_reason(
        self,
        client: FlaskClient,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        _brain(session, project, environment)
        work = _work(session, container, project)
        work.state_code = SessionState.ENDED
        # Committed, so that the refused call's rollback keeps it.
        session.commit()

        response = client.post(
            STOPS,
            json={"item": str(work.id), "reason": "Replaced"},
            headers=_bearer(),
        )

        assert response.status_code == 409
        assert _error(response) == (
            "Cannot close Pitching the tent because its session has ended"
        )

    @pytest.mark.parametrize(
        "body",
        [{"item": "work"}, {"item": "{item}", "reason": ""}],
        ids=["not-an-items-id", "an-empty-reason"],
    )
    def test_a_body_that_is_not_an_item_and_a_reason_is_400(
        self,
        client: FlaskClient,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        body: dict[str, str],
    ) -> None:
        _brain(session, project, environment)
        work = _work(session, container, project)
        body = {**body, "item": body["item"].replace("{item}", str(work.id))}

        response = client.post(STOPS, json=body, headers=_bearer())

        assert response.status_code == 400
        session.refresh(work)
        assert work.state_code == SessionState.HELD

    def test_an_unknown_item_is_404_and_a_prose_item_409(
        self,
        client: FlaskClient,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        run = _brain(session, project, environment)
        item = _decision(container, project, run)
        # Committed, so that the refused call's rollback keeps it.
        session.commit()
        unknown = "0f8a1c2e-5b7d-4e3a-9c61-2d4f8b0e7a15"

        missing = client.post(STOPS, json={"item": unknown}, headers=_bearer())
        prose = client.post(STOPS, json={"item": str(item.id)}, headers=_bearer())

        assert missing.status_code == 404
        assert prose.status_code == 409
        assert _error(prose) == "Cannot stop Which tent? because it is no work item"


class TestFinish:
    """`POST /tools/pilot-store/finish`: `finish()`."""

    def test_the_finish_is_200_with_its_effect_line(
        self,
        client: FlaskClient,
        session: DbSession,
        project: Project,
        environment: Environment,
    ) -> None:
        project.state_code = ProjectState.OPEN
        project.slug = "camp"
        project.name = "Camp"
        run = _brain(session, project, environment)

        response = client.post(FINISH, json={}, headers=_bearer())

        assert response.status_code == 200
        assert response.get_json() == {"effect": "Finished · Camp"}
        session.refresh(project)
        session.refresh(run)
        assert project.state_code == ProjectState.FINISHED
        assert run.state_code == SessionState.STOPPED

    def test_with_archive_the_project_is_archived_with_the_finish(
        self,
        client: FlaskClient,
        session: DbSession,
        project: Project,
        environment: Environment,
    ) -> None:
        project.state_code = ProjectState.OPEN
        project.slug = "camp"
        project.name = "Camp"
        _brain(session, project, environment)

        response = client.post(FINISH, json={"archive": True}, headers=_bearer())

        assert response.status_code == 200
        assert response.get_json() == {"effect": "Finished and archived · Camp"}
        session.refresh(project)
        assert (project.state_code, project.archived) == (ProjectState.FINISHED, True)
        assert (
            session.scalars(
                select(Item).where(Item.kind_code == "archive_question")
            ).all()
            == []
        )

    def test_archive_false_is_a_plain_finish(
        self,
        client: FlaskClient,
        session: DbSession,
        project: Project,
        environment: Environment,
    ) -> None:
        project.state_code = ProjectState.OPEN
        project.slug = "camp"
        project.name = "Camp"
        _brain(session, project, environment)

        response = client.post(FINISH, json={"archive": False}, headers=_bearer())

        assert response.status_code == 200
        assert response.get_json() == {"effect": "Finished · Camp"}
        session.refresh(project)
        assert (project.state_code, project.archived) == (ProjectState.FINISHED, False)

    @pytest.mark.parametrize(
        "body", [{"archive": "perhaps"}, {"archive": True, "keep": True}]
    )
    def test_a_body_that_is_not_the_requests_is_400(
        self,
        client: FlaskClient,
        session: DbSession,
        project: Project,
        environment: Environment,
        body: dict[str, Any],
    ) -> None:
        project.state_code = ProjectState.OPEN
        project.slug = "camp"
        _brain(session, project, environment)
        session.commit()

        response = client.post(FINISH, json=body, headers=_bearer())

        assert response.status_code == 400
        session.refresh(project)
        assert project.state_code == ProjectState.OPEN

    def test_a_draft_is_409(
        self,
        client: FlaskClient,
        session: DbSession,
        project: Project,
        environment: Environment,
    ) -> None:
        _brain(session, project, environment)
        # Committed, so that the refused call's rollback keeps it.
        session.commit()

        response = client.post(FINISH, json={}, headers=_bearer())

        assert response.status_code == 409
        assert _error(response) == (
            "Cannot finish the untitled project because it is a draft"
        )
        assert session.scalars(select(Effect)).all() == []


class TestAskWriter:
    """`POST /tools/pilot-store/writer-questions`: `ask_writer(block,
    question)`, the block's id naming its document (R8)."""

    def test_a_question_is_201_with_the_blocks_asked(
        self,
        client: FlaskClient,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        _brain(session, project, environment, "job")
        item = _registered(session, container, project, environment)

        response = client.post(
            WRITER_QUESTIONS,
            json={"block": f"{item.id}/Q2", "question": "Which lake?"},
            headers=_bearer(),
        )

        assert response.status_code == 201
        assert response.get_json() == {"blocks": ["Q2"]}
        [question] = session.scalars(select(WriterQuestion))
        assert question.question == "Which lake?"

    @pytest.mark.parametrize(
        "body",
        [
            {"block": "Q2", "question": "Which lake?"},
            {"block": "{item}/Q2", "question": ""},
            {"question": "Which lake?"},
            {"document": "{item}", "block": "{item}/Q2", "question": "Which lake?"},
        ],
        ids=["a-local-id", "an-empty-question", "no-block", "a-document"],
    )
    def test_a_body_that_is_not_a_block_and_a_question_is_400(
        self,
        client: FlaskClient,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        body: dict[str, str],
    ) -> None:
        _brain(session, project, environment, "job")
        item = _registered(session, container, project, environment)

        response = client.post(
            WRITER_QUESTIONS,
            json={key: value.format(item=item.id) for key, value in body.items()},
            headers=_bearer(),
        )

        assert response.status_code == 400

    def test_a_chats_question_is_403(
        self,
        client: FlaskClient,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        _brain(session, project, environment, "chat")
        item = _registered(session, container, project, environment)

        response = client.post(
            WRITER_QUESTIONS,
            json={"block": f"{item.id}/Q2", "question": "Which lake?"},
            headers=_bearer(),
        )

        assert response.status_code == 403

    def test_a_block_the_document_lacks_is_404_and_one_asked_again_409(
        self,
        client: FlaskClient,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        _brain(session, project, environment, "job")
        item = _registered(session, container, project, environment)
        # Committed, so that a refused call's rollback keeps it.
        session.commit()

        def ask(local_id: str) -> Any:
            return client.post(
                WRITER_QUESTIONS,
                json={"block": f"{item.id}/{local_id}", "question": "Which?"},
                headers=_bearer(),
            )

        assert ask("Q9").status_code == 404
        assert ask("Q1").status_code == 201
        again = ask("Q1")
        assert again.status_code == 409
        assert _error(again).endswith(
            "because its writer was asked about block Q1 already"
        )


class TestAddResearches:
    """`POST /tools/pilot-store/researches`: `add_researches(item, blocks)`, a
    worker's run already going named for blocks (F65.5; DB 292, 293)."""

    def test_a_run_going_is_named_201_with_every_block_it_is_named_for(
        self,
        client: FlaskClient,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        _brain(session, project, environment, "job")
        document = _registered(session, container, project, environment)
        run = _work(session, container, project)

        response = client.post(
            RESEARCHES,
            json={"item": str(run.id), "blocks": [f"{document.id}/Q1"]},
            headers=_bearer(),
        )

        assert response.status_code == 201
        assert response.get_json() == {"blocks": [f"{document.id}/Q1"]}
        [assignment] = session.scalars(select(ResearchAssignment)).all()
        assert assignment.work_id == run.id

    @pytest.mark.parametrize(
        "body",
        [
            {"item": "{run}", "blocks": []},
            {"item": "{run}", "blocks": ["Q1"]},
            {"blocks": ["{item}/Q1"]},
            {"item": "{run}", "blocks": ["{item}/Q1"], "reason": "Waits on it"},
        ],
        ids=["no-block", "a-local-id", "no-item", "a-stray-key"],
    )
    def test_a_body_that_is_not_an_item_and_its_blocks_is_400(
        self,
        client: FlaskClient,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        body: dict[str, Any],
    ) -> None:
        _brain(session, project, environment, "job")
        document = _registered(session, container, project, environment)
        run = _work(session, container, project)

        def filled(value: Any) -> Any:
            if isinstance(value, list):
                return [filled(each) for each in value]
            return value.format(run=run.id, item=document.id)

        response = client.post(
            RESEARCHES,
            json={key: filled(value) for key, value in body.items()},
            headers=_bearer(),
        )

        assert response.status_code == 400

    def test_a_block_the_document_lacks_is_404_and_a_stopped_run_409(
        self,
        client: FlaskClient,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        _brain(session, project, environment, "job")
        document = _registered(session, container, project, environment)
        run = _work(session, container, project)
        # Committed, so that a refused call's rollback keeps it.
        session.commit()

        def name(local_id: str) -> Any:
            return client.post(
                RESEARCHES,
                json={"item": str(run.id), "blocks": [f"{document.id}/{local_id}"]},
                headers=_bearer(),
            )

        assert name("Q9").status_code == 404
        run.state_code = SessionState.STOPPED
        session.commit()
        stopped = name("Q1")
        assert stopped.status_code == 409
        assert _error(stopped) == (
            "Cannot name blocks to Pitching the tent because it is not going on:"
            " its session is stopped"
        )
        assert session.scalars(select(ResearchAssignment)).all() == []


LINES = "The third slice in a row whose test phase waited on the suite lock."


def _pass_after(
    db: DbSession,
    container: ServiceContainer,
    project: Project,
    environment: Environment,
    *,
    debriefed: bool = True,
) -> models.Session:
    """A worker's run, with its debrief where `debriefed`, and the job after
    its turn, whose bearer is `TOKEN`, its turn in flight. Committed, so that
    a refused call's rollback keeps them.

    Returns:
        The worker's run.
    """
    run = _work(db, container, project)
    if debriefed:
        give_debrief(db, run)
    job = _brain(db, project, environment, "job")
    container.record_service().place_work(
        project,
        job,
        "Pre-ruling",
        trigger=WorkTrigger.WORKER_TURN_ENDED,
        trigger_item_id=run.id,
    )
    db.commit()
    return run


def _notable(db: DbSession, run: models.Session) -> str | None:
    db.expire_all()
    return db.get_one(Work, run.id).debrief_notable


class TestWriteNotable:
    """`POST /tools/pilot-store/notable`: `write_notable(text)`, Pilot's lines
    on the debrief of the work item whose turn the job follows (DB 636)."""

    def test_the_lines_written_are_200_and_a_later_call_replaces_them(
        self,
        client: FlaskClient,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        run = _pass_after(session, container, project, environment)

        first = client.post(NOTABLE, json={"text": LINES}, headers=_bearer())

        assert first.status_code == 200
        assert first.get_json() == {"outcome": "written"}
        assert _notable(session, run) == LINES

        second = client.post(
            NOTABLE, json={"text": "Its first stop."}, headers=_bearer()
        )

        assert second.status_code == 200
        assert second.get_json() == {"outcome": "replaced"}
        assert _notable(session, run) == "Its first stop."

    def test_lines_at_the_limit_are_taken(
        self,
        client: FlaskClient,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        run = _pass_after(session, container, project, environment)

        response = client.post(NOTABLE, json={"text": "n" * 16_000}, headers=_bearer())

        assert response.status_code == 200
        assert _notable(session, run) == "n" * 16_000

    @pytest.mark.parametrize(
        "body",
        [
            {},
            {"text": ""},
            {"text": "  \n"},
            {"text": "n" * 16_001},
            {"text": 3},
            {"text": LINES, "item": "0f8a1c2e-5b7d-4e3a-9c61-2d4f8b0e7a15"},
        ],
        ids=["no-text", "empty", "blank", "long", "a-number", "an-item"],
    )
    def test_a_body_that_is_not_lines_within_the_limit_is_400_and_writes_nothing(
        self,
        client: FlaskClient,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        body: dict[str, Any],
    ) -> None:
        run = _pass_after(session, container, project, environment)

        response = client.post(NOTABLE, json=body, headers=_bearer())

        assert response.status_code == 400
        assert _notable(session, run) is None

    def test_a_chats_call_is_403(
        self,
        client: FlaskClient,
        session: DbSession,
        project: Project,
        environment: Environment,
    ) -> None:
        chat = _brain(session, project, environment, "chat")

        response = client.post(NOTABLE, json={"text": LINES}, headers=_bearer())

        assert response.status_code == 403
        assert _error(response) == (
            f"Cannot write Pilot's lines on a debrief because session {chat.id} is"
            " a chat session: the job after a work item's turn writes them"
        )

    def test_a_job_that_follows_no_work_items_turn_is_409(
        self,
        client: FlaskClient,
        session: DbSession,
        project: Project,
        environment: Environment,
    ) -> None:
        _brain(session, project, environment, "job")

        response = client.post(NOTABLE, json={"text": LINES}, headers=_bearer())

        assert response.status_code == 409
        assert _error(response) == (
            "Cannot write Pilot's lines on a debrief because this job follows no"
            " work item's turn"
        )

    def test_a_turn_that_gave_no_debrief_is_409_and_writes_nothing(
        self,
        client: FlaskClient,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        run = _pass_after(session, container, project, environment, debriefed=False)

        response = client.post(NOTABLE, json={"text": LINES}, headers=_bearer())

        assert response.status_code == 409
        assert _error(response) == (
            f"Cannot write Pilot's lines on the debrief of work item {run.id}"
            " because it gave no debrief"
        )
        assert _notable(session, run) is None

    def test_the_call_records_no_effect_and_no_line_of_the_session(
        self,
        client: FlaskClient,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        _pass_after(session, container, project, environment)

        response = client.post(
            NOTABLE,
            json={"text": LINES},
            headers=_bearer() | {"Tool-Use-Id": "toolu_01ABC"},
        )

        assert response.status_code == 200
        assert session.scalars(select(Effect)).all() == []
        for run in session.scalars(select(models.Session)):
            assert read_records(session, run.id, limit=10) == []


class TestNote:
    """`POST /tools/pilot-store/notes`: `note(item, block?, text?,
    suggested_answer?, suggested_note?, offer?)` (F86.10)."""

    def test_a_note_is_200_with_what_it_did_to_its_place(
        self,
        client: FlaskClient,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        run = _brain(session, project, environment)
        item = _decision(container, project, run)

        def note(**fields: str) -> Any:
            return client.post(
                NOTES,
                json={"item": str(item.id), "block": f"{item.id}/D1"} | fields,
                headers=_bearer(),
            )

        written = note(text="You ruled one tent.", suggested_answer="Tunnel")
        replaced = note(suggested_note="One tent")
        withdrawn = note()

        assert [
            response.status_code for response in (written, replaced, withdrawn)
        ] == [
            200,
            200,
            200,
        ]
        assert [response.get_json() for response in (written, replaced, withdrawn)] == [
            {"outcome": "written"},
            {"outcome": "replaced"},
            {"outcome": "withdrawn"},
        ]
        assert [
            (
                note.text,
                note.suggested_answer,
                note.suggested_note,
                note.withdrawn_at is None,
            )
            for note in session.scalars(select(PilotNote).order_by(PilotNote.id))
        ] == [
            ("You ruled one tent.", "Tunnel", None, True),
            (None, None, "One tent", False),
        ]

    @pytest.mark.parametrize(
        "body",
        [
            {"block": "{item}/D1", "text": "Why."},
            {"item": "{item}", "block": "D1", "text": "Why."},
            {"item": "{item}", "text": ""},
            {"item": "{item}", "text": "Why.", "urgent": "true"},
        ],
        ids=["no-item", "a-local-id", "an-empty-text", "an-unknown-field"],
    )
    def test_a_body_that_is_not_a_note_is_400(
        self,
        client: FlaskClient,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        body: dict[str, str],
    ) -> None:
        run = _brain(session, project, environment)
        item = _decision(container, project, run)

        response = client.post(
            NOTES,
            json={key: value.format(item=item.id) for key, value in body.items()},
            headers=_bearer(),
        )

        assert response.status_code == 400

    def test_a_block_the_item_lacks_is_404_and_a_refusal_409_with_its_reason(
        self,
        client: FlaskClient,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        run = _brain(session, project, environment)
        item = _decision(container, project, run)
        # Committed, so that a refused call's rollback keeps it.
        session.commit()

        lacking = client.post(
            NOTES,
            json={"item": str(item.id), "block": f"{item.id}/D9", "text": "Why."},
            headers=_bearer(),
        )
        refused = client.post(
            NOTES,
            json={"item": str(item.id), "block": f"{item.id}/D1", "offer": "Pitch"},
            headers=_bearer(),
        )

        assert lacking.status_code == 404
        assert refused.status_code == 409
        assert _error(refused) == (
            f"Cannot note {item.id}/D1 because block D1 is a decision: an offer is"
            " on an open action alone"
        )

    def test_a_work_items_session_is_403(
        self,
        client: FlaskClient,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        run = _brain(session, project, environment, "work")
        item = _decision(container, project, run)

        response = client.post(
            NOTES, json={"item": str(item.id), "text": "Why."}, headers=_bearer()
        )

        assert response.status_code == 403


class TestAlert:
    """`POST /tools/pilot-store/alerts`: `alert(item, text?, awaits?)`
    (F86.11)."""

    def test_an_alert_is_200_with_what_it_did_to_the_items_alert(
        self,
        client: FlaskClient,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        run = _brain(session, project, environment)
        first = _decision(container, project, run)
        item = _registered(session, container, project, environment)

        written = client.post(
            ALERTS,
            json={
                "item": str(item.id),
                "text": "Answer the tent first.",
                "awaits": f"{first.id}/D1",
            },
            headers=_bearer(),
        )
        withdrawn = client.post(ALERTS, json={"item": str(item.id)}, headers=_bearer())

        assert (written.status_code, written.get_json()) == (
            200,
            {"outcome": "written"},
        )
        assert (withdrawn.status_code, withdrawn.get_json()) == (
            200,
            {"outcome": "withdrawn"},
        )
        [alert] = session.scalars(select(SendAlert))
        assert (alert.text, alert.withdrawn_at is not None) == (
            "Answer the tent first.",
            True,
        )

    @pytest.mark.parametrize(
        "body",
        [
            {"text": "First.", "awaits": "{first}/D1"},
            {"item": "{item}", "text": "First.", "awaits": "D1"},
            {"item": "{item}", "text": "", "awaits": "{first}/D1"},
        ],
        ids=["no-item", "a-local-id", "an-empty-text"],
    )
    def test_a_body_that_is_not_an_alert_is_400(
        self,
        client: FlaskClient,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        body: dict[str, str],
    ) -> None:
        run = _brain(session, project, environment)
        first = _decision(container, project, run)
        item = _registered(session, container, project, environment)

        response = client.post(
            ALERTS,
            json={
                key: value.format(item=item.id, first=first.id)
                for key, value in body.items()
            },
            headers=_bearer(),
        )

        assert response.status_code == 400

    def test_an_awaited_block_its_item_lacks_is_404_and_one_alone_409(
        self,
        client: FlaskClient,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        run = _brain(session, project, environment)
        first = _decision(container, project, run)
        item = _registered(session, container, project, environment)
        # Committed, so that a refused call's rollback keeps it.
        session.commit()

        lacking = client.post(
            ALERTS,
            json={"item": str(item.id), "text": "First.", "awaits": f"{first.id}/D9"},
            headers=_bearer(),
        )
        alone = client.post(
            ALERTS, json={"item": str(item.id), "text": "First."}, headers=_bearer()
        )

        assert lacking.status_code == 404
        assert alone.status_code == 409
        assert _error(alone).endswith(
            "because an alert gives its `text` and the block it `awaits` together,"
            " or neither to take it off"
        )


ELSEWHERE = "example-elsewhere"

DESIGN = "/work/Elsewhere/design"

WORK = {
    "kind": "work",
    "title": "Renaming the badge",
    "repo": "example/Example",
    "cwd": "/work/Example",
    "brief": "Rename the badge.",
}


WORK_BY_NAME = {
    "kind": "work",
    "title": "Renaming the badge",
    "environment": ELSEWHERE,
    "cwd": "/work/Elsewhere",
    "brief": "Rename the badge.",
}


@pytest.fixture
def started(
    container: ServiceContainer,
    supervise: Supervise,
    controller_client: ControllerClient,
    fake_controller: ServedFakeController,
) -> Iterator[SessionStartService]:
    """The routes' start on a controller, its loops never run, the store's
    checkout holding its grants file."""
    store_grants(fake_controller)
    starts = configured_starts(container, supervise)
    container.session_start_service.override(providers.Object(starts))
    try:
        yield starts
    finally:
        container.session_start_service.reset_override()
        clear_after_commit_callbacks()


class TestAddItem:
    def test_a_prose_item_is_201_with_its_path_and_effect_line(
        self,
        client: FlaskClient,
        session: DbSession,
        project: Project,
        environment: Environment,
    ) -> None:
        run = _brain(session, project, environment)

        response = client.post(
            ITEMS,
            json={"kind": "notice", "title": "The lake", "for": "ada"},
            headers={**_bearer(), "Tool-Use-Id": "toolu_01"},
        )

        assert response.status_code == 201
        [item] = session.scalars(select(Item)).all()
        assert response.get_json() == {
            "id": str(item.id),
            "path": f"/work/Projects/draft-{project.number}/items/1-the-lake.md",
            "state": None,
            "held": None,
            "effect": "Added · Notice · The lake",
        }
        [record] = read_records(session, run.id, limit=10)
        assert record.record.payload["toolUseId"] == "toolu_01"

    def test_a_work_item_is_201_with_its_state_as_the_gate_left_it(
        self,
        client: FlaskClient,
        session: DbSession,
        started: SessionStartService,
        project: Project,
        environment: Environment,
    ) -> None:
        project.paused = True
        _brain(session, project, environment)

        response = client.post(ITEMS, json=WORK, headers=_bearer())

        assert response.status_code == 201
        [item] = session.scalars(select(Item)).all()
        assert response.get_json() == {
            "id": str(item.id),
            "path": None,
            "state": "held",
            "held": "paused",
            "effect": "Added · Work · Renaming the badge",
        }

    def test_a_work_item_placed_in_an_environment_by_name_is_201(
        self,
        client: FlaskClient,
        session: DbSession,
        started: SessionStartService,
        controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        project: Project,
        environment: Environment,
    ) -> None:
        fake_controller.add_environment(ELSEWHERE, name="Elsewhere-1")
        _brain(session, project, environment)

        response = client.post(ITEMS, json=WORK_BY_NAME, headers=_bearer())

        assert response.status_code == 201, response.get_json()
        [item] = session.scalars(select(Item)).all()
        assert response.get_json() == {
            "id": str(item.id),
            "path": None,
            "state": "starting",
            "held": None,
            "effect": "Added · Work · Renaming the badge",
        }
        assert session.get_one(Work, item.id).repo is None
        assert session.get_one(models.Session, item.id).environment_id == ELSEWHERE

    def test_a_work_item_in_an_environment_the_controller_does_not_have_is_404(
        self,
        client: FlaskClient,
        session: DbSession,
        started: SessionStartService,
        controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        project: Project,
        environment: Environment,
    ) -> None:
        _brain(session, project, environment)

        response = client.post(ITEMS, json=WORK_BY_NAME, headers=_bearer())

        assert response.status_code == 404
        assert _error(response) == f"Environment {ELSEWHERE} was not found"
        assert session.scalars(select(Item)).all() == []

    @pytest.mark.parametrize(
        "body",
        [
            {**WORK, "environment": ELSEWHERE},
            {key: value for key, value in WORK.items() if key != "repo"},
        ],
        ids=["two-placements", "no-placement"],
    )
    def test_a_work_item_that_names_not_exactly_one_placement_is_409(
        self,
        client: FlaskClient,
        session: DbSession,
        started: SessionStartService,
        project: Project,
        environment: Environment,
        body: dict[str, Any],
    ) -> None:
        _brain(session, project, environment)

        response = client.post(ITEMS, json=body, headers=_bearer())

        assert response.status_code == 409
        assert _error(response) == (
            "Cannot add a work item because a work item names exactly one of"
            " `repo` and `environment`"
        )
        assert session.scalars(select(Item)).all() == []

    def test_a_work_item_placed_in_the_stores_environment_is_409(
        self,
        client: FlaskClient,
        session: DbSession,
        started: SessionStartService,
        controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        project: Project,
        environment: Environment,
    ) -> None:
        _brain(session, project, environment)

        response = client.post(
            ITEMS,
            json={**WORK_BY_NAME, "environment": STORE_ENVIRONMENT_ID},
            headers=_bearer(),
        )

        assert response.status_code == 409
        assert _error(response) == (
            f"Cannot place a work item in {STORE_ENVIRONMENT_ID} because it is the"
            " store's environment, where no work item runs"
        )
        assert session.scalars(select(Item)).all() == []

    @pytest.mark.parametrize(
        "body",
        [
            {"kind": "opening", "title": "Camp"},
            {"kind": "notice", "title": ""},
            {"kind": "notice", "title": "Camp", "attachments": ["camp.md"]},
            {"kind": "notice", "title": "Camp", "attachments": ["e:/a", "e:/a"]},
            {"kind": "work", "repo": "Example"},
            {**WORK_BY_NAME, "environment": "example elsewhere"},
            {**WORK_BY_NAME, "environment": "example/elsewhere"},
            {**WORK, "claims": ["A1"]},
            {**CARD_WAIT, "states": ["Done", ""]},
            {**TIMED_WAIT, "due_at": "2099-10-25T18:30:00"},
            {**TIMED_WAIT, "due_at": "tomorrow"},
            {**WORK, "researches": ["D1"]},
        ],
    )
    def test_a_body_that_is_not_an_item_is_400(
        self,
        client: FlaskClient,
        session: DbSession,
        project: Project,
        environment: Environment,
        body: dict[str, Any],
    ) -> None:
        _brain(session, project, environment)

        response = client.post(ITEMS, json=body, headers=_bearer())

        assert response.status_code == 400
        assert session.scalars(select(Item)).all() == []

    @pytest.mark.parametrize(
        ("body", "effect"),
        [
            (CARD_WAIT, "Added · Card wait · SR-4 lands"),
            (TIMED_WAIT, "Added · Timed wait · ESO refreshes"),
        ],
    )
    def test_a_wait_is_201_with_its_effect_line(
        self,
        client: FlaskClient,
        session: DbSession,
        project: Project,
        environment: Environment,
        body: dict[str, Any],
        effect: str,
    ) -> None:
        _brain(session, project, environment, "job")

        response = client.post(ITEMS, json=body, headers=_bearer())

        assert response.status_code == 201
        [item] = session.scalars(select(Item)).all()
        assert response.get_json() == {
            "id": str(item.id),
            "path": None,
            "state": None,
            "held": None,
            "effect": effect,
        }
        wait = session.get_one(Wait, item.id)
        assert (wait.cards, wait.states, wait.due_at) == (
            body.get("cards"),
            body.get("states"),
            None
            if "due_at" not in body
            else datetime(2099, 10, 25, 18, 30, tzinfo=UTC),
        )

    @pytest.mark.parametrize(
        ("body", "cause"),
        [
            (
                {"kind": "notice", "title": "Camp", "cards": ["MD-8"]},
                "a notice item takes no `cards`",
            ),
            ({**CARD_WAIT, "due_at": DUE}, "a card_wait item takes no `due_at`"),
            ({**CARD_WAIT, "cards": []}, "its `cards` list is empty"),
            (
                {**CARD_WAIT, "cards": ["SR-4", "SR-4"]},
                "its `cards` list names `SR-4` twice",
            ),
            (
                {**CARD_WAIT, "cards": ["md-8"]},
                "`md-8` is no ticket id, `[A-Z][A-Z0-9_]*-[1-9][0-9]*`",
            ),
            (
                {**TIMED_WAIT, "due_at": "2026-10-25T18:30:00Z"},
                "its due time, 2026-10-25T18:30:00+00:00, is not ahead",
            ),
        ],
    )
    def test_a_wait_refused_or_a_field_of_another_kind_is_409(
        self,
        client: FlaskClient,
        session: DbSession,
        project: Project,
        environment: Environment,
        body: dict[str, Any],
        cause: str,
    ) -> None:
        _brain(session, project, environment)

        response = client.post(ITEMS, json=body, headers=_bearer())

        assert response.status_code == 409
        assert _error(response) == f"Cannot add a {body['kind']} item because {cause}"
        assert session.scalars(select(Item)).all() == []

    @pytest.mark.parametrize(("claim", "status"), [("A1", 201), ("D1", 409)])
    def test_a_work_item_names_the_claimed_actions_it_does(
        self,
        client: FlaskClient,
        session: DbSession,
        container: ServiceContainer,
        started: SessionStartService,
        project: Project,
        environment: Environment,
        claim: str,
        status: int,
    ) -> None:
        _brain(session, project, environment, "job")
        document = _registered(session, container, project, environment, CUT_OVER)
        session.commit()

        response = client.post(
            ITEMS,
            json={**WORK, "claims": [f"{document.id}/{claim}"]},
            headers=_bearer(),
        )

        assert response.status_code == status
        named = session.scalars(select(ClaimAssignment)).all()
        if status == 201:
            [assignment] = named
            assert str(assignment.work_id) == response.get_json()["id"]
        else:
            assert _error(response).endswith("is a decision, not an action")
            assert named == []

    @pytest.mark.parametrize(("research", "status"), [("D1", 201), ("A1", 409)])
    def test_a_work_item_names_the_blocks_it_researches(
        self,
        client: FlaskClient,
        session: DbSession,
        container: ServiceContainer,
        started: SessionStartService,
        project: Project,
        environment: Environment,
        research: str,
        status: int,
    ) -> None:
        _brain(session, project, environment, "job")
        document = _registered(session, container, project, environment, CUT_OVER)
        session.commit()

        response = client.post(
            ITEMS,
            json={**WORK, "researches": [f"{document.id}/{research}"]},
            headers=_bearer(),
        )

        assert response.status_code == status
        named = session.scalars(select(ResearchAssignment)).all()
        if status == 201:
            [assignment] = named
            assert str(assignment.work_id) == response.get_json()["id"]
        else:
            assert _error(response).endswith(" is answered")
            assert named == []

    def test_a_text_with_a_fault_is_409_and_a_task_not_in_the_plan_404(
        self,
        client: FlaskClient,
        session: DbSession,
        started: SessionStartService,
        project: Project,
        environment: Environment,
    ) -> None:
        _brain(session, project, environment)
        # Committed, so that the first refusal's rollback keeps the session.
        session.commit()

        faulty = client.post(
            ITEMS, json={"kind": "notice", "markdown": "Prose.\n"}, headers=_bearer()
        )
        stray = client.post(ITEMS, json={**WORK, "step": "nowhere"}, headers=_bearer())

        assert faulty.status_code == 409
        assert _error(faulty).startswith(
            "Cannot add a notice item because its text holds faults: the item has no"
            " title"
        )
        assert stray.status_code == 404
        assert _error(stray) == f"Plan task {project.id}/nowhere was not found"

    def test_without_a_controller_a_work_item_is_409(
        self,
        client: FlaskClient,
        session: DbSession,
        project: Project,
        environment: Environment,
    ) -> None:
        _brain(session, project, environment)

        response = client.post(ITEMS, json=WORK, headers=_bearer())

        assert response.status_code == 409
        assert _error(response) == (
            "Cannot place a work item because no controller is configured"
        )

    def test_a_work_item_whose_grants_text_is_not_read_is_502_and_one_not_held_409(
        self,
        client: FlaskClient,
        session: DbSession,
        started: SessionStartService,
        fake_controller: ServedFakeController,
        project: Project,
        environment: Environment,
    ) -> None:
        _brain(session, project, environment)
        # Committed, so that the first refusal's rollback keeps the session.
        session.commit()
        fake_controller.remove_file(STORE_ENVIRONMENT_ID, GRANTS_FILE)

        unread = client.post(ITEMS, json=WORK, headers=_bearer())
        put_grants(fake_controller, grants_file(off=None))
        not_held = client.post(ITEMS, json=WORK, headers=_bearer())

        assert unread.status_code == 502
        assert _error(unread).startswith(
            f"Cannot read {GRANTS_FILE} in environment {STORE_ENVIRONMENT_ID} because"
            " external service failed: the controller answered 404 not-found:"
        )
        assert not_held.status_code == 409
        assert _error(not_held) == (
            "Cannot add a work item because the section `## In a worker's brief` of"
            f" the store's {GRANTS_FILE} holds no text block under `Auto pilot off:`,"
            " the grants text the project's switch selects"
        )
        assert session.scalars(select(Item)).all() == []

    @pytest.mark.parametrize(("claim", "status"), [("A1", 201), ("D1", 409)])
    def test_a_work_item_that_replaces_another_closes_it_in_the_call_it_starts_in(
        self,
        client: FlaskClient,
        session: DbSession,
        container: ServiceContainer,
        started: SessionStartService,
        project: Project,
        environment: Environment,
        claim: str,
        status: int,
    ) -> None:
        """DB 650: the item replaced is closed for good by Pilot with the call's
        reason; a call refused after that close closes nothing."""
        _brain(session, project, environment, "job")
        replaced = _work(session, container, project)
        document = _registered(session, container, project, environment, CUT_OVER)
        # Committed, so that the refused call's rollback keeps them.
        session.commit()
        reason = "Replaced by the pitching that takes the groundsheet in"

        response = client.post(
            ITEMS,
            json={
                **WORK,
                "replaces": str(replaced.id),
                "reason": reason,
                "claims": [f"{document.id}/{claim}"],
            },
            headers=_bearer(),
        )

        assert response.status_code == status, response.get_json()
        item = session.get_one(Item, replaced.id, populate_existing=True)
        work = session.get_one(Work, replaced.id, populate_existing=True)
        session.refresh(replaced)
        if status == 201:
            assert response.get_json()["effect"] == "Added · Work · Renaming the badge"
            assert (item.done_cause_code, work.done_note) == ("cancelled", reason)
            assert replaced.state_code == SessionState.STOPPED
        else:
            assert _error(response).endswith("is a decision, not an action")
            assert (item.done_at, work.done_note) == (None, None)
            assert replaced.state_code == SessionState.HELD
            assert session.scalars(select(Work.id)).all() == [replaced.id]

    def test_one_that_replaces_another_takes_what_it_leaves_out_from_it(
        self,
        client: FlaskClient,
        session: DbSession,
        container: ServiceContainer,
        started: SessionStartService,
        project: Project,
        environment: Environment,
    ) -> None:
        """P-543: its `cwd`, its repository, its model and its effort."""
        _brain(session, project, environment)
        replaced = _work(session, container, project)
        replaced.cwd = "/work/Camp"
        replaced.model = "opus"
        replaced.reasoning_effort = "xhigh"
        session.get_one(Work, replaced.id).repo = "example/Camp"
        session.commit()

        response = client.post(
            ITEMS,
            json={
                "kind": "work",
                "title": "Renaming the badge",
                "brief": "Rename the badge.",
                "replaces": str(replaced.id),
                "reason": "Replaced",
            },
            headers=_bearer(),
        )

        assert response.status_code == 201, response.get_json()
        run = session.get_one(models.Session, uuid.UUID(response.get_json()["id"]))
        assert (
            session.get_one(Work, run.id).repo,
            run.environment_id,
            run.cwd,
            run.model,
            run.reasoning_effort,
        ) == ("example/Camp", None, "/work/Camp", "opus", "xhigh")

    def test_a_close_the_record_refuses_is_409_with_its_reason(
        self,
        client: FlaskClient,
        session: DbSession,
        container: ServiceContainer,
        started: SessionStartService,
        project: Project,
        environment: Environment,
    ) -> None:
        _brain(session, project, environment)
        replaced = _work(session, container, project)
        replaced.state_code = SessionState.ENDED
        # Committed, so that the refused call's rollback keeps it.
        session.commit()

        response = client.post(
            ITEMS,
            json={**WORK, "replaces": str(replaced.id), "reason": "Replaced"},
            headers=_bearer(),
        )

        assert response.status_code == 409
        assert _error(response) == (
            "Cannot close Pitching the tent because its session has ended"
        )
        assert session.scalars(select(Item.id)).all() == [replaced.id]


class TestAttachFile:
    def test_the_material_is_201_with_its_ids_and_effect_line(
        self,
        client: FlaskClient,
        session: DbSession,
        container: ServiceContainer,
        controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        project: Project,
        environment: Environment,
    ) -> None:
        fake_controller.add_environment(ELSEWHERE)
        fake_controller.put_file(ELSEWHERE, f"{DESIGN}/README.md", b"# The design\n")
        run = _brain(session, project, environment)
        item = _decision(container, project, run)

        response = client.post(
            ATTACHMENTS,
            json={"source": f"{ELSEWHERE}:{DESIGN}", "to": str(item.id)},
            headers=_bearer(),
        )

        assert response.status_code == 201
        [attachment] = session.scalars(select(Attachment)).all()
        assert response.get_json() == {
            "ids": [str(attachment.id)],
            "effect": "Attached · The design",
        }
        assert attachment.source_environment_id == ELSEWHERE

    @pytest.mark.parametrize(
        "body",
        [
            {"source": "/work/Elsewhere/design"},
            {"source": "example-elsewhere:design"},
            {"source": f"{ELSEWHERE}:{DESIGN}", "to": "camp"},
        ],
    )
    def test_a_body_that_is_not_a_source_and_an_item_is_400(
        self,
        client: FlaskClient,
        session: DbSession,
        project: Project,
        environment: Environment,
        body: dict[str, str],
    ) -> None:
        _brain(session, project, environment)

        assert client.post(ATTACHMENTS, json=body, headers=_bearer()).status_code == 400

    def test_without_to_is_409_and_an_unknown_environment_404(
        self,
        client: FlaskClient,
        session: DbSession,
        container: ServiceContainer,
        controller_client: ControllerClient,
        project: Project,
        environment: Environment,
    ) -> None:
        run = _brain(session, project, environment)
        item = _decision(container, project, run)
        # Committed, so that the first refusal's rollback keeps the session.
        session.commit()

        untargeted = client.post(
            ATTACHMENTS, json={"source": f"{ELSEWHERE}:{DESIGN}"}, headers=_bearer()
        )
        unknown = client.post(
            ATTACHMENTS,
            json={"source": f"{ELSEWHERE}:{DESIGN}", "to": str(item.id)},
            headers=_bearer(),
        )

        assert untargeted.status_code == 409
        assert unknown.status_code == 404
        assert _error(unknown) == f"Environment {ELSEWHERE} was not found"
