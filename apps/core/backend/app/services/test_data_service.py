"""The invented people: those of the dev stack's seed, which `cli load-test-data` loads,
the suites' databases with it, and those that a suite or a check on the dev stage makes by
the testing endpoints. Every one is invented: this repository is public."""

import uuid
from datetime import UTC, datetime

from pilot_core_client.tokens import Caller
from sqlalchemy.orm import Session

from app.models import User, UserKind
from app.services.people_service import PeopleService


class TestDataService:
    """Makes them."""

    def __init__(self, db: Session, people_service: PeopleService) -> None:
        self.db = db
        self.people_service = people_service

    def load_all(self) -> int:
        """Put the seed's people into a new database, and say how many they are.

        The seeds of the apps that keep a copy of the Users have the same people, with the
        same ids and the same values, so that a copy fits however the databases were
        loaded. So each value is fixed here, the date too. No event tells of them: who
        follows Core begins with everybody there is.
        """
        seed = [
            _person(
                uuid.UUID("6a1aae0b-8079-424a-80a2-147b8acc5f90"),
                handle="ada",
                name="Ada Example",
                avatar_slot=1,
                created_at=datetime(2026, 10, 2, 9, 0, tzinfo=UTC),
            ),
            _person(
                uuid.UUID("19993c01-4c8b-491b-9234-e3e14523c698"),
                handle="ben",
                name="Ben Example",
                avatar_slot=2,
                created_at=datetime(2026, 10, 5, 9, 0, tzinfo=UTC),
            ),
        ]
        self.db.add_all(seed)
        self.db.flush()
        return len(seed)

    def person(self, handle: str, name: str | None) -> User:
        """Make a person as the handle step does, by a subject that nobody signs in with.
        Without a name they are called by their handle.

        Raises:
            ValidationException: The handle is not lower-case letters, digits and hyphens
            InvalidOperationException: The handle is Pilot's or somebody else's
        """
        nobody = Caller(
            subject=f"invented-{uuid.uuid4()}",
            name=name,
            email=None,
            roles=frozenset(),
            let_in=False,
            app=None,
        )
        return self.people_service.choose_handle(nobody, handle)


def _person(
    id: uuid.UUID, *, handle: str, name: str, avatar_slot: int, created_at: datetime
) -> User:
    return User(
        id=id,
        kind_code=UserKind.PERSON,
        subject=f"example-{handle}",
        handle=handle,
        name=name,
        email=f"{handle}@example.com",
        avatar_slot=avatar_slot,
        created_at=created_at,
    )
