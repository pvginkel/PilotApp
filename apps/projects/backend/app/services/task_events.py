"""How a task's events get to the page that asked for the task: on a channel of Core's that is
that page's alone."""

from typing import Any

from app.services.core_channels import CoreChannels


def tasks_channel(request_id: str) -> str:
    """The channel of Core's that the events of the tasks go on which a page asked for with
    this id."""
    return f"projects/page-{request_id}/tasks"


class TaskEvents:
    """Sends the events of the tasks."""

    def __init__(self, core_channels: CoreChannels) -> None:
        self._channels = core_channels

    def send(self, request_id: str | None, payload: dict[str, Any]) -> None:
        """Send a task's event by the id that the page gave as it asked. The page draws that
        at random, so nobody else asks for the channel. Without one the event is for nobody."""
        if request_id is not None:
            self._channels.send(tasks_channel(request_id), "task_event", payload)
