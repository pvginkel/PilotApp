"""The helpers the publication's tests share."""

from datetime import datetime, timedelta
from typing import Any

from pilot_collection.publication import PublicationSchema
from sqlalchemy import func, select
from sqlalchemy.orm import Session as DbSession

from app.models import (
    Call,
    Compaction,
    ContextPart,
    Event,
    HookRun,
    Launch,
    Prompt,
    ToolCall,
    Transcript,
)
from tests.support.publications import (
    SPAWNING,
    appended,
    call,
    compaction,
    context_part,
    event,
    hook_run,
    launch,
    prompt,
    tool_call,
    whole,
)
from tests.support.transcripts import HAIKU, SONNET, STARTED

CLAUDE_CODE = {"component": "claude-code", "version": "2.1.317"}


DEEPER = "c81d5e02f7a9b3d64"


"""Claude Code's id of a second invented sub-agent."""


RECIPES = "Find where the recipes are scaled"


LOGGER = "app.services.publication_facts"


def _at(minutes: int) -> str:
    return (STARTED + timedelta(minutes=minutes)).isoformat()


def _first_launch(**overrides: Any) -> dict[str, Any]:
    """The Launch the conversation began under: two Prompts, the first with
    two Hook Runs."""
    values: dict[str, Any] = {
        "ended_at": _at(9),
        "components": [CLAUDE_CODE, {"component": "plugin:dev", "version": "0.10.49"}],
        "prompts": [
            prompt(
                hook_runs=[
                    hook_run(),
                    hook_run(
                        command="hold_open.sh", duration_ms=40, prevented_end=True
                    ),
                ]
            ),
            prompt(received_at=_at(4), source="task_notification", characters=88),
        ],
    }
    return launch(**values | overrides)


def _second_launch(**overrides: Any) -> dict[str, Any]:
    """The Launch that resumed it, under a newer plugin, still running."""
    values: dict[str, Any] = {
        "started_at": _at(10),
        "components": [CLAUDE_CODE, {"component": "plugin:dev", "version": "0.10.53"}],
        "prompts": [prompt(received_at=_at(10), characters=31)],
    }
    return launch(**values | overrides)


def _calls() -> list[dict[str, Any]]:
    """Four Calls: the third after the Compaction, a miss answered by the
    model that was not asked for and cut off at the output cap.

    The first carries the context a Launch opens with. The second asks an
    MCP tool and starts the sub-agent, and meets an API error and its retry.
    The third runs a failing command whose output was saved and one a hook
    blocked. The fourth's command the person interrupted."""
    return [
        call(
            1,
            prompt=1,
            sent_at=_at(0),
            tool_calls=[tool_call(1)],
            context_parts=[
                context_part(),
                context_part(kind="tool_schemas", characters=45_300),
                context_part(
                    kind="instruction_file", name="CLAUDE.md", characters=2_400
                ),
            ],
        ),
        call(
            2,
            prompt=1,
            predecessor="msg_0001",
            thinking_tokens=640,
            effort="high",
            tool_calls=[
                tool_call(
                    2,
                    tool="mcp__pantry__find_items",
                    mcp_server="pantry",
                    first_argument="flour",
                ),
                tool_call(
                    31, tool="Agent", first_argument=RECIPES, result_characters=640
                ),
            ],
            events=[
                event(),
                event(
                    kind="api_retry",
                    is_error=False,
                    at=(STARTED + timedelta(minutes=2, seconds=19)).isoformat(),
                    detail=None,
                ),
            ],
        ),
        call(
            3,
            tool_calls=[
                tool_call(
                    3,
                    first_argument="pytest tests/scaling",
                    failed=True,
                    exit_code=1,
                    result_characters=2_000,
                    saved_characters=412_000,
                ),
                tool_call(
                    4,
                    first_argument="git commit -m scaling",
                    failed=True,
                    denial_kind="hook",
                    result_characters=96,
                ),
            ],
            context_parts=[
                context_part(
                    kind="skill_body", name="recipe-scaling", characters=11_800
                )
            ],
            prompt=2,
            predecessor="msg_0002",
            compaction=1,
            model=HAIKU,
            requested_model=SONNET,
            stop_reason="max_tokens",
            miss_cause="compaction",
            attributed_skill="recipe-scaling",
            attributed_plugin="kitchen",
            tokens={"input": 90, "cache_write_5m": 12_000, "output": 4_096},
        ),
        call(
            4,
            prompt=3,
            predecessor="msg_0003",
            tool_calls=[
                tool_call(5, interrupted=True, returned_at=None, result_characters=None)
            ],
            events=[event(kind="interrupt", is_error=False, at=_at(11), detail=None)],
        ),
    ]


def _camp(**overrides: Any) -> PublicationSchema:
    """The main thread's publication: two Launches, three Prompts, a
    Compaction and four Calls, with what each Call did."""
    values: dict[str, Any] = {
        "launches": [_first_launch(), _second_launch()],
        "compactions": [compaction(tokens_after=21_000, duration_ms=5_200)],
        "calls": _calls(),
    }
    return whole(**values | overrides)


def _grown(**overrides: Any) -> PublicationSchema:
    """The main thread's appended publication once its file grew: from its
    fourth Call on, the last Pilot holds, with a fifth after it, under the
    Launch that resumed it and none of that Launch's Prompts."""
    values: dict[str, Any] = {
        "call": 4,
        "launch": 2,
        "prompt": 4,
        "compaction": 2,
        "launches": [_second_launch(prompts=[])],
        "calls": [_calls()[3], call(5, prompt=3, predecessor="msg_0004")],
    }
    return appended(**values | overrides)


def _count(db: DbSession, entity: type) -> int:
    return db.scalar(select(func.count()).select_from(entity)) or 0


def _ids(db: DbSession) -> dict[str, list[Any]]:
    """The id of every row a transcript's publication writes, by table, in
    its rows' order."""
    return {
        entity.__tablename__: list(db.scalars(select(entity.id).order_by(entity.id)))
        for entity in (
            Transcript,
            Launch,
            Prompt,
            HookRun,
            Compaction,
            Call,
            ToolCall,
            Event,
            ContextPart,
        )
    }


def _tool_call_id(db: DbSession, tool_use_id: str = SPAWNING) -> int:
    """The id of the one Tool Call of that name Pilot holds."""
    return db.scalars(
        select(ToolCall.id).where(ToolCall.tool_use_id == tool_use_id)
    ).one()


def _spawned_by(db: DbSession, thread: Transcript) -> int | None:
    """The Tool Call the thread is joined to as its spawning call."""
    return db.scalars(
        select(Transcript.spawned_by_id).where(Transcript.id == thread.id)
    ).one()


def _at_time(minutes: int) -> datetime:
    return STARTED + timedelta(minutes=minutes)


def _ran(db: DbSession) -> list[tuple[Any, int | None]]:
    """The Session and the Turn each Launch Pilot holds stands under, in the
    Launches' order."""
    return [
        (row.session_id, row.turn_seq)
        for row in db.execute(
            select(Launch.session_id, Launch.turn_seq).order_by(Launch.id)
        )
    ]
