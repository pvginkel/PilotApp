"""The MCP process's clients of the API, one call per tool.

- `pilot-work`'s (`app/api/pilot_work.py`) and `pilot-store`'s
  (`app/api/pilot_store.py`) call the tools' routes under the bearer the
  tool's caller presented, which the API resolves to its Session, with the
  call's tool-use id where it has one.
- `pilot-projects`' calls the API's own routes under `/api/`, under the
  service user's token (`credential.py`) and never the caller's bearer, which
  its door has checked (F150.13), with the caller's environment and session
  as the call's two headers carried them. Its lists of items and files are
  paged here, as KubeCoder's fleet adapter pages its own: their routes answer
  a list whole. A conversation's tools call `/api/conversations`
  (`app/api/conversations.py`), which reads whose a conversation is from
  those two headers; a message whose send failed is its tool's error. The
  load of the workflow's views and ratios calls `/api/dashboard/workflow`
  (`app/api/dashboard_store.py`), which takes the service user alone. The
  four data tools each call a route of the dashboard's query engine,
  `/api/dashboard/things`, `…/digest`, `…/words` and `…/master-data`
  (`app/api/dashboard.py`), and pass its answer on as it words it, its cap
  the route's own. `get_response` alone holds its call (F150.10): it asks
  the API where the conversation stands every `POLL_SECONDS`, each ask
  answered at once, until no turn is in flight or its wait is over, then
  reads the reply once, and reports progress to its caller every
  `PROGRESS_SECONDS` meanwhile. No request of it waits in the API.

An answer outside 2xx is a `ToolError` carrying the API's `error`, its reason
whole, or the answer's status where it is not the API's envelope; an API that
does not answer is one naming that.
"""

import asyncio
import time
import uuid
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Annotated, Any, Literal, Protocol, Self

import httpx
from mcp.server.fastmcp.exceptions import ToolError
from pydantic import (
    AwareDatetime,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    SerializerFunctionWrapHandler,
    StringConstraints,
    field_validator,
    model_serializer,
    model_validator,
)
from pydantic.alias_generators import to_camel

from pilot_mcp.credential import ServiceCredential

TOOL_USE_ID_HEADER = "Tool-Use-Id"
"""The header the routes read a call's tool-use id from
(`app/services/effect_service.py`)."""

_TIMEOUT = httpx.Timeout(300.0, connect=5.0)

WAIT_MS_DEFAULT = 900_000
WAIT_MS_MAX = 3_600_000
"""`get_response`'s wait, in ms, where its call gives none, and the most it
holds, KubeCoder's `get_session_response`'s own (F150.10)."""

POLL_SECONDS = 2.0
"""How long a held `get_response` leaves between two asks of where its
conversation stands."""

PROGRESS_SECONDS = 30.0
"""The seconds after which a held `get_response` tells its caller it still
waits, read after each ask: two progress notifications are this, one sleep
and one ask apart at most. Claude Code ends a tool call that sent no
response or progress for 300 s."""

_POLL_TIMEOUT = httpx.Timeout(20.0, connect=5.0)
"""The timeout of one ask of a held `get_response`: no progress is reported
while an ask is out."""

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


ENVIRONMENT_HEADER = "X-Pilot-Environment"
SESSION_HEADER = "X-Pilot-Session"
"""The two headers of a call to `pilot-projects` that name its caller: the
id of the environment it calls from, and its session's name there. The
operator's entry in `~/.claude.json` is written against them (F150.1)."""


@dataclass(frozen=True)
class Caller:
    """Who calls `pilot-projects`: the environment's id and the session's
    name, each none where its header is absent or empty (DB decision 77)."""

    environment: str | None
    session: str | None

    def headers(self) -> dict[str, str]:
        """The caller as the two headers, one that is none not sent."""
        return _given(
            **{ENVIRONMENT_HEADER: self.environment, SESSION_HEADER: self.session}
        )


ProjectState = Literal["draft", "open", "finished", "adopted"]

ProjectStatus = Literal[
    "running",
    "waiting_on_you",
    "waiting_on_event",
    "done",
    "idle",
    "pausing",
    "paused",
]

_STATE = (
    "`draft` until Create project, then `open`, and `finished` once finished;"
    " `adopted` for a project that stands for a group of slices run before"
    " Pilot, which is archived from its birth and never opened"
)

_STATUS = (
    "`paused`, or `pausing` while a turn of its work still runs; else `running`"
    " while Pilot or a work item of the project works, `waiting_on_you` while"
    " an open item waits on a member, `waiting_on_event` while it waits on a"
    " card or a time, `done` once every step of its plan is done, `idle`"
    " otherwise; none for a draft and a finished project"
)

_FOLDER = (
    "Its folder, the first segment of its files' paths: `draft-<number>` for"
    " a draft and an adopted project, its slug once created"
)


class ListedProject(BaseModel):
    """A project Pilot manages, as the list shows it."""

    id: uuid.UUID = Field(description="Its id, which names it for good")
    folder: str = Field(description=_FOLDER)
    name: str | None = Field(description="Its name; none while a draft has no title")
    state: ProjectState = Field(description=_STATE)
    status: ProjectStatus | None = Field(description=_STATUS)


class Projects(BaseModel):
    """The projects Pilot manages, of one list."""

    projects: list[ListedProject] = Field(
        description="A row per project, in the order they were started"
    )


class PlanProgress(BaseModel):
    """Where the project's plan stands."""

    done: int = Field(description="The plan's steps done")
    total: int = Field(description="The plan's steps")
    in_progress: list[str] = Field(
        description="The titles of the steps in progress, in the plan's order"
    )


class Eta(BaseModel):
    """The time a work item still takes, as its badge in Pilot's app shows it."""

    line: str = Field(
        description=(
            "The badge in words: the time left, or that the step runs longer"
            " than such work usually takes, or that its run marks it as in"
            " trouble, after the time left where the badge keeps it"
        )
    )
    kind: str | None = Field(
        description=(
            "The kind of the running step, as its run published it, the first of"
            " several; none where it has none"
        )
    )


class RunningWork(BaseModel):
    """A work item of the project that runs or waits to start."""

    seq: int = Field(description="Its number among the project's items")
    title: str | None = Field(description="Its title")
    environment: str | None = Field(
        description=(
            "The name of the environment it runs in; none while it waits to start"
        )
    )
    in_progress: list[str] = Field(
        description=(
            "The labels of the steps in progress its run published, in its list's order"
        )
    )
    eta: Eta | None = Field(
        description=(
            "The time it still takes, as its badge in Pilot's app shows it; none"
            " where the app shows none, as no tool estimates"
        )
    )


class ProjectHead(BaseModel):
    """The head of a project Pilot manages."""

    id: uuid.UUID = Field(description="Its id, which names it for good")
    folder: str = Field(description=_FOLDER)
    name: str | None = Field(description="Its name; none while a draft has no title")
    state: ProjectState = Field(description=_STATE)
    archived: bool = Field(description="Whether it is archived")
    status: ProjectStatus | None = Field(description=_STATUS)
    autopilot: bool = Field(
        description=(
            "Whether auto pilot is on; on a finished project, whether it was on "
            "at its finish"
        )
    )
    unattended: bool = Field(
        description=(
            "Whether it is unattended: Pilot creates, finishes and archives it "
            "itself; on a finished project, whether it was at its finish"
        )
    )
    members: list[str] = Field(
        description="Its members' handles, in the order they joined"
    )
    progress: PlanProgress
    running_work: list[RunningWork] = Field(
        description="Its work items that run or wait to start, in their order"
    )
    open_items: int = Field(
        description="The count of its open items, `running_work` not counted"
    )
    url: str = Field(description="Its page in Pilot's app")


class StartedProject(BaseModel):
    """The draft a call started."""

    id: uuid.UUID = Field(description="Its id, which names it for good")
    folder: str = Field(
        description=(
            "Its folder, the first segment of its files' paths: `draft-<number>`"
            " until Create project gives the project its slug"
        )
    )
    url: str = Field(description="Its page in Pilot's app")


