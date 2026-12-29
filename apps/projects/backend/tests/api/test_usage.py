"""/api/projects/ui/usage: the week's usage, which the usage ring, its popover and its
buttons show (F196)."""

from datetime import UTC, datetime, timedelta

from flask.testing import FlaskClient
from sqlalchemy.orm import Session

from app.models import UsageReading, User, WindowShare
from app.models.reference import UsageWindow
from tests.support.usage_answers import usage_answer

USAGE = "/api/projects/ui/usage"


class TestGetUsage:
    def test_before_the_first_reading_its_parts_are_null_or_empty(
        self, client: FlaskClient
    ) -> None:
        response = client.get(USAGE)

        assert response.status_code == 200
        assert response.get_json() == {
            "share": None,
            "stops_at": 0.9,
            "as_of": None,
            "limits": [],
            "products": [],
            "ahead": None,
        }

    def test_the_latest_readings_with_what_may_be_made_ahead(
        self, client: FlaskClient, session: Session
    ) -> None:
        now = datetime.now(UTC).replace(microsecond=0)
        resets_at = now + timedelta(days=1)
        reading = UsageReading(
            taken_at=now, received_at=now, stale=True, answer=usage_answer(62)
        )
        session.add(reading)
        session.flush()
        session.add(
            WindowShare(
                reading_id=reading.id,
                window_code=UsageWindow.SEVEN_DAY,
                share=0.62,
                resets_at=resets_at,
            )
        )
        session.flush()

        body = client.get(USAGE).get_json()

        assert body == {
            "share": 0.62,
            "stops_at": 0.9,
            "as_of": now.isoformat().replace("+00:00", "Z"),
            "limits": [
                {
                    "kind": "week",
                    "name": None,
                    "model": None,
                    "share": 0.62,
                    "resets_at": "2031-03-13T06:00:00.250000Z",
                },
                {
                    "kind": "week_model",
                    "name": None,
                    "model": "Heron",
                    "share": 0.125,
                    "resets_at": "2031-03-13T06:00:00.250000Z",
                },
            ],
            "products": [
                {"name": "Workbench", "share": 0.7},
                {"name": "Sketchpad", "share": 0.3},
            ],
            "ahead": {
                "ahead_of": 0.9,
                "offers": [
                    {"kind": "allowance", "target": 0.95},
                    {"kind": "run_out", "target": None},
                ],
                "given": None,
            },
        }

    def test_what_it_offers_is_what_a_press_ahead_takes(
        self, client: FlaskClient, session: Session, person: User
    ) -> None:
        """The halt as it names it, given and then taken back by the id it
        shows."""
        now = datetime.now(UTC)
        reading = UsageReading(taken_at=now, received_at=now, stale=False)
        session.add(reading)
        session.flush()
        session.add(
            WindowShare(
                reading_id=reading.id,
                window_code=UsageWindow.SEVEN_DAY,
                share=0.62,
                resets_at=now + timedelta(days=1),
            )
        )
        session.flush()
        client.post(
            "/api/projects/testing/auth/session",
            json={"subject": "subject-ada", "name": "Ada Example", "roles": ["editor"]},
        )
        ahead = client.get(USAGE).get_json()["ahead"]
        offer = ahead["offers"][0]

        made = client.post(
            "/api/projects/ui/quota-overrules",
            json={"kind": offer["kind"], "ahead_of": ahead["ahead_of"]},
        )
        given = client.get(USAGE).get_json()
        taken_back = client.post(
            f"/api/projects/ui/quota-overrules/{given['ahead']['given']['id']}/take-back"
        )

        assert (made.status_code, taken_back.status_code) == (201, 204)
        assert made.get_json()["target"] == offer["target"] == given["stops_at"]
        assert given["ahead"]["given"] == {
            "id": made.get_json()["id"],
            "kind": "allowance",
        }
        assert client.get(USAGE).get_json()["ahead"] == ahead

    def test_without_editor_it_is_refused(self, client: FlaskClient) -> None:
        client.post(
            "/api/projects/testing/auth/session",
            json={"subject": "someone", "roles": []},
        )

        assert client.get(USAGE).status_code == 403

    def test_without_a_token_it_is_unauthenticated(
        self, oidc_client: FlaskClient
    ) -> None:
        assert oidc_client.get(USAGE).status_code == 401
