"""`pilot-store`'s tools (F86) driven through a real MCP client to the API's
routes: each one REST call under the caller's bearer as it came, its answer the
route's, and the route's refusal the tool's error, its reason whole. Here
`answer`, `mark`, `cancel_ask`, `stop_work`, `finish` and `ask_writer`."""

import json
import uuid
from datetime import UTC, datetime

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession
from starlette.applications import Starlette

from app import models
from app.models import Block, Chat, Environment, Turn, WriterQuestion
from app.models.reference import (
    AnswerChannel,
    ChatKind,
    ProjectState,
    SessionState,
    TurnCause,
)
from app.services.container import ServiceContainer
from app.services.session_record_service import read_records
from pilot_mcp.server import STORE_PATH
from pilot_mcp.tools import TOOL_USE_ID_META
from tests.pilot_mcp.tools.support import (
    _decision,
    _job,
    _refusal,
    _registered_document,
)
from tests.support.pilot_mcp import API_URL, ApiRoutes, call, error_text

pytestmark = pytest.mark.usefixtures("store")


CAMP_PLAN = """---
title: Camp plan
---

```decision id=D1
options:
  - Dome
  - Tunnel
recommend: Dome
```

```decision id=D2
options:
  - Lake
  - Forest
recommend: Lake
```
"""


def _effect(session: DbSession, brain: models.Session) -> dict[str, object]:
    """The payload of the brain's one record, its call's effect."""
    [record] = read_records(session, brain.id, limit=10)
    payload: dict[str, object] = record.record.payload
    return payload


@pytest.mark.anyio
class TestAnswer:
    @pytest.mark.usefixtures("placing")
    async def test_the_answer_is_recorded_for_the_person_through_its_route(
        self,
        mcp_app: Starlette,
        routes: ApiRoutes,
        session: DbSession,
        container: ServiceContainer,
        person: models.User,
        brain: models.Session,
    ) -> None:
        item = _decision(session, container, brain)

        result = await call(
            mcp_app,
            "answer",
            {
                "block": f"{item.id}/D1",
                "value": "Dome",
                "for": person.handle,
                "note": "The dome, it stands up in five minutes.",
            },
            meta={TOOL_USE_ID_META: "toolu_01"},
            path=STORE_PATH,
        )

        assert not result.isError
        assert result.structuredContent == {"effect": "Answered · D1 · Which tent?"}
        [(request, _)] = routes.calls
        assert str(request.url) == f"{API_URL}/tools/pilot-store/answers"
        assert json.loads(request.content) == {
            "block": f"{item.id}/D1",
            "value": "Dome",
            "for": "ada",
            "note": "The dome, it stands up in five minutes.",
        }
        assert request.headers["tool-use-id"] == "toolu_01"
        block = session.scalars(select(Block).where(Block.document_id == item.id)).one()
        assert (block.answer, block.answered_by_user_id, block.via_code) == (
            "Dome",
            person.id,
            AnswerChannel.CHAT,
        )
        assert _effect(session, brain)["toolUseId"] == "toolu_01"

    async def test_a_block_that_is_no_blocks_id_is_refused_without_calling_the_api(
        self, mcp_app: Starlette, routes: ApiRoutes, brain: models.Session
    ) -> None:
        result = await call(
            mcp_app,
            "answer",
            {"block": "D1", "value": "Dome", "for": "ada"},
            path=STORE_PATH,
        )

        assert "String should match pattern" in error_text(result)
        assert routes.calls == []

    async def test_the_routes_refusal_is_the_tools_error_its_reason_whole(
        self,
        mcp_app: Starlette,
        routes: ApiRoutes,
        session: DbSession,
        container: ServiceContainer,
        brain: models.Session,
    ) -> None:
        item = _decision(session, container, brain)

        result = await call(
            mcp_app,
            "answer",
            {"block": f"{item.id}/D1", "value": "Dome", "for": "nobody"},
            path=STORE_PATH,
        )

        assert error_text(result) == _refusal(routes, "answer")
        assert error_text(result) == (
            "Error executing tool answer: Person nobody was not found"
        )

    async def test_in_a_drafts_definition_chat_the_drafts_ask_is_answered(
        self,
        mcp_app: Starlette,
        routes: ApiRoutes,
        session: DbSession,
        container: ServiceContainer,
        person: models.User,
        brain: models.Session,
    ) -> None:
        project = session.get_one(models.Project, brain.project_id)
        draft = container.document_service().bear_draft(
            project, "---\ntitle: Camp\n---\n\n```question id=Q1\n```\n"
        )
        session.add(
            Chat(
                id=brain.id,
                project_id=project.id,
                session_kind_code="chat",
                kind_code=ChatKind.DEFINITION,
            )
        )
        session.commit()

        result = await call(
            mcp_app,
            "answer",
            {"block": "project.md/Q1", "value": "The lake", "for": person.handle},
            path=STORE_PATH,
        )

        assert not result.isError
        assert result.structuredContent == {"effect": "Answered · Q1 · Camp"}
        block = session.scalars(
            select(Block).where(Block.document_id == draft.id)
        ).one()
        assert (block.answer, block.via_code) == ("The lake", AnswerChannel.CHAT)

    async def test_another_files_block_is_refused_without_calling_the_api(
        self, mcp_app: Starlette, routes: ApiRoutes, brain: models.Session
    ) -> None:
        result = await call(
            mcp_app,
            "answer",
            {"block": "handbook.md/Q1", "value": "Yes", "for": "ada"},
            path=STORE_PATH,
        )

        assert "String should match pattern" in error_text(result)
        assert routes.calls == []


