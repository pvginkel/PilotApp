"""Schemas of a page's stream and of the call that changes its channels."""

from typing import Annotated

from pydantic import BaseModel, Field

RequestId = Annotated[
    str,
    Field(
        pattern=r"^[^:]+$",
        description="The page's own id for its stream, without a colon",
        examples=["9f1c5e4a-6f0e-4c39-9d3b-0a3f6b1f2c11"],
    ),
]

Channel = Annotated[
    str,
    Field(
        min_length=1,
        description="The name of a channel, whichever: Core refuses none",
        examples=["example/thing-7/log"],
    ),
]


class StreamQuerySchema(BaseModel):
    """What a page asks its stream with."""

    request_id: RequestId
    channel: list[Channel] = Field(
        default=[],
        description="A channel that the stream has from its start, once for each",
    )


class ChannelsChangeSchema(BaseModel):
    """What changes of the channels of a page's stream."""

    request_id: RequestId
    add: list[Channel] = Field(
        default=[], description="The channels that the stream has from here on"
    )
    drop: list[Channel] = Field(
        default=[],
        description="Those that it has no longer, but for one that is in `add` too",
    )
