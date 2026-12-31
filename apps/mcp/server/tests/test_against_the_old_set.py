"""That an agent meets what it meets in the set of today, which Projects' own process
serves: the same question to both, as one service and from one environment. It goes with
that set. So whatever it holds is held by a test of this app's own too, and nothing else
uses it."""

import json
import re
import uuid
from collections.abc import Iterator
from dataclasses import replace
from datetime import timedelta
from typing import Any

import httpx
import pytest
from mcp.types import CallToolResult, Tool

from tests.support import processes
from tests.support.agent import Agent
from tests.support.fleet import HARBOUR, Fleet, MadeProject
from tests.support.moments import a_moment_ago
from tests.support.pair import SECRET, SERVICE, Pair
from tests.support.processes import PROJECTS, Server
from tests.support.talks import STOCK, Talk, a_talk

ONLY_IN_THE_NEW = {"get_work_item"}


@pytest.fixture(scope="module")
def old(pair: Pair) -> Iterator[Agent]:
    """The same agent at the old set."""

    def server(port: int) -> Server:
        return Server(
            ["uv", "run", "python", "-m", "pilot_mcp"],
            {
                "PILOT_MCP_HOST": "127.0.0.1",
                "PILOT_MCP_PORT": str(port),
                "PILOT_MCP_API_URL": pair.projects.url,
                "PILOT_MCP_CORE_URL": pair.core.url,
                "PILOT_MCP_PROJECTS_TOKEN": Agent.token,
                "PILOT_MCP_SERVICE_CLIENT_ID": SERVICE,
                "PILOT_MCP_SERVICE_CLIENT_SECRET": SECRET,
            },
        )

    with processes.running(PROJECTS, server, says="Uvicorn running on ") as url:
        yield Agent(url, path="/mcp/projects")


def _said(result: CallToolResult) -> dict[str, Any]:
    """All of a tool's answer, but for the version of pydantic, of which each app has its
    own: the address that it gives for a wrong argument has it."""
    said = result.model_dump(mode="json")
    for block in said["content"]:
        block["text"] = re.sub(r"(?<=pydantic\.dev/)[\d.]+", "…", block["text"])
    return said


def test_the_door_refuses_in_the_same_words(agent: Agent, old: Agent) -> None:
    refusals = [
        httpx.post(f"{each.url}{each.path}", json={}, headers={"Authorization": "none"})
        for each in (agent, old)
    ]

    [new_one, old_one] = [
        (each.status_code, each.headers["WWW-Authenticate"], each.content)
        for each in refusals
    ]
    assert new_one == old_one


def test_the_set_opens_in_the_same_way(agent: Agent, old: Agent) -> None:
    assert agent.opening() == old.opening()


def _without_stopped_work(tool: Tool) -> dict[str, Any]:
    """The words of `get_project`, but for what they say of work that was stopped."""
    said = tool.model_dump()
    answer = said["outputSchema"]
    for only_there in ("StoppedWork", "Why"):
        del answer["$defs"][only_there]
    del answer["properties"]["stopped_work"]
    answer["required"].remove("stopped_work")
    before, more, behind = _on_one_line(said["description"]).partition(
        " its work items that were stopped or failed, each with its number, title and"
        " environment, since when and why,"
    )
    assert more
    return said | {"description": before + behind}


def _on_one_line(text: str) -> str:
    return " ".join(text.split())


def test_the_words_of_a_tool_are_the_same(agent: Agent, old: Agent) -> None:
    olds = {tool.name: tool for tool in old.tools()}
    news = {tool.name: tool for tool in agent.tools()}

    assert news.keys() - olds.keys() == ONLY_IN_THE_NEW
    head, old_head = news.pop("get_project"), olds["get_project"].model_dump()
    assert _without_stopped_work(head) == old_head | {
        "description": _on_one_line(old_head["description"])
    }
    for name in news.keys() - ONLY_IN_THE_NEW:
        assert news[name] == olds[name]


