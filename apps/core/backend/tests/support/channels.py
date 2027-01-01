"""A page on its stream and an app's backend on its web socket, each by a real connection
to a Core at an address of its own, and what else either of them calls there."""

import json
from collections.abc import Collection, Iterator
from contextlib import contextmanager
from typing import Any
from uuid import uuid4

import httpx
from flask import Flask
from websockets.sync.client import ClientConnection, connect

from app.services.container import ServiceContainer
from app.services.sse_connection_manager import Target
from tests.support.signing_core import PROJECTS, SigningCore, bearer, persons_token

STREAM = "/api/core/ui/sse/stream"

NOTHING = "nothing"
"""A message that is no event, which Core says so of."""

MARK = "projects/mark"
"""The channel by which a test knows how far a page has heard."""

type Json = dict[str, Any]


class EndedBeforeReady(Exception):
    """A stream that ended with nothing said. Core ends each stream as a web socket opens,
    one that hasn't begun too."""


class Page:
    """What a page hears on its stream. One that is open has a heartbeat every second where
    there is no event, and five of them in a row fail a test that waits for one, or for the
    end."""

    def __init__(self, lines: Iterator[str]) -> None:
        self._frames = _frames(lines)

    def frame(self) -> tuple[str, Any]:
        """The next that is said: the name of its event, `message` where it has none, and
        its data."""
        return next(self._frames)

    def event(self) -> Json:
        """The next event that isn't a heartbeat, as its envelope."""
        return next(self._events())

    def events(self, count: int) -> list[Json]:
        return [self.event() for _ in range(count)]

    def rest(self) -> list[Json]:
        """Every event until the end of the stream."""
        return list(self._events())

    def _events(self) -> Iterator[Json]:
        heartbeats = 0
        for name, data in self._frames:
            if name == "heartbeat":
                heartbeats += 1
                assert heartbeats < 5, "nothing came in five seconds"
                continue
            assert name == "message", (name, data)
            heartbeats = 0
            yield data


class Site:
    """Core at an address of its own. Without a `core` that signs people in, whoever calls
    is the local admin."""

    def __init__(self, url: str, app: Flask, core: SigningCore | None = None) -> None:
        self.url = url
        self.app = app
        self._core = core
        self._cookies: dict[str, dict[str, str]] = {}

    @property
    def container(self) -> ServiceContainer:
        container: ServiceContainer = self.app.container  # type: ignore[attr-defined]
        return container

    @property
    def signs_in(self) -> bool:
        return self._core is not None

    def cookies(self, subject: str) -> dict[str, str]:
        """Those of somebody's page."""
        if self._core is None:
            return {}
        if subject not in self._cookies:
            browser = self._core.signed_in(subject=subject)
            self._cookies[subject] = {"access_token": persons_token(browser)}
        return self._cookies[subject]

    @contextmanager
    def app_socket(
        self,
        *,
        app: str = "projects",
        headers: dict[str, str] | None = None,
        at_once: bool = False,
        **other: Any,
    ) -> Iterator[ClientConnection]:
        """The web socket of an app's backend, by default of Projects by its own client.
        It is given once Core reads from it, and so has ended the streams that were open
        before it, or `at_once`, as soon as the app knows that it is open."""
        with connect(
            f"{self.url.replace('http://', 'ws://')}/api/core/apps/{app}/channels",
            additional_headers=self._as_projects() if headers is None else headers,
            proxy=None,
            **other,
        ) as web_socket:
            if not at_once:
                web_socket.send(NOTHING)
                assert "refused" in json.loads(web_socket.recv(5))
            yield web_socket

    @contextmanager
    def said(
        self, query: dict[str, Any], cookies: dict[str, str] | None = None
    ) -> Iterator[Page]:
        """What is said to a page that asks for its stream."""
        with httpx.stream(
            "GET", self.url + STREAM, params=query, cookies=cookies, timeout=5
        ) as answer:
            assert answer.status_code == 200, answer.read()
            assert answer.headers["Content-Type"].startswith("text/event-stream")
            yield Page(answer.iter_lines())

    @contextmanager
    def page(
        self, *channels: str, request_id: str = "page", subject: str = "subject-ada"
    ) -> Iterator[Page]:
        """The page of somebody who is signed in, once its stream is `ready`."""
        query = {"request_id": request_id, "channel": channels}
        with self.said(query, self.cookies(subject)) as page:
            try:
                first = page.frame()
            except StopIteration:
                # Which a context manager would give as a RuntimeError.
                raise EndedBeforeReady from None
            assert first == ("ready", {"heartbeat": 1})
            yield page

    def change(
        self,
        *,
        add: Collection[str] = (),
        drop: Collection[str] = (),
        request_id: str = "page",
        subject: str = "subject-ada",
    ) -> tuple[int, str | None]:
        """Have a page ask for other channels. Gives the status and the code of a refusal."""
        answer = httpx.post(
            f"{self.url}/api/core/ui/sse/channels",
            json={"request_id": request_id, "add": [*add], "drop": [*drop]},
            cookies=self.cookies(subject),
            timeout=5,
        )
        return answer.status_code, answer.json()["code"] if answer.content else None

    def send_list(
        self,
        what: str,
        said: Json,
        *,
        app: str = "projects",
        headers: dict[str, str] | None = None,
    ) -> httpx.Response:
        """The list of a source, of its `badges` or of its `conditions`, by default from
        Projects by its own client."""
        return httpx.put(
            f"{self.url}/api/core/apps/{app}/{what}",
            json=said,
            headers=self._as_projects() if headers is None else headers,
            timeout=5,
        )

    def read(self, what: str, subject: str = "subject-ada") -> Any:
        """What the page of somebody who is signed in reads: their `badges`, or the
        `conditions`."""
        answer = httpx.get(
            f"{self.url}/api/core/ui/{what}", cookies=self.cookies(subject), timeout=5
        )
        assert answer.status_code == 200, answer.text
        return answer.json()

    def told(self, page: Page) -> list[Json]:
        """What a page, which has the channel `MARK` too, was told since it was last asked."""
        mark = {"type": "mark", "payload": uuid4().hex, "channel": MARK}
        pages = self.container.sse_connection_manager()
        pages.send_event(Target.channel(MARK), mark["payload"], "mark", "channel")
        events = iter(page.event, mark)
        # Another page's asking has marks of its own.
        return [event for event in events if event["channel"] != MARK]

    def _as_projects(self) -> dict[str, str]:
        if self._core is None:
            return {}
        return bearer(self._core.services_token(client=PROJECTS))


def send(web_socket: ClientConnection, channel: str, data: Any = None) -> None:
    """An event of the name `happened`."""
    web_socket.send(json.dumps({"channel": channel, "name": "happened", "data": data}))


def happened(channel: str, data: Any = None) -> Json:
    """That event, as a page gets it."""
    return {"type": "happened", "payload": data, "channel": channel}


def _frames(lines: Iterator[str]) -> Iterator[tuple[str, Any]]:
    event, data = "message", ""
    for line in lines:
        field, _, value = line.partition(":")
        if field == "event":
            event = value.strip()
        elif field == "data":
            data = value.strip()
        elif not line:
            yield event, json.loads(data) if data else None
            event, data = "message", ""
