"""Schemas for the testing endpoints that make the record's states the UI
cannot make: people, a service user, environments, projects, every project
the list shows archived at once and brought back, their items,
their work items,
an agent's saves of them, the files hung on them, a worker's registrations and
attachments, the pre-ruling pass's questions to a writer, an answer the brain
records in the chat, the store's update and its lift, the brain's waits,
their firings, their runs and their close, and the scenario's load."""

import base64
import binascii
import uuid
from datetime import datetime
from typing import Annotated, Any, Literal

from pydantic import (
    AliasChoices,
    AwareDatetime,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    WithJsonSchema,
    field_validator,
    model_validator,
)

from app.models.reference import ProjectState, StoreUpdateAct, TaskStatus
from app.schemas.pilot_store import (
    AnswerRequestSchema,
    BlockId,
    CancelAskRequestSchema,
    FinishRequestSchema,
    StopRequestSchema,
)

OPENING_WORDS = "An invented project, started for a test."
"""The opening of a project made without words of its own."""


class InventedPersonCreateSchema(BaseModel):
    """A person put on the record as the handle step puts one, never signed in."""

    handle: str = Field(description="The person's handle", examples=["ben"])
    name: str | None = Field(
        default=None,
        description="The full name; the handle stands as the name when null",
        examples=["Ben Example"],
    )


class InventedPersonSchema(BaseModel):
    handle: str = Field(examples=["ben"])
    name: str = Field(examples=["Ben Example"])
    avatar_slot: int = Field(
        description="The palette slot the person took", examples=[2]
    )


class CopiedPeopleSchema(BaseModel):
    """Whom this app's copy of Core's Users has, and how far it follows Core."""

    up_to_event: int | None = Field(
        description=(
            "The last event of Core's that this app handled; null until it has taken "
            "Core's Users as a whole"
        ),
        examples=[41, None],
    )
    handles: list[str] = Field(
        description="The handle of each User, Pilot's among them, in their order",
        examples=[["ada", "agent", "ben"]],
    )


class ServiceUserSchema(BaseModel):
    """A service user as `create-service-user` makes its row (DB 338)."""

    handle: str = Field(
        description="Its handle: lower-case letters, digits and hyphens",
        examples=["fleet"],
    )
    name: str = Field(description="Its name", examples=["KubeCoder fleet"])
    subject: str = Field(
        description=(
            "The `sub` claim of its client's tokens: the client's service account"
        ),
        examples=["3f0c9a52-6a1e-4a57-9a53-0d6d0e1f5e2d"],
    )


class InventedEnvironmentSchema(BaseModel):
    """An environment of the record, by its KubeCoder id and its name, and
    whether it is the store the record names."""

    id: str = Field(
        description="The KubeCoder environment id", examples=["example-env-1"]
    )
    name: str = Field(description="The environment's name", examples=["Example-1"])
    store: bool = Field(
        default=False,
        description=(
            "Whether it is the store: Pilot's own of use `store`, as the store's"
            " update records the store it creates, exempt from the node's cap"
        ),
    )


class InventedNoteSchema(BaseModel):
    """An open note on a step or on the plan."""

    id: str = Field(examples=["card-layout"])
    summary: str = Field(examples=["Cards are one column"])
    content: str = Field(examples=["Ben chose one column."])


class InventedTaskSchema(BaseModel):
    """A step of the plan."""

    id: str = Field(examples=["build"])
    title: str = Field(examples=["Build the recipe card page"])
    status: TaskStatus
    notes: list[InventedNoteSchema] = Field(default_factory=list)


class InventedPlanSaveSchema(BaseModel):
    """An agent's save of a project's `plan.json`: a step or a note left out
    of it is removed, or struck."""

    ticket: str | None = Field(
        default=None, description="The plan's ticket id", examples=["RB-12"]
    )
    repo: str | None = Field(
        default=None,
        description="The plan's repository",
        examples=["pvginkel/RecipeBox"],
    )
    tasks: list[InventedTaskSchema] = Field(
        default_factory=list, description="The plan's steps, in order"
    )
    notes: list[InventedNoteSchema] = Field(
        default_factory=list, description="The plan's own open notes"
    )