@pytest.mark.parametrize(
    "asked", [{}, {"archived": True}, {"archived": "sideways"}, {"archived": None}]
)
def test_the_projects_are_listed_the_same(
    agent: Agent, old: Agent, fleet: Fleet, asked: dict[str, Any]
) -> None:
    fleet.project(state="draft")
    fleet.project(name="Lamps on the quay", paused=True)
    fleet.project(name="The old boat shed", archived=True)

    new_one, old_one = [each.call("list_projects", **asked) for each in (agent, old)]

    assert _said(new_one) == _said(old_one)


@pytest.fixture(scope="module")
def pier(fleet: Fleet) -> MadeProject:
    """A project with all that there is to say of one: a plan, items of several kinds, one
    of them done, and work in every state that one of today's lists has it in."""
    pier = fleet.project(
        name="Mend the pier",
        members=["ben", "ada"],
        unattended=True,
        open_items=2,
        environment_id=HARBOUR,
        tasks=[
            {"id": "wood", "title": "Choose the wood", "status": "done"},
            {"id": "piles", "title": "Drive the piles", "status": "in_progress"},
        ],
    )
    fleet.make(
        f"projects/{pier.id}/items",
        kind="action",
        title="The keys",
        text="---\ntitle: The keys\nfor: ben\nurgent: true\n---\n\n"
        "```action id=A1\n```\n",
    )
    fleet.read(fleet.timeline(pier)[1]["id"])

    lamps = fleet.work(pier, "Hang the lamps").begun()
    reset = (a_moment_ago() + timedelta(hours=2)).isoformat()
    lamps.ends(f"halted: P3 — the account's usage limit, resets {reset}: It is hit")
    lamps.cut_off()
    fleet.stop(fleet.work(pier, "Paint the rail").begun())

    planks = fleet.work(pier, "Saw the planks").begun()
    five = [
        {"code": f"S{number}", "label": f"Plank {number}", "kind": "beam"}
        for number in range(5)
    ]
    planks.takes(*five)
    planks.takes(*[step | {"state": "done", "duration": 6000} for step in five])
    after = [
        {"code": f"T{number}", "label": f"Beam {number}", "kind": "beam"}
        for number in range(2)
    ]
    planks.takes(*after)
    planks.takes(after[0] | {"state": "active", "marked": True}, after[1])
    # Three of a project's run at once, so the last one waits for its turn.
    for title in ("Drive the piles", "Oil the winch", "Sweep the deck"):
        fleet.work(pier, title)
    return pier


@pytest.mark.parametrize(
    "named", ["{id}", "{folder}", "{link}", "{link}/plan/wood", "the-lighthouse", ""]
)
def test_the_head_of_a_project_is_the_same_but_for_its_stopped_work(
    agent: Agent, old: Agent, pier: MadeProject, named: str
) -> None:
    link = f"https://pilot.example.com/projects/{pier.folder}"
    project = named.format(**pier._asdict(), link=link)

    new_one, old_one = [
        _said(each.call("get_project", project=project)) for each in (agent, old)
    ]

    if not new_one["isError"]:
        [text] = new_one["content"]
        head = new_one["structuredContent"]
        assert json.loads(text["text"]) == head
        assert [each["title"] for each in head.pop("stopped_work")] == [
            "Paint the rail"
        ]
        assert [each["title"] for each in head["running_work"]] == [
            "Saw the planks",
            "Drive the piles",
            "Oil the winch",
            "Sweep the deck",
        ]
        text["text"] = json.dumps(head, indent=2, ensure_ascii=False)
    assert new_one == old_one


@pytest.mark.parametrize(
    "asked",
    [
        {},
        {"open": False},
        {"open": False, "kind": "work"},
        {"kind": "memo"},
        {"offset": 1, "limit": 2},
        {"limit": 5000},
        {"limit": 0},
        {"project": "the-lighthouse"},
    ],
)
def test_the_items_of_a_project_are_listed_the_same(
    agent: Agent, old: Agent, pier: MadeProject, asked: dict[str, Any]
) -> None:
    new_one, old_one = [
        each.call("list_items", **{"project": pier.id} | asked) for each in (agent, old)
    ]

    assert _said(new_one) == _said(old_one)


