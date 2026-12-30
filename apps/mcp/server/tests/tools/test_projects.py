"""The tools on the projects as a whole."""

from typing import Any

from tests.support.agent import Agent
from tests.support.fleet import Fleet, MadeProject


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
