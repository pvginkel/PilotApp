"""Schemas for `pilot-store`'s routes, the REST calls Pilot's MCP server makes
for the brain's tools (TD §4.5, F86)."""

import uuid
from typing import Annotated, Literal

from pydantic import (
    AfterValidator,
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    field_validator,
)

from app.engine.paths import DRAFT
from app.schemas.timeline_work import HeldReason

Mark = Literal["done", "read", "reviewed"]
"""A mark `mark` makes (F86.3)."""

AddedKind = Literal[
    "decision",
    "question",
    "action",
    "notice",
    "document",
    "review",
    "work",
    "card_wait",
    "timed_wait",
]
"""A kind of item `add_item` is given (TD §4.5): a prose item's, a work
item's, or a wait's (F86.1)."""


def source_parts(value: str) -> tuple[str, str]:
    """A source, `<environment>:<path>` (DB decision 37), as its environment
    and its absolute path: an environment id has no colon, and a path starts
    with `/`."""
    environment, colon, path = value.partition(":")
    if (
        not colon
        or not environment
        or any(char.isspace() or char == "/" for char in environment)
        or not path.startswith("/")
    ):
        raise ValueError("a source is `<environment>:<absolute path>`")
    return environment, path


def _source(value: str) -> str:
    source_parts(value)
    return value


def _attachment_ref(value: str) -> str:
    """An attachment's id, else a source."""
    try:
        uuid.UUID(value)
    except ValueError:
        source_parts(value)
    return value


def _distinct(values: list[str]) -> list[str]:
    if len(set(values)) != len(values):
        raise ValueError("an attachment is named twice")
    return values


Source = Annotated[
    str,
    AfterValidator(_source),
    Field(
        description=(
            "The material's environment and its absolute path in it,"
            " `<environment>:<path>`: a file, or a folder's every file under it"
        ),
        examples=["pvginkel-example-1a2b3c:/work/Example/docs/design"],
    ),
]


def _block_id(value: str) -> str:
    """A block's id (TD §4.9): an item's id, a slash, and a local id."""
    item, slash, local = value.partition("/")
    if not slash or not local or any(char.isspace() for char in local):
        raise ValueError("a block's id is `<item id>/<local id>`")
    uuid.UUID(item)
    return value


BlockId = Annotated[
    str,
    AfterValidator(_block_id),
    Field(
        description="The block's id, `<item id>/<local id>` (TD §4.9)",
        examples=["0f8a1c2e-5b7d-4e3a-9c61-2d4f8b0e7a15/D1"],
    ),
]


def _answered_block(value: str) -> str:
    """A block `answer` and `mark` take: a block's id, or
    `project.md/<local id>`, a block of the draft, which has no item
    (F47.4)."""
    if not value.startswith(f"{DRAFT}/"):
        return _block_id(value)
    local = value.removeprefix(f"{DRAFT}/")
    if not local or any(char.isspace() for char in local):
        raise ValueError(f"a block of the draft is `{DRAFT}/<local id>`")
    return value


AnsweredBlockId = Annotated[
    str,
    AfterValidator(_answered_block),
    Field(
        description=(
            "The block's id, `<item id>/<local id>` (TD §4.9), or"
            " `project.md/<local id>` for a block of the draft, in its"
            " definition chat"
        ),
        examples=["0f8a1c2e-5b7d-4e3a-9c61-2d4f8b0e7a15/D1", "project.md/Q1"],
    ),
]


class AnswerRequestSchema(BaseModel):
    """A person's answer to a block, given in the chat, to record for them."""

    model_config = ConfigDict(extra="forbid")

    block: AnsweredBlockId
    value: str = Field(
        min_length=1,
        description=(
            "The answer: an option's label, `Agree`, `Yes`, `No`, free words, or"
            " `deferred` with `to`"
        ),
        examples=["Dome"],
    )
    for_: str = Field(
        alias="for",
        min_length=1,
        description="The handle of the person whose answer it is",
        examples=["ada"],
    )
    note: str | None = Field(
        default=None,
        description="Their words, as they gave them",
        examples=["The dome, it stands up in five minutes."],
    )
    to: str | None = Field(
        default=None,
        description=(
            "With `deferred`: the plan's task the block returns at, or `plan`"
        ),
        examples=["pitch"],
    )


