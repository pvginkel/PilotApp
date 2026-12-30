"""Who calls, as a User on the record: a person, or a service user, the party a call from
outside Pilot is made as (DB 338). The rows are a copy of Core's Users, and Core is asked
about a caller whom the copy doesn't have yet."""

import logging
import re

from pilot_core_client.errors import RefusedError, UnavailableError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.exceptions import InvalidOperationException, SignInUnavailableException
from app.models import User
from app.models.reference import UserKind
from app.services.auth_service import AuthContext
from app.services.core_service import CoreService
from app.services.people_copy import NotTakenError, PeopleCopy

logger = logging.getLogger(__name__)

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
        user = self.db.scalars(select(User).where(User.subject == auth.subject)).first()
        if user is None and self.core_service.there_is_one:
            return self._at_core(auth)
        return user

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

    def require_calling_service(self, auth: AuthContext, operation: str) -> User:
        """The User that stands for the service that calls, for what the record
        names it by.

        Raises:
            InvalidOperationException: no User stands for it, or no service
                calls, as while sign-in is off.
            SignInUnavailableException: Core did not say who they are.
        """
        user = self.find(auth)
        if user is None and auth.app is not None:
            raise InvalidOperationException(
                operation,
                f"Pilot has no User for the service {auth.app!r}, by which the"
                " record could name it",
            )
        if user is None or user.kind_code is not UserKind.SERVICE:
            raise InvalidOperationException(operation, "you do not call as a service")
        return user

    def switch_join_calls(self, person: User, on: bool) -> None:
        """Turn `person`'s switch *Join projects started on my behalf*: on,
        they are a member of every project a call starts from now on, and of
        none a call started while it was off (F134.2; DB 339)."""
        person.join_calls = on
