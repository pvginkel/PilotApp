"""Schemas for GET /api/projects/ui/dashboard/items and a conversation's calls, a view's
items (F165); and for a conversation's reading in the reader, its blocks under
the size rule (F154.7, F165.7).
"""

import uuid
from datetime import datetime
from typing import Annotated, Literal

from pilot_collection.reading import (
    AttachmentBlockSchema,
    ImageBlockSchema,
    SyntheticBlockSchema,
    SystemBlockSchema,
    TextBlockSchema,
    ThinkingBlockSchema,
    ToolCallBlockSchema,
    ToolResultBlockSchema,
)
from pydantic import AwareDatetime, BaseModel, Field

from app.schemas.dashboard import (
    EventDetailSchema,
    Format,
    GrainSchema,
    Key,
    RowsDimensionSchema,
    SpanSchema,
    StateQuerySchema,
)
from app.schemas.projects import MemberSchema


class ItemColumnSchema(BaseModel):
    """A figure an item carries."""

    key: str = Field(examples=["cost"])
    label: str = Field(examples=["Cost"])
    format: Format
    kinds: list[str] | None = Field(
        description="The token kinds it splits by, where it has them"
    )


class ShownSchema(BaseModel):
    """The value of a dimension shown with an item."""

    key: Key = Field(description="The value, typed as its dimension reads it")
    label: str | None = Field(description="Its label; null where the key is its own")


class ItemSchema(BaseModel):
    """An item."""

    key: Key = Field(
        description=(
            "The item, typed as its grain reads it: an event's key is its kind "
            "and the id of the row that records it; null on a Turn standing in "
            "for its Calls"
        )
    )
    label: str | None = Field(
        description="Its name; null where the key is its own, as an event's is"
    )
    first: datetime | None = Field(description="Its first row's moment")
    last: datetime | None = Field(description="Its last row's moment")
    values: list[float | None] = Field(
        description=(
            "Each of the grain's figures, taken together over its rows; a call's "
            "events are all it holds, whatever the view's scope keeps"
        )
    )
    kinds: list[list[float] | None] = Field(
        description="Each figure's split by its token kinds, null for one without"
    )
    shown: list[ShownSchema] = Field(
        description="Each dimension of `shows`, on an item that is one row"
    )
    focus: bool = Field(description="Whether it is the view's focus")
    conversation: uuid.UUID | None = Field(
        description="An item that is one row: its thread"
    )
    session: uuid.UUID | None = Field(
        description="An item that is one row: its Session of Pilot's"
    )
    turn_seq: int | None = Field(description="An item that is one row: its Turn")
    call: int | None = Field(description="An item that is one row: its Call")
    detail: EventDetailSchema | None = Field(description="An event's detail")


class SelectedSchema(BaseModel):
    """The row of the view the items are of."""

    key: Key = Field(description="Its key, null for the row with none")


class OpenedSchema(BaseModel):
    """The item whose calls the items are."""

    grain: str = Field(examples=["conversation"])
    key: Key


class ItemsResponseSchema(BaseModel):
    """A view's items."""

    address: str = Field(
        description="The view's address, its state in its normal form after `#dash/`"
    )
    look: list[str] = Field(
        description="Its look-only parts as the address writes them"
    )
    notes: list[str] = Field(description="A note for each part it dropped")
    zone: str = Field(examples=["Europe/Amsterdam"])
    window: list[SpanSchema] | None = Field(
        description="The time it reads; null for all time, empty for none of it"
    )
    grain: GrainSchema
    by: RowsDimensionSchema = Field(
        description="The dimension the view asks its rows by"
    )
    selected: SelectedSchema | None = Field(
        description="The row the items are of; null for every row"
    )
    opened: OpenedSchema | None = Field(
        description="The item whose calls they are, where one is opened"
    )
    figures: list[ItemColumnSchema] = Field(description="What each item carries")
    shows: list[RowsDimensionSchema] = Field(
        description=(
            "The dimensions shown with an item that is one row: its grain's, a "
            "call's conversation where the calls listed lie in several"
        )
    )
    items: list[ItemSchema] = Field(description="The earliest first")
    total: int = Field(description="The items, those answered and the rest")


