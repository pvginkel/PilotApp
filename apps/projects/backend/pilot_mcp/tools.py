"""`pilot-work`'s tools (F85, FM §5 step 1), a worker's, `pilot-store`'s
(F86, TD §4.5), the brain's, and `pilot-projects`' (F150), any session's, each
one call to its route, but `get_response`, which holds its call while it asks
its routes where the conversation stands (`PilotProjectsApi.get_response`).

A tool's docstring is the description the session reads, and each parameter's
is in its annotation: they are the surface, not commentary
(`tests/pilot_mcp/server/` pins them). The bearer a call to the first
two carries is the API's to resolve; a tool passes it on as it came, with the
tool-use id Claude Code sends in the call's `_meta`, which the call's effect
names, where it records one. A call to `pilot-projects` hands on its caller,
never its bearer (`api.py`), and its words are the outside's (F150.3): Pilot,
a project, its items and documents, a conversation with Pilot about one,
whose tools are KubeCoder's session tools one for one (F150.10), what the
projects' work cost and how it went, read by the four data tools (F150.16),
the load of the workflow's views and ratios into the dashboard (F155.3), and
the index of where each repository of the fleet sits (F173.4).

The first's are registered here, the second's in `tools_store.py` and the
third's in `tools_projects.py`.
"""

import functools
import uuid
from collections.abc import Awaitable, Callable
from typing import Annotated, Any

from mcp.server.fastmcp import Context, FastMCP
from mcp.server.session import ServerSession
from mcp.types import CallToolResult, TextContent
from pydantic import AfterValidator, BaseModel, Field
from starlette.requests import Request

from pilot_mcp.api import (
    ENVIRONMENT_HEADER,
    SESSION_HEADER,
    WAIT_MS_DEFAULT,
    WAIT_MS_MAX,
    Caller,
    PilotWorkApi,
)
from pilot_mcp.api_work_store import (
    MAX_DEBRIEF,
    MAX_DEBRIEF_ENTRIES,
    MAX_DEBRIEF_FIGURES,
    MAX_DEBRIEF_SUBJECT,
    MAX_STEP_CODE,
    MAX_STEPS,
    MAX_TIMINGS,
    AttachedFiles,
    DebriefEntry,
    Progress,
    RegisteredDebrief,
    RegisteredDocument,
    SeededStepTimings,
    Step,
    StepState,
    StepTiming,
)

Call = Context[ServerSession, object, Request]

TOOL_USE_ID_META = "claudecode/toolUseId"
"""The `_meta` key of the tool-use id Claude Code sends with every
`tools/call`."""

LOADED_UP_FRONT = {"anthropic/alwaysLoad": True}
"""The `_meta` of a tool in `tools/list` whose schema Claude Code loads at the
session's start, where it defers any other behind its ToolSearch:
`pilot-store`'s tools carry it, `pilot-work`'s and `pilot-projects`' none."""


def _authorization(ctx: Call) -> str:
    request = ctx.request_context.request
    # Streamable HTTP hands every call its request, and the bearer gate
    # (`server.py`) admitted it only with an `Authorization` header.
    assert request is not None
    return request.headers["authorization"]


def _tool_use_id(ctx: Call) -> str | None:
    """The tool-use id the call's `_meta` carries; None from a client that
    sends none."""
    meta = ctx.request_context.meta
    value = None if meta is None else (meta.model_extra or {}).get(TOOL_USE_ID_META)
    return value if isinstance(value, str) else None


def _caller(ctx: Call) -> Caller:
    """Who calls `pilot-projects`, from the call's two headers; an empty one
    is none."""
    request = ctx.request_context.request
    # Streamable HTTP hands every call its request.
    assert request is not None
    return Caller(
        environment=request.headers.get(ENVIRONMENT_HEADER) or None,
        session=request.headers.get(SESSION_HEADER) or None,
    )


ProjectRef = Annotated[
    str,
    Field(
        min_length=1,
        description=(
            "The project's id, its folder or a link: the folder is"
            " `draft-<number>` while it is a draft, its slug once it is created;"
            " a link of Pilot's, `https://<stage>/projects/<folder>/…`, to the"
            " project or to any thing of it, names it by its folder. A draft's"
            " folder goes on naming the project after Create project, which"
            " gives it its slug, given alone or in a link; a file's path takes"
            " the slug from then"
        ),
    ),
]
"""A tool's `project` (F150.4)."""


