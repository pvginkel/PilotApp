"""`pilot-store`'s tools (F86) driven through a real MCP client to the API's
routes: each one REST call under the caller's bearer as it came, its answer the
route's, and the route's refusal the tool's error, its reason whole. Here
`add_researches`, `write_notable`, `note`, `alert`, `add_item` and
`attach_file`, and the store's bearer."""

import json
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession
from starlette.applications import Starlette

from app import models
from app.models import (
    Attachment,
    Environment,
    Item,
    PilotNote,
    PlanTask,
    SendAlert,
    UsageReading,
    WindowShare,
    Work,
)
from app.models.reference import SessionState, TaskStatus, UsageWindow, WorkTrigger
from app.services.container import ServiceContainer
from app.services.controller_client import ControllerClient
from app.services.session_record_service import read_records
from pilot_mcp.server import STORE_PATH
from pilot_mcp.tools import TOOL_USE_ID_META
from tests.pilot_mcp.tools.support import (
    _decision,
    _job,
    _refusal,
    _registered_document,
)
from tests.support.debriefs import give_debrief
from tests.support.fake_controller import ServedFakeController
from tests.support.pilot_mcp import API_URL, ApiRoutes, call, error_text, mcp_session

pytestmark = pytest.mark.usefixtures("store")


def _going(
    session: DbSession,
    container: ServiceContainer,
    project: models.Project,
    state: SessionState = SessionState.RUNNING,
) -> models.Session:
    """A worker's run in `state`, its bearer none of the caller's,
    committed."""
    run = models.Session(
        project_id=project.id,
        kind_code="work",
        cwd="/work/Example",
        token_hash="5" * 64,
        state_code=state,
    )
    session.add(run)
    session.flush()
    container.record_service().place_work(project, run, "Building the runner image")
    session.commit()
    return run


@pytest.mark.anyio
class TestAddResearches:
    async def test_a_run_going_is_named_and_answers_the_blocks_it_is_named_for(
        self,
        mcp_app: Starlette,
        routes: ApiRoutes,
        session: DbSession,
        container: ServiceContainer,
        project: models.Project,
        environment: Environment,
    ) -> None:
        item = _registered_document(session, container, project, environment)
        run = _going(session, container, project)
        job = _job(session, container, project, environment)
        blocks = [f"{item.id}/Q2", f"{item.id}/Q1"]

        result = await call(
            mcp_app,
            "add_researches",
            {"item": str(run.id), "blocks": blocks},
            path=STORE_PATH,
        )

        assert result.structuredContent == {
            "blocks": [f"{item.id}/Q1", f"{item.id}/Q2"]
        }
        [(request, _)] = routes.calls
        assert str(request.url) == f"{API_URL}/tools/pilot-store/researches"
        assert json.loads(request.content) == {"item": str(run.id), "blocks": blocks}
        assert read_records(session, job.id, limit=10) == []

    async def test_a_run_not_going_is_the_routes_refusal(
        self,
        mcp_app: Starlette,
        routes: ApiRoutes,
        session: DbSession,
        container: ServiceContainer,
        project: models.Project,
        environment: Environment,
    ) -> None:
        item = _registered_document(session, container, project, environment)
        run = _going(session, container, project, SessionState.STOPPED)
        _job(session, container, project, environment)

        result = await call(
            mcp_app,
            "add_researches",
            {"item": str(run.id), "blocks": [f"{item.id}/Q1"]},
            path=STORE_PATH,
        )

        assert routes.calls[-1][1].status_code == 409
        assert error_text(result) == (
            "Error executing tool add_researches: Cannot name blocks to Building"
            " the runner image because it is not going on: its session is stopped"
        )

    async def test_no_block_is_refused_before_the_api(
        self,
        mcp_app: Starlette,
        routes: ApiRoutes,
        session: DbSession,
        container: ServiceContainer,
        project: models.Project,
        environment: Environment,
    ) -> None:
        run = _going(session, container, project)
        _job(session, container, project, environment)

        result = await call(
            mcp_app,
            "add_researches",
            {"item": str(run.id), "blocks": []},
            path=STORE_PATH,
        )

        assert result.isError
        assert routes.calls == []


_LINES = "The third slice in a row whose test phase waited on the suite lock."


