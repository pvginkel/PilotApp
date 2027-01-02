"""A project's live events (F80.2; design 2 §6.2): once a change to what its
timeline, head or tab shows commits, one event names the project, and the page
whose write committed it where its request named one (`X-Sender`); and once a
work item's status moves, one carries it, read after the commit.

On Core's channels, where the app's pages hear them, a project's change is on
one with every other project's, for whoever shows the projects, and a work
item's moved status on its project's own.

A client outside the browser follows both on the stream that it holds here
(`app/api/sse.py`), which has nothing else. Every project is everybody's to read
(F105), so each event goes to the connections of every person and every service
user there, by their subject (SSE-2). A person is a user who has chosen a handle;
before that, the app shows no project. Only the process that holds a connection
delivers to it: an event another process sends reaches nobody there (design 2
§8.1).
"""

import uuid
from typing import TYPE_CHECKING, Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.engine.bus import EngineBus, EngineEvent, ProjectChanged, WorkMoved
from app.models import User
from app.models.reference import UserKind
from app.services.sse_connection_manager import Target
from app.services.timeline_status import work_status
from app.utils.sender import current_sender

if TYPE_CHECKING:
    from app.services.container import ServiceContainer

EVENT_NAME = "project_changed"
"""The event a project's change travels as, `{"project_id": <id>}`, with
`"sender": <page>` where the request that committed it named its page."""

CHANNEL = "projects/projects"
"""The channel of Core's that a project's change goes on."""

WORK_EVENT_NAME = "work_moved"
"""The event a work item's moved status travels as, `{"project_id": <id>,
"item_id": <id>, "work": <the timeline item's `work`>}`."""


def feed_channel(project_id: uuid.UUID) -> str:
    """The channel of Core's that the moves of a project's work items go on."""
    return f"projects/project-{project_id}/feed"


class ProjectEventService:
    """A subscriber of the engine's bus, from its construction on."""

    def __init__(
        self,
        container: "ServiceContainer",
        engine_bus: EngineBus,
    ) -> None:
        self._container = container
        engine_bus.subscribe(self.deliver)

    def deliver(self, event: EngineEvent) -> None:
        """Send a `ProjectChanged`, or a `WorkMoved` with the work item's
        status as it reads now, to every person's and every service user's
        connections, and on its channel of Core's. A `WorkMoved` of a Session
        with no work item sends nothing."""
        if not isinstance(event, ProjectChanged | WorkMoved):
            return
        name, channel = EVENT_NAME, CHANNEL
        payload: dict[str, Any] = {"project_id": str(event.project_id)}
        # Within a request the bus delivers before the response is written,
        # at its teardown's commit or a block's of its own: the page that
        # sent it reads every query again after this.
        if isinstance(event, ProjectChanged) and (sender := current_sender()):
            payload["sender"] = sender
        with self._open_session() as db:
            if isinstance(event, WorkMoved):
                work = work_status(
                    db,
                    [event.work_id],
                    unreachable=self._container.controller_outage().holds,
                    halts=self._container.usage_halts(),
                    slots=self._container.work_slots(),
                    estimates=self._container.step_estimates(),
                    uses=self._container.session_uses(),
                ).get(event.work_id)
                if work is None:
                    return
                name, channel = WORK_EVENT_NAME, feed_channel(event.project_id)
                payload["item_id"] = str(event.work_id)
                payload["work"] = work.model_dump(mode="json")
            subjects = db.scalars(
                select(User.subject)
                .where(User.kind_code.in_([UserKind.PERSON, UserKind.SERVICE]))
                .order_by(User.subject)
            ).all()
        connections = self._container.sse_connection_manager()
        for subject in subjects:
            # A person's and a service user's row have a subject
            # (`ck_users_person`, `ck_users_service`).
            assert subject is not None
            connections.send_event(Target.subject(subject), payload, name, "project")
        self._container.core_channels().send(channel, name, payload)

    def _open_session(self) -> Session:
        # Not `scoped_session`, which is not for use inside a request: the bus
        # delivers inside `run_after_commit_callbacks()`, which a request's
        # teardown runs before it resets the request's session.
        session: Session = self._container.session_maker()()
        return session
