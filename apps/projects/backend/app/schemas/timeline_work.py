"""Schemas for a work item's status, as its line and head show it (F26,
F12): its Session's state with why a start is held or it stopped, its
current line, the time it still takes with its figures, the job its Retry
placed, and one of Pilot's jobs on an item."""

import uuid
from datetime import datetime
from enum import StrEnum
from typing import Any, Literal

from pydantic import BaseModel, Field

from app.models.reference import SessionState
from app.schemas.links import EnvironmentNameSchema
from app.schemas.pilot_work import ProgressStepSchema
from app.schemas.timeline_parts import UserSchema


class HeldReason(StrEnum):
    """Why the gate holds a start (design 2 §13.4, §13.5; F26.1, F143.4,
    F59.2, F135.1, F135.4, F144.2; DB 183, 266, 282): a work item's the
    week's or the five-hour usage halt, its project paused, a job's or a
    Chat's the store's update, the controller unreachable, a work item's no
    slot free, a job's another job of its project before it, or a work item's
    another run on its conversation until that run's turn ends. Read at
    display, never stored (decision 53)."""

    WEEK_HALT = "week_halt"
    FIVE_HOUR_HALT = "five_hour_halt"
    PAUSED = "paused"
    STORE_UPDATE = "store_update"
    CONTROLLER_UNREACHABLE = "controller_unreachable"
    SLOT = "slot"
    QUEUE = "queue"
    CONVERSATION = "conversation"


class LongerThanUsual(StrEnum):
    """Why a running work item's badge is the alert's (F156.7). Read at
    display, never stored (F156.10)."""

    OUTRUN = "outrun"
    """A running step has run longer than every one of the last timings it
    is read against: no time left is given."""
    MARKED = "marked"
    """The workflow marked a running step, which has outrun nothing: the
    time left stands as the estimate gives it, none where there is no
    estimate."""


class StopCause(StrEnum):
    """Why a work item stopped when no person did. A stop made elsewhere, its
    environment stopped under its turn (design 2 §9.6; F71): it settled
    `stopped`, it settled `deleting`, the controller has it no longer, or it
    settled `error`; the `server` record that ended the turn holds it. A
    usage halt's hard stop, its nudge owed (F135.6; DB 269): the halt that
    holds it, the week's or the five-hour's, or neither once both lifted,
    read at display (decision 66). A job's stop by Pilot at the store's
    update, derived from its stop (F144.4; DB 280)."""

    ENVIRONMENT_STOPPED = "environment_stopped"
    ENVIRONMENT_DELETING = "environment_deleting"
    ENVIRONMENT_GONE = "environment_gone"
    ENVIRONMENT_ERROR = "environment_error"
    WEEK_HALT = "week_halt"
    FIVE_HOUR_HALT = "five_hour_halt"
    USAGE_LIMIT = "usage_limit"
    STORE_UPDATE = "store_update"


class LimitWait(StrEnum):
    """What the nudge of a run that a usage limit cut off waits for by the
    clock, no usage halt of Pilot's covering the limit (D381). Read at
    display, never stored."""

    RESET = "reset"
    """The reset its `halted:` line named; the nudge goes a minute after it."""
    RETRY = "retry"
    """The next try, an hour after its turn's end: its line named no reset
    that could be read, or one its last nudge had waited for already."""


class LimitWaitSchema(BaseModel):
    """What an idle work item's nudge waits for by the clock."""

    kind: LimitWait = Field(
        description=(
            "Which time `at` is: `reset`, the usage limit's reset as the run "
            "named it; `retry`, the next try of a run that knows no reset to "
            "wait for"
        )
    )
    at: datetime = Field(
        description="The reset's time, or the next try's",
        examples=["2026-12-24T10:00:00Z"],
    )


class LineStepSchema(BaseModel):
    """The latest tool call of a current line."""

    tool: str | None = Field(description="The call's `name`", examples=["Read"])
    input: Any = Field(
        description=(
            "The call's `input`, as the line has it; null while it streams in, "
            "before the call's line"
        ),
        examples=[{"file_path": "/work/Camp/plan.json"}],
    )


class LineAgentSchema(BaseModel):
    """The sub-agent a current line waits on, from its `Task` call."""

    type: str | None = Field(
        description="The call's `subagent_type`", examples=["Explore"]
    )
    description: str | None = Field(
        description="The call's `description`", examples=["Survey the tent makers"]
    )


