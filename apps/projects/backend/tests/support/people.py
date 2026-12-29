"""The Users of the suite's databases. On a stage each is a copy of one of Core's, and a
test that is about something else puts its rows in by itself."""

from pilot_core_client.people import UserSchema
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import User
from app.models.reference import UserKind
from app.services.test_data_service import PILOT


def put_pilot(session: Session) -> None:
    """Pilot's own row, which every database of a run begins with: most tests run with no
    Core that it could come from. Its id is the one that a new Core gives it."""
    session.add(
        User(
            id=PILOT.id,
            kind_code=UserKind.AGENT,
            handle=PILOT.handle,
            name=PILOT.name,
        )
    )


def in_the_copy(session: Session) -> dict[str, UserSchema]:
    """What the copy has of each User, by their handle, in the shape in which Core gives
    one."""
    return {
        user.handle: UserSchema(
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
        for user in session.scalars(select(User))
    }
