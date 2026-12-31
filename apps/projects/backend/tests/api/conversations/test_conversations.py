"""A calling session's conversation with Pilot through the API (F150.10,
F150.11, F150.2; DB Conversation, assertions 334 to 337; V01, V04, V18): its
opening, its read and its caller's list, each the service user's alone and
each answering to the environment that opened it."""

import uuid
from datetime import UTC, datetime

import pytest
from flask.testing import FlaskClient
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app.models import Chat, Conversation, Environment, Project, Turn, User
from app.models.reference import CloseCause, ProjectState, SessionState
from app.services.caller_environment_service import (
    CALLER_ENVIRONMENT_HEADER,
    CALLER_SESSION_HEADER,
)
from tests.api.conversations.support import (
    CALLER,
    CALLER_SESSION,
    HEADERS,
    OTHER,
    OTHERS_HEADERS,
    ROOT,
    WORDS,
    _closed,
    _made,
    _open,
    _read,
    _refusal,
    _stamp,
    _turns,
)
from tests.support.environments import add_environment
from tests.support.fake_sidecar import STORE_ENVIRONMENT_ID
from tests.support.sign_in import sign_in
from tests.support.store_updates import hold

pytestmark = pytest.mark.usefixtures("store")


def _one(conversation_id: uuid.UUID) -> str:
    return f"{ROOT}/{conversation_id}"


