"""Schemas for a project's timeline, read whole: its items in order, with what
their lines and open forms show (F8, F12, F13, F18, F31); and for a document
read on its own, an item's, the project's draft, its handbook or its journal
(F28, F13.3, F37.4, F129.4, F169.4)."""

import uuid
from datetime import datetime
from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, Field

from app.models.reference import CloseCause, FiringCause
from app.schemas.links import EnvironmentNameSchema
from app.schemas.timeline_parts import (
    AttachmentSchema,
    BodyPartSchema,
    CancelSchema,
    DoneCauseCode,
    DoneSchema,
    PilotNoteSchema,
    PilotsWorkSchema,
    SendAlertSchema,
    StepSchema,
    UserSchema,
)
from app.schemas.timeline_work import JobSchema, WorkSchema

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
    """An item as its project's `timeline.json` indexes it (F150.8), with
    what its timeline entry says beside it: its fold, its read and Pilot's
    work on it."""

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
    folded: bool = Field(
        description=(
            "Whether the open item is folded on the timeline, as its timeline "
            "entry's `folded` reads (F12.3); false once done. `timeline.json` "
            "holds no fold"
        )
    )
    awaiting_read: bool = Field(
        description=(
            "Whether it is a registered document whose file has not been read "
            "yet, as its timeline entry's `awaiting_read` reads (F85.1); false "
            "once done"
        )
    )
    pilots_work: PilotsWorkSchema | None = Field(
        description=(
            "What Pilot does on it while it is Pilot's, as its timeline entry's "
            "`pilots_work` reads (F13.7; DB 296); it waits on no person. Null "
            "while it is the person's or done, and for every other item"
        )
    )


class ItemIndexSchema(BaseModel):
    """A project's items as `timeline.json` indexes them, in `seq` order."""

    items: list[IndexedItemSchema] = Field(description="A row per item")
