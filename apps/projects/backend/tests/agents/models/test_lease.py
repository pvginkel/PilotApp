"""Lease and Lease Holder: what a row must hold."""

import uuid
from datetime import UTC, datetime
from typing import Any

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.agents.calls import LeaseStrength
from app.agents.models import Lease, LeaseHolder
from tests.support.database import violated_constraint


def _lease(**columns: Any) -> Lease:
    return Lease(
        **{
            "id": uuid.uuid4(),
            "holder": "garden",
            "held_for": "tree/1",
            "reason": "Felling the oak",
            "strength": LeaseStrength.RESERVED,
            "since": datetime(2026, 12, 9, 10, 0, tzinfo=UTC),
        }
        | columns
    )


@pytest.fixture
def holder(session: Session) -> None:
    session.add(LeaseHolder(name="garden", last_list=1))
    session.flush()


class TestLease:
    def test_one_has_a_holder_that_sent_a_list(self, session: Session) -> None:
        session.add(_lease())

        assert violated_constraint(session) == "leases_holder_fkey"

    @pytest.mark.usefixtures("holder")
    def test_it_is_on_an_environment_that_agents_has(self, session: Session) -> None:
        session.add(_lease(environment_id="env-a"))

        assert violated_constraint(session) == "leases_environment_id_fkey"

    @pytest.mark.usefixtures("holder")
    def test_only_one_from_the_pool_names_its_environment(
        self, session: Session
    ) -> None:
        session.add(_lease(environment_name="garden"))

        assert violated_constraint(session) == "ck_leases_environment_name"

    def test_its_strengths_are_the_databases(self, session: Session) -> None:
        strengths = session.scalars(
            text("SELECT unnest(enum_range(NULL::agents.lease_strength))::text")
        )

        assert list(strengths) == [strength.value for strength in LeaseStrength]
