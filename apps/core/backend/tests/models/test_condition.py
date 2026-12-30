"""Condition: what the database refuses of a row."""

from datetime import UTC, datetime
from itertools import combinations
from typing import Any

import pytest
from pilot_core_client.lists import ConditionIcon
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.models import Condition, Source
from app.models.condition import CONDITION_ICON
from tests.support.database import violated_constraint

BUTTON = {
    "button_words": "Sail all the same",
    "button_does": "The ships sail by radar.",
    "button_address": "/api/ships/ui/radar",
}


@pytest.fixture
def source(session: Session) -> Source:
    source = Source(name="ships/weather")
    session.add(source)
    session.flush()
    return source


def _fog(source: Source, **other: Any) -> Condition:
    return Condition(
        **{
            "source_id": source.id,
            "key": "fog",
            "weight": 10,
            "icon_code": ConditionIcon.HOURGLASS,
            "words": "Fog",
            "title": "There has been fog",
            "detail": ["No ship sails."],
            "since": datetime(2026, 12, 30, tzinfo=UTC),
            **other,
        }
    )


def test_a_source_has_one_of_a_key(session: Session, source: Source) -> None:
    another = Source(name="ships/harbour")
    session.add(another)
    session.flush()
    session.add_all([_fog(source), _fog(source, key="ice"), _fog(another)])
    session.flush()

    session.add(_fog(source))

    assert violated_constraint(session) == "uq_conditions_source_key"


def test_it_has_all_of_a_button_or_nothing(session: Session, source: Source) -> None:
    session.add_all([_fog(source), _fog(source, key="ice", **BUTTON)])

    session.flush()


@pytest.mark.parametrize(
    "missing",
    [each for count in (1, 2) for each in combinations(BUTTON, count)],
    ids="-".join,
)
def test_a_part_of_a_button_is_none(
    session: Session, source: Source, missing: tuple[str, ...]
) -> None:
    session.add(_fog(source, **BUTTON | dict.fromkeys(missing)))

    assert violated_constraint(session) == "ck_conditions_button"


def test_the_database_has_the_icons_of_the_model(session: Session) -> None:
    """Alembic compares no enum type."""
    icons = session.scalars(
        text("SELECT unnest(enum_range(NULL::condition_icon))::text")
    ).all()

    assert icons == CONDITION_ICON.enums == [icon.value for icon in ConditionIcon]