class MarkRequestSchema(BaseModel):
    """A mark on an item, for a person or Pilot's own, or a person's Done on
    one action, by its block in the item's place."""

    model_config = ConfigDict(extra="forbid")

    item: uuid.UUID | None = Field(
        default=None,
        description="The item's id; none with `block`",
        examples=["0f8a1c2e-5b7d-4e3a-9c61-2d4f8b0e7a15"],
    )
    block: AnsweredBlockId | None = Field(
        default=None, description="The action's block's id, in place of `item`"
    )
    mark: Mark = Field(
        description=(
            "Done on a document, a wait or one action's block, Read on a notice or"
            " a debrief's notice, Reviewed on a review"
        )
    )
    for_: str | None = Field(
        default=None,
        alias="for",
        min_length=1,
        description="The handle of the person the mark is for; without it, Pilot's",
        examples=["ada"],
    )
    note: str | None = Field(
        default=None,
        min_length=1,
        description=(
            "A wait's close, Pilot's own Done: what was read and when, and the"
            " action after it started; on `block`, the person's words, as they"
            " gave them"
        ),
        examples=["SR-4 read Done at 01:14; the card pass goes on"],
    )


class CancelAskRequestSchema(BaseModel):
    """An ask Pilot added, called off on a person's word."""

    model_config = ConfigDict(extra="forbid")

    item: uuid.UUID = Field(
        description="The ask's item id",
        examples=["0f8a1c2e-5b7d-4e3a-9c61-2d4f8b0e7a15"],
    )
    for_: str = Field(
        alias="for",
        min_length=1,
        description="The handle of the person on whose word it is called off",
        examples=["ada"],
    )


class StopRequestSchema(BaseModel):
    """A work item whose session to stop, and with a reason to close for
    good."""

    model_config = ConfigDict(extra="forbid")

    item: uuid.UUID = Field(
        description="The work item's id",
        examples=["0f8a1c2e-5b7d-4e3a-9c61-2d4f8b0e7a15"],
    )
    reason: str | None = Field(
        default=None,
        min_length=1,
        description=(
            "Why the work item is closed for good, which its done line carries:"
            " with it the item is stopped, where it was not, and closed in the"
            " same act; without it the item is stopped and stays open"
        ),
        examples=["Replaced by the filing that takes P-191 in"],
    )


class FinishRequestSchema(BaseModel):
    """How the project is finished."""

    model_config = ConfigDict(extra="forbid")

    archive: bool = Field(
        default=False,
        description=(
            "Finish and archive: the project is archived in the same act, and"
            " no archive question is placed"
        ),
        examples=[True],
    )


class WriterQuestionRequestSchema(BaseModel):
    """A question to a registered document's writer about one of its blocks,
    the block's id naming the document."""

    model_config = ConfigDict(extra="forbid")

    block: BlockId
    question: str = Field(
        min_length=1,
        description="The question, verbatim",
        examples=["Which cache does 'the cache' mean?"],
    )


class ResearchesRequestSchema(BaseModel):
    """A worker's run already going and the blocks it is named for, as
    `add_item`'s `researches` names them for a new one (F65.5)."""

    model_config = ConfigDict(extra="forbid")

    item: uuid.UUID = Field(
        description="The work item's id, a worker's run in flight",
        examples=["0f8a1c2e-5b7d-4e3a-9c61-2d4f8b0e7a15"],
    )
    blocks: list[BlockId] = Field(
        min_length=1,
        description=(
            "The blocks it is named for, by their ids: unanswered blocks of open"
            " registered documents of the project that it names not yet"
            " (DB 292, 293)"
        ),
        examples=[["0f8a1c2e-5b7d-4e3a-9c61-2d4f8b0e7a15/D1"]],
    )