class RepositoryHolder(BaseModel):
    """An environment holding a repository, and its checkout of it."""

    env_id: str = Field(description="Its id, which KubeCoder's tools take")
    name: str | None = Field(description="Its name; none where it has none")
    status: str = Field(
        description="Its status in KubeCoder's words, one Pilot does not know included"
    )
    managed_by: str | None = Field(
        description="The client that manages it, such as `pilot`; none where none does"
    )
    dir: str = Field(description="The checkout's folder in it, an absolute path")
    shared: bool = Field(
        description=(
            "Whether the clone is shared, one checkout for all of a repository's"
            " environments"
        )
    )


class HolderGroup(BaseModel):
    """The environments of one repository that hold the repository."""

    repo: str = Field(description="Their own repository, `owner/Name`")
    own: bool = Field(description="Whether the repository they hold is their own")
    environments: list[RepositoryHolder] = Field(description="In KubeCoder's order")


class IndexedRepository(BaseModel):
    """A repository an environment holds, its own or one it clones beside it."""

    repo: str = Field(
        description=(
            "`owner/Name`, in the case of the environment that has it as its own,"
            " else of the first that holds it; a URL that is not GitHub's, as"
            " written"
        )
    )
    holders: list[HolderGroup] = Field(
        description=(
            "The environments that hold it, by their own repository: the group"
            " whose own it is first, where it has one, then the others by"
            " repository, case-blind"
        )
    )


class RepositoryIndex(BaseModel):
    """Where each repository of the fleet sits, read from KubeCoder now."""

    repositories: list[IndexedRepository] = Field(
        description="By name, case-blind; none where a text matches nothing"
    )
    unprojectable: list[str] = Field(
        description=(
            "The ids of the environments KubeCoder could not read: a repository"
            " not answered may sit in one of them"
        )
    )


ConversationCloseCause = Literal["ended", "timeout", "finished", "reopened", "archived"]


class Conversation(BaseModel):
    """A conversation with Pilot about a project, as it stands."""

    id: uuid.UUID = Field(
        description="Its id, which the other conversation tools take as `conversation`"
    )
    project: uuid.UUID = Field(
        description="The id of the project it is about, which `get_project` takes"
    )
    environment: str = Field(
        description="The id of the environment whose session opened it"
    )
    session: str | None = Field(
        description="The name of the session that opened it; none where it gave none"
    )
    opened_at: str = Field(description="When it was opened, in UTC")
    closed_at: str | None = Field(
        description="When it was closed, in UTC; none while it is open"
    )
    close_cause: ConversationCloseCause | None = Field(
        description=(
            "Why it was closed: `ended` by `end_conversation`, `timeout` by"
            " Pilot once it stood quiet for some time after its last turn,"
            " `finished`, `reopened` or `archived` when its project was;"
            " none while it is open"
        )
    )
    turns: int = Field(description="The count of its turns so far")
    running: bool = Field(
        description=(
            "Whether a turn of it is in flight, a stopped one that has not"
            " ended yet included: `send` is refused while one is"
        )
    )


class Conversations(BaseModel):
    """The conversations with Pilot a caller's environment opened."""

    conversations: list[Conversation] = Field(
        description="A row per conversation, in the order they were opened"
    )


class SentMessage(BaseModel):
    """The turn a message started."""

    turn: int = Field(description="The turn's number in the conversation")


class TurnResponse(BaseModel):
    """Pilot's reply to your latest message in a conversation, as it stands."""

    turn: int | None = Field(
        description=(
            "The number of the turn your message started, as `send` answered"
            " it, 1 for the conversation's first; none while `state` is"
            " `running`"
        )
    )
    state: Literal["running", "done", "error", "interrupted"] = Field(
        description=(
            "`running` while the turn is in flight: the wait ran out first, so"
            " call again. `done` once it has ended, `error` when it failed,"
            " `interrupted` when it was stopped: by `interrupt`, by a person,"
            " or by Pilot while it updated"
        )
    )
    text: str | None = Field(
        description=(
            "Every message Pilot wrote in the turn, in order, separated by"
            " `\\n\\n---\\n\\n`: the ones so far while `running`. A turn that"
            " failed ends it with why, as a section of its own. None when"
            " there is none"
        )
    )


MAX_LOADED = 200
MAX_LOADED_KEY = 60
MAX_LOADED_VIEW_NAME = 80
MAX_LOADED_RATIO_NAME = 60
MAX_LOADED_NOTE = 200
"""The limits of a load of the workflow's views and ratios, as its route
takes them (`app/schemas/dashboard_store.py`)."""

LOADED_KEY = r"^[a-z][a-z0-9_]*$"
_ONE_LINE = r"^[^\r\n]*\S[^\r\n]*$"

_LOADED_NOTE = "A line shown with it, at most 200 characters; omit for none"


class WorkflowView(BaseModel):
    """A view of the workflow's file."""

    model_config = ConfigDict(extra="forbid")

    key: str = Field(
        pattern=LOADED_KEY,
        max_length=MAX_LOADED_KEY,
        description=(
            "The key your file names it by: lower-case letters, digits and"
            " underscores, a letter first, at most 60 characters. Each load"
            " matches it to its view by it, so that a view renamed keeps its"
            " stars"
        ),
    )
    name: str = Field(
        pattern=_ONE_LINE,
        max_length=MAX_LOADED_VIEW_NAME,
        description=(
            "Its name in the dashboard's list of views, one line of at most 80"
            " characters, which no other view of the workflow's or of Pilot's"
            " own has"
        ),
    )
    state: str = Field(
        min_length=1,
        description=(
            "The view, as the dashboard's address writes it after `#dash/`"
            " (e.g. `t=qw&by=project&m=cost.sum`); it may name a ratio of the"
            " same call by `r:<key>`"
        ),
    )
    note: str | None = Field(
        default=None,
        pattern=r"\S",
        max_length=MAX_LOADED_NOTE,
        description=_LOADED_NOTE,
    )


class WorkflowRatio(BaseModel):
    """A ratio of the workflow's file."""

    model_config = ConfigDict(extra="forbid")

    key: str = Field(
        pattern=LOADED_KEY,
        max_length=MAX_LOADED_KEY,
        description=(
            "The key your file names it by, which a view's state names it by"
            " after `r:`: lower-case letters, digits and underscores, a letter"
            " first, at most 60 characters; neither the key of a ratio built"
            " into the dashboard nor one that begins `person_`"
        ),
    )
    name: str = Field(
        pattern=_ONE_LINE,
        max_length=MAX_LOADED_RATIO_NAME,
        description=(
            "Its name in the dashboard's list of ratios, one line of at most 60"
            " characters, which no other ratio of the workflow's has"
        ),
    )
    numerator: str = Field(
        min_length=1,
        description=(
            "The measure above the line, as a view's state writes it after"
            " `m=` (e.g. `cost.sum`)"
        ),
    )
    denominator: str = Field(
        min_length=1,
        description=(
            "The measure below the line, as a view's state writes it after"
            " `m=` (e.g. `calls.count`)"
        ),
    )
    note: str | None = Field(
        default=None,
        pattern=r"\S",
        max_length=MAX_LOADED_NOTE,
        description=_LOADED_NOTE,
    )


class LoadCounts(BaseModel):
    """What a load did to the workflow's views, or to its ratios."""

    added: int = Field(description="How many it added")
    changed: int = Field(description="How many it changed in place")
    removed: int = Field(description="How many it removed")


class LoadedWorkflow(BaseModel):
    """What a load of the workflow's views and ratios did."""

    views: LoadCounts
    ratios: LoadCounts
    notes: list[str] = Field(
        description=(
            "One for each part of a view's state left out, after the view it"
            " is in: a quick filter or a ratio it names by a key that is gone"
        )
    )


MasterDataPart = Literal["dimensions", "measures", "values", "time", "views"]

DigestSection = Literal["now", "figures", "timeline", "problems"]

GAP_MIN_DEFAULT = 30
ROWS_DEFAULT = 10
"""`read_work`'s shortest gap, in minutes, and `read_view`'s leading rows,
where a call gives none: their routes' own."""

