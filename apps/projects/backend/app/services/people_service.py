"""The signed-in person on the record: the User row, born at the handle step
(F137, DB decision 30), refreshed at every later sign-in; and a service user,
the party a call from outside Pilot is made as, whose row its command makes
(DB 338). The rows are a copy of Core's Users, and Core is asked about a caller
whom the copy doesn't have yet."""

import logging
import re
import unicodedata
from datetime import UTC, datetime
from itertools import count

from pilot_core_client.errors import RefusedError, UnavailableError
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.exceptions import (
    InvalidOperationException,
    SignInUnavailableException,
    ValidationException,
)
from app.models import User
from app.models.reference import UserKind
from app.schemas.people import SelfResponseSchema
from app.services.auth_service import AuthContext
from app.services.core_service import CoreService
from app.services.people_copy import NotTakenError, PeopleCopy

logger = logging.getLogger(__name__)

HANDLE_PATTERN = re.compile(r"[a-z0-9-]+")
"""What a handle matches whole: `ck_users_handle`."""

AGENT_HANDLE = "agent"
"""Pilot's handle, and no person's: `ck_users_agent_handle`."""


def initials(name: str) -> str:
    """What an avatar shows (F106): the first two capitals of the full name.

    A name with fewer capitals, such as a handle standing as the name, gives
    the first letters of its first two words, upper-cased.
    """
    capitals = [character for character in name if character.isupper()]
    if len(capitals) >= 2:
        return capitals[0] + capitals[1]
    words = re.findall(r"[^\W_]+", name)
    return "".join(word[0] for word in words[:2]).upper() or name[:1].upper()


def handle_prefill(name: str | None) -> str:
    """What the handle step's field starts with: the name's first word, made
    to fit a handle; empty for no name, or a word with nothing that fits."""
    if name is None:
        return ""
    folded = unicodedata.normalize("NFKD", name.split()[0].casefold())
    return re.sub(r"[^a-z0-9-]", "", folded.encode("ascii", "ignore").decode())


def self_response(person: User) -> SelfResponseSchema:
    """`person` as the self read answers."""
    is_person = person.kind_code is UserKind.PERSON
    return SelfResponseSchema(
        handle=person.handle,
        handle_prefill=None,
        name=person.name,
        initials=initials(person.name),
        avatar_slot=person.avatar_slot,
        alarms=person.alarms if is_person else None,
        join_calls=person.join_calls if is_person else None,
    )


def token_name(auth: AuthContext) -> str | None:
    """The full name the token carries; none for a blank one."""
    if auth.name is None:
        return None
    return auth.name.strip() or None


