"""The tool that says how a work item stands now, in each state that one can be in."""

from datetime import timedelta, timezone
from typing import Any

import pytest

from tests.support.agent import Agent
from tests.support.fleet import WORKSHOP, Fleet, MadeProject, Run
from tests.support.moments import a_moment_ago, is_since
from tests.support.serving import wait_until

SITE = "https://pilot.example.com"

WHICH_WOOD = """---
title: Which wood?
for: ada
---

## Which wood?

```decision id=D1
options:
  - Oak
  - Larch
recommend: Oak
```

## Who has the saw?

```question id=Q1
```
"""

THE_KEYS = """---
title: The keys to the shed
---

```action id=A1
```
"""


@pytest.fixture
def pier(fleet: Fleet) -> MadeProject:
    return fleet.project(name="Mend the pier")


def _now(agent: Agent, project: MadeProject, run: Run) -> dict[str, Any]:
    return agent.answer("get_work_item", project=project.id, number=run.number)


def _comes_to(
    agent: Agent, project: MadeProject, run: Run, state: str
) -> dict[str, Any]:
    """What the tool says of a work item once it is in a state."""
    wait_until(lambda: _now(agent, project, run)["state"] == state, state)
    return _now(agent, project, run)


def _step(number: int, state: str, **more: Any) -> dict[str, Any]:
    named = {"code": f"P{number}", "label": f"P{number} · Plank {number}"}
    return named | {"state": state} | more


