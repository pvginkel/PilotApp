"""A work item as an app reads it. Projects can be the newer of the two."""

from datetime import UTC, datetime
from typing import Any

import pytest
from pydantic import ValidationError

from pilot_projects_client.work import WorkItemQuerySchema, WorkItemSchema

SCALING: dict[str, Any] = {
    "id": "0b0c4c1e-6d5b-4f0e-9a51-7f1c4b9a2d10",
    "link": "https://pilot.example.com/projects/recipe-box/items/12-scale-the-recipes",
    "number": 12,
    "title": "Scale the recipes",
    "project": {
        "id": "5e0c4c1e-6d5b-4f0e-9a51-7f1c4b9a2d10",
        "link": "https://pilot.example.com/projects/recipe-box",
        "name": "Recipe box",
    },
    "environment": {"id": "example-env-1", "name": "Example-1"},
    "pilots_own": False,
    "state": "held",
    "since": "2026-12-24T09:30:00Z",
    "why": {"code": "usage_limit", "running": None, "by": None, "error": None},
    "until": {"at": "2026-12-24T11:00:00Z", "kind": "reset"},
    "carried_on": True,
    "steps": [{"code": "P1", "label": "The units", "state": "done", "why": None}],
    "time_left": None,
    "documents": [
        {
            "id": "7c0c4c1e-6d5b-4f0e-9a51-7f1c4b9a2d10",
            "link": "https://pilot.example.com/projects/recipe-box/inbox/13-units",
            "title": "Which units?",
            "person": None,
            "pilots": False,
            "asks": [
                {
                    "id": "7c0c4c1e-6d5b-4f0e-9a51-7f1c4b9a2d10/D1",
                    "link": "https://pilot.example.com/projects/recipe-box/inbox/13-units/blocks/D1",
                    "kind": "decision",
                    "title": "Which units?",
                    "holder": "member",
                    "person": None,
                    "since": "2026-12-24T09:00:00Z",
                }
            ],
        }
    ],
}


class TestWorkItemSchema:
    def test_what_a_newer_projects_adds_leaves_the_rest_as_it_was(self) -> None:
        known = WorkItemSchema.model_validate(SCALING)

        newer = WorkItemSchema.model_validate(
            {
                **SCALING,
                "legs": 4,
                "state": "dreaming",
                "why": {**SCALING["why"], "code": "full_moon", "of": 2},
                "until": {**SCALING["until"], "kind": "dawn"},
            }
        )

        assert (newer.state, newer.why and newer.why.code) == ("dreaming", "full_moon")
        assert newer.until is not None and newer.until.kind == "dawn"
        changed = {"state", "why", "until"}
        assert newer.model_dump(exclude=changed) == known.model_dump(exclude=changed)

    def test_its_moments_are_moments(self) -> None:
        known = WorkItemSchema.model_validate(SCALING)

        assert known.since == datetime(2026, 12, 24, 9, 30, tzinfo=UTC)
        assert known.documents[0].asks[0].since == datetime(2026, 12, 24, 9, tzinfo=UTC)


class TestWorkItemQuerySchema:
    @pytest.mark.parametrize(
        "asked",
        [{"link": "/projects/recipe-box"}, {"project": "recipe-box", "number": 12}],
    )
    def test_it_is_named_by_a_link_or_by_its_project_and_its_number(
        self, asked: dict[str, Any]
    ) -> None:
        assert WorkItemQuerySchema(**asked).model_dump(exclude_none=True) == asked

    @pytest.mark.parametrize(
        "asked",
        [
            {},
            {"project": "recipe-box"},
            {"number": 12},
            {"link": "/projects/recipe-box", "number": 12},
            {"link": "/projects/recipe-box", "project": "recipe-box"},
        ],
    )
    def test_and_by_nothing_else(self, asked: dict[str, Any]) -> None:
        with pytest.raises(ValidationError, match="Give a link alone, or a project"):
            WorkItemQuerySchema(**asked)