@pytest.fixture(scope="module")
def folder(fleet: Fleet) -> str:
    """A folder of files: a long one, one of a single line, an empty one and a picture."""
    many = "".join(f"line {number}\n" for number in range(1, 2502))
    return fleet.folder_of(
        {
            "log.txt": many.encode(),
            "one-line.txt": b"a" * 140_000,
            "nothing.txt": b"",
            "badge.png": b"\x89PNG\r\n\x1a\n",
        }
    )


@pytest.mark.parametrize(
    ("tool", "asked"),
    [
        ("list_files", {"path": "{folder}"}),
        ("list_files", {"path": "{folder}/", "offset": 1, "limit": 2}),
        ("list_files", {"limit": 5000}),
        ("list_files", {"path": "{folder}/log.txt"}),
        ("list_files", {"path": "the-lighthouse"}),
        ("list_files", {"path": "/work"}),
        ("list_files", {"offset": -1}),
        ("find_files", {"path_pattern": "{folder}/*.txt"}),
        ("find_files", {"path_pattern": "**/timeline.json"}),
        ("find_files", {"path_pattern": "{folder}/*", "offset": 1, "limit": 2}),
        ("find_files", {"path_pattern": "**/[ab].md"}),
        ("find_files", {"path_pattern": "/work/**"}),
        ("find_files", {"path_pattern": ""}),
        ("read_file", {"path": "{folder}/log.txt"}),
        ("read_file", {"path": "{folder}/log.txt", "start_line": 7, "end_line": 9}),
        ("read_file", {"path": "{folder}/log.txt", "start_line": 7}),
        ("read_file", {"path": "{folder}/log.txt", "start_line": 9999}),
        ("read_file", {"path": "{folder}/log.txt", "tail_lines": 3}),
        ("read_file", {"path": "{folder}/log.txt", "tail_lines": 2400}),
        ("read_file", {"path": "{folder}/log.txt", "end_line": 9, "tail_lines": 3}),
        ("read_file", {"path": "{folder}/one-line.txt"}),
        ("read_file", {"path": "{folder}/one-line.txt", "end_line": 1}),
        ("read_file", {"path": "{folder}/one-line.txt", "tail_lines": 1}),
        ("read_file", {"path": "{folder}/nothing.txt"}),
        ("read_file", {"path": "{folder}/badge.png"}),
        ("read_file", {"path": "{folder}"}),
        ("read_file", {"path": "reference.json"}),
        ("read_file", {"path": "reference.json", "start_line": 0}),
        ("read_file", {"path": "https://pilot.example.com/projects/a/project"}),
    ],
)
def test_the_files_are_listed_found_and_read_the_same(
    agent: Agent, old: Agent, folder: str, tool: str, asked: dict[str, Any]
) -> None:
    said = {
        name: value.replace("{folder}", folder) if isinstance(value, str) else value
        for name, value in asked.items()
    }

    new_one, old_one = [each.call(tool, **said) for each in (agent, old)]

    assert _said(new_one) == _said(old_one)


def test_a_call_from_nowhere_is_answered_the_same(agent: Agent, old: Agent) -> None:
    new_one, old_one = [
        replace(each, environment=None, session=None).call("list_projects")
        for each in (agent, old)
    ]

    assert not new_one.isError
    assert _said(new_one) == _said(old_one)


def _alike(result: CallToolResult, *its_own: str) -> dict[str, Any]:
    """An answer without what is its call's own: these ids and times, wherever they
    stand."""
    whole = json.dumps(_said(result))
    for each in its_own:
        assert each in whole
        whole = whole.replace(each, "its own")
    said: dict[str, Any] = json.loads(whole)
    return said


