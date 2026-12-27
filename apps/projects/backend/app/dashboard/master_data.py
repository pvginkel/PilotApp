"""The master data a view's state is written from, for a data tool
(F150.21): the catalogue a part at a call, under the rules every data
tool's answer holds to (F150.17), so that no tutorial lists what it holds
and ages with it.

- `dimensions`: what a view is By, filtered on and colored by, in their
  groups, each defined, with the kinds of marker a series draws.
- `measures`: the figures, each with the aggregates and the grains it
  takes, the aggregates, the grains and the ratios, each defined.
- `values`: one dimension's values in a view's scope, all time where no
  state is given, those whose label or key holds the words searched, each
  as a token, `<dimension>:<key>`; a closed list's values the scope holds
  no row of among them.
- `time`: the ranges a state names, the quota weeks newest first, each by
  the key a state names it by, and the zone a range of dates is read in.
- `views`: the saved views and the quick filters, each with its address.

`keys` narrows a part to the entries named, and a key that names none is
noted with the nearest that would. Times are in the catalogue's zone with
their offset, and `as_of` is the end of the collector's last walk. An
answer is 16 KB at most (`cap`): past its budget it cuts the part's lists,
in a fixed order, each from its last entry, and names each cut.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime
from typing import Literal
from zoneinfo import ZoneInfo

from sqlalchemy.orm import Session

from app.dashboard.address import AddressService
from app.dashboard.assembly import CatalogueService
from app.dashboard.cap import Cut, within
from app.dashboard.catalogue import Catalogue, Dimension, Group
from app.dashboard.counts import CountsService
from app.dashboard.planner import fixed
from app.dashboard.refusal import listed, nearest, quoted
from app.dashboard.state import PREFIX, RatioKey, State, dec, enc, instant, write
from app.dashboard.words_state import UNITS, definition, figure, token
from app.exceptions import ValidationException
from app.services.dashboard_store_service import DashboardStoreService
from app.services.quota_week_service import label, quota_weeks
from app.services.walk_service import latest_walk_end

Part = Literal["dimensions", "measures", "values", "time", "views"]

ALL_TIME = "t=all"
"""The scope of a dimension's values where no state is given."""

VALUES_ALONE = ("dimension", "state", "words")
"""What narrows the values alone."""

NAMED: dict[Part, str] = {
    "dimensions": "no dimension or kind of marker",
    "measures": "no figure, aggregate, grain or ratio",
    "values": "no value",
    "time": "no time range or quota week",
    "views": "no saved view or quick filter",
}
"""What a key names none of, by part."""

CUTS: dict[Part, tuple[str, ...]] = {
    "dimensions": ("markers", "dimensions"),
    "measures": ("ratios", "figures", "grains", "aggregates"),
    "values": ("values",),
    "time": ("quota_weeks", "ranges"),
    "views": ("saved_views", "quick_filters"),
}
"""The lists an answer past its budget cuts, in the order cut."""


@dataclass(frozen=True)
class DimensionData:
    """A dimension: `focus` whether a value of it is a thing, a view's
    focus; `closed` whether its values are a closed list; `base` an order
    dimension's part; `unit` a time dimension's span."""

    key: str
    label: str
    group: Group
    definition: str
    focus: bool
    closed: bool
    base: str | None
    unit: Literal["day", "quota_week"] | None


@dataclass(frozen=True)
class Defined:
    """An entry with its key, its label and its definition: a kind of
    marker, an aggregate or a time range."""

    key: str
    label: str
    definition: str


@dataclass(frozen=True)
class FigureData:
    """A figure: what it counts in, the rows it is a number of, and the
    aggregates and grains a measure of it takes."""

    key: str
    label: str
    definition: str
    unit: str
    of: str
    aggregate: str
    aggregates: tuple[str, ...]
    grains: tuple[str, ...]


@dataclass(frozen=True)
class GrainData:
    """A grain, by the nouns of one item of it and of several."""

    key: str
    one: str
    many: str


@dataclass(frozen=True)
class RatioData:
    """A ratio, its two sides as a state writes a measure."""

    key: str
    label: str
    definition: str
    unit: str
    numerator: str
    denominator: str


@dataclass(frozen=True)
class ValueData:
    """A value in a view's scope: its token, its label, its rows and their
    cost, none where its fact has no cost, and a closed list's line."""

    token: str
    label: str | None
    count: int
    cost: float | None
    definition: str | None