@pytest.mark.usefixtures("services")
class TestOpenConversation:
    def test_it_opens_the_callers_conversation_and_answers_it_201(
        self,
        client: FlaskClient,
        session: DbSession,
        opened: Project,
        fleet: User,
    ) -> None:
        response = _open(client)

        assert response.status_code == 201, response.get_json()
        body = response.get_json()
        (conversation,) = session.scalars(select(Conversation)).all()
        run = _read(session, conversation.id)
        assert body == {
            "id": str(conversation.id),
            "project_id": str(opened.id),
            "environment": CALLER,
            "session": CALLER_SESSION,
            "opened_at": _stamp(run.created_at),
            "closed_at": None,
            "close_cause": None,
            "turns": 1,
            "in_flight": True,
        }
        assert (
            conversation.project_id,
            conversation.caller_environment_id,
            conversation.caller_session,
        ) == (opened.id, CALLER, CALLER_SESSION)
        assert (run.kind_code, run.state_code) == (
            "conversation",
            SessionState.STARTING,
        )
        turn = session.scalars(select(Turn)).one()
        assert (turn.session_id, turn.seq, turn.author_user_id, turn.words) == (
            conversation.id,
            1,
            fleet.id,
            WORDS,
        )
        assert turn.message.endswith(f"\n{WORDS}")
        assert session.scalars(select(Chat)).all() == []

    def test_an_environment_pilot_has_no_row_of_is_written_one_named_by_its_id(
        self, client: FlaskClient, session: DbSession, opened: Project, fleet: User
    ) -> None:
        """The suite's app has no controller configured, so none reports it
        (V23)."""
        assert session.get(Environment, CALLER) is None

        assert _open(client).status_code == 201

        row = session.get_one(Environment, CALLER)
        assert (row.name, row.as_of) == (CALLER, None)

    def test_the_project_is_named_by_its_id_too(
        self, client: FlaskClient, session: DbSession, opened: Project, fleet: User
    ) -> None:
        response = _open(client, address=str(opened.id))

        assert response.status_code == 201
        assert response.get_json()["project_id"] == str(opened.id)

    @pytest.mark.parametrize(
        "session_header", [{}, {CALLER_SESSION_HEADER: ""}], ids=["absent", "empty"]
    )
    def test_a_call_that_names_no_session_opens_one_with_none(
        self,
        client: FlaskClient,
        session: DbSession,
        opened: Project,
        fleet: User,
        session_header: dict[str, str],
    ) -> None:
        response = client.post(
            ROOT,
            json={"address": "soup-club", "words": WORDS},
            headers={CALLER_ENVIRONMENT_HEADER: CALLER, **session_header},
        )

        assert response.status_code == 201
        assert response.get_json()["session"] is None
        assert session.scalars(select(Conversation)).one().caller_session is None

    def test_one_calling_session_opens_several_on_one_project(
        self, client: FlaskClient, session: DbSession, opened: Project, fleet: User
    ) -> None:
        first, second = _open(client), _open(client, words="And the bread?")

        assert (first.status_code, second.status_code) == (201, 201)
        assert first.get_json()["id"] != second.get_json()["id"]
        assert len(session.scalars(select(Conversation)).all()) == 2

    @pytest.mark.parametrize(
        "environment_header",
        [{}, {CALLER_ENVIRONMENT_HEADER: ""}],
        ids=["absent", "empty"],
    )
    def test_a_call_that_names_no_environment_is_400_and_nothing_opens(
        self,
        client: FlaskClient,
        session: DbSession,
        opened: Project,
        fleet: User,
        environment_header: dict[str, str],
    ) -> None:
        response = client.post(
            ROOT,
            json={"address": "soup-club", "words": WORDS},
            headers={CALLER_SESSION_HEADER: CALLER_SESSION, **environment_header},
        )

        assert response.status_code == 400
        assert response.get_json()["error"] == (
            "Cannot open a conversation with Pilot because the call names no"
            " environment, and a conversation is its calling environment's"
        )
        assert session.scalars(select(Conversation)).all() == []
        assert session.scalars(select(Environment.id)).all() == [STORE_ENVIRONMENT_ID]

    @pytest.mark.parametrize(
        "body",
        [
            {"address": "soup-club"},
            {"address": "soup-club", "words": " \n"},
            {"words": WORDS},
            {"address": "", "words": WORDS},
        ],
        ids=["no-words", "blank-words", "no-address", "empty-address"],
    )
    def test_a_body_that_is_no_opening_is_400(
        self,
        client: FlaskClient,
        session: DbSession,
        opened: Project,
        fleet: User,
        body: dict[str, str],
    ) -> None:
        response = client.post(ROOT, json=body, headers=HEADERS)

        assert response.status_code == 400
        assert session.scalars(select(Conversation)).all() == []

    def test_no_project_is_at_the_address_404(
        self, client: FlaskClient, session: DbSession, fleet: User
    ) -> None:
        response = _open(client, address="no-such-project")

        assert response.status_code == 404
        assert session.scalars(select(Conversation)).all() == []

    def test_a_draft_takes_none_409(
        self, client: FlaskClient, session: DbSession, project: Project, fleet: User
    ) -> None:
        response = _open(client, address=f"draft-{project.number}")

        assert response.status_code == 409
        assert response.get_json()["error"] == (
            "Cannot open a conversation with Pilot in the untitled project because"
            " its project is a draft"
        )
        assert session.scalars(select(Conversation)).all() == []

    def test_an_archived_project_takes_none_409(
        self, client: FlaskClient, session: DbSession, opened: Project, fleet: User
    ) -> None:
        opened.archived = True
        session.flush()

        response = _open(client)

        assert response.status_code == 409
        assert response.get_json()["error"] == (
            "Cannot open a conversation with Pilot in Soup club because its project"
            " is archived"
        )
        assert session.scalars(select(Conversation)).all() == []

    def test_under_the_stores_update_none_opens_409(
        self, client: FlaskClient, session: DbSession, opened: Project, fleet: User
    ) -> None:
        hold(session)
        session.commit()

        response = _open(client)

        assert response.status_code == 409
        assert response.get_json()["error"] == (
            "Cannot open a conversation with Pilot in Soup club because Pilot is"
            " updating"
        )
        assert session.scalars(select(Conversation)).all() == []

    def test_a_person_opens_none_409(
        self, client: FlaskClient, session: DbSession, opened: Project, person: User
    ) -> None:
        sign_in(client, person.subject)

        response = _open(client)

        assert response.status_code == 409
        assert response.get_json()["error"] == (
            "Cannot open a conversation with Pilot because you do not call as a"
            " service user"
        )
        assert session.scalars(select(Conversation)).all() == []
        assert _turns(session) == 0

    def test_without_editor_it_is_refused(
        self, client: FlaskClient, opened: Project, service_user: User
    ) -> None:
        sign_in(client, service_user.subject, roles=())

        assert _open(client).status_code == 403

    def test_without_a_token_it_is_unauthenticated(
        self, oidc_client: FlaskClient
    ) -> None:
        response = oidc_client.post(
            ROOT, json={"address": "soup-club", "words": WORDS}, headers=HEADERS
        )

        assert response.status_code == 401


