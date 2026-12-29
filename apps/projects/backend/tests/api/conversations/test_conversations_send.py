"""A calling session's conversation with Pilot through the API (F150.10,
F150.11, F150.2; DB Conversation, assertions 334 to 337; V01, V04, V18): its
next message, its interrupt, its end and the read of Pilot's reply, each the
service user's alone and each answering to the environment that opened it."""

import json
import uuid
from datetime import UTC, datetime

import pytest
from flask.testing import FlaskClient
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app.models import Conversation, Environment, Project, Turn, User
from app.models.reference import CloseCause, SessionState
from app.services.supervisor import LoopHandle
from app.utils.after_commit import clear_after_commit_callbacks
from tests.api.conversations.support import (
    HEADERS,
    OTHERS_HEADERS,
    ROOT,
    Services,
    _closed,
    _made,
    _open,
    _read,
    _refusal,
    _stamp,
    _turns,
)
from tests.support.fake_controller import ServedFakeController
from tests.support.fake_sidecar import STORE_ENVIRONMENT_ID
from tests.support.sign_in import sign_in
from tests.support.store_updates import hold

pytestmark = pytest.mark.usefixtures("store")


def _messages(conversation_id: uuid.UUID) -> str:
    return f"{ROOT}/{conversation_id}/messages"


def _response(conversation_id: uuid.UUID) -> str:
    return f"{ROOT}/{conversation_id}/response"


def _interrupt(conversation_id: uuid.UUID) -> str:
    return f"{ROOT}/{conversation_id}/interrupt"


def _end(conversation_id: uuid.UUID) -> str:
    return f"{ROOT}/{conversation_id}/end"


def _row(db: DbSession, run_id: uuid.UUID) -> Conversation:
    return db.get_one(Conversation, run_id, populate_existing=True)


def _says(text: str) -> str:
    """A main-thread `assistant` line of the raw stream, one text."""
    return json.dumps(
        {
            "type": "assistant",
            "parent_tool_use_id": None,
            "message": {
                "role": "assistant",
                "content": [{"type": "text", "text": text}],
            },
        }
    )


def _idle(
    client: FlaskClient,
    db: DbSession,
    fake: ServedFakeController,
    services: Services,
    *texts: str,
) -> uuid.UUID:
    """A conversation opened through its route, its first turn ended, Pilot
    having written `texts` in it: idle on its headless session in the
    store."""
    response = _open(client)
    assert response.status_code == 201, response.get_json()
    clear_after_commit_callbacks()
    run_id = uuid.UUID(response.get_json()["id"])
    starts, relays = services
    starts.run(run_id, LoopHandle(f"start:{run_id}"))
    clear_after_commit_callbacks()
    run = _read(db, run_id)
    assert run.controller_session is not None
    fake.play(
        STORE_ENVIRONMENT_ID,
        run.controller_session,
        [
            json.dumps({"type": "system", "subtype": "init", "session_id": "thread-1"}),
            *(_says(text) for text in texts),
        ],
    )
    fake.finish(STORE_ENVIRONMENT_ID, run.controller_session, "success", "Done.")
    relays.relay(run_id, LoopHandle(f"relay:{run_id}"))
    clear_after_commit_callbacks()
    assert _read(db, run_id).state_code == SessionState.IDLE
    return run_id


