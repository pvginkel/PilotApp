"""The tool that says what a view of the dashboard shows, on the invented fleet."""

from typing import Any

import pytest

from tests.support.agent import Agent
from tests.support.fleet import Fleet
from tests.support.moments import seconds_between


@pytest.fixture
def of_the_box(fleet: Fleet) -> str:
    """The part of a view's state that keeps one project of the invented fleet."""
    return f"c=project:{fleet.scenarios['tally']['recipe-box'].id}"


class TestQueryAnalytics:
    def test_a_view_is_told_whole(self, agent: Agent, of_the_box: str) -> None:
        view = agent.answer("query_analytics", state=f"t=all&by=psession&{of_the_box}")

        assert view.pop("as_of") is not None
        work, chat = view.pop("rows")
        token = work.pop("token")
        assert token.startswith("psession:")
        assert seconds_between(work.pop("at"), chat["at"]) > 0
        assert work.pop("open").endswith(f"/sessions/{token.partition(':')[2]}")
        assert work == {
            "label": "#2 Sort the spices",
            "rank": 1,
            "focus": False,
            "marked": False,
            "values": [0.859],
            "times": [1.55],
            "drill": (
                f"#dash/t=all&by=pturn&m=cost.sum&dr={token}@psession&{of_the_box}"
                "&col=none"
            ),
            "conversation": None,
            "starts_at": None,
            "ends_at": None,
        }
        assert (chat["rank"], chat["values"]) == (2, [0.2477])
        assert view == {
            "address": f"#dash/t=all&by=psession&m=cost.sum&{of_the_box}&col=none",
            "shown": "Cost (sum) by Pilot session, in rows, all time",
            "presentation": "rows",
            "scope": [
                "Keeps the rows where Project is"
                f' "{of_the_box.removeprefix("c=project:")}"'
            ],
            "window": None,
            "by": {"key": "psession", "label": "Pilot session", "group": "part"},
            "order": "By Cost (sum), the largest first",
            "measures": [
                {
                    "key": "cost.sum",
                    "name": "Cost (sum)",
                    "unit": "US dollars",
                    "definition": (
                        "A Call's tokens of each kind at the Price in force when it ran,"
                        " in US dollars; an estimate's is its Turn's own reported cost."
                        " Sum over the calls: the items' figures added up."
                    ),
                    "total": 1.107,
                    "baseline": {
                        "median": 0.5533,
                        "first": 0.4005,
                        "third": 0.7062,
                        "count": 2,
                        "over": "2 ended Pilot sessions",
                    },
                    "refused": None,
                    "stand_in": None,
                    "band": None,
                }
            ],
            "total_rows": 2,
            "color": None,
            "markers": None,
            "notes": [
                "m=cost.sum: its median is over 2 ended Pilot sessions, fewer than 5"
                " peers."
            ],
            "cut": [],
        }

    def test_a_thing_asked_for_is_told_whatever_its_rank(
        self, agent: Agent, of_the_box: str
    ) -> None:
        state = f"t=all&by=psession&{of_the_box}"
        [_, last] = agent.answer("query_analytics", state=state)["rows"]

        def told(**asked: Any) -> list[dict[str, Any]]:
            view = agent.answer("query_analytics", state=state, **asked)
            assert view["total_rows"] == 2
            rows: list[dict[str, Any]] = view["rows"]
            return rows

        assert told(rows=0) == []
        assert told(rows=0, things=[last["token"]]) == [last]

    def test_a_call_names_its_conversation_and_opens_the_reader(
        self, agent: Agent, of_the_box: str
    ) -> None:
        state = f"t=all&by=call&{of_the_box}"

        [row] = agent.answer("query_analytics", state=state, rows=1)["rows"]

        conversation = row["conversation"]["token"].removeprefix("conversation:")
        call = row["token"].removeprefix("call:")
        assert row["conversation"]["label"] == "Sort the spices"
        assert row["drill"].endswith(
            f"&d=items&sel={call}&it=conversation,{conversation}&call={call}"
        )

    @pytest.mark.parametrize(
        ("state", "presentation"),
        [
            ("by=psession&p=lanes", "lanes"),
            ("by=leg&p=order", "order"),
            ("p=time,day", "time"),
            ("by=project&p=table", "table"),
        ],
    )
    def test_a_view_is_told_however_it_is_drawn(
        self, agent: Agent, state: str, presentation: str
    ) -> None:
        view = agent.answer("query_analytics", state=f"t=all&{state}")

        assert view["presentation"] == presentation
        assert view["rows"]

    def test_a_state_with_faults_is_refused_with_all_of_them(
        self, agent: Agent
    ) -> None:
        refusal = agent.error("query_analytics", state="t=all&by=phases&m=cost.medain")

        assert refusal == (
            "Cannot read the view because its state has 2 faults.\n"
            '- by=phases: "phases" is no dimension. By takes a part or an attribute;'
            ' describe_analytics("dimensions") lists them.\n'
            '- m=cost.medain: "medain" is no aggregate. Did you mean "median" or'
            ' "mean"? cost takes sum, median, mean, max and p90, and calls.count counts'
            " its fact's items.\n"
            "A By reads by=<dimension>, as in by=project.\n"
            "A measure reads m=<figure>.<aggregate>[.<grain>][(<filter>;…)],"
            " m=r:<ratio> or m=r:<name>:<measure>/<measure>, as in"
            " m=cost.median.conversation or m=cost.sum(miss=1)."
        )

    @pytest.mark.parametrize(
        "wrong",
        [
            {},
            {"state": ""},
            {"state": "t=all", "rows": -1},
            {"state": "t=all", "things": "x"},
        ],
    )
    def test_a_wrong_argument_is_refused_without_a_call(
        self, alone: Agent, wrong: dict[str, Any]
    ) -> None:
        assert alone.error("query_analytics", **wrong).startswith(
            "1 validation error for query_analyticsArguments"
        )
