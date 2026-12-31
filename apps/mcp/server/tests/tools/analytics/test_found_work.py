"""The tool that finds a piece of work, on the invented fleet."""

from typing import Any

import pytest

from tests.support.agent import Agent
from tests.support.fleet import Fleet
from tests.support.moments import seconds_between


class TestFindWork:
    def test_a_part_of_the_work_is_found_by_its_name(
        self, agent: Agent, fleet: Fleet
    ) -> None:
        box = fleet.scenarios["supper"]["recipe-box"]

        found = agent.answer("find_work", words="Halve the stew")

        [stew] = found["things"]
        assert stew.pop("token").startswith("leg:")
        assert seconds_between(stew.pop("first_call"), stew["last_call"]) == 202
        assert seconds_between(stew.pop("last_call"), found.pop("as_of")) > 0
        assert found == {
            "words": "Halve the stew",
            "things": [
                {
                    "kind": "leg",
                    "kind_name": "Leg",
                    "name": "Halve the stew",
                    "project": {"token": f"project:{box.id}", "label": "Recipe box"},
                    "state": "ended",
                    "cost": 0.6503,
                    "open": None,
                }
            ],
            "total": 1,
            "notes": [],
            "cut": [],
        }

    def test_a_kind_and_a_project_narrow_the_search(
        self, agent: Agent, fleet: Fleet
    ) -> None:
        box = fleet.scenarios["tally"]["recipe-box"]

        def found(**asked: str) -> list[tuple[str, str, str]]:
            things = agent.answer("find_work", words="recipe box", **asked)["things"]
            return [
                (each["kind"], each["name"], each["project"]["token"])
                for each in things
            ]

        everywhere = found(kind="project")
        assert len(everywhere) == len(fleet.scenarios)
        by_folder = found(kind="project", project=box.folder)
        assert by_folder == [("project", "Recipe box", f"project:{box.id}")]
        assert by_folder[0] in everywhere
        # A project is named as every other tool names one, and by its token.
        for named in (
            box.id,
            f"project:{box.id}",
            f"https://pilot.example.com/projects/{box.folder}/items/1",
        ):
            assert found(kind="project", project=named) == by_folder

    def test_a_work_item_has_its_page_which_the_tool_on_it_takes(
        self, agent: Agent, fleet: Fleet
    ) -> None:
        box = fleet.scenarios["tally"]["recipe-box"]

        [run] = agent.answer(
            "find_work", words="Sort the spices", kind="psession", project=box.id
        )["things"]

        its_id = run["token"].removeprefix("psession:")
        assert run["open"] == f"/projects/{box.folder}/sessions/{its_id}"
        said = agent.answer("get_work_item", link=run["open"])
        assert (said["title"], said["state"]) == ("Sort the spices", "done")

    def test_words_that_nothing_has_are_noted(self, agent: Agent) -> None:
        found = agent.answer("find_work", words="the lighthouse's lamp")

        assert (found["things"], found["total"]) == ([], 0)
        assert found["notes"]

    @pytest.mark.parametrize(
        ("asked", "refusal"),
        [
            (
                {"words": " "},
                "Cannot find work because no words are given: a name, a card or a"
                ' number, as in find_work("Scale the recipes").',
            ),
            (
                {"words": "stew", "kind": "erand"},
                'Cannot find work of the kind "erand" because no thing is of that kind.'
                ' Did you mean "errand"? The kinds are "project", "psession", "errand"'
                ' and "leg"; describe_analytics("dimensions") defines each, its focus'
                " true.",
            ),
            (
                {"words": "stew", "project": "the-lighthouse"},
                "Project the-lighthouse was not found",
            ),
        ],
        ids=["blank words", "a kind that there isn't", "a project that there isn't"],
    )
    def test_a_refusal_is_in_the_dashboards_words(
        self, agent: Agent, asked: dict[str, str], refusal: str
    ) -> None:
        assert agent.error("find_work", **asked) == refusal

    @pytest.mark.parametrize(
        "wrong",
        [
            {},
            {"words": ""},
            {"words": "stew", "kind": ""},
            {"words": "stew", "project": ""},
        ],
    )
    def test_a_wrong_argument_is_refused_without_a_call(
        self, alone: Agent, wrong: dict[str, Any]
    ) -> None:
        assert alone.error("find_work", **wrong).startswith(
            "1 validation error for find_workArguments"
        )
