"""The calls to the apps: as whom and from where each is made, that none keeps another
waiting, and what an agent is told where one goes wrong."""

import base64
import json
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from dataclasses import replace

import httpx
import pytest

from pilot_tools.calls import CALLS_AT_ONCE
from tests.support.agent import Agent
from tests.support.fleet import Fleet
from tests.support.pair import SERVICE, Pair
from tests.support.processes import a_port_where_nobody_answers
from tests.support.serving import Line, a_line, a_server, wait_until

NOBODY = "ConnectError('[Errno 111] Connection refused')"


@pytest.fixture
def line(pair: Pair) -> Iterator[Line]:
    """A line to Projects."""
    with a_line(pair.projects.url) as line:
        yield line


@pytest.fixture
def agent_on_the_line(pair: Pair, line: Line) -> Iterator[Agent]:
    with a_server(core_url=pair.core.url, projects_url=line.url) as agent:
        yield agent


@pytest.fixture
def nobody() -> Iterator[str]:
    """An address where nobody answers."""
    with a_port_where_nobody_answers() as port:
        yield f"http://127.0.0.1:{port}"


def _is_well(agent: Agent) -> bool:
    return httpx.get(f"{agent.url}/health/readyz").is_success


class TestWhoCalls:
    def test_it_is_the_server_itself_by_a_token_that_core_gave_it(
        self, agent_on_the_line: Agent, line: Line
    ) -> None:
        agent_on_the_line.answer("list_projects")
        agent_on_the_line.answer("list_projects", archived=True)

        [first, second] = [each.headers["Authorization"] for each in line.asked]
        # The one token serves until shortly before its end.
        assert first == second
        said = first.removeprefix("Bearer ").split(".")[1]
        assert json.loads(base64.urlsafe_b64decode(f"{said}=="))["azp"] == SERVICE

    def test_it_says_from_which_environment_and_session_the_agent_calls(
        self, agent_on_the_line: Agent, line: Line
    ) -> None:
        agent_on_the_line.answer("list_projects")

        [asked] = line.asked
        assert asked.headers["X-Pilot-Environment"] == "example-harbour-1a2b3c"
        assert asked.headers["X-Pilot-Session"] == "tides"

    @pytest.mark.parametrize("unknown", [None, ""])
    def test_it_does_not_say_what_the_agent_does_not(
        self, agent_on_the_line: Agent, line: Line, unknown: str | None
    ) -> None:
        replace(agent_on_the_line, session=unknown).answer("list_projects")

        [asked] = line.asked
        assert asked.headers["X-Pilot-Environment"] == "example-harbour-1a2b3c"
        assert "X-Pilot-Session" not in asked.headers


class TestCallsAtOnce:
    def test_the_server_answers_others_while_calls_wait_and_dozens_may(
        self, agent_on_the_line: Agent, line: Line
    ) -> None:
        more = CALLS_AT_ONCE + 6
        with ThreadPoolExecutor(more) as agents:
            with line.holding():
                answers = [
                    agents.submit(agent_on_the_line.answer, "list_projects")
                    for _ in range(more)
                ]
                wait_until(lambda: line.waiting == CALLS_AT_ONCE, "they all wait")

                assert _is_well(agent_on_the_line)
                assert agent_on_the_line.tools()
                assert not any(answer.done() for answer in answers)

        assert CALLS_AT_ONCE == 64
        # The others waited for their turn, and got it.
        assert line.most == CALLS_AT_ONCE
        assert len(line.asked) == more
        assert all(answer.result()["projects"] is not None for answer in answers)


class TestWhatGoesWrong:
    def test_a_refusal_is_handed_on_in_the_apps_own_words(self, pair: Pair) -> None:
        pair.core.add_service("a-guest")
        token = pair.core.token_of("a-guest")
        projects = httpx.get(
            f"{pair.projects.url}/api/projects/list",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert projects.status_code == 403

        with a_server(
            core_url=pair.core.url, projects_url=pair.projects.url, client_id="a-guest"
        ) as agent:
            assert agent.error("list_projects") == projects.json()["error"]

    def test_projects_that_does_not_answer_is_named(
        self, pair: Pair, nobody: str
    ) -> None:
        with a_server(core_url=pair.core.url, projects_url=nobody) as agent:
            assert agent.error("list_projects") == (
                "Cannot do this while Projects gives no answer of use. Projects didn't"
                f" answer: {NOBODY}"
            )
            assert _is_well(agent)

    def test_core_that_does_not_answer_is_named(self, pair: Pair, nobody: str) -> None:
        with a_server(core_url=nobody, projects_url=pair.projects.url) as agent:
            assert agent.error("list_projects") == (
                "Cannot do this while Core gives the MCP server no token for its calls."
                f" Core gave the app no token: {NOBODY}"
            )
            assert _is_well(agent)

    def test_a_server_that_core_does_not_know_is_told_so_and_shows_no_secret(
        self, pair: Pair
    ) -> None:
        with a_server(
            core_url=pair.core.url,
            projects_url=pair.projects.url,
            client_secret="not-the-secret",
        ) as agent:
            assert agent.error("list_projects") == (
                "Cannot do this, since Core refuses the name or the secret of the MCP"
                " server. invalid_client: Invalid client or Invalid client credentials"
            )

    def test_while_core_is_away_calls_go_on_with_the_token_that_there_is(
        self, pair: Pair, fleet: Fleet
    ) -> None:
        with ExitStack() as while_core_is_there:
            to_core = while_core_is_there.enter_context(a_line(pair.core.url))
            with a_server(
                core_url=to_core.url, projects_url=pair.projects.url
            ) as agent:
                agent.answer("list_projects")
                while_core_is_there.close()
                with pytest.raises(httpx.ConnectError):
                    httpx.get(to_core.url)
                mine = fleet.project(name="The ferry's timetable").id

                listed = agent.answer("list_projects")["projects"]

        assert mine in [each["id"] for each in listed]
