"""Schemas for a person's overrule of the week's usage halt, made while it holds
or ahead of it (F135.2, F135.11; DB Quota Overrule)."""

from datetime import datetime

from pydantic import BaseModel, Field

from app.models.reference import OverruleKind


class QuotaOverruleRequestSchema(BaseModel):
    """The overrule the signed-in person makes."""

    kind: OverruleKind = Field(
        description=(
            "Which overrule: `allowance`, a new target, the week's share plus "
            "the allowance and at most the second limit, offered under the "
            "second limit; `run_out`, the target the wall, offered at or over "
            "it and under the wall, where none is offered. It must be the one "
            "the week's halt offers (`offer`), or, made ahead, one the next "
            "halt would take: run-out at any, the allowance under the second "
            "limit"
        )
    )
    ahead_of: float | None = Field(
        default=None,
        description=(
            "Made ahead, a pre-approval: the halt it is for, by the week's share "
            "that halt would come at, the first limit or, while an allowance "
            "holds, its target. It must be the next halt; an allowance's target "
            "is this share plus the allowance, at most the second limit. Left "
            "out for the halt that holds now"
        ),
        examples=[0.9],
    )


class QuotaOverruleSchema(BaseModel):
    """An overrule as it was made."""

    id: int = Field(description="The overrule's id")
    kind: OverruleKind = Field(description="Which overrule: `allowance` or `run_out`")
    target: float | None = Field(
        description=(
            "The allowance's: the week's share at which it ends, a fraction; "
            "null for run-out, which ends at the wall"
        ),
        examples=[0.96],
    )
    made_at: datetime = Field(description="When it was made")


class QuotaOverruleDoneSchema(BaseModel):
    """What a press on the button of the week's halt did."""

    done: str = Field(
        description=(
            "What it did, in finished words for the page to show, with the target "
            "of the overrule as it was made"
        ),
        examples=["Work items go on until 96% of the week’s quota is used."],
    )