class InventedProjectCreateSchema(BaseModel):
    """A project in the standing given, its transitions written by its first
    member when it was made."""

    name: str | None = Field(
        default=None,
        description="The draft's title, the project's name; a draft without one when null",
        examples=["Recipe box"],
    )
    state: Literal[ProjectState.DRAFT, ProjectState.OPEN, ProjectState.FINISHED] = (
        Field(
            default=ProjectState.OPEN,
            description="An adopted project is made by a scenario's load alone",
        )
    )
    archived: bool = Field(default=False)
    autopilot: bool = Field(
        default=False, description="Auto pilot on; a finished project has it off"
    )
    paused: bool = Field(
        default=False, description="Paused; only an open project is (F141.2)"
    )
    unattended: bool = Field(
        default=False,
        description=(
            "Unattended (F151), in any state: its `unattended_on` written before "
            "every other transition"
        ),
    )
    members: list[str] = Field(
        min_length=1,
        description=(
            "The members' handles, in the order they joined; the first created "
            "the project"
        ),
        examples=[["ada", "ben"]],
    )
    ticket: str | None = Field(
        default=None, description="The plan's ticket id", examples=["RB-12"]
    )
    repo: str | None = Field(
        default=None,
        description="The plan's repository",
        examples=["pvginkel/RecipeBox"],
    )
    tasks: list[InventedTaskSchema] = Field(
        default_factory=list, description="The plan's steps, in order"
    )
    notes: list[InventedNoteSchema] = Field(
        default_factory=list, description="The plan's own open notes"
    )
    open_items: int = Field(
        default=0,
        ge=0,
        description="How many open notices a session of the project adds",
    )
    environment_id: str | None = Field(
        default=None,
        description=(
            "The environment of the project's session, which adds the open items "
            "and the items placed later; none without it"
        ),
        examples=["example-env-1"],
    )
    opening: str = Field(
        default=OPENING_WORDS,
        description=(
            "The words that started the project, its opening, kept verbatim; "
            "the first member wrote them. A draft has no opening"
        ),
        examples=["Let us build a recipe box for the kitchen."],
    )


class InventedProjectSchema(BaseModel):
    id: uuid.UUID = Field(description="The project's id")
    folder: str = Field(
        description="The project's folder in the store's tree: `draft-<number>`"
        " for a draft, else its slug",
        examples=["draft-7"],
    )


class InventedArchivedSchema(BaseModel):
    """Projects archived by their flag alone, as the testing route archives
    every project the list shows, and brings them back."""

    projects: list[uuid.UUID] = Field(
        description="The projects' ids",
        examples=[["5e7f9a10-1c2d-4e3f-8a4b-6c7d8e9f0a1b"]],
    )


class InventedItemCreateSchema(BaseModel):
    """A prose item the project's session, or a job of Pilot's own, adds, as
    Pilot adds one."""

    kind: Literal[
        "decision", "confirmation", "question", "action", "notice", "document", "review"
    ] = Field(
        description="The kind it is added as; a text with blocks shows their kind"
    )
    title: str = Field(
        min_length=1,
        description=(
            "The title it is added with: its file's name, and its front matter's "
            "`title` where the text gives none"
        ),
        examples=["Which tent?"],
    )
    text: str = Field(
        description="Its Markdown as Pilot writes it, front matter and blocks included",
        examples=["```decision id=D1\noptions:\n  - Dome\n  - Tunnel\n```\n"],
    )
    by_pilot: bool = Field(
        default=False,
        description=(
            "Added by a session of Pilot's own, a job of the project's in the "
            "store, rather than by the project's session: a person's close of "
            "it, but a notice's Read, places the job after it (`item_done`). "
            "The project needs no session for it"
        ),
    )


class InventedItemSchema(BaseModel):
    id: uuid.UUID = Field(description="The item's id")


