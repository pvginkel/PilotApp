"""What the open pages are told of the environments. The events' shapes are pinned where
Agents says when: `tests/agents/test_fleet_view.py` and the person's start's tests."""

from collections.abc import Iterator

import pytest
from flask import Flask

from app.agents.calls import PersonStarted
from app.services.environment_pages import (
    CHANNEL,
    FLEET_CHANGED,
    START_ENDED,
    EnvironmentPages,
)
from tests.support.heard import Heard, hearing

ENV = "env-a"


@pytest.fixture
def pages(committed_app: Flask) -> EnvironmentPages:
    pages: EnvironmentPages = committed_app.container.environment_pages()
    return pages


@pytest.fixture
def heard(committed_app: Flask) -> Iterator[Heard]:
    with hearing(committed_app.container, CHANNEL) as heard:
        yield heard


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
        self, pages: EnvironmentPages, heard: Heard
    ) -> None:
        pages.fleet_changed([], [ENV])
        heard.events()

        pages.read_again()

        assert heard.events() == [NOTHING]

    def test_none_is_told_so_before_the_first_read(
        self, pages: EnvironmentPages, heard: Heard
    ) -> None:
        """The popup takes such a change for Pilot's first read."""
        pages.read_again()

        assert heard.events() == []

    def test_a_start_that_ended_is_told_whole(
        self, pages: EnvironmentPages, heard: Heard
    ) -> None:
        pages.start_ended(
            PersonStarted(
                ENV, "failed", "It is full", "stopped", "It is full", "3 of 3"
            )
        )

        assert heard.events() == [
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
