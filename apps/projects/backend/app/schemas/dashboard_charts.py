"""Schemas for GET /api/projects/ui/dashboard/series and its events strip, a view's
series (F163.3, F164.6); and for GET /api/projects/ui/dashboard/lanes, a view's lanes
(F164.6).
"""

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from app.schemas.dashboard import (
    ByRowSchema,
    ColorSchema,
    EventDetailSchema,
    Format,
    Key,
    LineSchema,
    RowsDimensionSchema,
    RowsMeasureSchema,
    SpanSchema,
)


class RollSchema(BaseModel):
    """The rolling median's and its band's length."""

    read: int = Field(description="The values with one it reads", examples=[10])
    before: int = Field(
        description="The values with one before it that it draws from",
        examples=[15],
    )


class BandSchema(BaseModel):
    """The rolling quartiles at a point or a dot."""

    first: float
    median: float
    third: float


class DotSchema(BaseModel):
    """An item of a panel's grain in a point."""

    point: int = Field(description="The point's place among the points, from 0")
    key: Key = Field(description="The item, typed as its part reads it")
    label: str | None = Field(description="Its name; null where the key is its own")
    value: float = Field(description="Its figure in the point")
    at: datetime = Field(description="Its first moment in the point")
    focus: bool = Field(
        description=(
            "Whether it is the view's focus; false on every dot of a panel whose "
            "every dot is"
        )
    )
    next: str | None = Field(
        description="The By a click on it moves to, a row's `next`; null on a Call",
        examples=["pturn"],
    )


class PanelSchema(RowsMeasureSchema):
    """A measure as a series draws it, in the view's order; its `median` and
    its `outliers` those of the points, or the dots, answered, its `band` the
    whole series', those left out among it."""

    kind: Literal["column", "point", "items"] = Field(
        description=(
            "A column per point, a sum or a count, stacked by the color; the "
            "items' dots in each point, a measure over a part's items other "
            "than the points' own; else one dot at each point, a ratio among them"
        )
    )
    outliers: list[int] = Field(
        description="The places of its outlying points, or of its dots, from 0"
    )
    band: list[BandSchema | None] | None = Field(
        description=(
            "The band at each point, or each dot, null before it draws; null "
            "where it draws none"
        )
    )
    before: int = Field(
        description=(
            "The values the band read ahead of the first point, or dot, answered: "
            "those of the ones left out, and where they are too few those before "
            "the range"
        )
    )
    dots: list[DotSchema] | None = Field(
        description=(
            "Its items in each point, in the points' order, then by their first "
            "moments, the latest 4,000; null where it draws no dots"
        )
    )
    total_dots: int | None = Field(
        description=(
            "Its dots in every point of the series, those answered and those "
            "left out; null where it draws no dots"
        )
    )


class PointSchema(ByRowSchema):
    """A point of a series, a row of the dimension it asks."""

    color: int | None = Field(
        description=(
            "Its largest value of the color by `colored_by`, as its place among "
            "the color's values, from 0, that of the values folded for one of "
            "them; null where it has none of them, and with no `colored_by`"
        )
    )
    axis: datetime | None = Field(
        description="In order, the member's place on its axis"
    )
    starts_at: datetime | None = Field(
        description="Over time by a span of time, the point's start"
    )
    ends_at: datetime | None = Field(
        description="Over time by a span of time, the point's end, exclusive"
    )


class SightingSchema(BaseModel):
    """A marker: where a value of its kind's dimension was first seen."""

    kind: str = Field(description="Its kind's key", examples=["claude_code_version"])
    value: Key = Field(description="The value first seen", examples=["2.1.318"])
    before: Key = Field(description="The value it followed", examples=["2.1.317"])
    at: datetime = Field(description="Its first moment")


class ConfigurationSchema(BaseModel):
    """The model and the effort a role ran with."""

    model: str = Field(examples=["claude-opus-4-5"])
    effort: str | None = Field(
        description="As Claude Code wrote it; null where it wrote none",
        examples=["high"],
    )


class ShiftSchema(BaseModel):
    """A marker of a role's configuration: where a Work Unit of the role ran
    on another model or effort than the unit of the role before it, each
    unit's those of its first Call on a main thread."""

    kind: str = Field(description="Its kind's key", examples=["model"])
    role: str = Field(description="The role, as the labeller names it")
    value: ConfigurationSchema = Field(description="The configuration it ran on")
    before: ConfigurationSchema = Field(
        description="The one the role's unit before it ran on"
    )
    at: datetime = Field(
        description="When the unit's work began, else its first Call's moment"
    )


