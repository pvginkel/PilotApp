"""Schemas for a project's timeline, read whole: its items in order, with what
their lines and open forms show (F8, F12, F13, F18, F31); and for a document
read on its own, an item's, the project's draft, its handbook or its journal
(F28, F13.3, F37.4, F129.4, F169.4)."""

import uuid
from datetime import datetime
from enum import StrEnum
from typing import Annotated, Any, Literal

from pydantic import BaseModel, Field

from app.models.reference import (
    AnswerChannel,
    BlockKind,
    CloseCause,
    FiringCause,
    SessionState,
    UserKind,
)
from app.schemas.links import EnvironmentNameSchema
from app.schemas.pilot_work import ProgressStepSchema

ItemKindCode = Literal[
    "opening",
    "decision",
    "confirmation",
    "question",
    "action",
    "notice",
    "document",
    "review",
    "archive_question",
    "work",
    "card_wait",
    "timed_wait",
    "debrief_notice",
]
"""Item Kind's codes (DB Items)."""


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


class Doing(StrEnum):
    """What Pilot does on an item that is Pilot's, or on a held block (F13.7,
    F31.7; DB 295, 296). Read at display, never stored."""

    AWAITING_RUN = "awaiting_run"
    """Its read, or another's of the run that registered it, awaited at
    that run's end."""
    PRE_RULING = "pre_ruling"
    """Its pass in flight, or the pass after the writer's reply."""
    ASKING_WRITER = "asking_writer"
    """Its pass asked the writer, the clarification run in flight."""
    DOING = "doing"
    """A claim's run going on."""
    RESEARCHING = "researching"
    """A research's run going on."""
    WAITING_ON_ANSWER = "waiting_on_answer"
    """The run holding it waiting on the person's answer to a document it
    registered."""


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


class FiringOutcome(StrEnum):
    """What the brain did with a wait's firing (F27.1; UC's wait), read at
    display from the run that took it and the wait's close, never stored
    (DB Wait Firing): Pilot's turn while it is pending on an open wait or
    its run, or that run's Retry, is in flight; closed once that run marked
    the wait done; left open once that run's turn ended with the wait open."""

    PILOTS_TURN = "pilots_turn"
    LEFT_OPEN = "left_open"
    CLOSED = "closed"


RequestLabel = Literal["Check now", "Skip wait"]
"""What a person's request of a wait is called (F27.3): *Check now* on a card
wait, *Skip wait* on a timed wait."""


ItemForm = Literal["prose", "work", "wait", "debrief_notice"]
"""Item Kind's forms: which subtype an item is."""

DoneCauseCode = Literal[
    "answered", "marked", "settled", "turn_ended", "finished", "cancelled", "withdrawn"
]
"""Done Cause's codes (DB Items)."""


class UserSchema(BaseModel):
    """A person, Pilot or a service user, as an avatar draws them (F106, F132)."""

    kind: UserKind = Field(
        description=(
            "A person, Pilot itself, or a service user, the party a call from "
            "outside Pilot is made as"
        )
    )
    handle: str = Field(description="The handle; Pilot's is `agent`", examples=["ada"])
    name: str = Field(
        description="The full name, the avatar's tooltip", examples=["Ada Example"]
    )
    initials: str = Field(description="The avatar's initials", examples=["AE"])
    avatar_slot: int | None = Field(
        description=(
            "The avatar's palette slot, from 1; null for Pilot and a service user"
        ),
        examples=[1],
    )


class StepSchema(BaseModel):
    """The plan task an item serves, whose title its step divider carries (F9)."""

    id: str = Field(description="The task's id in `plan.json`", examples=["build"])
    title: str = Field(
        description="The task's title, live from the plan; a removed task's last",
        examples=["Build the recipe card page"],
    )


class DoneSchema(BaseModel):
    """How a done item came to be done: its done line (F13)."""

    at: datetime = Field(description="When the item was done")
    cause: DoneCauseCode = Field(description="How it came to be done")
    by: UserSchema | None = Field(
        description=(
            "Who did it; null when the server did, at a turn's end, on the "
            "Undo that withdrew a job before its brief went out, or for a job "
            "retried before its Retry closed it"
        )
    )
    undo: bool = Field(
        description=(
            "Whether the record takes Undo now: a prose item, done by a cause that "
            "offers it, whose answers no session has taken (F14.1)"
        )
    )


class OptionSchema(BaseModel):
    """A choice a block offers."""

    label: str = Field(examples=["Dome"])
    text: str | None = Field(
        description="The option's one line; null for a bare label",
        examples=["Up in five minutes"],
    )
    recommended: bool = Field(description="Whether the block recommends it")


class ConfirmationReasonSchema(BaseModel):
    """The ground on which a confirmation asks (F22.1)."""

    code: str = Field(examples=["rider"])
    name: str = Field(
        description="The reason's name in the grants table, not the card's words",
        examples=["Rider"],
    )
    description: str = Field(
        description="When the agent uses the reason, one line, not the card's tooltip"
    )
    asks_under_autopilot: bool = Field(
        description=(
            "Whether it asks under auto pilot too; false for a reason the switch "
            "answers, whose open confirmation carries the auto pilot mark while "
            "auto pilot is off (F4.2, F4.4)"
        )
    )