@dataclass(frozen=True)
class QuotaWeekData:
    """A quota week: `key` as a state names it, its label, its bounds in the
    zone, the end exclusive, and whether it is the running week."""

    key: str
    label: str
    starts_at: datetime
    ends_at: datetime
    running: bool


@dataclass(frozen=True)
class SavedViewData:
    """A saved view: `key` a system view's, `origin` whose it is."""

    name: str
    key: str | None
    origin: str
    note: str | None
    address: str


@dataclass(frozen=True)
class QuickFilterData:
    """A quick filter: its chip as `c=` writes it, whether it marks what the
    chip keeps, the figure of its amount, and the address of the view with
    it on."""

    key: str
    label: str
    note: str | None
    condition: str
    marks: bool
    amount: str | None
    address: str


@dataclass(frozen=True)
class MasterData:
    """One part of the master data, the fields of the part asked for set and
    the others none, with a note for each key that names no entry and each
    cut past the answer's budget."""

    part: Part
    as_of: datetime | None
    notes: tuple[str, ...] = ()
    cut: tuple[str, ...] = ()
    dimensions: tuple[DimensionData, ...] | None = None
    markers: tuple[Defined, ...] | None = None
    figures: tuple[FigureData, ...] | None = None
    aggregates: tuple[Defined, ...] | None = None
    grains: tuple[GrainData, ...] | None = None
    ratios: tuple[RatioData, ...] | None = None
    dimension: Dimension | None = None
    address: str | None = None
    values: tuple[ValueData, ...] | None = None
    total: int | None = None
    ranges: tuple[Defined, ...] | None = None
    quota_weeks: tuple[QuotaWeekData, ...] | None = None
    zone: str | None = None
    saved_views: tuple[SavedViewData, ...] | None = None
    quick_filters: tuple[QuickFilterData, ...] | None = None


