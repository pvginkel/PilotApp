"""The helpers the labeller's tests share."""

import json
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from pilot_collection.inventory import InventorySchema
from pilot_scenario import labeller

from pilot_collector import labeller as running
from pilot_collector.labeller import Labeller
from tests.support import settings

UNTIL = datetime(2026, 11, 12, 9, 30, tzinfo=UTC)


STAMP = "1:Qm9hdHMgb24gdGhlIGxha2U"


"""A stamp Pilot holds."""


def _stub(home: Path, *options: str, **given: Any) -> Labeller:
    """The collector's labeller on `home`: the stub, run with `options`."""
    return Labeller(
        settings(
            COLLECTOR_HOME=home, COLLECTOR_LABELLER=labeller.command(*options), **given
        )
    )


def _answering(home: Path, said: str, exits: int = 0, **given: Any) -> Labeller:
    """The collector's labeller on `home`: a command that reads its request,
    writes `said` and a line to its stderr, and exits `exits`."""
    script = (
        "import sys; sys.stdin.read()"
        f"; sys.stdout.write({said!r}); sys.stderr.write('The pot boiled over.\\n')"
        f"; sys.exit({exits})"
    )
    return Labeller(
        settings(
            COLLECTOR_HOME=home,
            COLLECTOR_LABELLER=[sys.executable, "-c", script],
            **given,
        )
    )


def _inventory(*held: dict[str, Any], **ran: list[Any]) -> InventorySchema:
    """Pilot's inventory holding `held`, and of each conversation of `ran`,
    by its session id, the Sessions of Pilot's on it."""
    return InventorySchema.model_validate(
        {
            "walk_interval_seconds": 30.0,
            "settling_seconds": 600.0,
            "transcripts": list(held),
            "conversations": [
                {"session_id": session_id, "sessions": sessions, "documents": []}
                for session_id, sessions in ran.items()
            ],
        }
    )


def _calls(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, dict[str, Any]]]:
    """Each call of the labeller from here on: its verb and its request."""
    calls: list[tuple[str, dict[str, Any]]] = []
    run = subprocess.run

    def recorded(command: list[str], **given: Any) -> Any:
        calls.append((command[-1], json.loads(given["input"])))
        return run(command, **given)

    monkeypatch.setattr(running.subprocess, "run", recorded)
    return calls
