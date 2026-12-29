"""Schemas of the page's calls for the person who is signed in."""

from pydantic import BaseModel, Field


class SelfResponseSchema(BaseModel):
    """Who is signed in, as the page and its handle step show them."""

    handle: str | None = Field(
        description="The person's handle. None at their first sign-in, until they choose it",
        examples=["ada", None],
    )
    handle_prefill: str | None = Field(
        description=(
            "What the field of the handle step begins with: the first word of the name,"
            " made to fit a handle, and empty where the token has no name. None once"
            " there is a handle"
        ),
        examples=[None, "ada"],
    )
    name: str | None = Field(
        description=(
            "The full name. Before there is a handle it is the token's, and None where"
            " that has none. After, a person whose token never had one is called by"
            " their handle"
        ),
        examples=["Ada Example"],
    )
    initials: str | None = Field(
        description="What the avatar shows, by the name. None without a name",
        examples=["AE"],
    )
    avatar_slot: int | None = Field(
        description=(
            "The avatar's place in the colours, from 1, the same on every screen. None"
            " until there is a handle, and for a service user"
        ),
        examples=[1, None],
    )
    alarms: bool | None = Field(
        description=(
            "Whether alarms are pushed to the person's browsers, online or not. True"
            " until they turn it off, and None until there is a handle and for a service"
            " user"
        ),
        examples=[True, None],
    )


class HandleChoiceSchema(BaseModel):
    """The handle that a person chooses at their first sign-in."""

    handle: str = Field(
        description=(
            "Lower-case letters, digits and hyphens. Nobody else has it, it is not"
            " `agent`, and it never changes after"
        ),
        examples=["ada"],
    )


class AlarmsSwitchSchema(BaseModel):
    """How a person turns their alarms."""

    alarms: bool = Field(
        description="Whether alarms are pushed to the person's browsers from now on",
        examples=[False],
    )