class LineTaskSchema(BaseModel):
    """The background task a current line waits on, from its `task_started`
    line."""

    type: str | None = Field(
        description=(
            "`claude`'s `task_type`: `local_bash` a command, `local_agent` a sub-agent"
        ),
        examples=["local_bash"],
    )
    description: str | None = Field(
        description="The task's `description`, its call's own",
        examples=["Wait for the nightly import"],
    )


class CurrentLineSchema(BaseModel):
    """A work item's one current line while a turn of its Session is in flight,
    which the client words as it words the chat's cue (F26.2; design 2 §9.5)."""

    state: Literal[
        "starting", "thinking", "writing", "working", "waiting", "background"
    ] = Field(
        description=(
            "What the turn is doing: the session coming up, thinking, writing a "
            "main-thread text block, running a tool call, waiting on a sub-agent, "
            "or, the model's own turn ended, waiting on a task it left running "
            "in the background"
        )
    )
    since: datetime = Field(description="When that state, or the latest step, began")
    step: LineStepSchema | None = Field(
        description="The latest tool call; null before the first"
    )
    agent: LineAgentSchema | None = Field(
        description="The sub-agent; null unless `state` is `waiting`"
    )
    task: LineTaskSchema | None = Field(
        description=(
            "The background task it waits on, the one started last of those "
            "still running; null unless `state` is `background`"
        )
    )
    text: str | None = Field(
        description=(
            "The server's own words while the session comes up, or comes back "
            "while its environment restarts; null unless `state` is `starting`"
        ),
        examples=["Starting Camp-1…", "Camp-1 is restarting…"],
    )


class RetriedSchema(BaseModel):
    """The job a person's Retry of a failed or stopped job placed."""

    id: uuid.UUID = Field(description="The new job's work item")
    at: datetime = Field(description="When Retry was pressed, the new job placed")


class StepFiguresSchema(BaseModel):
    """A running step's row of the figures a badge opens on hover or press
    (F156.13), read against the last timings of its kind that had ended when
    it began, so that they hold still while it runs (F156.5). Each time is
    in minutes as the table words it, computed by the server (F156.12)."""

    kind: str = Field(
        description="The step's kind, as its run published it",
        examples=["code-writer"],
    )
    label: str = Field(
        description=(
            "The step's words on the tile, as the progress button lists it, "
            "which names the row where several steps run"
        ),
        examples=["P3 · second review"],
    )
    so_far_minutes: int = Field(
        description=(
            "So far: the time it has run, from the later of its start and "
            "the running turn's, to the nearest minute"
        ),
        examples=[18],
    )
    normal_minutes: int = Field(
        description=(
            "Normal: the median of the timings it is read against, to the "
            "nearest minute under an hour and to the nearest five from one"
        ),
        examples=[20],
    )
    slow_minutes: int = Field(
        description=(
            "Slow: their 90th percentile, to the nearest minute under an hour "
            "and to the nearest five from one"
        ),
        examples=[32],
    )
    longest_minutes: int = Field(
        description=(
            "The longest of them, to the nearest minute: past it the badge "
            "turns red, `longer_than_usual` `outrun`"
        ),
        examples=[52],
    )
    timings: int = Field(
        description=(
            "How many timings it is read against: the setting's 60, fewer "
            "while those it is drawn from hold fewer: its kind's, its repo's "
            "own or those that began as it did"
        ),
        examples=[60],
    )


class RunFiguresSchema(BaseModel):
    """The run's row of the figures a badge opens on hover or press
    (F156.13): the work items on the running one's conversation, the running
    one alone where it has none, none of it by phases. Each time is in
    minutes as the table words it, computed by the server (F156.12)."""

    so_far_minutes: int = Field(
        description=(
            "So far: the durations of the Step Timings of the run's work items "
            "and its running steps' time run, to the nearest minute"
        ),
        examples=[95],
    )
    normal_minutes: int = Field(
        description=(
            "Normal: every step on its list listed ahead at its kind's price, "
            "as the timings stood at the run's start, its first work item's "
            "first turn, a step not listed ahead adding nothing; to the nearest "
            "minute under an hour and to the nearest five from one"
        ),
        examples=[130],
    )
    slow_minutes: int = Field(
        description=(
            "Slow: the normal times the run's slow factor, to the nearest "
            "minute under an hour and to the nearest five from one"
        ),
        examples=[210],
    )


