"""Chat's chats, on no project, as the browsers read them and act on them
(DB decisions 93 and 94; F178, F182)."""

import uuid
from datetime import datetime
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.models.reference import ModelFamily, ReasoningEffort, StandaloneChatKind
from app.schemas.projects import MemberSchema
from app.schemas.session_schema import SessionRecordSchema

StandaloneChatChange = Literal[
    "made", "turn_began", "turn_ended", "closed", "titled", "bound", "read"
]
"""What moved in a chat: made by its first Send, a turn of it begun by a later
send, a turn of it ended, however it ended, its run closed, its title
changed, it bound to another environment, by a pick, the bind back or the
store's switch, or a person's read mark in it moved."""


class StandaloneChatChangedSchema(BaseModel):
    """The payload of `standalone_chat_changed`: a chat moved, and an open
    list or view of it reads it again. Every person hears of it, but of a read
    mark moved, which its person alone hears; no project's event names a
    chat."""

    chat_id: uuid.UUID = Field(description="The chat's id, its address")
    change: StandaloneChatChange = Field(description="What moved")
    run_id: uuid.UUID | None = Field(
        description=(
            "The id of the run that it is about, its Session's: the one that a turn "
            "began or ended in, a made chat's first, the one closed. None for a move of "
            "the chat itself, its title, its environment or a read mark"
        )
    )


def _says_something(words: str) -> str:
    if not words.strip():
        raise ValueError("a message has words")
    return words


class StandaloneChatSendRequestSchema(BaseModel):
    """A chat's first Send, which makes it (F179.1, F182.3)."""

    model_config = ConfigDict(extra="forbid")

    kind: StandaloneChatKind = Field(
        description=(
            "`environment`, a chat in an environment and folder, or `pilot`, a "
            "chat with Pilot, bound to none"
        )
    )
    environment_id: str | None = Field(
        default=None,
        min_length=1,
        description="A chat in an environment's: the environment, as picked",
        examples=["example-camp-1a2b3c"],
    )
    cwd: str | None = Field(
        default=None,
        min_length=1,
        description="A chat in an environment's: the folder, as the pick yielded it",
        examples=["/work/Camp"],
    )
    model: str | None = Field(
        default=None,
        description=(
            "The model, a value of the offer's `models`; the offer's default "
            "when none is given"
        ),
        examples=["opus"],
    )
    reasoning_effort: str | None = Field(
        default=None,
        description=(
            "The effort, a value of the offer's `reasoning_efforts`; the offer's "
            "default when none is given"
        ),
        examples=["xhigh"],
    )
    words: str = Field(description="The person's first message, sent verbatim")

    _words = field_validator("words")(_says_something)

    @model_validator(mode="after")
    def _bound_by_kind(self) -> Self:
        environment = self.kind is StandaloneChatKind.ENVIRONMENT
        if environment != (self.environment_id is not None) or environment != (
            self.cwd is not None
        ):
            raise ValueError(
                "a chat in an environment names its environment and folder, and "
                "a chat with Pilot neither"
            )
        return self


class StandaloneChatMessageRequestSchema(BaseModel):
    """A person's message in a chat."""

    model_config = ConfigDict(extra="forbid")

    words: str = Field(description="The person's words, sent verbatim")

    _words = field_validator("words")(_says_something)


class StandaloneChatBindRequestSchema(BaseModel):
    """A pick on a chat whose environment is gone (F180.5)."""

    model_config = ConfigDict(extra="forbid")

    environment_id: str = Field(
        min_length=1,
        description="The environment picked, of the chat's repository",
        examples=["example-camp-4d5e6f"],
    )


class StandaloneChatListQuerySchema(BaseModel):
    """Which chats a page of the list holds."""

    model_config = ConfigDict(extra="forbid")

    find: str | None = Field(
        default=None,
        description=(
            "Text the chats match, case-blind, anywhere in their title, their "
            "environment's repository or name, or `Pilot` for a chat with "
            "Pilot; every chat without it"
        ),
        examples=["badge"],
    )
    offset: int = Field(
        0, ge=0, description="The chats before the page, in the list's order"
    )
    limit: int = Field(20, ge=1, le=200, description="The most chats the page holds")


class StandaloneChatEnvironmentSchema(BaseModel):
    """A chat's environment as the chat names it (F182.7)."""

    id: str = Field(
        description="The environment's id", examples=["example-camp-1a2b3c"]
    )
    name: str = Field(
        description=(
            "Its name as KubeCoder names it now while it exists; its last name "
            "once it is gone; its id where Pilot never had a report of it"
        ),
        examples=["Camp-1"],
    )
    repo: str | None = Field(
        description=(
            "Its own repository, as KubeCoder last reported it, kept once it is "
            "gone; null until a report gave one"
        ),
        examples=["example/Camp"],
    )
    gone: bool = Field(
        description=(
            "Whether KubeCoder no longer has it, deleted; a stopped one is not gone"
        )
    )


