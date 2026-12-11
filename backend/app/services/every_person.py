"""An event that concerns every person signed in alike, sent to each person's
connections (SSE-2)."""

from typing import TYPE_CHECKING, Any

from sqlalchemy import select

from app.models import User
from app.models.reference import UserKind
from app.services.sse_connection_manager import SSEConnectionManager, Target

if TYPE_CHECKING:
    from app.services.container import ServiceContainer


def tell_every_person(
    container: "ServiceContainer",
    manager: SSEConnectionManager,
    payload: dict[str, Any],
    event_name: str,
    service_type: str,
) -> None:
    """Send the event to every person's connections, the people read on a
    session of its own: the caller may be a request, whose session is the
    container's."""
    with container.session_maker()() as db:
        subjects = db.scalars(
            select(User.subject)
            .where(User.kind_code == UserKind.PERSON)
            .order_by(User.subject)
        ).all()
    for subject in subjects:
        # A person's row has a subject (`ck_users_person`).
        assert subject is not None
        manager.send_event(Target.subject(subject), payload, event_name, service_type)