_AS_OF = (
    "When Pilot last gathered the fleet's transcripts, with its offset: how"
    " fresh the figures of their calls are; none before the first time"
)

_CUT = (
    "What the answer left out to stay within 16 KB, in the order it was cut,"
    " each list from its last entry"
)

_ADDRESS = (
    "The view read, as the dashboard's address writes it, `#dash/` and its"
    " state in its normal form, its time range fixed as it stood at the call:"
    " the link to give a person, on the dashboard's page in Pilot's app"
)

_TOKEN = (
    "As its token, `<dimension>:<key>`, which `read_work`, `read_view`'s"
    " `things` and a view's focus take"
)

_OPEN = "The path of its page in Pilot's app; none where it has none"

_DEFINITION = "What it is"

_GROUP = (
    "`part`, a part of the work; `attribute`; `time`; or `order`, a part along an order"
)


class Named(BaseModel):
    """A thing or a value, by its token and its name."""

    token: str = Field(description=_TOKEN)
    label: str = Field(description="Its name")


class Baseline(BaseModel):
    """What a figure is set against: its peers' median, quartiles and count."""

    median: float = Field(description="The peers' median, the one the dashboard draws")
    first: float = Field(description="The peers' first quartile")
    third: float = Field(description="The peers' third quartile")
    count: int = Field(description="How many the peers are")
    over: str = Field(
        description=(
            "What the peers are, in words, as `3 ended Pilot sessions`: the"
            " ended things of its kind, and of its role where it has one, never"
            " the thing itself, one still running or the row of none"
        )
    )


class FoundThing(BaseModel):
    """A thing the words found."""

    token: str = Field(description=_TOKEN)
    kind: str = Field(description="The dimension it is a value of, which `kind` takes")
    kind_name: str = Field(description="What it is, in words")
    name: str | None = Field(description="Its name; none where it has none")
    project: Named | None = Field(
        description="The project it is of; none where it is of none"
    )
    state: Literal["running", "ended"] = Field(
        description="Whether it still runs or has ended"
    )
    first_call: str | None = Field(
        description="Its first call, with its offset; none where it has none"
    )
    last_call: str | None = Field(
        description="Its last call, with its offset; none where it has none"
    )
    cost: float | None = Field(
        description="Its calls' cost, in US dollars; none where it has none"
    )
    open: str | None = Field(description=_OPEN)


class FoundWork(BaseModel):
    """The things of the projects Pilot manages that the words found."""

    words: str = Field(description="The words searched")
    as_of: str | None = Field(description=_AS_OF)
    things: list[FoundThing] = Field(
        description=(
            "At most 10: those the words name whole first, then by kind in the"
            " order the dimensions list them, each kind's latest begun first"
        )
    )
    total: int = Field(
        description="How many things the words found, those answered and the rest"
    )
    notes: list[str] = Field(
        description="Where the words found nothing, or more than the answer holds"
    )
    cut: list[str] = Field(description=_CUT)


class RunSteps(BaseModel):
    """The steps a run published."""

    done: int = Field(description="How many are done")
    of: int = Field(description="How many it listed")
    in_progress: list[str] = Field(
        description="The labels of those in progress, in its list's order"
    )
    since: str | None = Field(
        description=(
            "When the first of those in progress began, with its offset; none"
            " where none is"
        )
    )


class RunningRun(BaseModel):
    """A run of the thing that still goes: a work item's session or a job."""

    token: str = Field(description=_TOKEN)
    name: str | None = Field(description="Its name; none where it has none")
    steps: RunSteps | None = Field(
        description="The steps it published; none where it published none"
    )
    eta: Eta | None = Field(
        description=(
            "The time it still takes, as its badge in Pilot's app shows it; none"
            " where the app shows none, as no tool estimates"
        )
    )
    open: str | None = Field(description=_OPEN)


class OpenAsks(BaseModel):
    """A document whose asks wait on a person."""

    document: str | None = Field(description="Its title; none where it has none")
    asks: int = Field(description="How many of its asks are open")
    since: str = Field(
        description="When the first of them came to the person, with its offset"
    )


class WorkNow(BaseModel):
    """Where the thing stands."""

    state: Literal["running", "held", "waiting", "ended"] = Field(
        description=(
            "`running`; `held`, Pilot holding one of its sessions; `waiting`, on"
            " a person to answer its asks; or `ended`"
        )
    )
    since: str | None = Field(
        description=(
            "Since when, with its offset: the hold's start, the first open"
            " ask's coming to the person, the start of the step in progress or"
            " the end; none where none says"
        )
    )
    held: str | None = Field(
        description=(
            "The kind of Pilot's hold while it is held, by its code, as"
            " `week_halt`; none otherwise"
        )
    )
    asks: list[OpenAsks] = Field(
        description="The asks a person was handed and has not answered, by document"
    )
    runs: list[RunningRun] = Field(
        description="Its runs that still go, the earliest begun first"
    )
    last_call: str | None = Field(
        description="Its last call, with its offset; none where it has none"
    )
    ended_at: str | None = Field(
        description="When it ended, with its offset; none while it runs"
    )
    outcome: str | None = Field(
        description="How it ended, in words; none while it runs or where nothing says"
    )
    address: str = Field(
        description=(
            "The view of the thing drilled into, by its parts, its time range"
            " fixed: the link to give a person"
        )
    )


class Against(BaseModel):
    """A figure against one set of peers."""

    baseline: Baseline
    times: float | None = Field(
        description="The figure's multiple of the peers' median; none on a median of 0"
    )
    rank: int | None = Field(
        description=(
            "Its rank among the peers and it, the largest first; none where it"
            " has no value"
        )
    )
    of: int = Field(description="How many the peers and it are")


class WorkFigure(BaseModel):
    """A figure of the thing."""

    key: str = Field(
        description=(
            "The measure as a view's state writes it, or the time's name, as"
            " `cost.sum` or `elapsed`"
        )
    )
    name: str = Field(description="Its name")
    unit: str = Field(description="What it is counted in, as `US dollars` or `seconds`")
    definition: str = Field(description=_DEFINITION)
    value: float | None = Field(description="The thing's; none where it has none")
    project: Against | None = Field(
        description=(
            "Against the peers of its project; none where no peer has a value,"
            " and for a project"
        )
    )
    every: Against | None = Field(
        description="Against the peers of every project; none where no peer has a value"
    )


class WorkFigures(BaseModel):
    """The thing's figures, each against its peers'."""

    partial: bool = Field(
        description="Whether it still runs, so that its figures are partial and grow"
    )
    figures: list[WorkFigure]
    address: str = Field(
        description=(
            "The view of the thing among its peers, its time range fixed: the"
            " link to give a person"
        )
    )


class WorkPart(BaseModel):
    """A part of the thing one level down."""

    token: str | None = Field(
        description=(
            "As its token, `<dimension>:<key>`, which `read_work` takes; none"
            " for its calls in no part"
        )
    )
    name: str | None = Field(description="Its name; none where it has none")
    start: str = Field(description="Its first call, with its offset")
    end: str = Field(description="Its last call, with its offset")
    active: float = Field(
        description=(
            "The seconds from its first call to its last, less what the thing"
            " was held or waited on a person in them"
        )
    )
    cost: float | None = Field(description="Its calls' cost, in US dollars")
    round: int | None = Field(
        description="Its round among the parts that repeat it; none where none says"
    )
    outcome: str | None = Field(
        description="How it ended, in words; none while it runs or where nothing says"
    )


class Gap(BaseModel):
    """A stretch between two of the thing's calls with none in it."""

    start: str = Field(description="The call before it, with its offset")
    end: str = Field(description="The call that ended it, with its offset")
    seconds: float = Field(description="Its length, in seconds")
    cause: Literal["hold", "ask", "wait", "ci_build", "unknown"] = Field(
        description=(
            "What covers the most of it: `hold`, Pilot held one of the thing's"
            " sessions; `ask`, an ask of it was a person's to answer; `wait`, it"
            " waited on a card or a time; `ci_build`, a call of it waited on a"
            " CI build; or `unknown`"
        )
    )
    detail: str | None = Field(
        description=(
            "The hold's kind, the ask's document, the wait's title or the"
            " build's job and number; none for `unknown`"
        )
    )
    before: str | None = Field(
        description="The name of the part whose call ended it; none where it has none"
    )


