"""A publication of a transcript, whole or appended, written into the record:
its Launches with their versions, its Prompts with their Hook Runs, its
Compactions and its Calls with their tokens, Tool Calls, Events and Context
Parts (F152.3, F152.4, F152.15; DB decisions 79 and 81, the assertions of DB
Transcripts, Launches and Calls). A Call is written with its caches, its
Transcript with its first and its last Call's time (`TestCaches`;
`design/database/physical-appendix.md`, Derived caches)."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

import pytest
from sqlalchemy import select, update
from sqlalchemy.orm import Session as DbSession

from app.models import (
    Call,
    Compaction,
    CompactionTrigger,
    Component,
    ComponentVersion,
    ContextPart,
    ContextPartKind,
    DenialKind,
    Event,
    EventKind,
    HookRun,
    Launch,
    LaunchComponent,
    MissCause,
    Model,
    Prompt,
    PromptSource,
    StopReason,
    Tool,
    ToolCall,
    Transcript,
)
from app.services.publication_service import PublicationService
from tests.services.publication.support import (
    RECIPES,
    _at,
    _at_time,
    _calls,
    _camp,
    _count,
    _first_launch,
    _grown,
    _second_launch,
)
from tests.support.database import Written, writes
from tests.support.publications import SPAWNING, appended, call, sub_agent, whole
from tests.support.transcripts import CAMP, HAIKU, OPUS, SONNET, STARTED


def _caches(db: DbSession, thread: Transcript) -> list[tuple[Any, ...]]:
    """The caches of each Call of the Transcript, in the file's order: its
    wait, whether it is a rewind, a miss and past the cache's lifetime, and
    the Launch it was made in, by its place among the Launches Pilot
    holds."""
    places = {
        launch_id: place
        for place, launch_id in enumerate(
            db.scalars(select(Launch.id).order_by(Launch.id)), start=1
        )
    }
    return [
        (
            row.waited_seconds,
            row.rewind,
            row.cache_miss,
            row.past_ttl,
            places.get(row.launch_id),
        )
        for row in db.execute(
            select(
                Call.waited_seconds,
                Call.rewind,
                Call.cache_miss,
                Call.past_ttl,
                Call.launch_id,
            )
            .where(Call.transcript_id == thread.id)
            .order_by(Call.position)
        )
    ]


def _call_times(db: DbSession, thread: Transcript) -> tuple[Any, Any]:
    """The Transcript's first and last Call's time, as the record holds
    them."""
    row = db.execute(
        select(Transcript.first_call_at, Transcript.last_call_at).where(
            Transcript.id == thread.id
        )
    ).one()
    return row.first_call_at, row.last_call_at


class TestPublished:
    """What Pilot holds after a transcript's first publication."""

    def test_the_transcript_is_held_as_its_file_stands(
        self, session: DbSession, publications: PublicationService
    ) -> None:
        before = datetime.now(UTC)

        thread = publications.publish(_camp())

        held = session.execute(
            select(
                Transcript.id,
                Transcript.session_id,
                Transcript.agent_id,
                Transcript.working_directory,
                Transcript.file_size,
                Transcript.file_modified_at,
                Transcript.replayed_size,
            )
        ).one()
        assert held == (
            thread.id,
            CAMP,
            None,
            "/work/RecipeBox",
            48_112,
            STARTED + timedelta(minutes=12),
            48_112,
        )
        assert before <= thread.collected_at <= datetime.now(UTC)

    def test_it_is_read_under_the_collectors_version(
        self, session: DbSession, publications: PublicationService
    ) -> None:
        thread = publications.publish(
            _camp(collector={"version": "1.0.0", "released_at": _at(-600)})
        )

        version = session.get_one(ComponentVersion, thread.read_under_id)
        assert (version.component_code, version.version, version.released_at) == (
            "collector",
            "1.0.0",
            STARTED - timedelta(minutes=600),
        )

    def test_its_launches_are_held_in_the_files_order(
        self, session: DbSession, publications: PublicationService
    ) -> None:
        thread = publications.publish(_camp())

        assert session.execute(
            select(Launch.transcript_id, Launch.started_at, Launch.ended_at).order_by(
                Launch.id
            )
        ).all() == [
            (thread.id, STARTED, STARTED + timedelta(minutes=9)),
            (thread.id, STARTED + timedelta(minutes=10), None),
        ]

    def test_a_launch_runs_with_the_versions_the_call_names(
        self, session: DbSession, publications: PublicationService
    ) -> None:
        publications.publish(_camp())

        first, second = session.scalars(select(Launch.id).order_by(Launch.id))
        used = session.execute(
            select(
                LaunchComponent.launch_id,
                LaunchComponent.component_code,
                ComponentVersion.component_code,
                ComponentVersion.version,
            )
            .join(
                ComponentVersion,
                ComponentVersion.id == LaunchComponent.component_version_id,
            )
            .order_by(LaunchComponent.launch_id, LaunchComponent.component_code)
        ).all()
        assert used == [
            (first, "claude-code", "claude-code", "2.1.317"),
            (first, "plugin:dev", "plugin:dev", "0.10.49"),
            (second, "claude-code", "claude-code", "2.1.317"),
            (second, "plugin:dev", "plugin:dev", "0.10.53"),
        ]

    def test_a_version_two_launches_ran_with_is_one_row(
        self, session: DbSession, publications: PublicationService
    ) -> None:
        publications.publish(_camp())

        assert session.execute(
            select(ComponentVersion.component_code, ComponentVersion.version).order_by(
                ComponentVersion.component_code, ComponentVersion.version
            )
        ).all() == [
            ("claude-code", "2.1.317"),
            ("collector", "1.0.0"),
            ("plugin:dev", "0.10.49"),
            ("plugin:dev", "0.10.53"),
        ]

    def test_a_prompt_hangs_on_the_launch_that_received_it(
        self, session: DbSession, publications: PublicationService
    ) -> None:
        thread = publications.publish(_camp())

        first, second = session.scalars(select(Launch.id).order_by(Launch.id))
        assert session.execute(
            select(
                Prompt.transcript_id,
                Prompt.launch_id,
                Prompt.received_at,
                Prompt.source_code,
                Prompt.characters,
            ).order_by(Prompt.id)
        ).all() == [
            (thread.id, first, STARTED, "person", 212),
            (
                thread.id,
                first,
                STARTED + timedelta(minutes=4),
                "task_notification",
                88,
            ),
            (thread.id, second, STARTED + timedelta(minutes=10), "person", 31),
        ]

    def test_a_hook_run_hangs_on_the_prompt_whose_run_it_ended(
        self, session: DbSession, publications: PublicationService
    ) -> None:
        publications.publish(_camp())

        opening = session.scalars(select(Prompt.id).order_by(Prompt.id)).first()
        assert session.execute(
            select(
                HookRun.prompt_id,
                HookRun.command,
                HookRun.duration_ms,
                HookRun.failed,
                HookRun.prevented_end,
            ).order_by(HookRun.id)
        ).all() == [
            (opening, "signal_activity.sh", 151, False, False),
            (opening, "hold_open.sh", 40, False, True),
        ]

    def test_its_compactions_are_held(
        self, session: DbSession, publications: PublicationService
    ) -> None:
        thread = publications.publish(_camp())

        assert session.execute(
            select(
                Compaction.transcript_id,
                Compaction.at,
                Compaction.trigger_code,
                Compaction.tokens_before,
                Compaction.tokens_after,
                Compaction.duration_ms,
            )
        ).all() == [
            (thread.id, STARTED + timedelta(minutes=8), "auto", 160_000, 21_000, 5_200)
        ]

    def test_its_calls_stand_at_their_place_in_the_file(
        self, session: DbSession, publications: PublicationService
    ) -> None:
        thread = publications.publish(_camp())

        assert session.execute(
            select(
                Call.transcript_id, Call.message_id, Call.position, Call.completed_at
            ).order_by(Call.position)
        ).all() == [
            (thread.id, f"msg_{place:04}", place, STARTED + timedelta(minutes=place))
            for place in (1, 2, 3, 4)
        ]

    def test_a_call_names_its_prompt_its_predecessor_and_its_compaction(
        self, session: DbSession, publications: PublicationService
    ) -> None:
        publications.publish(_camp())

        prompts = list(session.scalars(select(Prompt.id).order_by(Prompt.id)))
        crossed = session.scalars(select(Compaction.id)).one()
        calls = dict(session.execute(select(Call.position, Call.id)).all())
        assert session.execute(
            select(
                Call.position, Call.prompt_id, Call.predecessor_id, Call.compaction_id
            ).order_by(Call.position)
        ).all() == [
            (1, prompts[0], None, None),
            (2, prompts[0], calls[1], None),
            (3, prompts[1], calls[2], crossed),
            (4, prompts[2], calls[3], None),
        ]

    def test_a_call_holds_its_tokens_by_kind_and_none_where_the_call_counts_none(
        self, session: DbSession, publications: PublicationService
    ) -> None:
        publications.publish(_camp())

        assert session.execute(
            select(
                Call.input_tokens,
                Call.cache_write_5m_tokens,
                Call.cache_write_1h_tokens,
                Call.cache_read_tokens,
                Call.output_tokens,
                Call.thinking_tokens,
            )
            .where(Call.position.in_([2, 3]))
            .order_by(Call.position)
        ).all() == [
            (1_204, 0, 3_310, 48_112, 2_870, 640),
            (90, 12_000, 0, 0, 4_096, None),
        ]

    def test_a_call_holds_its_context_and_its_cost_at_the_prices_in_force(
        self, session: DbSession, publications: PublicationService
    ) -> None:
        publications.publish(_camp())

        # The second at claude-opus-4-5's rates, the third at
        # claude-haiku-4-5-20251001's.
        assert session.execute(
            select(Call.context_tokens, Call.cost)
            .where(Call.position.in_([2, 3]))
            .order_by(Call.position)
        ).all() == [(52_626, Decimal("0.134926")), (12_090, Decimal("0.03557"))]

    def test_a_model_first_met_is_priced_as_the_newest_of_its_family(
        self, session: DbSession, publications: PublicationService
    ) -> None:
        tokens = {"input": 1_000_000, "output": 100_000}
        calls = [call(1, model="claude-opus-9", tokens=tokens)]

        publications.publish(_camp(calls=calls, compactions=[]))

        assert session.execute(
            select(Model.code, Model.priced_as_code)
            .where(Model.code.in_(["claude-opus-9", OPUS]))
            .order_by(Model.code)
        ).all() == [(OPUS, None), ("claude-opus-9", "claude-opus-5-5")]
        # At claude-opus-5-5's rates: $4 and $20 a million.
        assert session.scalars(select(Call.cost)).all() == [Decimal("6")]

    def test_a_model_asked_for_and_first_met_is_priced_as_its_familys_newest(
        self, session: DbSession, publications: PublicationService
    ) -> None:
        publications.publish(_camp())

        assert session.scalars(
            select(Model.priced_as_code).where(Model.code == SONNET)
        ).all() == ["claude-sonnet-5-5"]

    def test_a_call_of_a_model_no_price_covers_has_no_cost(
        self, session: DbSession, publications: PublicationService
    ) -> None:
        calls = [call(1, model="pantry-1")]

        publications.publish(_camp(calls=calls, compactions=[]))

        assert session.execute(
            select(Call.cost, Model.priced_as_code).join(
                Model, Model.code == Call.model_code
            )
        ).all() == [(None, None)]

    def test_a_call_holds_what_was_asked_and_how_it_ended(
        self, session: DbSession, publications: PublicationService
    ) -> None:
        publications.publish(_camp())

        facts = select(
            Call.sent_at,
            Call.model_code,
            Call.requested_model_code,
            Call.effort,
            Call.stop_reason_code,
            Call.miss_cause_code,
            Call.attributed_skill,
            Call.attributed_plugin,
        )
        assert session.execute(facts.where(Call.position == 1)).one() == (
            STARTED,
            OPUS,
            None,
            None,
            None,
            None,
            None,
            None,
        )
        assert session.execute(facts.where(Call.position == 2)).one()[3] == "high"
        assert session.execute(facts.where(Call.position == 3)).one() == (
            None,
            HAIKU,
            SONNET,
            None,
            "max_tokens",
            "compaction",
            "recipe-scaling",
            "kitchen",
        )

    def test_a_tool_call_hangs_on_the_call_that_requested_it(
        self, session: DbSession, publications: PublicationService
    ) -> None:
        thread = publications.publish(_camp())

        assert session.execute(
            select(
                Call.position,
                ToolCall.transcript_id,
                ToolCall.tool_use_id,
                ToolCall.tool_code,
                ToolCall.first_argument,
            )
            .join(Call, Call.id == ToolCall.call_id)
            .order_by(ToolCall.id)
        ).all() == [
            (1, thread.id, "toolu_0001", "Bash", "ls recipes"),
            (2, thread.id, "toolu_0002", "mcp__pantry__find_items", "flour"),
            (2, thread.id, SPAWNING, "Agent", RECIPES),
            (3, thread.id, "toolu_0003", "Bash", "pytest tests/scaling"),
            (3, thread.id, "toolu_0004", "Bash", "git commit -m scaling"),
            (4, thread.id, "toolu_0005", "Bash", "ls recipes"),
        ]

    def test_a_tool_call_holds_when_it_ran_and_how_it_ended(
        self, session: DbSession, publications: PublicationService
    ) -> None:
        publications.publish(_camp())

        facts = select(
            ToolCall.requested_at,
            ToolCall.returned_at,
            ToolCall.failed,
            ToolCall.exit_code,
            ToolCall.interrupted,
            ToolCall.denial_kind_code,
            ToolCall.result_characters,
            ToolCall.saved_characters,
        )

        def held(tool_use_id: str) -> tuple[Any, ...]:
            return tuple(
                session.execute(facts.where(ToolCall.tool_use_id == tool_use_id)).one()
            )

        def at(minutes: int, seconds: int = 0) -> datetime:
            return STARTED + timedelta(minutes=minutes, seconds=seconds)

        assert held("toolu_0001") == (
            at(1),
            at(1, 4),
            False,
            None,
            False,
            None,
            1_180,
            None,
        )
        assert held("toolu_0003") == (
            at(3),
            at(3, 4),
            True,
            1,
            False,
            None,
            2_000,
            412_000,
        )
        assert held("toolu_0004") == (
            at(4),
            at(4, 4),
            True,
            None,
            False,
            "hook",
            96,
            None,
        )
        assert held("toolu_0005") == (
            at(5),
            None,
            False,
            None,
            True,
            None,
            None,
            None,
        )

    def test_an_event_marks_its_call_in_the_files_order(
        self, session: DbSession, publications: PublicationService
    ) -> None:
        publications.publish(_camp())

        assert session.execute(
            select(Call.position, Event.kind_code, Event.at, Event.detail)
            .join(Call, Call.id == Event.call_id)
            .order_by(Event.id)
        ).all() == [
            (2, "api_error", STARTED + timedelta(minutes=2, seconds=11), "529"),
            (2, "api_retry", STARTED + timedelta(minutes=2, seconds=19), None),
            (4, "interrupt", STARTED + timedelta(minutes=11), None),
        ]

    def test_a_context_part_hangs_on_the_call_that_first_carried_it(
        self, session: DbSession, publications: PublicationService
    ) -> None:
        publications.publish(_camp())

        assert session.execute(
            select(
                Call.position,
                ContextPart.kind_code,
                ContextPart.name,
                ContextPart.characters,
            )
            .join(Call, Call.id == ContextPart.call_id)
            .order_by(ContextPart.id)
        ).all() == [
            (1, "system_prompt", None, 9_100),
            (1, "tool_schemas", None, 45_300),
            (1, "instruction_file", "CLAUDE.md", 2_400),
            (3, "skill_body", "recipe-scaling", 11_800),
        ]

    @pytest.mark.parametrize(
        ("entity", "codes"),
        [
            (Component, ["claude-code", "collector", "plugin:dev"]),
            (CompactionTrigger, ["auto"]),
            (
                ContextPartKind,
                ["instruction_file", "skill_body", "system_prompt", "tool_schemas"],
            ),
            (DenialKind, ["hook"]),
            (EventKind, ["api_error", "api_retry", "interrupt"]),
            (MissCause, ["compaction"]),
            (Model, [SONNET]),
            (PromptSource, ["person", "task_notification"]),
            (StopReason, ["max_tokens"]),
            (Tool, ["Agent", "Bash", "mcp__pantry__find_items"]),
        ],
    )
    def test_a_reference_code_pilot_has_not_met_is_written_named_by_its_code(
        self,
        session: DbSession,
        publications: PublicationService,
        entity: Any,
        codes: list[str],
    ) -> None:
        # The Models the price file names are held before any publication.
        rows = select(entity.code, entity.name).order_by(entity.code)
        held = session.execute(rows).all()

        publications.publish(_camp())

        assert session.execute(rows).all() == sorted(
            [*map(tuple, held), *((code, code) for code in codes)]
        )

    def test_a_reference_code_pilot_has_met_is_left_as_it_stands(
        self, session: DbSession, publications: PublicationService
    ) -> None:
        session.execute(update(Model).where(Model.code == OPUS).values(name="Opus 4.5"))

        publications.publish(_camp())

        assert session.execute(
            select(Model.code, Model.name)
            .where(Model.code.in_([HAIKU, OPUS, SONNET]))
            .order_by(Model.code)
        ).all() == [
            (HAIKU, HAIKU),
            (OPUS, "Opus 4.5"),
            (SONNET, SONNET),
        ]

    def test_a_tool_is_written_with_the_mcp_server_it_is_of(
        self, session: DbSession, publications: PublicationService
    ) -> None:
        publications.publish(_camp())

        assert session.execute(
            select(Tool.code, Tool.mcp_server).order_by(Tool.code)
        ).all() == [
            ("Agent", None),
            ("Bash", None),
            ("mcp__pantry__find_items", "pantry"),
        ]

    def test_an_event_kind_is_written_with_whether_it_is_an_error(
        self, session: DbSession, publications: PublicationService
    ) -> None:
        publications.publish(_camp())

        assert session.execute(
            select(EventKind.code, EventKind.is_error).order_by(EventKind.code)
        ).all() == [("api_error", True), ("api_retry", False), ("interrupt", False)]

    def test_a_tool_and_an_event_kind_pilot_has_met_are_left_as_they_stand(
        self, session: DbSession, publications: PublicationService
    ) -> None:
        session.add_all(
            [
                Tool(code="Bash", name="Shell", mcp_server="shell"),
                EventKind(code="api_retry", name="Retry", is_error=True),
            ]
        )
        session.flush()

        publications.publish(_camp())

        assert session.execute(
            select(Tool.name, Tool.mcp_server).where(Tool.code == "Bash")
        ).one() == ("Shell", "shell")
        assert session.execute(
            select(EventKind.name, EventKind.is_error).where(
                EventKind.code == "api_retry"
            )
        ).one() == ("Retry", True)

    def test_a_transcript_with_nothing_in_it_is_held(
        self, session: DbSession, publications: PublicationService
    ) -> None:
        publications.publish(whole())

        assert _count(session, Transcript) == 1
        assert _count(session, Launch) == 0
        assert _count(session, Call) == 0


