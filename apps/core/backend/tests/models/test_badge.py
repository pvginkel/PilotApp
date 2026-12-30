"""Badge: what the database refuses of a row, and that it goes with its User."""

import pytest
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import Badge, Source, User
from tests.support.database import violated_constraint
from tests.support.people import a_person


@pytest.fixture
def people(session: Session) -> list[User]:
    people = [a_person("ada", 1), a_person("ben", 2)]
    session.add_all(people)
    session.flush()
    return people


@pytest.fixture
def sources(session: Session) -> list[Source]:
    sources = [Source(name="ships/crew"), Source(name="ships/cargo")]
    session.add_all(sources)
    session.flush()
    return sources


def test_a_source_has_one_for_a_person_and_an_entry(
    session: Session, people: list[User], sources: list[Source]
) -> None:
    session.add_all(
        Badge(source_id=source.id, user_id=person.id, entry=entry)
        for source in sources
        for person in people
        for entry in ("ships", "harbour")
    )
    session.flush()

    session.add(Badge(source_id=sources[0].id, user_id=people[0].id, entry="ships"))

    assert violated_constraint(session) == "uq_badges_source_user_entry"


def test_it_goes_with_its_user_and_the_source_stays(
    session: Session, people: list[User], sources: list[Source]
) -> None:
    ada, ben = people
    session.add_all(
        Badge(source_id=sources[0].id, user_id=person.id, entry="ships")
        for person in people
    )
    session.flush()

    session.execute(delete(User).where(User.id == ada.id))

    assert session.scalars(select(Badge.user_id)).all() == [ben.id]
    assert len(session.scalars(select(Source.id)).all()) == 2


def test_a_source_that_has_one_stays(
    session: Session, people: list[User], sources: list[Source]
) -> None:
    session.add(Badge(source_id=sources[0].id, user_id=people[0].id, entry="ships"))
    session.flush()

    with pytest.raises(IntegrityError, match="badges_source_id_fkey"):
        session.execute(delete(Source))
