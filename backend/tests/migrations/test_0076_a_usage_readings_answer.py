"""Revision 0076: a Usage Reading's `answer`, and a reading recorded for its
answer alone (DB 274), over a record as revision 0075 leaves it: the revision's
downgrade builds 0075's schema in the test's transaction."""

from datetime import UTC, datetime

from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import inspect, select
from sqlalchemy.orm import Session as DbSession

from app.extensions import db as app_db
from app.models import UsageReading, WindowShare
from app.models.reference import UsageWindow
from tests.support.revisions import run_revision

TAKEN_AT = datetime(2026, 11, 12, 10, 42, tzinfo=UTC)


def _reading(
    db: DbSession,
    *,
    share: float | None,
    taken_at: datetime | None = TAKEN_AT,
    answer: dict[str, str] | None = None,
) -> int:
    reading = UsageReading(
        taken_at=taken_at, received_at=TAKEN_AT, stale=False, answer=answer
    )
    db.add(reading)
    db.flush()
    if share is not None:
        db.add(
            WindowShare(
                reading_id=reading.id,
                window_code=UsageWindow.SEVEN_DAY,
                share=share,
                resets_at=TAKEN_AT,
            )
        )
        db.flush()
    return reading.id


class TestRevision0076:
    def test_its_downgrade_takes_the_answer_and_its_upgrade_adds_it(
        self, session: DbSession
    ) -> None:
        run_revision(session, "0076", "downgrade")

        columns = {
            column["name"]: column["nullable"]
            for column in inspect(session.connection()).get_columns("usage_readings")
        }
        assert columns == {
            "id": False,
            "taken_at": False,
            "received_at": False,
            "stale": False,
        }

        run_revision(session, "0076", "upgrade")

        context = MigrationContext.configure(session.connection())
        assert compare_metadata(context, app_db.metadata) == []

    def test_the_readings_there_have_no_answer_and_the_downgrade_drops_those_without_figures(
        self, session: DbSession
    ) -> None:
        kept = [
            _reading(session, share=0.4),
            _reading(session, share=0.5, answer={"note": "Heron"}),
        ]
        _reading(session, share=None, answer={"note": "Heron"})
        _reading(session, share=None, taken_at=None, answer={"note": "Heron"})

        run_revision(session, "0076", "downgrade")
        run_revision(session, "0076", "upgrade")

        assert session.execute(
            select(UsageReading.id, UsageReading.taken_at, UsageReading.answer)
            .where(UsageReading.id >= kept[0])
            .order_by(UsageReading.id)
        ).all() == [(reading_id, TAKEN_AT, None) for reading_id in kept]
