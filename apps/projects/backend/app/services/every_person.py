"""An event that concerns every person signed in alike, sent to each person's
connections (SSE-2), and one that concerns every service user too, a
project's, sent to theirs as well: a service user reads every project as a
person does, and a client outside the browser follows them on the stream
under its token. Core gets it once, on the event's channel, whoever there is
to tell."""

from typing import TYPE_CHECKING, Any

from sqlalchemy import select

from app.models import User
from app.models.reference import UserKind
from app.services.sse_connection_manager import Target

if TYPE_CHECKING:
    from app.services.container import ServiceContainer


def tell_every_person(
    container: "ServiceContainer",
    payload: dict[str, Any],
    event_name: str,
    service_type: str,
    *,
    channel: str,
    service_users: bool = False,
) -> None:
    """Send the event to every person's connections, and with `service_users`
    every service user's too, and to Core on `channel` (`PageEvents.send`).
    The users are read on a session of its own: the caller may be a request,
    whose session is the container's."""
    kinds = [UserKind.PERSON, UserKind.SERVICE] if service_users else [UserKind.PERSON]
    with container.session_maker()() as db:
        subjects = db.scalars(
            select(User.subject).where(User.kind_code.in_(kinds)).order_by(User.subject)
        ).all()
    targets = []
    for subject in subjects:
        # A person's and a service user's row have a subject (`ck_users_person`,
        # `ck_users_service`).
        assert subject is not None
        targets.append(Target.subject(subject))
    container.page_events().send(
        targets, payload, event_name, service_type, channel=channel
    )
