"""Schemas for the parts a timeline's items are drawn with, on their lines
and in their documents' bodies: a person, a plan's step, an item's Done, a
block with its options, its reason, its deferral, its place in a chat, its
claim and its hold, what Pilot does on an item and the Cancel it offers,
Pilot's note and its alert, a body's parts and an attachment."""

import uuid
from datetime import datetime
from enum import StrEnum
from typing import Annotated, Literal

from pydantic import BaseModel, Field

from app.models.reference import AnswerChannel, BlockKind, UserKind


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
    which its stream `/api/projects/ui/attachments/<id>` serves without its title or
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
