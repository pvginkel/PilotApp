"""The lists of what stands now, as an app sends them. Core can be the older of the two, and
the newer."""

from datetime import UTC, datetime
from typing import Any
from uuid import UUID

import pytest
from pydantic import ValidationError

from pilot_core_client.lists import (
    BadgeSchema,
    BadgesSchema,
    ConditionIcon,
    ConditionSchema,
    ConditionsSchema,
    MomentSchema,
)

ADA = UUID("0b0c4c1e-6d5b-4f0e-9a51-7f1c4b9a2d10")

FOG: dict[str, Any] = {
    "key": "fog",
    "weight": 10,
    "icon": "hourglass",
    "words": "Fog",
    "title": "There has been fog",
    "detail": ["None sails as of ", {"at": "2026-12-30T14:20:00+01:00"}, "."],
    "since": "2026-12-30T09:12:00+01:00",
    "button": {
        "words": "Sail all the same",
        "does": "They sail by radar.",
        "address": "/api/ships/ui/radar",
    },
}


def test_a_condition_goes_over_the_wire_and_is_the_same_behind_it() -> None:
    fog = ConditionSchema.model_validate(FOG)

    assert fog.icon is ConditionIcon.HOURGLASS
    assert fog.detail == [
        "None sails as of ",
        MomentSchema(at=datetime(2026, 12, 30, 13, 20, tzinfo=UTC)),
        ".",
    ]
    assert fog.model_dump(mode="json") == FOG
    assert ConditionSchema.model_validate_json(fog.model_dump_json()) == fog


def test_a_field_that_core_doesnt_know_is_passed_over() -> None:
    newer = {**FOG, "colour": "grey", "detail": [{"at": FOG["since"], "of": 2}]}
    said = {"source": "ships/weather", "conditions": [newer], "of": 2}

    [fog] = ConditionsSchema.model_validate(said).conditions

    assert fog.key == "fog"
    assert fog.detail == [MomentSchema(at=fog.since)]


def test_a_list_says_of_whom_it_is_and_one_that_doesnt_is_none() -> None:
    """One that is meant for one person would take everybody's badges away."""
    badge = BadgeSchema(user_id=ADA, entry="ships")

    of_ada = BadgesSchema(source="ships/crew", user_id=ADA, badges=[badge])

    assert of_ada.model_dump(mode="json") == {
        "source": "ships/crew",
        "user_id": str(ADA),
        "badges": [{"user_id": str(ADA), "entry": "ships"}],
    }
    with pytest.raises(ValidationError, match="user_id"):
        BadgesSchema.model_validate({"source": "ships/crew", "badges": []})


@pytest.mark.parametrize("field", ["since", "detail"])
def test_a_moment_that_could_be_any_is_none(field: str) -> None:
    anywhere = "2026-12-30T14:20:00"
    said = {"since": anywhere, "detail": [{"at": anywhere}]}

    with pytest.raises(ValidationError, match="timezone"):
        ConditionSchema.model_validate({**FOG, field: said[field]})