class NoteRequestSchema(BaseModel):
    """Pilot's note on a block of an open prose item, or on the item as a
    whole; a call that gives none of the four takes the standing one off."""

    model_config = ConfigDict(extra="forbid")

    item: uuid.UUID = Field(
        description="The prose item's id",
        examples=["0f8a1c2e-5b7d-4e3a-9c61-2d4f8b0e7a15"],
    )
    block: BlockId | None = Field(
        default=None,
        description=(
            "The block's id, `<item id>/<local id>` (TD §4.9), a block of the"
            " item; none for a note on the item as a whole"
        ),
    )
    text: str | None = Field(
        default=None,
        min_length=1,
        description="What Pilot knows that bears on the ask, Markdown",
        examples=["On 3 November you ruled one environment between runs."],
    )
    suggested_answer: str | None = Field(
        default=None,
        min_length=1,
        description=(
            "The answer Pilot suggests: an option's label, Agree, Yes, No or free words"
        ),
        examples=["Keep it to the turn"],
    )
    suggested_note: str | None = Field(
        default=None,
        min_length=1,
        description="The note Pilot suggests beside that answer, or for an action's Done",
        examples=["One environment between runs, as ruled on 3 November"],
    )
    offer: str | None = Field(
        default=None,
        min_length=1,
        description="The work Pilot would do on the person's word, in a line",
        examples=["Grow the registry's volume to 20Gi, deleting nothing"],
    )


MAX_NOTABLE = 16_000
"""The limit of Pilot's lines on a debrief (DB 636), which the schema of
`work` does not hold."""


class NotableRequestSchema(BaseModel):
    """Pilot's lines on the debrief of the work item whose turn the calling
    job follows."""

    model_config = ConfigDict(extra="forbid")

    text: str = Field(
        min_length=1,
        max_length=MAX_NOTABLE,
        description=(
            "What is notable about the stage, in Pilot's words, Markdown, as the"
            " debrief's notice shows it"
        ),
        examples=[
            "The third slice in a row whose test phase waited on the suite lock."
        ],
    )

    @field_validator("text")
    @classmethod
    def _says_something(cls, text: str) -> str:
        """The store keeps a blank text as none
        (`app/utils/empty_string_normalization.py`), and the lines are not
        empty (DB 636)."""
        if not text.strip():
            raise ValueError("the lines have words")
        return text


class AlertRequestSchema(BaseModel):
    """Pilot's alert on an open prose item that another open ask comes
    before its Send; a call that gives neither takes the standing one off."""

    model_config = ConfigDict(extra="forbid")

    item: uuid.UUID = Field(
        description="The prose item's id",
        examples=["0f8a1c2e-5b7d-4e3a-9c61-2d4f8b0e7a15"],
    )
    text: str | None = Field(
        default=None,
        min_length=1,
        description="What to answer first and what the Send starts",
        examples=[
            "Answer the dev check's decision first: sending restarts the planning."
        ],
    )
    awaits: BlockId | None = Field(
        default=None,
        description=(
            "The ask to answer first, `<item id>/<local id>` (TD §4.9), a block"
            " of another open item of the project"
        ),
    )


