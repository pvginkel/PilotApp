"""Revision 0077: a Quota Overrule's `took_hold_at`, and the one that waits
beside the one that holds (DB 179, 267, 711), over a record as revision 0076
leaves it: the revision's downgrade builds 0076's schema in the test's
transaction."""

from datetime import UTC, datetime, timedelta

from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import inspect, select
from sqlalchemy.orm import Session as DbSession

from app.extensions import db as app_db
from app.models import QuotaOverrule, User
from app.models.reference import OverruleKind
from tests.support.revisions import run_revision

MADE_AT = datetime(2026, 11, 12, 10, 42, tzinfo=UTC)

HOUR = timedelta(hours=1)


def _overrule(
    db: DbSession,
    person: User,
    *,
    made_at: datetime,
    took_hold_at: datetime | None,
    ended_at: datetime | None = None,
) -> int:
    made = QuotaOverrule(
        kind_code=OverruleKind.RUN_OUT,
        made_by_user_id=person.id,
        made_at=made_at,
        took_hold_at=took_hold_at,
        ended_at=ended_at,
    )
    db.add(made)
    db.flush()
    return made.id


class TestRevision0077:
    def test_its_downgrade_takes_the_column_and_its_upgrade_adds_it(
        self, session: DbSession
    ) -> None:
        run_revision(session, "0077", "downgrade")

        inspector = inspect(session.connection())
        assert "took_hold_at" not in {
            column["name"] for column in inspector.get_columns("quota_overrules")
        }
        assert {
            index["name"] for index in inspector.get_indexes("quota_overrules")
        } == {"uq_quota_overrules_holding"}

        run_revision(session, "0077", "upgrade")

        context = MigrationContext.configure(session.connection())
        assert compare_metadata(context, app_db.metadata) == []

    def test_each_there_held_from_its_making_and_the_downgrade_drops_those_that_never_held(
        self, session: DbSession, person: User
    ) -> None:
        spent = _overrule(
            session,
            person,
            made_at=MADE_AT,
            took_hold_at=MADE_AT,
            ended_at=MADE_AT + HOUR,
        )
        # Made ahead, it took hold later: 0076 has its making alone.
        holding = _overrule(
            session, person, made_at=MADE_AT + HOUR, took_hold_at=MADE_AT + 5 * HOUR
        )
        _overrule(
            session,
            person,
            made_at=MADE_AT + 2 * HOUR,
            took_hold_at=None,
            ended_at=MADE_AT + 3 * HOUR,
        )
        _overrule(session, person, made_at=MADE_AT + 6 * HOUR, took_hold_at=None)

        run_revision(session, "0077", "downgrade")
        run_revision(session, "0077", "upgrade")

        assert session.execute(
            select(
                QuotaOverrule.id, QuotaOverrule.took_hold_at, QuotaOverrule.ended_at
            ).order_by(QuotaOverrule.id)
        ).all() == [
            (spent, MADE_AT, MADE_AT + HOUR),
            (holding, MADE_AT + HOUR, None),
        ]
