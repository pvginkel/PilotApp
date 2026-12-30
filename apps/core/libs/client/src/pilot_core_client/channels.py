"""The channels of Core's, by which an app's backend tells the pages at once of what they
show. The app holds a web socket open to Core, and sends one text message on it for each
event. Core hands it on to every page that asked for its channel, and keeps none."""

from typing import Any

from pydantic import BaseModel, ConfigDict, Field

MAX_MESSAGE_BYTES = 1024 * 1024
"""How large a message on the web socket may be. Core ends the web socket on which a larger
one comes."""


class ChannelEventSchema(BaseModel):
    """An event for the pages, as an app sends it to Core."""

    # An error in one names no value of it: the data can be a person's own.
    model_config = ConfigDict(hide_input_in_errors=True)

    channel: str = Field(
        description=(
            "The channel that it is on. Its name begins with the app's own and a slash,"
            " and what stands behind them is the app's to say"
        ),
        examples=["example/thing-7/log"],
    )
    name: str = Field(
        description="What happened, a word that the page knows", examples=["log_grew"]
    )
    data: Any = Field(
        description="What the page has to know of it, any JSON, which Core doesn't read",
        examples=[{"up_to": 41}],
    )


class RefusedEventSchema(BaseModel):
    """What Core says back on the web socket of an event that it dropped. The web socket
    stays open, and what comes behind is handed on."""

    refused: str = Field(description="Why it was, in words")
    channel: str | None = Field(
        default=None,
        description="The channel that it was for, where the message had one",
    )
