"""Lease Registration: what a row must hold."""

import uuid
from datetime import UTC, datetime
from typing import Any

import pytest
from sqlalchemy.orm import Session

from app.models import LeaseRegistration, Project, StandaloneChat
from app.models.reference import SessionState
from app.services.container import ServiceContainer
from tests.support.database import violated_constraint
from tests.support.leases import KEPT_RUNNING, Record

AT = datetime(2026, 12, 9, 10, 0, tzinfo=UTC)


def _registration(**columns: Any) -> LeaseRegistration:
    return LeaseRegistration(
        **{"reason": "Renaming the badge", "strength": KEPT_RUNNING, "since": AT}
        | columns
    )


@pytest.fixture
def held_for(
    session: Session, container: ServiceContainer, project: Project
) -> dict[str, uuid.UUID]:
    """A work item in `env-a` and a chat in `env-b`."""
    record = Record(session, container, project)
    work = record.work("env-a", SessionState.RUNNING, KEPT_RUNNING)
    record.chat("env-b", SessionState.RUNNING, KEPT_RUNNING)
    chat = session.query(StandaloneChat).one()
    return {"work_id": work.id, "standalone_chat_id": chat.id}


class TestLeaseRegistration:
    def test_one_for_each_kind_of_thing_stands_beside_the_others(
        self, session: Session, held_for: dict[str, uuid.UUID]
    ) -> None:
        session.add_all(
            [
                _registration(work_id=held_for["work_id"], repo="example/Example"),
                _registration(
                    standalone_chat_id=held_for["standalone_chat_id"],
                    environment_id="env-b",
                    ahead_since=AT,
                ),
                _registration(environment_id="env-a"),
                _registration(environment_id="env-b"),
            ]
        )

        session.flush()

    def test_it_is_for_one_thing(
        self, session: Session, held_for: dict[str, uuid.UUID]
    ) -> None:
        session.add(_registration(**held_for))

        assert violated_constraint(session) == "ck_lease_registrations_held_for"

    @pytest.mark.parametrize("of", ["work_id", "standalone_chat_id"])
    def test_each_thing_has_one_at_a_time(
        self, session: Session, held_for: dict[str, uuid.UUID], of: str
    ) -> None:
        session.add_all([_registration(**{of: held_for[of]}) for _ in range(2)])

        assert violated_constraint(session) == f"uq_lease_registrations_{of}"

    @pytest.mark.usefixtures("held_for")
    def test_a_store_has_one(self, session: Session) -> None:
        session.add_all([_registration(environment_id="env-a") for _ in range(2)])

        assert violated_constraint(session) == "uq_lease_registrations_store"

    def test_only_one_from_the_pool_names_its_environment(
        self, session: Session, held_for: dict[str, uuid.UUID]
    ) -> None:
        session.add(
            _registration(work_id=held_for["work_id"], environment_name="garden")
        )

        assert violated_constraint(session) == "ck_lease_registrations_environment_name"

    def test_only_a_chats_is_ahead_of_its_turn(
        self, session: Session, held_for: dict[str, uuid.UUID]
    ) -> None:
        session.add(_registration(work_id=held_for["work_id"], ahead_since=AT))

        assert violated_constraint(session) == "ck_lease_registrations_ahead_since"