ConversationRef = Annotated[
    uuid.UUID,
    Field(
        description=(
            "The conversation's id, as `start_conversation` and"
            " `list_conversations` answer it"
        )
    ),
]
"""A tool's `conversation` (F150.10)."""

MessageText = Annotated[
    str,
    Field(
        pattern=r"\S",
        description="Your message, in your own words. Pilot reads it verbatim",
    ),
]

WaitMs = Annotated[
    int,
    Field(
        ge=0,
        description=(
            "How long to hold for the turn's end, in ms. Defaults to"
            f" {WAIT_MS_DEFAULT} (15 min), so one call usually returns the whole"
            f" turn, and is capped at {WAIT_MS_MAX} (60 min): a larger ask is"
            " clamped down to the cap, never refused. 0 answers at once."
        ),
    ),
]
"""`get_response`'s `wait_ms` (F150.10)."""

STILL_RUNNING = "Pilot's turn is still running"
"""The message of a held `get_response`'s progress notification."""

Offset = Annotated[
    int, Field(ge=0, description="Results to skip for pagination. Default: 0.")
]

FilePath = Annotated[
    str,
    Field(
        min_length=1,
        description=(
            "The file's path from the root of the projects' files (e.g."
            " `draft-7/timeline.json`): a project's folder, then the path in it;"
            " or a link of Pilot's, for the file that holds what it names. A path"
            " that starts with `/` or climbs above the root is a"
            " `path-outside-projects` error."
        ),
    ),
]


ANSWERED_BLOCK = r"^(?:[0-9A-Fa-f-]{36}|project\.md)/\S+$"
"""A block `answer` and `mark` take: a block's id, or `project.md/<local id>`, a
block of the draft, which has no item."""

_FOR = "for"


def _taking_for[**P, R](tool: Callable[P, Awaitable[R]]) -> Callable[P, Awaitable[R]]:
    """`tool`, whose parameter `for_` the session names `for`: FastMCP calls a
    tool by its parameters' aliases, and `for` names no Python parameter."""

    @functools.wraps(tool)
    async def call(*args: Any, **arguments: Any) -> R:
        arguments["for_"] = arguments.pop(_FOR)
        return await tool(*args, **arguments)

    return call


def _as_counted(answer: BaseModel) -> CallToolResult:
    """A data tool's answer, its text the compact JSON its route sent, as
    many bytes as the route's cap counted, where FastMCP would indent it."""
    return CallToolResult(
        content=[TextContent(type="text", text=answer.model_dump_json())],
        structuredContent=answer.model_dump(mode="json"),
    )


def _says_something(debrief: str) -> str:
    """A blank debrief is refused here as its route refuses it."""
    if not debrief.strip():
        raise ValueError("a debrief has words")
    return debrief


def _names_something(subject: str | None) -> str | None:
    """A blank subject is refused here as its route refuses it."""
    if subject is not None and not subject.strip():
        raise ValueError("a subject has words")
    return subject


def _figures_say_something(figures: str | None) -> str | None:
    """Blank figures are refused here as their route refuses them."""
    if figures is not None and not figures.strip():
        raise ValueError("the figures have words")
    return figures


def _lines_say_something(text: str) -> str:
    """Blank lines are refused here as their route refuses them."""
    if not text.strip():
        raise ValueError("the lines have words")
    return text


