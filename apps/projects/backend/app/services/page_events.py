"""What the server tells the open pages of as it happens. Today's page hears it on the stream
that it holds here (`app/api/sse.py`), and any page that asked Core for the channel hears it from
Core.

This is the one place that hands on an event, to both. Whoever has one names its channel here, or
says that it is for none. Only the frontend's version isn't handed on by it: that is the
template's own (`frontend_version_service.py`) and is for today's page alone.
"""

from collections.abc import Iterable
from typing import Any

from app.services.core_channels import CoreChannels
from app.services.sse_connection_manager import SSEConnectionManager, Target
from app.services.task_service import TaskCaller, task_event_target


def tasks_channel(request_id: str) -> str:
    """The channel of Core's that the events of the tasks go on which a page asked for with
    this id."""
    return f"projects/page-{request_id}/tasks"


class PageEvents:
    """Hands each event to today's stream and to Core."""

    def __init__(
        self, sse_connection_manager: SSEConnectionManager, core_channels: CoreChannels
    ) -> None:
        self._manager = sse_connection_manager
        self._channels = core_channels

    def send(
        self,
        targets: Iterable[Target],
        payload: dict[str, Any],
        event_name: str,
        service_type: str,
        *,
        channel: str | None,
    ) -> bool:
        """Send an event, once the change that it tells of is saved: on today's stream to each
        of the targets, and to Core once, however many of those there are. The answer is False
        where Core takes no event as large, and True otherwise.

        Args:
            targets: Whose connections it goes to
            payload: Its data, any JSON
            event_name: What happened
            service_type: What it is counted under in the stream's metrics
            channel: The channel of Core's that it is for, with this app's name in front, or
                None where it is for none. Whoever is signed in may ask for any
        """
        for target in targets:
            self._manager.send_event(target, payload, event_name, service_type)
        return channel is None or self._channels.send(channel, event_name, payload)

    def send_task_event(self, caller: TaskCaller, payload: dict[str, Any]) -> None:
        """Send a task's event to whoever started the task: on today's stream by who they are,
        and to Core by the id that their page gave as it asked. The page draws that at random,
        so nobody else asks for the channel. Without one the event is for none."""
        asked_with = caller.request_id
        self.send(
            [task_event_target(caller.subject)],
            payload,
            "task_event",
            "task",
            channel=None if asked_with is None else tasks_channel(asked_with),
        )
