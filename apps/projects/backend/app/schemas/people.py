"""Schemas for /api/projects/ui/people: the signed-in person's switch *Join projects started
on my behalf*."""

from pydantic import BaseModel, Field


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
