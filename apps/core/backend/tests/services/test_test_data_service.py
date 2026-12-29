"""The seed's people, which `cli load-test-data` loads. Those that the testing endpoints
make are in `tests/api/test_testing_people.py`."""

from datetime import UTC, datetime

import pytest
from flask import Flask
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.app import App
from app.models import User, UserKind
from app.services.container import ServiceContainer
from app.startup import load_test_data_hook
from tests.support.people import a_caller, told


@pytest.fixture
def seeded(
    app: Flask, container: ServiceContainer, session: Session
) -> ServiceContainer:
    assert isinstance(app, App)
    load_test_data_hook(app)
    return container


class TestTheSeed:
    def test_it_says_what_it_loaded(
        self, capsys: pytest.CaptureFixture[str], seeded: ServiceContainer
    ) -> None:
        assert capsys.readouterr().out == "Test data loaded: 2 people\n"

    def test_its_people_have_the_same_values_whenever_it_is_loaded(
        self, seeded: ServiceContainer, session: Session
    ) -> None:
        """The seed of an app that keeps a copy of the Users has them too, value by value,
        so a change here is one there."""
        asked = select(User).where(User.kind_code == UserKind.PERSON)
        ada, ben = session.scalars(asked.order_by(User.avatar_slot))

        assert [
            (
                str(user.id),
                user.subject,
                user.handle,
                user.name,
                user.email,
                user.avatar_slot,
                user.alarms,
                user.created_at,
                user.last_seen_at,
            )
            for user in (ada, ben)
        ] == [
            (
                "6a1aae0b-8079-424a-80a2-147b8acc5f90",
                "example-ada",
                "ada",
                "Ada Example",
                "ada@example.com",
                1,
                True,
                datetime(2026, 10, 2, 9, 0, tzinfo=UTC),
                None,
            ),
            (
                "19993c01-4c8b-491b-9234-e3e14523c698",
                "example-ben",
                "ben",
                "Ben Example",
                "ben@example.com",
                2,
                True,
                datetime(2026, 10, 5, 9, 0, tzinfo=UTC),
                None,
            ),
        ]

    def test_no_event_tells_of_them(
        self, seeded: ServiceContainer, session: Session
    ) -> None:
        assert told(session) == []

    def test_whoever_comes_after_them_gets_the_next_slot(
        self, seeded: ServiceContainer
    ) -> None:
        cleo = seeded.people_service().choose_handle(a_caller("cleo"), "cleo")

        assert cleo.avatar_slot == 3
