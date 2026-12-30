"""The tools on the projects as a whole."""

from typing import Any

import pytest

from tests.support.agent import Agent
from tests.support.fleet import HARBOUR, WORKSHOP, Fleet, MadeProject
from tests.support.moments import a_moment_ago, is_since
from tests.support.serving import wait_until


def _listed(
    agent: Agent, mine: list[MadeProject], **asked: Any
) -> list[dict[str, Any]]:
    """Of what `list_projects` answers, the rows of a test's own projects."""
    ids = [each.id for each in mine]
    rows = agent.answer("list_projects", **asked)["projects"]
    return [row for row in rows if row["id"] in ids]


class TestListProjects:
    def test_it_lists_every_project_but_the_archived(
        self, agent: Agent, fleet: Fleet
    ) -> None:
        draft = fleet.project(state="draft")
        jetty = fleet.project(name="The new jetty")
        lamps = fleet.project(name="Lamps on the quay", paused=True)
        buoys = fleet.project(name="Paint the buoys", state="finished")
        shed = fleet.project(name="The old boat shed", archived=True)
        mine = [draft, jetty, lamps, buoys, shed]

        assert _listed(agent, mine) == [
            {
                "id": draft.id,
                "folder": draft.folder,
                "name": None,
                "state": "draft",
                "status": None,
            },
            {
                "id": jetty.id,
                "folder": jetty.folder,
                "name": "The new jetty",
                "state": "open",
                "status": "idle",
            },
            {
                "id": lamps.id,
                "folder": lamps.folder,
                "name": "Lamps on the quay",
                "state": "open",
                "status": "paused",
            },
            {
                "id": buoys.id,
                "folder": buoys.folder,
                "name": "Paint the buoys",
                "state": "finished",
                "status": None,
            },
        ]

    def test_it_lists_the_archived_ones_alone(self, agent: Agent, fleet: Fleet) -> None:
        jetty = fleet.project(name="The new jetty")
        shed = fleet.project(name="The old boat shed", archived=True)

        assert _listed(agent, [jetty, shed], archived=True) == [
            {
                "id": shed.id,
                "folder": shed.folder,
                "name": "The old boat shed",
                "state": "open",
                "status": "idle",
            }
        ]

    def test_an_adopted_project_is_among_those(
        self, agent: Agent, fleet: Fleet
    ) -> None:
        archived = agent.answer("list_projects", archived=True)["projects"]

        # It is of the invented fleet: Pilot made it for work that was done by hand.
        [adopted] = [each for each in archived if each["state"] == "adopted"]
        assert adopted["name"] == "Bike log: the first rides"
        assert adopted["folder"].startswith("draft-")
        assert adopted["status"] is None

    def test_a_wrong_argument_is_refused(self, agent: Agent) -> None:
        refusal = agent.error("list_projects", archived="sideways")

        assert refusal.splitlines()[:3] == [
            "1 validation error for list_projectsArguments",
            "archived",
            "  Input should be a valid boolean, unable to interpret input"
            " [type=bool_parsing, input_value='sideways', input_type=str]",
        ]