@pytest.mark.parametrize(
    "asked",
    [
        {},
        {
            "title": "Mend the pier",
            "for": "ben",
            "autopilot": True,
            "unattended": True,
        },
    ],
)
def test_two_projects_started_alike_are_answered_the_same(
    agent: Agent, old: Agent, asked: dict[str, Any]
) -> None:
    said, heads = [], []
    for each in (agent, old):
        started = each.call("start_project", brief="Mend the pier.", **asked)
        assert started.structuredContent is not None
        its_own = [started.structuredContent[name] for name in ("id", "folder")]
        said.append(_alike(started, *its_own))
        head = agent.call("get_project", project=its_own[0])
        heads.append(_alike(head, *its_own))

    assert not said[0]["isError"]
    assert said[0] == said[1]
    # And so are the two themselves.
    assert heads[0] == heads[1]


@pytest.fixture
def alike(agent: Agent, old: Agent, fleet: Fleet) -> tuple[Talk, Talk]:
    """Two conversations alike, one that each set opened, with Pilot at work in both."""
    return a_talk(agent, fleet), a_talk(old, fleet)


def test_two_conversations_opened_alike_are_answered_the_same(
    agent: Agent, old: Agent, fleet: Fleet
) -> None:
    pier = fleet.project_in_store(name="Mend the pier")
    said = []
    for each in (agent, old):
        opened = each.call("start_conversation", project=pier.id, text=STOCK)
        assert opened.structuredContent is not None
        its_own = [opened.structuredContent[name] for name in ("id", "opened_at")]
        said.append(_alike(opened, *its_own))

    assert not said[0]["isError"]
    assert said[0] == said[1]


def test_two_messages_alike_are_answered_the_same(alike: tuple[Talk, Talk]) -> None:
    new_one, old_one = [
        talk.is_answered("The wood is in.").agent.call(
            "send", conversation=talk.id, text="And the rail?"
        )
        for talk in alike
    ]

    assert not new_one.isError
    assert _said(new_one) == _said(old_one)


def test_two_messages_that_do_not_get_through_are_answered_the_same(
    alike: tuple[Talk, Talk], fleet: Fleet
) -> None:
    for talk in alike:
        talk.is_answered("The wood is in.")

    with fleet.store_out_of_reach():
        new_one, old_one = [
            talk.agent.call("send", conversation=talk.id, text="And the rail?")
            for talk in alike
        ]

    assert new_one.isError
    new_own, old_own = [f"session {talk.pilot.name} in" for talk in alike]
    assert _alike(new_one, new_own) == _alike(old_one, old_own)


@pytest.mark.parametrize("tool", ["interrupt", "end_conversation"])
def test_two_turns_stopped_alike_are_answered_the_same(
    alike: tuple[Talk, Talk], tool: str
) -> None:
    said = []
    for talk in alike:
        stopped = talk.hears("I look at the plan.").agent.call(
            tool, conversation=talk.id
        )
        stands = stopped.structuredContent
        assert stands is not None and stands["running"]
        its_own = [stands["id"], stands["project"], stands["opened_at"]]
        said.append(_alike(stopped, *its_own, *filter(None, [stands["closed_at"]])))

    assert said[0] == said[1]


@pytest.mark.parametrize("first_is_new", [True, False])
def test_one_conversation_is_answered_the_same(
    agent: Agent, old: Agent, fleet: Fleet, first_is_new: bool
) -> None:
    both = (agent, old) if first_is_new else (old, agent)
    talk = a_talk(both[0], fleet)

    def is_the_same_to_both(tool: str, **asked: Any) -> None:
        one, other = [each.call(tool, **asked) for each in both]
        assert not one.isError
        assert _said(one) == _said(other)

    talk.hears("I look at the plan.")
    is_the_same_to_both("get_response", conversation=talk.id, wait_ms=0)
    is_the_same_to_both("get_conversation", conversation=talk.id)
    talk.is_answered("The wood is in.")
    is_the_same_to_both("get_response", conversation=talk.id)
    # None of these changes anything the second time.
    for tool in ("interrupt", "end_conversation", "end_conversation"):
        is_the_same_to_both(tool, conversation=talk.id)
    is_the_same_to_both("get_response", conversation=talk.id)
    is_the_same_to_both("get_conversation", conversation=talk.id)
    is_the_same_to_both("list_conversations", project=talk.project.folder)


