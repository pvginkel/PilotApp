"""The conversations a conversation in the reader names (F165.2, F165.4): its
own name, as the rows and the items name it; a sub-agent's, the one that
started it, with the call that did; and at a tool call that started a
sub-agent, that sub-agent's conversation.

The record is `tests.support.dashboard.record`'s: the work item's thread
holds three Calls, the first with a tool call, and its sub-agent one.
"""

from datetime import timedelta
from typing import Any

import pytest
from pilot_collection.reading import ReadingSchema
from pilot_scenario import SCENARIO
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app.dashboard.reader import Batch, ReaderService, StartedBy
from app.dashboard.readings import ReadingsService
from app.models import Project, ToolCall, Transcript, User
from app.models import Session as WorkSession
from app.schemas.dashboard_items import ReaderToolCallBlockSchema
from app.services.container import ServiceContainer
from tests.support import transcripts
from tests.support.dashboard import Record, record
from tests.support.fake_collector import ServedFakeCollector
from tests.support.transcripts import CAMP, OTHER, STARTED, SUB_AGENT

AT = STARTED + timedelta(minutes=1)

NESTED = "b7c2d15f3e8a4960c"
"""Claude Code's id of a sub-agent the sub-agent started."""


@pytest.fixture
def worked(
    session: DbSession, person: User, project: Project, project_session: WorkSession
) -> Record:
    return record(session, person, project, project_session)


@pytest.fixture
def service(
    container: ServiceContainer, readings_service: ReadingsService
) -> ReaderService:
    return container.reader_service()


def _asked(
    tool_use_id: str, started: str | None = None, tool: str = "Agent"
) -> dict[str, Any]:
    return {
        "kind": "tool_call",
        "at": AT,
        "tool_use_id": tool_use_id,
        "tool": tool,
        "input": {"description": "Find the servings"},
        "started": started,
        "result": None,
    }


def _read(
    service: ReaderService,
    collector: ServedFakeCollector,
    thread: Transcript,
    *sent: dict[str, Any],
) -> Batch:
    """The thread's batch, its first Call's reading putting out `sent`."""
    collector.serve(
        ReadingSchema.model_validate(
            {
                "session_id": thread.session_id,
                "agent_id": thread.agent_id,
                "file_size": 48_112,
                "file_modified_at": STARTED + timedelta(minutes=12),
                "calls": [{"message_id": "msg_0001", "received": [], "sent": sent}],
                "after": [],
            }
        )
    )
    return service.batch("t=all", thread.id)


def _conversations(found: Batch) -> list[Any]:
    """The conversation each tool call of the batch's first call started."""
    return [
        shown.block.conversation
        for shown in found.calls[0].sent
        if isinstance(shown.block, ReaderToolCallBlockSchema)
    ]


def _started(db: DbSession, thread: Transcript, by: Any) -> ToolCall:
    """The first tool call of the Call `by` made the one that started
    `thread`, as a publication joins them."""
    call = db.scalars(select(ToolCall).where(ToolCall.call_id == by.id)).one()
    thread.spawned_by_tool_use_id = call.tool_use_id
    thread.spawned_by_id = call.id
    db.flush()
    return call


def _nested(db: DbSession, worked: Record) -> Transcript:
    """A sub-agent the record's sub-agent started, by a tool call of its one
    Call."""
    call = transcripts.tool_call(db, worked.calls[3], tool_use_id="toolu_0003")
    return transcripts.transcript(
        db,
        transcripts.component_version(db, version="1.0.1"),
        session_id=CAMP,
        agent_id=NESTED,
        main_id=worked.thread.id,
        agent_type="Explore",
        spawned_by_id=call.id,
        spawned_by_tool_use_id=call.tool_use_id,
    )


class TestItsName:
    def test_each_conversation_is_named_as_its_row_is(
        self,
        service: ReaderService,
        session: DbSession,
        worked: Record,
        readings_service: ReadingsService,
    ) -> None:
        worked.sub_agent.description = "Find the servings"
        session.flush()

        assert [
            service.batch("t=all", thread.id).head.label
            for thread in (worked.thread, worked.sub_agent, worked.loose)
        ] == ["Work", "Explore · Find the servings", "Main thread"]

    def test_one_gone_from_the_home_has_its_name_and_what_started_it(
        self,
        service: ReaderService,
        session: DbSession,
        worked: Record,
        fake_collector: ServedFakeCollector,
    ) -> None:
        _started(session, worked.sub_agent, worked.calls[0])

        head = service.batch("t=all", worked.sub_agent.id).head

        assert (head.status, head.label) == ("gone", "Explore")
        assert head.started_by == StartedBy(
            worked.thread.id, "Work", worked.calls[0].id
        )


