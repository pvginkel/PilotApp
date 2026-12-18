"""An event that concerns every person signed in alike, sent to each person's
connections (SSE-2), and one that concerns every service user too, a
project's, sent to theirs as well: a service user reads every project as a
person does, and a client outside the browser follows them on the stream
under its token."""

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
    *,
    service_users: bool = False,
) -> None:
    """Send the event to every person's connections, and with `service_users`
    every service user's too, the users read on a session of its own: the
    caller may be a request, whose session is the container's."""
    kinds = [UserKind.PERSON, UserKind.SERVICE] if service_users else [UserKind.PERSON]
    with container.session_maker()() as db:
        subjects = db.scalars(
            select(User.subject).where(User.kind_code.in_(kinds)).order_by(User.subject)
        ).all()
    for subject in subjects:
        # A person's and a service user's row have a subject (`ck_users_person`,
        # `ck_users_service`).
        assert subject is not None
        manager.send_event(Target.subject(subject), payload, event_name, service_type)