class MasterDataService:
    """The master data a view's state is written from, a part at a call."""

    def __init__(
        self,
        db: Session,
        catalogue_service: CatalogueService,
        address_service: AddressService,
        counts_service: CountsService,
        dashboard_store_service: DashboardStoreService,
    ) -> None:
        self.db = db
        self.catalogue_service = catalogue_service
        self.address_service = address_service
        self.counts_service = counts_service
        self.dashboard_store_service = dashboard_store_service

    def part(
        self,
        part: Part,
        keys: Sequence[str] = (),
        dimension: str | None = None,
        state: str | None = None,
        words: str | None = None,
        now: datetime | None = None,
    ) -> MasterData:
        """The `part` of the master data at `now`, narrowed to the entries
        `keys` names; the values those of `dimension` in the scope of
        `state`, all time where it is none, searched by `words`.

        Raises:
            ValidationException: the values named no dimension, or one the
                catalogue has not; another part was narrowed as the values
                are
            StateRefusedException: the state has a fault
            QueryRefusedException: a statement passed the engine's bounds
        """
        now = now or datetime.now(UTC)
        catalogue = self.catalogue_service.catalogue(self.db)
        zone = ZoneInfo(catalogue.zone)
        walked = latest_walk_end(self.db)
        as_of = None if walked is None else walked.astimezone(zone)
        if part == "values":
            if dimension is None:
                raise ValidationException(
                    "Cannot list values because no dimension is named: "
                    'describe_data("values", dimension="model") lists the models, '
                    'and describe_data("dimensions") lists the dimensions.'
                )
            return self.values(
                MasterData(part, as_of), keys, dimension, state, words, now
            )
        given = [
            name
            for name, value in zip(VALUES_ALONE, (dimension, state, words), strict=True)
            if value is not None
        ]
        if given:
            raise ValidationException(
                f"Cannot describe the {part} because {listed(given)} "
                f"{'narrows' if len(given) == 1 else 'narrow'} the values alone, "
                'as in describe_data("values", dimension="model", words="opus").'
            )
        found = MasterData(part, as_of)
        if part == "dimensions":
            return _dimensions(found, catalogue, keys)
        if part == "measures":
            return _measures(found, catalogue, keys)
        if part == "time":
            return self.time(found, catalogue, keys, zone)
        return self.views(found, catalogue, keys)

    def values(
        self,
        found: MasterData,
        keys: Sequence[str],
        dimension: str,
        state: str | None,
        words: str | None,
        now: datetime,
    ) -> MasterData:
        view = self.address_service.view(state or ALL_TIME, now=now)
        values = self.counts_service.values_of(view, dimension, words, now, every=True)
        chosen = values.dimension
        lines = {value.code: value.line for value in chosen.values or ()}
        told = [
            ValueData(
                token=token(chosen, one.key),
                label=one.label,
                count=one.count,
                cost=None if one.cost is None else figure(one.cost),
                definition=None if one.key is None else lines.get(str(one.key)),
            )
            for one in values.values
        ]
        read = view.address.state
        kept, notes = _narrowed(
            told,
            keys,
            lambda one: _written(one.token),
            f"no value of {chosen.key}",
        )
        return replace(
            found,
            notes=(*view.address.notes, *notes),
            dimension=chosen,
            address=PREFIX
            + write(
                replace(read, time=fixed(read.time, view.catalogue, view.weeks, now))
            ),
            values=tuple(kept),
            total=values.total,
        )

    def time(
        self,
        found: MasterData,
        catalogue: Catalogue,
        keys: Sequence[str],
        zone: ZoneInfo,
    ) -> MasterData:
        newest = tuple(reversed(quota_weeks(self.db)))
        weeks = [
            QuotaWeekData(
                key=instant(week.starts_at),
                label=_week_label(week.starts_at, week.ends_at),
                starts_at=week.starts_at.astimezone(zone),
                ends_at=week.ends_at.astimezone(zone),
                running=index == 0,
            )
            for index, week in enumerate(newest)
        ]
        ranges = [Defined(one.key, one.label, one.line) for one in catalogue.ranges]
        notes = _missed(
            keys,
            [
                *(one.key for one in ranges),
                *(name for one in weeks for name in _as_written(one.key)),
            ],
            NAMED["time"],
        )
        return replace(
            found,
            notes=notes,
            ranges=tuple(_kept(ranges, keys, lambda one: (one.key,))),
            quota_weeks=tuple(_kept(weeks, keys, lambda one: _as_written(one.key))),
            zone=catalogue.zone,
        )

    def views(
        self, found: MasterData, catalogue: Catalogue, keys: Sequence[str]
    ) -> MasterData:
        saved = [
            SavedViewData(
                name=view.name,
                key=view.key,
                origin=view.origin_code.value,
                note=view.note,
                address=PREFIX + view.state,
            )
            for view in self.dashboard_store_service.saved_views()
        ]
        quick_filters = [
            QuickFilterData(
                key=one.key,
                label=one.label,
                note=one.note,
                condition=one.condition,
                marks=one.marks,
                amount=one.amount,
                address=PREFIX + write(State(quick_filters=(one.key,))),
            )
            for one in catalogue.quick_filters
        ]
        notes = _missed(
            keys,
            [
                *(name for one in saved for name in (one.key, one.name) if name),
                *(one.key for one in quick_filters),
            ],
            NAMED["views"],
        )
        return replace(
            found,
            notes=notes,
            saved_views=tuple(
                _kept(saved, keys, lambda one: (one.name, one.key or one.name))
            ),
            quick_filters=tuple(_kept(quick_filters, keys, lambda one: (one.key,))),
        )


def capped(
    found: MasterData, budget: int, size: Callable[[MasterData], int]
) -> MasterData:
    """`found` within `budget` bytes as `size` measures it: the part's lists
    cut in `CUTS`' order, each from its last entry, each cut named."""
    return within(
        found, budget, size, [_list_cut(field, budget) for field in CUTS[found.part]]
    )


def _list_cut(field: str, budget: int) -> Cut[MasterData]:
    """The cut of the list `field`, from its last entry."""
    return Cut(
        lambda one: len(getattr(one, field) or ()),
        lambda one, count: _cut(one, field, count, budget),
    )


def _cut(found: MasterData, field: str, count: int, budget: int) -> MasterData:
    """`found` with the last `count` entries of its list `field` cut,
    saying so."""
    entries = getattr(found, field)
    return replace(
        found,
        **{field: entries[:-count]},
        cut=(
            *found.cut,
            f"{field}: the last {count} of {len(entries)}, past the answer's "
            f"{budget} bytes",
        ),
    )


