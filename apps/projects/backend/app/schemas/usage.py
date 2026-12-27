"""Schemas for the week's usage, which the usage ring, its popover and its
buttons show (F196, F135.11; DB Quota Overrule)."""

from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel, Field

from app.models.reference import OverruleKind


class UsageLimitKind(StrEnum):
    """The plan's limits the app has words for, and `other`, any other the usage
    endpoint lists."""

    WEEK = "week"
    WEEK_MODEL = "week_model"
    FIVE_HOUR = "five_hour"
    OTHER = "other"


class UsageLimitSchema(BaseModel):
    """One of the plan's limits, as the usage endpoint lists it."""

    kind: UsageLimitKind = Field(
        description=(
            "Which limit: `week`, the week's over all models; `week_model`, the "
            "week's of one model; `five_hour`, the five-hour window's; `other`, "
            "one Pilot has no words for"
        )
    )
    name: str | None = Field(
        description=(
            "The endpoint's own name for an `other` one, null where it gives "
            "none; null for the rest"
        ),
        examples=["monthly_all"],
    )
    model: str | None = Field(
        description=(
            "The model it is the limit of, by the endpoint's name for it; null "
            "where it is no one model's, as `week` and `five_hour` are"
        ),
        examples=["Heron"],
    )
    share: float = Field(
        description="Its used share, a fraction, unclamped", examples=[0.42]
    )
    resets_at: datetime | None = Field(
        description="When it resets; null where the endpoint does not say"
    )


class UsageProductSchema(BaseModel):
    """What one product used of the week."""

    name: str = Field(
        description="The product, by the endpoint's name for it", examples=["Workbench"]
    )
    share: float = Field(
        description="Its share of the week's usage, a fraction", examples=[0.7]
    )


class UsageOfferSchema(BaseModel):
    """An overrule that may be made ahead of the week's next halt."""

    kind: OverruleKind = Field(description="Which overrule: `allowance` or `run_out`")
    target: float | None = Field(
        description=(
            "The allowance's: the week's share the work would go on to, a "
            "fraction; null for run-out, which goes on to the wall"
        ),
        examples=[0.95],
    )


class UsageGivenSchema(BaseModel):
    """The overrule made ahead that waits for the week's next halt."""

    id: int = Field(description="Its id, by which it is taken back")
    kind: OverruleKind = Field(description="Which overrule: `allowance` or `run_out`")


class UsageAheadSchema(BaseModel):
    """What may be made ahead of the week's next halt, a pre-approval."""

    ahead_of: float = Field(
        description=(
            "The halt it is for, by the week's share that halt would come at: the "
            "first limit or, while an allowance holds, its target. The make takes "
            "it as its `ahead_of`"
        ),
        examples=[0.9],
    )
    offers: list[UsageOfferSchema] = Field(
        description=(
            "The allowance, where that halt is under the second limit, then run-out"
        )
    )
    given: UsageGivenSchema | None = Field(
        description="The one made ahead that waits; null while none does"
    )


class UsageSchema(BaseModel):
    """The week's usage, as the latest reading that carries figures has it."""

    share: float | None = Field(
        description=(
            "The week's used share of the subscription's quota, a fraction, "
            "unclamped; null before the first reading, where the latest leaves the "
            "week out, and once a stale one's week counts as reset, a minute past "
            "its reset"
        ),
        examples=[0.42],
    )
    stops_at: float | None = Field(
        description=(
            "The week's share the work next stops at, a fraction: the first limit; "
            "the target of the allowance that holds; or that of the allowance made "
            "ahead of its halt, from then on. Null for nowhere, once running the "
            "quota out is given, at a halt or ahead of it"
        ),
        examples=[0.9],
    )
    as_of: datetime | None = Field(
        description=(
            "When the figures were taken, their age, while the reading is stale, "
            "KubeCoder unable to refresh it; null while it is fresh, current to "
            "within the poll, and before the first"
        )
    )
    limits: list[UsageLimitSchema] = Field(
        description=(
            "The plan's limits, in the usage endpoint's order, each it lists with a "
            "share, off the answer that came with the figures; the week's alone, "
            "with the reading's share, where no answer came or it lists none. Empty "
            "while no reading shows the week"
        )
    )
    products: list[UsageProductSchema] = Field(
        description=(
            "The week's usage by product, in the endpoint's order, off the same "
            "answer; empty where it lists no limit or no product"
        )
    )
    ahead: UsageAheadSchema | None = Field(
        description=(
            "What may be made ahead of the week's next halt; null while the week's "
            "halt holds, while the quota is being run out and while `share` is null"
        )
    )