class EstimateSchema(BaseModel):
    """What the badge of a running work item shows of the time it still
    takes (F156.8): computed as it is read, by the server, and never stored
    (F156.10, F156.12)."""

    minutes: int | None = Field(
        description=(
            "The time left as the badge words it, in minutes: 5 to 55 by "
            "fives, 60, then whole hours, 120, 180; null where the badge "
            "shows no time, `longer_than_usual` saying which"
        ),
        examples=[25],
    )
    longer_than_usual: LongerThanUsual | None = Field(
        description=(
            "Why the badge is the alert's: `outrun`, a running step has run "
            "longer than every past step it is read against, and `minutes` "
            "is null, the badge's em dash; `marked`, the workflow marked a "
            "running step, and `minutes` is the time left, or null where the "
            "work item has no estimate, the alert alone; null on a badge at "
            "rest, where `minutes` is set (F156.7)"
        )
    )
    marked: bool = Field(
        description=(
            "Whether the workflow marks a running step as in trouble: the "
            "alert's sentence then says its run marks it, outrun or not, and "
            "otherwise that it runs longer than such work usually takes "
            "(F156.14)"
        )
    )
    kind: str | None = Field(
        description=(
            "The kind of the running step, as its run published it, the "
            "first on the list of several; null where no step runs or it "
            "has none"
        ),
        examples=["code-writer"],
    )
    ran_seconds: int = Field(
        description=(
            "The time the run has taken so far, in seconds, which the alert's "
            "sentence says: the durations of the Step Timings of its work "
            "items and its running steps' time run, as the run's figures count "
            "it, on a list of one step too (F156.14)"
        ),
        examples=[4380],
    )
    step_figures: list[StepFiguresSchema] = Field(
        description=(
            "The figures' row of each running step, in the list's order: none "
            "for a step whose kind had fewer than five timings in all repos "
            "when it began, or that has no kind (F156.6, F156.13)"
        )
    )
    run_figures: RunFiguresSchema | None = Field(
        description=(
            "The run's row of the figures: null on a list of one step or one "
            "with no step listed ahead, and where a step listed ahead has no "
            "kind or its kind had no price at the run's start (F156.6, F156.13)"
        )
    )