class InventedSightingsQuerySchema(BaseModel):
    """Whose sightings in the project are read."""

    handle: str = Field(description="The person's handle", examples=["ada"])


class InventedSightingsSchema(BaseModel):
    """What a person's open membership of a project was alerted of (DB Item
    Sighting)."""

    item_ids: list[uuid.UUID] = Field(
        description="The items they were alerted of, in the order of their ids"
    )


def _tool_use_id() -> Any:
    return Field(
        default=None,
        description=(
            "The id Claude Code gives the call, which its effect's record names;"
            " none for a call whose client sent none"
        ),
        examples=["toolu_01"],
    )


class InventedRegistrationCreateSchema(BaseModel):
    """A document a work item's session wrote in its environment, which it
    registers as its worker does."""

    path: str = Field(
        min_length=1,
        description="The file's absolute path in the session's environment",
        examples=["/work/Example/docs/refinement.md"],
    )
    tool_use_id: str | None = _tool_use_id()


class InventedChatAnswerCreateSchema(AnswerRequestSchema):
    """A person's answer to a block, given in the chat, which the project's
    brain records for them as its `answer` call does."""

    tool_use_id: str | None = _tool_use_id()


class InventedChatCancelCreateSchema(CancelAskRequestSchema):
    """An ask Pilot added, which the project's brain calls off in the chat on
    a person's word as its `cancel_ask` call does."""

    tool_use_id: str | None = _tool_use_id()


class InventedChatStopCreateSchema(StopRequestSchema):
    """A work item the project's brain stops in the chat as its `stop_work`
    call does, and with a reason closes for good."""

    tool_use_id: str | None = _tool_use_id()


class InventedChatFinishCreateSchema(FinishRequestSchema):
    """A finish of the project, which its brain makes in the chat as its
    `finish` call does."""

    tool_use_id: str | None = _tool_use_id()


class InventedWorkerAttachmentCreateSchema(BaseModel):
    """Material a work item's session wrote in its environment, which it
    attaches as its worker does."""

    path: str = Field(
        min_length=1,
        description=(
            "The file's or the folder's absolute path in the session's environment"
        ),
        examples=["/work/Example/docs/survey"],
    )
    to: uuid.UUID | None = Field(
        default=None,
        description=(
            "The item it hangs on, of the session's project; without it, the work item"
        ),
    )
    tool_use_id: str | None = _tool_use_id()


class InventedWorkerAttachmentsSchema(BaseModel):
    ids: list[uuid.UUID] = Field(
        description="The attachments' ids, a folder's in its files' path order"
    )


class InventedWriterQuestionSchema(BaseModel):
    """A question to a registered document's writer about one of its blocks."""

    block: str = Field(
        min_length=1, description="The block's local id", examples=["D2"]
    )
    question: str = Field(
        min_length=1,
        description="The question, verbatim",
        examples=["Which cache does 'the cache' mean?"],
    )


class InventedWriterQuestionsCreateSchema(BaseModel):
    """The questions a pre-ruling pass asks a registered document's writer,
    in order."""

    questions: list[InventedWriterQuestionSchema] = Field(min_length=1)


class InventedWriterQuestionsSchema(BaseModel):
    blocks: list[str] = Field(
        description=(
            "The local ids of the document's blocks its writer is asked about, in"
            " their order"
        ),
        examples=[["D2", "D4"]],
    )


class InventedNoteCreateSchema(BaseModel):
    """Pilot's note on a block of an open prose item, by its local id, or
    without one on the item as a whole, as the pre-ruling pass's `note`
    writes it (F86.10); a body that gives none of the four takes the standing
    one off."""

    model_config = ConfigDict(extra="forbid")

    block: str | None = Field(
        default=None,
        min_length=1,
        description="The block's local id; none for a note on the item as a whole",
        examples=["D1"],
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
        examples=["Tunnel"],
    )
    suggested_note: str | None = Field(
        default=None,
        min_length=1,
        description="The note Pilot suggests beside that answer, or for an action's Done",
    )
    offer: str | None = Field(
        default=None,
        min_length=1,
        description="The work Pilot would do about an open action, in a line",
    )


