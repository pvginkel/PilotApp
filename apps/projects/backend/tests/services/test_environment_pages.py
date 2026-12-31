"""What the open pages are told of the environments. The events' shapes are pinned where
Agents says when: `tests/agents/test_fleet_view.py` and the person's start's tests."""

import json
from collections.abc import Generator
from queue import Empty
from typing import Any

import pytest
from flask import Flask

from app.agents.calls import PersonStarted
from app.database import scoped_session
from app.services.container import ServiceContainer
from app.services.environment_pages import (
    CHANNEL,
    FLEET_CHANGED,
    START_ENDED,
    EnvironmentPages,
)
from app.services.sse_connection_manager import SSEConnection
from tests.support.people import put_person

ENV = "env-a"


@pytest.fixture
def pages(committed_app: Flask) -> EnvironmentPages:
    pages: EnvironmentPages = committed_app.container.environment_pages()
    return pages


@pytest.fixture
def ada(committed_app: Flask) -> Generator[SSEConnection]:
    container: ServiceContainer = committed_app.container
    manager = container.sse_connection_manager()
    with scoped_session(container):
        subject = put_person(container, "ada", "Ada Example").subject
    assert subject is not None
    connection = manager.on_connect("ada-1", subject)
    yield connection
    manager.on_disconnect(connection)


def _frames(connection: SSEConnection) -> list[dict[str, Any]]:
    queued = []
    while True:
        try:
            frame = connection.next_frame(timeout=0)
        except Empty:
            return queued
        assert frame is not None
        queued.append(json.loads(frame.removeprefix("data: ")))


NOTHING = {"type": FLEET_CHANGED, "payload": {"environments": [], "left": []}}


class TestEnvironmentPages:
    def test_the_events_are_named_as_the_picker_and_the_popup_listen_for_them(
        self,
    ) -> None:
        assert (FLEET_CHANGED, START_ENDED, CHANNEL) == (
            "fleet_changed",
            "environment_start_ended",
            "projects/environments",
        )

    def test_the_pages_read_again_at_a_change_of_nothing(
        self, pages: EnvironmentPages, ada: SSEConnection
    ) -> None:
        pages.fleet_changed([], [ENV])
        _frames(ada)

        pages.read_again()

        assert _frames(ada) == [NOTHING]

    def test_none_is_told_so_before_the_first_read(
        self, pages: EnvironmentPages, ada: SSEConnection
    ) -> None:
        """The popup takes such a change for Pilot's first read."""
        pages.read_again()

        assert _frames(ada) == []

    def test_a_start_that_ended_is_told_whole(
        self, pages: EnvironmentPages, ada: SSEConnection
    ) -> None:
        pages.start_ended(
            PersonStarted(
                ENV, "failed", "It is full", "stopped", "It is full", "3 of 3"
            )
        )

        assert _frames(ada) == [
            {
                "type": START_ENDED,
                "payload": {
                    "env_id": ENV,
                    "state": "failed",
                    "reason": "It is full",
                    "status": "stopped",
                    "title": "It is full",
                    "detail": "3 of 3",
                },
            }
        ]
