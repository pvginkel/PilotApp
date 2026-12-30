"""Source: what the database refuses of a row."""

import pytest
from sqlalchemy.orm import Session

from app.models import Source
from tests.support.database import violated_constraint


@pytest.mark.parametrize("name", ["ships/crew", "ships/crew/of 7", "ships//"])
def test_its_name_is_the_apps_and_a_word_of_the_apps_own(
    session: Session, name: str
) -> None:
    session.add(Source(name=name))

    session.flush()


@pytest.mark.parametrize("name", ["ships", "ships/", "/crew", "/"])
def test_a_name_without_either_is_refused(session: Session, name: str) -> None:
    session.add(Source(name=name))

    assert violated_constraint(session) == "ck_sources_name"


def test_no_two_have_the_same_name(session: Session) -> None:
    session.add_all([Source(name="ships/crew"), Source(name="ships/crew")])

    assert violated_constraint(session) == "sources_name_key"