class TestSendConversationMessage:
    def test_a_message_to_its_idle_conversation_is_its_next_turn_201(
        self,
        client: FlaskClient,
        session: DbSession,
        fake: ServedFakeController,
        services: Services,
        opened: Project,
        fleet: User,
    ) -> None:
        run_id = _idle(client, session, fake, services)

        response = client.post(
            _messages(run_id), json={"words": "And the bread?"}, headers=HEADERS
        )

        assert response.status_code == 201, response.get_json()
        assert response.get_json() == {
            "conversation": str(run_id),
            "seq": 2,
            "error": None,
        }
        turn = session.scalars(select(Turn).where(Turn.seq == 2)).one()
        assert (turn.session_id, turn.author_user_id, turn.message, turn.words) == (
            run_id,
            fleet.id,
            "And the bread?",
            "And the bread?",
        )
        assert _read(session, run_id).state_code == SessionState.RUNNING

    def test_a_message_the_controller_fails_is_201_with_the_turns_error(
        self,
        client: FlaskClient,
        session: DbSession,
        fake: ServedFakeController,
        services: Services,
        opened: Project,
        fleet: User,
    ) -> None:
        run_id = _idle(client, session, fake, services)
        fake.unreachable(STORE_ENVIRONMENT_ID)

        response = client.post(
            _messages(run_id), json={"words": "And the bread?"}, headers=HEADERS
        )

        assert response.status_code == 201, response.get_json()
        turn = session.scalars(select(Turn).where(Turn.seq == 2)).one()
        assert turn.error is not None and "502 worker-unreachable" in turn.error
        assert response.get_json() == {
            "conversation": str(run_id),
            "seq": 2,
            "error": turn.error,
        }

    def test_a_message_while_a_turn_is_in_flight_is_409_and_nothing_is_queued(
        self,
        client: FlaskClient,
        session: DbSession,
        services: Services,
        opened: Project,
        fleet: User,
    ) -> None:
        run_id = uuid.UUID(_open(client).get_json()["id"])

        response = client.post(
            _messages(run_id), json={"words": "And the bread?"}, headers=HEADERS
        )

        assert response.status_code == 409
        assert response.get_json()["error"] == (
            "Cannot send a message to Pilot in Soup club because a turn of its"
            " conversation is in flight"
        )
        assert _turns(session) == 1

    def test_a_closed_conversation_takes_none_409(
        self,
        client: FlaskClient,
        session: DbSession,
        opened: Project,
        recipebox: Environment,
        fleet: User,
    ) -> None:
        run = _made(session, opened, recipebox, opener=fleet)
        _closed(session, run, datetime.now(UTC), CloseCause.ENDED)

        response = client.post(
            _messages(run.id), json={"words": "Still there?"}, headers=HEADERS
        )

        assert response.status_code == 409
        assert response.get_json()["error"] == (
            "Cannot send a message to Pilot in Soup club because its conversation"
            " is closed"
        )
        assert _turns(session) == 1

    def test_under_the_stores_update_none_is_taken_409(
        self,
        client: FlaskClient,
        session: DbSession,
        opened: Project,
        recipebox: Environment,
        fleet: User,
    ) -> None:
        run = _made(session, opened, recipebox, opener=fleet)
        hold(session)
        session.commit()

        response = client.post(
            _messages(run.id), json={"words": "Still there?"}, headers=HEADERS
        )

        assert response.status_code == 409
        assert response.get_json()["error"] == (
            "Cannot send a message to Pilot in Soup club because Pilot is updating"
        )
        assert _turns(session) == 1

    @pytest.mark.parametrize(
        "headers", [OTHERS_HEADERS, {}], ids=["another-environment", "no-environment"]
    )
    def test_another_callers_takes_none_and_is_answered_as_an_id_that_never_was_404(
        self,
        client: FlaskClient,
        session: DbSession,
        opened: Project,
        recipebox: Environment,
        fleet: User,
        headers: dict[str, str],
    ) -> None:
        run = _made(session, opened, recipebox, opener=fleet)
        never = uuid.uuid4()

        anothers = client.post(
            _messages(run.id), json={"words": "Mine now."}, headers=headers
        )
        unknown = client.post(
            _messages(never), json={"words": "Mine now."}, headers=HEADERS
        )

        assert (anothers.status_code, unknown.status_code) == (404, 404)
        assert _refusal(anothers, run.id) == _refusal(unknown, never)
        assert _turns(session) == 1
        assert _read(session, run.id).state_code == SessionState.IDLE

    @pytest.mark.parametrize("body", [{}, {"words": " \n"}], ids=["none", "blank"])
    def test_a_message_without_words_is_400(
        self,
        client: FlaskClient,
        session: DbSession,
        opened: Project,
        recipebox: Environment,
        fleet: User,
        body: dict[str, str],
    ) -> None:
        run = _made(session, opened, recipebox, opener=fleet)

        response = client.post(_messages(run.id), json=body, headers=HEADERS)

        assert response.status_code == 400
        assert _turns(session) == 1

    def test_a_person_sends_none_409(
        self,
        client: FlaskClient,
        session: DbSession,
        opened: Project,
        recipebox: Environment,
        service_user: User,
        person: User,
    ) -> None:
        run = _made(session, opened, recipebox, opener=service_user)
        sign_in(client, person.subject)

        response = client.post(
            _messages(run.id), json={"words": "Let me in."}, headers=HEADERS
        )

        assert response.status_code == 409
        assert response.get_json()["error"] == (
            f"Cannot send a message to Pilot in the conversation {run.id} because"
            " you do not call as a service user"
        )
        assert _turns(session) == 1

    def test_without_editor_it_is_refused(
        self, client: FlaskClient, service_user: User
    ) -> None:
        sign_in(client, service_user.subject, roles=())

        response = client.post(
            _messages(uuid.uuid4()), json={"words": "Hi"}, headers=HEADERS
        )

        assert response.status_code == 403

    def test_without_a_token_it_is_unauthenticated(
        self, oidc_client: FlaskClient
    ) -> None:
        response = oidc_client.post(
            _messages(uuid.uuid4()), json={"words": "Hi"}, headers=HEADERS
        )

        assert response.status_code == 401


