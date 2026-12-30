"""What the pages' streams are given of the events, without the streams themselves, which are
in `tests/api/test_sse.py`."""

import json
from collections.abc import Iterator
from queue import Empty
from typing import Any

import pytest

from app.services.sse_connection_manager import (
    BROADCAST_TARGET,
    LOCAL_ADMIN_TARGET,
    SSEConnection,
    SSEConnectionManager,
    Target,
)
from app.utils.lifecycle_coordinator import LifecycleCoordinator


@pytest.fixture
def lifecycle() -> LifecycleCoordinator:
    return LifecycleCoordinator(graceful_shutdown_timeout=600)


@pytest.fixture
def manager(lifecycle: LifecycleCoordinator) -> SSEConnectionManager:
    return SSEConnectionManager(lifecycle, queue_max_frames=3)


def _queued(connection: SSEConnection) -> Iterator[dict[str, Any]]:
    """The envelopes that are queued for a stream by now."""
    while True:
        try:
            frame = connection.next_frame(0.001)
        except Empty:
            return
        if frame is None:
            return
        yield json.loads(frame.removeprefix("data: "))


class TestSendEvent:
    def test_one_by_a_channel_has_its_name_on_top(
        self, manager: SSEConnectionManager
    ) -> None:
        page = manager.on_connect("page", "ada", channels=['a "quoted" ship'])

        manager.send_event(
            Target.channel('a "quoted" ship'), ["any", None], "sailed", "channel"
        )

        assert [*_queued(page)] == [
            {
                "type": "sailed",
                "payload": ["any", None],
                "channel": 'a "quoted" ship',
            }
        ]

    @pytest.mark.parametrize(
        "target",
        [
            Target.connection("page"),
            Target.subject("ada"),
            LOCAL_ADMIN_TARGET,
            BROADCAST_TARGET,
        ],
        ids=lambda target: target.kind,
    )
    def test_one_that_came_by_none_has_none(
        self, manager: SSEConnectionManager, target: Target
    ) -> None:
        page = manager.on_connect("page", "ada", local_admin=True, channels=["ships"])

        manager.send_event(target, {"up_to": 41}, "task_event", "task")

        assert [*_queued(page)] == [{"type": "task_event", "payload": {"up_to": 41}}]

    def test_a_page_that_takes_none_is_ended_and_no_other(
        self, manager: SSEConnectionManager
    ) -> None:
        stalled = manager.on_connect("stalled", "ada", channels=["ships"])
        other = manager.on_connect("other", "ada", channels=["ships"])

        heard = []
        for number in range(5):
            manager.send_event(Target.channel("ships"), number, "sailed", "channel")
            heard += [each["payload"] for each in _queued(other)]

        assert (stalled.closed, manager.has_connection("stalled")) == (True, False)
        assert heard == [0, 1, 2, 3, 4]


class TestCloseAll:
    def test_each_is_ended_with_what_it_was_still_to_say(
        self, manager: SSEConnectionManager
    ) -> None:
        gone: list[str] = []
        manager.register_on_disconnect(gone.append)
        pages = [manager.on_connect(each, "ada", channels=["ships"]) for each in "ab"]
        manager.send_event(Target.channel("ships"), None, "sailed", "channel")

        assert manager.close_all() == 2

        assert [page.next_frame(0) for page in pages] == [None, None]
        assert gone == ["a", "b"]
        # The end of its stream is no second one.
        manager.on_disconnect(pages[0])
        assert gone == ["a", "b"]
        assert manager.close_all() == 0

    def test_whoever_comes_after_it_is_connected(
        self, manager: SSEConnectionManager
    ) -> None:
        manager.on_connect("page", "ada")
        manager.close_all()

        page = manager.on_connect("page", "ada", channels=["ships"])
        manager.send_event(Target.channel("ships"), 1, "sailed", "channel")

        assert [each["payload"] for each in _queued(page)] == [1]