class DeferralSchema(BaseModel):
    """Where a deferred block went (decision 47)."""

    to: str = Field(
        description="The task's id, or `plan` for the project's end", examples=["ship"]
    )
    title: str | None = Field(
        description=(
            "The task's title, live from the plan, a removed task's last; null for "
            "`plan`"
        ),
        examples=["Ship it"],
    )


class SectionSchema(BaseModel):
    """A block's own section (F30.9), which a display may draw as one line
    (F31.5)."""

    heading: str = Field(
        description="The heading's text, without its `#` marks",
        examples=["Which tent?"],
    )


class ChatPlaceSchema(BaseModel):
    """Where in a chat a block's answer was recorded, which *In the chat* goes
    to (F42.3)."""

    chat: uuid.UUID = Field(
        description=(
            "The chat's id, its session's, whose records the session's records "
            "route reads"
        )
    )
    seq: int = Field(
        description=(
            "The number, in the chat's records, of the `server` record placing "
            "the latest `answered` effect on the block"
        )
    )


class WorkLinkSchema(BaseModel):
    """A work item a line goes to, a job among them: its id and its title."""

    id: uuid.UUID = Field(description="The work item's id, its line's address")
    title: str = Field(
        description="The work item's title, as its line shows it",
        examples=["Rotating the CI token"],
    )


class DocumentLinkSchema(BaseModel):
    """A document a line links, a registered document or, where it holds a
    claimed action, an item of Pilot's own: its id and its title."""

    id: uuid.UUID = Field(description="The item's id, its document's address")
    title: str = Field(
        description=("Its line's title: its text's, else its file's name (F35)"),
        examples=["refinement.md"],
    )


class ClaimSchema(BaseModel):
    """An action Pilot claimed and has not done (F21.6): Pilot's while its
    run holds it (`held`), the person's otherwise."""

    work: WorkLinkSchema | None = Field(
        description=(
            "The work item that does it, the latest named for it on its "
            "`add_item`; null while none is"
        )
    )
    undone: bool = Field(
        description=(
            "Whether Pilot's work left it undone, which its head says: the run "
            "of the work item named for it handed it back, done with it, "
            "failed, stopped or cancelled, its `done` unwritten, the action "
            "the person's again (F21.6; DB 262, 299); false while it is held, "
            "and while no work item is named for it"
        )
    )


class HoldSchema(BaseModel):
    """What holds a block while Pilot's work holds it (F31.7; DB 295, held
    through the run): read at every read, never stored."""

    doing: Doing = Field(
        description=(
            "What Pilot does on it: `doing` a claimed action, `researching` a "
            "block a research checks a fact for, each while something of the "
            "run holding it is in flight; `waiting_on_answer` while that run "
            "waits on the person's answer to a document it registered"
        )
    )
    work: WorkLinkSchema = Field(
        description=(
            "The work item its standing claim or research names, which its "
            "line's button goes to (DB 260, 292)"
        )
    )
    pulse: bool = Field(
        description=(
            "Whether the line's dot pulses: a session of the run holding it, a "
            "work item's or the job's after one of their turns, queued or "
            "held, starting or running (F13.7)"
        )
    )
    asked_in: DocumentLinkSchema | None = Field(
        description=(
            "While its run waits on the person: the run's open document they "
            "answer, the first on the timeline that is theirs with no block "
            "held, else the run's first; null otherwise"
        )
    )


class PilotsWorkSchema(BaseModel):
    """What Pilot does on an item that is Pilot's (F13.7; DB 296), which its
    line shows in its kind's place and its strip says once opened (F28.9):
    read at every read, never stored."""

    doing: Doing = Field(
        description=(
            "What Pilot does on it: `awaiting_run`, it or another document of "
            "the run that registered it awaiting its read; `pre_ruling`, its "
            "pass in flight, or the pass after the writer's reply; "
            "`asking_writer`, its pass asked the writer, the clarification run "
            "in flight; with every open block held, `doing` or `researching` "
            "while something of the run holding them is in flight, and "
            "`waiting_on_answer` while that run waits on the person's answer "
            "to a document it registered"
        )
    )
    work: WorkLinkSchema | None = Field(
        description=(
            "The work its line's button goes to: the work item that registered "
            "it, while `awaiting_run`; the pass's job, whose session log it "
            "opens, while `pre_ruling`; the work item the standing claim or "
            "research of its first held block names, while `doing`, "
            "`researching` or `waiting_on_answer`; null while `asking_writer`, "
            "the words standing still"
        )
    )
    pulse: bool = Field(
        description=(
            "Whether the line's dot pulses: the session doing Pilot's work on "
            "it queued or held, starting or running; never while "
            "`awaiting_run` or `waiting_on_answer` (F13.7)"
        )
    )
    asked_in: DocumentLinkSchema | None = Field(
        description=(
            "While `waiting_on_answer`: the run's open document the person "
            "answers, the first on the timeline that is theirs with no block "
            "held, else the run's first, which the strip links; null otherwise"
        )
    )