@pytest.mark.anyio
class TestMark:
    @pytest.mark.usefixtures("placing")
    async def test_done_is_marked_for_the_person(
        self,
        mcp_app: Starlette,
        routes: ApiRoutes,
        session: DbSession,
        container: ServiceContainer,
        person: models.User,
        brain: models.Session,
    ) -> None:
        project = session.get_one(models.Project, brain.project_id)
        item = container.document_service().bear_item(
            project, "document", "Camp plan", brain, CAMP_PLAN
        )
        session.commit()

        result = await call(
            mcp_app,
            "mark",
            {"item": str(item.id), "mark": "done", "for": person.handle},
            path=STORE_PATH,
        )

        assert result.structuredContent == {"effect": "Marked done · Camp plan"}
        [(request, _)] = routes.calls
        assert json.loads(request.content) == {
            "item": str(item.id),
            "mark": "done",
            "for": "ada",
        }
        session.refresh(item)
        assert item.done_by_user_id == person.id

    async def test_done_on_one_action_is_recorded_for_the_person_by_its_block(
        self,
        mcp_app: Starlette,
        routes: ApiRoutes,
        session: DbSession,
        container: ServiceContainer,
        person: models.User,
        brain: models.Session,
    ) -> None:
        project = session.get_one(models.Project, brain.project_id)
        item = container.document_service().bear_item(
            project,
            "document",
            "Camp chores",
            brain,
            "```action id=A1\n```\n\n```action id=A2\n```\n",
        )
        session.commit()
        sent = {
            "block": f"{item.id}/A1",
            "mark": "done",
            "for": person.handle,
            "note": "Pitched it this morning.",
        }

        result = await call(mcp_app, "mark", sent, path=STORE_PATH)

        assert result.structuredContent == {"effect": "Marked done · A1 · Camp chores"}
        [(request, _)] = routes.calls
        assert json.loads(request.content) == sent
        session.expire_all()
        done, other = session.scalars(
            select(Block).where(Block.document_id == item.id).order_by(Block.position)
        )
        assert (done.answered_by_user_id, done.via_code, done.note) == (
            person.id,
            AnswerChannel.CHAT,
            "Pitched it this morning.",
        )
        assert (done.done_at is None, other.done_at) == (False, None)

    async def test_with_neither_an_item_nor_a_block_it_says_what_it_takes(
        self,
        mcp_app: Starlette,
        routes: ApiRoutes,
        person: models.User,
        brain: models.Session,
    ) -> None:
        result = await call(
            mcp_app, "mark", {"mark": "done", "for": person.handle}, path=STORE_PATH
        )

        [(request, _)] = routes.calls
        assert json.loads(request.content) == {"mark": "done", "for": "ada"}
        assert error_text(result) == (
            "Error executing tool mark: Cannot mark done because a mark is on an"
            " `item` or on one action's `block`, and the call names neither"
        )

    async def test_a_waits_close_sends_its_note(
        self,
        mcp_app: Starlette,
        routes: ApiRoutes,
        session: DbSession,
        container: ServiceContainer,
        brain: models.Session,
    ) -> None:
        project = session.get_one(models.Project, brain.project_id)
        item = container.wait_service().add_card_wait(
            project, brain, "SR-4 lands", ["SR-4"], ["Done"], None
        )
        session.commit()
        note = "SR-4 read Done at 01:14; the card pass goes on"

        result = await call(
            mcp_app,
            "mark",
            {"item": str(item.id), "mark": "done", "note": note},
            path=STORE_PATH,
        )

        assert result.structuredContent == {"effect": "Marked done · SR-4 lands"}
        [(request, _)] = routes.calls
        assert json.loads(request.content) == {
            "item": str(item.id),
            "mark": "done",
            "note": note,
        }
        session.expire_all()
        assert session.get_one(models.Wait, item.id).done_note == note

    async def test_without_for_none_is_sent_and_read_is_the_routes_refusal(
        self,
        mcp_app: Starlette,
        routes: ApiRoutes,
        session: DbSession,
        container: ServiceContainer,
        brain: models.Session,
    ) -> None:
        item = _decision(session, container, brain)

        result = await call(
            mcp_app, "mark", {"item": str(item.id), "mark": "read"}, path=STORE_PATH
        )

        [(request, _)] = routes.calls
        assert json.loads(request.content) == {"item": str(item.id), "mark": "read"}
        assert error_text(result) == (
            f"Error executing tool mark: Cannot mark item {item.id} read because"
            " Pilot's own mark is Done, on a document it settled whole: Read and"
            " Reviewed are a person's, named by `for`"
        )


