"""This app's copy of Core's Users, by their ids. Core makes each and changes it, and the
copy has what Core told last.

`join_calls` and `alarm_seen_at` are this app's own. Nothing here writes them, and a User
who comes new has them as any new row does.

**The copy takes only what fits it.** Core never takes a User away, and nobody's handle,
sign-in or place in the colours ever goes to another one. So where Core lacks a User of the
copy, or has another one with what is theirs, one of the two databases was lost, made anew
or set back. A copy that went along with that would have the record name the wrong people.
"""

from collections.abc import Iterable, Sequence
from typing import Any

from pilot_core_client.people import UserSchema
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.models import User
from app.models.reference import UserKind

_NOBODY_ELSES = {
    "handle": "handle",
    "subject": "sign-in",
    "avatar_slot": "place in the colours",
}
"""What no two Users have the same, and how it is called."""

_WHAT_TO_DO = (
    "Nothing of it was taken, and this app goes on with the people that it has. One of"
    " the two databases was lost, made anew or set back. On a stage, stop both apps and"
    " put Core's Users back from this app's with the script that moves the users. In a"
    " development environment, make both databases anew"
)


class NotTakenError(Exception):
    """The copy takes nothing of what Core told, and this says why."""


class DoesNotFitError(NotTakenError):
    """What Core told doesn't fit the copy. It names the Users by their handles and says
    what to do."""

    def __init__(self, misfits: Iterable[str]) -> None:
        super().__init__(f"{'; '.join(misfits)}. {_WHAT_TO_DO}")


class UnknownKindError(NotTakenError):
    """Core has a User of a kind that this version of the app doesn't know."""

    def __init__(self, told: UserSchema) -> None:
        super().__init__(
            f"Core's {told.handle} is of the kind {told.kind!r}, which this app doesn't"
            " know. It takes a newer version of it"
        )


class PeopleCopy:
    """Writes the copy, in the session's transaction."""

    def __init__(self, db: Session) -> None:
        self.db = db

    def take_all(self, told: Sequence[UserSchema]) -> None:
        """Make the copy what Core has, all of it.

        Raises:
            DoesNotFitError: It isn't all of those whom the copy has, or doesn't fit one.
            UnknownKindError: One is of a kind that isn't known here.
        """
        copy = self._copy()
        ids = {user.id for user in told}
        missing = sorted(user.handle for user in copy if user.id not in ids)
        misfits = []
        if missing:
            misfits.append(f"Core doesn't have {', '.join(missing)}, whom this app has")
        self._write(copy, told, misfits)

    def take(self, told: UserSchema) -> None:
        """Make one User in the copy what Core told of them, a new one or one that is
        there.

        Raises:
            DoesNotFitError: Another one in the copy has what is this one's alone.
            UnknownKindError: They are of a kind that isn't known here.
        """
        self._write(self._copy(), [told], [])

    def add(self, told: UserSchema) -> User:
        """Put a User into the copy who isn't there. One who came meanwhile stays as they
        are, since an event may have told of them later than this was told.

        Raises:
            DoesNotFitError: Another one in the copy has what is this one's alone.
            UnknownKindError: They are of a kind that isn't known here.
        """
        self.db.execute(insert(User).values(_columns(told)).on_conflict_do_nothing())
        added = self.db.get(User, told.id)
        if added is None:
            raise DoesNotFitError(_clashes(self._copy(), told))
        return added

    def _copy(self) -> Sequence[User]:
        return self.db.scalars(select(User).order_by(User.handle)).all()

    def _write(
        self, copy: Sequence[User], told: Sequence[UserSchema], misfits: list[str]
    ) -> None:
        for user in sorted(told, key=lambda user: user.handle):
            misfits.extend(_clashes(copy, user))
        if misfits:
            raise DoesNotFitError(misfits)

        known = {user.id: _as_told(user) for user in copy}
        # One who is as Core told isn't written. So a whole that says nothing new waits
        # for nobody who is at a row, and nobody waits for it.
        changed = [_columns(user) for user in told if known.get(user.id) != user]
        if not changed:
            return
        # A call that asked Core about somebody new can be adding them at this moment. The
        # row is then theirs, and is changed.
        row = insert(User)
        self.db.execute(
            row.on_conflict_do_update(
                index_elements=[User.id],
                set_={name: row.excluded[name] for name in changed[0] if name != "id"},
            ),
            changed,
        )


def _clashes(copy: Iterable[User], told: UserSchema) -> list[str]:
    """What a User of Core's has that is another one's in the copy."""
    return [
        f"Core's {told.handle} has the {called} of this app's {user.handle}, who is"
        " another User"
        for user in copy
        for name, called in _NOBODY_ELSES.items()
        if user.id != told.id
        and getattr(told, name) is not None
        and getattr(told, name) == getattr(user, name)
    ]


def _columns(told: UserSchema) -> dict[str, Any]:
    """The values of a User's that are Core's, by their columns here."""
    if told.kind not in UserKind:
        raise UnknownKindError(told)
    return {
        "id": told.id,
        "kind_code": UserKind(told.kind),
        "subject": told.subject,
        "handle": told.handle,
        "name": told.name,
        "email": told.email,
        "avatar_slot": told.avatar_slot,
        "alarms": told.alarms,
        "created_at": told.created_at,
    }


def _as_told(user: User) -> UserSchema:
    """A User of the copy, as Core tells of one."""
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
