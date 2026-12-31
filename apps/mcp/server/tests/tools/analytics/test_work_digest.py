"""The tool that says what a piece of work cost and how it went, on the invented fleet, and
on work of a test's for how it stands."""

from typing import Any

import pytest

from tests.support.agent import Agent
from tests.support.fleet import Fleet, MadeProject
from tests.support.moments import seconds_between
from tests.support.serving import wait_until

WHICH_WOOD = """---
title: {title}
---

```question id=Q1
```
"""


@pytest.fixture
def spices(agent: Agent, fleet: Fleet) -> str:
    """A work item's run of two turns, more than an hour apart, by its token."""
    [run] = agent.answer(
        "find_work",
        words="Sort the spices",
        kind="psession",
        project=fleet.scenarios["tally"]["recipe-box"].id,
    )["things"]
    token: str = run["token"]
    return token


@pytest.fixture
def pier(fleet: Fleet) -> MadeProject:
    return fleet.project(name="Mend the pier")


def _now(agent: Agent, thing: str) -> dict[str, Any]:
    digest = agent.answer("analyze_work", thing=thing, sections=["now"])
    now: dict[str, Any] = digest["now"]
    return now


class TestAnalyzeWork:
    def test_work_that_is_over_is_told_whole(
        self, agent: Agent, fleet: Fleet, spices: str
    ) -> None:
        box = fleet.scenarios["tally"]["recipe-box"]

        digest = agent.answer("analyze_work", thing=spices)

        now, figures, timeline, problems = [
            digest.pop(section)
            for section in ("now", "figures", "timeline", "problems")
        ]
        assert seconds_between(now["last_call"], digest.pop("as_of")) > 0
        assert digest == {
            "thing": spices,
            "kind": "psession",
            "kind_name": "Pilot session",
            "name": "#2 Sort the spices",
            "project": {"token": f"project:{box.id}", "label": "Recipe box"},
            "cut": [],
        }
        for section in (now, figures, timeline, problems):
            address = section.pop("address")
            assert address.startswith("#dash/t=") and address.endswith(f"&f={spices}")
        assert seconds_between(now.pop("last_call"), now["ended_at"]) == 16
        assert now.pop("since") == now.pop("ended_at")
        assert now == {
            "state": "ended",
            "held": None,
            "runs": [],
            "outcome": "Turn ended",
        }
        assert figures["partial"] is False
        cost = figures["figures"][0]
        del cost["every"]
        assert cost == {
            "key": "cost.sum",
            "name": "Cost (sum)",
            "unit": "US dollars",
            "definition": (
                "A Call's tokens of each kind at the Price in force when it ran, in US"
                " dollars; an estimate's is its Turn's own reported cost. Sum over the"
                " calls: the items' figures added up."
            ),
            "value": 0.859,
            "project": {
                "baseline": {
                    "median": 0.2477,
                    "first": 0.2477,
                    "third": 0.2477,
                    "count": 1,
                    "over": "1 ended Pilot session",
                },
                "times": 3.47,
                "rank": 1,
                "of": 2,
            },
        }
        assert [(each["key"], each["value"]) for each in figures["figures"]] == [
            ("cost.sum", 0.859),
            ("calls.count", 10.0),
            ("elapsed", 4006.0),
            ("held", 0.0),
            ("waited_on_person", 0.0),
            ("active", 4006.0),
            ("miss_cost.sum", 0.4935),
            ("r:rework_share", 0.0),
            ("ctx.max", 25300.0),
            ("calls.count.pturn", 2.0),
            ("cost.mean.pturn", 0.4295),
        ]
        assert [
            (each["name"], each["active"], each["cost"], each["round"], each["outcome"])
            for each in timeline["parts"]
        ] == [
            ("Turn 1 · brief", 160.0, 0.5915, None, None),
            ("Turn 2 · continuation", 16.0, 0.2675, None, None),
        ]
        assert timeline["gap_min"] == 30
        [gap] = timeline["gaps"]
        assert seconds_between(gap.pop("start"), gap.pop("end")) == 3830
        assert gap == {
            "seconds": 3830.0,
            "cause": "unknown",
            "detail": None,
            "before": "Turn 2 · continuation",
        }
        assert problems["none"] is False
        [misses] = [each for each in problems["troubles"] if each["key"] == "misses"]
        assert (misses["count"], misses["amount"], misses["by"]) == (
            2.0,
            0.4935,
            [
                {"label": "compaction", "count": 1.0, "amount": 0.2492},
                {"label": "ttl", "count": 1.0, "amount": 0.2442},
            ],
        )

    def test_only_the_sections_asked_for_are_told(
        self, agent: Agent, spices: str
    ) -> None:
        digest = agent.answer(
            "analyze_work", thing=spices, sections=["timeline", "figures"], gap_min=64
        )

        assert (digest["now"], digest["problems"]) == (None, None)
        assert digest["figures"] is not None
        # The one gap is a little shorter than that.
        assert (digest["timeline"]["gap_min"], digest["timeline"]["gaps"]) == (64, [])

    def test_work_that_runs_names_its_runs_and_says_no_more_of_them(
        self, agent: Agent, fleet: Fleet, pier: MadeProject
    ) -> None:
        planks = fleet.work(pier, "Saw the planks").begun()
        planks.takes({"code": "P1", "label": "Oak", "state": "active"})
        winch = fleet.work(pier, "Oil the winch").begun()

        now = _now(agent, f"project:{pier.id}")

        assert now.pop("address").endswith(f"&f=project:{pier.id}")
        step_began, last_call = now.pop("since"), now.pop("last_call")
        assert seconds_between(step_began, last_call) < 60
        assert now == {
            "state": "running",
            "held": None,
            "runs": [
                {
                    "token": f"psession:{run.id}",
                    "name": f"#{number} {title}",
                    "open": f"/projects/{pier.folder}/sessions/{run.id}",
                }
                for number, title, run in (
                    (2, "Saw the planks", planks),
                    (3, "Oil the winch", winch),
                )
            ],
            "ended_at": None,
            "outcome": None,
        }
        # The tool that it points to has the rest, by what this one hands out.
        said = agent.answer("get_work_item", link=now["runs"][0]["open"])
        assert said["steps"] == [{"label": "Oak", "state": "active"}]

    def test_work_that_is_held_says_by_what(self, agent: Agent, fleet: Fleet) -> None:
        lamps = fleet.project(name="Lamps on the quay", paused=True)
        run = fleet.work(lamps, "Clean the glass")

        now = _now(agent, f"project:{lamps.id}")

        assert (now["state"], now["held"]) == ("held", "pause")
        assert [each["token"] for each in now["runs"]] == [f"psession:{run.id}"]

    def test_work_that_waits_on_a_person_says_nothing_of_the_asks(
        self, agent: Agent, fleet: Fleet, pier: MadeProject
    ) -> None:
        run = fleet.work(pier, "Ask for the wood").begun()
        # So many that the dashboard cuts some of them.
        for number in range(12):
            title = f"Which wood is number {number}" + ", oak or larch" * 120
            run.hands_in(WHICH_WOOD.format(title=title))
        run.ends()
        fleet.pilot_reads_what_is_handed_in(pier)
        whole = f"project:{pier.id}"
        wait_until(lambda: _now(agent, whole)["state"] == "waiting", "it waits")

        digest = agent.answer("analyze_work", thing=whole, sections=["now"])

        assert digest["now"].keys() == {
            "state",
            "since",
            "held",
            "runs",
            "last_call",
            "ended_at",
            "outcome",
            "address",
        }
        assert digest["cut"] == []
        [found] = agent.answer("find_work", words="wood", project=pier.id)["things"]
        said = agent.answer("get_work_item", link=found["open"])
        assert said["state"] == "waiting_on_person"
        assert len(said["documents"]) == 12
        assert seconds_between(
            digest["now"]["since"], said["documents"][0]["asks"][0]["since"]
        ) == pytest.approx(0, abs=1)

    @pytest.mark.parametrize(
        ("thing", "fault"),
        [
            (
                "erand:1",
                '- thing=erand:1: "erand" is no focus. Did you mean "errand"? A focus'
                " is project, psession, errand or leg.",
            ),
            (
                "project:the-lighthouse",
                "- thing=project:the-lighthouse: project takes an id, a UUID, not"
                ' "the-lighthouse".',
            ),
        ],
    )
    def test_a_refusal_is_in_the_dashboards_words(
        self, agent: Agent, thing: str, fault: str
    ) -> None:
        assert agent.error("analyze_work", thing=thing) == (
            f"Cannot read the work because its thing has 1 fault.\n{fault}\nA thing"
            " reads <dimension>:<key>, its part one a view opens on, as find_work hands"
            " it back, as in psession:<id>."
        )

    @pytest.mark.parametrize(
        "wrong",
        [
            {},
            {"thing": ""},
            {"thing": "project:1", "gap_min": 0},
            {"thing": "project:1", "sections": ["later"]},
        ],
    )
    def test_a_wrong_argument_is_refused_without_a_call(
        self, alone: Agent, wrong: dict[str, Any]
    ) -> None:
        assert alone.error("analyze_work", **wrong).startswith(
            "1 validation error for analyze_workArguments"
        )
