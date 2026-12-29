"""The testing endpoints that make people: open on every stage but prd, whatever mode the
backend is in, for a person who is signed in with the role that lets them in."""

from typing import NamedTuple

import pytest
from flask.testing import FlaskClient
from sqlalchemy import select
from sqlalchemy.orm import Session
from werkzeug.test import TestResponse

from app.config import Stage
from app.models import User, UserKind
from tests.support.people import a_person, on_the_record, told
from tests.support.signing_core import SigningCore, bearer, persons_token

PEOPLE = "/api/core/testing/people"
SERVICE_USERS = "/api/core/testing/service-users"

FERRY = {"handle": "ferry", "name": "The ferry", "subject": "subject-ferry"}

ENDPOINTS = [(PEOPLE, {"handle": "ben"}), (SERVICE_USERS, FERRY)]


@pytest.fixture
def ada(session: Session) -> User:
    person = a_person("ada", 1)
    session.add(person)
    session.flush()
    return person


class TestCreatePerson:
    def test_a_person_with_the_next_slot(
        self, client: FlaskClient, session: Session, ada: User
    ) -> None:
        answer = client.post(PEOPLE, json={"handle": "ben", "name": "Ben Example"})

        assert answer.status_code == 201
        assert answer.get_json() == {
            "handle": "ben",
            "name": "Ben Example",
            "avatar_slot": 2,
        }
        ben = session.scalars(select(User).where(User.handle == "ben")).one()
        # Nobody signs in with it.
        assert ben.subject is not None and ben.subject.startswith("invented-")

    def test_the_apps_that_follow_core_are_told_of_them(
        self, client: FlaskClient, session: Session
    ) -> None:
        client.post(PEOPLE, json={"handle": "ben"})
        client.post(SERVICE_USERS, json=FERRY)

        assert [(kind, data["handle"]) for kind, data in told(session)] == [
            ("person_changed", "ben"),
            ("person_changed", "ferry"),
        ]

    def test_without_a_name_the_handle_is_the_name(self, client: FlaskClient) -> None:
        answer = client.post(PEOPLE, json={"handle": "ben"})

        assert answer.get_json()["name"] == "ben"

    def test_a_handle_out_of_the_pattern_is_refused(self, client: FlaskClient) -> None:
        answer = client.post(PEOPLE, json={"handle": "Ben"})

        assert answer.status_code == 400
        assert answer.get_json()["error"] == (
            "Cannot choose the handle 'Ben' because a handle holds only lower-case "
            "letters, digits and hyphens"
        )

    def test_a_request_without_a_handle_is_refused(self, client: FlaskClient) -> None:
        assert client.post(PEOPLE, json={"name": "Ben"}).status_code == 400

    @pytest.mark.parametrize(
        ("handle", "cause"),
        [("ada", "another person has it"), ("agent", "it is Pilot's")],
    )
    def test_a_handle_taken_is_refused(
        self, client: FlaskClient, ada: User, handle: str, cause: str
    ) -> None:
        answer = client.post(PEOPLE, json={"handle": handle})

        assert answer.status_code == 409
        assert answer.get_json()["error"] == (
            f"Cannot choose the handle {handle!r} because {cause}"
        )


