"""The database's readiness check (app/database.py) on the app's pool."""

from flask import Flask
from sqlalchemy import event

from app.database import check_readiness
from app.extensions import db
from app.services.health_service import CheckResult, CheckStatus


class TestCheckReadiness:
    def test_it_holds_one_connection_at_a_time(self, app: Flask) -> None:
        """A second one, taken while it holds the first, waits on the pool."""
        held: set[int] = set()
        most = 0

        def taken(_connection: object, record: object, _proxy: object) -> None:
            nonlocal most
            held.add(id(record))
            most = max(most, len(held))

        def given_back(_connection: object, record: object) -> None:
            held.discard(id(record))

        with app.app_context():
            engine = db.engine
            event.listen(engine, "checkout", taken)
            event.listen(engine, "checkin", given_back)
            try:
                answer = check_readiness()
            finally:
                event.remove(engine, "checkout", taken)
                event.remove(engine, "checkin", given_back)

        assert answer == CheckResult(CheckStatus.OK)
        assert most == 1
