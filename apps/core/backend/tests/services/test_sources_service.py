"""A source: whose it is, from when on it is there, and that its lists are taken one after
the other."""

import threading

import pytest
from flask import Flask
from pilot_core_client.lists import BadgesSchema
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import scoped_session
from app.exceptions import (
    AuthorizationException,
    RecordNotFoundException,
    ValidationException,
)
from app.models import Badge, Source
from app.services.auth_service import LOCAL_ADMIN
from app.services.container import ServiceContainer
from app.services.sources_service import SourcesService
from tests.support.database import wait_until_one_waits
from tests.support.lists import badges
from tests.support.people import a_caller, a_person
from tests.support.signing_core import PROJECTS


@pytest.fixture
def sources_service(container: ServiceContainer) -> SourcesService:
    service: SourcesService = container.sources_service()
    return service


class TestTake:
    def test_it_is_there_from_its_first_list_on_and_stays_the_same(
        self, sources_service: SourcesService, session: Session
    ) -> None:
        its_own = a_caller("projects", app=PROJECTS)

        first = sources_service.take("projects/crew", "projects", its_own)
        again = sources_service.take("projects/crew", "projects", LOCAL_ADMIN)
        other = sources_service.take("projects/cargo", "projects", its_own)

        assert first.id == again.id != other.id
        assert session.scalars(select(Source.name).order_by(Source.id)).all() == [
            "projects/crew",
            "projects/cargo",
        ]

    @pytest.mark.parametrize(
        "name",
        ["ships/crew", "projects-old/crew", "core/crew", "projects", "projects/"],
    )
    def test_one_that_isnt_the_apps_is_refused(
        self, sources_service: SourcesService, session: Session, name: str
    ) -> None:
        with pytest.raises(ValidationException) as refused:
            sources_service.take(name, "projects", LOCAL_ADMIN)

        assert refused.value.message == (
            f"Cannot take a list of the source {name!r} because the name of a source of"
            " projects begins with projects/ and goes on behind it"
        )
        assert session.scalars(select(Source)).all() == []

    def test_only_an_app_of_the_list_has_one_and_by_its_own_client(
        self, sources_service: SourcesService
    ) -> None:
        with pytest.raises(RecordNotFoundException):
            sources_service.take("ships/crew", "ships", LOCAL_ADMIN)
        with pytest.raises(AuthorizationException):
            sources_service.take(
                "projects/crew", "projects", a_caller("ferry", app="the-ferry")
            )


class TestTwoListsAtOneMoment:
    @pytest.mark.parametrize(
        "there", [False, True], ids=["its first two", "later ones"]
    )
    def test_the_second_waits_and_is_whole_in_the_end(
        self, committed_app: Flask, there: bool
    ) -> None:
        container: ServiceContainer = committed_app.container  # type: ignore[attr-defined]
        people = [a_person("ada", 1), a_person("ben", 2)]
        with scoped_session(container) as session:
            session.add_all(people)
            session.flush()
            ada, ben = (person.id for person in people)
        one = badges("projects/crew", (ada, "one"), (ada, "both"), (ben, "both"))
        other = badges("projects/crew", (ben, "other"), (ada, "both"))

        def take(given: BadgesSchema) -> None:
            container.badges_service().take(given, "projects", LOCAL_ADMIN)

        def take_the_other() -> None:
            with scoped_session(container):
                take(other)

        if there:
            with scoped_session(container):
                take(badges("projects/crew", (ada, "before"), (ben, "both")))
        second = threading.Thread(target=take_the_other)
        with scoped_session(container):
            take(one)
            container.db_session().flush()
            second.start()
            wait_until_one_waits(container.engine())
        second.join(10)

        with scoped_session(container) as session:
            assert set(session.execute(select(Badge.user_id, Badge.entry))) == {
                (ben, "other"),
                (ada, "both"),
            }
            assert session.scalars(select(Source.name)).all() == ["projects/crew"]
