"""Pilot's MCP server (F83): its two surfaces pinned, `pilot-work`'s and
`pilot-store`'s, as a contract the sessions they are handed to are written
against, the bearer it requires, the probes that answer without one, and a
script's lone call with no MCP client (F84.1); and its third,
`pilot-projects` (F150.1 to F150.4), pinned with its words, its door and the
two headers that name its caller."""

import json
import re
from typing import Any

import httpx
import pytest
from starlette.applications import Starlette

from app import models
from app.services.caller_environment_service import (
    CALLER_ENVIRONMENT_HEADER,
    CALLER_SESSION_HEADER,
)
from pilot_mcp.api import ENVIRONMENT_HEADER, SESSION_HEADER
from pilot_mcp.server import PROJECTS_PATH, STORE_PATH, WORK_PATH
from tests.pilot_mcp.server.surface_projects import (
    PROJECTS_INSTRUCTIONS,
    PROJECTS_SURFACE,
)
from tests.pilot_mcp.server.surface_store import STORE_INSTRUCTIONS, STORE_SURFACE
from tests.pilot_mcp.server.surface_work import WORK_INSTRUCTIONS, WORK_SURFACE
from tests.support.pilot_mcp import (
    BEARER,
    INSIDE_WORDS,
    PROJECTS_HEADERS,
    PROJECTS_TOKEN,
    TOKEN,
    ApiRoutes,
    RecordedCredential,
    http_client,
    mcp_session,
    texts,
)

_SURFACES = [
    pytest.param(WORK_PATH, WORK_SURFACE, WORK_INSTRUCTIONS, id="pilot-work"),
    pytest.param(STORE_PATH, STORE_SURFACE, STORE_INSTRUCTIONS, id="pilot-store"),
]


_INITIALIZE = {
    "jsonrpc": "2.0",
    "id": 1,
    "method": "initialize",
    "params": {
        "protocolVersion": "2025-06-18",
        "capabilities": {},
        "clientInfo": {"name": "test", "version": "0"},
    },
}


_ACCEPT = {"Accept": "application/json, text/event-stream"}


def _words(text: str) -> str:
    return " ".join(text.split())


@pytest.mark.anyio
class TestTheSurface:
    @pytest.mark.parametrize(("path", "pinned", "instructions"), _SURFACES)
    async def test_the_tools_are_pinned(
        self,
        mcp_app: Starlette,
        routes: ApiRoutes,
        path: str,
        pinned: dict[str, Any],
        instructions: str,
    ) -> None:
        async with mcp_session(mcp_app, path=path) as (session, _):
            tools = (await session.list_tools()).tools

        surface = {
            tool.name: (
                tool.inputSchema,
                tool.outputSchema,
                _words(tool.description or ""),
            )
            for tool in tools
        }
        assert surface == pinned
        assert routes.calls == []

    @pytest.mark.parametrize(("path", "pinned", "instructions"), _SURFACES)
    async def test_the_store_tools_alone_are_marked_to_load_up_front(
        self,
        mcp_app: Starlette,
        path: str,
        pinned: dict[str, Any],
        instructions: str,
    ) -> None:
        """Each of `pilot-store`'s twelve tools carries the `_meta` on which
        Claude Code loads a tool with no ToolSearch before it, and no tool of
        the worker's carries any (P-403)."""
        async with mcp_session(mcp_app, path=path) as (session, _):
            tools = (await session.list_tools()).tools

        mark = {"anthropic/alwaysLoad": True} if path == STORE_PATH else None
        assert {tool.name: tool.meta for tool in tools} == dict.fromkeys(pinned, mark)
        assert len(STORE_SURFACE) == 12

    @pytest.mark.parametrize(("path", "pinned", "instructions"), _SURFACES)
    async def test_the_server_is_pilot_with_its_instructions(
        self,
        mcp_app: Starlette,
        path: str,
        pinned: dict[str, Any],
        instructions: str,
    ) -> None:
        async with mcp_session(mcp_app, path=path) as (_, initialized):
            pass

        assert initialized.serverInfo.name == "pilot"
        assert initialized.instructions == instructions


