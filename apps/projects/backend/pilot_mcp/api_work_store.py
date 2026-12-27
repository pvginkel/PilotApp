"""What `pilot-work`'s and `pilot-store`'s tools send their routes and what
the routes answer, with the limits the routes hold them to
(`app/schemas/pilot_work.py`, `app/schemas/pilot_store.py`): an item to add,
a registered document and an attached file, a work item's steps, timings
and debrief, and each of the brain's acts on the record."""

import uuid
from typing import Annotated, Literal, Self

from pydantic import (
    AwareDatetime,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    StringConstraints,
    field_validator,
    model_validator,
)

Mark = Literal["done", "read", "reviewed"]

SOURCE = r"^[^:\s/]+:/.*$"
"""A source, `<environment>:<path>`: an environment id has no colon, and a
path starts with `/`."""

_REPO = r"^[^/\s]+/[^/\s]+$"

_ENVIRONMENT = r"^[^:\s/]+$"
"""An environment's id."""

_ATTACHMENT = r"^([0-9A-Fa-f-]{36}|[^:\s/]+:/.*)$"
"""An attachment's id, or a source."""

BLOCK_ID = r"^[0-9A-Fa-f-]{36}/\S+$"
"""A block's id (TD §4.9), `<item id>/<local id>`."""

StepState = Literal["pending", "active", "done"]

MAX_STEP_CODE = 64
MAX_STEP_LABEL = 120
MAX_STEP_WHY = 120
MAX_STEPS = 100
MAX_STEP_KIND = 64
MAX_STEP_DURATION = 2**31 - 1
MAX_STEP_CONVERSATION = 64
MAX_STEP_CONVERSATIONS = 100
"""The limits of a work item's list of steps, as its route takes them
(`app/schemas/pilot_work.py`)."""

StepConversation = Annotated[
    str, StringConstraints(min_length=1, max_length=MAX_STEP_CONVERSATION)
]
"""Claude Code's session id of a conversation a step names."""

MAX_TIMING_KEY = 200
MAX_TIMINGS = 1000
"""The limits of a call that seeds timings, as its route takes them
(`app/schemas/pilot_work.py`)."""


def _written_out(time: object) -> object:
    """A time is no number, as its route takes it."""
    if isinstance(time, int | float):
        raise ValueError("a time is a text, a date and time with its offset")
    return time


WrittenTime = Annotated[AwareDatetime, BeforeValidator(_written_out)]
"""A date and time with its offset, as text."""

MAX_DEBRIEF = 16_000
MAX_DEBRIEF_ENTRIES = 500
MAX_ENTRY_SECTION = 120
MAX_ENTRY_ROLE = 64
MAX_ENTRY_WORDS = 4_000
MAX_ENTRY_WHY = 120
MAX_ENTRY_NUMBER = 2**31 - 1
MAX_DEBRIEF_SUBJECT = 120
MAX_DEBRIEF_FIGURES = 8_000
"""The limits of a work item's debrief, as its route takes them
(`app/schemas/pilot_work.py`)."""

MAX_NOTABLE = 16_000
"""The limit of Pilot's lines on a debrief, as their route takes them
(`app/schemas/pilot_store.py`)."""