@pytest.fixture(scope="module")
def refusing(agent: Agent, fleet: Fleet) -> dict[str, str]:
    """What takes no message or no conversation, each by its name in the questions."""
    running, closed = [a_talk(agent, fleet) for _ in range(2)]
    agent.answer("end_conversation", conversation=closed.id)
    return {
        "pier": running.project.id,
        "draft": fleet.project(name="Mend the pier", state="draft").id,
        "shed": fleet.project(name="The old boat shed", archived=True).id,
        "running": running.id,
        "closed": closed.id,
        "never": str(uuid.uuid4()),
    }


@pytest.mark.parametrize(
    ("tool", "asked"),
    [
        ("start_project", {}),
        ("start_project", {"brief": " "}),
        ("start_project", {"brief": "Mend the pier.", "title": "Mend\nthe pier"}),
        ("start_project", {"brief": "Mend the pier.", "for": "nobody"}),
        ("start_conversation", {"project": "the-lighthouse", "text": STOCK}),
        ("start_conversation", {"project": "{draft}", "text": STOCK}),
        ("start_conversation", {"project": "{shed}", "text": STOCK}),
        ("start_conversation", {"project": "{shed}", "text": " "}),
        ("send", {"conversation": "{running}", "text": STOCK}),
        ("send", {"conversation": "{closed}", "text": STOCK}),
        ("send", {"conversation": "{never}", "text": STOCK}),
        ("send", {"conversation": "{never}", "text": ""}),
        ("get_response", {"conversation": "{never}"}),
        ("get_response", {"conversation": "{never}", "wait_ms": -1}),
        ("get_conversation", {"conversation": "{never}"}),
        ("get_conversation", {"conversation": "mend-the-pier"}),
        ("list_conversations", {"project": "the-lighthouse"}),
        ("list_conversations", {"project": ""}),
        ("interrupt", {"conversation": "{never}"}),
        ("end_conversation", {"conversation": "{never}"}),
    ],
)
def test_what_is_refused_is_refused_in_the_same_words(
    agent: Agent, old: Agent, refusing: dict[str, str], tool: str, asked: dict[str, Any]
) -> None:
    said = {
        name: value.format(**refusing) if isinstance(value, str) else value
        for name, value in asked.items()
    }

    new_one, old_one = [each.call(tool, **said) for each in (agent, old)]

    assert new_one.isError
    assert _said(new_one) == _said(old_one)


@pytest.mark.parametrize(
    ("elsewhere", "tool", "asked"),
    [
        ("example-lighthouse-4d5e6f", "list_conversations", {}),
        (
            "example-lighthouse-4d5e6f",
            "get_conversation",
            {"conversation": "{running}"},
        ),
        (None, "list_conversations", {}),
        (None, "get_conversation", {"conversation": "{running}"}),
        (None, "start_conversation", {"project": "{pier}", "text": STOCK}),
    ],
)
def test_a_conversation_is_nobodys_from_nowhere_or_elsewhere(
    agent: Agent,
    old: Agent,
    refusing: dict[str, str],
    elsewhere: str | None,
    tool: str,
    asked: dict[str, str],
) -> None:
    said = {name: value.format(**refusing) for name, value in asked.items()}

    new_one, old_one = [
        replace(each, environment=elsewhere).call(tool, **said) for each in (agent, old)
    ]

    assert new_one.isError == (tool != "list_conversations")
    assert _said(new_one) == _said(old_one)