class TestGetConversationResponse:
    """`GET /api/projects/conversations/<id>/response` (F150.10; V01, V02): Pilot's
    reply as it stands, answered at once."""

    def test_a_turn_in_flight_is_running_and_is_answered_at_once_200(
        self, client: FlaskClient, services: Services, opened: Project, fleet: User
    ) -> None:
        run_id = uuid.UUID(_open(client).get_json()["id"])
        clear_after_commit_callbacks()

        response = client.get(_response(run_id), headers=HEADERS)

        assert response.status_code == 200, response.get_json()
        assert response.get_json() == {"turn": None, "state": "running", "text": None}

    def test_an_ended_turn_is_done_with_what_pilot_wrote_200(
        self,
        client: FlaskClient,
        session: DbSession,
        fake: ServedFakeController,
        services: Services,
        opened: Project,
        fleet: User,
    ) -> None:
        run_id = _idle(
            client, session, fake, services, "Reading the plan.", "It simmers."
        )

        response = client.get(_response(run_id), headers=HEADERS)

        assert response.status_code == 200, response.get_json()
        assert response.get_json() == {
            "turn": 1,
            "state": "done",
            "text": "Reading the plan.\n\n---\n\nIt simmers.",
        }

    def test_a_start_interrupted_unsent_is_interrupted_with_no_text_200(
        self,
        client: FlaskClient,
        session: DbSession,
        services: Services,
        opened: Project,
        fleet: User,
    ) -> None:
        """Its start is stopped before its brief went out: the Turn ends
        unsent with the interrupt."""
        run_id = uuid.UUID(_open(client).get_json()["id"])
        clear_after_commit_callbacks()
        assert client.post(_interrupt(run_id), headers=HEADERS).status_code == 200
        clear_after_commit_callbacks()

        response = client.get(_response(run_id), headers=HEADERS)

        assert response.get_json() == {"turn": 1, "state": "interrupted", "text": None}

    def test_a_closed_conversation_answers_its_last_reply_200(
        self,
        client: FlaskClient,
        session: DbSession,
        fake: ServedFakeController,
        services: Services,
        opened: Project,
        fleet: User,
    ) -> None:
        run_id = _idle(client, session, fake, services, "It simmers.")
        assert client.post(_end(run_id), headers=HEADERS).status_code == 200
        clear_after_commit_callbacks()

        response = client.get(_response(run_id), headers=HEADERS)

        assert response.status_code == 200, response.get_json()
        assert response.get_json() == {
            "turn": 1,
            "state": "done",
            "text": "It simmers.",
        }

    @pytest.mark.parametrize(
        "headers", [OTHERS_HEADERS, {}], ids=["another-environment", "no-environment"]
    )
    def test_another_callers_is_answered_as_an_id_that_never_was_404(
        self,
        client: FlaskClient,
        session: DbSession,
        opened: Project,
        recipebox: Environment,
        fleet: User,
        headers: dict[str, str],
    ) -> None:
        run = _made(session, opened, recipebox, opener=fleet)
        never = uuid.uuid4()

        anothers = client.get(_response(run.id), headers=headers)
        unknown = client.get(_response(never), headers=HEADERS)

        assert (anothers.status_code, unknown.status_code) == (404, 404)
        assert anothers.get_json()["error"] == f"Conversation {run.id} was not found"
        assert _refusal(anothers, run.id) == _refusal(unknown, never)

    def test_a_person_reads_none_409(
        self,
        client: FlaskClient,
        session: DbSession,
        opened: Project,
        recipebox: Environment,
        service_user: User,
        person: User,
    ) -> None:
        run = _made(session, opened, recipebox, opener=service_user)
        sign_in(client, person.subject)

        response = client.get(_response(run.id), headers=HEADERS)

        assert response.status_code == 409
        assert response.get_json()["error"] == (
            f"Cannot read Pilot's reply in the conversation {run.id} because you do"
            " not call as a service user"
        )

    def test_without_editor_it_is_refused(
        self, client: FlaskClient, service_user: User
    ) -> None:
        sign_in(client, service_user.subject, roles=())

        assert client.get(_response(uuid.uuid4()), headers=HEADERS).status_code == 403

    def test_without_a_token_it_is_unauthenticated(
        self, oidc_client: FlaskClient
    ) -> None:
        response = oidc_client.get(_response(uuid.uuid4()), headers=HEADERS)

        assert response.status_code == 401