class InventedAlertCreateSchema(BaseModel):
    """Pilot's alert on an open prose item that another open ask comes before
    its Send, as the pre-ruling pass's `alert` writes it (F86.11); a body that
    gives neither takes the standing one off."""

    model_config = ConfigDict(extra="forbid")

    text: str | None = Field(
        default=None,
        min_length=1,
        description="What to answer first and what the Send starts",
        examples=["Answer the site's decision first: sending books the gear."],
    )
    awaits: BlockId | None = Field(
        default=None,
        description=(
            "The ask to answer first, `<item id>/<local id>`, a block of another"
            " open item of the project"
        ),
    )


class InventedClarificationCreateSchema(BaseModel):
    """The clarification run of the pre-ruling pass that asked about a
    registered document's blocks, with the writer's reply or to run."""

    reply: str | None = Field(
        default=None,
        min_length=1,
        description=(
            "The reply, the clarification run's turn's final text, verbatim: "
            "split per block under the headings it was asked for, `## <local "
            "id>`, or not; none to place the run to start through the gate, "
            "its turn's end recording the reply"
        ),
        examples=["## D2\nThe OpenAPI cache the frontend reads."],
    )


class InventedClarificationSchema(BaseModel):
    id: uuid.UUID = Field(description="The clarification run's work item")


class InventedWorkCreateSchema(BaseModel):
    """A work item placed and started, as Pilot starts one: by repository, in
    an environment of Pilot's own the stage's controller creates from it, or
    by name, in the environment of the stage's controller it names, as that
    stands. It names exactly one of the two."""

    repo: str | None = Field(
        default=None,
        min_length=1,
        description="The repository it is placed by, `owner/Name`",
        examples=["example/Example"],
    )
    environment: str | None = Field(
        default=None,
        min_length=1,
        description="The id of the environment it is placed in by name",
        examples=["example-example-1a2b3c"],
    )
    title: str = Field(
        min_length=1,
        description="The title its line shows",
        examples=["Renaming the badge"],
    )
    brief: str = Field(
        min_length=1,
        description="Its first turn's message",
        examples=["Rename the badge."],
    )
    cwd: str = Field(
        min_length=1,
        description="Its session's working directory",
        examples=["/work/Example"],
    )
    step: str | None = Field(
        default=None,
        description="The id of the plan's task it works on; none for none",
        examples=["build"],
    )
    claims: list[BlockId] = Field(
        default_factory=list,
        description=(
            "The claimed actions it does, by their blocks' ids: open actions of "
            "registered documents of the project or of its items of Pilot's own, "
            "as a pass's `add_item` names them"
        ),
        examples=[["0f8a1c2e-5b7d-4e3a-9c61-2d4f8b0e7a15/A1"]],
    )
    researches: list[BlockId] = Field(
        default_factory=list,
        description=(
            "The blocks it checks a fact for, by their ids: unanswered blocks of "
            "open registered documents of the project, as a pass's `add_item` "
            "names them"
        ),
        examples=[["0f8a1c2e-5b7d-4e3a-9c61-2d4f8b0e7a15/D1"]],
    )

    @model_validator(mode="after")
    def _one_placement(self) -> "InventedWorkCreateSchema":
        if (self.repo is None) == (self.environment is None):
            raise ValueError(
                "a work item names exactly one of `repo` and `environment`"
            )
        return self


class InventedSaveCreateSchema(BaseModel):
    """An agent's save of an item's file, as the store's sync puts it."""

    text: str = Field(description="The file's whole text as the agent saved it")


class InventedFaultSchema(BaseModel):
    line: int | None = Field(
        description="The fault's line, from 1; none for the text as a whole"
    )
    message: str = Field(examples=["block D1: duplicate option label Dome"])


class InventedSaveSchema(BaseModel):
    held: bool = Field(
        description=(
            "Whether the save is held for a fault, the item shown as it was last "
            "published; else it was merged and published"
        )
    )
    faults: list[InventedFaultSchema] = Field(
        description="What held the save, or what the merge reverted"
    )