@pytest.mark.anyio
class TestCancelAsk:
    async def test_the_ask_is_called_off_for_the_person_through_its_route(
        self,
        mcp_app: Starlette,
        routes: ApiRoutes,
        session: DbSession,
        container: ServiceContainer,
        person: models.User,
        brain: models.Session,
    ) -> None:
        item = _decision(session, container, brain)

        result = await call(
            mcp_app,
            "cancel_ask",
            {"item": str(item.id), "for": person.handle},
            meta={TOOL_USE_ID_META: "toolu_01"},
            path=STORE_PATH,
        )

        assert not result.isError
        assert result.structuredContent == {"effect": "Cancelled · Which tent?"}
        [(request, _)] = routes.calls
        assert str(request.url) == f"{API_URL}/tools/pilot-store/cancellations"
        assert json.loads(request.content) == {"item": str(item.id), "for": "ada"}
        assert request.headers["tool-use-id"] == "toolu_01"
        session.refresh(item)
        assert (item.done_cause_code, item.done_by_user_id) == ("cancelled", person.id)
        assert _effect(session, brain)["toolUseId"] == "toolu_01"

    async def test_without_for_it_is_refused_without_calling_the_api(
        self,
        mcp_app: Starlette,
        routes: ApiRoutes,
        session: DbSession,
        container: ServiceContainer,
        brain: models.Session,
    ) -> None:
        item = _decision(session, container, brain)

        result = await call(
            mcp_app, "cancel_ask", {"item": str(item.id)}, path=STORE_PATH
        )

        assert "Field required" in error_text(result)
        assert routes.calls == []

    async def test_the_routes_refusal_is_the_tools_error_its_reason_whole(
        self,
        mcp_app: Starlette,
        routes: ApiRoutes,
        session: DbSession,
        container: ServiceContainer,
        person: models.User,
        brain: models.Session,
    ) -> None:
        project = session.get_one(models.Project, brain.project_id)
        notice = container.document_service().bear_item(
            project, "notice", "The lake is open", brain, "# The lake is open\n"
        )
        session.commit()

        result = await call(
            mcp_app,
            "cancel_ask",
            {"item": str(notice.id), "for": person.handle},
            path=STORE_PATH,
        )

        assert error_text(result) == _refusal(routes, "cancel_ask")
        assert error_text(result).endswith(
            "because a notice asks nothing, and takes its Read"
        )