def _pass_after_a_debrief(
    session: DbSession,
    container: ServiceContainer,
    project: models.Project,
    environment: Environment,
) -> tuple[models.Session, models.Session]:
    """A worker's run with its debrief given and the job after its turn, the
    pre-ruling pass, running, whose bearer is `TOKEN`, its turn in flight."""
    run = models.Session(
        project_id=project.id,
        environment_id=environment.id,
        kind_code="work",
        cwd="/work/Example",
        token_hash="4" * 64,
        state_code=SessionState.IDLE,
    )
    session.add(run)
    session.flush()
    container.record_service().place_work(project, run, "Refining the camp")
    give_debrief(session, run)
    job = _job(session, container, project, environment)
    container.record_service().place_work(
        project,
        job,
        "Pre-ruling",
        trigger=WorkTrigger.WORKER_TURN_ENDED,
        trigger_item_id=run.id,
    )
    session.commit()
    return run, job


@pytest.mark.anyio
class TestWriteNotable:
    async def test_the_passs_lines_are_written_on_the_debrief_it_follows(
        self,
        mcp_app: Starlette,
        routes: ApiRoutes,
        session: DbSession,
        container: ServiceContainer,
        project: models.Project,
        environment: Environment,
    ) -> None:
        run, job = _pass_after_a_debrief(session, container, project, environment)

        result = await call(mcp_app, "write_notable", {"text": _LINES}, path=STORE_PATH)

        assert result.structuredContent == {"outcome": "written"}
        [(request, answer)] = routes.calls
        assert (request.method, str(request.url)) == (
            "POST",
            f"{API_URL}/tools/pilot-store/notable",
        )
        assert json.loads(request.content) == {"text": _LINES}
        assert answer.status_code == 200
        session.expire_all()
        assert session.get_one(Work, run.id).debrief_notable == _LINES
        assert read_records(session, job.id, limit=10) == []

    async def test_a_later_call_answers_replaced(
        self,
        mcp_app: Starlette,
        session: DbSession,
        container: ServiceContainer,
        project: models.Project,
        environment: Environment,
    ) -> None:
        run, _ = _pass_after_a_debrief(session, container, project, environment)

        async with mcp_session(mcp_app, path=STORE_PATH) as (mcp, _):
            await mcp.call_tool("write_notable", {"text": _LINES})
            result = await mcp.call_tool("write_notable", {"text": "Its first stop."})

        assert result.structuredContent == {"outcome": "replaced"}
        session.expire_all()
        assert session.get_one(Work, run.id).debrief_notable == "Its first stop."

    async def test_a_chats_call_is_the_routes_refusal(
        self,
        mcp_app: Starlette,
        routes: ApiRoutes,
        brain: models.Session,
    ) -> None:
        result = await call(mcp_app, "write_notable", {"text": _LINES}, path=STORE_PATH)

        assert routes.calls[-1][1].status_code == 403
        assert error_text(result) == (
            "Error executing tool write_notable: Cannot write Pilot's lines on a"
            f" debrief because session {brain.id} is a chat session: the job after"
            " a work item's turn writes them"
        )

    @pytest.mark.parametrize(
        "arguments",
        [{}, {"text": ""}, {"text": " \n"}, {"text": "n" * 16_001}],
        ids=["no-text", "empty", "blank", "long"],
    )
    async def test_lines_outside_the_limits_are_refused_without_calling_the_api(
        self,
        mcp_app: Starlette,
        routes: ApiRoutes,
        session: DbSession,
        container: ServiceContainer,
        project: models.Project,
        environment: Environment,
        arguments: dict[str, object],
    ) -> None:
        _pass_after_a_debrief(session, container, project, environment)

        result = await call(mcp_app, "write_notable", arguments, path=STORE_PATH)

        assert error_text(result).startswith("Error executing tool write_notable: ")
        assert routes.calls == []


@pytest.mark.anyio
class TestNote:
    async def test_a_note_is_recorded_and_answers_what_it_did_to_its_place(
        self,
        mcp_app: Starlette,
        routes: ApiRoutes,
        session: DbSession,
        container: ServiceContainer,
        project: models.Project,
        environment: Environment,
        brain: models.Session,
    ) -> None:
        item = _registered_document(session, container, project, environment)

        result = await call(
            mcp_app,
            "note",
            {
                "item": str(item.id),
                "block": f"{item.id}/Q2",
                "text": "The north lake froze last week.",
                "suggested_answer": "The south lake",
            },
            path=STORE_PATH,
        )

        assert result.structuredContent == {"outcome": "written"}
        [(request, _)] = routes.calls
        assert str(request.url) == f"{API_URL}/tools/pilot-store/notes"
        # What the call was not given is not sent.
        assert json.loads(request.content) == {
            "item": str(item.id),
            "block": f"{item.id}/Q2",
            "text": "The north lake froze last week.",
            "suggested_answer": "The south lake",
        }
        [note] = session.scalars(select(PilotNote))
        assert (note.text, note.suggested_answer, note.offer) == (
            "The north lake froze last week.",
            "The south lake",
            None,
        )
        assert read_records(session, brain.id, limit=10) == []

    async def test_a_refusal_is_the_routes_reason(
        self,
        mcp_app: Starlette,
        routes: ApiRoutes,
        session: DbSession,
        container: ServiceContainer,
        project: models.Project,
        environment: Environment,
        brain: models.Session,
    ) -> None:
        item = _registered_document(session, container, project, environment)

        result = await call(mcp_app, "note", {"item": str(item.id)}, path=STORE_PATH)

        assert routes.calls[-1][1].status_code == 409
        assert error_text(result) == (
            f"Error executing tool note: Cannot note {item.id} because no note of"
            f" Pilot's stands on {item.id}"
        )


