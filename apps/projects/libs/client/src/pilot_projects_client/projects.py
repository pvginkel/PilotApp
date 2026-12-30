"""The projects that Pilot manages, in the list of them."""

from uuid import UUID

from pydantic import BaseModel, Field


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
