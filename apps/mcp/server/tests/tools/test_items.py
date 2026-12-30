"""The tool that lists a project's items."""

from typing import Any

import pytest

from tests.support.agent import Agent
from tests.support.fleet import HARBOUR, Fleet, MadeProject

WHICH_LAMP = """---
title: Which lamp?
for: ben
urgent: true
---

```decision id=D1
options:
  - Brass
  - Tin
```
"""


@pytest.fixture
def quay(fleet: Fleet) -> MadeProject:
    """A project with an opening, two notices, a decision and a work item."""
    quay = fleet.project(
        name="Lamps on the quay",
        members=["ada", "ben"],
        open_items=2,
        environment_id=HARBOUR,
    )
    fleet.make(
        f"projects/{quay.id}/items", kind="decision", title="Lamp", text=WHICH_LAMP
    )
    fleet.work(quay, "Clean the glass")
    return quay


def _numbers(answer: dict[str, Any]) -> list[int]:
    return [item["seq"] for item in answer["items"]]


class TestListItems:
    def test_an_item_has_what_there_is_to_say_of_it(
        self, agent: Agent, fleet: Fleet, quay: MadeProject
    ) -> None:
        created = [f"{item['created_at'][:19]}Z" for item in fleet.timeline(quay)]

        assert agent.answer("list_items", project=quay.folder) == {
            "items": [
                {
                    "seq": 1,
                    "kind": "opening",
                    "title": "Lamps on the quay",
                    "path": f"{quay.folder}/items/1-lamps-on-the-quay.md",
                    "created_at": created[0],
                },
                {
                    "seq": 2,
                    "kind": "notice",
                    "title": "Notice 1",
                    "path": f"{quay.folder}/items/2-notice-1.md",
                    "created_at": created[1],
                },
                {
                    "seq": 3,
                    "kind": "notice",
                    "title": "Notice 2",
                    "path": f"{quay.folder}/items/3-notice-2.md",
                    "created_at": created[2],
                },
                {
                    "seq": 4,
                    "kind": "decision",
                    "title": "Which lamp?",
                    "path": f"{quay.folder}/items/4-lamp.md",
                    "created_at": created[3],
                    "for": "ben",
                    "urgent": True,
                },
                {
                    "seq": 5,
                    "kind": "work",
                    "title": "Clean the glass",
                    "created_at": created[4],
                },
            ],
            "totalCount": 5,
            "limitHit": False,
        }

    def test_the_done_ones_are_there_only_where_they_are_asked_for(
        self, agent: Agent, fleet: Fleet, quay: MadeProject
    ) -> None:
        notice = fleet.timeline(quay)[1]["id"]
        fleet.read(notice)

        assert _numbers(agent.answer("list_items", project=quay.id)) == [1, 3, 4, 5]
        every = agent.answer("list_items", project=quay.id, open=False)
        assert [(each["seq"], each.get("done_cause")) for each in every["items"]] == [
            (1, None),
            (2, "marked"),
            (3, None),
            (4, None),
            (5, None),
        ]

    def test_those_of_one_kind(self, agent: Agent, quay: MadeProject) -> None:
        notices = agent.answer("list_items", project=quay.id, kind="notice")

        assert (_numbers(notices), notices["totalCount"]) == ([2, 3], 2)

    def test_a_page_of_them(self, agent: Agent, quay: MadeProject) -> None:
        first = agent.answer("list_items", project=quay.id, limit=2)
        last = agent.answer("list_items", project=quay.id, offset=2, limit=3)

        assert (_numbers(first), first["totalCount"], first["limitHit"]) == (
            [1, 2],
            5,
            True,
        )
        assert (_numbers(last), last["totalCount"], last["limitHit"]) == (
            [3, 4, 5],
            5,
            False,
        )

    def test_a_project_that_there_is_not_is_refused_in_projects_words(
        self, agent: Agent
    ) -> None:
        refusal = agent.error("list_items", project="the-lighthouse")

        assert refusal == "Project the-lighthouse was not found"

    @pytest.mark.parametrize(
        "wrong",
        [
            {"project": ""},
            {"project": "a", "kind": "memo"},
            {"project": "a", "limit": 0},
            {"project": "a", "offset": -1},
        ],
    )
    def test_a_wrong_argument_is_refused_without_a_call(
        self, alone: Agent, wrong: dict[str, Any]
    ) -> None:
        assert alone.error("list_items", **wrong).startswith(
            "1 validation error for list_itemsArguments"
        )