class TestGetWorkItem:
    def test_one_that_runs(self, agent: Agent, fleet: Fleet, pier: MadeProject) -> None:
        then = a_moment_ago()
        run = fleet.work(pier, "Saw the planks").begun()
        run.takes(
            _step(1, "done"),
            _step(2, "active", why="A knot in the wood"),
            _step(3, "pending"),
        )

        said = _now(agent, pier, run)

        assert is_since(said.pop("since"), then)
        assert said == {
            "seq": 2,
            "title": "Saw the planks",
            "project": {"id": pier.id, "name": "Mend the pier"},
            "environment": WORKSHOP,
            "state": "running",
            "steps": [
                {"label": "P1 · Plank 1", "state": "done"},
                {
                    "label": "P2 · Plank 2",
                    "state": "active",
                    "why": "A knot in the wood",
                },
                {"label": "P3 · Plank 3", "state": "pending"},
            ],
            "documents": [],
            "url": f"{SITE}/projects/{pier.folder}/items/2-saw-the-planks",
        }

    def test_one_that_waits_for_its_turn(
        self, agent: Agent, fleet: Fleet, pier: MadeProject
    ) -> None:
        # As many as may run at once in one project.
        for title in ("Saw the planks", "Drive the piles", "Oil the winch"):
            fleet.work(pier, title)
        then = a_moment_ago()

        said = _now(agent, pier, fleet.work(pier, "Paint the rail"))

        assert is_since(said["since"], then)
        assert (said["state"], said["why"]) == (
            "queued",
            {"code": "slot", "running": 3},
        )

    def test_one_that_is_held(self, agent: Agent, fleet: Fleet) -> None:
        then = a_moment_ago()
        lamps = fleet.project(name="Lamps on the quay", paused=True)

        said = _now(agent, lamps, fleet.work(lamps, "Clean the glass"))

        assert is_since(said.pop("since"), then)
        assert said == {
            "seq": 2,
            "title": "Clean the glass",
            "project": {"id": lamps.id, "name": "Lamps on the quay"},
            "environment": WORKSHOP,
            "state": "held",
            "why": {"code": "paused"},
            "steps": [],
            "documents": [],
            "url": f"{SITE}/projects/{lamps.folder}/items/2-clean-the-glass",
        }

    def test_one_that_is_held_until_a_time_and_that_pilot_carries_on(
        self, agent: Agent, fleet: Fleet, pier: MadeProject
    ) -> None:
        run = fleet.work(pier, "Hang the lamps").begun()
        then = a_moment_ago()
        reset = then + timedelta(hours=2)
        there = reset.astimezone(timezone(timedelta(hours=1))).isoformat()
        run.ends(f"halted: P3 — the account's usage limit, resets {there}: It is hit")

        said = _comes_to(agent, pier, run, "held")

        assert is_since(said["since"], then)
        assert said["why"] == {"code": "usage_limit"}
        assert said["until"] == {
            "at": reset.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "kind": "reset",
        }
        assert said["carried_on"] is True

    def test_one_that_waits_on_a_person(
        self, agent: Agent, fleet: Fleet, pier: MadeProject
    ) -> None:
        run = fleet.work(pier, "Survey the bank").begun()
        run.hands_in(WHICH_WOOD)
        run.hands_in(THE_KEYS)
        then = a_moment_ago()
        run.ends()
        _comes_to(agent, pier, run, "done")
        fleet.pilot_reads_what_is_handed_in(pier)

        said = _comes_to(agent, pier, run, "waiting_on_person")

        assert is_since(said["since"], then)
        assert "why" not in said
        wood, keys = said["documents"]
        asks = [*wood["asks"], *keys["asks"]]
        for each in asks:
            assert is_since(each.pop("since"), then)
        assert wood["url"].startswith(f"{SITE}/projects/{pier.folder}/inbox/3-")
        assert wood == {
            "title": "Which wood?",
            "url": wood["url"],
            "person": "ada",
            "asks": [
                {
                    "kind": "decision",
                    "title": "Which wood?",
                    "url": f"{wood['url']}/blocks/D1-which-wood",
                    "holder": "person",
                    "person": "ada",
                },
                {
                    "kind": "question",
                    "title": "Who has the saw?",
                    "url": f"{wood['url']}/blocks/Q1-who-has-the-saw",
                    "holder": "person",
                    "person": "ada",
                },
            ],
        }
        assert keys == {
            "title": "The keys to the shed",
            "url": keys["url"],
            "asks": [
                {
                    "kind": "action",
                    "title": "The keys to the shed",
                    "url": f"{keys['url']}/blocks/A1-the-keys-to-the-shed",
                    "holder": "member",
                }
            ],
        }
        # The link of a document is what reads it.
        read = agent.answer("read_file", path=wood["url"])
        assert "2: title: Which wood?\n" in read["content"]

    def test_one_that_is_done_while_pilot_has_what_it_handed_in(
        self, agent: Agent, fleet: Fleet, pier: MadeProject
    ) -> None:
        run = fleet.work(pier, "Survey the bank").begun()
        run.hands_in(THE_KEYS)
        then = a_moment_ago()
        run.ends()

        said = _comes_to(agent, pier, run, "done")

        assert is_since(said["since"], then)
        assert said["why"] == {"code": "turn_ended"}
        [keys] = said["documents"]
        assert keys["with_pilot"] is True
        assert [(ask["title"], ask["holder"]) for ask in keys["asks"]] == [
            ("The keys to the shed", "pilot")
        ]
        assert not keys["asks"][0].keys() & {"person", "since"}

    def test_one_that_a_person_stopped(
        self, agent: Agent, fleet: Fleet, pier: MadeProject
    ) -> None:
        run = fleet.work(pier, "Paint the rail").begun()
        then = a_moment_ago()
        fleet.stop(run)

        said = _now(agent, pier, run)

        assert is_since(said["since"], then)
        assert (said["state"], said["why"]) == (
            "stopped",
            {"code": "stopped_by_person", "by": "ada"},
        )
        assert "carried_on" not in said

    def test_one_whose_environment_stopped(
        self, agent: Agent, fleet: Fleet, pier: MadeProject
    ) -> None:
        run = fleet.work(pier, "Oil the winch").begun()
        then = a_moment_ago()
        fleet.fake("set-status", env_id=run.environment, status="stopped")

        said = _comes_to(agent, pier, run, "stopped")

        assert is_since(said["since"], then)
        assert said["why"] == {"code": "environment_stopped"}

    def test_one_that_failed(
        self, agent: Agent, fleet: Fleet, pier: MadeProject
    ) -> None:
        run = fleet.work(pier, "Drive the piles").begun()
        then = a_moment_ago()
        run.ends("The hammer broke", "error")

        said = _comes_to(agent, pier, run, "failed")

        assert is_since(said["since"], then)
        assert said["why"] == {"code": "error", "error": "The hammer broke"}

    def test_the_time_left_is_said_as_its_badge_says_it(
        self, agent: Agent, fleet: Fleet, pier: MadeProject
    ) -> None:
        run = fleet.work(pier, "Saw the planks").begun()
        # Five steps of a kind are what the next ones are measured by: 25 minutes each,
        # and no time at all.
        for first, kind, seconds in ((1, "plane", 1500), (6, "nail", 0)):
            five = range(first, first + 5)
            run.takes(*[_step(each, "pending", kind=kind) for each in five])
            run.takes(
                *[_step(each, "done", kind=kind, duration=seconds) for each in five]
            )

        def said_of(*steps: dict[str, Any]) -> Any:
            run.takes(*[step | {"state": "pending"} for step in steps])
            run.takes(*steps)
            [listed] = agent.answer("get_project", project=pier.id)["running_work"]
            eta = _now(agent, pier, run).get("eta")
            assert listed["eta"] == eta
            return eta

        in_trouble = "Its run marks this step as in trouble: it may be stuck."
        long = "It runs longer than such work usually takes: it may be stuck."
        planes = [_step(each, "pending", kind="plane") for each in range(12, 16)]
        assert said_of(_step(11, "active", kind="plane")) == {
            "line": "25 min left",
            "kind": "plane",
        }
        assert said_of(_step(21, "active", kind="plane"), *planes[:2]) == {
            "line": "1 h left",
            "kind": "plane",
        }
        assert said_of(_step(31, "active", kind="plane"), *planes) == {
            "line": "2 h left",
            "kind": "plane",
        }
        assert said_of(_step(41, "active", kind="plane", marked=True)) == {
            "line": f"25 min left. {in_trouble}",
            "kind": "plane",
        }
        assert said_of(_step(51, "active", kind="nail")) == {
            "line": long,
            "kind": "nail",
        }
        assert said_of(_step(61, "active", kind="nail", marked=True)) == {
            "line": in_trouble,
            "kind": "nail",
        }
        assert said_of(_step(71, "active", kind="varnish")) is None


