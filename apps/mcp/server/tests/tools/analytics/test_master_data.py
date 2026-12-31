"""The tool that describes the data that a view's state is written from."""

from typing import Any

import pytest

from tests.support.agent import Agent
from tests.support.fleet import Fleet

PARTS = {
    "dimensions": {"dimensions", "markers"},
    "measures": {"figures", "aggregates", "grains", "ratios"},
    "values": {"dimension", "address", "values", "total"},
    "time": {"ranges", "quota_weeks", "zone"},
    "views": {"saved_views", "quick_filters"},
}
"""Each part, and the fields of the answer that are its own."""


class TestDescribeAnalytics:
    @pytest.mark.parametrize("part", PARTS)
    def test_a_part_is_told_alone(self, agent: Agent, part: str) -> None:
        of = {"dimension": "segment_kind"} if part == "values" else {}

        data = agent.answer("describe_analytics", part=part, **of)

        assert data.pop("part") == part
        assert data.pop("as_of") is not None
        assert (data.pop("notes"), data.pop("cut")) == ([], [])
        assert data.keys() == {field for its_own in PARTS.values() for field in its_own}
        assert {field for field, told in data.items() if told} == PARTS[part]

    def test_keys_narrow_a_part_and_one_that_names_nothing_is_noted(
        self, agent: Agent
    ) -> None:
        data = agent.answer(
            "describe_analytics", part="dimensions", keys=["project", "projects"]
        )

        assert data["dimensions"] == [
            {
                "key": "project",
                "label": "Project",
                "group": "part",
                "definition": (
                    "The project a Session of Pilot's worked, or the adopted one a"
                    " thread is of"
                ),
                "focus": True,
                "closed": False,
                "base": None,
                "unit": None,
            }
        ]
        assert data["notes"] == [
            "keys=projects: no dimension or kind of marker has that key. Did you mean"
            ' "project"?'
        ]

    def test_values_are_those_in_a_view_that_hold_the_words(
        self, agent: Agent, fleet: Fleet
    ) -> None:
        box = f"c=project:{fleet.scenarios['supper']['recipe-box'].id}"

        data = agent.answer(
            "describe_analytics",
            part="values",
            dimension="segment_kind",
            state=f"t=all&{box}",
            words="sim",
        )

        assert {field: data[field] for field in PARTS["values"]} == {
            "dimension": {
                "key": "segment_kind",
                "label": "Segment kind",
                "group": "attribute",
            },
            "address": f"#dash/t=all&by=project&m=cost.sum&{box}&col=none",
            "values": [
                {
                    "token": "segment_kind:simmer",
                    "label": "Simmer",
                    "count": 2,
                    "cost": 0.2583,
                    "definition": "Running a command.",
                }
            ],
            "total": 1,
        }

    @pytest.mark.parametrize(
        ("asked", "refusal"),
        [
            (
                {"part": "values"},
                "Cannot list values because no dimension is named:"
                ' describe_analytics("values", dimension="model") lists the models, and'
                ' describe_analytics("dimensions") lists the dimensions.',
            ),
            (
                {"part": "values", "dimension": "modle"},
                'Cannot list the values of "modle" because it is no dimension. Did you'
                ' mean "model"? describe_analytics("dimensions") lists them.',
            ),
            (
                {"part": "time", "dimension": "model"},
                "Cannot describe the time because dimension narrows the values alone, as"
                ' in describe_analytics("values", dimension="model", words="opus").',
            ),
            (
                {"part": "values", "dimension": "model", "state": "t=al"},
                "Cannot read the view because its state has 1 fault.\n"
                '- t=al: "al" is no time range. Did you mean "all"? A range is today,'
                " d2, d7, qw, lqw, l2, l4, l8 or all.\n"
                "A time reads t=<range>, t=wk,<week's key>,… or t=c,<from>,<to>, as in"
                " t=qw or t=c,2026-11-01,2026-11-07.",
            ),
        ],
        ids=[
            "values of no dimension",
            "a dimension that there isn't",
            "a dimension of another part",
            "a state with a fault",
        ],
    )
    def test_a_refusal_is_in_the_dashboards_words(
        self, agent: Agent, asked: dict[str, str], refusal: str
    ) -> None:
        assert agent.error("describe_analytics", **asked) == refusal

    @pytest.mark.parametrize(
        "wrong",
        [
            {},
            {"part": "people"},
            {"part": "values", "dimension": ""},
            {"part": "values", "dimension": "model", "words": ""},
        ],
    )
    def test_a_wrong_argument_is_refused_without_a_call(
        self, alone: Agent, wrong: dict[str, Any]
    ) -> None:
        assert alone.error("describe_analytics", **wrong).startswith(
            "1 validation error for describe_analyticsArguments"
        )