class PeopleService:
    """Who is signed in, as a User of kind person or service, keyed by the
    token's subject."""

    def __init__(self, db: Session, core_service: CoreService) -> None:
        self.db = db
        self.core_service = core_service

    def find(self, auth: AuthContext) -> User | None:
        """The caller's row, a person's or a service user's; none before a
        person chose their handle.

        A caller without a row may be somebody whom Core has already: the page
        calls right after the handle step, before Core's event is here. So
        Core is asked, and its answer is their row from then on.

        Raises:
            SignInUnavailableException: Core did not say who they are.
        """
        user = self._in_the_copy(auth)
        if user is None and self.core_service.there_is_one:
            return self._at_core(auth)
        return user

    def _in_the_copy(self, auth: AuthContext) -> User | None:
        return self.db.scalars(select(User).where(User.subject == auth.subject)).first()

    def _at_core(self, auth: AuthContext) -> User | None:
        try:
            told = self.core_service.user(auth.subject)
            return None if told is None else PeopleCopy(self.db).add(told)
        except (UnavailableError, RefusedError, NotTakenError) as error:
            logger.warning(
                "Core has no answer of use on subject %s: %s", auth.subject, error
            )
            # Not a refusal for want of a handle, which they may well have.
            raise SignInUnavailableException(
                "say who is signed in", "Core has no answer of use on them"
            ) from error

    def record_sign_in(self, auth: AuthContext) -> User | None:
        """Refresh the caller's row from the token: the name, unless the token
        carries none, the email and the last seen. None before the row exists,
        and nothing is written then, nor on a service user's row, which is its
        command's (DB 338).

        Raises:
            SignInUnavailableException: Core did not say who they are.
        """
        person = self.find(auth)
        if person is None or person.kind_code is not UserKind.PERSON:
            return person
        person.name = token_name(auth) or person.name
        person.email = auth.email
        person.last_seen_at = datetime.now(UTC)
        self.db.flush()
        return person

    def choose_handle(self, auth: AuthContext, handle: str) -> User:
        """Create the caller's row with `handle`, which never changes after,
        and the lowest free avatar slot (F132).

        The name is the token's, or the handle when the token carries none.

        Raises:
            ValidationException: the handle is not lower-case letters, digits
                and hyphens.
            InvalidOperationException: the handle is Pilot's or another
                person's, or the caller chose theirs already.
        """
        operation = f"choose the handle {handle!r}"
        if not HANDLE_PATTERN.fullmatch(handle):
            raise ValidationException(
                f"Cannot {operation} because a handle holds only lower-case "
                "letters, digits and hyphens"
            )
        if handle == AGENT_HANDLE:
            raise InvalidOperationException(operation, "it is Pilot's")

        # Choosers take turns from here to their commit, so the slot read
        # below is still free at the insert, and the checks see every row a
        # chooser before them committed.
        self.db.execute(text("LOCK TABLE users IN SHARE ROW EXCLUSIVE MODE"))

        chosen = self._in_the_copy(auth)
        if chosen is not None:
            raise InvalidOperationException(
                operation,
                f"your handle is {chosen.handle!r} already, and a handle never changes",
            )
        if self.db.scalars(select(User.id).where(User.handle == handle)).first():
            raise InvalidOperationException(operation, "another person has it")

        taken = set(
            self.db.scalars(
                select(User.avatar_slot).where(User.avatar_slot.is_not(None))
            )
        )
        person = User(
            kind_code=UserKind.PERSON,
            subject=auth.subject,
            handle=handle,
            name=token_name(auth) or handle,
            email=auth.email,
            avatar_slot=next(slot for slot in count(1) if slot not in taken),
            last_seen_at=datetime.now(UTC),
        )
        self.db.add(person)
        self.db.flush()
        return person

    def require_person(self, auth: AuthContext, operation: str) -> User:
        """The caller's row, for a write attributed to them.

        Raises:
            InvalidOperationException: the caller has not chosen a handle yet,
                or is a service user, which is no person (DB 338).
            SignInUnavailableException: Core did not say who they are.
        """
        person = self.find(auth)
        if person is None:
            raise InvalidOperationException(
                operation, "you have not chosen your handle yet"
            )
        if person.kind_code is not UserKind.PERSON:
            raise InvalidOperationException(
                operation,
                f"you call as the service user {person.handle!r}, which is no person",
            )
        return person

    def require_service_user(self, auth: AuthContext, operation: str) -> User:
        """The caller's row, for a call a service user alone makes: a
        conversation with Pilot, its second write (F150.2).

        Raises:
            InvalidOperationException: the caller is a person, one who has
                not chosen a handle yet among them.
            SignInUnavailableException: Core did not say who they are.
        """
        user = self.find(auth)
        if user is None or user.kind_code is not UserKind.SERVICE:
            raise InvalidOperationException(
                operation, "you do not call as a service user"
            )
        return user

    def switch_join_calls(self, person: User, on: bool) -> None:
        """Turn `person`'s switch *Join projects started on my behalf*: on,
        they are a member of every project a call starts from now on, and of
        none a call started while it was off (F134.2; DB 339)."""
        person.join_calls = on

    def make_service_user(self, handle: str, name: str, subject: str) -> User:
        """Put a service user on the record: a User of kind `service` with
        `handle` and `name`, which no sign-in rewrites, its `subject` the
        service account of the client whose credential it calls with (DB 180,
        338).

        Raises:
            ValidationException: the handle is not lower-case letters, digits
                and hyphens, or the name or the subject is blank.
            InvalidOperationException: the handle is Pilot's or a User's, or
                the subject is a User's.
        """
        operation = f"make the service user {handle!r}"
        if not HANDLE_PATTERN.fullmatch(handle):
            raise ValidationException(
                f"Cannot {operation} because a handle holds only lower-case "
                "letters, digits and hyphens"
            )
        for field, value in (("name", name), ("subject", subject)):
            if not value.strip():
                raise ValidationException(
                    f"Cannot {operation} because its {field} is blank"
                )
        if handle == AGENT_HANDLE:
            raise InvalidOperationException(operation, "the handle is Pilot's")

        # The checks see every row a handle step before this committed, and
        # none is written between them and the insert.
        self.db.execute(text("LOCK TABLE users IN SHARE ROW EXCLUSIVE MODE"))

        if self.db.scalars(select(User.id).where(User.handle == handle)).first():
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
        self.db.add(service_user)
        self.db.flush()
        return service_user