class TestInterruptConversation:
    def test_it_stops_the_turn_in_flight_and_keeps_the_conversation_200(
        self,
        client: FlaskClient,
        session: DbSession,
        services: Services,
        opened: Project,
        fleet: User,
    ) -> None:
        run_id = uuid.UUID(_open(client).get_json()["id"])
        clear_after_commit_callbacks()

        response = client.post(_interrupt(run_id), headers=HEADERS)

        assert response.status_code == 200, response.get_json()
        body = response.get_json()
        assert (body["id"], body["closed_at"], body["close_cause"]) == (
            str(run_id),
            None,
            None,
        )
        assert _read(session, run_id).state_code == SessionState.STOPPED
        assert _row(session, run_id).closed_at is None

    def test_with_no_turn_in_flight_it_changes_nothing_200(
        self,
        client: FlaskClient,
        session: DbSession,
        opened: Project,
        recipebox: Environment,
        fleet: User,
    ) -> None:
        run = _made(session, opened, recipebox, opener=fleet)

        response = client.post(_interrupt(run.id), headers=HEADERS)

        assert response.status_code == 200
        assert response.get_json()["in_flight"] is False
        assert _read(session, run.id).state_code == SessionState.IDLE

    @pytest.mark.parametrize(
        "headers", [OTHERS_HEADERS, {}], ids=["another-environment", "no-environment"]
    )
    def test_another_callers_runs_on_and_is_answered_as_an_id_that_never_was_404(
        self,
        client: FlaskClient,
        session: DbSession,
        opened: Project,
        recipebox: Environment,
        fleet: User,
        headers: dict[str, str],
    ) -> None:
        run = _made(
            session, opened, recipebox, state=SessionState.RUNNING, opener=fleet
        )
        never = uuid.uuid4()

        anothers = client.post(_interrupt(run.id), headers=headers)
        unknown = client.post(_interrupt(never), headers=HEADERS)

        assert (anothers.status_code, unknown.status_code) == (404, 404)
        assert _refusal(anothers, run.id) == _refusal(unknown, never)
        assert _read(session, run.id).state_code == SessionState.RUNNING

    def test_a_person_interrupts_none_409(
        self,
        client: FlaskClient,
        session: DbSession,
        opened: Project,
        recipebox: Environment,
        service_user: User,
        person: User,
    ) -> None:
        run = _made(
            session, opened, recipebox, state=SessionState.RUNNING, opener=service_user
        )
        sign_in(client, person.subject)

        response = client.post(_interrupt(run.id), headers=HEADERS)

        assert response.status_code == 409
        assert response.get_json()["error"] == (
            f"Cannot interrupt the conversation {run.id} with Pilot because you do"
            " not call as a service user"
        )
        assert _read(session, run.id).state_code == SessionState.RUNNING

    def test_without_editor_it_is_refused(
        self, client: FlaskClient, service_user: User
    ) -> None:
        sign_in(client, service_user.subject, roles=())

        response = client.post(_interrupt(uuid.uuid4()), headers=HEADERS)

        assert response.status_code == 403

    def test_without_a_token_it_is_unauthenticated(
        self, oidc_client: FlaskClient
    ) -> None:
        response = oidc_client.post(_interrupt(uuid.uuid4()), headers=HEADERS)

        assert response.status_code == 401


