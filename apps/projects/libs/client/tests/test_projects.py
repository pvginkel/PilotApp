"""The projects as an app reads them. Projects can be the newer of the two."""

from typing import Any
from uuid import UUID

import pytest
from pydantic import ValidationError

from pilot_projects_client.projects import (
    ListedProjectSchema,
    ProjectSchema,
    ProjectsQuerySchema,
    ProjectsSchema,
    StartedProjectSchema,
    StartProjectSchema,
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


class TestProjectSchema:
    ALONE: dict[str, Any] = {
        **RECIPES,
        "archived": False,
        "autopilot": True,
        "unattended": False,
        "members": ["ada"],
        "plan": {"done": 1, "total": 3, "in_progress": ["Scale it"]},
        "work": [
            {
                "id": "7c0c4c1e-6d5b-4f0e-9a51-7f1c4b9a2d10",
                "link": "https://pilot.example.com/projects/recipe-box/items/4-scale-it",
                "number": 4,
                "title": "Scale it",
                "project": {
                    "id": RECIPES["id"],
                    "link": RECIPES["link"],
                    "name": "Recipe box",
                },
                "environment": None,
                "pilots_own": False,
                "state": "queued",
                "since": "2026-12-24T09:30:00Z",
                "why": {"code": "slot", "running": 3, "by": None, "error": None},
                "until": None,
                "carried_on": False,
                "steps": [],
                "time_left": None,
            }
        ],
        "open_items": 2,
    }

    def test_what_a_newer_projects_adds_leaves_the_rest_as_it_was(self) -> None:
        known = ProjectSchema.model_validate(self.ALONE)

        newer = ProjectSchema.model_validate(
            {
                **self.ALONE,
                "legs": 4,
                "status": "dreaming",
                "plan": {**self.ALONE["plan"], "dropped": 1},
                "work": [{**self.ALONE["work"][0], "state": "asleep", "of": 2}],
            }
        )

        assert (newer.status, newer.work[0].state) == ("dreaming", "asleep")
        changed = {"status": True, "work": {0: {"state"}}}
        assert newer.model_dump(exclude=changed) == known.model_dump(exclude=changed)  # type: ignore[arg-type]


class TestStartProjectSchema:
    def test_a_brief_is_all_that_it_takes(self) -> None:
        assert StartProjectSchema(brief="Sort the inbox.\n").model_dump() == {
            "brief": "Sort the inbox.\n",
            "title": None,
            "person": None,
            "autopilot": False,
            "unattended": False,
        }

    def test_a_title_is_one_line_without_the_space_around_it(self) -> None:
        assert StartProjectSchema(brief="Sort it.", title=" The inbox\n").title == (
            "The inbox"
        )

    @pytest.mark.parametrize(
        ("asked", "wrong"),
        [
            ({}, "Field required"),
            ({"brief": " \n"}, "It has no words"),
            ({"brief": "Sort it.", "title": " "}, "It isn't one line of words"),
            (
                {"brief": "Sort it.", "title": "The\ninbox"},
                "It isn't one line of words",
            ),
            ({"brief": "Sort it.", "person": ""}, "at least 1 character"),
        ],
    )
    def test_what_is_none(self, asked: dict[str, Any], wrong: str) -> None:
        with pytest.raises(ValidationError, match=wrong):
            StartProjectSchema(**asked)


class TestStartedProjectSchema:
    def test_what_a_newer_projects_adds_leaves_the_rest_as_it_was(self) -> None:
        started = {name: RECIPES[name] for name in ("id", "link", "folder")}

        assert StartedProjectSchema.model_validate(
            {**started, "legs": 4}
        ) == StartedProjectSchema.model_validate(started)
