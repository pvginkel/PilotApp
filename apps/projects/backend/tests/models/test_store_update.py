"""Store Update: what a row must hold (DB 276, 646)."""

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session as DbSession

from app.models import StoreUpdate
from app.models.reference import StoreUpdateAct
from tests.support.database import violated_constraint
from tests.support.environments import reported_environment

MADE_AT = datetime(2026, 10, 13, 6, 2, 11, tzinfo=UTC)


class TestStoreUpdate:
    def test_an_update_holds_its_phases_and_its_error(self, session: DbSession) -> None:
        session.add(
            StoreUpdate(
                act_code=StoreUpdateAct.RESET,
                made_at=MADE_AT,
                stopped_at=MADE_AT + timedelta(seconds=13),
                acted_at=MADE_AT + timedelta(seconds=61),
                reconciled_at=MADE_AT + timedelta(seconds=79),
                lifted_at=MADE_AT + timedelta(seconds=80),
            )
        )
        session.add(
            StoreUpdate(
                act_code=StoreUpdateAct.RESET,
                made_at=MADE_AT + timedelta(days=2),
                stopped_at=MADE_AT + timedelta(days=2, seconds=1),
                error="the store's reset settled error: its setup failed",
            )
        )

        session.flush()

    def test_updates_name_the_store_they_acted_on(self, session: DbSession) -> None:
        """One store of several, and none for one that hasn't come to its act."""
        store = reported_environment(session)
        for days, act in enumerate((StoreUpdateAct.CREATE, StoreUpdateAct.RESTART)):
            made_at = MADE_AT + timedelta(days=days)
            session.add(
                StoreUpdate(
                    act_code=act,
                    environment_id=store.id,
                    made_at=made_at,
                    lifted_at=made_at + timedelta(minutes=2),
                )
            )
        waiting = StoreUpdate(
            act_code=StoreUpdateAct.RESET, made_at=MADE_AT + timedelta(days=2)
        )
        session.add(waiting)
        session.flush()
        session.expire(waiting)

        assert waiting.environment_id is None

    def test_an_update_names_an_environment_of_the_record(
        self, session: DbSession
    ) -> None:
        session.add(
            StoreUpdate(
                act_code=StoreUpdateAct.CREATE,
                environment_id="example-store-1",
                made_at=MADE_AT,
            )
        )

        assert violated_constraint(session) == "store_updates_environment_id_fkey"

    def test_an_update_has_its_act(self, session: DbSession) -> None:
        session.add(StoreUpdate(made_at=MADE_AT))

        with pytest.raises(IntegrityError) as raised:
            session.flush()

        assert raised.value.orig.diag.column_name == "act_code"

    def test_at_most_one_is_unlifted(self, session: DbSession) -> None:
        session.add(StoreUpdate(act_code=StoreUpdateAct.RESET, made_at=MADE_AT))
        session.flush()

        session.add(
            StoreUpdate(
                act_code=StoreUpdateAct.RESET, made_at=MADE_AT + timedelta(minutes=1)
            )
        )

        assert violated_constraint(session) == "uq_store_updates_unlifted"

    def test_lifted_ones_stand_beside_the_unlifted_one(
        self, session: DbSession
    ) -> None:
        for days in (1, 2):
            made_at = MADE_AT + timedelta(days=days)
            session.add(
                StoreUpdate(
                    act_code=StoreUpdateAct.RESET,
                    made_at=made_at,
                    lifted_at=made_at + timedelta(minutes=2),
                )
            )
        session.add(
            StoreUpdate(
                act_code=StoreUpdateAct.RESET, made_at=MADE_AT + timedelta(days=3)
            )
        )

        session.flush()