class NewItem(BaseModel):
    """An item to add, in `timeline.json`'s shape."""

    model_config = ConfigDict(extra="forbid")

    kind: Literal[
        "decision",
        "question",
        "action",
        "notice",
        "document",
        "review",
        "work",
        "card_wait",
        "timed_wait",
    ] = Field(
        description=(
            "`decision`, `question`, `action`, `notice`, `document` or `review`"
            " for a prose item, `work` for a work item, `card_wait` or"
            " `timed_wait` for a wait"
        )
    )
    title: str | None = Field(
        default=None,
        min_length=1,
        description=(
            "The title it is born with in its file's front matter, where"
            " `markdown` gives none; a prose item without `markdown` needs it, and"
            " a work item and a wait, whose line shows it"
        ),
    )
    markdown: str | None = Field(
        default=None,
        min_length=1,
        description=(
            "A short prose item's whole text, minted with it and parsed now: its"
            " own front-matter `title` stands, else `title` is written in"
        ),
    )
    step: str | None = Field(
        default=None,
        min_length=1,
        description=(
            "The id of the plan's task it serves: a prose item's front matter"
            " where `markdown` gives none, a work item's brief"
        ),
    )
    urgent: bool = Field(
        default=False,
        description=(
            "A prose item that is urgent: `urgent: true` in its front matter where"
            " `markdown` gives none"
        ),
    )
    for_: str | None = Field(
        default=None,
        alias="for",
        min_length=1,
        description=(
            "The handle of the person a prose item is for, in its front matter"
            " where `markdown` gives none"
        ),
    )
    summary: str | None = Field(
        default=None,
        min_length=1,
        description=(
            "A prose item's summary, in its front matter where `markdown` gives none"
        ),
    )
    attachments: list[Annotated[str, Field(pattern=_ATTACHMENT)]] = Field(
        default_factory=list,
        description=(
            "What it carries, hung on it in this order: an attachment already"
            " made, by its id, or material copied in now as `attach_file` copies"
            " it, `<environment>:<path>`"
        ),
    )
    repo: str | None = Field(
        default=None,
        pattern=_REPO,
        description=(
            "A work item's repository, `owner/Name`: Pilot makes its environment"
            " from it; a work item names this or `environment`, never both, or,"
            " with `replaces`, neither, to take the placement of the one it"
            " replaces"
        ),
    )
    environment: str | None = Field(
        default=None,
        pattern=_ENVIRONMENT,
        description=(
            "The id of the environment a work item is placed in, in place of"
            " `repo`: it runs there, the environment as it stands"
        ),
    )
    cwd: str | None = Field(
        default=None,
        min_length=1,
        description=(
            "A work item's working directory in its environment, a checkout"
            " under `/work`: the repository's own, `/work/<Name>`, or one its"
            " manifest checks out beside it; needed but with `replaces`, which"
            " takes the replaced one's where you give none"
        ),
    )
    brief: str | None = Field(
        default=None,
        min_length=1,
        description=(
            "A work item's brief, its first turn, yours; Pilot appends the plan"
            " task it serves, the switch and the project's handbook"
        ),
    )
    agent: str | None = Field(
        default=None, min_length=1, description="A work item's agent, where given"
    )
    model: str | None = Field(
        default=None,
        min_length=1,
        description=(
            "A work item's model, where given; with `replaces`, the replaced"
            " one's where you give none"
        ),
    )
    reasoning_effort: str | None = Field(
        default=None,
        min_length=1,
        description=(
            "A work item's reasoning effort, where given; with `replaces`, the"
            " replaced one's where you give none"
        ),
    )
    claims: list[Annotated[str, Field(pattern=BLOCK_ID)]] = Field(
        default_factory=list,
        description=(
            "The actions of workers' documents or of items you added that a"
            " work item does and you claimed, by their blocks' ids, `<item"
            " id>/<local id>`: each block's line names this work item, and the"
            " job after its turn names them for their `done`"
        ),
    )
    cards: list[Annotated[str, Field(min_length=1)]] | None = Field(
        default=None,
        description=(
            "A card wait's cards, one or more ticket ids, each named once: it"
            " fires whenever one of them enters one of `states`"
        ),
    )
    states: list[Annotated[str, Field(min_length=1)]] | None = Field(
        default=None,
        description=(
            "A card wait's states, one or more of the tracker's names, each named"
            " once, matched whatever their case: list the states that derail the"
            " wait beside the one you hope for, since nothing else fires it"
        ),
    )
    due_at: AwareDatetime | None = Field(
        default=None,
        description=(
            "A timed wait's due time, with its offset, ahead of now: it fires"
            " once when it comes"
        ),
    )
    researches: list[Annotated[str, Field(pattern=BLOCK_ID)]] = Field(
        default_factory=list,
        description=(
            "The blocks of workers' documents you left unanswered while a work"
            " item checks a fact their answers rest on, by their ids, `<item"
            " id>/<local id>`: each block's line names this work item, and the"
            " job after its turn names them for you to route"
        ),
    )
    replaces: uuid.UUID | None = Field(
        default=None,
        description=(
            "The id of the work item a work item replaces, of your project: it is"
            " closed for good in the same call, before the new one starts, as"
            " `stop_work` with `reason` closes it. The new one takes from it each"
            " of `cwd`, `model` and `reasoning_effort` you leave out, and its"
            " placement, its `repo` or its `environment`, where you name neither;"
            " its `agent` is never taken"
        ),
    )
    reason: str | None = Field(
        default=None,
        min_length=1,
        description=(
            "With `replaces`, which needs it: why the work item replaced is closed"
            " for good, in a line its done line carries"
        ),
    )