class TestCaches:
    """A Call is written with its derived caches and its Transcript with its
    first and its last Call's time (DB decision 79.14;
    `design/database/physical-appendix.md`, Derived caches)."""

    def test_each_call_is_written_with_its_caches(
        self, session: DbSession, publications: PublicationService
    ) -> None:
        """The third Call's context is under nine tenths of what the second
        left: its chain crossed a compaction, and it missed no cache (DB
        546)."""
        thread = publications.publish(_camp())

        assert _caches(session, thread) == [
            (None, False, False, False, 1),
            (60.0, False, False, False, 1),
            (60.0, False, False, False, 1),
            (60.0, False, False, False, 2),
        ]

    def test_a_wait_past_the_caches_lifetime_a_rewind_and_a_miss_are_told(
        self, session: DbSession, publications: PublicationService
    ) -> None:
        """The third Call goes back to the first, 69 minutes after it
        completed, and reads nothing of the hour's cache it left."""
        back = call(
            3,
            predecessor="msg_0001",
            sent_at=_at(70),
            completed_at=_at(71),
            tokens={"input": 1_204, "cache_write_1h": 52_000, "output": 2_870},
        )

        thread = publications.publish(
            _camp(calls=[call(1), call(2, predecessor="msg_0001"), back])
        )

        assert _caches(session, thread) == [
            (None, False, False, False, None),
            (60.0, False, False, False, None),
            (69 * 60.0, True, True, True, None),
        ]

    def test_an_appended_calls_predecessor_before_its_boundary_is_read(
        self, session: DbSession, publications: PublicationService
    ) -> None:
        thread = publications.publish(_camp())
        back = call(
            5,
            prompt=3,
            predecessor="msg_0002",
            sent_at=(STARTED + timedelta(minutes=4, seconds=30)).isoformat(),
        )

        with writes(session) as wrote:
            publications.publish(_grown(call=5, calls=[back]))

        assert _caches(session, thread)[4] == (150.0, True, False, False, 2)
        assert wrote == {
            "transcripts": Written(updated=1),
            "calls": Written(inserted=1),
        }

    def test_a_call_named_again_whose_predecessor_moved_holds_its_caches_anew(
        self, session: DbSession, publications: PublicationService
    ) -> None:
        thread = publications.publish(_camp())
        calls = _calls()
        calls[3] = calls[3] | {"predecessor": "msg_0001"}

        publications.publish(_camp(calls=calls))

        assert _caches(session, thread)[3] == (180.0, True, False, False, 2)

    def test_a_transcript_holds_its_first_and_its_last_calls_time(
        self, session: DbSession, publications: PublicationService
    ) -> None:
        thread = publications.publish(_camp())

        assert _call_times(session, thread) == (_at_time(1), _at_time(4))

    def test_a_transcript_with_no_call_holds_neither(
        self, session: DbSession, publications: PublicationService
    ) -> None:
        thread = publications.publish(_camp())
        held = _call_times(session, thread)

        publications.publish(_camp(calls=[]))

        assert held != (None, None)
        assert _call_times(session, thread) == (None, None)

    def test_an_appended_call_moves_its_last_calls_time_alone(
        self, session: DbSession, publications: PublicationService
    ) -> None:
        thread = publications.publish(_camp())

        publications.publish(_grown())

        assert _call_times(session, thread) == (_at_time(1), _at_time(5))

    def test_an_appended_call_that_carries_no_call_moves_neither(
        self, session: DbSession, publications: PublicationService
    ) -> None:
        thread = publications.publish(_camp())

        publications.publish(_grown(call=5, calls=[]))

        assert _call_times(session, thread) == (_at_time(1), _at_time(4))

    def test_an_appended_call_from_the_files_first_call_on_sets_both(
        self, session: DbSession, publications: PublicationService
    ) -> None:
        thread = publications.publish(_camp(calls=[]))

        publications.publish(
            appended(
                launch=2,
                prompt=4,
                compaction=2,
                launches=[_second_launch(prompts=[])],
                calls=[call(1, prompt=1), call(2, prompt=3, predecessor="msg_0001")],
            )
        )

        assert _call_times(session, thread) == (_at_time(1), _at_time(2))

    def test_an_appended_call_reads_the_first_calls_time_a_transcript_lacks(
        self, session: DbSession, publications: PublicationService
    ) -> None:
        """A server from before these times wrote the Transcript and its
        Calls."""
        thread = publications.publish(_camp())
        thread.first_call_at = thread.last_call_at = None
        session.flush()

        publications.publish(_grown())

        assert _call_times(session, thread) == (_at_time(1), _at_time(5))

    def test_a_sub_agents_calls_are_made_in_the_main_threads_launch_that_holds_them(
        self, session: DbSession, publications: PublicationService
    ) -> None:
        """DB 543: the first Launch ended nine minutes in, and the second
        began a minute later."""
        publications.publish(_camp())

        thread = publications.publish(
            sub_agent(
                calls=[
                    call(1, completed_at=_at(3)),
                    call(
                        2, completed_at=(STARTED + timedelta(seconds=570)).isoformat()
                    ),
                    call(3, completed_at=_at(12)),
                ]
            )
        )

        assert [launch for *_, launch in _caches(session, thread)] == [1, None, 2]

    def test_a_main_thread_published_later_holds_its_sub_agents_calls(
        self, session: DbSession, publications: PublicationService
    ) -> None:
        thread = publications.publish(
            sub_agent(
                calls=[call(1, completed_at=_at(3)), call(2, completed_at=_at(12))]
            )
        )
        before = _caches(session, thread)

        with writes(session) as wrote:
            publications.publish(_camp())

        assert [launch for *_, launch in before] == [None, None]
        assert [launch for *_, launch in _caches(session, thread)] == [1, 2]
        assert wrote["calls"] == Written(inserted=4, updated=2)

    def test_a_main_thread_named_again_leaves_its_sub_agents_calls_as_they_are(
        self, session: DbSession, publications: PublicationService
    ) -> None:
        publications.publish(_camp())
        publications.publish(sub_agent(calls=[call(1, completed_at=_at(3))]))

        with writes(session) as wrote:
            publications.publish(_camp())

        assert wrote == {"transcripts": Written(updated=1)}

    def test_a_launch_the_main_thread_no_longer_names_leaves_its_sub_agents_calls(
        self, session: DbSession, publications: PublicationService
    ) -> None:
        """F152.17: the Launch goes, and the Call it held is in none."""
        publications.publish(_camp())
        thread = publications.publish(
            sub_agent(
                calls=[call(1, completed_at=_at(3)), call(2, completed_at=_at(12))]
            )
        )

        publications.publish(_camp(launches=[_first_launch()], calls=_calls()[:3]))

        assert [launch for *_, launch in _caches(session, thread)] == [1, None]

    def test_a_launch_that_ended_later_holds_the_sub_agents_calls_up_to_its_end(
        self, session: DbSession, publications: PublicationService
    ) -> None:
        publications.publish(_camp(launches=[_first_launch()], calls=_calls()[:3]))
        thread = publications.publish(sub_agent(calls=[call(1, completed_at=_at(12))]))
        before = _caches(session, thread)

        publications.publish(
            _camp(launches=[_first_launch(ended_at=_at(15))], calls=_calls()[:3])
        )

        assert [launch for *_, launch in before] == [None]
        assert [launch for *_, launch in _caches(session, thread)] == [1]