class ColoredBySchema(BaseModel):
    """The measure a series' points are colored by."""

    key: str = Field(
        description="The measure as the view's normal form writes it",
        examples=["cost.sum"],
    )
    label: str = Field(description="Its figure's label", examples=["Cost"])
    format: Format = Field(description="Its format")


class SeriesResponseSchema(BaseModel):
    """A view's series."""

    address: str = Field(
        description="The view's address, its state in its normal form after `#dash/`"
    )
    look: list[str] = Field(
        description="Its look-only parts as the address writes them"
    )
    notes: list[str] = Field(description="A note for each part it dropped")
    zone: str = Field(
        description="The zone the view's days, weekdays and hours are in",
        examples=["Europe/Amsterdam"],
    )
    window: list[SpanSchema] | None = Field(
        description="The time it reads; null for all time, empty for none of it"
    )
    presentation: Literal["order", "time"]
    by: RowsDimensionSchema = Field(
        description="The dimension it asks: in order its order dimension, over time its grain"
    )
    roll: RollSchema
    measures: list[PanelSchema]
    color: ColorSchema | None = Field(
        description=(
            "The color: the values the measures that stack split by, or where "
            "none stacks those of its points, with their amounts of `colored_by`"
        )
    )
    colored_by: ColoredBySchema | None = Field(
        description=(
            "The measure each point's `color` is its largest value by: the cost, "
            "or for a color the calls lack the count of the events; null with no "
            "color or the token kinds, and where every measure draws dots"
        )
    )
    all: LineSchema
    points: list[PointSchema] = Field(
        description=(
            "The dimension's values in the order of the axis, the earliest "
            "first, those a threshold or the outlier rows' chip keeps, the "
            "latest 2,000 of them"
        )
    )
    total_points: int = Field(description="The points, those answered and the rest")
    off_axis: ByRowSchema | None = Field(
        description="The row with none, which is no point"
    )
    markers: list[SightingSchema | ShiftSchema] = Field(
        description=(
            "Within the span of the axis, by kind, each in the order first "
            "seen: a version's sightings, then a role's configuration's changes"
        )
    )


class SeenKindSchema(BaseModel):
    """A kind of event the strip holds."""

    key: str = Field(examples=["api_error"])
    label: str = Field(examples=["API error"])
    is_error: bool = Field(description="Whether an event of it counts as an error")
    total: int = Field(description="Its events over every bucket")


class BucketSchema(BaseModel):
    """A point's events."""

    key: Key = Field(description="The point's key, typed as the dimension reads it")
    counts: list[int] = Field(description="Each kind's events, in the kinds' order")
    errors: int = Field(description="Its events that count as errors")


class StripResponseSchema(BaseModel):
    """A series' events strip."""

    address: str = Field(
        description="The view's address, its state in its normal form after `#dash/`"
    )
    look: list[str] = Field(
        description="Its look-only parts as the address writes them"
    )
    notes: list[str] = Field(description="A note for each part it dropped")
    zone: str = Field(examples=["Europe/Amsterdam"])
    window: list[SpanSchema] | None = Field(
        description="The time it reads; null for all time, empty for none of it"
    )
    by: RowsDimensionSchema = Field(description="The dimension the series asks")
    kinds: list[SeenKindSchema] = Field(
        description="The kinds it holds, the errors first, each group by its count"
    )
    buckets: list[BucketSchema] = Field(description="The points that hold an event")
    refused: str | None = Field(
        description="Why it holds none, where the events lack the dimension"
    )


class RunSchema(BaseModel):
    """A run of a lane's rows: consecutive rows of one value of the runs'
    color and one thread, with no wait in it."""

    starts_at: datetime = Field(description="Its first row's moment")
    ends_at: datetime = Field(
        description=(
            "The next run's first moment, or its own last row's where a wait or "
            "the lane's end follows it"
        )
    )
    color: int = Field(
        description="Its value's place among `run_color`'s values, from 0"
    )
    conversation: uuid.UUID | None = Field(
        description=(
            "Its thread, a merged run's that of the costlier of the two it was "
            "merged from; null for a Turn standing in"
        )
    )
    n: int = Field(description="Its rows")
    cost: float | None = Field(description="Its rows' cost; null where none has one")