class WorkTimeline(BaseModel):
    """The thing's parts in time, and its gaps."""

    parts: list[WorkPart] = Field(description="Its parts, in the order they began")
    gap_min: int = Field(description="The shortest gap named, in minutes")
    gaps: list[Gap] = Field(description="Its gaps, the earliest first")
    address: str = Field(
        description=(
            "The view of its parts in lanes, its time range fixed: the link to"
            " give a person"
        )
    )


class TroubleSplit(BaseModel):
    """A trouble's share of one kind or cause."""

    label: str = Field(description="The kind or the cause")
    count: float = Field(description="How many")
    amount: float | None = Field(
        description="Their cost, in US dollars; none where it has none"
    )


class Trouble(BaseModel):
    """A kind of trouble, against the peers' median."""

    key: str = Field(description="Its key, as `misses`")
    name: str = Field(description="Its name")
    definition: str = Field(description=_DEFINITION)
    count: float = Field(description="The thing's, 0 where it has none")
    median: float | None = Field(
        description="The peers' median count; none where it has no peers"
    )
    amount: float | None = Field(
        description="Its cost, in US dollars; none where the trouble has none"
    )
    amount_median: float | None = Field(
        description="The peers' median cost; none where it has none"
    )
    by: list[TroubleSplit] = Field(
        description="Its count by kind or cause, the most first, where it is split"
    )


class Outlier(BaseModel):
    """A part far above its role's usual cost."""

    token: str = Field(description=_TOKEN)
    name: str | None = Field(description="Its name; none where it has none")
    role: str | None = Field(description="Its role; none where it has none")
    cost: float = Field(description="Its calls' cost, in US dollars")
    against: Against = Field(description="Against the ended parts of its role")


class WorkProblems(BaseModel):
    """What is out of the ordinary in the thing."""

    none: bool = Field(
        description=(
            "Whether nothing is: no trouble above its peers' median, or above"
            " none where it has no peers, and no part far above"
        )
    )
    over: str | None = Field(
        description=(
            "What the peers its troubles are set against are, in words; none"
            " where it has none"
        )
    )
    troubles: list[Trouble]
    outliers: list[Outlier] = Field(
        description=(
            "Its parts far above their role's usual cost, by the outlier rule"
            " the dashboard draws, the furthest first, five at most"
        )
    )
    more: int = Field(description="How many more parts are far above")
    address: str = Field(
        description=(
            "The view of its events by kind, its time range fixed: the link to"
            " give a person"
        )
    )


class WorkDigest(BaseModel):
    """The digest of a thing of the projects Pilot manages."""

    thing: str = Field(description=_TOKEN)
    kind: str = Field(description="The dimension it is a value of")
    kind_name: str = Field(description="What it is, in words")
    name: str | None = Field(description="Its name; none where it has none")
    project: Named | None = Field(
        description="The project it is of; none where it is of none"
    )
    as_of: str | None = Field(description=_AS_OF)
    now: WorkNow | None
    figures: WorkFigures | None
    timeline: WorkTimeline | None
    problems: WorkProblems | None
    cut: list[str] = Field(description=_CUT)


class ViewSpan(BaseModel):
    """A span of the time a view reads."""

    start: str | None = Field(
        description="Its start, with its offset; none where it is open"
    )
    end: str | None = Field(
        description="Its end, exclusive, with its offset; none where it is open"
    )


class ViewBy(BaseModel):
    """A dimension, by its key, its label and its group."""

    key: str = Field(description="What a view's state names it by")
    label: str = Field(description="Its label")
    group: Literal["part", "attribute", "time", "order"] = Field(description=_GROUP)


class Band(BaseModel):
    """A series' band at its last point: the rolling median and quartiles."""

    first: float = Field(description="The first quartile")
    median: float = Field(description="The median")
    third: float = Field(description="The third quartile")


class ViewMeasure(BaseModel):
    """A measure of the view, in the view's order."""

    key: str = Field(description="The measure as the view's state writes it")
    name: str = Field(description="Its name")
    unit: str = Field(description="What its figures are counted in")
    definition: str = Field(
        description=(
            "What it is: its figure, its aggregate over its items and the rows"
            " its filters keep, or a ratio's numerator and denominator"
        )
    )
    total: float | None = Field(
        description="Its value over every row of the view; none where it has no item"
    )
    baseline: Baseline | None = Field(
        description=(
            "The peers' median of its rows' values, the one the dashboard"
            " draws; none where no peer has a value"
        )
    )
    refused: str | None = Field(
        description=(
            "Why the view's By refuses it, where it does; its values are then its"
            " stand-in's"
        )
    )
    stand_in: str | None = Field(
        description="The measure answered in its place, as a view's state writes it"
    )
    band: Band | None = Field(
        description=(
            "A series' band at its last point; none where the view draws no band"
        )
    )


class ViewRow(BaseModel):
    """A row of the view: a value of its By, a series' point or a lane."""

    token: str = Field(description=_TOKEN)
    label: str = Field(description="Its label, a time with its offset")
    at: str | None = Field(
        description=(
            "The instant its value is at, with its offset, where the By's"
            " values have one"
        )
    )
    rank: int = Field(description="Its place in the view's order, from 1")
    focus: bool = Field(description="Whether it holds the view's focus")
    marked: bool = Field(description="Whether every mark of the view holds on it")
    values: list[float | None] = Field(
        description="Each measure's value; none where it has no item here"
    )
    times: list[float | None] = Field(
        description=(
            "Each value's multiple of its measure's median; none where either"
            " is none or the median is 0"
        )
    )
    drill: str | None = Field(
        description=(
            "The view a click on the row gives, an address as `address` is: a"
            " call's row opens the dashboard's reader on its conversation; none"
            " where the row leads nowhere"
        )
    )
    open: str | None = Field(description=_OPEN)
    conversation: Named | None = Field(
        description="A call's row alone: the conversation it is of, with no text of it"
    )
    starts_at: str | None = Field(
        description=(
            "Where it lies in time, with its offset: a series' point in order"
            " its place on the axis, over time its span's start; a lane its"
            " first call"
        )
    )
    ends_at: str | None = Field(
        description=(
            "A series' point over time its span's end, exclusive; a lane its last call"
        )
    )


class ViewMarker(BaseModel):
    """A marker in range: a value first seen, or a role's model or effort changed."""

    kind: str = Field(description="What it marks")
    at: str = Field(description="Its moment, with its offset")
    label: str = Field(description="What it followed and became")


class ColorValue(BaseModel):
    """A value of the color."""

    token: str = Field(description="As `<dimension>:<key>`")
    label: str = Field(description="Its label")
    total: float | None = Field(
        description="Its amount of the measure the color splits, over every row"
    )


class ViewColor(BaseModel):
    """The color, by its largest values."""

    key: str = Field(description="A dimension's key, or `token_kind`")
    label: str = Field(description="Its label")
    measure: str | None = Field(
        description="The measure its amounts are of; none where no measure splits by it"
    )
    values: list[ColorValue] = Field(
        description="Its five largest values, the largest first"
    )
    more: int = Field(description="How many values it has besides those")


