"""What `pilot-projects`' tools send the API and what it answers, the data
tools' answers aside (`api_data.py`): the projects and a project's head,
the index of the fleet's repositories, a conversation with Pilot and its
turn, the load of the workflow's views and ratios, and the pages of a
project's items and files."""

import uuid
from typing import Annotated, Any, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    SerializerFunctionWrapHandler,
    model_serializer,
)
from pydantic.alias_generators import to_camel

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