class StandaloneChatSchema(BaseModel):
    """A chat, as its row in the list and its head draw it (F178.2, F182.3
    to F182.7)."""

    id: uuid.UUID = Field(description="The chat's id, its address for its whole life")
    kind: StandaloneChatKind = Field(
        description="`environment`, a chat in an environment, or `pilot`"
    )
    title: str = Field(
        description="Its title, whole", examples=["Why the badge renders twice"]
    )
    running: bool = Field(
        description=(
            "Whether it runs: a run of it is open; false once it is stopped, "
            "its next message resuming it"
        )
    )
    answering: bool = Field(
        description=(
            "Whether Claude is answering in it: its open run's start held or "
            "under way, or a turn of it running"
        )
    )
    unread: bool = Field(
        description=(
            "Whether it is unread for the caller: they are among its people and "
            "a turn of it ended after their read mark, or after their first "
            "message while they have none"
        )
    )
    people: list[MemberSchema] = Field(
        description="Everyone who sent a message in it, in the order of their first"
    )
    environment: StandaloneChatEnvironmentSchema | None = Field(
        description="A chat in an environment's: its environment; null for a chat with Pilot"
    )
    cwd: str | None = Field(
        description=(
            "A chat in an environment's: its folder, as the pick yielded it; "
            "null for a chat with Pilot"
        ),
        examples=["/work/Camp"],
    )
    model: ModelFamily = Field(description="The model it runs on, fixed at its start")
    reasoning_effort: ReasoningEffort = Field(
        description="The effort it runs at, fixed at its start"
    )
    last_message_at: datetime = Field(description="When its last message was sent")


class StandaloneChatListSchema(BaseModel):
    """A page of the chats, by last message, newest first."""

    chats: list[StandaloneChatSchema] = Field(description="The page's chats")
    more: int = Field(description="How many chats the list holds after the page")


class StandaloneChatUnreadSchema(BaseModel):
    """Whether any chat is unread for the caller, Chat's tab's dot
    (F175.4)."""

    unread: bool = Field(
        description=(
            "Whether any chat is unread for the caller, by the rule of a "
            "chat's `unread`, over every chat whatever page of the list is "
            "read; false for a caller who has not chosen a handle"
        )
    )


class StandaloneChatTurnSchema(BaseModel):
    """A person's message's Turn in a chat."""

    chat: uuid.UUID = Field(description="The chat's id")
    run: uuid.UUID = Field(
        description="The run the message went to, its first or the next"
    )
    turn: int = Field(description="The Turn's number in its run, from 1")
    error: str | None = Field(
        description="Why the message's send failed (F125); null unless it did"
    )


class StandaloneChatReadSchema(BaseModel):
    """The caller's read mark in a chat (F182.9)."""

    read_at: datetime = Field(
        description="When the caller last saw the chat to its end, on any device"
    )
    unread: bool = Field(description="Whether the chat is unread for the caller")


class StandaloneChatOfferSchema(BaseModel):
    """What a new chat offers to pick before its first Send (F178.6, F181.5)."""

    models: list[ModelFamily] = Field(description="The models, in the menu's order")
    reasoning_efforts: list[ReasoningEffort] = Field(
        description="The efforts, in the menu's order"
    )
    default_model: str = Field(
        description="The model a Send that names none takes: the brain's, as deployed",
        examples=["opus"],
    )
    default_reasoning_effort: str = Field(
        description="The effort a Send that names none takes: the brain's, as deployed",
        examples=["xhigh"],
    )


class StandaloneChatRecordsQuerySchema(BaseModel):
    """Which of a chat's records a page holds: those after a position, a run
    and a record number in it, across its runs in order, at most `limit`."""

    model_config = ConfigDict(extra="forbid")

    run: uuid.UUID | None = Field(
        default=None, description="The position's run; the chat's first when none"
    )
    after: int = Field(
        0, ge=0, description="The page starts after this record number in that run"
    )
    limit: int = Field(
        200, ge=1, le=1000, description="The most records the page holds"
    )


class StandaloneChatRunSchema(BaseModel):
    """A run of a chat: one session of it, from the message that started it
    until it closed."""

    id: uuid.UUID = Field(
        description="The run's id, which its records' position and its live frames' `session` name"
    )
    opened_at: datetime = Field(description="When the message that started it was sent")
    closed_at: datetime | None = Field(
        description="When it closed; null while it is open"
    )
    resumes: bool = Field(
        description=(
            "Whether it resumes the chat's conversation, the Resumed divider "
            "under its first message; a resume closed before its session came "
            "up shows none"
        )
    )


class StandaloneChatRecordSchema(BaseModel):
    """A record of a chat, at its position."""

    run: uuid.UUID = Field(description="The run whose record it is")
    record: SessionRecordSchema


class StandaloneChatRecordPageSchema(BaseModel):
    """A page of a chat's records, across its runs in order."""

    runs: list[StandaloneChatRunSchema] = Field(
        description="Every run of the chat, in order, the latest last"
    )
    records: list[StandaloneChatRecordSchema]
    more: bool = Field(description="Whether records after the page were there")
