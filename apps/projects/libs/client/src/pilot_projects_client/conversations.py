"""The conversations with Pilot about a project, each of them the calling environment's
own: it answers the service and the environment that opened it, and nobody else."""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, Field

from pilot_projects_client.projects import ProjectQuerySchema, Words


class ConversationsQuerySchema(BaseModel):
    """Which of the calling environment's conversations are asked for."""

    project: str | None = Field(
        default=None,
        min_length=1,
        description=(
            "Those about one project: its id, its folder, the folder that it had as a"
            " draft, or a link to it or to anything of it. Without it, those about any"
        ),
        examples=["recipe-box"],
    )


class SendMessageSchema(BaseModel):
    """A message to Pilot in a conversation."""

    message: Words = Field(
        description="What to say to Pilot, word for word",
        examples=["How is the scaling going?"],
    )


class StartConversationSchema(ProjectQuerySchema, SendMessageSchema):
    """A conversation to start with its first message, and the project it is about."""


class ConversationSchema(BaseModel):
    """A conversation with Pilot, as it stands."""

    id: UUID = Field(
        description="The conversation's id, by which the next call takes it"
    )
    link: str = Field(
        description="The full link to its page",
        examples=[
            "https://pilot.example.com/projects/recipe-box/conversations/"
            "0b0c4c1e-6d5b-4f0e-9a51-7f1c4b9a2d10"
        ],
    )
    project_id: UUID = Field(description="The id of the project it is about")
    environment: str = Field(
        description="The id of the environment that opened it",
        examples=["example-harbour-1a2b3c"],
    )
    session: str | None = Field(
        description="The name of the session there that opened it, and none where the"
        " call gave none",
        examples=["tides"],
    )
    opened_at: datetime = Field(
        description="When it was opened", examples=["2026-12-24T09:30:00Z"]
    )
    closed_at: datetime | None = Field(
        description="When it was closed, and none while it is open",
        examples=["2026-12-24T10:05:00Z"],
    )
    close_cause: str | None = Field(
        description=(
            "Why it was closed, and none while it is open: `ended`, by the service that"
            " opened it; `timeout`, by Pilot, some time after its last turn; or"
            " `finished`, `reopened` or `archived`, when its project was"
        ),
        examples=["ended"],
    )
    turns: int = Field(description="How many turns it has", examples=[2])
    running: bool = Field(
        description=(
            "Whether a turn of it is under way, and it takes no message: one that waits"
            " to start, one that runs, or one that was stopped and hasn't ended yet"
        )
    )


class ConversationsSchema(BaseModel):
    """The conversations that were asked for, open and closed, all of them."""

    conversations: list[ConversationSchema] = Field(
        description="In the order they were opened"
    )


class SentMessageSchema(BaseModel):
    """A message that is in its conversation, whether or not it could be sent."""

    conversation: UUID = Field(description="The conversation's id")
    turn: int = Field(
        description="The number of the turn that it is, from 1", examples=[2]
    )
    error: str | None = Field(
        description=(
            "Why Pilot didn't get it, where its send failed, and none where it was sent."
            " Its turn is over then, and the conversation takes the next message"
        )
    )


class ReplySchema(BaseModel):
    """What Pilot said to the last message of a conversation, as far as it is."""

    turn: int = Field(
        description="The number of the turn that the message is, from 1", examples=[2]
    )
    state: str = Field(
        description=(
            "`running` while a turn of the conversation is under way, so that there may"
            " be more to come; `done`; `error`, where the turn failed; or `interrupted`,"
            " where it was stopped"
        ),
        examples=["done"],
    )
    text: str | None = Field(
        description=(
            "All that Pilot wrote since the message, in order, with three dashes on a line"
            " of their own between one text and the next, and none where there is"
            " nothing. Where the turn failed, it ends with why"
        ),
        examples=["Reading the plan.\n\n---\n\nTwo of the five steps are done."],
    )