@pytest.mark.anyio
class TestAlert:
    async def test_an_alert_is_recorded_and_answers_what_it_did_to_the_items_alert(
        self,
        mcp_app: Starlette,
        routes: ApiRoutes,
        session: DbSession,
        container: ServiceContainer,
        project: models.Project,
        environment: Environment,
        brain: models.Session,
    ) -> None:
        first = _registered_document(session, container, project, environment)
        item = container.document_service().bear_item(
            project, "notice", "The build", brain, "# The build\n"
        )
        session.commit()

        result = await call(
            mcp_app,
            "alert",
            {
                "item": str(item.id),
                "text": "Answer the lake first.",
                "awaits": f"{first.id}/Q1",
            },
            path=STORE_PATH,
        )

        assert result.structuredContent == {"outcome": "written"}
        [(request, _)] = routes.calls
        assert str(request.url) == f"{API_URL}/tools/pilot-store/alerts"
        assert json.loads(request.content) == {
            "item": str(item.id),
            "text": "Answer the lake first.",
            "awaits": f"{first.id}/Q1",
        }
        [alert] = session.scalars(select(SendAlert))
        assert alert.text == "Answer the lake first."

    async def test_a_refusal_is_the_routes_reason(
        self,
        mcp_app: Starlette,
        routes: ApiRoutes,
        session: DbSession,
        container: ServiceContainer,
        project: models.Project,
        environment: Environment,
        brain: models.Session,
    ) -> None:
        item = _registered_document(session, container, project, environment)

        result = await call(
            mcp_app,
            "alert",
            {"item": str(item.id), "awaits": f"{item.id}/Q1"},
            path=STORE_PATH,
        )

        assert routes.calls[-1][1].status_code == 409
        assert error_text(result) == (
            f"Error executing tool alert: Cannot alert on item {item.id} because an"
            " alert gives its `text` and the block it `awaits` together, or neither"
            " to take it off"
        )


ELSEWHERE = "example-elsewhere"


NOTES = "/work/Elsewhere/notes.md"