def _base64(value: object) -> object:
    """A string's bytes as standard base64, with padding, decodes them;
    anything else is left to the bytes' own validation."""
    if not isinstance(value, str):
        return value
    try:
        return base64.b64decode(value, validate=True)
    except binascii.Error as error:
        raise ValueError(f"not base64: {error}") from error


Base64Content = Annotated[
    bytes,
    BeforeValidator(_base64),
    WithJsonSchema({"type": "string", "format": "base64"}),
]


class InventedFileSchema(BaseModel):
    """A file the project's session copied from its environment."""

    title: str = Field(
        min_length=1,
        description="Its title, as the screens show it",
        examples=["Layout sketches"],
    )
    filename: str = Field(
        description=(
            "Its file's name, one path segment: the last of its path in the "
            "store's tree, `attachments/<batch>/<filename>`"
        ),
        examples=["layout-sketches.md"],
    )
    content_type: str = Field(
        min_length=1,
        description="The media type it was copied with",
        examples=["text/markdown"],
    )
    content: Base64Content = Field(description="Its bytes, base64, at most 16 MiB")

    @field_validator("filename")
    @classmethod
    def _one_segment(cls, filename: str) -> str:
        if filename in ("", ".", "..") or "/" in filename or "\x00" in filename:
            raise ValueError(
                "a filename is one path segment: not empty, . or .., with no "
                "slash or NUL"
            )
        return filename


class InventedAttachmentsCreateSchema(BaseModel):
    """Files the project's session attaches to an item in one call, as a
    folder is: one batch."""

    files: list[InventedFileSchema] = Field(
        min_length=1, description="The files, in the order they hang on the item"
    )

    @field_validator("files")
    @classmethod
    def _named_once(cls, files: list[InventedFileSchema]) -> list[InventedFileSchema]:
        names = [file.filename for file in files]
        if len(set(names)) != len(names):
            raise ValueError("a batch names each file once")
        return files


class InventedAttachmentsSchema(BaseModel):
    batch: int = Field(
        description="The batch the files share, the project's next", examples=[2]
    )
    ids: list[uuid.UUID] = Field(
        description="The attachments' ids, in the files' order"
    )


class InventedStoreUpdateCreateSchema(BaseModel):
    """A store's update made, as `update-store` makes one, or the unlifted
    one's lift asked, as its `--lift` does."""

    lift: bool = Field(
        default=False,
        description="Ask the unlifted update's lift rather than make an update",
        examples=[True],
    )


class InventedStoreUpdateSchema(BaseModel):
    """A Store Update as its row stands (DB decisions 68, 89)."""

    model_config = ConfigDict(from_attributes=True)

    id: int = Field(examples=[1])
    act: StoreUpdateAct = Field(
        # The row's column; the answer's own field when the answer is checked.
        validation_alias=AliasChoices("act_code", "act"),
        description=(
            "What it does to the store: `reset` the store the record names, "
            "`create` one where it names none, `restart` it, the server's"
        ),
        examples=[StoreUpdateAct.RESET],
    )
    made_at: datetime = Field(description="When it was made, its hold standing since")
    stopped_at: datetime | None = Field(
        description="When the store's jobs and chats were stopped by Pilot"
    )
    acted_at: datetime | None = Field(
        description="When its act returned the store running"
    )
    reconciled_at: datetime | None = Field(
        description="When the store's sidecar posted a manifest with an empty shadow"
    )
    lift_requested_at: datetime | None = Field(description="When its lift was asked")
    lifted_at: datetime | None = Field(description="When it was lifted")
    error: str | None = Field(
        description="The sequence's last failure, cleared at the next attempt"
    )


