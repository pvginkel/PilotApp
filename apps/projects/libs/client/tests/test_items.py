"""A project's items as an app reads them. Projects can be the newer of the two."""

from datetime import UTC, datetime
from typing import Any

import pytest
from pydantic import ValidationError

from pilot_projects_client.items import ItemsQuerySchema, ItemsSchema

PALETTE: dict[str, Any] = {
    "id": "0b0c4c1e-6d5b-4f0e-9a51-7f1c4b9a2d10",
    "link": "https://pilot.example.com/projects/recipe-box/items/3-the-palette",
    "number": 3,
    "kind": "decision",
    "title": "The palette",
    "path": "recipe-box/items/3-the-palette.md",
    "created_at": "2026-12-24T09:30:00Z",
    "done_cause": None,
    "person": "ada",
    "urgent": False,
}


class TestItemsSchema:
    def test_what_a_newer_projects_adds_leaves_the_rest_as_it_was(self) -> None:
        known, newer = ItemsSchema.model_validate(
            {
                "of": 2,
                "items": [
                    PALETTE,
                    {**PALETTE, "kind": "riddle", "done_cause": "forgotten", "legs": 4},
                ],
            }
        ).items

        assert newer == known.model_copy(
            update={"kind": "riddle", "done_cause": "forgotten"}
        )
        assert known.created_at == datetime(2026, 12, 24, 9, 30, tzinfo=UTC)


class TestItemsQuerySchema:
    def test_the_open_ones_of_every_kind_unless_others_are_asked_for(self) -> None:
        assert ItemsQuerySchema(project="recipe-box").model_dump() == {
            "project": "recipe-box",
            "open_only": True,
            "kind": None,
        }

    def test_a_project_is_named(self) -> None:
        with pytest.raises(ValidationError, match="project"):
            ItemsQuerySchema(project="")