@pytest.mark.anyio
class TestAddItem:
    async def test_a_prose_item_is_added_through_its_route_with_what_it_was_given(
        self,
        mcp_app: Starlette,
        routes: ApiRoutes,
        session: DbSession,
        brain: models.Session,
    ) -> None:
        result = await call(
            mcp_app,
            "add_item",
            {"item": {"kind": "notice", "title": "The lake", "for": "ada"}},
            meta={TOOL_USE_ID_META: "toolu_07"},
            path=STORE_PATH,
        )

        assert not result.isError
        [(request, answer)] = routes.calls
        assert (request.method, str(request.url)) == (
            "POST",
            f"{API_URL}/tools/pilot-store/items",
        )
        assert json.loads(request.content) == {
            "kind": "notice",
            "title": "The lake",
            "for": "ada",
        }
        assert request.headers["tool-use-id"] == "toolu_07"
        assert answer.status_code == 201
        assert result.structuredContent == answer.json()
        [item] = session.scalars(select(Item)).all()
        assert answer.json()["id"] == str(item.id)
        assert answer.json()["effect"] == "Added · Notice · The lake"

    @pytest.mark.usefixtures("granting")
    async def test_a_work_items_claims_reach_its_route_as_given(
        self, mcp_app: Starlette, routes: ApiRoutes, brain: models.Session
    ) -> None:
        claim = f"{uuid.uuid4()}/A1"
        item = {
            "kind": "work",
            "title": "Rotating the CI token",
            "repo": "example/Example",
            "cwd": "/work/Example",
            "brief": "Rotate the CI token.",
            "claims": [claim],
        }

        result = await call(mcp_app, "add_item", {"item": item}, path=STORE_PATH)

        [(request, answer)] = routes.calls
        assert json.loads(request.content) == item
        assert answer.status_code == 404
        assert error_text(result) == _refusal(routes, "add_item")

    async def test_a_work_items_environment_reaches_its_route_in_place_of_a_repository(
        self, mcp_app: Starlette, routes: ApiRoutes, brain: models.Session
    ) -> None:
        # F86.9. No controller is configured here: the route refuses it.
        item = {
            "kind": "work",
            "title": "Rotating the CI token",
            "environment": "example-example-1a2b3c",
            "cwd": "/work/Example",
            "brief": "Rotate the CI token.",
        }

        result = await call(mcp_app, "add_item", {"item": item}, path=STORE_PATH)

        [(request, answer)] = routes.calls
        assert json.loads(request.content) == item
        assert answer.status_code == 409
        assert error_text(result) == _refusal(routes, "add_item")

    @pytest.mark.parametrize(
        ("item", "sent"),
        [
            (
                {
                    "kind": "card_wait",
                    "title": "SR-4 lands",
                    "cards": ["SR-4"],
                    "states": ["Done", "Won't fix"],
                    "step": "night",
                },
                None,
            ),
            (
                {
                    "kind": "timed_wait",
                    "title": "ESO refreshes",
                    "due_at": "2099-10-25T20:30:00+02:00",
                },
                {
                    "kind": "timed_wait",
                    "title": "ESO refreshes",
                    "due_at": "2099-10-25T20:30:00+02:00",
                },
            ),
        ],
        ids=["card-wait", "timed-wait"],
    )
    async def test_a_wait_is_added_through_its_route_as_given(
        self,
        mcp_app: Starlette,
        routes: ApiRoutes,
        session: DbSession,
        brain: models.Session,
        item: dict[str, Any],
        sent: dict[str, Any] | None,
    ) -> None:
        if "step" in item:
            session.add(
                PlanTask(
                    project_id=brain.project_id,
                    task_id="night",
                    position=1,
                    title="The night shift",
                    status_code=TaskStatus.PENDING,
                )
            )
            session.commit()

        result = await call(mcp_app, "add_item", {"item": item}, path=STORE_PATH)

        assert not result.isError
        [(request, answer)] = routes.calls
        assert json.loads(request.content) == (item if sent is None else sent)
        assert answer.status_code == 201
        assert result.structuredContent == answer.json()
        [added] = session.scalars(select(Item)).all()
        assert added.kind_code == item["kind"]
        assert session.get(models.Wait, added.id) is not None

    @pytest.mark.usefixtures("granting")
    async def test_a_work_items_researches_reach_its_route_as_given(
        self, mcp_app: Starlette, routes: ApiRoutes, brain: models.Session
    ) -> None:
        research = f"{uuid.uuid4()}/D1"
        item = {
            "kind": "work",
            "title": "Checking which hosts take the key",
            "repo": "example/Example",
            "cwd": "/work/Example",
            "brief": "Check which hosts take the new key.",
            "researches": [research],
        }

        result = await call(mcp_app, "add_item", {"item": item}, path=STORE_PATH)

        [(request, answer)] = routes.calls
        assert json.loads(request.content) == item
        assert answer.status_code == 404
        assert error_text(result) == _refusal(routes, "add_item")

    async def test_a_waits_refusal_is_the_routes(
        self, mcp_app: Starlette, routes: ApiRoutes, brain: models.Session
    ) -> None:
        result = await call(
            mcp_app,
            "add_item",
            {
                "item": {
                    "kind": "card_wait",
                    "title": "SR-4 lands",
                    "cards": [],
                    "states": ["Done"],
                }
            },
            path=STORE_PATH,
        )

        assert error_text(result) == _refusal(routes, "add_item")
        assert error_text(result) == (
            "Error executing tool add_item: Cannot add a card_wait item because"
            " its `cards` list is empty"
        )

    @pytest.mark.parametrize(
        ("week", "five_hour", "held"),
        [(0.95, 0.1, "week_halt"), (0.1, 0.8, "five_hour_halt")],
    )
    async def test_a_work_item_held_by_a_usage_halt_is_answered_held(
        self,
        mcp_app: Starlette,
        routes: ApiRoutes,
        session: DbSession,
        brain: models.Session,
        granting: None,
        week: float,
        five_hour: float,
        held: str,
    ) -> None:
        now = datetime.now(UTC)
        reading = UsageReading(taken_at=now, received_at=now, stale=False)
        session.add(reading)
        session.flush()
        session.add_all(
            WindowShare(
                reading_id=reading.id,
                window_code=window,
                share=share,
                resets_at=now + timedelta(days=1),
            )
            for window, share in (
                (UsageWindow.SEVEN_DAY, week),
                (UsageWindow.FIVE_HOUR, five_hour),
            )
        )
        session.commit()
        item = {
            "kind": "work",
            "title": "Rotating the CI token",
            "repo": "example/Example",
            "cwd": "/work/Example",
            "brief": "Rotate the CI token.",
        }

        result = await call(mcp_app, "add_item", {"item": item}, path=STORE_PATH)

        assert not result.isError
        [(_, answer)] = routes.calls
        assert answer.status_code == 201
        assert result.structuredContent == answer.json()
        assert answer.json()["state"] == "held"
        assert answer.json()["held"] == held

    @pytest.mark.parametrize(
        "item",
        [
            {"kind": "opening", "title": "Camp"},
            {"kind": "timed_wait", "title": "Soon", "due_at": "2099-10-25T18:30:00"},
            {"kind": "card_wait", "title": "Soon", "cards": [""], "states": ["Done"]},
            {"kind": "notice", "title": "Camp", "attachments": ["camp.md"]},
            {"kind": "work", "repo": "Example"},
            {"kind": "work", "environment": "example example"},
            {"kind": "work", "environment": "example:/work"},
            {"kind": "work", "title": "Rotating", "claims": ["A1"]},
            {"kind": "work", "title": "Checking", "researches": ["D1"]},
        ],
    )
    async def test_an_item_outside_its_shape_is_refused_without_calling_the_api(
        self,
        mcp_app: Starlette,
        routes: ApiRoutes,
        brain: models.Session,
        item: dict[str, object],
    ) -> None:
        result = await call(mcp_app, "add_item", {"item": item}, path=STORE_PATH)

        assert result.isError
        assert routes.calls == []


