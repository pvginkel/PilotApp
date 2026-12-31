"""What the tests of both halves of the controller's client share: the
environment, and a server's scripted answers."""

import json
from collections.abc import Callable, Iterable, Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from typing import Any

from app.services.fake_controller_records import Issue
from tests.support.serving import Serving

ENV = "example-env-1"

ENVIRONMENT = {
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

OUTDATED: Issue = {
    "severity": "warning",
    "title": "The environment runs an outdated worker",
}

CANNOT_START: Issue = {
    "severity": "error",
    "title": "The environment's pod cannot start",
    "detail": "image pull backoff",
    "time": datetime(2026, 12, 9, 14, 2, tzinfo=UTC),
}


@contextmanager
def scripted(
    status: str, headers: list[tuple[str, str]], body: Iterable[bytes]
) -> Iterator[str]:
    """A server answering every request with one canned response; its base URL."""

    def application(
        environ: Any, start_response: Callable[..., Any]
    ) -> Iterable[bytes]:
        start_response(status, headers)
        return body

    serving = Serving(application)
    try:
        yield serving.url
    finally:
        serving.close()


def problem(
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


def offsets(lines: list[str]) -> list[int]:
    offsets, size = [], 0
    for line in lines:
        size += len(line.encode()) + 1
        offsets.append(size)
    return offsets
