"""The helpers the controller's client's tests share."""

import json
import threading
from collections.abc import Callable, Iterable, Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from typing import Any

from werkzeug.serving import make_server

from app.services.fake_controller_records import Issue

ENV = "example-env-1"


_ENVIRONMENT = {
    "envId": ENV,
    "repo": "example/Example",
    "repos": [
        {
            "url": "https://github.com/example/Example.git",
            "dir": "/work/Example",
            "shared": False,
            "ref": "main",
        }
    ],
    "profile": "default",
    "status": "stopped",
    "mode": "normal",
    "setupRunning": False,
    "capabilities": {
        "capacityExempt": {"enabled": False},
        "editor": {
            "state": "none",
            "address": None,
            "basePath": f"/code/{ENV}",
            "opens": None,
        },
    },
    "lastEnvActivity": None,
}


"""An environment as the controller writes it, for a scripted answer."""


_OUTDATED: Issue = {
    "severity": "warning",
    "title": "The environment runs an outdated worker",
}


_CANNOT_START: Issue = {
    "severity": "error",
    "title": "The environment's pod cannot start",
    "detail": "image pull backoff",
    "time": datetime(2026, 12, 9, 14, 2, tzinfo=UTC),
}


@contextmanager
def _scripted(
    status: str, headers: list[tuple[str, str]], body: Iterable[bytes]
) -> Iterator[str]:
    """A server answering every request with one canned response; its base URL."""

    def application(
        environ: Any, start_response: Callable[..., Any]
    ) -> Iterable[bytes]:
        start_response(status, headers)
        return body

    server = make_server("127.0.0.1", 0, application, threaded=True)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}"
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


def _problem(
    status: int, problem_type: str
) -> tuple[str, list[tuple[str, str]], list[bytes]]:
    body = json.dumps(
        {"type": problem_type, "title": "a scripted problem", "status": status}
    )
    return (
        f"{status} Scripted",
        [("Content-Type", "application/problem+json")],
        [body.encode()],
    )


def _offsets(lines: list[str]) -> list[int]:
    offsets, size = [], 0
    for line in lines:
        size += len(line.encode()) + 1
        offsets.append(size)
    return offsets