class TestEndConversation:
    def test_it_closes_the_conversation_ended_200(
        self,
        client: FlaskClient,
        session: DbSession,
        opened: Project,
        recipebox: Environment,
        fleet: User,
    ) -> None:
        run = _made(session, opened, recipebox, opener=fleet)

        response = client.post(_end(run.id), headers=HEADERS)

        assert response.status_code == 200, response.get_json()
        row = _row(session, run.id)
        assert row.closed_at is not None
        assert row.close_cause_code is CloseCause.ENDED
        body = response.get_json()
        assert (body["id"], body["closed_at"], body["close_cause"]) == (
            str(run.id),
            _stamp(row.closed_at),
            "ended",
        )

    def test_a_turn_in_flight_is_stopped_first(
        self,
        client: FlaskClient,
        session: DbSession,
        services: Services,
        opened: Project,
        fleet: User,
    ) -> None:
        run_id = uuid.UUID(_open(client).get_json()["id"])
        clear_after_commit_callbacks()

        response = client.post(_end(run_id), headers=HEADERS)

        assert response.status_code == 200, response.get_json()
        assert response.get_json()["close_cause"] == "ended"
        assert _read(session, run_id).state_code == SessionState.STOPPED

    def test_one_closed_already_stays_as_it_closed_200(
        self,
        client: FlaskClient,
        session: DbSession,
        opened: Project,
        recipebox: Environment,
        fleet: User,
    ) -> None:
        run = _made(session, opened, recipebox, opener=fleet)
        closed_at = datetime(2026, 10, 12, 9, 30, tzinfo=UTC)
        _closed(session, run, closed_at, CloseCause.FINISHED)

        response = client.post(_end(run.id), headers=HEADERS)

        assert response.status_code == 200
        body = response.get_json()
        assert (body["closed_at"], body["close_cause"]) == (
            "2026-10-12T09:30:00Z",
            "finished",
        )

    @pytest.mark.parametrize(
        "headers", [OTHERS_HEADERS, {}], ids=["another-environment", "no-environment"]
    )
    def test_another_callers_stays_open_and_is_answered_as_an_id_that_never_was_404(
        self,
        client: FlaskClient,
        session: DbSession,
        opened: Project,
        recipebox: Environment,
        fleet: User,
        headers: dict[str, str],
    ) -> None:
        run = _made(session, opened, recipebox, opener=fleet)
        never = uuid.uuid4()

        anothers = client.post(_end(run.id), headers=headers)
        unknown = client.post(_end(never), headers=HEADERS)

        assert (anothers.status_code, unknown.status_code) == (404, 404)
        assert _refusal(anothers, run.id) == _refusal(unknown, never)
        assert _row(session, run.id).closed_at is None

    def test_a_person_ends_none_409(
        self,
        client: FlaskClient,
        session: DbSession,
        opened: Project,
        recipebox: Environment,
        service_user: User,
        person: User,
    ) -> None:
        run = _made(session, opened, recipebox, opener=service_user)
        sign_in(client, person.subject)

        response = client.post(_end(run.id), headers=HEADERS)

        assert response.status_code == 409
        assert response.get_json()["error"] == (
            f"Cannot end the conversation {run.id} with Pilot because you do not"
            " call as a service user"
        )
        assert _row(session, run.id).closed_at is None

    def test_without_editor_it_is_refused(
        self, client: FlaskClient, service_user: User
    ) -> None:
        sign_in(client, service_user.subject, roles=())

        assert client.post(_end(uuid.uuid4()), headers=HEADERS).status_code == 403

    def test_without_a_token_it_is_unauthenticated(
        self, oidc_client: FlaskClient
    ) -> None:
        assert oidc_client.post(_end(uuid.uuid4()), headers=HEADERS).status_code == 401
