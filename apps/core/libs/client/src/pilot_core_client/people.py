"""The Users of Pilot, who are Core's: a User as every app knows one, in the call for all
of them or for one, and in the event that tells of a change."""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class UserSchema(BaseModel):
    """Somebody who acts in Pilot: a person who signs in, Pilot itself, or a service user,
    whom a program outside Pilot calls as."""

    # An error in one names no value of it: some are a person's own.
    model_config = ConfigDict(hide_input_in_errors=True)

    id: UUID = Field(description="The User's id, the same in every app's copy")
    kind: str = Field(
        description="person, agent for Pilot itself, or service for a service user",
        examples=["person"],
    )
    subject: str | None = Field(
        description=(
            "Whom a token names, as its sub: the person at Keycloak, or the service"
            " account of a service user's client. Pilot itself has none"
        )
    )
    handle: str = Field(
        description="The short name, which no other User has", examples=["ada"]
    )
    name: str = Field(description="The full name", examples=["Ada Example"])
    email: str | None = Field(
        description="A person's, where Keycloak has one", examples=["ada@example.com"]
    )
    avatar_slot: int | None = Field(
        description="A person's place in the colours, from 1, which no other one has",
        examples=[1],
    )
    alarms: bool = Field(description="Whether the person wants alarms pushed")
    created_at: datetime = Field(
        description="When the User was made: for a person, when they chose their handle"
    )


class UsersQuerySchema(BaseModel):
    """Which Users are asked for."""

    subject: str | None = Field(
        default=None,
        description="The one who signs in with this, or nobody. Without it, every User",
    )


class UsersSchema(BaseModel):
    """The Users that were asked for, and up to when they are current."""

    model_config = ConfigDict(hide_input_in_errors=True)

    up_to: int = Field(
        description=(
            "The number of the event up to which they are current. Whoever follows Core"
            " asks for its events from here on"
        ),
        examples=[41],
    )
    users: list[UserSchema] = Field(description="The oldest first")