class ViewInWords(BaseModel):
    """What a view of the dashboard of the projects Pilot manages shows."""

    address: str = Field(description=_ADDRESS)
    as_of: str | None = Field(description=_AS_OF)
    shown: str = Field(description="The view in one line of words")
    presentation: Literal["rows", "table", "order", "time", "lanes"] = Field(
        description=(
            "How the view draws its rows: `rows` or a `table`; a series in"
            " `order` or over `time`, whose rows are its points; or `lanes`,"
            " whose rows are its lanes"
        )
    )
    scope: list[str] = Field(
        description=(
            "What the view keeps and marks, in words: its focus, its drill, its chips"
        )
    )
    window: list[ViewSpan] | None = Field(
        description="The time it reads; none for all time, empty for none of it"
    )
    by: ViewBy
    order: str = Field(description="The rows' order, in words")
    measures: list[ViewMeasure]
    rows: list[ViewRow] = Field(description="The rows asked for, in the view's order")
    total_rows: int = Field(description="The view's rows, those told and the rest")
    color: ViewColor | None = Field(
        description=(
            "The view's color, by its largest values: in lanes, the one their"
            " runs are drawn in; none where the view has none"
        )
    )
    markers: list[ViewMarker] | None = Field(
        description=(
            "A series' markers in range, the earliest first; none where the"
            " view draws none"
        )
    )
    notes: list[str] = Field(
        description=(
            "What is not wrong but probably not meant: a part dropped, a thing"
            " asked for that no row holds, a filter's value that keeps no row"
            " with the nearest that would, a median over fewer than five peers"
            " or over none, a range the calls do not reach"
        )
    )
    cut: list[str] = Field(description=_CUT)


class DataDimension(BaseModel):
    """What a view is By, filtered on and colored by."""

    key: str = Field(description="What a view's state names it by")
    label: str = Field(description="Its label")
    group: Literal["part", "attribute", "time", "order"] = Field(description=_GROUP)
    definition: str = Field(description=_DEFINITION)
    focus: bool = Field(
        description=(
            "Whether a value of it is a thing, `<dimension>:<key>`, that a view"
            " opens on as `f=` and `read_work` takes"
        )
    )
    closed: bool = Field(
        description=(
            "Whether its values are a closed list, which a state names no other value"
            " of"
        )
    )
    base: str | None = Field(
        description="An order dimension's alone: the part it puts in order"
    )
    unit: Literal["day", "quota_week"] | None = Field(
        description=(
            "A time dimension's alone: the span one of its values is; none"
            " where its values come round again, as a weekday's and an hour's do"
        )
    )


class Defined(BaseModel):
    """An entry by its key, its label and what it is."""

    key: str = Field(description="What a view's state names it by")
    label: str = Field(description="Its label")
    definition: str = Field(description=_DEFINITION)


class DataFigure(BaseModel):
    """A number of one row: a measure is `<figure>.<aggregate>[.<grain>]`."""

    key: str = Field(description="What a measure names it by")
    label: str = Field(description="Its label")
    definition: str = Field(description=_DEFINITION)
    unit: str = Field(description="What it is counted in")
    of: str = Field(description="The rows it is a number of")
    aggregate: str = Field(
        description="The aggregate a measure of it takes where it names none"
    )
    aggregates: list[str] = Field(description="The aggregates a measure of it takes")
    grains: list[str] = Field(description="The grains a measure of it takes")


class DataGrain(BaseModel):
    """What a measure's items are: a part, or a row of its own."""

    key: str = Field(description="What a measure names it by")
    one: str = Field(description="The noun of one item")
    many: str = Field(description="The noun of several")


class DataRatio(BaseModel):
    """Two measures, the first over the second, which a measure names `r:<key>`."""

    key: str = Field(description="What a measure names it by, after `r:`")
    label: str = Field(description="Its label")
    definition: str = Field(description="What it is, and its two sides")
    unit: str = Field(description="What it is counted in")
    numerator: str = Field(description="A measure, as a view's state writes it")
    denominator: str = Field(description="A measure, as a view's state writes it")


class DataValue(BaseModel):
    """One value of a dimension in a view's scope."""

    token: str = Field(
        description=(
            "The value as `<dimension>:<key>`, the key as a view's state writes it"
        )
    )
    label: str | None = Field(
        description="Its label; none where the key is its own, as a date's"
    )
    count: int = Field(
        description=(
            "The rows that hold it in the scope; 0 for a value of a closed list"
            " that none holds"
        )
    )
    cost: float | None = Field(
        description="Their cost, in US dollars; none where its rows have no cost"
    )
    definition: str | None = Field(
        description="What it is, where its closed list says; none otherwise"
    )


class DataQuotaWeek(BaseModel):
    """A quota week, from one reset of the subscription's weekly window to the next."""

    key: str = Field(
        description=(
            "What a view's state names it by, `t=wk,<key>`: the instant it starts"
        )
    )
    label: str = Field(
        description=(
            "Its ISO week, or the date it starts on where it was cut short with"
            " no Thursday in it; two weeks may share one"
        )
    )
    starts_at: str = Field(description="When it starts, with its offset")
    ends_at: str = Field(description="When it ends, exclusive, with its offset")
    running: bool = Field(description="Whether it is the running week, the latest")


class DataSavedView(BaseModel):
    """A view kept under a name, for everyone."""

    name: str = Field(description="Its name")
    key: str | None = Field(
        description=(
            "A view of Pilot's or the workflow's own key; none for one a person saved"
        )
    )
    origin: Literal["pilot", "workflow", "person"] = Field(
        description="Whose it is: Pilot's own, the workflow's or a person's"
    )
    note: str | None = Field(description="A line of explanation shown with it")
    address: str = Field(
        description=(
            "Its address, `#dash/` and its state in its normal form, as it was saved"
        )
    )


class DataQuickFilter(BaseModel):
    """A filter kept under a key, which a view turns on in `b=`."""

    key: str = Field(description="What `b=` names it by")
    label: str = Field(description="Its label")
    note: str | None = Field(description="A line of explanation shown with it")
    condition: str = Field(
        description="The chip it applies, as a view's state writes it after `c=`"
    )
    marks: bool = Field(
        description="Whether it marks what the chip keeps rather than filters to it"
    )
    amount: str | None = Field(
        description="The figure shown summed beside its count; none for none"
    )
    address: str = Field(
        description="The view with it on, `#dash/` and its state in its normal form"
    )


class MasterData(BaseModel):
    """One part of the master data a view's state is written from."""

    part: MasterDataPart = Field(description="The part answered")
    as_of: str | None = Field(description=_AS_OF)
    dimensions: list[DataDimension] | None = Field(
        description="`dimensions`: in their groups, in the order a view lists them"
    )
    markers: list[Defined] | None = Field(
        description=(
            "`dimensions`: the kinds of marker a series draws, as `mk=` names them"
        )
    )
    figures: list[DataFigure] | None = Field(description="`measures`: the figures")
    aggregates: list[Defined] | None = Field(description="`measures`: the aggregates")
    grains: list[DataGrain] | None = Field(description="`measures`: the grains")
    ratios: list[DataRatio] | None = Field(
        description="`measures`: the ratios built in, then those kept under a name"
    )
    dimension: ViewBy | None = Field(description="`values`: the dimension listed")
    address: str | None = Field(
        description=(
            "`values`: the view whose scope was read, `#dash/` and its state in"
            " its normal form, its time range fixed as it stood at the call"
        )
    )
    values: list[DataValue] | None = Field(
        description=(
            "`values`: the largest cost first, else the most rows, a time's in"
            " their order, then a closed list's values none holds; at most 200"
        )
    )
    total: int | None = Field(
        description="`values`: the values the words keep, those answered and the rest"
    )
    ranges: list[Defined] | None = Field(
        description="`time`: the ranges a view's state names, `t=<key>`"
    )
    quota_weeks: list[DataQuotaWeek] | None = Field(
        description="`time`: every quota week known, newest first"
    )
    zone: str | None = Field(
        description="`time`: the zone a range's dates, `t=c,<from>,<to>`, are read in"
    )
    saved_views: list[DataSavedView] | None = Field(
        description=(
            "`views`: Pilot's own and the workflow's, then those a person saved, each"
            " by name"
        )
    )
    quick_filters: list[DataQuickFilter] | None = Field(
        description="`views`: in the order they were made"
    )
    notes: list[str] = Field(
        description=(
            "A note for each key that names no entry, with the nearest that"
            " would, and for each part of the values' state dropped"
        )
    )
    cut: list[str] = Field(description=_CUT)


class Clock(Protocol):
    """The time a held call waits by."""

    def now(self) -> float:
        """Seconds on a clock that never runs back."""
        ...

    async def sleep(self, seconds: float) -> None: ...


class _SystemClock:
    def now(self) -> float:
        return time.perf_counter()

    async def sleep(self, seconds: float) -> None:
        await asyncio.sleep(seconds)


