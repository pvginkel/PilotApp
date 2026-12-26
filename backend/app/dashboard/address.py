"""A view's address (F159): `#dash/<state>`, a state read and checked
(`reading`) and written back in its normal form, the one a chat links; a
focus's key held to the things of its part; an entry's focus, and the By
under a drill, filled in from the record; and its time range fixed on
request, "this quota week" written as the week's own key and "the last 7
days" as its two dates, so that a link shows the time an answer was about.
"""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.dashboard.assembly import CatalogueService
from app.dashboard.bounds import Bounds
from app.dashboard.catalogue import Catalogue
from app.dashboard.drill import asks, opening
from app.dashboard.opens import Opens, Placed
from app.dashboard.planner import fixed, window
from app.dashboard.reading import Checked, is_entry, read
from app.dashboard.reading_values import WEEK
from app.dashboard.refusal import refused
from app.dashboard.state import (
    PREFIX,
    Focus,
    Level,
    Preset,
    Simple,
    State,
    Time,
    Weeks,
    look,
    write,
)
from app.dashboard.things import unknown
from app.services.quota_week_service import Period, quota_weeks

ENTRY_MEASURES = (Simple("cost", "sum"), Simple("misses", "sum"))
"""An entry's measures, cost and the cache misses, one set for every kind
of focus (F166.1)."""

_ENTRY_LENGTH = 8_000
"""The bound of the entry's read, which carries the Call fact's source as
SQL text and the path of each part above the focus: some 6,300 characters
for a Work Unit Kind three below the widest, its project's among them."""


@dataclass(frozen=True)
class Address:
    """A state read and checked: its meaning, its address in its normal
    form, its look-only parts as that form writes them, and a note for each
    part dropped."""

    state: State
    address: str
    look: tuple[str, ...]
    notes: tuple[str, ...]


@dataclass(frozen=True)
class View:
    """A state's address, with the catalogue and the quota weeks it was
    read under, and the deadline of the answer's reads: the engine's timeout
    from the state's check, which an entry's read took its time of."""

    address: Address
    catalogue: Catalogue
    weeks: tuple[Period, ...]
    deadline: float