class TestWhatStartedIt:
    def test_a_sub_agents_names_the_conversation_and_the_call(
        self,
        service: ReaderService,
        session: DbSession,
        worked: Record,
        fake_collector: ServedFakeCollector,
    ) -> None:
        _started(session, worked.sub_agent, worked.calls[1])

        found = _read(service, fake_collector, worked.sub_agent)

        assert found.head.started_by == StartedBy(
            worked.thread.id, "Work", worked.calls[1].id
        )

    def test_a_nested_ones_is_the_sub_agent_that_started_it(
        self,
        service: ReaderService,
        session: DbSession,
        worked: Record,
        fake_collector: ServedFakeCollector,
    ) -> None:
        nested = _nested(session, worked)

        found = _read(service, fake_collector, nested)

        assert found.head.started_by == StartedBy(
            worked.sub_agent.id, "Explore", worked.calls[3].id
        )

    def test_one_that_names_no_call_names_its_main_thread_alone(
        self,
        service: ReaderService,
        worked: Record,
        fake_collector: ServedFakeCollector,
    ) -> None:
        found = _read(service, fake_collector, worked.sub_agent)

        assert found.head.started_by == StartedBy(worked.thread.id, "Work", None)

    def test_one_whose_call_the_record_does_not_hold_names_none(
        self,
        service: ReaderService,
        session: DbSession,
        worked: Record,
        fake_collector: ServedFakeCollector,
    ) -> None:
        """The call can be another sub-agent's, not published yet."""
        worked.sub_agent.spawned_by_tool_use_id = "toolu_0099"
        session.flush()

        found = _read(service, fake_collector, worked.sub_agent)

        assert found.head.started_by is None

    def test_nothing_started_a_main_thread(
        self,
        service: ReaderService,
        worked: Record,
        fake_collector: ServedFakeCollector,
    ) -> None:
        found = _read(service, fake_collector, worked.thread)

        assert found.head.started_by is None


class TestWhatACallStarted:
    def test_the_sub_agent_its_result_names(
        self,
        service: ReaderService,
        worked: Record,
        fake_collector: ServedFakeCollector,
    ) -> None:
        """The reading's `started` alone ties the two: the sub-agent's own
        record names no call."""
        found = _read(
            service,
            fake_collector,
            worked.thread,
            _asked("toolu_0001", started=SUB_AGENT),
            _asked("toolu_0002", tool="Read"),
        )

        assert _conversations(found) == [worked.sub_agent.id, None]

    def test_the_sub_agent_that_names_the_call_while_it_has_no_result(
        self,
        service: ReaderService,
        session: DbSession,
        worked: Record,
        fake_collector: ServedFakeCollector,
    ) -> None:
        _started(session, worked.sub_agent, worked.calls[0])

        found = _read(
            service,
            fake_collector,
            worked.thread,
            _asked("toolu_0001"),
            _asked("toolu_0002"),
        )

        assert _conversations(found) == [worked.sub_agent.id, None]

    def test_a_sub_agents_call_starts_the_nested_one(
        self,
        service: ReaderService,
        session: DbSession,
        worked: Record,
        fake_collector: ServedFakeCollector,
    ) -> None:
        nested = _nested(session, worked)

        found = _read(
            service, fake_collector, worked.sub_agent, _asked("toolu_0003", NESTED)
        )

        assert _conversations(found) == [nested.id]

    def test_none_where_the_record_holds_no_such_thread_of_the_conversation(
        self,
        service: ReaderService,
        session: DbSession,
        worked: Record,
        fake_collector: ServedFakeCollector,
    ) -> None:
        """One not published yet, and another conversation's."""
        worked.sub_agent.session_id = OTHER
        worked.sub_agent.main_id = worked.loose.id
        session.flush()

        found = _read(
            service,
            fake_collector,
            worked.thread,
            _asked("toolu_0001", started=NESTED),
            _asked("toolu_0002", started=SUB_AGENT),
        )

        assert _conversations(found) == [None, None]


@pytest.mark.usefixtures("service_user")
class TestTheScenario:
    def test_its_sub_agent_and_the_call_that_started_it_name_each_other(
        self,
        container: ServiceContainer,
        service: ReaderService,
        project: Project,
    ) -> None:
        halving, counting, _ = container.scenario_service().load(
            SCENARIO, {"recipe-box": project.id}
        )

        main = service.batch("t=all", halving.id)
        started = service.batch("t=all", counting.id)

        by = [
            (call.call, shown.block.conversation)
            for call in main.calls
            for shown in call.sent
            if isinstance(shown.block, ReaderToolCallBlockSchema)
            and shown.block.conversation is not None
        ]
        assert started.head.started_by is not None
        assert by == [(started.head.started_by.call, counting.id)]
        assert started.head.started_by.conversation == halving.id
        assert (
            started.head.started_by.label
            == main.head.label
            == "Halve the stew · Scale the recipes"
        )
