"""The readiness probe: Core takes traffic once its database answers and carries
every revision."""

from flask import Flask
from flask.testing import FlaskClient
from sqlalchemy import text

from app.extensions import db


class TestReadyz:
    def test_it_is_ready_with_its_database_at_the_newest_revision(
        self, client: FlaskClient
    ) -> None:
        answer = client.get("/health/readyz")

        assert answer.status_code == 200
        assert answer.get_json()["status"] == "ok"
        assert answer.get_json()["checks"]["database"]["status"] == "ok"

    def test_it_is_not_ready_while_a_revision_is_pending(
        self, committed_app: Flask
    ) -> None:
        with committed_app.app_context(), db.engine.begin() as connection:
            connection.execute(text("DELETE FROM alembic_version"))

        answer = committed_app.test_client().get("/health/readyz")

        assert answer.status_code == 503
        database = answer.get_json()["checks"]["database"]
        assert (database["status"], database["critical"]) == ("error", True)
        assert database["detail"].endswith("migrations pending")
