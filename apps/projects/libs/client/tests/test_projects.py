"""The projects as an app reads them. Projects can be the newer of the two."""

from typing import Any
from uuid import UUID

import pytest
from pydantic import ValidationError

from pilot_projects_client.projects import (
    ListedProjectSchema,
    ProjectsQuerySchema,
    ProjectsSchema,
)

RECIPES: dict[str, Any] = {
    "id": "0b0c4c1e-6d5b-4f0e-9a51-7f1c4b9a2d10",
    "link": "https://pilot.example.com/projects/recipe-box",
    "folder": "recipe-box",
    "name": "Recipe box",
    "state": "open",
    "status": "running",
}


class TestProjectsSchema:
    def test_what_a_newer_projects_adds_leaves_the_rest_as_it_was(self) -> None:
        newer = {
            "of": 2,
            "projects": [
                RECIPES,
                {**RECIPES, "state": "asleep", "status": "dreaming", "legs": 4},
            ],
        }

        known, unknown = ProjectsSchema.model_validate(newer).projects

        assert known == ListedProjectSchema(
            id=UUID("0b0c4c1e-6d5b-4f0e-9a51-7f1c4b9a2d10"),
            link="https://pilot.example.com/projects/recipe-box",
            folder="recipe-box",
            name="Recipe box",
            state="open",
            status="running",
        )
        assert unknown == known.model_copy(
            update={"state": "asleep", "status": "dreaming"}
        )

    def test_a_draft_has_no_name_and_no_status_yet_and_says_so(self) -> None:
        draft = {**RECIPES, "state": "draft", "name": None, "status": None}

        read = ListedProjectSchema.model_validate(draft)

        assert (read.name, read.status) == (None, None)
        # By its absence nobody could tell.
        del draft["name"]
        with pytest.raises(ValidationError, match="name"):
            ListedProjectSchema.model_validate(draft)


class TestProjectsQuerySchema:
    def test_the_archived_ones_are_left_out_unless_they_are_asked_for(self) -> None:
        assert ProjectsQuerySchema().model_dump() == {"archived": False}
