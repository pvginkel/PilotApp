"""The Users as an app reads them. Core can be the newer of the two, and an error can't
tell what it is about."""

from typing import Any

import pytest
from pydantic import ValidationError

from pilot_core_client.people import UserSchema, UsersSchema

ADA: dict[str, Any] = {
    "id": "0b0c4c1e-6d5b-4f0e-9a51-7f1c4b9a2d10",
    "kind": "person",
    "subject": "subject-ada",
    "handle": "ada",
    "name": "Ada Example",
    "email": "ada@example.com",
    "avatar_slot": 1,
    "alarms": True,
    "created_at": "2026-10-02T09:12:00+02:00",
}


def test_what_a_newer_core_adds_leaves_the_rest_as_it_was() -> None:
    newer = {"up_to": 41, "of": 2, "users": [ADA, {**ADA, "kind": "robot", "legs": 4}]}

    given = UsersSchema.model_validate(newer)

    assert given.up_to == 41
    known, unknown = given.users
    assert known == UserSchema.model_validate(ADA)
    assert unknown == known.model_copy(update={"kind": "robot"})


def test_an_error_names_nothing_of_a_person() -> None:
    broken = {**ADA, "alarms": "ada@example.com"}

    with pytest.raises(ValidationError, match="alarms") as one:
        UserSchema.model_validate(broken)
    with pytest.raises(ValidationError, match="alarms") as many:
        UsersSchema.model_validate({"up_to": 1, "users": [broken]})

    assert "ada" not in f"{one.value!r} {many.value!r}"
