"""Schema for the testing endpoint that sets the dashboard engine's bounds
and its answers' limits."""

from typing import Literal

from pydantic import BaseModel, Field


class DashboardBoundsSchema(BaseModel):
    """The dashboard engine's timeout (F154.5) and its answers' limits, each
    the one the app booted with where it is left out or null; its hold, for a
    spec that sees a task between its progress and its end; and what becomes
    of a series' events strip while the series itself is answered."""

    timeout_seconds: float | None = Field(
        default=None,
        gt=0,
        description=(
            "Seconds a read of the engine takes at most before it is refused, "
            "its wait for a slot and its statements together"
        ),
        examples=[1e-9, None],
    )
    hold: bool = Field(
        default=False,
        description=(
            "Whether By's counts wait after their first statement until the "
            "bounds are set again or their deadline passes"
        ),
        examples=[True, False],
    )
    strip: Literal["held", "refused"] | None = Field(
        default=None,
        description=(
            "What becomes of the read of a series' events strip: `held`, it "
            "waits until the bounds are set again or its deadline passes; "
            "`refused`, it is refused as past the timeout; null, it is answered"
        ),
        examples=["held", None],
    )
    points: int | None = Field(
        default=None,
        ge=1,
        description="The points a series answers at most, the latest",
        examples=[3, None],
    )
    dots: int | None = Field(
        default=None,
        ge=1,
        description="The dots a panel of a series draws at most, the latest",
        examples=[5, None],
    )
    items: int | None = Field(
        default=None,
        ge=1,
        description="The items behind a row a list answers at most, the earliest",
        examples=[2, None],
    )
    calls: int | None = Field(
        default=None,
        ge=1,
        description=(
            "The calls of a conversation the reader and its rail hold at most, "
            "the first"
        ),
        examples=[4, None],
    )
    batch: int | None = Field(
        default=None,
        ge=1,
        description="The calls one batch of a conversation's texts holds",
        examples=[2, None],
    )