class RegisteredDocument(BaseModel):
    """The registered document."""

    id: uuid.UUID = Field(
        description="Its item's id on the project's timeline, `attach_file`'s `to`"
    )


class AttachedFiles(BaseModel):
    """The attachments the material was copied into."""

    ids: list[uuid.UUID] = Field(
        description="Their ids, one per file, a folder's in its files' path order"
    )


class Recorded(BaseModel):
    """What the call changed."""

    effect: str = Field(
        description=(
            "Its effect line, `<verb> · <what>`, as it shows where the call ran"
        )
    )


class Added(BaseModel):
    """The item added."""

    id: uuid.UUID = Field(description="Its id, as `timeline.json` gives it")
    path: str | None = Field(
        description=(
            "A prose item's file, its absolute path, which you fill; none for a"
            " work item or a wait"
        )
    )
    state: Literal["starting", "held"] | None = Field(
        description=(
            "A work item's session: `starting`, or `held` at the gate; none for"
            " a prose item or a wait"
        )
    )
    held: (
        Literal[
            "week_halt", "five_hour_halt", "paused", "controller_unreachable", "slot"
        ]
        | None
    ) = Field(
        description=(
            "Why a held work item waits: the week's or the five-hour usage halt"
            " holds work items, the project is paused, the controller is"
            " unreachable, or no slot is free; none otherwise"
        )
    )
    effect: str = Field(
        description=(
            "Its effect line, `<verb> · <what>`, as it shows where the call ran"
        )
    )


class AttachedMaterial(BaseModel):
    """The attachments the material was copied into."""

    ids: list[uuid.UUID] = Field(
        description="Their ids, one per file, a folder's in its files' path order"
    )
    effect: str = Field(
        description=(
            "Its effect line, `<verb> · <what>`, as it shows where the call ran"
        )
    )


class Asked(BaseModel):
    """The document's blocks its writer is asked about."""

    blocks: list[str] = Field(
        description=(
            "Their local ids, the block this call asked about among them, in"
            " their order in the document"
        )
    )


class Researched(BaseModel):
    """The blocks the work item is named for."""

    blocks: list[str] = Field(
        description=(
            "Their ids, `<item id>/<local id>`: every block whose line names the"
            " work item, the latest that names it, this call's among them, in"
            " timeline order"
        )
    )


class Standing(BaseModel):
    """What the call did to the note or the alert standing in its place."""

    outcome: Literal["written", "replaced", "withdrawn"] = Field(
        description=(
            "`written` where none stood, `replaced` where one stood, `withdrawn`"
            " where the call took it off"
        )
    )


class Written(BaseModel):
    """What the call did to your lines on the debrief."""

    outcome: Literal["written", "replaced"] = Field(
        description="`written` where none stood, `replaced` where some stood"
    )


class Step(BaseModel):
    """A step of your work item's list."""

    model_config = ConfigDict(extra="forbid")

    code: str = Field(
        min_length=1,
        max_length=MAX_STEP_CODE,
        description=(
            "Your name for the step, unique in the list, at most 64 characters:"
            " `set_progress_step` takes it"
        ),
    )
    label: str = Field(
        min_length=1,
        max_length=MAX_STEP_LABEL,
        description="The step's words on the tile, at most 120 characters",
    )
    state: StepState | None = Field(
        default=None,
        description=(
            "`pending`, `active` or `done`; without it, a code already on the"
            " list keeps its state and a new one starts `pending`"
        ),
    )
    why: str | None = Field(
        default=None,
        min_length=1,
        max_length=MAX_STEP_WHY,
        description=(
            "A short line shown under the step's label, at most 120 characters;"
            " without it, the step has none"
        ),
    )
    kind: str | None = Field(
        default=None,
        min_length=1,
        max_length=MAX_STEP_KIND,
        description=(
            "Your name for the kind of step it is, at most 64 characters, kept"
            " and shown as given: steps of one kind are timed together; without"
            " it, the step has none"
        ),
    )
    duration: int | None = Field(
        default=None,
        ge=0,
        le=MAX_STEP_DURATION,
        strict=True,
        description=(
            "On a step this call leaves `done`, the whole seconds its work took"
            " by your own measure, 0 or more"
        ),
    )
    marked: bool | None = Field(
        default=None,
        strict=True,
        description=(
            "Whether you hold the step to be in trouble, true or false; without"
            " it, the step has no mark"
        ),
    )
    conversations: list[StepConversation] | None = Field(
        default=None,
        max_length=MAX_STEP_CONVERSATIONS,
        description=(
            "The conversations that did the step's work, each by its Claude Code"
            " session id of at most 64 characters, each once, at most 100;"
            " without it, the step names none"
        ),
    )

    @field_validator("kind")
    @classmethod
    def _names_a_kind(cls, kind: str | None) -> str | None:
        if kind is not None and not kind.strip():
            raise ValueError("a kind has words")
        return kind

    @field_validator("conversations")
    @classmethod
    def _names_each_once(cls, conversations: list[str] | None) -> list[str] | None:
        for conversation in conversations or []:
            if not conversation.strip():
                raise ValueError("a conversation has an id")
        if conversations is not None and len(set(conversations)) < len(conversations):
            raise ValueError("a conversation is repeated")
        return conversations


