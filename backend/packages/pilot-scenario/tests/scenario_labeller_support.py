"""The helpers the stub labeller's tests share."""

import json
from datetime import UTC, datetime
from typing import Any

UNTIL = datetime(2026, 11, 12, 9, 30, tzinfo=UTC)


RIDES = "037915e7-de88-5550-9746-3e7a4472413a"


def _ids(content: bytes) -> list[str]:
    """The message id of each assistant line, in the order of its first."""
    ids: dict[str, None] = {}
    for raw in content.splitlines():
        try:
            line = json.loads(raw)
        except ValueError:
            continue
        if line.get("type") == "assistant":
            ids.setdefault(line["message"]["id"], None)
    return list(ids)


def _item(
    path: str,
    content: bytes,
    agent: str | None = None,
    launches: dict[str, int] | None = None,
) -> dict[str, Any]:
    """A transcript as a collector hands it to be labelled whole: a main
    thread's Calls in the Launch `launches` gives each by its id, else all
    in one Launch."""
    calls: list[dict[str, Any]] = [
        {"id": each, "position": n} for n, each in enumerate(_ids(content), start=1)
    ]
    if agent is not None:
        return {"agent_id": agent, "path": path, "mode": "whole", "calls": calls}
    of = launches or {}
    return {
        "agent_id": None,
        "path": path,
        "mode": "whole",
        "launches": [
            {"n": n, "started_at": f"2026-11-12T{8 + n:02d}:00:00Z"}
            for n in sorted({1, *of.values()})
        ],
        "calls": [call | {"launch": of.get(call["id"], 1)} for call in calls],
    }
