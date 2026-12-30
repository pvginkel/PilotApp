"""An app whose web socket to Core is open, and a page on Core's stream, which gets what the
app sends on the channels that the page asked for."""

import json
import time
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

import httpx
from dependency_injector import providers
from flask import Flask
from pilot_core_client import channel_sender

from app.services.container import ServiceContainer
from app.services.core_channels import CoreChannels
from app.utils.lifecycle_coordinator import LifecycleCoordinator
from tests.support.core import RunningCore
from tests.support.supervisor import WAIT_SECONDS, listening, wait_until

type Event = dict[str, Any]


class SendingApp:
    """An app with the web socket that a server has, on a lifecycle of the test's own: `runs`,
    which starts it and stops it. It tries again sooner than a server does."""

    def __init__(self, app: Flask) -> None:
        self.app = app
        self.container: ServiceContainer = app.container  # type: ignore[attr-defined]
        self.runs = LifecycleCoordinator(graceful_shutdown_timeout=20)
        self.channels = CoreChannels(
            self.container.core_service(),
            self.container.health_service(),
            self.runs,
            retry=0.05,
            first_pause=0.05,
        )
        self.container.core_channels.override(providers.Object(self.channels))

    @property
    def problems(self) -> dict[str, str]:
        """What it says of itself, still ready whatever that is."""
        answer = self.app.test_client().get("/health/readyz")
        body = answer.get_json()
        assert (answer.status_code, body["ready"]) == (200, True)
        problems: dict[str, str] = body.get("problems", {})
        return problems

    def wait_until_open(self) -> None:
        """Until Core reads from the web socket, and so has ended the streams that there were:
        it says that it dropped an event on a channel that isn't the app's."""
        with listening(channel_sender.__name__) as log:
            wait_until(lambda: self.problems == {}, "an open web socket")
            self.channels.send("nobody/nothing", "nothing", {})
            log.wait_for("Core dropped an event on the channel 'nobody/nothing': .*")


class CorePage:
    """What a page hears on its stream."""

    def __init__(self, lines: Iterator[str]) -> None:
        self._frames = _frames(lines)

    def event(self) -> Event:
        """The next event, heartbeats apart: its `type`, its `payload` and its `channel`."""
        until = time.perf_counter() + WAIT_SECONDS
        name, data = next(self._frames)
        while name == "heartbeat":
            assert time.perf_counter() < until, f"no event in {WAIT_SECONDS} s"
            name, data = next(self._frames)
        assert name == "message", (name, data)
        event: Event = data
        return event

    def events(self, count: int) -> list[Event]:
        return [self.event() for _ in range(count)]


@contextmanager
def page_of_core(core: RunningCore, *channels: str) -> Iterator[CorePage]:
    """The page of somebody who is signed in, once its channels count."""
    with httpx.stream(
        "GET",
        f"{core.url}/api/core/ui/sse/stream",
        params={"request_id": "page", "channel": channels},
        cookies={"access_token": core.token()},
        timeout=WAIT_SECONDS,
    ) as answer:
        assert answer.status_code == 200, answer.read()
        page = CorePage(answer.iter_lines())
        name, _ = next(page._frames)
        assert name == "ready"
        yield page


def _frames(lines: Iterator[str]) -> Iterator[tuple[str, Any]]:
    name, data = "message", ""
    for line in lines:
        field, _, value = line.partition(":")
        if field == "event":
            name = value.strip()
        elif field == "data":
            data = value.strip()
        elif not line:
            yield name, json.loads(data) if data else None
            name, data = "message", ""