Query = Mapping[str, str | list[str]]
"""A route's query: a value, or a list of them sent once each."""

StillRunning = Callable[[float, float], Awaitable[None]]
"""Tells a held call's caller it still waits: the seconds waited so far, and
the seconds of the whole wait."""


ItemKind = Literal[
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
"""An item's kinds, as `reference.json` lists them."""

LIST_LIMIT_DEFAULT = 100
LIST_LIMIT_MAX = 1000
FIND_LIMIT_DEFAULT = 50
FIND_LIMIT_MAX = 200
"""The pages of `list_files` and `list_items`, and of `find_files`: KubeCoder's
fleet adapter's (F150.5, F150.8)."""


_PAGED = ConfigDict(alias_generator=to_camel, populate_by_name=True)
"""A page's and a read's fields in the fleet's file tools' names: `totalCount`,
`limitHit`, `isDirectory`, `lineCut`."""

TotalCount = Annotated[int, Field(description="The count of every entry, on any page")]

LimitHit = Annotated[
    bool,
    Field(description="Whether more remain past this page: page on with `offset`"),
]


class ListedItem(BaseModel):
    """An item of a project; a field with nothing to say is left out."""

    model_config = ConfigDict(populate_by_name=True)

    seq: int = Field(description="Its number among the project's items")
    kind: str = Field(description="Its kind, a code of `reference.json`'s `item_kinds`")
    title: str | None = Field(default=None, description="Its title")
    path: str | None = Field(
        default=None,
        description=(
            "Its file, a path `read_file` takes; left out for an item with no"
            " file, a work item and a wait among them"
        ),
    )
    created_at: str = Field(description="When it was added, in UTC")
    done_cause: str | None = Field(
        default=None,
        description=(
            "How it came to be done: `answered`, `marked`, `settled`,"
            " `turn_ended`, `finished`, `cancelled` or `withdrawn`; left out"
            " while it is open"
        ),
    )
    for_: str | None = Field(
        default=None,
        alias="for",
        description="The handle of the person it is for; left out for one for no one",
    )
    urgent: bool = Field(
        default=False, description="True for an urgent item; left out otherwise"
    )

    @model_serializer(mode="wrap")
    def _said(self, fields: SerializerFunctionWrapHandler) -> dict[str, Any]:
        """The fields that say something: one that is none or false is
        dropped (F150.8)."""
        return {
            name: value
            for name, value in fields(self).items()
            if value is not None and value is not False
        }


class Items(BaseModel):
    """A page of a project's items."""

    model_config = _PAGED

    items: list[ListedItem] = Field(
        description="A row per item, in the order they were added"
    )
    total_count: TotalCount
    limit_hit: LimitHit


class FileEntry(BaseModel):
    """A file or a folder of a folder."""

    model_config = _PAGED

    path: str = Field(
        description=(
            "Its path from the root, which the other file tools take; a"
            " folder's ends with `/`"
        )
    )
    is_directory: bool = Field(description="Whether it is a folder")


class FileListing(BaseModel):
    """A page of what a folder holds."""

    model_config = _PAGED

    files: list[FileEntry] = Field(description="Its folders first, then its files")
    total_count: TotalCount
    limit_hit: LimitHit


class FoundFiles(BaseModel):
    """A page of the files a glob matches."""

    model_config = _PAGED

    pattern: str = Field(description="The glob that was matched")
    files: list[str] = Field(
        description="The matching files' paths from the root, in path order"
    )
    total_count: TotalCount
    limit_hit: LimitHit


class FileText(BaseModel):
    """A text file as it was read."""

    model_config = _PAGED

    content: str = Field(
        description="The lines read, each under its number in the file: `N: line`"
    )
    sha256: str = Field(description="The hash of the whole file's bytes")
    total_count: int = Field(description="The count of the file's lines")
    limit_hit: bool = Field(
        description="Whether a range or a tail was cut at 2,000 lines or 128 KB"
    )
    line_cut: bool = Field(
        description="Whether the content is one line cut short, over 128 KB on its own"
    )


class _Routes:
    """One surface's routes, under `/tools/<surface>/`."""

    def __init__(
        self,
        surface: str,
        base_url: str,
        transport: httpx.AsyncBaseTransport | None,
    ) -> None:
        self._surface = surface
        self._base_url = base_url
        self._http = httpx.AsyncClient(
            base_url=base_url, timeout=_TIMEOUT, transport=transport
        )

    async def aclose(self) -> None:
        await self._http.aclose()

    async def _post(
        self,
        route: str,
        authorization: str,
        tool_use_id: str | None,
        body: dict[str, Any],
    ) -> Any:
        return await self._send("POST", route, authorization, tool_use_id, body)

    async def _send(
        self,
        method: str,
        route: str,
        authorization: str,
        tool_use_id: str | None,
        body: dict[str, Any],
    ) -> Any:
        headers = {"Authorization": authorization}
        if tool_use_id is not None:
            headers[TOOL_USE_ID_HEADER] = tool_use_id
        try:
            response = await self._http.request(
                method, f"/tools/{self._surface}/{route}", json=body, headers=headers
            )
        except httpx.RequestError as exc:
            raise ToolError(
                f"Cannot call {self._surface} because Pilot's API at"
                f" {self._base_url} did not answer ({type(exc).__name__})"
            ) from exc
        if response.is_error:
            raise ToolError(_refusal(response))
        return response.json()


class PilotWorkApi(_Routes):
    def __init__(
        self, base_url: str, transport: httpx.AsyncBaseTransport | None = None
    ) -> None:
        """`transport` answers in place of the network, in the suite."""
        super().__init__("pilot-work", base_url, transport)

    async def register_document(
        self, authorization: str, tool_use_id: str | None, path: str
    ) -> RegisteredDocument:
        answer = await self._post(
            "documents", authorization, tool_use_id, {"path": path}
        )
        return RegisteredDocument.model_validate(answer)

    async def attach_file(
        self,
        authorization: str,
        tool_use_id: str | None,
        path: str,
        to: uuid.UUID | None,
    ) -> AttachedFiles:
        body = {"path": path} if to is None else {"path": path, "to": str(to)}
        answer = await self._post("attachments", authorization, tool_use_id, body)
        return AttachedFiles.model_validate(answer)

    async def set_progress(self, authorization: str, steps: list[Step]) -> Progress:
        """No tool-use id is sent: the call records no effect to name it."""
        body = {"steps": [step.model_dump(exclude_none=True) for step in steps]}
        answer = await self._send("PUT", "progress", authorization, None, body)
        return Progress.model_validate(answer)

    async def set_progress_step(
        self, authorization: str, code: str, state: StepState
    ) -> Progress:
        """No tool-use id is sent: the call records no effect to name it."""
        body = {"code": code, "state": state}
        answer = await self._send("PATCH", "progress", authorization, None, body)
        return Progress.model_validate(answer)

    async def seed_step_timings(
        self, authorization: str, timings: list[StepTiming]
    ) -> SeededStepTimings:
        """No tool-use id is sent: the call records no effect to name it."""
        body = {
            "timings": [
                timing.model_dump(mode="json", exclude_none=True) for timing in timings
            ]
        }
        answer = await self._post("step-timings", authorization, None, body)
        return SeededStepTimings.model_validate(answer)

    async def register_debrief(
        self,
        authorization: str,
        debrief: str,
        entries: list[DebriefEntry],
        subject: str | None,
        completes: bool,
        figures: str | None,
    ) -> RegisteredDebrief:
        """No tool-use id is sent: the call records no effect to name it."""
        body = {
            "debrief": debrief,
            "entries": [entry.model_dump(exclude_none=True) for entry in entries],
            "subject": subject,
            "completes": completes,
            "figures": figures,
        }
        answer = await self._post("debrief", authorization, None, body)
        return RegisteredDebrief.model_validate(answer)


class PilotStoreApi(_Routes):
    def __init__(
        self, base_url: str, transport: httpx.AsyncBaseTransport | None = None
    ) -> None:
        """`transport` answers in place of the network, in the suite."""
        super().__init__("pilot-store", base_url, transport)

    async def add_item(
        self, authorization: str, tool_use_id: str | None, item: NewItem
    ) -> Added:
        body = item.model_dump(by_alias=True, exclude_defaults=True, mode="json")
        answer = await self._post("items", authorization, tool_use_id, body)
        return Added.model_validate(answer)

    async def attach_file(
        self,
        authorization: str,
        tool_use_id: str | None,
        *,
        source: str,
        to: uuid.UUID | None,
    ) -> AttachedMaterial:
        body = {"source": source} | _given(to=None if to is None else str(to))
        answer = await self._post("attachments", authorization, tool_use_id, body)
        return AttachedMaterial.model_validate(answer)

    async def answer(
        self,
        authorization: str,
        tool_use_id: str | None,
        *,
        block: str,
        value: str,
        person: str,
        note: str | None,
        to: str | None,
    ) -> Recorded:
        body = {"block": block, "value": value, "for": person}
        body |= _given(note=note, to=to)
        answer = await self._post("answers", authorization, tool_use_id, body)
        return Recorded.model_validate(answer)

    async def mark(
        self,
        authorization: str,
        tool_use_id: str | None,
        *,
        item: uuid.UUID,
        mark: Mark,
        person: str | None,
        note: str | None,
    ) -> Recorded:
        body = {"item": str(item), "mark": mark}
        body |= _given(**{"for": person}, note=note)
        answer = await self._post("marks", authorization, tool_use_id, body)
        return Recorded.model_validate(answer)

    async def cancel_ask(
        self,
        authorization: str,
        tool_use_id: str | None,
        *,
        item: uuid.UUID,
        person: str,
    ) -> Recorded:
        answer = await self._post(
            "cancellations",
            authorization,
            tool_use_id,
            {"item": str(item), "for": person},
        )
        return Recorded.model_validate(answer)

    async def stop_work(
        self,
        authorization: str,
        tool_use_id: str | None,
        *,
        item: uuid.UUID,
        reason: str | None,
    ) -> Recorded:
        body = {"item": str(item)} | _given(reason=reason)
        answer = await self._post("stops", authorization, tool_use_id, body)
        return Recorded.model_validate(answer)

    async def add_researches(
        self,
        authorization: str,
        tool_use_id: str | None,
        *,
        item: uuid.UUID,
        blocks: list[str],
    ) -> Researched:
        body = {"item": str(item), "blocks": blocks}
        answer = await self._post("researches", authorization, tool_use_id, body)
        return Researched.model_validate(answer)

    async def finish(
        self, authorization: str, tool_use_id: str | None, *, archive: bool
    ) -> Recorded:
        answer = await self._post(
            "finish", authorization, tool_use_id, {"archive": archive}
        )
        return Recorded.model_validate(answer)

    async def ask_writer(
        self,
        authorization: str,
        tool_use_id: str | None,
        *,
        block: str,
        question: str,
    ) -> Asked:
        body = {"block": block, "question": question}
        answer = await self._post("writer-questions", authorization, tool_use_id, body)
        return Asked.model_validate(answer)

    async def write_notable(
        self, authorization: str, tool_use_id: str | None, *, text: str
    ) -> Written:
        answer = await self._post("notable", authorization, tool_use_id, {"text": text})
        return Written.model_validate(answer)

    async def note(
        self,
        authorization: str,
        tool_use_id: str | None,
        *,
        item: uuid.UUID,
        block: str | None,
        text: str | None,
        suggested_answer: str | None,
        suggested_note: str | None,
        offer: str | None,
    ) -> Standing:
        body = {"item": str(item)} | _given(
            block=block,
            text=text,
            suggested_answer=suggested_answer,
            suggested_note=suggested_note,
            offer=offer,
        )
        answer = await self._post("notes", authorization, tool_use_id, body)
        return Standing.model_validate(answer)

    async def alert(
        self,
        authorization: str,
        tool_use_id: str | None,
        *,
        item: uuid.UUID,
        text: str | None,
        awaits: str | None,
    ) -> Standing:
        body = {"item": str(item)} | _given(text=text, awaits=awaits)
        answer = await self._post("alerts", authorization, tool_use_id, body)
        return Standing.model_validate(answer)


class PilotProjectsApi:
    def __init__(
        self,
        base_url: str,
        credential: ServiceCredential,
        transport: httpx.AsyncBaseTransport | None = None,
        clock: Clock | None = None,
    ) -> None:
        """`transport` answers in place of the network and `clock` tells the
        time in place of the system's, in the suite."""
        self._base_url = base_url
        self._credential = credential
        self._clock = _SystemClock() if clock is None else clock
        self._http = httpx.AsyncClient(
            base_url=base_url, timeout=_TIMEOUT, transport=transport
        )

    async def aclose(self) -> None:
        await self._http.aclose()
        await self._credential.aclose()

    async def list_projects(self, caller: Caller, archived: bool) -> Projects:
        answer = await self._get(
            "/api/projects", caller, {"archived": "true" if archived else "false"}
        )
        return Projects(
            projects=[
                ListedProject(
                    id=row["id"],
                    folder=row["address"],
                    name=row["name"],
                    state=row["state"],
                    status=row["status"],
                )
                for row in answer["projects"]
            ]
        )

    async def get_project(self, caller: Caller, project: str) -> ProjectHead:
        head = await self._get("/api/projects/head", caller, {"address": project})
        # A finished project's settings as at its finish, not its switches,
        # which its Finish turned off (F150.7).
        finished_with = head["finished_with"]
        settings = head if finished_with is None else finished_with
        return ProjectHead(
            id=head["id"],
            folder=head["address"],
            name=head["name"],
            state=head["state"],
            archived=head["archived"],
            status=head["status"],
            autopilot=settings["autopilot"],
            unattended=settings["unattended"],
            members=[member["handle"] for member in head["members"]],
            progress=PlanProgress.model_validate(head["progress"]),
            running_work=[
                RunningWork(
                    seq=work["seq"],
                    title=work["title"],
                    environment=work["environment"],
                    in_progress=work["in_progress"],
                    eta=(
                        None if work["eta"] is None else Eta.model_validate(work["eta"])
                    ),
                )
                for work in head["running_work"]
            ],
            open_items=head["open_items"],
            url=head["url"],
        )

    async def start_project(
        self,
        caller: Caller,
        brief: str,
        title: str | None,
        person: str | None,
        *,
        autopilot: bool,
        unattended: bool,
    ) -> StartedProject:
        body: dict[str, str | bool] = {"words": brief}
        body |= _given(title=title, **{"for": person})
        body |= {
            name: True
            for name, on in (("autopilot", autopilot), ("unattended", unattended))
            if on
        }
        draft = await self._send("POST", "/api/projects", caller, body=body)
        return StartedProject(id=draft["id"], folder=draft["address"], url=draft["url"])

    async def list_items(
        self,
        caller: Caller,
        project: str,
        *,
        open_only: bool,
        kind: ItemKind | None,
        offset: int,
        limit: int,
    ) -> Items:
        query = {"address": project, "open": "true" if open_only else "false"}
        answer = await self._get(
            "/api/projects/items", caller, query | _given(kind=kind)
        )
        page, total, more = _page(answer["items"], offset, limit)
        return Items(
            items=[
                ListedItem.model_validate({**row, "for": row["for_handle"]})
                for row in page
            ],
            total_count=total,
            limit_hit=more,
        )

    async def list_files(
        self, caller: Caller, path: str, offset: int, limit: int
    ) -> FileListing:
        answer = await self._get("/api/tree/entries", caller, {"path": path})
        page, total, more = _page(answer["entries"], offset, limit)
        return FileListing(
            files=[
                FileEntry(path=entry["path"], is_directory=entry["is_directory"])
                for entry in page
            ],
            total_count=total,
            limit_hit=more,
        )

    async def find_files(
        self, caller: Caller, pattern: str, offset: int, limit: int
    ) -> FoundFiles:
        answer = await self._get("/api/tree/matches", caller, {"pattern": pattern})
        page, total, more = _page(answer["paths"], offset, limit)
        return FoundFiles(
            pattern=pattern, files=page, total_count=total, limit_hit=more
        )

    async def read_file(
        self,
        caller: Caller,
        path: str,
        *,
        start_line: int | None,
        end_line: int | None,
        tail_lines: int | None,
    ) -> FileText:
        lines = {
            "start_line": start_line,
            "end_line": end_line,
            "tail_lines": tail_lines,
        }
        query = {"path": path} | {
            name: str(number) for name, number in lines.items() if number is not None
        }
        return FileText.model_validate(await self._get("/api/tree/text", caller, query))

    async def find_repositories(
        self, caller: Caller, text: str | None
    ) -> RepositoryIndex:
        return RepositoryIndex.model_validate(
            await self._get("/api/repositories", caller, _given(q=text))
        )

    async def start_conversation(
        self, caller: Caller, project: str, text: str
    ) -> Conversation:
        body = {"address": project, "words": text}
        opened = await self._send("POST", "/api/conversations", caller, body=body)
        return _conversation(opened)

    async def send(
        self, caller: Caller, conversation: uuid.UUID, text: str
    ) -> SentMessage:
        """A message whose send failed is the tool's error, the Turn's own."""
        turn = await self._send(
            "POST",
            f"/api/conversations/{conversation}/messages",
            caller,
            body={"words": text},
        )
        if turn["error"] is not None:
            raise ToolError(turn["error"])
        return SentMessage(turn=turn["seq"])

    async def get_conversation(
        self, caller: Caller, conversation: uuid.UUID
    ) -> Conversation:
        return _conversation(
            await self._get(f"/api/conversations/{conversation}", caller, {})
        )

    async def list_conversations(
        self, caller: Caller, project: str | None
    ) -> Conversations:
        answer = await self._get("/api/conversations", caller, _given(address=project))
        return Conversations(
            conversations=[_conversation(row) for row in answer["conversations"]]
        )

    async def interrupt(self, caller: Caller, conversation: uuid.UUID) -> Conversation:
        return _conversation(
            await self._send(
                "POST", f"/api/conversations/{conversation}/interrupt", caller
            )
        )

    async def end_conversation(
        self, caller: Caller, conversation: uuid.UUID
    ) -> Conversation:
        return _conversation(
            await self._send("POST", f"/api/conversations/{conversation}/end", caller)
        )

    async def get_response(
        self,
        caller: Caller,
        conversation: uuid.UUID,
        wait_seconds: float,
        still_running: StillRunning,
    ) -> TurnResponse:
        """Pilot's reply as it stands once no turn of the conversation is in
        flight, or once `wait_seconds` have passed, whichever comes first:
        the conversation asked every `POLL_SECONDS` where it stands, each ask
        answered at once, and `still_running` told every `PROGRESS_SECONDS`
        meanwhile. A reply read `running` before the wait is over, a turn
        started since the ask, is waited on."""
        path = f"/api/conversations/{conversation}"
        started = self._clock.now()
        reported = started
        while True:
            over = self._clock.now() - started >= wait_seconds
            if over or not await self._in_flight(caller, path):
                reply = TurnResponse.model_validate(
                    await self._get(f"{path}/response", caller, {})
                )
                if over or reply.state != "running":
                    return reply
            now = self._clock.now()
            if now - reported >= PROGRESS_SECONDS:
                await still_running(now - started, wait_seconds)
                reported = now
            left = started + wait_seconds - self._clock.now()
            await self._clock.sleep(max(0.0, min(POLL_SECONDS, left)))

    async def _in_flight(self, caller: Caller, path: str) -> bool:
        """Whether a turn of the conversation at `path` is in flight, asked
        under `_POLL_TIMEOUT`."""
        standing = await self._send("GET", path, caller, timeout=_POLL_TIMEOUT)
        in_flight: bool = standing["in_flight"]
        return in_flight

    async def load_workflow_views(
        self,
        caller: Caller,
        views: list[WorkflowView],
        ratios: list[WorkflowRatio],
    ) -> LoadedWorkflow:
        body = {
            "views": [view.model_dump(exclude_none=True) for view in views],
            "ratios": [ratio.model_dump(exclude_none=True) for ratio in ratios],
        }
        return LoadedWorkflow.model_validate(
            await self._send("PUT", "/api/dashboard/workflow", caller, body=body)
        )

    async def find_work(
        self, caller: Caller, words: str, kind: str | None, project: str | None
    ) -> FoundWork:
        query = {"words": words} | _given(kind=kind, project=project)
        return FoundWork.model_validate(
            await self._get("/api/dashboard/things", caller, query)
        )

    async def read_work(
        self,
        caller: Caller,
        thing: str,
        sections: Sequence[DigestSection],
        gap_min: int,
    ) -> WorkDigest:
        query = {"thing": thing, "gap_min": str(gap_min)} | _listed(sections=sections)
        return WorkDigest.model_validate(
            await self._get("/api/dashboard/digest", caller, query)
        )

    async def read_view(
        self, caller: Caller, state: str, things: Sequence[str], rows: int
    ) -> ViewInWords:
        query = {"state": state, "rows": str(rows)} | _listed(things=things)
        return ViewInWords.model_validate(
            await self._get("/api/dashboard/words", caller, query)
        )

    async def describe_data(
        self,
        caller: Caller,
        part: MasterDataPart,
        keys: Sequence[str],
        dimension: str | None,
        state: str | None,
        words: str | None,
    ) -> MasterData:
        query = (
            {"part": part}
            | _listed(keys=keys)
            | _given(dimension=dimension, state=state, words=words)
        )
        return MasterData.model_validate(
            await self._get("/api/dashboard/master-data", caller, query)
        )

    async def _get(self, path: str, caller: Caller, query: Query) -> Any:
        return await self._send("GET", path, caller, query=query)

    async def _send(
        self,
        method: str,
        path: str,
        caller: Caller,
        *,
        query: Query | None = None,
        body: dict[str, Any] | None = None,
        timeout: httpx.Timeout = _TIMEOUT,
    ) -> Any:
        headers = {"Authorization": await self._credential.authorization()}
        headers |= caller.headers()
        try:
            response = await self._http.request(
                method,
                path,
                params=query,
                json=body,
                headers=headers,
                timeout=timeout,
            )
        except httpx.RequestError as exc:
            raise ToolError(
                "Cannot call pilot-projects because Pilot's API at"
                f" {self._base_url} did not answer ({type(exc).__name__})"
            ) from exc
        if response.is_error:
            raise ToolError(_refusal(response))
        return response.json()


def _conversation(row: dict[str, Any]) -> Conversation:
    """A conversation as the API answers it, in the surface's words."""
    return Conversation(
        id=row["id"],
        project=row["project_id"],
        environment=row["environment"],
        session=row["session"],
        opened_at=row["opened_at"],
        closed_at=row["closed_at"],
        close_cause=row["close_cause"],
        turns=row["turns"],
        running=row["in_flight"],
    )


def _page[T](rows: list[T], offset: int, limit: int) -> tuple[list[T], int, bool]:
    """The `limit` rows from `offset`, the count of them all, and whether
    more remain past the page."""
    return rows[offset : offset + limit], len(rows), offset + limit < len(rows)


def _given(**values: str | None) -> dict[str, str]:
    """The optional values a call was given; one it was not given is not sent."""
    return {name: value for name, value in values.items() if value is not None}


def _listed(**values: Sequence[str]) -> dict[str, list[str]]:
    """The repeated values a call was given, each sent once per value; one
    given none is not sent."""
    return {name: list(value) for name, value in values.items() if value}


def _refusal(response: httpx.Response) -> str:
    """The reason of an answer outside 2xx: the `error` of the API's envelope
    (`ApiErrorResponseSchema`), which every error its handlers build carries;
    else its status, for an answer that is not that envelope — spectree's own
    validation answer, or something other than the API at the URL."""
    try:
        error = response.json().get("error")
    except (ValueError, AttributeError):
        error = None
    if isinstance(error, str):
        return error
    return (
        f"Pilot's API answered {response.status_code} {response.reason_phrase},"
        " not its error envelope"
    )
