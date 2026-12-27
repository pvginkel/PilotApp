"""`pilot-work`'s tools (F85, ruling D1, F85.3, F85.4, F85.5) driven through a
real MCP client to the API's routes: each one REST call under the caller's
bearer as it came, its answer the route's, and the route's refusal the tool's
error, its reason whole. Here `register_document`, `attach_file` and
`set_progress`."""

import json
import uuid

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session as DbSession
from starlette.applications import Starlette

from app import models
from app.models import Attachment, Document, Environment, Item, ItemAttachment
from app.services.container import ServiceContainer
from app.services.controller_client import ControllerClient
from pilot_mcp.tools import TOOL_USE_ID_META
from tests.pilot_mcp.tools.support import _PUBLISHED, _WHY, PATH, _file, _refusal
from tests.support.fake_controller import ServedFakeController
from tests.support.pilot_mcp import (
    API_URL,
    BEARER,
    ApiRoutes,
    call,
    error_text,
    mcp_session,
    running_session,
)

pytestmark = pytest.mark.usefixtures("store")


def _registered(session: DbSession) -> list[Document]:
    return list(
        session.scalars(select(Document).where(Document.source_path == PATH)).all()
    )


@pytest.mark.anyio
class TestRegisterDocument:
    async def test_the_file_is_registered_through_its_route(
        self,
        mcp_app: Starlette,
        routes: ApiRoutes,
        session: DbSession,
        controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        environment: Environment,
        worker: models.Session,
    ) -> None:
        _file(fake_controller, environment)

        result = await call(mcp_app, "register_document", {"path": PATH})

        assert not result.isError
        [(request, answer)] = routes.calls
        assert (request.method, str(request.url)) == (
            "POST",
            f"{API_URL}/tools/pilot-work/documents",
        )
        assert request.headers["authorization"] == BEARER["Authorization"]
        assert json.loads(request.content) == {"path": PATH}
        assert answer.status_code == 201
        assert result.structuredContent == answer.json()
        item = session.get_one(Item, uuid.UUID(answer.json()["id"]))
        assert item.created_by_session_id == worker.id
        assert session.get_one(Document, item.id).source_path == PATH

    async def test_the_same_path_again_answers_the_same_id(
        self,
        mcp_app: Starlette,
        routes: ApiRoutes,
        controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        environment: Environment,
        worker: models.Session,
    ) -> None:
        _file(fake_controller, environment)

        async with mcp_session(mcp_app) as (mcp, _):
            first = await mcp.call_tool("register_document", {"path": PATH})
            again = await mcp.call_tool("register_document", {"path": PATH})

        assert again.structuredContent == first.structuredContent
        assert [answer.status_code for _, answer in routes.calls] == [201, 200]

    @pytest.mark.parametrize(
        ("text", "reason"),
        [
            (
                "```question id=Q1\n",
                f"Cannot register document {PATH} because its text holds faults:"
                " line 1: ",
            ),
            (None, f"Cannot register document {PATH} because the controller answered"),
        ],
    )
    async def test_a_file_the_route_refuses_is_the_tools_error_its_reason_whole(
        self,
        mcp_app: Starlette,
        routes: ApiRoutes,
        session: DbSession,
        controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        environment: Environment,
        worker: models.Session,
        text: str | None,
        reason: str,
    ) -> None:
        fake_controller.add_environment(environment.id)
        if text is not None:
            fake_controller.put_file(environment.id, PATH, text.encode())

        result = await call(mcp_app, "register_document", {"path": PATH})

        assert routes.calls[-1][1].status_code == 409
        assert error_text(result) == _refusal(routes, "register_document")
        assert error_text(result).startswith(
            f"Error executing tool register_document: {reason}"
        )
        assert _registered(session) == []

    async def test_a_bearer_no_session_has_is_the_routes_refusal(
        self,
        mcp_app: Starlette,
        routes: ApiRoutes,
        worker: models.Session,
    ) -> None:
        result = await call(
            mcp_app,
            "register_document",
            {"path": PATH},
            headers={"Authorization": "Bearer another-token"},
        )

        [(request, answer)] = routes.calls
        assert request.headers["authorization"] == "Bearer another-token"
        assert answer.status_code == 401
        assert error_text(result) == (
            "Error executing tool register_document: Cannot call pilot-work because"
            " no session has the request's bearer"
        )

    async def test_a_session_that_is_not_a_work_items_is_the_routes_refusal(
        self,
        mcp_app: Starlette,
        routes: ApiRoutes,
        session: DbSession,
        container: ServiceContainer,
        project: models.Project,
        environment: Environment,
    ) -> None:
        chat = running_session(session, container, project, environment, kind="chat")

        result = await call(mcp_app, "register_document", {"path": PATH})

        assert routes.calls[-1][1].status_code == 403
        assert error_text(result) == (
            "Error executing tool register_document: Cannot call pilot-work because"
            f" session {chat.id} is a chat session, not a work item's"
        )

    async def test_an_empty_path_is_refused_without_calling_the_api(
        self, mcp_app: Starlette, routes: ApiRoutes, worker: models.Session
    ) -> None:
        result = await call(mcp_app, "register_document", {"path": ""})

        assert "String should have at least 1 character" in error_text(result)
        assert routes.calls == []


