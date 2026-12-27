"""Revision 0072: a Store Update's act (DB decision 89; 646), over a record as
revision 0071 leaves it: its downgrade builds 0071's schema in the test's
transaction, and its upgrade gives every update made until then the act
`reset`, its `reset_at` its `acted_at`."""

from datetime import UTC, datetime, timedelta

from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import inspect, select, text
from sqlalchemy.orm import Session as DbSession

from app.extensions import db as app_db
from app.models import StoreUpdate
from app.models.reference import StoreUpdateAct
from tests.support.revisions import run_revision

MADE_AT = datetime(2026, 10, 13, 6, 2, 11, tzinfo=UTC)


class TestRevision0072:
    def test_its_downgrade_takes_the_act_and_its_upgrade_adds_it(
        self, session: DbSession
    ) -> None:
        run_revision(session, "0072", "downgrade")

        columns = {
            column["name"]
            for column in inspect(session.connection()).get_columns("store_updates")
        }
        assert "act_code" not in columns
        assert {"reset_at", "acted_at"} & columns == {"reset_at"}

        run_revision(session, "0072", "upgrade")

        context = MigrationContext.configure(session.connection())
        assert compare_metadata(context, app_db.metadata) == []

    def test_every_past_update_is_a_reset_its_return_kept(
        self, session: DbSession
    ) -> None:
        run_revision(session, "0072", "downgrade")
        session.execute(
            text(
                "INSERT INTO store_updates (made_at, stopped_at, reset_at, lifted_at)"
                " VALUES (:made, :made, :reset, :lifted), (:later, :later, NULL, NULL)"
            ),
            {
                "made": MADE_AT,
                "reset": MADE_AT + timedelta(seconds=48),
                "lifted": MADE_AT + timedelta(seconds=80),
                "later": MADE_AT + timedelta(days=2),
            },
        )

        run_revision(session, "0072", "upgrade")

        assert session.execute(
            select(
                StoreUpdate.made_at, StoreUpdate.act_code, StoreUpdate.acted_at
            ).order_by(StoreUpdate.made_at)
        ).all() == [
            (MADE_AT, StoreUpdateAct.RESET, MADE_AT + timedelta(seconds=48)),
            (MADE_AT + timedelta(days=2), StoreUpdateAct.RESET, None),
        ]