@pytest.mark.anyio
class TestStopWork:
    async def test_a_work_items_session_is_stopped_by_pilot(
        self,
        mcp_app: Starlette,
        routes: ApiRoutes,
        session: DbSession,
        container: ServiceContainer,
        project: models.Project,
        brain: models.Session,
    ) -> None:
        run = models.Session(
            project_id=project.id,
            kind_code="work",
            cwd="/work/Example",
            token_hash="2" * 64,
            state_code=SessionState.HELD,
            turns=1,
            turn_started_at=datetime.now(UTC),
        )
        session.add(run)
        session.flush()
        session.add(
            Turn(
                session_id=run.id,
                seq=1,
                message="Go.",
                started_at=datetime.now(UTC),
                cause_code=TurnCause.BRIEF,
            )
        )
        container.record_service().place_work(project, run, "Pitching the tent")
        session.commit()

        result = await call(
            mcp_app, "stop_work", {"item": str(run.id)}, path=STORE_PATH
        )

        assert result.structuredContent == {"effect": "Stopped · Pitching the tent"}
        [(request, _)] = routes.calls
        assert json.loads(request.content) == {"item": str(run.id)}
        session.refresh(run)
        assert run.state_code == SessionState.STOPPED
        assert session.get_one(models.Item, run.id).done_at is None

    async def test_with_a_reason_the_work_item_is_closed_for_good(
        self,
        mcp_app: Starlette,
        routes: ApiRoutes,
        session: DbSession,
        container: ServiceContainer,
        project: models.Project,
        brain: models.Session,
    ) -> None:
        run = models.Session(
            project_id=project.id,
            kind_code="work",
            cwd="/work/Example",
            token_hash="2" * 64,
            state_code=SessionState.STOPPED,
            turns=1,
            turn_started_at=datetime.now(UTC),
        )
        session.add(run)
        session.flush()
        session.add(
            Turn(
                session_id=run.id,
                seq=1,
                message="Go.",
                started_at=datetime.now(UTC),
                cause_code=TurnCause.BRIEF,
            )
        )
        container.record_service().place_work(project, run, "Pitching the tent")
        session.commit()
        reason = "Replaced by the pitching that takes the groundsheet in"

        result = await call(
            mcp_app,
            "stop_work",
            {"item": str(run.id), "reason": reason},
            path=STORE_PATH,
        )

        assert result.structuredContent == {"effect": "Closed · Pitching the tent"}
        [(request, _)] = routes.calls
        assert json.loads(request.content) == {"item": str(run.id), "reason": reason}
        item = session.get_one(models.Item, run.id, populate_existing=True)
        assert item.done_cause_code == "cancelled"
        assert session.get_one(models.Work, run.id).done_note == reason

    async def test_an_empty_reason_is_refused_before_the_api(
        self,
        mcp_app: Starlette,
        routes: ApiRoutes,
        brain: models.Session,
    ) -> None:
        result = await call(
            mcp_app,
            "stop_work",
            {"item": str(uuid.uuid4()), "reason": ""},
            path=STORE_PATH,
        )

        assert result.isError
        assert routes.calls == []


