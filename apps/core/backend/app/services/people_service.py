"""The Users, whom the other apps know by copies of Core's: who there is, who a caller is
among them, and each change, which is saved together with the event that tells them of it.

A person is one from the moment they choose their handle, and their token says how they are
called from there on. A service user is one by its command.
"""

import re
from datetime import UTC, datetime
from itertools import count
from typing import TypedDict, Unpack

from pilot_core_client.events import PERSON_CHANGED
from pilot_core_client.people import UserSchema, UsersSchema
from pilot_core_client.tokens import Caller
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.exceptions import InvalidOperationException, ValidationException
from app.models import EVENTS, User, UserKind

HANDLE_PATTERN = re.compile(r"[a-z0-9-]+")
"""What a handle matches whole, as the database asks it too (`ck_users_handle`)."""

PILOTS_HANDLE = "agent"
"""Pilot's own, and nobody else's (`ck_users_agent_handle`)."""


class Changes(TypedDict, total=False):
    """What can change of a User, and is told then."""

    name: str
    email: str | None
    alarms: bool


class PeopleService:
    """Makes the Users and changes them. Whoever does either goes by here, since the
    copies of the other apps have what an event told them, and nothing else."""

    def __init__(self, db: Session) -> None:
        self.db = db

    def users(self, subject: str | None = None) -> UsersSchema:
        """Every User, the oldest first, or with a subject the one who signs in with it,
        if there is one; and up to which event that is current."""
        # The number comes first. The Users then have the change of each event up to it.
        up_to = EVENTS.up_to(self.db)
        asked = select(User).order_by(User.created_at, User.id)
        if subject is not None:
            asked = asked.where(User.subject == subject)
        found = self.db.scalars(asked)
        return UsersSchema(up_to=up_to, users=[_as_told(user) for user in found])

    def find(self, caller: Caller) -> User | None:
        """Who calls, and None for a person who has not chosen a handle yet."""
        return self.db.scalars(
            select(User).where(User.subject == caller.subject)
        ).first()

    def record_sign_in(self, caller: Caller) -> User | None:
        """Who calls, as their token says that they are now: with its name, if it has one,
        with its email, and seen at this moment.

        None before they chose a handle, and nothing is written then. Nor is it of a
        service user, whose name is its command's."""
        user = self.find(caller)
        if user is None or user.kind_code is not UserKind.PERSON:
            return user
        user.last_seen_at = datetime.now(UTC)
        said: Changes = {"email": caller.email}
        name = token_name(caller)
        if name is not None:
            said["name"] = name
        self.change(user, **said)
        return user

    def choose_handle(self, caller: Caller, handle: str) -> User:
        """Make the User of the person who calls, with `handle`, which never changes after,
        and the lowest free place in the colours. Their name is the token's, or the handle
        where it has none.

        Raises:
            ValidationException: The handle is not lower-case letters, digits and hyphens
            InvalidOperationException: The handle is Pilot's or somebody else's, or the
                caller has one already or is a service
        """
        operation = f"choose the handle {handle!r}"
        _check_pattern(operation, handle)
        if handle == PILOTS_HANDLE:
            raise InvalidOperationException(operation, "it is Pilot's")
        self._take_turns()

        chosen = self.find(caller)
        if chosen is not None:
            raise InvalidOperationException(
                operation,
                f"your handle is {chosen.handle!r} already, and a handle never changes",
            )
        if caller.app is not None:
            raise InvalidOperationException(
                operation, "you call as a service, which is no person"
            )
        if self._is_taken(handle):
            raise InvalidOperationException(operation, "another person has it")

        taken = set(
            self.db.scalars(
                select(User.avatar_slot).where(User.avatar_slot.is_not(None))
            )
        )
        person = User(
            kind_code=UserKind.PERSON,
            subject=caller.subject,
            handle=handle,
            name=token_name(caller) or handle,
            email=caller.email,
            avatar_slot=next(slot for slot in count(1) if slot not in taken),
            last_seen_at=datetime.now(UTC),
        )
        self.make(person)
        return person

    def switch_alarms(self, caller: Caller, on: bool) -> User:
        """Turn the alarms of the person who calls on or off.

        Raises:
            InvalidOperationException: They have not chosen a handle yet, or are a service
                user
        """
        operation = "turn your alarms switch"
        user = self.find(caller)
        if user is None:
            raise InvalidOperationException(
                operation, "you have not chosen your handle yet"
            )
        if user.kind_code is not UserKind.PERSON:
            raise InvalidOperationException(
                operation,
                f"you call as the service user {user.handle!r}, which is no person",
            )
        self.change(user, alarms=on)
        return user

    def make_service_user(self, handle: str, name: str, subject: str) -> User:
        """Make a service user, whose `subject` is the service account of the client that
        it calls with. No sign-in writes anything of it.

        Raises:
            ValidationException: The handle is not lower-case letters, digits and hyphens,
                or the name or the subject is blank
            InvalidOperationException: The handle is Pilot's or a User's, or the subject is
                a User's
        """
        operation = f"make the service user {handle!r}"
        _check_pattern(operation, handle)
        for field, value in (("name", name), ("subject", subject)):
            if not value.strip():
                raise ValidationException(
                    f"Cannot {operation} because its {field} is blank"
                )
        if handle == PILOTS_HANDLE:
            raise InvalidOperationException(operation, "the handle is Pilot's")
        self._take_turns()

        if self._is_taken(handle):
            raise InvalidOperationException(operation, "the handle is taken")
        holder = self.db.scalars(
            select(User.handle).where(User.subject == subject)
        ).first()
        if holder is not None:
            raise InvalidOperationException(
                operation, f"{holder!r} holds the subject {subject!r} already"
            )

        service_user = User(
            kind_code=UserKind.SERVICE, subject=subject, handle=handle, name=name
        )
        self.make(service_user)
        return service_user

    def make(self, user: User) -> None:
        """Put a new User on the record, and tell of them."""
        self.db.add(user)
        self.db.flush()
        self._tell(user)

    def change(self, user: User, **changes: Unpack[Changes]) -> None:
        """Give a User another name, email or setting for the alarms, and tell of them
        where that makes a difference."""
        # The event has the User whole. So they are read again, behind whoever is at the
        # same User at this moment: what that one changes would be told as it was. What
        # the session still holds is written first, since the reading would undo it.
        self.db.flush()
        self.db.refresh(user, with_for_update=True)
        before = _as_told(user)
        for attribute, value in changes.items():
            setattr(user, attribute, value)
        self.db.flush()
        if _as_told(user) != before:
            self._tell(user)

    def _take_turns(self) -> None:
        """Have whoever makes a User wait here until the one before is committed. So what
        is read from here on, who has a handle and which places are free, still holds as
        the User is written."""
        self.db.execute(text("LOCK TABLE users IN SHARE ROW EXCLUSIVE MODE"))

    def _is_taken(self, handle: str) -> bool:
        asked = select(User.id).where(User.handle == handle)
        return self.db.scalars(asked).first() is not None

    def _tell(self, user: User) -> None:
        EVENTS.save(self.db, PERSON_CHANGED, _as_told(user).model_dump(mode="json"))


def token_name(caller: Caller) -> str | None:
    """The full name that the caller's token says, and None where it says none or a blank
    one."""
    if caller.name is None:
        return None
    return caller.name.strip() or None


def _check_pattern(operation: str, handle: str) -> None:
    if not HANDLE_PATTERN.fullmatch(handle):
        raise ValidationException(
            f"Cannot {operation} because a handle holds only lower-case letters, digits"
            " and hyphens"
        )


def _as_told(user: User) -> UserSchema:
    """The User as the other apps know them."""
    return UserSchema(
        id=user.id,
        kind=user.kind_code.value,
        subject=user.subject,
        handle=user.handle,
        name=user.name,
        email=user.email,
        avatar_slot=user.avatar_slot,
        alarms=user.alarms,
        created_at=user.created_at,
    )