@pytest.mark.anyio
class TestTheBearer:
    @pytest.mark.parametrize(
        "authorization",
        [None, "Bearer ", "Bearer   ", "bearer worker-token", "Basic worker-token"],
    )
    @pytest.mark.parametrize("path", [WORK_PATH, STORE_PATH])
    async def test_a_request_with_no_bearer_is_refused(
        self,
        mcp_app: Starlette,
        routes: ApiRoutes,
        authorization: str | None,
        path: str,
    ) -> None:
        headers = {} if authorization is None else {"Authorization": authorization}
        async with http_client(mcp_app, headers) as http:
            response = await http.post(path, json=_INITIALIZE, headers=_ACCEPT)

        assert response.status_code == 401
        assert response.headers["www-authenticate"] == "Bearer"
        assert response.json() == {
            "error": (
                "Cannot call Pilot's MCP server because the request carries no bearer"
            ),
            "details": {
                "message": (
                    "Send the session's PILOT_TOKEN as `Authorization: Bearer <token>`"
                )
            },
            "code": "AUTHENTICATION_REQUIRED",
        }
        assert routes.calls == []

    @pytest.mark.parametrize(("path", "pinned", "instructions"), _SURFACES)
    async def test_a_bearer_is_admitted_without_its_check(
        self,
        mcp_app: Starlette,
        routes: ApiRoutes,
        path: str,
        pinned: dict[str, Any],
        instructions: str,
    ) -> None:
        headers = {"Authorization": "Bearer a-token-no-session-has"}
        async with mcp_session(mcp_app, headers, path) as (session, _):
            tools = (await session.list_tools()).tools

        assert {tool.name for tool in tools} == set(pinned)
        assert routes.calls == []

    @pytest.mark.parametrize("path", ["/health/healthz", "/health/readyz"])
    async def test_the_probes_answer_without_a_bearer(
        self, mcp_app: Starlette, routes: ApiRoutes, path: str
    ) -> None:
        async with http_client(mcp_app) as http:
            response = await http.get(path)

        assert response.status_code == 200
        assert response.json() == {"status": "ok"}
        assert routes.calls == []

    async def test_any_other_path_needs_a_bearer(self, mcp_app: Starlette) -> None:
        async with http_client(mcp_app) as http:
            assert (await http.get("/")).status_code == 401
        async with http_client(mcp_app, BEARER) as http:
            assert (await http.get("/")).status_code == 404


_SET_PROGRESS = {
    "jsonrpc": "2.0",
    "id": 1,
    "method": "tools/call",
    "params": {
        "name": "set_progress",
        "arguments": {
            "steps": [
                {"code": "P1.code", "label": "P1 · the client", "state": "done"},
                {"code": "P1.review", "label": "P1 · review", "state": "active"},
                {"code": "test", "label": "Test"},
            ]
        },
    },
}


_SCRIPTS_HEADERS = {
    "Authorization": f"Bearer {TOKEN}",
    "Accept": "application/json, text/event-stream",
    "Content-Type": "application/json",
}


"""Every header a script's call sends: the suite's shared ones are not taken,
so that the test witnesses what the transport admits."""


def _scripts_headers_with(name: str, value: str | None) -> dict[str, str]:
    """A script's headers with `name` set to `value`, or left out for None."""
    headers = {key: kept for key, kept in _SCRIPTS_HEADERS.items() if key != name}
    return headers if value is None else {**headers, name: value}


async def _scripts_post(app: Starlette, headers: dict[str, str]) -> httpx.Response:
    """`_SET_PROGRESS` POSTed alone to `pilot-work`, with no `initialize` before
    it, under `headers` and httpx's defaults alone."""
    async with http_client(app) as http, app.router.lifespan_context(app):
        return await http.post(
            WORK_PATH, content=json.dumps(_SET_PROGRESS).encode(), headers=headers
        )


