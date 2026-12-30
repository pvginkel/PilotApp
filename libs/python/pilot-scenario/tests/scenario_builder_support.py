"""The helpers the scenario builder's tests share."""

from datetime import UTC, datetime, timedelta
from typing import Any

from pilot_scenario import SCENARIO, Builder, Scenario
from pilot_scenario.script import Call, Compaction, Launch, Prompt, Session

UNTIL = datetime(2026, 11, 12, 9, 30, tzinfo=UTC)


LENGTH = 972


"""The scenario's last moment: Ada's last Call."""


def _at(moment: int) -> str:
    """The time of a moment of the scenario built until `UNTIL`."""
    return (UNTIL - timedelta(seconds=LENGTH - moment)).isoformat()


def _built() -> dict[str, dict[str, Any]]:
    """The scenario's publications, by the thread's name."""
    halving, counting, gears = Builder(SCENARIO, UNTIL).publications()
    return {"halving": halving, "counting": counting, "gears": gears}


def _calls(publication: dict[str, Any], fact: str) -> list[Any]:
    return [call.get(fact) for call in publication["calls"]]


def _one(*steps: Call | Compaction) -> Scenario:
    """A scenario of one session a person typed one prompt in, the steps
    following it."""
    prompt = Prompt(at=0, source="typed", characters=20, steps=steps)
    return Scenario(
        name="one",
        people=("ada",),
        projects=(),
        kinds=(),
        units=(),
        sessions=(
            Session(
                name="one",
                directory="/tmp/rides",
                person="ada",
                launches=(
                    Launch(versions=(("claude-code", "2.1.317"),), prompts=(prompt,)),
                ),
            ),
        ),
    )