class TestWhatNamesOne:
    def test_what_another_tool_hands_out(
        self, agent: Agent, fleet: Fleet, pier: MadeProject
    ) -> None:
        run = fleet.work(pier, "Saw the planks")
        [running] = agent.answer("get_project", project=pier.id)["running_work"]
        [listed] = agent.answer("list_items", project=pier.id, kind="work")["items"]
        said = agent.answer("get_work_item", project=pier.id, number=running["seq"])

        [found] = agent.answer("find_work", words="planks", project=pier.id)["things"]
        now = agent.answer("analyze_work", thing=found["token"], sections=["now"])[
            "now"
        ]
        [going] = now["runs"]
        page = found["open"]
        assert page == going["open"] == f"/projects/{pier.folder}/sessions/{run.id}"
        for named in (
            {"project": pier.folder, "number": listed["seq"]},
            {"project": said["project"]["id"], "number": said["seq"]},
            {"project": said["url"], "number": said["seq"]},
            {"link": said["url"]},
            {"link": said["url"].removeprefix(SITE)},
            {"link": page},
            {"link": f"{SITE}{page}"},
        ):
            again = agent.answer("get_work_item", **named)
            assert (again["title"], again["url"]) == ("Saw the planks", said["url"])

    @pytest.mark.parametrize(
        ("named", "refusal"),
        [
            ({}, "Give a link alone, or a project and a number"),
            ({"project": "{id}"}, "Give a link alone, or a project and a number"),
            (
                {"link": "{link}/items/1", "number": 1},
                "Give a link alone, or a project and a number",
            ),
            (
                {"link": "https://elsewhere.example.com/projects/a/items/1"},
                "'https://elsewhere.example.com/projects/a/items/1' is no link of"
                " Pilot's: those start with https://pilot.example.com/projects/",
            ),
            (
                {"link": "{link}"},
                "Cannot read '{link}' as a work item because it names the project"
                " `{folder}`, 'Mend the pier'",
            ),
            (
                {"project": "{id}", "number": 1},
                "Cannot read item 1 of `{folder}` as a work item because it names item"
                " 1 of `{folder}`, 'Mend the pier', whose kind is `opening`",
            ),
            ({"project": "{id}", "number": 9}, "Item 9 of `{folder}` was not found"),
        ],
    )
    def test_what_names_none_is_refused_in_projects_words(
        self, agent: Agent, pier: MadeProject, named: dict[str, Any], refusal: str
    ) -> None:
        its = {
            "id": pier.id,
            "folder": pier.folder,
            "link": f"{SITE}/projects/{pier.folder}",
        }
        asked = {
            name: value.format(**its) if isinstance(value, str) else value
            for name, value in named.items()
        }

        assert agent.error("get_work_item", **asked) == refusal.format(**its)

    @pytest.mark.parametrize(
        "wrong",
        [{"link": ""}, {"project": "", "number": 1}, {"project": "a", "number": 0}],
    )
    def test_a_wrong_argument_is_refused_without_a_call(
        self, alone: Agent, wrong: dict[str, Any]
    ) -> None:
        assert alone.error("get_work_item", **wrong).startswith(
            "1 validation error for get_work_itemArguments"
        )