class AddItemRequestSchema(BaseModel):
    """An item to add, in `timeline.json`'s shape (TD §4.5, F86.1): a prose
    item, with its text or to fill, a work item to start, or a wait. Which of
    the fields a kind takes the service says."""

    model_config = ConfigDict(extra="forbid")

    kind: AddedKind = Field(description="The item's kind")
    title: str | None = Field(
        default=None,
        min_length=1,
        description=(
            "The title it is born with in its file's front matter, where its"
            " Markdown gives none; a work item's or a wait's line"
        ),
        examples=["Put the v4 key into OpenBao"],
    )
    markdown: str | None = Field(
        default=None,
        min_length=1,
        description="A prose item's whole text, minted with it",
        examples=["```action id=A1\n```\n"],
    )
    step: str | None = Field(
        default=None,
        min_length=1,
        description="The id of the plan's task it serves",
        examples=["pitch"],
    )
    urgent: bool = Field(default=False, description="A prose item that is urgent")
    for_: str | None = Field(
        default=None,
        alias="for",
        min_length=1,
        description="The handle of the person a prose item is for",
        examples=["ada"],
    )
    summary: str | None = Field(
        default=None,
        min_length=1,
        description="A prose item's summary",
        examples=["The key the importer needs."],
    )
    attachments: Annotated[
        list[Annotated[str, AfterValidator(_attachment_ref)]],
        AfterValidator(_distinct),
    ] = Field(
        default_factory=list,
        description=(
            "What it carries: attachments already made, by id, and material"
            " to copy in, `<environment>:<path>`"
        ),
        examples=[["pvginkel-example-1a2b3c:/work/Example/docs/survey.md"]],
    )
    repo: str | None = Field(
        default=None,
        pattern=r"^[^/\s]+/[^/\s]+$",
        description=(
            "The repository a work item is placed by, `owner/Name`: it runs in an"
            " environment Pilot makes from it. A work item names this or"
            " `environment`, never both, or, with `replaces`, neither, to take"
            " the placement of the one it replaces"
        ),
        examples=["pvginkel/Example"],
    )
    environment: str | None = Field(
        default=None,
        pattern=r"^[^:\s/]+$",
        description=(
            "The id of the environment a work item is placed in by name, in place"
            " of `repo`: it runs there, the environment as it stands"
        ),
        examples=["pvginkel-example-1a2b3c"],
    )
    cwd: str | None = Field(
        default=None,
        min_length=1,
        description=(
            "A work item's working directory, needed but with `replaces`, which"
            " takes the replaced one's where none is given"
        ),
        examples=["/work/Example"],
    )
    brief: str | None = Field(
        default=None,
        min_length=1,
        description="A work item's brief, its first turn's text",
        examples=["Rename the badge."],
    )
    agent: str | None = Field(
        default=None, min_length=1, description="A work item's agent"
    )
    model: str | None = Field(
        default=None,
        min_length=1,
        description=(
            "A work item's model; with `replaces`, the replaced one's where none"
            " is given"
        ),
        examples=["opus"],
    )
    reasoning_effort: str | None = Field(
        default=None,
        min_length=1,
        description=(
            "A work item's reasoning effort; with `replaces`, the replaced one's"
            " where none is given"
        ),
        examples=["high"],
    )
    claims: list[BlockId] = Field(
        default_factory=list,
        description=(
            "The claimed actions a work item does, by their blocks' ids: open"
            " actions of registered documents of the project or of its items of"
            " Pilot's own (DB decision 64, widened by D224)"
        ),
        examples=[["0f8a1c2e-5b7d-4e3a-9c61-2d4f8b0e7a15/A1"]],
    )
    cards: list[Annotated[str, Field(min_length=1)]] | None = Field(
        default=None,
        description="A card wait's cards, by their ticket ids (F91)",
        examples=[["SR-1", "SR-4"]],
    )
    states: list[Annotated[str, Field(min_length=1)]] | None = Field(
        default=None,
        description=(
            "A card wait's states, the tracker's names, any of which a card"
            " entering fires it"
        ),
        examples=[["Done", "Won't fix"]],
    )
    due_at: AwareDatetime | None = Field(
        default=None,
        description="A timed wait's due time, ahead of now",
        examples=["2026-10-25T18:30:00Z"],
    )
    researches: list[BlockId] = Field(
        default_factory=list,
        description=(
            "The blocks a work item checks a fact for, by their ids: unanswered"
            " blocks of open registered documents of the project (DB decision 71)"
        ),
        examples=[["0f8a1c2e-5b7d-4e3a-9c61-2d4f8b0e7a15/D1"]],
    )
    replaces: uuid.UUID | None = Field(
        default=None,
        description=(
            "The id of the work item a work item replaces, of the project, which"
            " the call closes for good before it starts the new one (DB 650). The"
            " new one takes from it each of `cwd`, `model` and `reasoning_effort`"
            " it gives none of, and its placement, `repo` or `environment`, where"
            " it names neither"
        ),
        examples=["0f8a1c2e-5b7d-4e3a-9c61-2d4f8b0e7a15"],
    )
    reason: str | None = Field(
        default=None,
        min_length=1,
        description=(
            "With `replaces`: why the work item replaced is closed for good, its"
            " done line's note"
        ),
        examples=["Replaced by the pitching that takes the groundsheet in"],
    )


