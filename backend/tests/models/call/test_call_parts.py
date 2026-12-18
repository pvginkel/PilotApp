"""Tool Call, Event and Context Part: what a row must hold (DB Calls, with its reference entities and its assertions)."""

from datetime import timedelta

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app.models import (
    Call,
    CommandClass,
    ComponentVersion,
    ContextPart,
    ContextPartKind,
    DenialKind,
    Event,
    EventKind,
    Tool,
    ToolCall,
    ToolEffectKind,
    Transcript,
)
from tests.models.call.support import _count
from tests.support import labels, transcripts
from tests.support.database import violated_constraint
from tests.support.transcripts import STARTED, SUB_AGENT


class TestToolCall:
    def test_a_tool_call_holds_what_its_publication_gave(
        self, session: DbSession, request_: Call
    ) -> None:
        transcripts.reference(
            session, Tool, "mcp__tracker__get_issues", mcp_server="tracker"
        )
        transcripts.reference(session, DenialKind, "rule")
        plain = transcripts.tool_call(session, request_)
        full = transcripts.tool_call(
            session,
            request_,
            tool_use_id="toolu_0002",
            tool_code="mcp__tracker__get_issues",
            first_argument="project: RB",
            returned_at=request_.completed_at + timedelta(seconds=4),
            failed=True,
            exit_code=2,
            interrupted=True,
            denial_kind_code="rule",
            result_characters=1_800,
            saved_characters=64_000,
        )
        session.expire_all()

        assert (plain.tool_code, plain.tool_use_id) == ("Bash", "toolu_0001")
        assert (plain.first_argument, plain.returned_at) == (None, None)
        assert (plain.failed, plain.interrupted) == (False, False)
        assert (plain.exit_code, plain.denial_kind_code) == (None, None)
        assert (plain.result_characters, plain.saved_characters) == (None, None)
        assert full.first_argument == "project: RB"
        assert full.returned_at == request_.completed_at + timedelta(seconds=4)
        assert (full.failed, full.exit_code, full.interrupted) == (True, 2, True)
        assert full.denial_kind_code == "rule"
        assert (full.result_characters, full.saved_characters) == (1_800, 64_000)
        assert session.get_one(Tool, full.tool_code).mcp_server == "tracker"

    def test_its_tool_use_id_is_unique_in_its_transcript(
        self, session: DbSession, thread: Transcript, request_: Call
    ) -> None:
        transcripts.tool_call(session, request_)
        later = transcripts.call(session, thread, 2)
        session.add(_tool_call(later))

        assert (
            violated_constraint(session) == "tool_calls_transcript_id_tool_use_id_key"
        )

    def test_another_transcript_holds_the_same_tool_use_id(
        self, session: DbSession, other: Transcript, request_: Call
    ) -> None:
        transcripts.tool_call(session, request_)
        transcripts.tool_call(session, transcripts.call(session, other, 1))

        assert _count(session, ToolCall) == 2

    def test_the_transcript_it_carries_is_its_calls(
        self, session: DbSession, other: Transcript, request_: Call
    ) -> None:
        session.add(_tool_call(request_, transcript_id=other.id))

        assert violated_constraint(session) == "tool_calls_transcript_id_call_id_fkey"

    @pytest.mark.parametrize(
        ("column", "constraint"),
        [
            ("tool_code", "tool_calls_tool_code_fkey"),
            ("denial_kind_code", "tool_calls_denial_kind_code_fkey"),
            ("command_class_code", "tool_calls_command_class_code_fkey"),
            ("effect_kind_code", "tool_calls_effect_kind_code_fkey"),
        ],
    )
    def test_what_classifies_it_is_held(
        self, session: DbSession, request_: Call, column: str, constraint: str
    ) -> None:
        requested = transcripts.tool_call(session, request_)
        setattr(requested, column, "other")

        assert violated_constraint(session) == constraint

    def test_it_holds_its_labels(self, session: DbSession, request_: Call) -> None:
        labels.declared(session, CommandClass, "timer")
        labels.declared(session, ToolEffectKind, "order_placed")
        requested = transcripts.tool_call(
            session,
            request_,
            command_class_code="timer",
            effect_kind_code="order_placed",
            effect_subject="ORD-12",
        )
        session.expire(requested)

        assert (
            requested.command_class_code,
            requested.effect_kind_code,
            requested.effect_subject,
        ) == ("timer", "order_placed", "ORD-12")

    def test_one_that_changed_nothing_outside_holds_no_effect(
        self, session: DbSession, request_: Call
    ) -> None:
        requested = transcripts.tool_call(session, request_)
        session.expire(requested)

        assert (
            requested.command_class_code,
            requested.effect_kind_code,
            requested.effect_subject,
        ) == (None, None, None)

    def test_a_subject_is_of_a_change_it_made(
        self, session: DbSession, request_: Call
    ) -> None:
        session.add(_tool_call(request_, effect_subject="ORD-12"))

        assert violated_constraint(session) == "ck_tool_calls_effect_subject"

    def test_an_exit_code_is_held_where_it_was_not_zero(
        self, session: DbSession, request_: Call
    ) -> None:
        session.add(_tool_call(request_, exit_code=0))

        assert violated_constraint(session) == "ck_tool_calls_exit_code"

    def test_one_a_hook_denied_is_failed(
        self, session: DbSession, request_: Call
    ) -> None:
        """DB 587."""
        transcripts.reference(session, DenialKind, "hook")
        denied = transcripts.tool_call(
            session, request_, denial_kind_code="hook", failed=True
        )
        denied.failed = False

        assert violated_constraint(session) == "ck_tool_calls_denied_by_hook"

    @pytest.mark.parametrize("column", ["result_characters", "saved_characters"])
    def test_its_sizes_are_never_negative(
        self, session: DbSession, request_: Call, column: str
    ) -> None:
        session.add(_tool_call(request_, **{column: -1}))

        assert violated_constraint(session) == "ck_tool_calls_characters"

    def test_it_goes_with_its_call(
        self, session: DbSession, thread: Transcript, request_: Call
    ) -> None:
        kept = transcripts.tool_call(
            session, transcripts.call(session, thread, 2), tool_use_id="toolu_0002"
        )
        transcripts.tool_call(session, request_)
        session.expunge_all()

        session.execute(Call.__table__.delete().where(Call.id == request_.id))

        assert session.scalars(select(ToolCall.id)).all() == [kept.id]

    def test_a_sub_agent_whose_spawning_call_goes_stays_with_none(
        self,
        session: DbSession,
        collector: ComponentVersion,
        thread: Transcript,
        request_: Call,
    ) -> None:
        spawning = transcripts.tool_call(session, request_)
        sub_agent = transcripts.transcript(
            session,
            collector,
            agent_id=SUB_AGENT,
            main_id=thread.id,
            spawned_by_id=spawning.id,
        )
        session.expunge_all()

        session.execute(Call.__table__.delete().where(Call.id == request_.id))

        kept = session.get_one(Transcript, sub_agent.id)
        assert (kept.main_id, kept.spawned_by_id) == (thread.id, None)


