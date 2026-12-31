"""The tools on the projects as a whole."""

import functools
import uuid
from collections.abc import Awaitable, Callable
from typing import Annotated, Any, Literal

from mcp.server.fastmcp import FastMCP
from pilot_projects_client.work import WorkSchema
from pydantic import BaseModel, Field

from pilot_tools.calls import Apps, ToolCall
from pilot_tools.tools.shared import ProjectRef, in_utc
from pilot_tools.tools.work import SINCE, Eta, Why, eta_of, why_of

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


class StoppedWork(BaseModel):
    """A work item of the project that was stopped or failed."""

    seq: int = Field(description="Its number among the project's items")
    title: str = Field(description="Its title")
    environment: str | None = Field(
        description="The name of the environment it ran in; none where it had none"
    )
    state: Literal["stopped", "failed"] = Field(description="Which of the two it is")
    since: str = Field(description=SINCE)
    why: Why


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
    stopped_work: list[StoppedWork] = Field(
        description=(
            "Its work items that were stopped or failed, in their order, but for"
            " those Pilot carries on by itself"
        )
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


def _runs_or_waits_to(work: WorkSchema) -> bool:
    """Whether open work runs or waits to start. Work that Pilot carries on by itself
    after it was cut off does neither."""
    return work.state in ("queued", "running") or (
        work.state == "held" and not work.carried_on
    )


def _was_stopped(work: WorkSchema) -> bool:
    """Whether open work was stopped or failed, and stays so until somebody acts."""
    return work.state in ("stopped", "failed") and not work.carried_on


_FOR = "for"


def _taking_for[**P, Answer](
    tool: Callable[P, Awaitable[Answer]],
) -> Callable[P, Awaitable[Answer]]:
    """`tool`, whose parameter `for_` an agent calls `for`. FastMCP calls a tool by the
    names that an agent has for its parameters, and no parameter in Python can be named
    so."""

    @functools.wraps(tool)
    async def called(*args: Any, **asked: Any) -> Answer:
        asked["for_"] = asked.pop(_FOR)
        return await tool(*args, **asked)

    return called


def register_projects(server: FastMCP, apps: Apps) -> None:
    @server.tool()
    async def list_projects(
        ctx: ToolCall,
        archived: Annotated[
            bool,
            Field(
                description=(
                    "True for the archived projects; false, the default, for"
                    " every other"
                )
            ),
        ] = False,
    ) -> Projects:
        """List the projects Pilot manages, drafts included, in the order they
        were started: each one's id, folder, name, state and status. Without
        `archived` it lists every project that is not archived; with it, the
        archived ones alone. A project's `id` or `folder` is what every other
        tool takes as `project`."""
        listed = await apps.answer(
            ctx, lambda call: apps.projects.projects(call, archived=archived)
        )
        return Projects.model_validate(listed, from_attributes=True)

    @server.tool()
    async def get_project(ctx: ToolCall, project: ProjectRef) -> ProjectHead:
        """Read the head of a project Pilot manages, by its id, its folder or
        a link: its state and status, whether auto pilot is on, whether it is
        unattended, Pilot creating, finishing and archiving it itself, both as
        they stood at its finish once it is finished, its members' handles,
        where its plan stands, its work items that run, each with its number,
        title and environment, its steps in progress and the time it still
        takes as Pilot's app shows it, its work items that were stopped or
        failed, each with its number, title and environment, since when and
        why, the count of its open items and its page in Pilot's app. It
        answers no step or note of the plan and no file's content. A project
        no id, folder or link names is refused."""
        head = await apps.answer(ctx, lambda call: apps.projects.project(call, project))
        return ProjectHead(
            id=head.id,
            folder=head.folder,
            name=head.name,
            state=head.state,
            archived=head.archived,
            status=head.status,
            autopilot=head.autopilot,
            unattended=head.unattended,
            members=head.members,
            progress=PlanProgress(
                done=head.plan.done,
                total=head.plan.total,
                in_progress=head.plan.in_progress,
            ),
            running_work=[
                RunningWork(
                    seq=work.number,
                    title=work.title,
                    environment=work.environment and work.environment.name,
                    in_progress=[
                        step.label for step in work.steps if step.state == "active"
                    ],
                    eta=eta_of(work),
                )
                for work in head.work
                if _runs_or_waits_to(work)
            ],
            stopped_work=[
                StoppedWork(
                    seq=work.number,
                    title=work.title,
                    environment=work.environment and work.environment.name,
                    state=work.state,
                    since=in_utc(work.since),
                    why=why_of(work.why),
                )
                for work in head.work
                if _was_stopped(work)
            ],
            open_items=head.open_items,
            url=head.link,
        )

    @server.tool()
    @_taking_for
    async def start_project(
        ctx: ToolCall,
        brief: Annotated[
            str,
            Field(
                pattern=r"\S",
                description=(
                    "The project's brief, in your own words: what it is for and"
                    " what it is to do. Pilot reads it verbatim, as the first"
                    " message of the draft's chat"
                ),
            ),
        ],
        title: Annotated[
            str | None,
            Field(
                pattern=r"^[^\r\n]*\S[^\r\n]*$",
                description=(
                    "A title for the draft, one line, which names the project"
                    " until Pilot writes its own. Omit to leave the draft"
                    " untitled"
                ),
            ),
        ] = None,
        for_: Annotated[
            str | None,
            Field(
                alias=_FOR,
                min_length=1,
                description=(
                    "The handle of the person the project is started for, a"
                    " member of it from its start. Omit when it is for no one"
                    " person"
                ),
            ),
        ] = None,
        autopilot: Annotated[
            bool,
            Field(
                description=(
                    "True to turn auto pilot on from the draft's start, so that"
                    " Pilot goes ahead where it would otherwise ask a member to"
                    " confirm; false, the default, leaves it off"
                )
            ),
        ] = False,
        unattended: Annotated[
            bool,
            Field(
                description=(
                    "True to start the project unattended: Pilot creates,"
                    " finishes and archives it itself, and reaches its members"
                    " only with what needs them; false, the default, leaves"
                    " all three to a person"
                )
            ),
        ] = False,
    ) -> StartedProject:
        """Start a project Pilot manages, as a draft: Pilot takes `brief` as
        the first message of the draft's chat and writes the draft from it.
        Attended, the default, Pilot asks in the draft what it still has to
        know, and a draft runs no work: a person reads it in Pilot's app,
        answers what it asks and presses Create project, and the project's
        Finish and Archive are theirs too. With `unattended`, Pilot carries
        the project through its lifecycle itself: it writes the draft from the
        brief alone and creates the project, finishes it once its plan is done
        and archives it with that Finish, its members reached only by the asks
        that need them. You fire and forget: no tool creates, finishes or
        archives a project. With `autopilot`, auto pilot is on from the
        draft's start. Its members are the person `for` names and
        every person who joins the projects started on their behalf; with
        neither, an attended draft has none and waits in Pilot's project
        list, and an unattended start is refused, nobody to reach: start it
        attended or name someone. Answers `{id, folder, url}`: hold the draft
        by its `id`, which `get_project` takes, and read what Pilot wrote of
        it with `read_file`, at `<folder>/project.md`. A `for` that names no
        person is refused, as is every call while Pilot is updating, and
        nothing is started."""
        started = await apps.answer(
            ctx,
            lambda call: apps.projects.start_project(
                call,
                brief,
                title=title,
                person=for_,
                autopilot=autopilot,
                unattended=unattended,
            ),
        )
        return StartedProject(id=started.id, folder=started.folder, url=started.link)
