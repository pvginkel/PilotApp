"""The projects that Pilot manages: the list of them, one by itself, and the start of
one."""

from typing import Annotated
from uuid import UUID

from pydantic import AfterValidator, BaseModel, Field

from pilot_projects_client.work import WorkSchema


class ProjectsQuerySchema(BaseModel):
    """Which projects are asked for."""

    archived: bool = Field(
        default=False,
        description="True for the archived projects, false for every other",
    )


class ListedProjectSchema(BaseModel):
    """A project, as the list has it."""

    id: UUID = Field(description="The project's id, which names it for good")
    link: str = Field(
        description="The full link to its page, by which every call takes it too",
        examples=["https://pilot.example.com/projects/recipe-box"],
    )
    folder: str = Field(
        description=(
            "Its folder, the first segment of its files' paths: `draft-<number>` for a"
            " draft and an adopted project, its slug once created"
        ),
        examples=["recipe-box"],
    )
    name: str | None = Field(
        description="Its name, and none while a draft has no title",
        examples=["Recipe box"],
    )
    state: str = Field(
        description=(
            "`draft` until Create project, then `open`, and `finished` once finished;"
            " `adopted` for one that stands for a group of slices run before Pilot, which"
            " is archived from its birth and never opened"
        ),
        examples=["open"],
    )
    status: str | None = Field(
        description=(
            "`paused`, or `pausing` while a turn of its work still runs; else `running`"
            " while a work item of it or a job of Pilot's runs, `waiting_on_you` while an"
            " open item waits on a member, `waiting_on_event` while it waits on a card or"
            " a time, `done` once every step of its plan is done, and `idle` otherwise."
            " None unless its state is `open`"
        ),
        examples=["running"],
    )


class ProjectsSchema(BaseModel):
    """The projects that were asked for, all of them."""

    projects: list[ListedProjectSchema] = Field(
        description="In the order they were started"
    )


class ProjectQuerySchema(BaseModel):
    """Which project is asked for."""

    project: str = Field(
        min_length=1,
        description=(
            "The project's id, its folder, the folder that it had as a draft, or a link"
            " to it or to anything of it"
        ),
        examples=["recipe-box"],
    )


class PlanSchema(BaseModel):
    """How far a project's plan is."""

    done: int = Field(description="How many of its steps are done", examples=[2])
    total: int = Field(description="How many steps it has", examples=[5])
    in_progress: list[str] = Field(
        description="The titles of the steps that are being worked on, in its order",
        examples=[["Build the recipe card page"]],
    )


class ProjectSchema(ListedProjectSchema):
    """A project by itself."""

    archived: bool = Field(description="Whether it is archived")
    autopilot: bool = Field(
        description=(
            "Whether auto pilot is on. Of a `finished` project, whether it was on when"
            " the project finished"
        )
    )
    unattended: bool = Field(
        description=(
            "Whether it is unattended: Pilot creates, finishes and archives it by"
            " itself. Of a `finished` project, whether it was when the project finished"
        )
    )
    members: list[str] = Field(
        description="The handles of its members, in the order they joined",
        examples=[["ada", "ben"]],
    )
    plan: PlanSchema
    work: list[WorkSchema] = Field(
        description=(
            "Every work item of it that is open, Pilot's own jobs too, in the order of"
            " their numbers. Each is as the call on that one work item says it, but for"
            " its documents"
        )
    )
    open_items: int = Field(
        description=(
            "How many of its items are open. Its opening isn't counted, and neither is"
            " work that runs, that is `queued`, or that is `held` before its start. Work"
            " between two of its turns is counted, though its state is `running` too"
        ),
        examples=[3],
    )


def _in_words(text: str) -> str:
    if not text.strip():
        raise ValueError("It has no words")
    return text


Words = Annotated[str, AfterValidator(_in_words)]
"""What somebody says to Pilot, which has words in it."""


def _on_one_line(title: str) -> str:
    if len(title.strip().splitlines()) != 1:
        raise ValueError("It isn't one line of words")
    return title.strip()


class StartProjectSchema(BaseModel):
    """A project to start."""

    brief: Words = Field(
        description="What the project is about: the first message to Pilot in it, word for word",
        examples=["Sort the inbox. Start with the oldest card."],
    )
    title: Annotated[str, AfterValidator(_on_one_line)] | None = Field(
        default=None,
        description="Its name until Pilot gives it one of its own, on one line",
        examples=["Sort the inbox"],
    )
    person: str | None = Field(
        default=None,
        min_length=1,
        description=(
            "The handle of the person it is for, who is a member of it from the start"
        ),
        examples=["ada"],
    )
    autopilot: bool = Field(
        default=False, description="Whether auto pilot is on from the start"
    )
    unattended: bool = Field(
        default=False,
        description=(
            "Whether Pilot creates, finishes and archives it by itself. That is refused"
            " where it would have no member: nobody is named, and nobody joins the"
            " projects that a service starts"
        ),
    )


class StartedProjectSchema(BaseModel):
    """The project that was started, a draft."""

    id: UUID = Field(description="The project's id, which names it for good")
    link: str = Field(
        description="The full link to its page",
        examples=["https://pilot.example.com/projects/draft-7"],
    )
    folder: str = Field(
        description=(
            "Its folder, `draft-<number>`, which goes on naming it once it is created"
            " and has its slug"
        ),
        examples=["draft-7"],
    )
