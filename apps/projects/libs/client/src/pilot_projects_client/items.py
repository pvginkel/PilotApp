"""A project's items, in the list of them."""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, Field

from pilot_projects_client.projects import ProjectQuerySchema


class ItemsQuerySchema(ProjectQuerySchema):
    """Which items are asked for: those of one project."""

    open_only: bool = Field(
        default=True, description="True for the open items alone, false for every one"
    )
    kind: str | None = Field(
        default=None,
        description="The one kind that is asked for, and every kind without it",
        examples=["decision"],
    )


class ListedItemSchema(BaseModel):
    """An item, as the list has it."""

    id: UUID = Field(description="The item's id")
    link: str = Field(
        description="The full link to it",
        examples=["https://pilot.example.com/projects/recipe-box/items/3-the-palette"],
    )
    number: int = Field(description="Its number in its project", examples=[3])
    kind: str = Field(
        description=(
            "What it is. For a person to answer or to do: `decision`, `question`,"
            " `action`, `confirmation`, `document`, which can hold several of these, or"
            " `archive_question`. For a person to read: `opening`, the project's first"
            " message, `notice`, `review` or `debrief_notice`. Of Pilot's: `work`, a"
            " work item, `card_wait` or `timed_wait`"
        ),
        examples=["decision"],
    )
    title: str | None = Field(
        description="Its title, and none where it has none", examples=["The palette"]
    )
    path: str | None = Field(
        description=(
            "Its file's path among the projects' files, and none where it has no file:"
            " a work item, a wait, a debrief's notice, and a document that Pilot has"
            " still to read"
        ),
        examples=["recipe-box/items/3-the-palette.md"],
    )
    created_at: datetime = Field(
        description="When it was made", examples=["2026-12-24T09:30:00Z"]
    )
    done_cause: str | None = Field(
        description=(
            "How it was done, and none while it is open: `answered`; `marked`, a person"
            " said that it is done, or Pilot that a wait is over; `settled`, by Pilot;"
            " `turn_ended`, a work item's run is over; `finished`, with its project;"
            " `cancelled`, it was called off; or `withdrawn`, a job of Pilot's was"
            " before it began"
        ),
        examples=["answered"],
    )
    person: str | None = Field(
        description="The handle of the person it is for, and none where it is for nobody",
        examples=["ada"],
    )
    urgent: bool = Field(description="Whether it is urgent")


class ItemsSchema(BaseModel):
    """The items that were asked for, all of them."""

    items: list[ListedItemSchema] = Field(description="In the order of their numbers")