@pytest.mark.anyio
class TestAScriptsCall:
    """A script the session runs calls a tool with no MCP client (F84.1): one
    JSON-RPC `tools/call` POSTed to `$PILOT_MCP_URL` under `$PILOT_TOKEN`, as
    AIWF-128's client will."""

    async def test_a_lone_tools_call_is_answered_with_the_list_on_the_events_data_line(
        self, mcp_app: Starlette, routes: ApiRoutes, worker: models.Session
    ) -> None:
        response = await _scripts_post(mcp_app, _SCRIPTS_HEADERS)

        assert response.status_code == 200
        assert response.headers["content-type"].startswith("text/event-stream")
        (data,) = [
            line.removeprefix("data:").strip()
            for line in response.text.splitlines()
            if line.startswith("data:")
        ]
        answer = json.loads(data)
        assert (answer["jsonrpc"], answer["id"]) == ("2.0", 1)
        assert answer["result"]["isError"] is False
        assert answer["result"]["structuredContent"] == {
            "steps": [
                {
                    "code": "P1.code",
                    "label": "P1 · the client",
                    "state": "done",
                    "why": None,
                },
                {
                    "code": "P1.review",
                    "label": "P1 · review",
                    "state": "active",
                    "why": None,
                },
                {"code": "test", "label": "Test", "state": "pending", "why": None},
            ]
        }
        [(request, _)] = routes.calls
        assert (request.method, request.url.path) == (
            "PUT",
            "/tools/pilot-work/progress",
        )
        assert request.headers["authorization"] == f"Bearer {TOKEN}"

    @pytest.mark.parametrize(
        "accept",
        ["application/json", "text/event-stream", None],
        ids=["no-event-stream", "no-json", "none"],
    )
    async def test_a_call_not_accepting_both_json_and_the_event_stream_is_refused(
        self,
        mcp_app: Starlette,
        routes: ApiRoutes,
        worker: models.Session,
        accept: str | None,
    ) -> None:
        """Without its own `Accept`, httpx sends `*/*`."""
        response = await _scripts_post(mcp_app, _scripts_headers_with("Accept", accept))

        assert response.status_code == 406
        assert response.json()["error"]["message"] == (
            "Not Acceptable: Client must accept both application/json and"
            " text/event-stream"
        )
        assert routes.calls == []

    @pytest.mark.parametrize("content_type", ["text/plain", None], ids=["text", "none"])
    async def test_a_call_whose_body_is_not_said_to_be_json_is_refused(
        self,
        mcp_app: Starlette,
        routes: ApiRoutes,
        worker: models.Session,
        content_type: str | None,
    ) -> None:
        """Refused by the SDK's transport security, ahead of the transport's
        own 415."""
        response = await _scripts_post(
            mcp_app, _scripts_headers_with("Content-Type", content_type)
        )

        assert (response.status_code, response.text) == (
            400,
            "Invalid Content-Type header",
        )
        assert routes.calls == []


_FLEETS = "find_repositories"


"""The tool that reads the fleet's repositories, not Pilot's projects."""