class AddressService:
    """A view's state checked against the catalogue and the record, and
    written back as its address."""

    def __init__(
        self, db: Session, catalogue_service: CatalogueService, bounds: Bounds
    ) -> None:
        self.db = db
        self.catalogue_service = catalogue_service
        self.bounds = bounds

    def address(
        self, written: str, fix_time: bool = False, now: datetime | None = None
    ) -> Address:
        """The address of the state `written`, an entry's filled in from the
        record; with `fix_time`, its time range as it stands at `now`.
        `StateRefusedException` where the state has a fault."""
        return self.view(written, fix_time, now).address

    def view(
        self, written: str, fix_time: bool = False, now: datetime | None = None
    ) -> View:
        """The address of the state `written`, as `address` gives it, with
        the catalogue and the quota weeks it was read under, and the
        deadline its answer's reads take."""
        deadline = self.bounds.deadline()
        now = now or datetime.now(UTC)
        catalogue = self.catalogue_service.catalogue(self.db)
        weeks = self.weeks()
        checked = read(written, catalogue, weeks)
        if checked.state.focus is not None:
            self.known(catalogue, checked.state.focus, deadline)
        if is_entry(written):
            checked = self.entry(catalogue, checked, weeks, now, deadline)
        state = checked.state
        if checked.under:
            above = [(level.dimension, level.value) for level in state.levels[-1:]]
            opens = self.opens(catalogue, state.time, weeks, now, above, deadline)
            state = replace(state, by=opens.under(state.levels))
        if fix_time:
            state = replace(state, time=fixed(state.time, catalogue, weeks, now))
        return View(
            Address(state, PREFIX + write(state), look(state), checked.notes),
            catalogue,
            weeks,
            deadline,
        )

    def known(self, catalogue: Catalogue, focus: Focus, deadline: float) -> None:
        """`StateRefusedException` where no thing of the focus's part has its
        key, naming the nearest keys; its read runs under the engine's
        bounds, before `deadline`."""
        with self.bounds.read(self.db, deadline) as db:
            fault = unknown(db, catalogue.dimension(focus.dimension), focus)
        if fault is not None:
            raise refused([fault])

    def weeks(self) -> tuple[Period, ...]:
        """The quota weeks the record holds, in the order they start."""
        return quota_weeks(self.db)

    def opens(
        self,
        catalogue: Catalogue,
        time: Time,
        weeks: Sequence[Period],
        now: datetime,
        placed: Iterable[Placed],
        deadline: float,
    ) -> Opens:
        """What a click on each value `placed` opens in `time` as it stands
        at `now` (`drill.opening`); its read, where one of them asks one,
        runs under the engine's bounds, before `deadline`."""
        placed = tuple(placed)
        if not asks(catalogue, placed):
            return Opens(catalogue)
        with self.bounds.read(self.db, deadline) as db:
            return opening(db, catalogue, window(time, catalogue, weeks, now), placed)

    def entry(
        self,
        catalogue: Catalogue,
        checked: Checked,
        weeks: Sequence[Period],
        now: datetime,
        deadline: float,
    ) -> Checked:
        """An entry's state: its focus's path as the drill stack, each level
        as if drilled from By its own part; By what a click on the focus
        opens, in rows; cost and the cache misses; the quota weeks its Calls
        fall in, all time where it has none (F166.1). A part above the focus
        is a level only where every Call of the focus lies in one of it: a
        level would leave the others out. Its reads run under the engine's
        bounds, before `deadline`."""
        focus = checked.state.focus
        assert focus is not None
        dimension = catalogue.dimension(focus.dimension)
        above = parents(catalogue, dimension.key)
        row = catalogue.row(catalogue.fact(catalogue.figure("cost").fact))
        columns = [
            catalogue.dimension(WEEK).path(row),
            *(catalogue.dimension(key).path(row) for key in above),
        ]
        named = dimension.path(row) == focus.key
        with self.bounds.read(self.db, deadline) as db:
            found = db.execute(
                select(*columns)
                .select_from(row.source())
                .where(named)
                .distinct()
                .execution_options(max_statement_length=_ENTRY_LENGTH)
            ).all()
        starts = sorted(
            {found_row[0] for found_row in found if found_row[0] is not None}
        )
        levels = []
        for place, key in enumerate(above, start=1):
            values = {one[place] for one in found}
            if len(values) == 1 and None not in values:
                levels.append(Level(key, values.pop(), key))
        notes = checked.notes
        if not found:
            notes += (
                f"f={focus.dimension}: it has no calls yet, so the view takes all "
                "time.",
            )
        whole = next(
            time_range.key for time_range in catalogue.ranges if time_range.unit is None
        )
        time = Weeks(tuple(starts)) if starts else Preset(whole)
        placed = (dimension.key, focus.key)
        opens = self.opens(catalogue, time, weeks, now, [placed], deadline)
        return Checked(
            State(
                time=time,
                by=opens.below(*placed) or dimension.key,
                measures=ENTRY_MEASURES,
                levels=(*levels, Level(dimension.key, focus.key, dimension.key)),
                focus=focus,
            ),
            notes,
        )


def parents(catalogue: Catalogue, part: str) -> list[str]:
    """The parts above `part`, outermost first: each the part that opens the
    one under it where it holds one (`Dimension.next_held`), else the one
    part whose next level down is the one under it."""
    parts = [
        dimension for dimension in catalogue.dimensions if dimension.group == "part"
    ]
    chain: list[str] = []
    while True:
        above = [one.key for one in parts if one.next_held == part] or [
            one.key for one in parts if one.next == part
        ]
        if len(above) != 1 or above[0] in chain:
            return chain
        part = above[0]
        chain.insert(0, part)
