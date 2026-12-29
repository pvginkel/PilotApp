"""How the apps are, as an app reads it. Core can be the newer of the two."""

from datetime import UTC, datetime
from typing import Any

import pytest
from pydantic import ValidationError

from pilot_core_client.apps import AppSchema, AppsSchema, AppTellingSchema

TOLD: dict[str, Any] = {"at": "2026-12-29T10:41:05+01:00", "without_trouble_seconds": 5}


def test_what_a_newer_core_adds_leaves_the_rest_as_it_was() -> None:
    newer = {
        "of": 2,
        "apps": [
            {"name": "projects", "told": {**TOLD, "restarts": 1}, "legs": 4},
            {"name": "ships", "told": None},
        ],
    }

    projects, ships = AppsSchema.model_validate(newer).apps

    assert projects.told is not None
    assert projects.told.at == datetime(2026, 12, 29, 9, 41, 5, tzinfo=UTC)
    assert projects.told.without_trouble_seconds == 5
    assert ships == AppSchema(name="ships", told=None)


def test_an_answer_that_leaves_out_what_an_app_told_is_none() -> None:
    """One that never told anything says so. By its absence nobody could tell."""
    with pytest.raises(ValidationError, match="told"):
        AppsSchema.model_validate({"apps": [{"name": "projects"}]})


def test_trouble_is_no_length_of_time() -> None:
    with pytest.raises(ValidationError):
        AppTellingSchema(without_trouble_seconds=-1)
