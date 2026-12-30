"""The tools on the projects as a whole."""

import uuid
from typing import Annotated, Literal

from mcp.server.fastmcp import FastMCP
from pydantic import BaseModel, Field

from pilot_tools.calls import Apps, ToolCall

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
