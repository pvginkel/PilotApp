"""What a person writes to a block: an item's, under /api/projects/ui/items, and the
draft's in place, under /api/projects/ui/projects/<id>/draft (F47.4)."""

from pydantic import BaseModel, ConfigDict, Field


class AnswerRequestSchema(BaseModel):
    """A person's answer to a block."""

    model_config = ConfigDict(extra="forbid")

    answer: str = Field(
        description=(
            "An option's label, `Agree` to a proposal, `Yes` or `No` to a "
            "confirmation, or free words"
        ),
        examples=["Dome"],
    )
    note: str | None = Field(
        default=None,
        description=(
            "The note under the answer: an action's paste-back, or a No's reason"
        ),
        examples=["Too much rain"],
    )


class ActionDoneRequestSchema(BaseModel):
    """Done on an action, with what the person pasted back."""

    model_config = ConfigDict(extra="forbid")

    note: str | None = Field(
        default=None,
        description="The paste-back, the note under the Done",
        examples=["Key stored under kv/camp"],
    )


class TakeOfferRequestSchema(BaseModel):
    """A person's taking of the offer of Pilot's note on an action."""

    model_config = ConfigDict(extra="forbid")

    note_id: int = Field(
        description=(
            "The id of Pilot's note whose offer is taken, as the read gave"
            " it: a note replaced since is refused"
        ),
        examples=[12],
    )