def register_work_tools(mcp: FastMCP, api: PilotWorkApi) -> None:
    @mcp.tool()
    async def register_document(
        path: Annotated[
            str,
            Field(
                min_length=1,
                description=(
                    "The document's absolute path in this environment, under `/work`"
                ),
            ),
        ],
        ctx: Call,
    ) -> RegisteredDocument:
        """Register a decision document you wrote, by its file's absolute path
        under `/work` in this environment, to put it to the operator on your
        project's timeline. The file is read and parsed at once: a path outside
        `/work`, no file there, a file over 16 MiB, or a text whose front
        matter or blocks do not parse is refused with the reason, each fault
        with its line, and nothing is registered; fix the file and register it
        again. Answers `{id}`, the document's item id, which `attach_file`
        takes as `to`. Registering the same path again in this work item
        answers the same id. What the operator reads is the file as your turn
        leaves it: Pilot reads it again when your turn ends. Once you have
        registered your documents and attached what backs them, end your turn;
        never wait for the answers. When every document you registered is
        answered, Pilot writes each back in place, the answers in it, and
        continues this conversation as a new work item with a message naming
        the files; registering a revised file then makes a new document."""
        return await api.register_document(_authorization(ctx), _tool_use_id(ctx), path)

    @mcp.tool()
    async def attach_file(
        path: Annotated[
            str,
            Field(
                min_length=1,
                description=(
                    "The file's or the folder's absolute path in this environment,"
                    " under `/work`: a folder's every file under it"
                ),
            ),
        ],
        ctx: Call,
        to: Annotated[
            uuid.UUID | None,
            Field(
                description=(
                    "The id of the item the material backs, an item of your"
                    " project: usually the id `register_document` answered."
                    " Without it, this session's own work item"
                ),
            ),
        ] = None,
    ) -> AttachedFiles:
        """Copy material that backs a document into Pilot's record, by its
        absolute path under `/work` in this environment: a file, or a folder
        and every file under it, one attachment per file. Each is copied now,
        with this environment and its path as its source; what you change in it
        later is not seen. `to` is the id of the item the material backs,
        usually the one `register_document` just answered; without it, the
        material hangs on this session's own work item. A call that cannot copy
        every file it names — a path outside `/work`, no file there, a file
        over 16 MiB, a folder over the cap of one call, a `to` that is not an
        item of your project — attaches nothing and answers the reason. Answers
        `{ids}`, the attachments' ids, a folder's in its files' path order.
        Once you have registered your documents and attached what backs them,
        end your turn; never wait for the answers."""
        return await api.attach_file(_authorization(ctx), _tool_use_id(ctx), path, to)

    @mcp.tool()
    async def set_progress(
        steps: Annotated[
            list[Step],
            Field(
                max_length=MAX_STEPS,
                description=(
                    "Your work item's steps, in order, at most 100; `[]` removes"
                    " the list"
                ),
            ),
        ],
        ctx: Call,
    ) -> Progress:
        """Publish your work item's steps as your run moves through them,
        shown on its tile in Pilot: the whole list, in order, each step a
        `code`, your name for it, a `label`, its words, a `state`, `pending`,
        `active` or `done`, and, where it has one, a `why`, a short line shown
        under its label, a `kind`, your name for the kind of step it is,
        `marked`, whether you hold the step to be in trouble, `conversations`,
        the Claude Code session ids of the conversations that did its work,
        and, on a step the call leaves `done`, a `duration`, the whole seconds
        its work took by your own measure. The list replaces the one standing:
        a code already on it keeps its state where you give none, a new code
        starts `pending`, a code left out goes, and `[]` removes the list; a
        step's label, why, kind, mark and conversations are as you give them,
        a step given without one having none. Where the work grows, add a
        step; a second round of a step is a step of its own. Pilot stamps each
        step's start and end by its own clock, and keeps a step's kind and
        duration as its timing when a step on the list that was not done goes
        `done` with both, once. An empty or repeated code, an empty label or
        why, a state outside the three, a code over 64 characters, a label or
        a why over 120, an empty kind or one over 64 characters, a duration
        that is not a whole number from 0 to 2147483647 or stands on a step
        the call leaves not `done`, a `marked` that is not true or false, a
        conversation that is empty, over 64 characters or repeated on its
        step, over 100 conversations on a step, an unknown field or a list
        over 100 steps is refused with the reason, and nothing changes.
        Answers `{steps}`, the list as it stands."""
        return await api.set_progress(_authorization(ctx), steps)

    @mcp.tool()
    async def set_progress_step(
        code: Annotated[
            str,
            Field(
                min_length=1,
                max_length=MAX_STEP_CODE,
                description="The code of a step on your work item's list",
            ),
        ],
        state: Annotated[StepState, Field(description="`pending`, `active` or `done`")],
        ctx: Call,
    ) -> Progress:
        """Move one step of your work item's list to `pending`, `active` or
        `done`, by its code, as your run moves through it; every step keeps
        its place. Pilot stamps each step's start and end by its own clock. A
        code not on the list or a state outside the three is refused with the
        reason, and nothing changes; `set_progress` adds a step. Answers
        `{steps}`, the list as it stands."""
        return await api.set_progress_step(_authorization(ctx), code, state)

    @mcp.tool()
    async def seed_step_timings(
        timings: Annotated[
            list[StepTiming],
            Field(
                min_length=1,
                max_length=MAX_TIMINGS,
                description="The timings, each key once, 1 to 1,000",
            ),
        ],
        ctx: Call,
    ) -> SeededStepTimings:
        """Publish the finished steps of past runs in your work item's
        repository as timings, which Pilot keeps beside the ones
        `set_progress` leaves of a run's steps: each timing a `key`, your
        name for it, unique within the repository, a `kind`, your name for
        the kind of step it was, as `set_progress` takes a step's,
        `ended_at`, when the step ended, a date and time with its offset, a
        `duration`, the whole seconds its work took by the run's own measure,
        and, where you know it, `listed_ahead`, whether the step stood
        pending on its run's list before it began. The timings hang on this
        work item, in its repository: its own, else its environment's. A key
        the repository has a timing of already, whichever work item published
        it, has that timing replaced whole, a `listed_ahead` you leave out
        leaving none. Pilot reads nothing out of a key, and a timing takes no
        mark. A call takes 1 to 1,000 timings; publish more in several calls.
        A work item placed in no repository, a key repeated in the call, an
        empty key or one over 200 characters, an empty kind or one over 64
        characters, an `ended_at` that is not a text of a date and time with
        its offset, a duration that is not a whole number from 0 to
        2147483647, a `listed_ahead` that is not true or false, an unknown
        field, no timings or over 1,000 is refused with the reason, and
        nothing is written. Answers `{timings}`, the number of timings
        written."""
        return await api.seed_step_timings(_authorization(ctx), timings)

    @mcp.tool()
    async def register_debrief(
        debrief: Annotated[
            str,
            Field(
                min_length=1,
                max_length=MAX_DEBRIEF,
                description=(
                    "Your account of how the run went, in your own words, at most"
                    " 16,000 characters"
                ),
            ),
            AfterValidator(_says_something),
        ],
        entries: Annotated[
            list[DebriefEntry],
            Field(
                min_length=1,
                max_length=MAX_DEBRIEF_ENTRIES,
                description="The run's accounts, in order, 1 to 500",
            ),
        ],
        ctx: Call,
        subject: Annotated[
            str | None,
            Field(
                min_length=1,
                max_length=MAX_DEBRIEF_SUBJECT,
                description=(
                    "What your debrief is an account of, as your workflow names it,"
                    " at most 120 characters: the debriefs of one subject come"
                    " together in one notice, titled with it"
                ),
            ),
            AfterValidator(_names_something),
        ] = None,
        completes: Annotated[
            bool,
            Field(
                strict=True,
                description=(
                    "Whether your debrief completes its subject's account, true"
                    " where left out; false where a later debrief of the same"
                    " subject completes it, which takes a subject"
                ),
            ),
        ] = True,
        figures: Annotated[
            str | None,
            Field(
                min_length=1,
                max_length=MAX_DEBRIEF_FIGURES,
                description=(
                    "The run's figures as your workflow gives them, at most 8,000"
                    " characters: Pilot reads them with your debrief and shows"
                    " them nowhere"
                ),
            ),
            AfterValidator(_figures_say_something),
        ] = None,
    ) -> RegisteredDebrief:
        """Hand Pilot your work item's debrief, once, before your turn ends:
        `debrief`, your own account of how the run went, and `entries`, every
        account of the run in order, each with the `section` of the run it
        ran in, its `round` of that part, its `role`, its `duration` in whole
        seconds, at most one of its `words` and `passed`, a pass or a fail,
        and, on an entry that opens a round past the first, its `why`; with
        it, `subject`, what the debrief is an account of, `completes`, false
        where a later debrief of the same subject completes it, and
        `figures`, the run's figures as your workflow gives them. Pilot
        stores them as you give them and shows them behind the work item's
        Debrief once your turn ends, the figures nowhere; a subject's
        debriefs come together in one notice on the project's timeline once
        Pilot's pass after the turn of the work item whose debrief completes
        it has ended. A second call is refused with the reason, and nothing
        changes. A call outside the limits — an
        empty debrief or one over 16,000 characters, no entries or over 500,
        an empty section, role, words or why, a section or a why over 120
        characters, a role over 64, words over 4,000, a round under 1, a
        duration under 0, both words and passed, an unknown field in an
        entry, an empty subject or one over 120 characters, `completes` false
        without a subject, empty figures or ones over 8,000 characters — is
        refused with each fault, and nothing is stored. Answers `{entries}`,
        the number of entries stored."""
        if not completes and subject is None:
            raise ValueError("a debrief that does not complete names its subject")
        return await api.register_debrief(
            _authorization(ctx), debrief, entries, subject, completes, figures
        )