def _tool_call(request: Call, **overrides: object) -> ToolCall:
    """A call of `Bash` the Call requested, not yet added."""
    values: dict[str, object] = {
        "transcript_id": request.transcript_id,
        "call_id": request.id,
        "tool_use_id": "toolu_0001",
        "tool_code": "Bash",
        "requested_at": request.completed_at,
        "failed": False,
        "interrupted": False,
    }
    values.update(overrides)
    return ToolCall(**values)


class TestEvent:
    def test_a_call_is_marked_by_its_events(
        self, session: DbSession, request_: Call
    ) -> None:
        transcripts.reference(session, EventKind, "api_error", is_error=True)
        transcripts.reference(session, EventKind, "interrupt", is_error=False)
        session.add_all(
            [
                Event(
                    call_id=request_.id,
                    kind_code="api_error",
                    at=request_.completed_at,
                    detail="529",
                ),
                Event(
                    call_id=request_.id,
                    kind_code="interrupt",
                    at=request_.completed_at + timedelta(seconds=30),
                ),
            ]
        )
        session.flush()

        events = session.execute(
            select(Event.kind_code, Event.detail, EventKind.is_error)
            .join(EventKind, EventKind.code == Event.kind_code)
            .where(Event.call_id == request_.id)
            .order_by(Event.at)
        ).all()
        assert events == [("api_error", "529", True), ("interrupt", None, False)]

    def test_one_the_collector_read_is_no_label(
        self, session: DbSession, request_: Call
    ) -> None:
        transcripts.reference(session, EventKind, "api_error", is_error=True)
        event = Event(call_id=request_.id, kind_code="api_error", at=STARTED)
        session.add(event)
        session.flush()
        session.expire(event)

        assert event.labelled is False

    def test_one_the_labeller_marked_is_told_apart_from_the_collectors(
        self, session: DbSession, request_: Call
    ) -> None:
        """Slice 047's I2: the record itself tells a label from a fact."""
        transcripts.reference(session, EventKind, "api_error", is_error=True)
        labels.declared(session, EventKind, "burnt", is_error=False)
        session.add_all(
            [
                Event(call_id=request_.id, kind_code="api_error", at=STARTED),
                Event(
                    call_id=request_.id,
                    kind_code="burnt",
                    at=STARTED,
                    detail="the sauce",
                    labelled=True,
                ),
            ]
        )
        session.flush()

        marked = session.execute(
            select(Event.kind_code, Event.labelled)
            .where(Event.call_id == request_.id)
            .order_by(Event.id)
        ).all()
        assert marked == [("api_error", False), ("burnt", True)]

    def test_it_is_classified_by_an_event_kind(
        self, session: DbSession, request_: Call
    ) -> None:
        session.add(
            Event(call_id=request_.id, kind_code="other", at=request_.completed_at)
        )

        assert violated_constraint(session) == "events_kind_code_fkey"

    def test_it_marks_a_call(self, session: DbSession) -> None:
        transcripts.reference(session, EventKind, "api_error", is_error=True)
        session.add(Event(call_id=404, kind_code="api_error", at=STARTED))

        assert violated_constraint(session) == "events_call_id_fkey"

    @pytest.mark.parametrize(
        "kind",
        [
            "compaction",
            "rewind",
            "cache_miss",
            "past_ttl",
            "model_fallback",
            "max_tokens",
            "refusal",
            "output_saved",
            "denied",
            "hook_error",
        ],
    )
    def test_an_occurrence_another_entity_records_is_no_event(
        self, session: DbSession, request_: Call, kind: str
    ) -> None:
        """DB 560."""
        transcripts.reference(session, EventKind, kind, is_error=False)
        session.add(Event(call_id=request_.id, kind_code=kind, at=STARTED))

        assert violated_constraint(session) == "ck_events_kind"

    def test_it_goes_with_its_call(self, session: DbSession, request_: Call) -> None:
        transcripts.reference(session, EventKind, "api_retry", is_error=False)
        session.add(Event(call_id=request_.id, kind_code="api_retry", at=STARTED))
        session.flush()
        session.expunge_all()

        session.execute(Call.__table__.delete().where(Call.id == request_.id))

        assert _count(session, Event) == 0