class PublishedStep(BaseModel):
    """A step of your work item's list as it stands."""

    code: str = Field(description="Your name for the step")
    label: str = Field(description="Its words on the tile")
    state: StepState = Field(description="`pending`, `active` or `done`")
    why: str | None = Field(
        default=None, description="Its line under the label; none where not given"
    )


class StepTiming(BaseModel):
    """A finished step of a past run."""

    model_config = ConfigDict(extra="forbid")

    key: str = Field(
        min_length=1,
        max_length=MAX_TIMING_KEY,
        description=(
            "Your name for the timing, unique within the repository, at most"
            " 200 characters: publishing it again replaces the timing"
        ),
    )
    kind: str = Field(
        min_length=1,
        max_length=MAX_STEP_KIND,
        description=(
            "Your name for the kind of step it was, at most 64 characters, as"
            " `set_progress` takes a step's: steps of one kind are timed"
            " together"
        ),
    )
    ended_at: WrittenTime = Field(
        description="When the step ended, a date and time with its offset"
    )
    duration: int = Field(
        ge=0,
        le=MAX_STEP_DURATION,
        strict=True,
        description=(
            "The whole seconds the step's work took by the run's own measure, 0 or more"
        ),
    )
    listed_ahead: bool | None = Field(
        default=None,
        strict=True,
        description=(
            "Whether the step stood pending on its run's list before it began,"
            " true or false; without it, unknown"
        ),
    )

    @field_validator("key", "kind")
    @classmethod
    def _names_something(cls, name: str) -> str:
        if not name.strip():
            raise ValueError("a key and a kind have words")
        return name


class SeededStepTimings(BaseModel):
    """The timings written."""

    timings: int = Field(description="Their number")


class DebriefEntry(BaseModel):
    """One account of your work item's debrief."""

    model_config = ConfigDict(extra="forbid")

    section: str = Field(
        min_length=1,
        max_length=MAX_ENTRY_SECTION,
        description=(
            "The name of the part of the run it ran in, at most 120 characters:"
            " consecutive entries of one name show as one section"
        ),
    )
    round: int = Field(
        ge=1,
        le=MAX_ENTRY_NUMBER,
        strict=True,
        description="Its round of that part, 1 or more",
    )
    role: str = Field(
        min_length=1,
        max_length=MAX_ENTRY_ROLE,
        description="Whose account it is, at most 64 characters",
    )
    duration: int = Field(
        ge=0,
        le=MAX_ENTRY_NUMBER,
        strict=True,
        description="The time its turn took, in whole seconds",
    )
    words: str | None = Field(
        default=None,
        min_length=1,
        max_length=MAX_ENTRY_WORDS,
        description=(
            "The account, in its own words, at most 4,000 characters; none with"
            " `passed`"
        ),
    )
    passed: bool | None = Field(
        default=None,
        strict=True,
        description="A pass or a fail in place of words; none with `words`",
    )
    why: str | None = Field(
        default=None,
        min_length=1,
        max_length=MAX_ENTRY_WHY,
        description=(
            "On an entry that opens a round past the first, why that round was"
            " needed, at most 120 characters"
        ),
    )

    @model_validator(mode="after")
    def _words_or_a_result(self) -> Self:
        if self.words is not None and self.passed is not None:
            raise ValueError("an entry gives at most one of words and passed")
        return self


class RegisteredDebrief(BaseModel):
    """The debrief stored."""

    entries: int = Field(description="The number of its entries")


class Progress(BaseModel):
    """Your work item's list of steps as it stands."""

    steps: list[PublishedStep] = Field(description="Its steps, in order")
