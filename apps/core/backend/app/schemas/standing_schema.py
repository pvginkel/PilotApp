"""Schemas of what a page reads of what stands now."""

from pilot_core_client.lists import ConditionSchema
from pydantic import BaseModel, Field


class DotsSchema(BaseModel):
    """Where whoever is signed in has a dot."""

    entries: list[str] = Field(
        description=(
            "The entries of the navigation that have one, each once and by the word that"
            " its app gave. It can be one that the navigation doesn't have"
        ),
        examples=[["example"]],
    )


class ShownConditionSchema(ConditionSchema):
    """A condition as it stands now."""

    id: int = Field(
        description=(
            "Core's own number for it, the same for as long as it stands. Two can have the"
            " same key, each from a source of its own"
        ),
        examples=[21],
    )


class ShownConditionsSchema(BaseModel):
    """What everyone in Pilot is told of now."""

    conditions: list[ShownConditionSchema] = Field(
        description="The heaviest first, and of two alike the one that has stood longest"
    )
