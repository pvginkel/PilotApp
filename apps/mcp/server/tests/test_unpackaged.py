"""The calls to Projects that its client package doesn't have: what each asks, and that what
goes wrong is told apart as the package tells it."""

from concurrent.futures import ThreadPoolExecutor
from typing import Any

import pytest
from pilot_projects_client.calls import Call
from pilot_projects_client.errors import NotLetInError, RefusedError, UnavailableError

from pilot_tools.tools.repositories import RepositoryIndex
from pilot_tools.unpackaged import UnpackagedCalls
from tests.support.agent import Agent
from tests.support.pair import SERVICE, Pair
from tests.support.processes import a_port_where_nobody_answers
from tests.support.serving import Line
from tests.support.workflow import NOTHING

REPOSITORIES = "/api/projects/repositories"


@pytest.mark.parametrize(
    ("tool", "asked", "what"),
    [
        ("find_repositories", {}, f"GET {REPOSITORIES}"),
        ("find_repositories", {"text": "tide"}, f"GET {REPOSITORIES}?q=tide"),
        (
            "find_work",
            {"words": "stew", "kind": "leg"},
            "GET /api/projects/dashboard/things?words=stew&kind=leg",
        ),
        (
            "analyze_work",
            {"thing": "leg:1", "sections": ["now", "figures"], "gap_min": 5},
            "GET /api/projects/dashboard/digest"
            "?thing=leg%3A1&sections=now&sections=figures&gap_min=5",
        ),
        (
            "query_analytics",
            {"state": "t=all", "things": ["leg:1", "leg:2"]},
            "GET /api/projects/dashboard/words"
            "?state=t%3Dall&things=leg%3A1&things=leg%3A2&rows=10",
        ),
        (
            "describe_analytics",
            {"part": "time", "keys": ["qw"]},
            "GET /api/projects/dashboard/master-data?part=time&keys=qw",
        ),
        ("load_workflow_views", NOTHING, "PUT /api/projects/dashboard/workflow"),
    ],
)
def test_a_tool_makes_the_one_call_as_any_other_is_made(
    agent_on_the_line: Agent, line: Line, tool: str, asked: dict[str, Any], what: str
) -> None:
    agent_on_the_line.answer("list_projects")

    agent_on_the_line.call(tool, **asked)

    [other, call] = line.asked
    assert call.what == what
    for name in ("Authorization", "X-Pilot-Environment", "X-Pilot-Session"):
        assert call.headers[name] == other.headers[name]


@pytest.fixture(scope="module")
def call(pair: Pair) -> Call:
    return Call(pair.core.token_of(SERVICE))


class TestWhatGoesWrong:
    @pytest.fixture
    def calls(self, pair: Pair) -> UnpackagedCalls:
        return UnpackagedCalls(pair.projects.url)

    def test_a_token_that_does_not_let_it_in(
        self, pair: Pair, calls: UnpackagedCalls
    ) -> None:
        pair.core.add_service("a-guest")

        for token, status, words in (
            (None, 401, "No valid token provided"),
            (
                pair.core.token_of("a-guest"),
                403,
                "No recognized role -- access denied",
            ),
        ):
            with pytest.raises(NotLetInError) as refused:
                calls.ask(Call(token), "GET", REPOSITORIES, RepositoryIndex)
            assert (refused.value.status, refused.value.words) == (status, words)

    def test_a_refusal(self, calls: UnpackagedCalls, call: Call) -> None:
        with pytest.raises(RefusedError) as refused:
            calls.ask(
                call,
                "GET",
                "/api/projects/dashboard/things",
                RepositoryIndex,
                query={"words": "stew", "project": "the-lighthouse"},
            )

        assert (refused.value.status, refused.value.code, refused.value.words) == (
            404,
            "RECORD_NOT_FOUND",
            "Project the-lighthouse was not found",
        )

    @pytest.mark.parametrize(
        ("address", "said"),
        [
            # As one that Projects doesn't have, or not any more.
            ("/api/projects/lighthouses", "answered 404: Resource not found$"),
            # A value that its tool lets nobody ask is answered with a bare list.
            ("/api/projects/dashboard/things", "answered 400$"),
            ("/api/projects/list", "answer at /api/projects/list can't be read"),
        ],
    )
    def test_an_answer_of_no_use(
        self, calls: UnpackagedCalls, call: Call, address: str, said: str
    ) -> None:
        with pytest.raises(UnavailableError, match=said):
            calls.ask(call, "GET", address, RepositoryIndex)

    def test_no_answer_in_the_time_that_the_call_gives(
        self, line: Line, call: Call
    ) -> None:
        hasty = Call(call.token, seconds=0.2)

        with ThreadPoolExecutor() as asking, line.holding():
            answer = asking.submit(
                UnpackagedCalls(line.url).ask,
                hasty,
                "GET",
                REPOSITORIES,
                RepositoryIndex,
            )
            with pytest.raises(UnavailableError, match="didn't answer: ReadTimeout"):
                answer.result(timeout=30)

    def test_nobody_there(self, call: Call) -> None:
        with (
            a_port_where_nobody_answers() as port,
            pytest.raises(UnavailableError, match="didn't answer: ConnectError"),
        ):
            UnpackagedCalls(f"http://127.0.0.1:{port}").ask(
                call, "GET", REPOSITORIES, RepositoryIndex
            )