class CallEventSchema(BaseModel):
    """An event of a call."""

    key: str = Field(examples=["api_error:12"])
    kind: str = Field(examples=["api_error"])
    label: str = Field(examples=["API error"])
    is_error: bool
    at: datetime
    detail: EventDetailSchema


class CallSchema(ItemSchema):
    """A call of a conversation."""

    position: int | None = Field(description="Its place in its file, from 1")
    in_scope: bool = Field(description="Whether the view's window and scope hold it")
    events: list[CallEventSchema] = Field(description="In time order")


class CallsResponseSchema(BaseModel):
    """A conversation's calls over all time, with no chips."""

    address: str = Field(
        description="The view's address, its state in its normal form after `#dash/`"
    )
    look: list[str] = Field(
        description="Its look-only parts as the address writes them"
    )
    notes: list[str] = Field(description="A note for each part it dropped")
    zone: str = Field(examples=["Europe/Amsterdam"])
    window: list[SpanSchema] | None = Field(
        description="The time the view reads, which `in_scope` holds a call to"
    )
    conversation: uuid.UUID
    figures: list[ItemColumnSchema] = Field(description="What each call carries")
    shows: list[RowsDimensionSchema] = Field(
        description="The dimensions shown with each call, but their conversation"
    )
    calls: list[CallSchema] = Field(description="In their file's order")
    total: int = Field(description="The calls, those answered and the rest")


ReaderPart = Literal["received", "sent", "after"]


class MessageBlockSchema(BaseModel):
    """A message that reached the conversation and is no tool's result, with
    who sent it."""

    kind: Literal["user"]
    at: AwareDatetime = Field(description="The time of the line it stood in")
    writer: Literal["person", "brief", "parent", "notice", "unknown"] = Field(
        description=(
            "Who sent it: a person; Pilot or a script, a caller of Claude Code's "
            "SDK; the agent that started or steers a sub-agent; Claude Code "
            "itself, a notice; or, where neither the file nor a Turn of Pilot's "
            "says, unknown"
        )
    )
    person: MemberSchema | None = Field(
        description=(
            "The person who sent it in one of Pilot's chats, as an avatar draws "
            "them; null on every other message, one a person typed in Claude Code "
            "among them"
        )
    )
    text: str = Field(
        description=(
            "Its text; the person's own words alone where `person` names them, "
            "without what Pilot sent ahead of them"
        )
    )


class ReaderToolCallBlockSchema(ToolCallBlockSchema):
    """A tool the Call requested, with the result that answered it and the
    sub-agent's conversation it started."""

    conversation: uuid.UUID | None = Field(
        description=(
            "The sub-agent's conversation the call started; null where it "
            "started none, or none the record holds"
        )
    )


ReaderBlock = Annotated[
    MessageBlockSchema
    | ImageBlockSchema
    | SyntheticBlockSchema
    | AttachmentBlockSchema
    | SystemBlockSchema
    | ToolResultBlockSchema
    | TextBlockSchema
    | ThinkingBlockSchema
    | ReaderToolCallBlockSchema,
    Field(discriminator="kind"),
]
"""A block of a conversation in the reader."""


class ReadingQuerySchema(StateQuerySchema):
    """A view's state, and the batch of a conversation's calls asked."""

    batch: int | None = Field(
        default=None,
        ge=0,
        description=(
            "The batch of the calls, from 0; none, the first of `batches`, the "
            "one holding the call the state selects"
        ),
    )


class ReadingBlockQuerySchema(StateQuerySchema):
    """A view's state, and the place of one block of a conversation."""

    call: int = Field(description="The call it stands on, by its id")
    part: ReaderPart = Field(
        description=(
            "What came in before the call, what it put out, or what follows the "
            "conversation's last call"
        )
    )
    index: int = Field(ge=0, description="Its place in the part, from 0")