class InventedWaitCreateSchema(BaseModel):
    """A wait the project's session adds, as the brain's `add_item` adds one
    (F86.1): a card wait with its cards and states, a timed wait with its due
    time, placed now or at a time before now."""

    kind: Literal["card_wait", "timed_wait"] = Field(description="Its kind")
    title: str = Field(
        min_length=1, description="Its title", examples=["The night shift takes SR-4"]
    )
    cards: list[str] | None = Field(
        default=None,
        description="A card wait's cards, ticket ids; none for a timed wait",
        examples=[["SR-4"]],
    )
    states: list[str] | None = Field(
        default=None,
        description="The states a card wait waits for; none for a timed wait",
        examples=[["Done"]],
    )
    due_at: AwareDatetime | None = Field(
        default=None,
        description=(
            "A timed wait's due time, after `placed_at`; none for a card wait. "
            "Before now, it is due, and the waits' timer fires it at its next tick"
        ),
    )
    placed_at: AwareDatetime | None = Field(
        default=None,
        description=(
            "When it was added, before now, as a wait added then reads: the add's "
            "refusals hold as of then; now when none"
        ),
    )

    @model_validator(mode="after")
    def _fields_of_its_kind(self) -> "InventedWaitCreateSchema":
        lists = (self.cards is not None, self.states is not None)
        if self.kind == "card_wait":
            if lists != (True, True) or self.due_at is not None:
                raise ValueError("a card wait takes `cards` and `states`, no `due_at`")
        elif lists != (False, False) or self.due_at is None:
            raise ValueError("a timed wait takes `due_at`, no `cards` or `states`")
        return self


class InventedWaitCloseSchema(BaseModel):
    """Pilot's `done` on an open wait, as its `mark` closes one (F27.4)."""

    note: str = Field(
        min_length=1,
        description="What was read and when, and the action after it started",
        examples=["SR-4 read Done at 09:40; the rollout goes on"],
    )


class InventedFiredSchema(BaseModel):
    """How many waits a testing route fired."""

    fired: int = Field(ge=0, description="How many waits fired", examples=[1])


class InventedScenarioCreateSchema(BaseModel):
    """An invented scenario to load (F122.6)."""

    scenario: Literal["supper", "tally", "weeks", "long"] = Field(
        description=(
            "The scenario: `supper`, the invented story; `tally`, all of it "
            "Pilot's, whose figures the dashboard's specs know; `weeks`, the last "
            "four quota weeks that are over, all of it Pilot's too; or `long`, one "
            "conversation by hand of 1,136 calls with their texts, on no project, "
            "for a measure and for no spec of the suite's"
        ),
        examples=["tally"],
    )
    projects: dict[str, uuid.UUID] = Field(
        description=(
            "The project that stands for each of the scenario's projects Pilot "
            "ran a session on, by the scenario's name of it"
        ),
        examples=[{"recipe-box": "5e7f9a10-1c2d-4e3f-8a4b-6c7d8e9f0a1b"}],
    )


class InventedAdoptedProjectSchema(BaseModel):
    """The adopted project of a group the scenario names."""

    id: uuid.UUID = Field(description="The project's id")
    name: str = Field(description="The project's name: the group's")


class InventedTranscriptSchema(BaseModel):
    """A transcript of the scenario, by its id and Claude Code's of it."""

    id: uuid.UUID = Field(
        description="Its id in the record, by which the reader opens it"
    )
    session_id: str = Field(description="Claude Code's id of its main thread")
    agent_id: str | None = Field(
        description="Claude Code's id of the sub-agent, none on a main thread"
    )
    adopted_by: InventedAdoptedProjectSchema | None = Field(
        description=(
            "The adopted project of the group the scenario names for it, none "
            "where it names none"
        )
    )


class InventedScenarioSchema(BaseModel):
    """The scenario as the record now holds it."""

    transcripts: list[InventedTranscriptSchema] = Field(
        description=(
            "Its transcripts as published: each session's main thread, then its "
            "sub-agents'"
        )
    )


class InventedWalkSchema(BaseModel):
    """A walk of a collector's as the server took its end."""

    ended_at: AwareDatetime = Field(description="When the walk ended: now")
    announced: bool = Field(
        description=(
            "Whether a transcript was published since the walk before ended, "
            "so that every person's connections are sent `collection_changed`"
        )
    )