@pytest.mark.anyio
class TestFinish:
    async def test_the_project_is_finished_by_pilot(
        self,
        mcp_app: Starlette,
        routes: ApiRoutes,
        session: DbSession,
        project: models.Project,
        brain: models.Session,
    ) -> None:
        project.state_code = ProjectState.OPEN
        project.slug = "camp"
        project.name = "Camp"
        session.commit()

        result = await call(mcp_app, "finish", {}, path=STORE_PATH)

        assert result.structuredContent == {"effect": "Finished · Camp"}
        [(request, _)] = routes.calls
        assert str(request.url) == f"{API_URL}/tools/pilot-store/finish"
        assert json.loads(request.content) == {"archive": False}
        session.refresh(project)
        assert (project.state_code, project.archived) == (ProjectState.FINISHED, False)

    async def test_with_archive_the_project_is_finished_and_archived(
        self,
        mcp_app: Starlette,
        routes: ApiRoutes,
        session: DbSession,
        project: models.Project,
        brain: models.Session,
    ) -> None:
        project.state_code = ProjectState.OPEN
        project.slug = "camp"
        project.name = "Camp"
        session.commit()

        result = await call(mcp_app, "finish", {"archive": True}, path=STORE_PATH)

        assert result.structuredContent == {"effect": "Finished and archived · Camp"}
        [(request, _)] = routes.calls
        assert json.loads(request.content) == {"archive": True}
        session.refresh(project)
        assert (project.state_code, project.archived) == (ProjectState.FINISHED, True)

    async def test_an_unattended_project_is_archived_with_it_without_archive(
        self,
        mcp_app: Starlette,
        routes: ApiRoutes,
        session: DbSession,
        project: models.Project,
        brain: models.Session,
    ) -> None:
        project.state_code = ProjectState.OPEN
        project.slug = "camp"
        project.name = "Camp"
        project.unattended = True
        session.commit()

        result = await call(mcp_app, "finish", {}, path=STORE_PATH)

        assert result.structuredContent == {"effect": "Finished and archived · Camp"}
        [(request, _)] = routes.calls
        assert json.loads(request.content) == {"archive": False}
        session.refresh(project)
        assert (project.state_code, project.archived) == (ProjectState.FINISHED, True)


@pytest.mark.anyio
class TestAskWriter:
    async def test_a_jobs_question_is_recorded_and_answers_the_blocks_asked(
        self,
        mcp_app: Starlette,
        routes: ApiRoutes,
        session: DbSession,
        container: ServiceContainer,
        project: models.Project,
        environment: Environment,
    ) -> None:
        item = _registered_document(session, container, project, environment)
        job = _job(session, container, project, environment)

        result = await call(
            mcp_app,
            "ask_writer",
            {"block": f"{item.id}/Q2", "question": "Which lake?"},
            path=STORE_PATH,
        )

        assert result.structuredContent == {"blocks": ["Q2"]}
        [(request, _)] = routes.calls
        assert str(request.url) == f"{API_URL}/tools/pilot-store/writer-questions"
        # The block's id names its document (R8).
        assert json.loads(request.content) == {
            "block": f"{item.id}/Q2",
            "question": "Which lake?",
        }
        [question] = session.scalars(select(WriterQuestion))
        assert question.question == "Which lake?"
        assert read_records(session, job.id, limit=10) == []

    async def test_a_chats_question_is_the_routes_refusal(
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
            "ask_writer",
            {"block": f"{item.id}/Q2", "question": "Which lake?"},
            path=STORE_PATH,
        )

        assert routes.calls[-1][1].status_code == 403
        assert error_text(result) == (
            f"Error executing tool ask_writer: Cannot ask the writer about block"
            f" {item.id}/Q2 because session {brain.id} is a chat session: the"
            " pre-ruling pass, a job's, asks"
        )
