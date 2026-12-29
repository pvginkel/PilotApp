"""The Users, as another app's backend asks for them. What a refused caller gets is in
`test_every_route.py`, and what the client package makes of the answers in
`test_client_package.py`."""

from datetime import UTC, datetime

from flask.testing import FlaskClient
from sqlalchemy.orm import Session

from tests.support.people import a_person, a_service_user
from tests.support.signing_core import SigningCore, bearer

PEOPLE = "/api/core/people"


class TestGetUsers:
    def test_everybody_is_there_with_what_the_other_apps_may_know(
        self, client: FlaskClient, session: Session
    ) -> None:
        created_at = datetime(2020, 10, 2, tzinfo=UTC)
        ada = a_person("ada", 1, created_at=created_at, last_seen_at=datetime.now(UTC))
        session.add_all([ada, a_service_user("ferry")])

        answer = client.get(PEOPLE)

        assert answer.status_code == 200
        body = answer.get_json()
        assert body.keys() == {"up_to", "users"}
        first, *others = body["users"]
        assert datetime.fromisoformat(first.pop("created_at")) == created_at
        assert first == {
            "id": str(ada.id),
            "kind": "person",
            "subject": "subject-ada",
            "handle": "ada",
            "name": "Ada Example",
            "email": "ada@example.com",
            "avatar_slot": 1,
            "alarms": True,
        }
        assert {user["handle"]: user["kind"] for user in others} == {
            "agent": "agent",
            "ferry": "service",
        }

    def test_one_is_there_by_their_subject(
        self, client: FlaskClient, session: Session
    ) -> None:
        session.add_all([a_person("ada", 1), a_person("ben", 2)])

        users = client.get(PEOPLE, query_string={"subject": "subject-ben"}).get_json()

        assert [user["handle"] for user in users["users"]] == ["ben"]

    def test_nobody_is_no_error(self, client: FlaskClient) -> None:
        answer = client.get(PEOPLE, query_string={"subject": "subject-nobody"})

        assert answer.status_code == 200
        assert answer.get_json()["users"] == []

    def test_who_calls_gets_no_user_by_it(self, signing_core: SigningCore) -> None:
        headers = bearer(signing_core.services_token())
        for query in ({}, {"subject": "the-ferry"}, {}):
            answer = signing_core.browser().get(
                PEOPLE, headers=headers, query_string=query
            )

        assert [user["handle"] for user in answer.get_json()["users"]] == ["agent"]