@pytest.mark.anyio
class TestTheProjectsSurface:
    async def test_the_tools_are_pinned(
        self,
        projects_app: Starlette,
        gated_routes: ApiRoutes,
        credential: RecordedCredential,
    ) -> None:
        async with mcp_session(projects_app, PROJECTS_HEADERS, PROJECTS_PATH) as (
            session,
            _,
        ):
            tools = (await session.list_tools()).tools

        surface = {
            tool.name: (
                tool.inputSchema,
                tool.outputSchema,
                _words(tool.description or ""),
            )
            for tool in tools
        }
        assert surface == PROJECTS_SURFACE
        assert gated_routes.calls == []
        assert credential.minted == []

    async def test_no_tool_is_marked_to_load_up_front(
        self, projects_app: Starlette
    ) -> None:
        """The surface's tools stay behind a session's ToolSearch (P-403)."""
        async with mcp_session(projects_app, PROJECTS_HEADERS, PROJECTS_PATH) as (
            session,
            _,
        ):
            tools = (await session.list_tools()).tools

        assert {tool.name: tool.meta for tool in tools} == dict.fromkeys(
            PROJECTS_SURFACE
        )

    async def test_the_server_is_pilot_projects_with_its_instructions(
        self, projects_app: Starlette
    ) -> None:
        async with mcp_session(projects_app, PROJECTS_HEADERS, PROJECTS_PATH) as (
            _,
            initialized,
        ):
            pass

        assert initialized.serverInfo.name == "pilot-projects"
        assert initialized.instructions == PROJECTS_INSTRUCTIONS

    @pytest.mark.parametrize("path", [WORK_PATH, STORE_PATH])
    async def test_no_other_server_of_the_app_has_its_name(
        self, projects_app: Starlette, path: str
    ) -> None:
        async with mcp_session(projects_app, path=path) as (_, initialized):
            pass

        assert initialized.serverInfo.name == "pilot"

    def test_the_instructions_say_what_the_surface_is_before_they_name_the_skill(
        self,
    ) -> None:
        opening, skill = PROJECTS_INSTRUCTIONS.split(" Load the skill ")

        assert opening == (
            "Pilot, the project manager, and its projects. These tools read a"
            " project Pilot manages, its documents and its items, what the"
            " projects' work cost and how it went, and the index of where each"
            " repository of the fleet sits, start a project, and talk to Pilot"
            " about one."
        )
        assert skill.startswith("`kubecoder:pilot-usage`")

    @pytest.mark.parametrize("tool", sorted(set(PROJECTS_SURFACE) - {_FLEETS}))
    def test_a_tools_description_names_pilots_projects_in_its_first_words(
        self, tool: str
    ) -> None:
        _, _, description = PROJECTS_SURFACE[tool]
        first, _, _ = description.partition(",")

        assert re.search(r"\bprojects? Pilot manages\b", first), first

    def test_find_repositories_names_the_fleets_repositories_in_its_first_words(
        self,
    ) -> None:
        """The one tool that reads no project Pilot manages (F150.3, F173.4)."""
        _, _, description = PROJECTS_SURFACE[_FLEETS]
        first, _, _ = description.partition(",")

        assert re.search(r"\bthe fleet's repositories\b", first), first
        assert "Pilot manages" not in first

    def test_every_tool_that_takes_a_project_takes_a_link(self) -> None:
        """F185.5, F150.4: a tool built later that takes a project takes a
        link too."""
        taking = {
            tool: arguments["properties"]["project"]["description"]
            for tool, (arguments, _, _) in PROJECTS_SURFACE.items()
            if "project" in arguments["properties"]
        }

        assert sorted(taking) == [
            "find_work",
            "get_project",
            "list_conversations",
            "list_items",
            "start_conversation",
        ]
        assert [tool for tool, said in taking.items() if " a link" not in said] == []

    def test_read_file_alone_of_the_file_tools_takes_a_link(self) -> None:
        """F185.5: `list_files` and `find_files` take none."""
        said = {
            tool: " ".join(texts(PROJECTS_SURFACE[tool][0]))
            for tool in ("read_file", "list_files", "find_files")
        }

        assert {tool: "a link" in text for tool, text in said.items()} == {
            "read_file": True,
            "list_files": False,
            "find_files": False,
        }

    def test_the_instructions_say_where_a_link_goes_in_one_line(self) -> None:
        """F185.5, F150.3."""
        _, line = PROJECTS_INSTRUCTIONS.split(" which question. ")

        assert line == (
            "A link of Pilot's, `https://<stage>/projects/<folder>/<path>`, names a"
            " project by its folder and a thing of it by its path: hand it to any"
            " tool that asks for a project, and to `read_file` for the file that"
            " holds the thing."
        )

    def test_the_words_are_the_outsides(self) -> None:
        said = [PROJECTS_INSTRUCTIONS]
        for arguments, result, description in PROJECTS_SURFACE.values():
            said += [description, *texts(arguments), *texts(result)]

        assert [text for text in said if INSIDE_WORDS.search(text)] == []

    def test_the_callers_two_headers_are_pinned(self) -> None:
        """The operator's entry in `~/.claude.json` is written against them
        (F150.1)."""
        assert (ENVIRONMENT_HEADER, SESSION_HEADER) == (
            "X-Pilot-Environment",
            "X-Pilot-Session",
        )

    def test_the_api_reads_the_caller_from_the_two_headers_the_process_sends(
        self,
    ) -> None:
        assert (CALLER_ENVIRONMENT_HEADER, CALLER_SESSION_HEADER) == (
            ENVIRONMENT_HEADER,
            SESSION_HEADER,
        )


_NOT_THE_TOKEN = {
    "error": (
        "Cannot call Pilot's projects because the request does not carry their token"
    ),
    "details": {
        "message": "Send PILOT_PROJECTS_TOKEN as `Authorization: Bearer <token>`"
    },
    "code": "AUTHENTICATION_REQUIRED",
}


