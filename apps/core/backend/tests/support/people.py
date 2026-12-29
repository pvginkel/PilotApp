"""Users of the tests' own, not on the record yet."""

from typing import Any

from app.models import User, UserKind


def a_person(handle: str = "ada", avatar_slot: int = 1, **other: Any) -> User:
    return User(
        **{
            "kind_code": UserKind.PERSON,
            "subject": f"subject-{handle}",
            "handle": handle,
            "name": f"{handle.title()} Example",
            "email": f"{handle}@example.com",
            "avatar_slot": avatar_slot,
            **other,
        }
    )


def a_service_user(handle: str = "ferry", **other: Any) -> User:
    return User(
        **{
            "kind_code": UserKind.SERVICE,
            "subject": f"subject-{handle}",
            "handle": handle,
            "name": f"The {handle}",
            **other,
        }
    )
