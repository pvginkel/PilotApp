"""The requests the app takes that no route of its has.

An address that has moved answers `404` as a thing that is gone does, so a test
that expects a `404`, or does not look at the answer, would go on passing on it."""

import threading
import uuid
from dataclasses import dataclass
from typing import Any

from flask import Flask, request, request_started
from werkzeug.exceptions import NotFound

from app.app import App


@dataclass(frozen=True)
class UnroutedRequest:
    """A request that no route of `app` took."""

    app: Flask
    method: str
    path: str

    def __str__(self) -> str:
        return f"{self.method} {self.path}"

    def has_a_route_with_an_id_for(self, part: str) -> bool:
        """Whether a route takes the path with an id in place of `part`."""
        an_id = str(uuid.UUID(int=0))
        path = "/".join(
            an_id if each == part else each for each in self.path.split("/")
        )
        try:
            self.app.url_map.bind("").match(path, method=self.method)
        except NotFound:
            return False
        return True


class UnroutedRequests:
    """Notes each request that no route took, of every app of Pilot's in the
    process, by its test client or over HTTP; a fake's app is none."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._noted: list[UnroutedRequest] = []

    def install(self) -> None:
        request_started.connect(self._note)

    def uninstall(self) -> None:
        request_started.disconnect(self._note)

    def drain(self) -> list[UnroutedRequest]:
        """The requests noted since the last call."""
        with self._lock:
            noted, self._noted = self._noted, []
        return noted

    def expect_no_id(self, given: str) -> None:
        """Drains the one request noted, which no route took for want of an id:
        its path has `given` where a route takes one."""
        [unrouted] = self.drain()
        assert unrouted.has_a_route_with_an_id_for(given), (
            f"No route of the app has {unrouted} with an id for {given}"
        )

    def _note(self, sender: Flask, **_: Any) -> None:
        if isinstance(sender, App) and isinstance(request.routing_exception, NotFound):
            with self._lock:
                self._noted.append(
                    UnroutedRequest(sender, request.method, request.path)
                )
