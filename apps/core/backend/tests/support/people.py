"""Users of the tests' own, not on the record yet, who calls, and what was told of the
Users."""

from typing import Any

from pilot_core_client.tokens import Caller
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import EVENTS, User, UserKind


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


def a_caller(handle: str = "ada", **other: Any) -> Caller:
    """The person that `a_person(handle)` is, by their token."""
    return Caller(
        **{
            "subject": f"subject-{handle}",
            "name": f"{handle.title()} Example",
            "email": f"{handle}@example.com",
            "roles": frozenset({"editor"}),
            "let_in": True,
            "app": None,
            **other,
        }
    )


def told(session: Session) -> list[tuple[str, dict[str, Any]]]:
    """The events, each with its kind and its data."""
    events = EVENTS.table.c
    asked = select(events.kind, events.data).order_by(events.id)
    return [(kind, data) for kind, data in session.execute(asked)]


def on_the_record(session: Session, kind: UserKind) -> list[str]:
    """The handles of the Users of a kind, in the order of the alphabet."""
    asked = select(User.handle).where(User.kind_code == kind).order_by(User.handle)
    return list(session.scalars(asked))