class TestGetProject:
    def test_all_that_it_says_of_one(self, agent: Agent, fleet: Fleet) -> None:
        jetty = fleet.project(
            name="The new jetty",
            members=["ben", "ada"],
            autopilot=True,
            open_items=2,
            environment_id=HARBOUR,
            tasks=[
                {"id": "wood", "title": "Choose the wood", "status": "done"},
                {"id": "piles", "title": "Drive the piles", "status": "in_progress"},
                {"id": "rail", "title": "Paint the rail", "status": "pending"},
            ],
        )
        fleet.work(jetty, "Drive the piles").begun().takes(
            {"code": "P1", "label": "The first pile", "state": "done"},
            {"code": "P2", "label": "The second pile", "state": "active"},
            {"code": "P3", "label": "The third pile", "state": "active"},
            {"code": "P4", "label": "The last pile", "state": "pending"},
        )

        assert agent.answer("get_project", project=jetty.folder) == {
            "id": jetty.id,
            "folder": jetty.folder,
            "name": "The new jetty",
            "state": "open",
            "archived": False,
            "status": "running",
            "autopilot": True,
            "unattended": False,
            "members": ["ben", "ada"],
            "progress": {"done": 1, "total": 3, "in_progress": ["Drive the piles"]},
            "running_work": [
                {
                    "seq": 4,
                    "title": "Drive the piles",
                    "environment": WORKSHOP,
                    "in_progress": ["The second pile", "The third pile"],
                    "eta": None,
                }
            ],
            "stopped_work": [],
            "open_items": 2,
            "url": f"https://pilot.example.com/projects/{jetty.folder}",
        }

    def test_the_work_that_was_stopped_or_failed(
        self, agent: Agent, fleet: Fleet
    ) -> None:
        pier = fleet.project(name="Mend the pier")
        then = a_moment_ago()
        piles = fleet.work(pier, "Drive the piles").begun()
        rail = fleet.work(pier, "Paint the rail").begun()
        fleet.stop(rail)
        piles.ends("The hammer broke", "error")
        wait_until(lambda: piles.status()["state"] == "failed", "it failed")

        said = agent.answer("get_project", project=pier.id)

        titles = [each["title"] for each in said["running_work"]]
        assert not {"Drive the piles", "Paint the rail"} & {*titles}
        for each in said["stopped_work"]:
            assert is_since(each.pop("since"), then)
        assert said["stopped_work"] == [
            {
                "seq": piles.number,
                "title": "Drive the piles",
                "environment": WORKSHOP,
                "state": "failed",
                "why": {"code": "error", "error": "The hammer broke"},
            },
            {
                "seq": rail.number,
                "title": "Paint the rail",
                "environment": WORKSHOP,
                "state": "stopped",
                "why": {"code": "stopped_by_person", "by": "ada"},
            },
        ]

    def test_work_that_pilot_carries_on_by_itself_is_in_neither_list(
        self, agent: Agent, fleet: Fleet
    ) -> None:
        pier = fleet.project(name="Mend the pier")
        lamps = fleet.work(pier, "Hang the lamps").begun()
        lamps.ends("halted: P3 — the account's usage limit, no reset is named")
        bell = fleet.work(pier, "Ring the bell").begun()
        bell.is_refused_by_claude()

        for run, state in ((lamps.cut_off(), "held"), (bell.cut_off(), "failed")):
            now = agent.answer("get_work_item", project=pier.id, number=run.number)
            assert (now["state"], now["carried_on"]) == (state, True)
        said = agent.answer("get_project", project=pier.id)
        titles = [
            each["title"] for each in [*said["running_work"], *said["stopped_work"]]
        ]
        assert not {"Hang the lamps", "Ring the bell"} & {*titles}

    def test_work_that_is_held_before_its_start_is_among_what_runs(
        self, agent: Agent, fleet: Fleet
    ) -> None:
        lamps = fleet.project(name="Lamps on the quay", paused=True)
        fleet.work(lamps, "Clean the glass")

        said = agent.answer("get_project", project=lamps.id)

        assert said["status"] == "paused"
        assert [each["title"] for each in said["running_work"]] == ["Clean the glass"]
        assert said["stopped_work"] == []

    def test_a_draft_with_no_title(self, agent: Agent, fleet: Fleet) -> None:
        draft = fleet.project(state="draft", unattended=True)

        said = agent.answer("get_project", project=draft.folder)

        assert (said["name"], said["state"], said["status"]) == (None, "draft", None)
        assert (said["autopilot"], said["unattended"]) == (False, True)

    def test_whatever_names_it_is_taken(self, agent: Agent, fleet: Fleet) -> None:
        jetty = fleet.project(name="The new jetty")
        page = f"https://pilot.example.com/projects/{jetty.folder}"

        for named in (jetty.id, jetty.folder, page, f"{page}/items/1-the-new-jetty"):
            assert agent.answer("get_project", project=named)["id"] == jetty.id

    def test_what_names_none_is_refused_in_projects_words(self, agent: Agent) -> None:
        refusal = agent.error("get_project", project="the-lighthouse")

        assert refusal == "Project the-lighthouse was not found"

    @pytest.mark.parametrize("wrong", [{}, {"project": ""}])
    def test_a_wrong_argument_is_refused_without_a_call(
        self, alone: Agent, wrong: dict[str, Any]
    ) -> None:
        assert alone.error("get_project", **wrong).startswith(
            "1 validation error for get_projectArguments"
        )