class AttachRequestSchema(BaseModel):
    """Outside material to copy in, and the item it hangs on."""

    model_config = ConfigDict(extra="forbid")

    source: Source
    to: uuid.UUID | None = Field(
        default=None,
        description="The id of the item it hangs on",
        examples=["0f8a1c2e-5b7d-4e3a-9c61-2d4f8b0e7a15"],
    )


class AddedSchema(BaseModel):
    """The item added."""

    id: uuid.UUID = Field(description="Its id")
    path: str | None = Field(
        description=(
            "A prose item's file, its absolute path in the store; none for work"
            " and a wait"
        ),
        examples=["/work/Projects/camp/items/4-put-the-v4-key-into-openbao.md"],
    )
    state: Literal["starting", "held"] | None = Field(
        description="A work item's session as the gate left it; none otherwise"
    )
    held: HeldReason | None = Field(
        description="Why the gate holds a held work item's start; none otherwise"
    )
    effect: str = Field(
        description="Its effect line, `<verb> · <what>` (F41)",
        examples=["Added · Action · Put the v4 key into OpenBao"],
    )


class AttachedSchema(BaseModel):
    """The attachments the material was copied into."""

    ids: list[uuid.UUID] = Field(
        description="Their ids, one per file, a folder's in its files' path order"
    )
    effect: str = Field(
        description="Its effect line, `<verb> · <what>` (F41)",
        examples=["Attached · design, 3 files"],
    )


class RecordedSchema(BaseModel):
    """What the call changed."""

    effect: str = Field(
        description="Its effect line, `<verb> · <what>` (F41)",
        examples=["Answered · D1 · Which tent?"],
    )


StandingOutcome = Literal["written", "replaced", "withdrawn"]
"""What a `note` or an `alert` call did to its place: wrote the first that
stands there, replaced the one standing, or took it off (DB 625, 631)."""


class StandingSchema(BaseModel):
    """What the call did to the note or the alert standing in its place."""

    outcome: StandingOutcome = Field(
        description=(
            "`written` where none stood, `replaced` where one stood, `withdrawn`"
            " where the call took it off"
        ),
        examples=["written"],
    )


NotableOutcome = Literal["written", "replaced"]
"""What a `write_notable` call did to the lines on the debrief: wrote the
first, or replaced the ones standing (DB 636)."""


class NotableSchema(BaseModel):
    """What the call did to Pilot's lines on the debrief."""

    outcome: NotableOutcome = Field(
        description="`written` where none stood, `replaced` where some stood",
        examples=["written"],
    )


class WriterQuestionsSchema(BaseModel):
    """The document's blocks its writer is asked about."""

    blocks: list[str] = Field(
        description="Their local ids, in their order in the document",
        examples=[["D2", "D4"]],
    )


class ResearchesSchema(BaseModel):
    """The blocks the work item is named for."""

    blocks: list[str] = Field(
        description=(
            "The ids of every block whose latest naming names it, the call's"
            " among them, in timeline order and each document's order"
        ),
        examples=[["0f8a1c2e-5b7d-4e3a-9c61-2d4f8b0e7a15/D1"]],
    )
