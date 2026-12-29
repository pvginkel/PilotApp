"""The MCP process's clients of `pilot-work`'s and `pilot-store`'s routes and
of the API's own for `pilot-projects`: where they address them, an API that
does not answer, and an error answer that is not its envelope."""

import json
import socket
import uuid
from typing import get_args

import httpx
import pytest
from mcp.server.fastmcp.exceptions import ToolError
from pydantic import BaseModel

from app import models
from app.models.reference import ProgressState
from app.models.reference import ProjectState as RecordedProjectState
from app.schemas import dashboard_store, pilot_store, pilot_work
from app.schemas.projects import ProjectStatus as ApiProjectStatus
from app.schemas.repository_index import (
    HolderGroupSchema,
    IndexedRepositorySchema,
    RepositoryHolderSchema,
    RepositoryIndexSchema,
)
from app.schemas.timeline import ItemKindCode
from app.schemas.timeline_work import HeldReason
from pilot_mcp import api_projects, api_work_store
from pilot_mcp.api import Caller, PilotProjectsApi, PilotStoreApi, PilotWorkApi
from pilot_mcp.api_projects import (
    HolderGroup,
    IndexedRepository,
    ItemKind,
    ProjectState,
    ProjectStatus,
    RepositoryHolder,
    RepositoryIndex,
)
from pilot_mcp.api_work_store import Added, StepState
from pilot_mcp.config import McpSettings
from tests.support.core import RunningCore
from tests.support.pilot_mcp import (
    API_URL,
    BEARER,
    ApiRoutes,
    RecordedCredential,
)


def _closed_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return int(probe.getsockname()[1])


def test_an_added_work_items_held_takes_every_reason_the_gate_holds_its_start() -> None:
    """A new work item resumes no conversation, is no job and is no job's or
    Chat's to hold for the store's update: the gate holds its start for
    every other reason."""
    [reasons, _] = get_args(Added.model_fields["held"].annotation)

    assert set(get_args(reasons)) == {
        reason.value
        for reason in HeldReason
        if reason
        not in (HeldReason.QUEUE, HeldReason.CONVERSATION, HeldReason.STORE_UPDATE)
    }


def test_a_steps_state_takes_every_progress_state() -> None:
    assert set(get_args(StepState)) == {state.value for state in ProgressState}


def test_a_projects_state_and_status_take_every_value_the_api_answers() -> None:
    assert set(get_args(ProjectState)) == {
        state.value for state in RecordedProjectState
    }
    assert set(get_args(ProjectStatus)) == {status.value for status in ApiProjectStatus}


def test_a_listed_items_kind_takes_every_kind_the_api_indexes() -> None:
    assert get_args(ItemKind) == get_args(ItemKindCode)


@pytest.mark.parametrize(
    ("ours", "answered"),
    [
        (RepositoryIndex, RepositoryIndexSchema),
        (IndexedRepository, IndexedRepositorySchema),
        (HolderGroup, HolderGroupSchema),
        (RepositoryHolder, RepositoryHolderSchema),
    ],
)
def test_the_index_has_every_field_the_api_answers(
    ours: type[BaseModel], answered: type[BaseModel]
) -> None:
    assert list(ours.model_fields) == list(answered.model_fields)


def test_the_pages_are_the_fleets_file_tools() -> None:
    """KubeCoder's `mcp-server/src/kubecoder_mcp/tools/file.py` (F150.5)."""
    assert (
        api_projects.LIST_LIMIT_DEFAULT,
        api_projects.LIST_LIMIT_MAX,
        api_projects.FIND_LIMIT_DEFAULT,
        api_projects.FIND_LIMIT_MAX,
    ) == (100, 1000, 50, 200)


@pytest.mark.parametrize(
    "limit",
    [
        "MAX_STEP_CODE",
        "MAX_STEP_LABEL",
        "MAX_STEP_WHY",
        "MAX_STEPS",
        "MAX_STEP_KIND",
        "MAX_STEP_DURATION",
        "MAX_STEP_CONVERSATION",
        "MAX_STEP_CONVERSATIONS",
        "MAX_TIMING_KEY",
        "MAX_TIMINGS",
    ],
)
def test_a_steps_limits_are_its_routes(limit: str) -> None:
    assert getattr(api_work_store, limit) == getattr(pilot_work, limit)