class RunColorValueSchema(BaseModel):
    """A value the lanes' runs are colored by."""

    key: Key = Field(
        description="The value, typed as its dimension reads it; null for none, or for the values folded"
    )
    label: str | None = Field(description="Its label; null where the key is its own")
    total: float | None = Field(description="Its runs' cost; null where none has one")
    others: int = Field(
        description="The count of values folded into it; 0 for a value of its own"
    )


class RunColorSchema(BaseModel):
    """What the lanes' runs are colored by: the view's color where it names
    one the Calls carry, else the Segment's kind."""

    key: str = Field(
        description="A dimension's key: the view's color's, else `segment_kind`",
        examples=["segment_kind"],
    )
    label: str
    values: list[RunColorValueSchema] = Field(
        description=(
            "The values the runs hold: a color's by their runs' cost, the "
            "largest first, past twelve folded into one; the Segment kinds in "
            "their list's order, none last"
        )
    )


class WaitSchema(BaseModel):
    """A gap between a lane's rows."""

    starts_at: datetime = Field(description="The moment of the row before it")
    ends_at: datetime = Field(description="The moment of the row that ends it")
    conversation: uuid.UUID | None = Field(
        description="The thread of the row that ends it; null for a Turn standing in"
    )
    call: int | None = Field(
        description="The Call that ends it; null for a Turn standing in"
    )
    past_ttl: bool = Field(
        description=(
            "Whether that Call waited past the cache's lifetime, its own wait "
            "spanning the gap"
        )
    )
    n: int = Field(description="The waits merged into it")


class LaneEventSchema(BaseModel):
    """An event on a lane."""

    at: datetime
    kind: str = Field(examples=["api_error"])
    is_error: bool = Field(description="Whether its kind counts as an error")
    key: str = Field(
        description="Its key as an item: its kind and the id of the row that records it",
        examples=["api_error:12"],
    )
    conversation: uuid.UUID | None = Field(description="Its thread")
    call: int = Field(description="The Call it is held on")
    cost: float | None = Field(
        description="The cost of the Calls it is held on, a cache miss's its cost"
    )
    detail: EventDetailSchema | None = Field(
        description="Its detail; null where it holds more than one"
    )
    n: int = Field(description="The events of its kind merged into it")


class LaneSchema(ByRowSchema):
    """A lane: a row of the By that holds Calls in the window and the scope."""

    starts_at: datetime | None = Field(description="Its first row's moment")
    ends_at: datetime | None = Field(description="Its last row's moment")
    runs: list[RunSchema] = Field(description="In time order")
    waits: list[WaitSchema] = Field(description="In time order")
    events: list[LaneEventSchema] = Field(description="In time order")


class LanesResponseSchema(BaseModel):
    """A view's lanes."""

    address: str = Field(
        description="The view's address, its state in its normal form after `#dash/`"
    )
    look: list[str] = Field(
        description="Its look-only parts as the address writes them"
    )
    notes: list[str] = Field(description="A note for each part it dropped")
    zone: str = Field(examples=["Europe/Amsterdam"])
    window: list[SpanSchema] | None = Field(
        description="The time it reads; null for all time, empty for none of it"
    )
    by: RowsDimensionSchema
    measures: list[RowsMeasureSchema]
    color: ColorSchema | None
    all: LineSchema
    lanes: list[LaneSchema] = Field(
        description=(
            "The By's rows that hold Calls, the earliest first, those a "
            "threshold or the outlier rows' chip keeps"
        )
    )
    run_color: RunColorSchema
    total_lanes: int = Field(description="The lanes, those answered and the rest")
    starts_at: datetime | None = Field(description="The first lane's first moment")
    ends_at: datetime | None = Field(description="The lanes' last moment")
    weeks: list[datetime] = Field(
        description="The instants a quota week starts at within the span"
    )
    kinds: list[SeenKindSchema] = Field(
        description="The kinds of event the lanes hold, the errors first"
    )
    wait_seconds: float = Field(
        description="The gap between a lane's rows from which it is a wait"
    )
    resolution: float | None = Field(
        description=(
            "The seconds within which runs, waits and events were merged, past "
            "the bound on how many the lanes carry; null where none were"
        )
    )