class TestContextPart:
    def test_a_call_first_carries_its_context_parts(
        self, session: DbSession, request_: Call
    ) -> None:
        for kind in ("system_prompt", "skill_body"):
            transcripts.reference(session, ContextPartKind, kind)
        session.add_all(
            [
                ContextPart(
                    call_id=request_.id, kind_code="system_prompt", characters=9_000
                ),
                ContextPart(
                    call_id=request_.id,
                    kind_code="skill_body",
                    name="garden:planting",
                    characters=0,
                ),
            ]
        )
        session.flush()

        parts = session.execute(
            select(ContextPart.kind_code, ContextPart.name, ContextPart.characters)
            .where(ContextPart.call_id == request_.id)
            .order_by(ContextPart.id)
        ).all()
        assert parts == [
            ("system_prompt", None, 9_000),
            ("skill_body", "garden:planting", 0),
        ]

    def test_one_the_collector_read_is_no_label(
        self, session: DbSession, request_: Call
    ) -> None:
        transcripts.reference(session, ContextPartKind, "system_prompt")
        part = ContextPart(
            call_id=request_.id, kind_code="system_prompt", characters=9_000
        )
        session.add(part)
        session.flush()
        session.expire(part)

        assert part.labelled is False

    def test_one_the_labeller_gave_is_told_apart_from_the_collectors(
        self, session: DbSession, request_: Call
    ) -> None:
        """Slice 047's I2: the record itself tells a label from a fact."""
        transcripts.reference(session, ContextPartKind, "prompt")
        labels.declared(session, ContextPartKind, "recipe_card")
        session.add_all(
            [
                ContextPart(call_id=request_.id, kind_code="prompt", characters=1_800),
                ContextPart(
                    call_id=request_.id,
                    kind_code="recipe_card",
                    name="Soup",
                    characters=600,
                    labelled=True,
                ),
            ]
        )
        session.flush()

        marked = session.execute(
            select(ContextPart.kind_code, ContextPart.labelled)
            .where(ContextPart.call_id == request_.id)
            .order_by(ContextPart.id)
        ).all()
        assert marked == [("prompt", False), ("recipe_card", True)]

    def test_it_is_classified_by_a_context_part_kind(
        self, session: DbSession, request_: Call
    ) -> None:
        session.add(ContextPart(call_id=request_.id, kind_code="other", characters=1))

        assert violated_constraint(session) == "context_parts_kind_code_fkey"

    def test_it_is_first_carried_by_a_call(self, session: DbSession) -> None:
        transcripts.reference(session, ContextPartKind, "system_prompt")
        session.add(ContextPart(call_id=404, kind_code="system_prompt", characters=1))

        assert violated_constraint(session) == "context_parts_call_id_fkey"

    def test_its_length_is_never_negative(
        self, session: DbSession, request_: Call
    ) -> None:
        transcripts.reference(session, ContextPartKind, "system_prompt")
        session.add(
            ContextPart(call_id=request_.id, kind_code="system_prompt", characters=-1)
        )

        assert violated_constraint(session) == "ck_context_parts_characters"

    def test_it_goes_with_its_call(self, session: DbSession, request_: Call) -> None:
        transcripts.reference(session, ContextPartKind, "system_prompt")
        session.add(
            ContextPart(call_id=request_.id, kind_code="system_prompt", characters=1)
        )
        session.flush()
        session.expunge_all()

        session.execute(Call.__table__.delete().where(Call.id == request_.id))

        assert _count(session, ContextPart) == 0