class TestCreateServiceUser:
    def test_it_makes_the_row_the_command_makes(
        self, client: FlaskClient, session: Session
    ) -> None:
        answer = client.post(SERVICE_USERS, json=FERRY)

        assert answer.status_code == 201
        assert answer.get_json() == FERRY
        made = session.scalars(select(User).where(User.handle == "ferry")).one()
        assert (made.kind_code, made.name, made.subject, made.avatar_slot) == (
            UserKind.SERVICE,
            "The ferry",
            "subject-ferry",
            None,
        )

    @pytest.mark.parametrize(
        "body",
        [
            pytest.param(FERRY | {"handle": "Ferry"}, id="a handle out of the pattern"),
            pytest.param(FERRY | {"name": " "}, id="a blank name"),
            pytest.param(FERRY | {"subject": ""}, id="a blank subject"),
            pytest.param({"handle": "ferry", "name": "The ferry"}, id="no subject"),
        ],
    )
    def test_what_names_no_service_user_is_refused(
        self, client: FlaskClient, session: Session, body: dict[str, str]
    ) -> None:
        assert client.post(SERVICE_USERS, json=body).status_code == 400
        assert on_the_record(session, UserKind.SERVICE) == []

    @pytest.mark.parametrize(
        ("other", "cause"),
        [
            pytest.param({"handle": "agent"}, "the handle is Pilot's", id="agent"),
            pytest.param({"handle": "ada"}, "the handle is taken", id="a handle taken"),
            pytest.param(
                {"subject": "subject-ada"},
                "'ada' holds the subject 'subject-ada' already",
                id="a subject that is a User's",
            ),
        ],
    )
    def test_what_the_command_refuses_conflicts(
        self,
        client: FlaskClient,
        session: Session,
        ada: User,
        other: dict[str, str],
        cause: str,
    ) -> None:
        body = FERRY | other

        answer = client.post(SERVICE_USERS, json=body)

        assert answer.status_code == 409
        assert answer.get_json()["error"] == (
            f"Cannot make the service user {body['handle']!r} because {cause}"
        )
        assert on_the_record(session, UserKind.SERVICE) == []


class _DevStage(NamedTuple):
    """A Core as the dev stage has it, in production mode and with the sign-in on, and who
    signed in there while the suite's endpoints were still open."""

    core: SigningCore
    ada: FlaskClient
    reader: FlaskClient
    services_token: str

    def made(self) -> list[str]:
        """Whom the endpoints made."""
        with self.core.container.session_maker()() as session:
            persons = on_the_record(session, UserKind.PERSON)
            return persons + on_the_record(session, UserKind.SERVICE)


def _answers(
    browser: FlaskClient, headers: dict[str, str] | None = None
) -> list[TestResponse]:
    return [browser.post(path, json=body, headers=headers) for path, body in ENDPOINTS]


class TestWhoMayCall:
    @pytest.fixture
    def stage(
        self, committed_core: SigningCore, monkeypatch: pytest.MonkeyPatch
    ) -> _DevStage:
        stage = _DevStage(
            committed_core,
            ada=committed_core.signed_in(),
            reader=committed_core.signed_in(roles=["reader"]),
            services_token=committed_core.services_token(),
        )
        monkeypatch.setattr(committed_core.settings, "flask_env", "production")
        monkeypatch.setattr(committed_core.settings, "stage", Stage("dev"))
        return stage

    def test_a_person_who_is_let_in_is_answered(self, stage: _DevStage) -> None:
        answers = _answers(stage.ada)

        assert [answer.status_code for answer in answers] == [201, 201]
        assert stage.made() == ["ben", "ferry"]

    def test_nobody_else_is(self, stage: _DevStage) -> None:
        nobody = stage.core.browser()
        made_up = stage.core.browser()
        made_up.set_cookie("access_token", "made-up")

        refused = {
            "with nothing": _answers(nobody),
            "with something made up": _answers(made_up),
            "a service": _answers(nobody, bearer(stage.services_token)),
            "a person's token in a service's header": _answers(
                nobody, bearer(persons_token(stage.ada))
            ),
            "a person without the role": _answers(stage.reader),
        }

        assert {
            who: [answer.status_code for answer in answers]
            for who, answers in refused.items()
        } == {
            "with nothing": [401, 401],
            "with something made up": [401, 401],
            "a service": [401, 401],
            "a person's token in a service's header": [401, 401],
            "a person without the role": [403, 403],
        }
        assert stage.made() == []

    @pytest.mark.parametrize("flask_env", ["production", "development", "testing"])
    def test_on_prd_nobody_is_in_any_mode(
        self, stage: _DevStage, monkeypatch: pytest.MonkeyPatch, flask_env: str
    ) -> None:
        monkeypatch.setattr(stage.core.settings, "stage", Stage("prd"))
        monkeypatch.setattr(stage.core.settings, "flask_env", flask_env)

        answers = _answers(stage.ada)

        assert [
            (answer.status_code, answer.get_json()["code"]) for answer in answers
        ] == [(400, "ROUTE_NOT_AVAILABLE")] * 2
        assert stage.made() == []
