"""The Users, whom the other apps know by copies of Core's: who there is, and each change,
which is saved together with the event that tells them of it."""

from typing import TypedDict, Unpack

from pilot_core_client.events import PERSON_CHANGED
from pilot_core_client.people import UserSchema, UsersSchema
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import EVENTS, User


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

    def _tell(self, user: User) -> None:
        EVENTS.save(self.db, PERSON_CHANGED, _as_told(user).model_dump(mode="json"))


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