def test_the_figures_and_the_liness_limits_are_their_routes() -> None:
    assert api_work_store.MAX_DEBRIEF_FIGURES == pilot_work.MAX_DEBRIEF_FIGURES
    assert api_work_store.MAX_NOTABLE == pilot_store.MAX_NOTABLE


def test_a_loads_limits_are_its_routes() -> None:
    assert (
        api_projects.MAX_LOADED,
        api_projects.MAX_LOADED_KEY,
        api_projects.MAX_LOADED_VIEW_NAME,
        api_projects.MAX_LOADED_RATIO_NAME,
        api_projects.MAX_LOADED_NOTE,
        api_projects.LOADED_KEY,
    ) == (
        dashboard_store.MAX_LOADED,
        dashboard_store.KEY,
        dashboard_store.VIEW_NAME,
        dashboard_store.NAME,
        dashboard_store.NOTE,
        dashboard_store.LOADED_KEY,
    )


@pytest.mark.anyio
class TestPilotWorkApi:
    async def test_the_routes_are_under_the_settings_url(
        self, routes: ApiRoutes, worker: models.Session
    ) -> None:
        api = PilotWorkApi(str(McpSettings().api_url), transport=routes)

        with pytest.raises(ToolError):
            await api.attach_file(BEARER["Authorization"], None, "/work/missing", None)
        await api.aclose()

        [(request, _)] = routes.calls
        assert str(request.url) == "http://localhost:3501/tools/pilot-work/attachments"

    async def test_an_api_that_does_not_answer_is_a_tool_error_naming_it(
        self,
    ) -> None:
        url = f"http://127.0.0.1:{_closed_port()}"
        api = PilotWorkApi(url)

        with pytest.raises(ToolError) as refused:
            await api.register_document(BEARER["Authorization"], None, "/work/a.md")
        await api.aclose()

        assert str(refused.value) == (
            f"Cannot call pilot-work because Pilot's API at {url} did not answer"
            " (ConnectError)"
        )

    @pytest.mark.parametrize(
        ("status", "content_type", "body"),
        [
            (405, "text/html", b"<html><body><h1>405 Not Allowed</h1></body></html>"),
            (422, "application/json", b'[{"loc": ["path"], "msg": "field required"}]'),
        ],
        ids=["not-the-api", "spectree"],
    )
    async def test_an_error_answer_that_is_not_its_envelope_is_a_tool_error_naming_its_status(
        self, status: int, content_type: str, body: bytes
    ) -> None:
        transport = httpx.MockTransport(
            lambda request: httpx.Response(
                status, headers={"Content-Type": content_type}, content=body
            )
        )
        api = PilotWorkApi(API_URL, transport=transport)

        with pytest.raises(ToolError) as refused:
            await api.register_document(BEARER["Authorization"], None, "/work/a.md")
        await api.aclose()

        assert str(refused.value) == (
            f"Pilot's API answered {status} {httpx.codes.get_reason_phrase(status)},"
            " not its error envelope"
        )


@pytest.mark.anyio
class TestPilotStoreApi:
    async def test_the_routes_are_under_the_settings_url(
        self, routes: ApiRoutes, worker: models.Session
    ) -> None:
        api = PilotStoreApi(str(McpSettings().api_url), transport=routes)

        with pytest.raises(ToolError):
            await api.finish(BEARER["Authorization"], None, archive=False)
        await api.aclose()

        [(request, _)] = routes.calls
        assert str(request.url) == "http://localhost:3501/tools/pilot-store/finish"

    async def test_an_api_that_does_not_answer_is_a_tool_error_naming_it(
        self,
    ) -> None:
        url = f"http://127.0.0.1:{_closed_port()}"
        api = PilotStoreApi(url)

        with pytest.raises(ToolError) as refused:
            await api.finish(BEARER["Authorization"], None, archive=False)
        await api.aclose()

        assert str(refused.value) == (
            f"Cannot call pilot-store because Pilot's API at {url} did not answer"
            " (ConnectError)"
        )


_CALLER = Caller(environment="example-recipebox-1a2b3c", session=None)