@pytest.mark.anyio
class TestAttachFile:
    async def test_without_to_the_file_hangs_on_the_sessions_work_item(
        self,
        mcp_app: Starlette,
        routes: ApiRoutes,
        session: DbSession,
        controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        environment: Environment,
        worker: models.Session,
    ) -> None:
        _file(fake_controller, environment)

        result = await call(mcp_app, "attach_file", {"path": PATH})

        assert not result.isError
        [(request, answer)] = routes.calls
        assert (request.method, str(request.url)) == (
            "POST",
            f"{API_URL}/tools/pilot-work/attachments",
        )
        assert request.headers["authorization"] == BEARER["Authorization"]
        assert json.loads(request.content) == {"path": PATH}
        assert answer.status_code == 201
        assert result.structuredContent == answer.json()
        [attachment_id] = answer.json()["ids"]
        hung = session.scalars(
            select(ItemAttachment.item_id).where(
                ItemAttachment.attachment_id == uuid.UUID(attachment_id)
            )
        ).all()
        assert hung == [worker.id]

    async def test_to_names_the_item_it_hangs_on(
        self,
        mcp_app: Starlette,
        routes: ApiRoutes,
        session: DbSession,
        controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        environment: Environment,
        worker: models.Session,
    ) -> None:
        _file(fake_controller, environment)
        async with mcp_session(mcp_app) as (mcp, _):
            registered = await mcp.call_tool("register_document", {"path": PATH})
            assert registered.structuredContent is not None
            to = registered.structuredContent["id"]
            result = await mcp.call_tool("attach_file", {"path": PATH, "to": to})

        request, answer = routes.calls[-1]
        assert json.loads(request.content) == {"path": PATH, "to": to}
        [attachment_id] = answer.json()["ids"]
        hung = session.scalars(
            select(ItemAttachment.item_id).where(
                ItemAttachment.attachment_id == uuid.UUID(attachment_id)
            )
        ).all()
        assert hung == [uuid.UUID(to)]
        assert result.structuredContent == {"ids": [attachment_id]}

    async def test_a_folder_answers_one_id_per_file_in_path_order(
        self,
        mcp_app: Starlette,
        session: DbSession,
        controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        environment: Environment,
        worker: models.Session,
    ) -> None:
        fake_controller.add_environment(environment.id)
        fake_controller.put_file(environment.id, "/work/Example/out/b/c.md", b"C")
        fake_controller.put_file(environment.id, "/work/Example/out/a.md", b"# A\n")

        result = await call(mcp_app, "attach_file", {"path": "/work/Example/out"})

        assert result.structuredContent is not None
        assert [
            session.get_one(Attachment, uuid.UUID(id_)).source_path
            for id_ in result.structuredContent["ids"]
        ] == ["/work/Example/out/a.md", "/work/Example/out/b/c.md"]

    async def test_a_to_not_of_the_project_is_the_routes_refusal(
        self,
        mcp_app: Starlette,
        routes: ApiRoutes,
        controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        environment: Environment,
        worker: models.Session,
    ) -> None:
        _file(fake_controller, environment)
        to = uuid.uuid4()

        result = await call(mcp_app, "attach_file", {"path": PATH, "to": str(to)})

        assert routes.calls[-1][1].status_code == 404
        assert error_text(result) == (
            f"Error executing tool attach_file: Item {to} was not found"
        )

    async def test_a_file_the_route_cannot_copy_is_the_tools_error_its_reason_whole(
        self,
        mcp_app: Starlette,
        routes: ApiRoutes,
        session: DbSession,
        controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        environment: Environment,
        worker: models.Session,
    ) -> None:
        fake_controller.add_environment(environment.id)

        result = await call(mcp_app, "attach_file", {"path": PATH})

        assert routes.calls[-1][1].status_code == 409
        assert error_text(result) == _refusal(routes, "attach_file")
        assert error_text(result).startswith(
            f"Error executing tool attach_file: Cannot attach {PATH} because the"
            " controller answered 404 not-found: "
        )
        assert session.scalar(select(func.count()).select_from(Attachment)) == 0

    @pytest.mark.parametrize(
        "arguments", [{"path": ""}, {"path": PATH, "to": "not-an-id"}]
    )
    async def test_arguments_the_route_would_refuse_are_refused_without_calling_it(
        self,
        mcp_app: Starlette,
        routes: ApiRoutes,
        worker: models.Session,
        arguments: dict[str, str],
    ) -> None:
        result = await call(mcp_app, "attach_file", arguments)

        assert error_text(result).startswith("Error executing tool attach_file: ")
        assert routes.calls == []


