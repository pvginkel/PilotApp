"""The tool that loads the workflow's views and ratios into the dashboard."""

from collections.abc import Iterator
from typing import Any

import pytest

from tests.support.agent import Agent
from tests.support.workflow import (
    ERRANDS,
    NOTHING,
    PER_RIDE,
    PER_SERVING,
    RIDES,
    a_file,
)


@pytest.fixture(autouse=True)
def nothing_there(request: pytest.FixtureRequest) -> Iterator[None]:
    """The dashboard has nothing of the workflow's before a test that uses it, nor
    behind one."""
    if "agent" not in request.fixturenames:
        yield
        return
    agent: Agent = request.getfixturevalue("agent")
    agent.answer("load_workflow_views", **NOTHING)
    yield
    agent.answer("load_workflow_views", **NOTHING)


def _there(agent: Agent) -> tuple[dict[str, str], dict[str, str]]:
    """The workflow's views in the dashboard, each with its address, and all its ratios,
    each with what is above its line."""
    views = agent.answer("describe_analytics", part="views")["saved_views"]
    ratios = agent.answer("describe_analytics", part="measures")["ratios"]
    return (
        {
            each["key"]: each["address"]
            for each in views
            if each["origin"] == "workflow"
        },
        {each["key"]: each["numerator"] for each in ratios},
    )


class TestLoadWorkflowViews:
    def test_after_a_load_the_dashboard_has_what_the_file_has(
        self, agent: Agent
    ) -> None:
        loaded = agent.answer("load_workflow_views", **a_file())

        assert loaded == {
            "views": {"added": 2, "changed": 0, "removed": 0},
            "ratios": {"added": 2, "changed": 0, "removed": 0},
            "notes": [],
        }
        views, ratios = _there(agent)
        assert views == {
            "errands": ("#dash/t=l8&by=project&m=cost.sum&m=r:per_serving&col=model"),
            "rides": "#dash/t=d7&by=project&p=time,day&m=cost.sum&m=r:per_ride&col=source",
        }
        assert ratios["per_serving"] == ratios["per_ride"] == "cost.sum"

    def test_the_next_load_changes_adds_and_removes(self, agent: Agent) -> None:
        agent.answer("load_workflow_views", **a_file((ERRANDS,), (PER_SERVING,)))

        loaded = agent.answer(
            "load_workflow_views",
            **a_file(
                (RIDES, ERRANDS | {"name": "What the errands cost"}),
                (PER_RIDE, PER_SERVING | {"numerator": "tokens.sum"}),
            ),
        )
        assert loaded["views"] == loaded["ratios"]
        assert loaded["views"] == {"added": 1, "changed": 1, "removed": 0}

        loaded = agent.answer("load_workflow_views", **a_file((RIDES,), (PER_RIDE,)))
        assert loaded["views"] == loaded["ratios"]
        assert loaded["views"] == {"added": 0, "changed": 0, "removed": 1}
        views, ratios = _there(agent)
        assert [*views] == ["rides"]
        assert "per_serving" not in ratios

    def test_what_a_view_names_that_is_gone_is_noted(self, agent: Agent) -> None:
        loaded = agent.answer("load_workflow_views", **a_file((ERRANDS,), ()))

        [note] = loaded["notes"]
        assert "r:per_serving" in note

    def test_a_load_with_a_fault_is_refused_whole(self, agent: Agent) -> None:
        wrong = PER_SERVING | {"numerator": "cots.sum"}

        refusal = agent.error("load_workflow_views", **a_file(ratios=(wrong, PER_RIDE)))

        assert refusal == (
            "Cannot load the views and ratios because their entries have 1 fault.\n"
            '- ratio "per_serving", m=cots.sum: "cots" is no figure. Did you mean'
            ' "cost"? describe_analytics("measures") lists the figures.\n'
            "A measure reads m=<figure>.<aggregate>[.<grain>][(<filter>;…)],"
            " m=r:<ratio> or m=r:<name>:<measure>/<measure>, as in"
            " m=cost.median.conversation or m=cost.sum(miss=1)."
        )
        views, ratios = _there(agent)
        assert views == {}
        assert "per_ride" not in ratios

    @pytest.mark.parametrize(
        "wrong",
        [
            {"views": []},
            a_file(ratios=(PER_RIDE | {"key": "per-ride"},)),
            a_file(ratios=(PER_RIDE | {"name": "Cost per\nride"},)),
            a_file(ratios=(PER_RIDE | {"note": " "},)),
            a_file(ratios=(PER_RIDE | {"colour": "red"},)),
            a_file(ratios=(PER_RIDE,) * 201),
            a_file(views=(RIDES | {"key": "a" * 61},)),
            a_file(views=(RIDES | {"name": "a" * 81},)),
            a_file(views=(RIDES | {"state": ""},)),
            a_file(views=(RIDES,) * 201),
        ],
        ids=[
            "no ratios",
            "a key with a hyphen",
            "a name on two lines",
            "a blank note",
            "a field that there isn't",
            "201 ratios",
            "a key of 61 characters",
            "a name of 81 characters",
            "an empty state",
            "201 views",
        ],
    )
    def test_a_wrong_argument_is_refused_without_a_call(
        self, alone: Agent, wrong: dict[str, Any]
    ) -> None:
        assert alone.error("load_workflow_views", **wrong).startswith(
            "1 validation error for load_workflow_viewsArguments"
        )