@pytest.mark.anyio
class TestTheProjectsDoor:
    """The surface's shared token at its door (ruling D1)."""

    @pytest.mark.parametrize(
        "authorization",
        [
            None,
            "Bearer ",
            f"bearer {PROJECTS_TOKEN}",
            f"Basic {PROJECTS_TOKEN}",
            "Bearer another-token",
            f"Bearer {PROJECTS_TOKEN}x",
            f"Bearer {PROJECTS_TOKEN[:-1]}",
            f"Bearer {TOKEN}",
            "Bearer t\u00f6ken".encode("latin-1"),
        ],
    )
    @pytest.mark.parametrize("path", [PROJECTS_PATH, f"{PROJECTS_PATH}/"])
    async def test_a_request_without_the_token_is_refused_and_reaches_nothing(
        self,
        projects_app: Starlette,
        gated_routes: ApiRoutes,
        credential: RecordedCredential,
        authorization: str | bytes | None,
        path: str,
    ) -> None:
        headers = [(b"accept", _ACCEPT["Accept"].encode())]
        if authorization is not None:
            raw = (
                authorization.encode()
                if isinstance(authorization, str)
                else authorization
            )
            headers.append((b"authorization", raw))
        async with http_client(projects_app) as http:
            response = await http.post(path, json=_INITIALIZE, headers=headers)

        assert response.status_code == 401
        assert response.headers["www-authenticate"] == "Bearer"
        assert response.json() == _NOT_THE_TOKEN
        assert gated_routes.calls == []
        assert credential.minted == []

    async def test_the_token_is_let_in(self, projects_app: Starlette) -> None:
        headers = {"Authorization": f"Bearer {PROJECTS_TOKEN}"}
        async with mcp_session(projects_app, headers, PROJECTS_PATH) as (session, _):
            tools = (await session.list_tools()).tools

        assert {tool.name for tool in tools} == set(PROJECTS_SURFACE)

    @pytest.mark.parametrize(
        "authorization", [None, f"Bearer {PROJECTS_TOKEN}", f"Bearer {TOKEN}"]
    )
    @pytest.mark.parametrize("path", [PROJECTS_PATH, f"{PROJECTS_PATH}/"])
    async def test_a_surface_not_configured_refuses_every_request(
        self,
        mcp_app: Starlette,
        routes: ApiRoutes,
        authorization: str | None,
        path: str,
    ) -> None:
        headers = {} if authorization is None else {"Authorization": authorization}
        async with http_client(mcp_app, headers) as http:
            response = await http.post(path, json=_INITIALIZE, headers=_ACCEPT)

        assert response.status_code == 503
        assert response.json() == {
            "error": (
                "Cannot call Pilot's projects because this Pilot is not set up to"
                " serve them"
            ),
            "details": {
                "message": (
                    "Its token or the client it calls its API with is missing from"
                    " its deployment"
                )
            },
            "code": "SERVICE_UNAVAILABLE",
        }
        assert routes.calls == []

    @pytest.mark.parametrize(("path", "pinned", "instructions"), _SURFACES)
    async def test_the_other_servers_door_is_as_it_was(
        self,
        projects_app: Starlette,
        gated_routes: ApiRoutes,
        path: str,
        pinned: dict[str, Any],
        instructions: str,
    ) -> None:
        """Beside a configured surface a bearer is admitted there without
        its check, the surface's token no more than another, and a request
        with none refused."""
        async with http_client(projects_app) as http:
            refused = await http.post(path, json=_INITIALIZE, headers=_ACCEPT)
        headers = {"Authorization": "Bearer a-token-no-session-has"}
        async with mcp_session(projects_app, headers, path) as (session, _):
            tools = (await session.list_tools()).tools

        assert refused.status_code == 401
        assert refused.json()["error"] == (
            "Cannot call Pilot's MCP server because the request carries no bearer"
        )
        assert {tool.name for tool in tools} == set(pinned)
        assert gated_routes.calls == []

    @pytest.mark.parametrize("path", ["/health/healthz", "/health/readyz"])
    async def test_the_probes_answer_beside_it(
        self, projects_app: Starlette, path: str
    ) -> None:
        async with http_client(projects_app) as http:
            response = await http.get(path)

        assert response.status_code == 200