class TakenBackSchema(BaseModel):
    """A block a Cancel gives back, which its button names (F28.9; DB 297)."""

    document: DocumentLinkSchema = Field(
        description="The document the block is on, which the label names"
    )
    block: str = Field(description="The block's local id", examples=["A1"])
    heading: str | None = Field(
        description=(
            "The heading of the block's own section, as its line names it "
            "(F30.9); null where it has none"
        ),
        examples=["Push the tag"],
    )
    kind: BlockKind = Field(description="The block's kind")
    research: bool = Field(
        description=(
            "Whether the run holds it as a research, checking a fact its answer "
            "rests on; else as a claimed action it does"
        )
    )


class CancelSchema(BaseModel):
    """The Cancel a registered document of a run offers (F28.9; DB 297 to
    299): the document is the person's, nothing of the run is in flight, and
    the run holds a block of another document. It closes every open document
    of the run at once, with no Undo, and gives the blocks back."""

    takes_back: list[TakenBackSchema] = Field(
        description="The blocks the run holds, which it gives back, in timeline order"
    )
    also_closes: list[DocumentLinkSchema] = Field(
        description=(
            "The run's other open documents, which it closes with this one, in "
            "timeline order (DB 298)"
        )
    )


class PilotNoteSchema(BaseModel):
    """Pilot's note standing on a block, or on its item as a whole (F168; DB
    625): what only Pilot knows about the ask, beside the document and never
    in its text (DB 632)."""

    id: int = Field(description="The note's id", examples=[12])
    text: str | None = Field(
        description="Its few lines, Markdown; null where it gives none",
        examples=["On 3 November you ruled one environment between runs."],
    )
    suggested_answer: str | None = Field(
        description=(
            "The answer Pilot suggests: an option's label, `Agree`, `Yes`, `No` "
            "or free words; null where it suggests none"
        ),
        examples=["Keep it to the turn"],
    )
    suggested_note: str | None = Field(
        description=(
            "The note Pilot suggests beside that answer, or for an action's Done; "
            "null where it suggests none"
        )
    )
    offer: str | None = Field(
        description=(
            "The work Pilot would do about the action on a member's word, in a "
            "line (F168.7); null where it offers none"
        )
    )
    offer_taken: bool = Field(
        description="Whether a member took its offer; false where it has none"
    )
    differs: bool = Field(
        description=(
            "Whether its suggested answer is not the answer the block's "
            "recommendation would record, compared exactly, which takes that "
            "recommendation away: Done records none for the block and is refused "
            "while it is unanswered (F168.4; DB 628). False where it suggests "
            "none, on a block with no recommendation, and on the item as a whole"
        )
    )
    late: bool = Field(
        description=(
            "Whether it was written after its place last came to a person: after "
            "its block was handed over to one, or, on the item as a whole, after "
            "the latest of its blocks was; false where none was. Derived, never "
            "stored"
        )
    )
    at: datetime = Field(description="When it was written")


class AwaitedAskSchema(BaseModel):
    """The ask an alert names to answer first: a block of another open item
    of the project."""

    item: uuid.UUID = Field(description="The block's item, its document's address")
    title: str = Field(
        description="The item's title, as its line shows it: its text's, else its file's name (F35)",
        examples=["Dev check"],
    )
    block: str = Field(description="The block's local id", examples=["D1"])


class SendAlertSchema(BaseModel):
    """Pilot's alert on an open item for what its Send starts, while another
    open ask has to be answered before it is sent (F168.6; DB 631). It stops
    no Send."""

    text: str = Field(
        description="What to answer first and what the Send starts, Markdown",
        examples=["Answer the dev check's decision before you send this."],
    )
    awaits: AwaitedAskSchema = Field(description="The ask to answer first")


class BlockSchema(BaseModel):
    """An ask in its item's text, with its definition and its answer (F30, F31)."""

    id: str = Field(
        description="The block's local id, unique within its item", examples=["D1"]
    )
    link: str | None = Field(
        description=(
            "The block's full link, the one its link icon copies (F185.1), under "
            "its item's or the draft's; null for a block of the handbook or the "
            "journal, which has none"
        ),
        examples=[
            "https://pilot.example.com/projects/recipe-box/items/3-which-tent/blocks/D1-the-tent"
        ],
    )
    kind: BlockKind = Field(description="The block's kind")
    confirmation: bool = Field(description="Whether the decision is a confirmation")
    because: ConfirmationReasonSchema | None = Field(
        description="A confirmation's reason; null for any other block"
    )
    proposal: str | None = Field(
        description="A decision's one proposal; null where it offers options"
    )
    default: str | None = Field(description="A question's default answer")
    check: str | None = Field(description="What Pilot checks after the answer")
    options: list[OptionSchema] = Field(description="The choices, in their order")
    answer: str | None = Field(
        description=(
            "The answer: an option's label, `Agree`, `Yes`, `No`, free words or "
            "`deferred`; null while unanswered and on an action marked Done"
        ),
        examples=["Dome"],
    )
    by: UserSchema | None = Field(description="Who answered, or marked the action Done")
    at: datetime | None = Field(description="When it was answered")
    note: str | None = Field(
        description="Why it was answered so, or what was pasted back (F17.4)"
    )
    via: AnswerChannel | None = Field(
        description=(
            "How the answer reached the record: `app` for a person's unless the "
            "text names another; null for Pilot's unless it names one, and while "
            "unanswered"
        )
    )
    in_chat: ChatPlaceSchema | None = Field(
        description=(
            "Where the answer was recorded in a chat (F42.3): the record of the "
            "latest `answered` effect on the block; null unless `via` is `chat` "
            "and that effect's call ran in a chat"
        )
    )
    done: datetime | None = Field(description="When the action was marked Done")
    claim: ClaimSchema | None = Field(
        description=(
            "Pilot does it: the action's claim, `answer: Pilot does it`, `by` "
            "Pilot, until its Done; null for every other block"
        )
    )
    held: HoldSchema | None = Field(
        description=(
            "What holds it while Pilot's work holds it, a claimed action or a "
            "block a research checks a fact for: it takes no answer, Done or "
            "paste-back from the app's controls (F31.7; DB 295); null while it "
            "is not held"
        )
    )
    deferral: DeferralSchema | None = Field(
        description="Where a deferred block went; null unless `answer` is `deferred`"
    )
    writer_asked: bool = Field(
        description=(
            "Whether Pilot asked the registered document's writer about the block "
            "(F52.2), which its head's mark says, opening the document at the "
            "questions and the reply; false for every other block"
        )
    )
    pilots_note: PilotNoteSchema | None = Field(
        description=(
            "Pilot's note standing on the block (F168.1), on a block Pilot "
            "answered or holds too; null where none stands"
        )
    )
    section: SectionSchema | None = Field(
        description=(
            "The block's own section: from the nearest heading before it, the "
            "title's counting as none, to the next heading of the same or a higher "
            "level, or the text's end, where that holds no other block; null where "
            "it has none. The prose parts in it carry the block's id as their "
            "`section`"
        )
    )