_THREAD = "6f1d2c9e-0b7a-4e58-9a31-5c8e2f4d7b06"


"""Claude Code's session id of a conversation, invented."""


@pytest.mark.anyio
class TestSetProgress:
    async def test_the_list_is_replaced_through_its_route_naming_no_call(
        self, mcp_app: Starlette, routes: ApiRoutes, worker: models.Session
    ) -> None:
        """The call records no effect, so its tool-use id goes nowhere."""
        result = await call(
            mcp_app,
            "set_progress",
            {"steps": _PUBLISHED},
            meta={TOOL_USE_ID_META: "toolu_01ABC"},
        )

        assert not result.isError
        [(request, answer)] = routes.calls
        assert (request.method, str(request.url)) == (
            "PUT",
            f"{API_URL}/tools/pilot-work/progress",
        )
        assert request.headers["authorization"] == BEARER["Authorization"]
        assert "tool-use-id" not in request.headers
        assert json.loads(request.content) == {"steps": _PUBLISHED}
        assert answer.status_code == 200
        assert result.structuredContent == answer.json()
        assert answer.json() == {
            "steps": [
                {
                    "code": "P1.code",
                    "label": "P1 · the client",
                    "state": "done",
                    "why": None,
                },
                {"code": "test", "label": "Test", "state": "pending", "why": None},
            ]
        }

    async def test_a_steps_why_reaches_its_route_and_is_answered(
        self, mcp_app: Starlette, routes: ApiRoutes, worker: models.Session
    ) -> None:
        """DB 327: a why on any step, sent as given; a step without one sends
        none."""
        steps = [_PUBLISHED[0], {**_PUBLISHED[1], "why": _WHY}]

        result = await call(mcp_app, "set_progress", {"steps": steps})

        assert not result.isError
        [(request, answer)] = routes.calls
        assert json.loads(request.content) == {"steps": steps}
        assert result.structuredContent == answer.json()
        assert [step["why"] for step in answer.json()["steps"]] == [None, _WHY]

    async def test_a_steps_kind_mark_conversations_and_duration_reach_its_route(
        self,
        mcp_app: Starlette,
        routes: ApiRoutes,
        worker: models.Session,
        session: DbSession,
    ) -> None:
        """F156.1: each sent as given, a field not given not sent; the step
        that goes done with a kind and a duration is timed (F156.2)."""
        listed = [
            {
                "code": "P1.code",
                "label": "P1 · the client",
                "state": "active",
                "kind": "code-writer",
                "marked": False,
                "conversations": [_THREAD],
            },
            {"code": "test", "label": "Test"},
        ]
        done = [{**listed[0], "state": "done", "duration": 1440}, listed[1]]

        async with mcp_session(mcp_app) as (mcp, _):
            published = await mcp.call_tool("set_progress", {"steps": listed})
            finished = await mcp.call_tool("set_progress", {"steps": done})

        assert not published.isError and not finished.isError
        assert [json.loads(request.content) for request, _ in routes.calls] == [
            {"steps": listed},
            {"steps": done},
        ]
        assert finished.structuredContent == routes.calls[-1][1].json()
        assert [
            (step.code, step.kind_code, step.marked)
            for step in session.scalars(
                select(models.ProgressStep).order_by(models.ProgressStep.position)
            )
        ] == [("P1.code", "code-writer", False), ("test", None, None)]
        assert [
            (naming.code, naming.session_id)
            for naming in session.scalars(select(models.StepTranscript))
        ] == [("P1.code", _THREAD)]
        assert [
            (timing.code, timing.kind_code, timing.duration, timing.marked)
            for timing in session.scalars(select(models.StepTiming))
        ] == [("P1.code", "code-writer", 1440, False)]

    async def test_a_duration_on_a_step_left_not_done_is_the_routes_refusal(
        self, mcp_app: Starlette, routes: ApiRoutes, worker: models.Session
    ) -> None:
        early = {**_PUBLISHED[1], "kind": "test", "duration": 60}

        result = await call(mcp_app, "set_progress", {"steps": [early]})

        assert routes.calls[-1][1].status_code == 409
        assert error_text(result) == _refusal(routes, "set_progress")
        assert error_text(result) == (
            f"Error executing tool set_progress: Cannot set the progress of work"
            f" item {worker.id} because step test has a duration and is not done"
        )

    async def test_a_repeated_code_is_the_routes_refusal_its_reason_whole(
        self, mcp_app: Starlette, routes: ApiRoutes, worker: models.Session
    ) -> None:
        result = await call(
            mcp_app, "set_progress", {"steps": [*_PUBLISHED, _PUBLISHED[1]]}
        )

        assert routes.calls[-1][1].status_code == 409
        assert error_text(result) == _refusal(routes, "set_progress")
        assert error_text(result) == (
            f"Error executing tool set_progress: Cannot set the progress of work"
            f" item {worker.id} because code test is repeated"
        )

    @pytest.mark.parametrize(
        "steps",
        [
            [{"code": "", "label": "Test"}],
            [{"code": "c" * 65, "label": "Test"}],
            [{"code": "test", "label": ""}],
            [{"code": "test", "label": "l" * 121}],
            [{"code": "test", "label": "Test", "state": "failed"}],
            [{"code": "test", "label": "Test", "why": ""}],
            [{"code": "test", "label": "Test", "why": "w" * 121}],
            [{"code": f"s{n}", "label": "Step"} for n in range(101)],
            [{"code": "test", "label": "Test", "note": "x"}],
            [{**_PUBLISHED[0], "kind": ""}],
            [{**_PUBLISHED[0], "kind": "  "}],
            [{**_PUBLISHED[0], "kind": "k" * 65}],
            [{**_PUBLISHED[0], "duration": -1}],
            [{**_PUBLISHED[0], "duration": 90.5}],
            [{**_PUBLISHED[0], "duration": "90"}],
            [{**_PUBLISHED[0], "duration": 2**31}],
            [{**_PUBLISHED[0], "marked": "yes"}],
            [{**_PUBLISHED[0], "conversations": [""]}],
            [{**_PUBLISHED[0], "conversations": [" "]}],
            [{**_PUBLISHED[0], "conversations": ["c" * 65]}],
            [{**_PUBLISHED[0], "conversations": [_THREAD, _THREAD]}],
            [{**_PUBLISHED[0], "conversations": [f"c{n}" for n in range(101)]}],
        ],
        ids=[
            "empty-code",
            "long-code",
            "empty-label",
            "long-label",
            "state",
            "empty-why",
            "long-why",
            "long-list",
            "extra-field",
            "empty-kind",
            "blank-kind",
            "long-kind",
            "negative-duration",
            "duration-not-whole",
            "duration-a-text",
            "long-duration",
            "mark-a-text",
            "empty-conversation",
            "blank-conversation",
            "long-conversation",
            "repeated-conversation",
            "many-conversations",
        ],
    )
    async def test_steps_outside_the_limits_are_refused_without_calling_the_api(
        self,
        mcp_app: Starlette,
        routes: ApiRoutes,
        worker: models.Session,
        steps: list[dict[str, object]],
    ) -> None:
        result = await call(mcp_app, "set_progress", {"steps": steps})

        assert error_text(result).startswith("Error executing tool set_progress: ")
        assert routes.calls == []
