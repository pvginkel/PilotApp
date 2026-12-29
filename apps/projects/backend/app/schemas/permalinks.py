"""Schemas for POST /api/projects/ui/permalinks/read: what links of Pilot's name, many
in one read (F185, F186; DB decision 98's table)."""

import uuid
from enum import StrEnum
from typing import Annotated

from pydantic import BaseModel, Field

from app.models.reference import BlockKind, DocumentRole, TaskStatus
from app.schemas.timeline import ItemKindCode

LINKS_MAX = 500
"""The most links one read takes."""
LINK_MAX_LENGTH = 2048


class ThingKind(StrEnum):
    """What a link names (DB 694): its project, or one of its things."""

    PROJECT = "project"
    ITEM = "item"
    BLOCK = "block"
    TASK = "task"
    NOTE = "note"
    DOCUMENT = "document"
    """One of the project's own documents: `project`, `handbook`, `journal`."""
    ATTACHMENT = "attachment"


class PermalinksReadRequestSchema(BaseModel):
    """The links to read, as they stand in text: full or short, any site's."""

    links: list[Annotated[str, Field(min_length=1, max_length=LINK_MAX_LENGTH)]] = (
        Field(
            min_length=1,
            max_length=LINKS_MAX,
            examples=[
                [
                    "https://pilot.example.com/projects/recipe-box/items/4",
                    "https://pilot.example.com/projects/recipe-box/plan/t5-print",
                ]
            ],
        )
    )


class PermalinkProjectSchema(BaseModel):
    """The project a link's folder names, which may be another than the
    text's (DB 695)."""

    id: uuid.UUID = Field(description="The project's id")
    address: str = Field(
        description="Its folder, the address its pages take", examples=["recipe-box"]
    )
    name: str | None = Field(
        description="Its name; null while its draft names it none",
        examples=["Recipe box"],
    )
    link: str = Field(
        description="Its link, the address of its page",
        examples=["https://pilot.example.com/projects/recipe-box"],
    )


class PermalinkItemSchema(BaseModel):
    """The item a link to an item, or to a block of its document, names."""

    id: uuid.UUID = Field(description="The item's id")
    seq: int = Field(description="Its number among its project's items", examples=[4])
    kind: ItemKindCode = Field(description="Its kind")
    icon_kind: ItemKindCode = Field(
        description=(
            "The kind its icon is drawn by, as the timeline draws it (F186.3, F12.1): "
            "a document's most common ask's, decisions before questions before "
            "actions and a confirmation counted as a decision, `document` where it "
            "holds none; any other item's own kind"
        ),
        examples=["decision"],
    )


class PermalinkBlockSchema(BaseModel):
    """The block a link names."""

    id: str = Field(description="Its local id", examples=["D2"])
    kind: BlockKind | None = Field(
        description="Its kind; null for a block the draft dropped"
    )
    confirmation: bool = Field(description="Whether the decision is a confirmation")


class PermalinkTaskSchema(BaseModel):
    """The plan task a link names, removed or not."""

    id: str = Field(description="Its id in the plan", examples=["t5"])
    status: TaskStatus = Field(description="Its status, which its mark is drawn by")


class PermalinkNoteSchema(BaseModel):
    """The plan note a link names, struck or not."""

    id: str = Field(description="Its id in the plan", examples=["n64"])
    step: str | None = Field(
        description="The task it is on; null for a note on the plan itself",
        examples=["t5"],
    )


class PermalinkAttachmentSchema(BaseModel):
    """The attachment a link names."""

    id: uuid.UUID = Field(description="The attachment's id, its stream's address")
    content_type: str = Field(
        description="The content type it was copied with, which its icon is drawn by",
        examples=["application/pdf"],
    )
    size: int = Field(description="Its size in bytes", examples=[2048])


class PermalinkThingSchema(BaseModel):
    """What a link names, as the record stands at the read: what a link to it
    is drawn as, what its popover shows, and what a landing on it reads."""

    kind: ThingKind = Field(
        description=(
            "What it is: the project itself, an item, a block, a plan task, a plan "
            "note, one of the project's own documents or an attachment"
        )
    )
    link: str = Field(
        description="Its full, current link, the one handed out",
        examples=[
            "https://pilot.example.com/projects/recipe-box/items/4-card-layout/blocks/D2-which-font"
        ],
    )
    name: str = Field(
        description=(
            "The words a link to it is drawn as, uncut (F186.3): a task's title, "
            "a note's summary, an item's title, a block's section's heading, else "
            "its document's title and its id, a document's title, an attachment's"
        ),
        examples=["Which font?"],
    )
    title: str = Field(
        description="The popover's title: a block's heading, else its document's title",
        examples=["Which font?"],
    )
    excerpt: str | None = Field(
        description=(
            "The first 43 words of its own text as plain text, '…' after them "
            "where it runs on; null where it has none (F186.4)"
        )
    )
    gone: bool = Field(
        description="A removed task, a struck note or a block the draft dropped"
    )
    item: PermalinkItemSchema | None = Field(
        description="The item of an item, and of a block of its document"
    )
    block: PermalinkBlockSchema | None = Field(description="A block's")
    task: PermalinkTaskSchema | None = Field(description="A plan task's")
    note: PermalinkNoteSchema | None = Field(description="A plan note's")
    role: DocumentRole | None = Field(
        description=(
            "The role of one of the project's own documents, and `draft` for a "
            "block of `project.md`"
        )
    )
    attachment: PermalinkAttachmentSchema | None = Field(description="An attachment's")


class PermalinkSchema(BaseModel):
    """A link as read."""

    link: str = Field(description="The link as asked")
    own: bool = Field(
        description=(
            "Whether it is on this stage's address, a link of Pilot's own, which "
            "opens in the page; any other is an ordinary link (F186.6)"
        )
    )
    project: PermalinkProjectSchema | None = Field(
        description="The project its folder names; null where it names none"
    )
    thing: PermalinkThingSchema | None = Field(
        description=(
            "What its path names in that project; null where it names nothing (DB 694)"
        )
    )


class PermalinksSchema(BaseModel):
    """What each link asked names, in the order asked."""

    links: list[PermalinkSchema]
