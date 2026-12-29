"""User: Pilot's row, which a revision writes, and what the database refuses of a row."""

from datetime import UTC, datetime
from typing import Any

import pytest
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.models import EVENTS, User, UserKind
from app.models.user import USER_KIND
from tests.support.database import violated_constraint
from tests.support.people import a_person, a_service_user

SEEN = datetime(2026, 12, 29, 14, 2, tzinfo=UTC)


@pytest.fixture
def ada(session: Session) -> User:
    person = a_person("ada", 1)
    session.add(person)
    session.flush()
    return person


class TestANewDatabase:
    def test_it_has_pilot_and_nobody_else(self, session: Session) -> None:
        pilot = session.scalars(select(User)).one()

        # The id is that of every new database, and an app that follows may have it.
        assert str(pilot.id) == "957ba600-3076-4a6a-8db9-cf551c6476c0"
        assert (pilot.kind_code, pilot.handle, pilot.name) == (
            UserKind.AGENT,
            "agent",
            "Pilot",
        )
        assert pilot.alarms is True
        assert pilot.created_at is not None

    def test_no_event_tells_of_pilot(self, session: Session) -> None:
        assert session.execute(select(EVENTS.table)).all() == []


class TestTheKinds:
    def test_the_database_has_those_of_the_model(self, session: Session) -> None:
        """Alembic compares no enum type."""
        kinds = session.scalars(
            text("SELECT unnest(enum_range(NULL::user_kind))::text")
        ).all()

        assert kinds == USER_KIND.enums == [kind.value for kind in UserKind]


class TestAPerson:
    def test_they_are_written(self, session: Session, ada: User) -> None:
        session.refresh(ada)

        assert ada.id is not None
        assert ada.created_at is not None
        assert ada.last_seen_at is None
        assert ada.alarms is True

    def test_the_database_turns_the_alarms_on(self, session: Session) -> None:
        session.execute(
            text(
                "INSERT INTO users (id, kind_code, subject, handle, name, avatar_slot)"
                " VALUES (gen_random_uuid(), 'person', 'subject-ben', 'ben', 'Ben', 2)"
            )
        )

        ben = session.scalars(select(User).where(User.handle == "ben")).one()
        assert ben.alarms is True

    def test_they_can_be_without_an_email(self, session: Session) -> None:
        session.add(a_person(email=None))

        session.flush()

    @pytest.mark.parametrize("missing", ["subject", "avatar_slot"])
    def test_they_have_a_subject_and_a_place_in_the_colours(
        self, session: Session, missing: str
    ) -> None:
        session.add(a_person(**{missing: None}))

        assert violated_constraint(session) == "ck_users_person"

    @pytest.mark.parametrize("handle", ["Ben-e", "ben_e", "bén", "ben e", "ben\n"])
    def test_a_handle_is_lower_case_letters_digits_and_hyphens(
        self, session: Session, handle: str
    ) -> None:
        session.add(a_person(handle))

        assert violated_constraint(session) == "ck_users_handle"

    @pytest.mark.parametrize("theirs", ["handle", "subject", "avatar_slot"])
    def test_what_no_two_users_share(
        self, session: Session, ada: User, theirs: str
    ) -> None:
        ben = a_person("ben", 2)
        setattr(ben, theirs, getattr(ada, theirs))
        session.add(ben)

        assert violated_constraint(session) == f"users_{theirs}_key"


class TestPilot:
    @pytest.fixture
    def pilot(self, session: Session) -> User:
        return session.scalars(
            select(User).where(User.kind_code == UserKind.AGENT)
        ).one()

    @pytest.mark.parametrize(
        ("attribute", "value"),
        [
            ("subject", "subject-pilot"),
            ("email", "pilot@example.com"),
            ("avatar_slot", 3),
            ("last_seen_at", SEEN),
        ],
    )
    def test_it_has_nothing_of_who_signs_in(
        self, session: Session, pilot: User, attribute: str, value: Any
    ) -> None:
        setattr(pilot, attribute, value)

        assert violated_constraint(session) == "ck_users_agent"

    def test_there_is_no_second_one(self, session: Session) -> None:
        session.add(User(kind_code=UserKind.AGENT, handle="agent", name="Pilot"))

        assert violated_constraint(session) == "users_handle_key"

    def test_its_handle_is_agent(self, session: Session) -> None:
        session.add(User(kind_code=UserKind.AGENT, handle="pilot-two", name="Pilot"))

        assert violated_constraint(session) == "ck_users_agent_handle"

    @pytest.mark.parametrize("make", [a_person, a_service_user])
    def test_nobody_else_takes_its_handle(self, session: Session, make: Any) -> None:
        session.add(make("agent"))

        assert violated_constraint(session) == "ck_users_agent_handle"


class TestAServiceUser:
    def test_it_is_written(self, session: Session) -> None:
        ferry = a_service_user()
        session.add(ferry)
        session.flush()
        session.refresh(ferry)

        assert (ferry.email, ferry.avatar_slot, ferry.last_seen_at) == (None,) * 3

    @pytest.mark.parametrize(
        ("attribute", "value"),
        [
            ("subject", None),
            ("email", "ferry@example.com"),
            ("avatar_slot", 4),
            ("last_seen_at", SEEN),
        ],
    )
    def test_it_has_its_clients_subject_and_nothing_of_a_person(
        self, session: Session, attribute: str, value: Any
    ) -> None:
        session.add(a_service_user(**{attribute: value}))

        assert violated_constraint(session) == "ck_users_service"

    def test_its_subject_is_no_persons(self, session: Session, ada: User) -> None:
        session.add(a_service_user(subject=ada.subject))

        assert violated_constraint(session) == "users_subject_key"