class WorkSchema(BaseModel):
    """A work item's Session, as its line and its head show it (F26, F12)."""

    state: SessionState = Field(
        description=(
            "Its Session's state: `held` while the gate holds its start, `starting` "
            "while it comes up, `running` while a turn is in flight, `idle` once its "
            "turn ended, `stopped` and `failed` waiting on you, `ended` once its "
            "controller session is gone"
        )
    )
    current_line: CurrentLineSchema | None = Field(
        description="Its one current line; null while no turn is in flight"
    )
    environment: EnvironmentNameSchema | None = Field(
        description=(
            "The environment it runs in, as its row stands: its env chip and the "
            "chip's link; null until its start provides one"
        )
    )
    started_at: datetime | None = Field(
        description=(
            'When its run began, which "running N min" counts from: the '
            "controller confirmed its session, or took its Resume's turn; null "
            "before"
        )
    )
    error: str | None = Field(
        description=(
            "Why it failed: a failed start's error, or the error its latest turn "
            "ended in; null unless `state` is `failed` (F125)"
        )
    )
    autopilot: bool = Field(
        description="The auto pilot setting its start was briefed under (F4.3)"
    )
    pilots_own: bool = Field(
        description=(
            "Whether it is Pilot's own work, a background job in the store "
            "(F59.1): its line has its session log and neither an environment "
            "chip nor Stop / Resume, which the server refuses (F26.3), and "
            "Retry once it failed or stopped until it is retried; false for a "
            "worker's run"
        )
    )
    setup: bool = Field(
        description=(
            "Whether it is the setup, the job Create project placed, or a Retry "
            "of it (F49): the one job of Pilot's with a line of its own on the "
            "timeline, where every other shows on the item it follows from "
            "(F59.1); false for every other job and for a worker's run"
        )
    )
    held_reason: HeldReason | None = Field(
        description=(
            "Why the gate holds its start, which its line says: a work "
            "item's the week's or the five-hour usage halt, its project "
            "paused, a job's the store's update, the controller unreachable, "
            "no slot free, or, a job's, another job of its project before "
            "it; while `state` is `idle` with its nudge owed, what holds that "
            "nudge, a usage halt, its project paused or, a job's, the store's "
            "update; null in any other state, and while nothing holds it "
            "(F26.1, F141.5, F143.4, F59.2, F135.1, F135.3, F135.4, F141.3, "
            "F144.2)"
        )
    )
    held_running: int | None = Field(
        description=(
            "The running work items that leave it no slot, which its line "
            'counts, "Waiting for a slot · N running": those across every '
            "project, or its project's own, whichever maximum closed the "
            "gate; null unless `held_reason` is `slot` (F143.4)"
        )
    )
    note: str | None = Field(
        description=(
            "Pilot's reason for closing it for good through `stop_work`, which "
            "its done line carries under its title; null while it is open, "
            "after a person's Close and after any other close"
        ),
        examples=["Replaced by the filing that takes P-191 in"],
    )
    waiting_on_documents: bool = Field(
        description=(
            "Whether it is done at its turn's end and waits on its documents: "
            "a worker's run, the latest of its conversation, while a document "
            "a run of that conversation registered is open, in a project not "
            "archived. Its done line's Close closes it for good, as the server "
            "takes it, the documents staying open and continuing nothing; "
            "false while it is open, once closed for good, and for a job "
            "(F26.8, DB 345, 651)"
        )
    )
    stopped_at: datetime | None = Field(
        description=(
            'When it was stopped, its "Stopped · <time>"; null unless `state` is '
            "`stopped` (F26.1, F69.2)"
        )
    )
    stopped_by: UserSchema | None = Field(
        description=(
            "Who stopped it, by Stop, Finish or Archive, or Pilot, through its "
            "tool, a usage halt's hard stop or the store's update; null when "
            "no one of Pilot's did, and unless `state` is `stopped` (F69.2, "
            "F135.6, F144.4)"
        )
    )
    stopped_cause: StopCause | None = Field(
        description=(
            "Why it stopped, which its stopped line and its session log's "
            "tail say: its environment stopped under it, a stop made "
            "elsewhere, stopped, being deleted, gone, or in error; or a usage "
            "halt's hard stop, by Pilot, its nudge owed, the halt that holds "
            "it now, the week's or the five-hour's, or `usage_limit` once "
            "neither does; or a job's stop by Pilot at the store's update, "
            "`store_update`; null when someone stopped it otherwise, and "
            "unless `state` is `stopped` (F26.1, F69.2, F71, F135.6, F144.4)"
        )
    )
    nudge_owed: bool = Field(
        description=(
            "Whether its nudge is owed, which carries it on once nothing holds "
            "it, and it waits on nobody: a usage halt's hard stop stopped it, "
            "`stopped`, or its turn ended on a `halted:` line, `idle` and not "
            "done, its line saying what holds it (`held_reason`) or what it "
            "waits for by the clock (`limit_wait`) (F135.3, F135.6, F141.3)"
        )
    )
    limit_wait: LimitWaitSchema | None = Field(
        description=(
            "What its owed nudge waits for by the clock: its turn ended on a "
            "`halted:` line that names a usage limit no halt of Pilot's "
            "covered; null while a usage halt or its project's pause holds the "
            "nudge, which `held_reason` says, once the time has come, and "
            "wherever the clock holds no nudge for a limit (D381)"
        )
    )
    retried: RetriedSchema | None = Field(
        description=(
            "The job a person's Retry of this failed or stopped job placed, at "
            "the project's next place, which its line names: it offers Retry no "
            "more, and no badge counts it (F94.5); null while it is not retried"
        )
    )
    progress: list[ProgressStepSchema] = Field(
        description=(
            "The steps its run says it goes through, in order, as its session "
            "last published them through `set_progress` and "
            "`set_progress_step`; empty while it has published none, or once it "
            "emptied the list (F145.1)"
        )
    )
    debriefed: bool = Field(
        description=(
            "Whether it is done and its session gave its debrief (F85.5), which "
            "the Debrief on its done line opens (F26.6, F26.9); false while it "
            "is open, for a run that gave none and for a job"
        )
    )
    estimate: EstimateSchema | None = Field(
        description=(
            "The time it still takes, its badge, as it read when this was "
            "built; null unless `state` is `running`, once it is done, with "
            "no step left to do, and where it has no estimate and the "
            "workflow marked no running step (F156.6, F156.8)"
        )
    )


class JobSchema(BaseModel):
    """One of Pilot's jobs on an item it follows from (F59.1), as that
    item's line and its opened head show it: read at every read, never
    stored."""

    id: uuid.UUID = Field(description="The job's work item, its session log's address")
    title: str = Field(
        description="The job's title, as its own line shows it",
        examples=["Pre-ruling docs/3"],
    )
    work: WorkSchema = Field(
        description=(
            "The job's session, as its own line's `work` shows it: queued or "
            "running, ended, or failed or stopped and whether it offers Retry; "
            "the SSE event `work_moved` carries it for the job's id as it moves"
        )
    )