class TestGetConversation:
    def test_its_caller_reads_where_it_stands_200(
        self,
        client: FlaskClient,
        session: DbSession,
        opened: Project,
        recipebox: Environment,
        fleet: User,
    ) -> None:
        opened_at = datetime(2026, 10, 12, 9, 0, tzinfo=UTC)
        closed_at = datetime(2026, 10, 12, 9, 30, tzinfo=UTC)
        run = _made(
            session,
            opened,
            recipebox,
            caller_session=CALLER_SESSION,
            opened_at=opened_at,
            opener=fleet,
        )
        _closed(session, run, closed_at, CloseCause.TIMEOUT)

        response = client.get(_one(run.id), headers=HEADERS)

        assert response.status_code == 200
        assert response.get_json() == {
            "id": str(run.id),
            "project_id": str(opened.id),
            "environment": CALLER,
            "session": CALLER_SESSION,
            "opened_at": "2026-10-12T09:00:00Z",
            "closed_at": "2026-10-12T09:30:00Z",
            "close_cause": "timeout",
            "turns": 1,
            "in_flight": False,
        }

    def test_a_later_session_of_its_environment_reads_it(
        self,
        client: FlaskClient,
        session: DbSession,
        opened: Project,
        recipebox: Environment,
        fleet: User,
    ) -> None:
        run = _made(session, opened, recipebox, caller_session="monday", opener=fleet)

        response = client.get(
            _one(run.id),
            headers={
                CALLER_ENVIRONMENT_HEADER: CALLER,
                CALLER_SESSION_HEADER: "tuesday",
            },
        )

        assert response.status_code == 200
        assert response.get_json()["session"] == "monday"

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

        anothers = client.get(_one(run.id), headers=headers)
        unknown = client.get(_one(never), headers=HEADERS)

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

        response = client.get(_one(run.id), headers=HEADERS)

        assert response.status_code == 409
        assert response.get_json()["error"] == (
            f"Cannot read the conversation {run.id} with Pilot because you do not"
            " call as a service user"
        )

    def test_without_editor_it_is_refused(
        self, client: FlaskClient, service_user: User
    ) -> None:
        sign_in(client, service_user.subject, roles=())

        assert client.get(_one(uuid.uuid4()), headers=HEADERS).status_code == 403

    def test_without_a_token_it_is_unauthenticated(
        self, oidc_client: FlaskClient
    ) -> None:
        assert oidc_client.get(_one(uuid.uuid4()), headers=HEADERS).status_code == 401