class ReaderBlockSchema(BaseModel):
    """A block of a conversation, cut where it is long."""

    block: ReaderBlock = Field(
        description=(
            "The block, each of its texts cut to its first 1,500 characters, "
            "the strings its tool call was given together"
        )
    )
    length: int | None = Field(
        description="Its texts' full characters where it is cut; null, whole"
    )


class ReaderCallSchema(BaseModel):
    """A call of a conversation with its blocks."""

    call: int = Field(description="The Call, by its id, as its calls name it")
    held: bool = Field(
        description="Whether the reading holds the call; one it does not has no block"
    )
    received: list[ReaderBlockSchema] = Field(
        description="What came in before it, since the call before, in order"
    )
    sent: list[ReaderBlockSchema] = Field(description="What it put out, in order")
    after: list[ReaderBlockSchema] = Field(
        description="What follows the conversation's last call, on that call alone"
    )


class PlacedBlockSchema(BaseModel):
    """A block whole, at its place."""

    call: int = Field(description="The call it stands on, by its id")
    part: ReaderPart
    index: int = Field(description="Its place in the part, from 0")
    block: ReaderBlock


class StartedBySchema(BaseModel):
    """The conversation that started a sub-agent's."""

    conversation: uuid.UUID
    label: str = Field(description="Its name", examples=["Sort the spices"])
    call: int | None = Field(
        description=(
            "The call that started it, by its id; null where the record names "
            "none, as for a sub-agent of an older Claude Code"
        )
    )


class _ReaderHeadSchema(BaseModel):
    address: str = Field(
        description="The view's address, its state in its normal form after `#dash/`"
    )
    look: list[str] = Field(
        description="Its look-only parts as the address writes them"
    )
    notes: list[str] = Field(description="A note for each part it dropped")
    conversation: uuid.UUID
    label: str = Field(description="Its name", examples=["Sort the spices"])
    started_by: StartedBySchema | None = Field(
        description=(
            "The conversation that started it, a sub-agent's; null on a main "
            "thread, and where the record does not hold the call it names"
        )
    )
    status: Literal["served", "gone", "refused"] = Field(
        description=(
            "The reading served; the transcript gone from the collector's home; "
            "or the collector refused the read, could not be reached, or is not "
            "configured"
        )
    )
    why: str | None = Field(description="Why the read was refused; null otherwise")
    total: int = Field(description="The conversation's calls in the record")
    held: int = Field(description="The calls the reader holds, the first of them")
    stopped: bool = Field(
        description="Whether the reader stopped at 2,000 calls, short of `total`"
    )
    batches: list[int] = Field(
        description=(
            "The batches of 200 calls, in the order to take them: the one "
            "holding the selected call first; empty where the reading is not "
            "served"
        )
    )
    characters: int | None = Field(
        description="What the full texts add up to; null where it is not served"
    )
    whole: bool | None = Field(
        description=(
            "Whether the full texts come in one answer, at 2,000,000 characters "
            "or less; else a block's whole as it opens; null where it is not "
            "served"
        )
    )


class ReadingResponseSchema(_ReaderHeadSchema):
    """A batch of a conversation's calls, each with its blocks cut."""

    batch: int | None = Field(
        description="The batch answered; null where none is, nor any call"
    )
    calls: list[ReaderCallSchema] = Field(description="The batch's calls, in order")


class ReadingTextsResponseSchema(_ReaderHeadSchema):
    """Every block a batch cuts, whole, where the full texts come in one
    answer."""

    texts: list[PlacedBlockSchema] = Field(
        description="Empty where they do not come in one answer"
    )


class ReadingBlockResponseSchema(_ReaderHeadSchema):
    """One block of a conversation, whole."""

    block: PlacedBlockSchema | None = Field(
        description="Null where the reading is not served"
    )
