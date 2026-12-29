"""Schemas for /api/projects/ui/people: the signed-in person, their handle, their alarms
switch and their switch *Join projects started on my behalf*."""

from pydantic import BaseModel, Field


class SelfResponseSchema(BaseModel):
    """The signed-in person, as the app's shell and the handle step draw them."""

    handle: str | None = Field(
        description="The person's handle; null at their first sign-in, until they choose it",
        examples=["ada", None],
    )
    handle_prefill: str | None = Field(
        description=(
            "What the handle step's field starts with while the handle is null: the "
            "name's first word made to fit a handle, empty when the token carries no "
            "name; null once the handle is chosen"
        ),
        examples=[None, "ada"],
    )
    name: str | None = Field(
        description=(
            "The full name: the record's once the handle is chosen (the handle when "
            "the token carried none), the token's before, null when it carries none"
        ),
        examples=["Ada Example"],
    )
    initials: str | None = Field(
        description="The avatar's initials, from the name (F106); null with no name",
        examples=["AE"],
    )
    avatar_slot: int | None = Field(
        description=(
            "The avatar's palette slot, from 1, the same on every screen (F132); "
            "null until the handle is chosen, and for a service user"
        ),
        examples=[1, None],
    )
    alarms: bool | None = Field(
        description=(
            "The alarms switch (F142.1): on, the conditions that alarm are pushed "
            "to the person's browsers, online or not; on by default; null until "
            "the handle is chosen, and for a service user"
        ),
        examples=[True, None],
    )
    join_calls: bool | None = Field(
        description=(
            "The switch *Join projects started on my behalf* (F134.2): on, the "
            "person is a member of every project a call starts, from its start; "
            "on by default; null until the handle is chosen, and for a service user"
        ),
        examples=[True, None],
    )


class HandleChoiceSchema(BaseModel):
    """The handle a person chooses at their first sign-in."""

    handle: str = Field(
        description=(
            "Lower-case letters, digits and hyphens; unique; not `agent`; never "
            "changed after"
        ),
        examples=["ada"],
    )


class AlarmsSwitchSchema(BaseModel):
    """Where a person turns their alarms switch (F142.1)."""

    alarms: bool = Field(
        description=(
            "On: a condition that comes to hold alarms the person's browsers, "
            "online or not; off: no alarm is pushed to them"
        ),
        examples=[False],
    )


class JoinCallsSwitchSchema(BaseModel):
    """Where a person's switch *Join projects started on my behalf* stands,
    or is turned to (F134.2)."""

    join_calls: bool = Field(
        description=(
            "On, as it is until they turn it: the person is a member of every "
            "project a call starts, from its start; off: of none but one whose "
            "call names them"
        ),
        examples=[False],
    )