class ProsePartSchema(BaseModel):
    """Markdown between blocks, drawn as GFM (F29.1)."""

    type: Literal["prose"]
    markdown: str = Field(examples=["The dome stands up in five minutes."])
    section: str | None = Field(
        description=(
            "The local id of the block whose own section (F30.9) holds this "
            "Markdown; null outside every section. A section's parts and its block "
            "stand together in the body, its heading the first line of its first part"
        ),
        examples=["D1"],
    )


class BlockPartSchema(BaseModel):
    """A block, in its place in the text."""

    type: Literal["block"]
    block: BlockSchema


BodyPartSchema = Annotated[
    ProsePartSchema | BlockPartSchema, Field(discriminator="type")
]


class AttachmentSchema(BaseModel):
    """A file hung on an item, or a draft's on none, reader's material (F36),
    which its stream `/api/attachments/<id>` serves without its title or
    stored type."""

    id: uuid.UUID = Field(description="The attachment's id, its stream's address")
    link: str = Field(
        description="Its full link, the one its link icon copies (F185.1)",
        examples=[
            "https://pilot.example.com/projects/recipe-box/attachments/1/sketch.md"
        ],
    )
    title: str = Field(examples=["Recipe card sketch"])
    filename: str = Field(
        description="The file's name, the one its download takes",
        examples=["sketch.md"],
    )
    content_type: str = Field(
        description="The content type it was copied with", examples=["text/markdown"]
    )
    size: int = Field(description="Its size in bytes", examples=[2048])
    batch: int = Field(
        description=(
            "The project's attach call it came in, from 1: the files of one call, "
            "a folder among them, share it (F37.1)"
        ),
        examples=[1],
    )
    copied_at: datetime = Field(description="When it was copied into the record")
    source: str | None = Field(
        description=(
            "Where it was copied from, `<environment>:<path>` (F36.1); null for the "
            "copy of the draft"
        ),
        examples=["kc-recipes:/work/Recipes/sketch.md"],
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
            "`stopped`, or its turn ended under a cooperative usage halt or "
            "its project's pause, `idle` and not done, its line saying why "
            "(`held_reason`) (F135.3, F135.6, F141.3)"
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


class WriterQuestionSchema(BaseModel):
    """A question Pilot asked a registered document's writer about one of its
    blocks (F52.2), with the writer's answer to it."""

    block: str = Field(description="The asked block's local id", examples=["D2"])
    question: str = Field(
        description="The question, verbatim",
        examples=["Which cache does 'the cache' mean?"],
    )
    asked_at: datetime = Field(description="When it was asked")
    heading: str = Field(
        description=(
            "The heading the clarification run asked the writer to answer it "
            "under, as its first turn wrote it: `## <local id>`, or `## <path> "
            "<local id>` where another document asked about has a block of that "
            "local id"
        ),
        examples=["## D2"],
    )
    reply: str | None = Field(
        description=(
            "The writer's reply under that heading, to the next heading of the "
            "same or a higher level; null until the reply comes, and where it does "
            "not keep the heading or holds nothing under it"
        ),
        examples=["The OpenAPI cache the frontend reads."],
    )


class ClarificationSchema(BaseModel):
    """One pre-ruling pass's questions to a registered document's writer and
    the writer's reply, which the overlay shows as one section, "Pilot asked
    the writer · <stamp>" (F52.2; DB 257)."""

    asked_at: datetime = Field(
        description="The section's stamp: when the pass first asked about the document"
    )
    questions: list[WriterQuestionSchema] = Field(
        description="The questions, in their blocks' order"
    )
    reply: str | None = Field(
        description=(
            "The writer's reply, whole: the clarification run's turn's final text, "
            "which may answer other documents' questions too; null until its turn "
            "ends with one"
        )
    )
    replied_at: datetime | None = Field(
        description="When the reply came, the run's turn's end; null until it does"
    )
    split: bool = Field(
        description=(
            "Whether the reply kept the asked shape, every question's `reply` "
            "holding its part: shown per block, else whole; false while there is "
            "no reply"
        )
    )


class CardTransitionSchema(BaseModel):
    """A card's change of state its tracker reported, which fired a card wait
    (F136)."""

    card: str = Field(
        description="The card, as the tracker writes it", examples=["SR-4"]
    )
    from_state: str | None = Field(
        description="The state it left; null where the tracker gave none",
        examples=["In Progress"],
    )
    to_state: str = Field(description="The state it entered", examples=["Done"])
    at: datetime = Field(description="When it changed, by the tracker's clock")
    by: str | None = Field(
        description=(
            "Who changed it, the tracker's login, not a person of Pilot's; null "
            "where the tracker named no one"
        ),
        examples=["pieter"],
    )


class WaitFiringSchema(BaseModel):
    """One occasion a wait fired, one line under its card (F27.1, F27.2)."""

    seq: int = Field(description="Its place among the wait's firings, from 1")
    cause: FiringCause = Field(
        description=(
            "What fired it: a card's transition, the due time, or a person's request"
        )
    )
    fired_at: datetime = Field(description="When the server recorded it")
    transition: CardTransitionSchema | None = Field(
        description="The transition that fired it; null unless `cause` is `transition`"
    )
    requested_by: UserSchema | None = Field(
        description="The person who requested it; null unless `cause` is `requested`"
    )
    outcome: FiringOutcome | None = Field(
        description=(
            "What the brain did with it; null where it did nothing: its run "
            "failed or was stopped and is not retried, or the wait was closed "
            "before a run took it"
        )
    )


class WaitRequestSchema(BaseModel):
    """A person's request of the wait, its head's one button (F27.3), which
    fires the wait with the request in its run's brief."""

    label: RequestLabel = Field(description="The button's label, its tooltip")
    open: bool = Field(description="Whether the wait takes a request now")
    refusal: str | None = Field(
        description=(
            "Why it takes none, the server's refusal of one, the disabled "
            "button's tooltip: Pilot is checking, while a firing of it is "
            "pending or a run of it is in flight; it is done; or its project is "
            "finished or archived. Null while `open`"
        ),
        examples=["Pilot is checking"],
    )


class WaitSchema(BaseModel):
    """A wait's own, as its card, its line and its button draw it (F27). It
    waits since the item's `created_at`, when it was added."""

    cards: list[str] | None = Field(
        description=(
            "A card wait's cards, in their order, its ticket links; null for a "
            "timed wait"
        ),
        examples=[["SR-1", "SR-4"]],
    )
    states: list[str] | None = Field(
        description=(
            "The states a card wait waits for its cards to enter, as the brain "
            "gave them; null for a timed wait"
        ),
        examples=[["Done", "Won't fix"]],
    )
    due_at: datetime | None = Field(
        description="A timed wait's due time; null for a card wait"
    )
    firings: list[WaitFiringSchema] = Field(
        description="Its firings, in order; empty while it has fired none"
    )
    request: WaitRequestSchema = Field(description="A person's request of it")
    note: str | None = Field(
        description=(
            "What the brain wrote at its close through `mark`, the done line's "
            "after the dot (F27.4); null while open and after a close by Finish"
        ),
        examples=["SR-4 read Done at 09:40; the rollout goes on"],
    )


class CarriedDebriefSchema(BaseModel):
    """A work item whose debrief a debrief's notice carries, as the notice's
    box shows it (F26.13): read from the work item at each read, its stage's
    time measured then (DB 637), never stored on the notice (DB 612)."""

    id: uuid.UUID = Field(
        description=(
            "The work item's id, its session's, by which its full debrief and its "
            "session log open"
        )
    )
    title: str = Field(
        description="The work item's title",
        examples=["Planning slice 058 · The search page"],
    )
    ended_at: datetime = Field(
        description=(
            "When the work item was done, its done line's time, which its Debrief "
            "shows (F26.9): its turn's end, or its close for good"
        )
    )
    debrief: str = Field(
        description="The stage session's own debrief, whole, as given",
        examples=["It went well, if slowly: the second review was worth it."],
    )
    stage_time: int = Field(
        description=(
            "The time the work item's stage took, in whole seconds (F26.17): the "
            "turns that have ended of every work item of its conversation up to it, "
            "summed, the time between turns counting nothing; measured at each read"
        ),
        examples=[6000],
    )
    notable: str | None = Field(
        description=(
            "Pilot's notable events on the work item's debrief, Markdown, as the "
            "pre-ruling pass wrote them (F52.4); null where it wrote none"
        ),
        examples=["The phone's layout cost a review round again, as in slice 2."],
    )


class TimelineItemSchema(BaseModel):
    """An entry on the timeline, with what its line and its open form show."""

    id: uuid.UUID = Field(description="The item's id")
    seq: int = Field(description="Its place in the timeline, from 1", examples=[3])
    link: str = Field(
        description=(
            "The item's full link, the one its link icon copies (F185.1): its "
            "document's file, else the file `items/` would give it"
        ),
        examples=["https://pilot.example.com/projects/recipe-box/items/3-which-tent"],
    )
    kind: ItemKindCode = Field(description="The item's kind")
    form: ItemForm = Field(description="Which subtype the item is")
    title: str | None = Field(
        description=(
            "The line's title; null for a registered document while its text gives none"
        ),
        examples=["Which tent?"],
    )
    file_name: str | None = Field(
        description=(
            "A registered document's file name, from its source path, which its line "
            "shows while `title` is null (F35); null for any other item"
        ),
        examples=["refinement.md"],
    )
    created_at: datetime = Field(description="When the item was placed")
    step: StepSchema | None = Field(description="The plan task it serves, if any")
    urgent: bool = Field(description="Whether it is urgent (F10)")
    for_user: UserSchema | None = Field(
        description="The person it is for (F107); null for everyone"
    )
    done: DoneSchema | None = Field(description="Its done line; null while open")
    folded: bool = Field(
        description=(
            "Whether the open item is folded on the timeline, the same for every "
            "member (F12.3); false once done, and unread while Pilot works on it"
        )
    )
    close_starts_work: bool = Field(
        description=(
            "Whether a person's close of it on the page starts Pilot's work, "
            "as the record stands at this read, which the button that closes "
            "it says under the mouse (F59.3): an item a session of Pilot's own "
            "added, but a notice, its close placing the job after it; a "
            "registered document whose run's turn has ended and whose other "
            "documents are all closed, its close continuing the run. Read at "
            "every read, never stored; false once done, and while the project "
            "is archived"
        )
    )
    concept: bool = Field(
        description=(
            "Whether the latest save of its text is held, its text shown as last "
            "published until a parseable save arrives (F78)"
        )
    )
    author: UserSchema | None = Field(
        description=(
            "The opening's author (F18.1), and Pilot for an archive question, the "
            "server's at a finish (F5.6), and for a debrief's notice, the server's "
            "at a work item's done (F26.12); null for every other item"
        )
    )
    words: str | None = Field(
        description="The opening's words, verbatim; null for every other item"
    )
    body: list[BodyPartSchema] | None = Field(
        description=(
            "A prose item's text but the opening's, as drawn: its prose parts and "
            "blocks in order, split at each block's own section's edges, without "
            "the front matter and a first heading that is its title; null for the "
            "opening, work, waits and a debrief's notice"
        )
    )
    summary: str | None = Field(
        description=(
            "The front matter's `summary`, which a card and the overlay's lead show "
            "(F34); null where the text gives none, and for the opening, work, "
            "waits and a debrief's notice"
        ),
        examples=["Three tents compared; the dome wins on weight."],
    )
    word_count: int | None = Field(
        description=(
            "The text's own words past its front matter, every block's included "
            "but its answer lines, whatever a display collapses and whatever is "
            "answered: under about 150 a document draws inline, "
            "else it leaves a card (F24.1); null where `body` is"
        ),
        examples=[412],
    )
    read_minutes: int | None = Field(
        description=(
            "The text's reading time at 230 words a minute, rounded, at least 1: a "
            'review\'s "N min read" (F25.1); null where `body` is'
        ),
        examples=[2],
    )
    writing: bool = Field(
        description=(
            "Whether a session's running turn is saving the text, which Pilot's "
            "dots show at its end (F35); cleared at the turn's end, which no live "
            "event announces"
        )
    )
    awaiting_read: bool = Field(
        description=(
            "Whether it is a registered document whose file has not been read yet: "
            "it is read at the end of the turn that registered it, and until then "
            "it has no text, `body` is null, and it takes no close (F85.1)"
        )
    )
    edited_at: datetime | None = Field(
        description=(
            "*Edited <time>* (F28.7): the time of the latest `turn` Version that "
            "follows the first Version whose text, as drawn, holds anything; null "
            "where no such Version follows it, and where `body` is null"
        )
    )
    attachments: list[AttachmentSchema] = Field(
        description="The files hung on the item, in their order, on every kind (F17.5)"
    )
    clarifications: list[ClarificationSchema] = Field(
        description=(
            "Pilot's questions to a registered document's writer and the "
            "writer's reply (F52.2): one per pre-ruling pass that asked about its "
            "blocks, in the order first asked; empty for every other item"
        )
    )
    work: WorkSchema | None = Field(
        description=(
            "A work item's Session, which the SSE event `work_moved` carries as it "
            "moves; null for every other kind"
        )
    )
    wait: WaitSchema | None = Field(
        description="A wait's own; null for every other kind"
    )
    debriefs: list[CarriedDebriefSchema] | None = Field(
        description=(
            "A debrief's notice's work items, whose debriefs it carries, in "
            "timeline order, each as its work item stands at this read (F26.13); "
            "null for every other kind"
        )
    )
    pilots_work: PilotsWorkSchema | None = Field(
        description=(
            "What Pilot does on it while it is Pilot's (F13.7; DB 296): a "
            "registered document awaiting its read, under its pass or its "
            "clarification, or with every open block held; it waits on no "
            "person. Null while it is the person's or done, and for every "
            "other item"
        )
    )
    cancel: CancelSchema | None = Field(
        description=(
            "The Cancel it offers while it is an open registered document of a "
            "run that holds a block of another document, it is the person's, "
            "and nothing of the run is in flight (DB 297); null otherwise"
        )
    )
    job: JobSchema | None = Field(
        description=(
            "Pilot's job that shows on it, whatever the job's state (F59.1): on a "
            "registered document, the pass over what its run registered, or the "
            "pass after its writer's reply; on any other item, the job it "
            "triggered: the job after a worker's run's turn that registered no "
            "document, the job after a close of an item of Pilot's, a wait's "
            "run. The latest placed where several stand on it, a Retry over the "
            "job it retries, a wait's latest run; never a withdrawn job, nor "
            "the setup. Null where none shows"
        )
    )
    after_turn: JobSchema | None = Field(
        description=(
            "A worker's run's: the job after its turn, its latest Retry where "
            "it was retried, which its session log's head carries, wherever "
            "the job shows (F59.1); null until it is placed, and for every "
            "other item"
        )
    )
    pilots_note: PilotNoteSchema | None = Field(
        description=(
            "Pilot's note standing on the document as a whole (F168.5): its "
            "`text` alone; null where none stands, and on every item but a prose "
            "item"
        )
    )
    send_alert: SendAlertSchema | None = Field(
        description=(
            "Pilot's alert standing on the item, while the item and the item of "
            "the ask it awaits are both open (F168.6; DB 631); null otherwise, "
            "and on every item but a prose item"
        )
    )


class TimelineConversationSchema(BaseModel):
    """A conversation with Pilot about the project, from a session outside it,
    as its box, its line and its transcript's head draw it (F150.24): no item,
    but placed among them (DB 641)."""

    id: uuid.UUID = Field(
        description=(
            "The conversation's id, its session's, whose records the session's "
            "records route reads"
        )
    )
    before: uuid.UUID | None = Field(
        description=(
            "The item it stands before: the first of `items`, in their order, "
            "born after it opened; null where none was, and it stands after the "
            "last. Conversations before the same item, or after the last, stand "
            "in the order they opened. An item born later never moves it"
        )
    )
    opened_at: datetime = Field(description="When the conversation opened")
    title: str = Field(
        description=(
            "Its title, by Claude Code's session-title rule as KubeCoder copies "
            "it, read from its caller's messages and never from Pilot's brief: "
            "the newest that resolves, line breaks to spaces and trimmed, one "
            "naming a slash command or opening with an XML-like tag or an "
            "interrupt marker passed over, cut at 200 UTF-16 code units and "
            'ended in "…"; where none resolves, the first slash command one '
            "names, else the environment's name and the session's"
        )
    )
    environment: EnvironmentNameSchema = Field(
        description="The environment whose session opened it"
    )
    session: str | None = Field(
        description="The name of the session that opened it; null where it named none"
    )
    answering: bool = Field(
        description=(
            "Whether Pilot is answering in it: its start held at the gate or under "
            "way, or a turn of it running, which the conversation's Stop stops; "
            "false once that ends, however it ends, and for a closed conversation"
        )
    )
    answering_since: datetime | None = Field(
        description=(
            "When the turn Pilot is answering began, which its running time counts "
            "from; null unless `answering`"
        )
    )
    closed_at: datetime | None = Field(
        description="When the conversation closed; null while it is open"
    )
    close_cause: CloseCause | None = Field(
        description=(
            "Why the conversation closed: `ended` by its caller, `timeout` after "
            "its last turn, `finished` at Finish, `reopened` at Reopen, "
            "`archived` at Archive, and never `created`; null while it is open"
        )
    )


class TimelineSchema(BaseModel):
    """A project's timeline, whole."""

    finished_at: datetime | None = Field(
        description=(
            "When the project finished, its end divider's stamp; null unless it is "
            "finished"
        )
    )
    archive_question: uuid.UUID | None = Field(
        description=(
            "The archive question the project's latest finish placed, which "
            "stands under its end divider (F5.6); null unless the project is "
            "finished, and where that finish placed none, as a Finish and "
            "archive places none (F5.4)"
        )
    )
    items: list[TimelineItemSchema] = Field(description="The items, in their order")
    conversations: list[TimelineConversationSchema] = Field(
        description=(
            "Every conversation of the project, open and closed, whoever opened "
            "it, in the order they opened: beside the items, never among them. A "
            "move of one raises `project_changed`: its opening, a message, its "
            "send's failure included, a turn's start and end, a Stop and its close"
        )
    )
    ready_after: uuid.UUID | None = Field(
        description=(
            "The setup's work item while the ready box, with its Resume, stands "
            "at the timeline's foot: while the project is open, not archived and "
            "paused by the pause Create project wrote, Pilot's `paused` right "
            "after `opened` with no `resumed` since, and its setup, its latest "
            "Retry's where it was retried, is done at its turn's end (F48.3); null "
            "otherwise, a person's pause included"
        )
    )
    unhung_attachments: list[AttachmentSchema] = Field(
        description=(
            "The attachments hung on no item, by batch and file name: a draft's "
            "material, attached in its definition chat, until Create project hangs "
            "it on the opening (F36.6, F46.3); none past Create"
        )
    )


class ItemDocumentSchema(TimelineItemSchema):
    """An item's document read on its own, as the overlay draws it (F28): its
    timeline entry, but that a document done by Done reads as Done fixed it
    (F13.3), its `title`, `summary`, `body`, `word_count` and `read_minutes`
    from the text of its `done` Version."""

    project_id: uuid.UUID = Field(description="The project whose timeline holds it")
    text: str | None = Field(
        description=(
            "The text the read is drawn from, as written: its front matter, its "
            "prose and its blocks; as Done fixed it where Done did, else as last "
            "published. Null for the opening and for a registered document with "
            "no text"
        ),
        examples=["---\ntitle: Camp plan\n---\n\nFood and nights.\n"],
    )


class DebriefEntrySchema(BaseModel):
    """One account of a work item's debrief, its values as the workflow gave
    them (F85.5; DB 326)."""

    round: int = Field(description="Its round of its section, 1 or more", examples=[2])
    role: str = Field(description="Whose account it is", examples=["code-reviewer"])
    duration: int = Field(
        description="The time its turn took, in whole seconds", examples=[540]
    )
    words: str | None = Field(
        description="The account, in its own words; null with `passed` and with neither",
        examples=["The review went quickly; one finding, and a fair one."],
    )
    passed: bool | None = Field(
        description="A pass or a fail in place of words; null with `words` and with neither",
        examples=[False],
    )
    why: str | None = Field(
        description="Why the round it opens was needed; null where it opens none",
        examples=["The reviewer found the migration's downgrade left the column"],
    )


class DebriefSectionSchema(BaseModel):
    """A section of the full debrief: a run of consecutive entries of one
    section's name, in the order given, derived at the read (F26.10; DB 326)."""

    name: str = Field(
        description="The section's name, as given", examples=["P3 · The client"]
    )
    rounds: int = Field(description="The number of distinct rounds in it", examples=[2])
    duration: int = Field(
        description="The sum of its entries' times, in whole seconds", examples=[1260]
    )
    entries: list[DebriefEntrySchema] = Field(
        description="Its entries, in the order given"
    )


class DebriefSchema(BaseModel):
    """A done work item's debrief, as its Debrief opens it and the full debrief
    shows it (F26.9, F26.10)."""

    debrief: str = Field(
        description="The stage session's own account of how the run went, as given",
        examples=["It went well, if slowly: the second review was worth it."],
    )
    sections: list[DebriefSectionSchema] = Field(
        description="Its entries in their sections, in the order given"
    )


class ProjectDocumentSchema(BaseModel):
    """The project's draft, `project.md`, its handbook, `handbook.md`, or its
    journal, `journal.md`, read only, as the overlay draws it (F37.4, F129.4,
    F169.4)."""

    link: str = Field(
        description=(
            "Its full link, the one its link icon copies (F185.1): the project's "
            "link, then `project`, `handbook` or `journal`"
        ),
        examples=["https://pilot.example.com/projects/recipe-box/handbook"],
    )
    title: str | None = Field(
        description=(
            "The text's title, from its front matter or its first heading; null "
            "where it gives none"
        ),
        examples=["Recipe box"],
    )
    body: list[BodyPartSchema] = Field(
        description=(
            "Its text as drawn: its prose parts and blocks in order, without the "
            "front matter and a first heading that is its title; empty for a text "
            "with nothing more, as the handbook and the journal are born (F129.2, "
            "F169.1), which the "
            "screens show as *Empty*"
        )
    )
    writing: bool = Field(
        description=(
            "Whether a session's running turn is saving the text, which Pilot's "
            "dots show at its end (F35); cleared at the turn's end, which no live "
            "event announces"
        )
    )


class ItemIndexQuerySchema(BaseModel):
    """Which items of a project's index: the project by its address, the open
    items or every one, and of one kind or of any."""

    address: str = Field(
        min_length=1,
        description=(
            "The project's slug, a draft's `draft-<number>`, which goes on naming "
            "its project once Create project has given it its slug, the "
            "project's id, or a link of the stage's to it or to a thing of it, "
            "whose folder names it; an address that reads as an id is one"
        ),
        examples=["recipe-box", "draft-7"],
    )
    open: bool = Field(
        default=True,
        description="True for the open items alone; false for every item",
    )
    kind: ItemKindCode | None = Field(
        default=None, description="The one kind to list; none for every kind"
    )


class IndexedItemSchema(BaseModel):
    """An item as its project's `timeline.json` indexes it (F150.8)."""

    seq: int = Field(description="Its number among its project's items")
    kind: ItemKindCode = Field(description="The item's kind")
    title: str | None = Field(description="Its title; null for an item without one")
    path: str | None = Field(
        description=(
            "Its file's path from the root of the projects' files; null for an item "
            "with no file: a work item, a wait, a debrief's notice, a registered "
            "document before its text arrives"
        ),
        examples=["recipe-box/items/3-the-palette.md"],
    )
    created_at: datetime = Field(description="When it was made, to the second")
    done_cause: DoneCauseCode | None = Field(
        description="How it came to be done; null while it is open"
    )
    for_handle: str | None = Field(
        description="The handle of the person it is for; null for an item for no one"
    )
    urgent: bool = Field(description="Whether it is urgent")


class ItemIndexSchema(BaseModel):
    """A project's items as `timeline.json` indexes them, in `seq` order."""

    items: list[IndexedItemSchema] = Field(description="A row per item")
