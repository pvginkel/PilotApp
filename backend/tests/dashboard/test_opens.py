"""What a row opens (F150.17): the By a click on it moves to, by its part, its
value and the drill it stands under."""

import pytest
from sqlalchemy.orm import Session as DbSession

from app.dashboard.opens import Opens
from app.dashboard.state import Level
from tests.support.dashboard import catalogue
from tests.support.labels import kinds

BOX, LOG = "box", "log"


@pytest.fixture
def opens(session: DbSession) -> Opens:
    """What rows open under the kitchen's kinds, the project `BOX` alone
    holding a menu."""
    kinds(session)
    return Opens(catalogue(session), frozenset({("project", BOX)}))


class TestBelow:
    @pytest.mark.parametrize(
        ("part", "value", "below"),
        [
            ("project", BOX, "menu"),
            ("project", LOG, "psession"),
            ("project", None, "sitting"),
            ("psession", BOX, "pturn"),
            ("psession", None, "conversation"),
            ("pturn", None, "conversation"),
            ("menu", 1, "course"),
            ("dish", 1, "conversation"),
            ("dish", None, "work_unit"),
            ("call", 1, None),
            ("call", None, None),
        ],
    )
    def test_the_part_one_level_below_a_value(
        self, opens: Opens, part: str, value: str | int | None, below: str | None
    ) -> None:
        assert opens.below(part, value) == below


class TestUnder:
    def test_the_top_part_with_no_level(self, opens: Opens) -> None:
        assert opens.under(()) == "project"

    @pytest.mark.parametrize(
        ("project", "under"), [(BOX, "menu"), (LOG, "psession"), (None, "sitting")]
    )
    def test_what_the_last_levels_value_opens(
        self, opens: Opens, project: str | None, under: str
    ) -> None:
        assert opens.under((Level("project", project, "project"),)) == under

    def test_the_last_levels_own_part_with_nothing_below_it(self, opens: Opens) -> None:
        levels = (Level("project", BOX, "project"), Level("call", 1, "call"))

        assert opens.under(levels) == "call"


class TestRow:
    @pytest.mark.parametrize(
        ("by", "value", "next_"),
        [
            ("project", BOX, "menu"),
            ("menu_start", 1, "course"),
            ("session_start", None, "conversation"),
            ("work_type", "work", "psession"),
            ("model", "claude-opus-4-5", "menu"),
            ("qweek", None, None),
            ("day", None, None),
            ("call", 1, None),
        ],
    )
    def test_by_the_dimension_its_rows_are_by(
        self, opens: Opens, by: str, value: str | int | None, next_: str | None
    ) -> None:
        assert opens.row(by, value, (Level("project", BOX, "project"),)) == next_