@pytest.mark.anyio
class TestAttachOutsideMaterial:
    async def test_the_material_is_copied_through_its_route(
        self,
        mcp_app: Starlette,
        routes: ApiRoutes,
        session: DbSession,
        container: ServiceContainer,
        controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        brain: models.Session,
    ) -> None:
        fake_controller.add_environment(ELSEWHERE)
        fake_controller.put_file(ELSEWHERE, NOTES, b"# Camp notes\n")
        item = _decision(session, container, brain)

        result = await call(
            mcp_app,
            "attach_file",
            {"source": f"{ELSEWHERE}:{NOTES}", "to": str(item.id)},
            path=STORE_PATH,
        )

        assert not result.isError
        [(request, answer)] = routes.calls
        assert str(request.url) == f"{API_URL}/tools/pilot-store/attachments"
        assert json.loads(request.content) == {
            "source": f"{ELSEWHERE}:{NOTES}",
            "to": str(item.id),
        }
        assert answer.status_code == 201
        assert result.structuredContent == answer.json()
        [attachment] = session.scalars(select(Attachment)).all()
        assert answer.json() == {
            "ids": [str(attachment.id)],
            "effect": "Attached · Camp notes",
        }

    async def test_without_to_none_is_sent_and_it_is_the_routes_refusal(
        self, mcp_app: Starlette, routes: ApiRoutes, brain: models.Session
    ) -> None:
        result = await call(
            mcp_app, "attach_file", {"source": f"{ELSEWHERE}:{NOTES}"}, path=STORE_PATH
        )

        [(request, _)] = routes.calls
        assert json.loads(request.content) == {"source": f"{ELSEWHERE}:{NOTES}"}
        assert error_text(result) == _refusal(routes, "attach_file")

    @pytest.mark.parametrize("source", [NOTES, f"{ELSEWHERE}:notes.md", ""])
    async def test_a_source_that_is_no_source_is_refused_without_calling_the_api(
        self,
        mcp_app: Starlette,
        routes: ApiRoutes,
        brain: models.Session,
        source: str,
    ) -> None:
        result = await call(mcp_app, "attach_file", {"source": source}, path=STORE_PATH)

        assert result.isError
        assert routes.calls == []


@pytest.mark.anyio
class TestTheStoresBearer:
    async def test_a_work_items_bearer_is_the_routes_refusal(
        self, mcp_app: Starlette, routes: ApiRoutes, worker: models.Session
    ) -> None:
        result = await call(mcp_app, "finish", {}, path=STORE_PATH)

        assert routes.calls[-1][1].status_code == 403
        assert error_text(result) == (
            "Error executing tool finish: Cannot call pilot-store because session"
            f" {worker.id} is a work session, not a chat's or a job's"
        )