def _dimensions(
    found: MasterData, catalogue: Catalogue, keys: Sequence[str]
) -> MasterData:
    dimensions = [
        DimensionData(
            key=one.key,
            label=one.label,
            group=one.group,
            definition=one.line,
            focus=one.focus,
            closed=one.values is not None,
            base=one.base,
            unit=one.unit,
        )
        for one in catalogue.dimensions
    ]
    markers = [Defined(one.key, one.label, one.line) for one in catalogue.markers]
    return replace(
        found,
        notes=_missed(
            keys,
            [*(one.key for one in dimensions), *(one.key for one in markers)],
            NAMED["dimensions"],
        ),
        dimensions=tuple(_kept(dimensions, keys, lambda one: (one.key,))),
        markers=tuple(_kept(markers, keys, lambda one: (one.key,))),
    )


def _measures(
    found: MasterData, catalogue: Catalogue, keys: Sequence[str]
) -> MasterData:
    figures = [
        FigureData(
            key=one.key,
            label=one.label,
            definition=one.line,
            unit=UNITS[one.format],
            of=catalogue.fact(one.fact).many,
            aggregate=one.aggregate,
            aggregates=catalogue.aggregates_of(one),
            grains=catalogue.grains_of(one),
        )
        for one in catalogue.figures
    ]
    aggregates = [Defined(one.key, one.label, one.line) for one in catalogue.aggregates]
    grains = [GrainData(one.key, one.one, one.many) for one in catalogue.grains]
    ratios = [
        RatioData(
            key=one.key,
            label=one.label,
            definition=definition(catalogue, RatioKey(one.key)),
            unit=UNITS[one.format],
            numerator=one.numerator,
            denominator=one.denominator,
        )
        for one in catalogue.ratios
    ]
    return replace(
        found,
        notes=_missed(
            keys,
            [
                *(one.key for one in figures),
                *(one.key for one in aggregates),
                *(one.key for one in grains),
                *(one.key for one in ratios),
            ],
            NAMED["measures"],
        ),
        figures=tuple(_kept(figures, keys, lambda one: (one.key,))),
        aggregates=tuple(_kept(aggregates, keys, lambda one: (one.key,))),
        grains=tuple(_kept(grains, keys, lambda one: (one.key,))),
        ratios=tuple(_kept(ratios, keys, lambda one: (one.key,))),
    )


def _kept[Entry](
    entries: Sequence[Entry],
    keys: Sequence[str],
    names: Callable[[Entry], tuple[str, ...]],
) -> list[Entry]:
    """The entries `keys` names, by any of their `names`; all where no key
    is given."""
    if not keys:
        return list(entries)
    return [entry for entry in entries if set(names(entry)) & set(keys)]


def _narrowed[Entry](
    entries: Sequence[Entry],
    keys: Sequence[str],
    names: Callable[[Entry], tuple[str, ...]],
    none: str,
) -> tuple[list[Entry], tuple[str, ...]]:
    """The entries `keys` names, and a note for each key that names none."""
    return _kept(entries, keys, names), _missed(
        keys, [name for entry in entries for name in names(entry)], none
    )


def _missed(keys: Sequence[str], names: Sequence[str], none: str) -> tuple[str, ...]:
    """A note for each of `keys` that is none of `names`, with the nearest
    that are."""
    notes = []
    for key in dict.fromkeys(keys):
        if key in names:
            continue
        near = nearest(key, names)
        notes.append(
            f"keys={key}: {none} has that key."
            + (f" Did you mean {listed(quoted(near), 'or')}?" if near else "")
        )
    return tuple(notes)


def _written(token_: str) -> tuple[str, ...]:
    """A value's key in its token, as a state writes it and decoded."""
    key = token_.partition(":")[2]
    return tuple(dict.fromkeys((key, dec(key))))


def _as_written(key: str) -> tuple[str, ...]:
    """A key decoded, as itself and as a state writes it."""
    return tuple(dict.fromkeys((key, enc(key))))


def _week_label(starts_at: datetime, ends_at: datetime) -> str:
    """A quota week's label: its ISO week, or the date it starts on where it
    was cut short with no Thursday in it."""
    labelled = label(starts_at, ends_at)
    if isinstance(labelled, date):
        return labelled.isoformat()
    year, week = labelled
    return f"{year}-W{week:02d}"