@pytest.mark.anyio
class TestPilotProjectsApi:
    async def test_the_routes_are_under_api_at_the_settings_url(
        self, credential: RecordedCredential
    ) -> None:
        asked: list[httpx.Request] = []

        def answer(request: httpx.Request) -> httpx.Response:
            asked.append(request)
            return httpx.Response(200, json={"projects": []})

        api = PilotProjectsApi(
            str(McpSettings().api_url),
            credential,
            transport=httpx.MockTransport(answer),
        )

        await api.list_projects(_CALLER, archived=False)
        await api.aclose()

        [request] = asked
        assert (
            str(request.url)
            == "http://localhost:3501/api/projects/projects?archived=false"
        )
        [minted] = credential.minted
        assert request.headers["authorization"] == f"Bearer {minted}"

    @pytest.mark.parametrize(
        ("title", "person", "switches", "sent"),
        [
            (None, None, (False, False), {"words": "Sort the inbox."}),
            (
                "Sort the inbox",
                "ada",
                (False, False),
                {"words": "Sort the inbox.", "title": "Sort the inbox", "for": "ada"},
            ),
            (
                None,
                None,
                (True, False),
                {"words": "Sort the inbox.", "autopilot": True},
            ),
            (
                None,
                "ada",
                (False, True),
                {"words": "Sort the inbox.", "for": "ada", "unattended": True},
            ),
        ],
        ids=["brief", "title-and-for", "autopilot", "unattended"],
    )
    async def test_start_project_posts_the_brief_as_the_pluss_words(
        self,
        credential: RecordedCredential,
        title: str | None,
        person: str | None,
        switches: tuple[bool, bool],
        sent: dict[str, str | bool],
    ) -> None:
        asked: list[httpx.Request] = []
        draft = uuid.uuid4()

        def answer(request: httpx.Request) -> httpx.Response:
            asked.append(request)
            return httpx.Response(
                201,
                json={
                    "id": str(draft),
                    "address": "draft-7",
                    "url": "https://pilot.example.com/projects/draft-7",
                    "name": title,
                },
            )

        api = PilotProjectsApi(
            API_URL, credential, transport=httpx.MockTransport(answer)
        )

        autopilot, unattended = switches
        started = await api.start_project(
            _CALLER,
            "Sort the inbox.",
            title,
            person,
            autopilot=autopilot,
            unattended=unattended,
        )
        await api.aclose()

        [request] = asked
        assert (request.method, str(request.url)) == (
            "POST",
            "http://localhost:3501/api/projects/projects",
        )
        assert json.loads(request.content) == sent
        [minted] = credential.minted
        assert request.headers["authorization"] == f"Bearer {minted}"
        assert started.model_dump(mode="json") == {
            "id": str(draft),
            "folder": "draft-7",
            "url": "https://pilot.example.com/projects/draft-7",
        }

    async def test_an_api_that_does_not_answer_is_a_tool_error_naming_it(
        self,
        credential: RecordedCredential,
    ) -> None:
        url = f"http://127.0.0.1:{_closed_port()}"
        api = PilotProjectsApi(url, credential)

        with pytest.raises(ToolError) as refused:
            await api.get_project(_CALLER, "recipe-box")
        await api.aclose()

        assert str(refused.value) == (
            f"Cannot call pilot-projects because Pilot's API at {url} did not answer"
            " (ConnectError)"
        )

    async def test_an_error_answer_that_is_not_its_envelope_is_a_tool_error_naming_its_status(
        self,
        credential: RecordedCredential,
    ) -> None:
        transport = httpx.MockTransport(
            lambda request: httpx.Response(
                502, headers={"Content-Type": "text/html"}, content=b"<html></html>"
            )
        )
        api = PilotProjectsApi(API_URL, credential, transport=transport)

        with pytest.raises(ToolError) as refused:
            await api.get_project(_CALLER, "recipe-box")
        await api.aclose()

        assert str(refused.value) == (
            "Pilot's API answered 502 Bad Gateway, not its error envelope"
        )

    async def test_no_call_is_made_while_no_token_is_minted(
        self, core: RunningCore
    ) -> None:
        asked: list[httpx.Request] = []

        def answer(request: httpx.Request) -> httpx.Response:
            asked.append(request)
            return httpx.Response(200, json={"projects": []})

        nobodys = RecordedCredential(core.url, "subject-nobody", "a-secret")
        api = PilotProjectsApi(API_URL, nobodys, transport=httpx.MockTransport(answer))

        with pytest.raises(ToolError, match="refused Pilot's own client"):
            await api.list_projects(_CALLER, archived=False)
        await api.aclose()

        assert asked == []
