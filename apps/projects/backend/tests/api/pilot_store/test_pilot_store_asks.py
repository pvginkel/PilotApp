"""`pilot-store`'s routes (TD §4.5, F86): the REST calls Pilot's MCP server
makes for the brain's tools, under the session's bearer, outside `/api/`,
pinned as the surface they are."""

import pytest
from flask import Flask
from flask.testing import FlaskClient
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app.models import Block, Chat, Environment, Project, User, Wait
from app.models.reference import AnswerChannel, ChatKind, SessionState
from app.services.container import ServiceContainer
from app.services.session_record_service import read_records
from tests.api.pilot_store.support import (
    ALERTS,
    ANSWERS,
    ATTACHMENTS,
    CANCELLATIONS,
    CLAIM,
    FINISH,
    ITEMS,
    MARKS,
    NOTABLE,
    NOTES,
    RESEARCHES,
    STOPS,
    WRITER_QUESTIONS,
    _bearer,
    _brain,
    _decision,
    _error,
    _registered,
    _work,
)

DRAFT = """---
title: Camp
---

```question id=Q1
```
"""


TWO_ACTIONS = "```action id=A1\n```\n\n```action id=A2\n```\n"


ONE_BLOCK = {
    "settled": "```question id=Q1\nanswer: deferred\nby: agent\n"
    "at: 2026-10-12T09:30:00Z\nto: plan\n```\n",
    "claimed": f"```action id=A1\n{CLAIM}```\n",
}


NOTE = "SR-4 read Done at 01:14; the card pass goes on"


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
        coreless_app: Flask,
        coreless_client: FlaskClient,
        session: DbSession,
        project: Project,
        environment: Environment,
    ) -> None:
        assert coreless_app.container.auth_service().enabled
        run = _brain(session, project, environment)
        item = _decision(coreless_app.container, project, run)

        response = coreless_client.post(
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
    """`POST /tools/pilot-store/marks`: `mark(item | block, done | read |
    reviewed, for?, note?)`."""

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
            {"block": "D1", "mark": "done", "for": "ada"},
            {"block": "{item}/", "mark": "done", "for": "ada"},
        ],
        ids=[
            "no-item-id",
            "another-mark",
            "no-mark",
            "an-empty-for",
            "an-empty-note",
            "no-block-id",
            "no-local-id",
        ],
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

    def test_a_persons_done_on_one_action_is_200_with_its_effect_line(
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
            project, "document", "Camp chores", run, TWO_ACTIONS
        )

        response = client.post(
            MARKS,
            json={
                "block": f"{item.id}/A1",
                "mark": "done",
                "for": "ada",
                "note": "Pitched it this morning.",
            },
            headers={**_bearer(), "Tool-Use-Id": "toolu_01"},
        )

        assert response.status_code == 200
        assert response.get_json() == {"effect": "Marked done · A1 · Camp chores"}
        done, other = session.scalars(
            select(Block).where(Block.document_id == item.id).order_by(Block.position)
        )
        assert (done.answered_by_user_id, done.via_code, done.note) == (
            person.id,
            AnswerChannel.CHAT,
            "Pitched it this morning.",
        )
        assert (done.done_at is None, other.done_at, item.done_at) == (
            False,
            None,
            None,
        )
        [stored] = read_records(session, run.id, limit=10)
        assert stored.record.payload["toolUseId"] == "toolu_01"

    @pytest.mark.parametrize(
        ("body", "cause"),
        [
            (
                {"block": "{item}/A1", "mark": "done"},
                "Done on one action is a person's, named by `for`: Pilot settles an"
                " action in the file",
            ),
            (
                {"block": "{item}/A1", "mark": "read", "for": "ada"},
                "a block takes `done` alone: Read and Reviewed are an item's",
            ),
            (
                {"block": "{item}/A1", "item": "{item}", "mark": "done", "for": "ada"},
                "a mark is on an `item` or on one action's `block`, and the call"
                " names both",
            ),
            (
                {"mark": "done", "for": "ada"},
                "a mark is on an `item` or on one action's `block`, and the call"
                " names neither",
            ),
        ],
        ids=["no-for", "read", "both", "neither"],
    )
    def test_a_blocks_mark_it_does_not_take_is_409_with_the_reason(
        self,
        client: FlaskClient,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        body: dict[str, str],
        cause: str,
    ) -> None:
        run = _brain(session, project, environment)
        item = container.document_service().bear_item(
            project, "document", "Camp chores", run, TWO_ACTIONS
        )

        response = client.post(
            MARKS,
            json={key: value.format(item=item.id) for key, value in body.items()},
            headers=_bearer(),
        )

        assert response.status_code == 409
        assert _error(response).endswith(f" because {cause}")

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
