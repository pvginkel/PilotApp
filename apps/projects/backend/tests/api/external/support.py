"""What the tests of the external API share: a call as a service makes it, and what the old
set of tools says of the same record, by its own code on the old routes."""

from collections.abc import Awaitable
from typing import Any
from uuid import uuid4

import anyio
from flask.testing import FlaskClient

from app.services.step_estimate import WorkEstimate
from pilot_mcp.api import Caller, PilotProjectsApi
from tests.support.core import SERVICES_SECRET, RunningCore
from tests.support.pilot_mcp import API_URL, ApiRoutes, RecordedCredential

NOBODY = Caller(environment=None, session=None)
"""Who calls the old set of tools, where it makes no difference."""


def answered(client: FlaskClient, address: str, **asked: Any) -> dict[str, Any]:
    """The good answer of a call that reads."""
    answer = client.get(address, query_string=asked)
    assert answer.status_code == 200, answer.get_json()
    body: dict[str, Any] = answer.get_json()
    return body


def refused(client: FlaskClient, address: str, **asked: Any) -> tuple[int, str, str]:
    """The refusal of one: its status, its code and its words."""
    answer = client.get(address, query_string=asked)
    body = answer.get_json()
    return answer.status_code, body["code"], body["error"]


def old_tools(client: FlaskClient, core: RunningCore) -> PilotProjectsApi:
    """The old set of tools, which calls the old routes of the client's app."""
    core.add_service("subject-fleet")
    credential = RecordedCredential(core.url, "subject-fleet", SERVICES_SECRET)
    return PilotProjectsApi(API_URL, credential, transport=ApiRoutes(client))


def answer_of[Answer](tool: Awaitable[Answer]) -> Answer:
    async def call() -> Answer:
        return await tool

    return anyio.run(call)


def sentence(time_left: dict[str, Any]) -> str:
    """The sentence that the old set's tool hands on (`WorkEstimate.line`), of the new
    answer's facts alone."""
    return WorkEstimate(
        work_id=uuid4(),
        seconds=None if time_left["minutes"] is None else time_left["minutes"] * 60.0,
        longer_than_usual=time_left["longer_than_usual"],
        marked=time_left["marked"],
        kind=time_left["kind"],
        ran_seconds=0,
        step_figures=(),
        run_figures=None,
    ).line