class TestListConversations:
    @pytest.fixture
    def bikes(self, session: DbSession, person: User) -> Project:
        other = Project(
            created_by_user_id=person.id,
            state_code=ProjectState.OPEN,
            slug="bike-log",
            name="Bike log",
        )
        session.add(other)
        session.flush()
        return other

    def test_it_lists_the_callers_environments_open_and_closed_in_order_200(
        self,
        client: FlaskClient,
        session: DbSession,
        opened: Project,
        bikes: Project,
        recipebox: Environment,
        fleet: User,
    ) -> None:
        automation = add_environment(session, OTHER, "Automation")
        session.add(automation)
        session.flush()
        later = _made(
            session,
            bikes,
            recipebox,
            caller_session="tuesday",
            opened_at=datetime(2026, 10, 13, 9, 0, tzinfo=UTC),
            state=SessionState.RUNNING,
            opener=fleet,
        )
        earlier = _made(
            session,
            opened,
            recipebox,
            caller_session="monday",
            opened_at=datetime(2026, 10, 12, 9, 0, tzinfo=UTC),
            opener=fleet,
        )
        _closed(
            session,
            earlier,
            datetime(2026, 10, 12, 9, 30, tzinfo=UTC),
            CloseCause.ENDED,
        )
        _made(session, opened, automation, opener=fleet)

        response = client.get(
            ROOT,
            headers={
                CALLER_ENVIRONMENT_HEADER: CALLER,
                CALLER_SESSION_HEADER: "wednesday",
            },
        )

        assert response.status_code == 200
        assert response.get_json() == {
            "conversations": [
                {
                    "id": str(earlier.id),
                    "project_id": str(opened.id),
                    "environment": CALLER,
                    "session": "monday",
                    "opened_at": "2026-10-12T09:00:00Z",
                    "closed_at": "2026-10-12T09:30:00Z",
                    "close_cause": "ended",
                    "turns": 1,
                    "in_flight": False,
                },
                {
                    "id": str(later.id),
                    "project_id": str(bikes.id),
                    "environment": CALLER,
                    "session": "tuesday",
                    "opened_at": "2026-10-13T09:00:00Z",
                    "closed_at": None,
                    "close_cause": None,
                    "turns": 1,
                    "in_flight": True,
                },
            ]
        }

    def test_an_address_lists_that_projects_alone(
        self,
        client: FlaskClient,
        session: DbSession,
        opened: Project,
        bikes: Project,
        recipebox: Environment,
        fleet: User,
    ) -> None:
        _made(session, opened, recipebox, opener=fleet)
        bike = _made(session, bikes, recipebox, opener=fleet)

        by_slug = client.get(f"{ROOT}?address=bike-log", headers=HEADERS)
        by_id = client.get(f"{ROOT}?address={bikes.id}", headers=HEADERS)

        assert by_slug.status_code == 200
        assert [row["id"] for row in by_slug.get_json()["conversations"]] == [
            str(bike.id)
        ]
        assert by_id.get_json() == by_slug.get_json()

    def test_a_call_that_names_no_environment_lists_none(
        self,
        client: FlaskClient,
        session: DbSession,
        opened: Project,
        recipebox: Environment,
        fleet: User,
    ) -> None:
        _made(session, opened, recipebox, opener=fleet)

        response = client.get(ROOT)

        assert response.status_code == 200
        assert response.get_json() == {"conversations": []}

    def test_no_project_is_at_the_address_404(
        self, client: FlaskClient, fleet: User
    ) -> None:
        response = client.get(f"{ROOT}?address=no-such-project", headers=HEADERS)

        assert response.status_code == 404

    def test_an_empty_address_is_400(self, client: FlaskClient, fleet: User) -> None:
        assert client.get(f"{ROOT}?address=", headers=HEADERS).status_code == 400

    def test_a_person_lists_none_409(self, client: FlaskClient, person: User) -> None:
        sign_in(client, person.subject)

        response = client.get(ROOT, headers=HEADERS)

        assert response.status_code == 409
        assert response.get_json()["error"] == (
            "Cannot list the conversations with Pilot because you do not call as a"
            " service user"
        )

    def test_without_editor_it_is_refused(
        self, client: FlaskClient, service_user: User
    ) -> None:
        sign_in(client, service_user.subject, roles=())

        assert client.get(ROOT, headers=HEADERS).status_code == 403

    def test_without_a_token_it_is_unauthenticated(
        self, oidc_client: FlaskClient
    ) -> None:
        assert oidc_client.get(ROOT, headers=HEADERS).status_code == 401
