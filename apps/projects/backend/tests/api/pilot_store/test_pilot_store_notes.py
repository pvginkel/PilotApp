"""`pilot-store`'s routes (TD §4.5, F86): the REST calls Pilot's MCP server makes for the brain's notable lines, notes and alerts."""

from typing import Any

import pytest
from flask.testing import FlaskClient
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app import models
from app.models import Effect, Environment, PilotNote, Project, SendAlert, Work
from app.models.reference import WorkTrigger
from app.services.container import ServiceContainer
from app.services.session_record_service import read_records
from tests.api.pilot_store.support import (
    ALERTS,
    NOTABLE,
    NOTES,
    _bearer,
    _brain,
    _decision,
    _error,
    _registered,
    _work,
)
from tests.support.debriefs import give_debrief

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
