"""The server over HTTP: its door, its health, and that a call needs nothing before it."""

import json
from typing import Any

import httpx
import pytest

from tests.support.agent import Agent

_LISTS_THE_PROJECTS = {
    "jsonrpc": "2.0",
    "id": 1,
    "method": "tools/call",
    "params": {"name": "list_projects", "arguments": {}},
}

_ACCEPTS = {"Accept": "application/json, text/event-stream"}


def _knocks(url: str, with_what: str | bytes | None) -> httpx.Response:
    """A call with this for its `Authorization`, or with none."""
    headers: dict[str, Any] = dict(_ACCEPTS)
    if with_what is not None:
        headers["Authorization"] = with_what
    return httpx.post(url, json=_LISTS_THE_PROJECTS, headers=headers)


class TestTheDoor:
    @pytest.mark.parametrize(
        "with_what",
        [
            None,
            "",
            "Bearer",
            f"bearer {Agent.token}",
            f"Basic {Agent.token}",
            Agent.token,
            "Bearer another-token",
            f"Bearer {Agent.token}x",
            f"Bearer {Agent.token[:-1]}",
            "Bearer t\u00f6ken".encode("latin-1"),
        ],
    )
    def test_nobody_is_let_in_without_the_token(
        self, alone: Agent, with_what: str | bytes | None
    ) -> None:
        refused = _knocks(f"{alone.url}/mcp", with_what)

        assert refused.status_code == 401
        assert refused.headers["WWW-Authenticate"] == "Bearer"
        assert refused.headers["Content-Type"] == "application/json"
        assert refused.json() == {
            "error": (
                "Cannot call Pilot's projects because the request does not carry their"
                " token"
            ),
            "details": {
                "message": (
                    "Send PILOT_PROJECTS_TOKEN as `Authorization: Bearer <token>`"
                )
            },
            "code": "AUTHENTICATION_REQUIRED",
        }

    def test_every_other_path_is_behind_it_too(self, alone: Agent) -> None:
        for path in ("/", "/mcp/", "/mcp/projects", "/health"):
            assert _knocks(f"{alone.url}{path}", None).status_code == 401
            answer = httpx.get(f"{alone.url}{path}", headers=alone.headers())
            assert answer.status_code in (307, 404)

    def test_a_call_with_the_token_is_answered_with_nothing_before_it(
        self, agent: Agent
    ) -> None:
        # The server holds no session, so one that a new pod gets is as good.
        answer = _knocks(f"{agent.url}/mcp", f"Bearer {Agent.token}")

        assert answer.status_code == 200
        [data] = [
            line.removeprefix("data: ")
            for line in answer.text.splitlines()
            if line.startswith("data: ")
        ]
        result = json.loads(data)["result"]
        assert result["isError"] is False
        assert result["structuredContent"] == agent.answer("list_projects")


class TestTheHealth:
    @pytest.mark.parametrize("path", ["/health/healthz", "/health/readyz"])
    def test_it_is_asked_for_without_the_token(self, alone: Agent, path: str) -> None:
        answer = httpx.get(f"{alone.url}{path}")

        assert (answer.status_code, answer.json()) == (200, {"status": "ok"})
