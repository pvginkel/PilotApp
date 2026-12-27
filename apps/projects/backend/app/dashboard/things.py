"""A thing of any part and its peers, one rule in one place (F150.17): the
median the screen draws on a view's rows, `read_view`'s and the digest's
figures all read it.

- A thing is a value of a part that has things (`Dimension.thing`), named
  `<dimension>:<key>` as a view's focus names it: a project, a Session of
  Pilot's, a unit of each kind the labeller declares. A key no thing of the
  part has is refused, with the nearest keys by spelling.
- The peers of a thing are the things of its part, and of its role where it
  has one, that have ended: never the thing itself, a thing still running or
  the row of no value. A dimension whose values are no things has every
  value a peer but those two.
- Where everything a view draws holds the thing it is opened on, as in one
  drilled into it, the thing tells nothing apart (`told_apart`): none is marked
  as holding it, and each is a peer as in a view with no focus.
- A baseline is the peers' median and quartiles, how many they are and what
  they are, in words: "3 ended Pilot sessions", "2 ended Errand of the role
  cook".
"""

from __future__ import annotations

from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass

from sqlalchemy import ARRAY, any_, literal, select
from sqlalchemy.orm import Session

from app.dashboard.catalogue import Catalogue, Dimension
from app.dashboard.outliers import quantile
from app.dashboard.refusal import Fault, nearest
from app.dashboard.state import Focus, Value, write_value


@dataclass(frozen=True)
class Standing:
    """What Pilot holds of one thing: whether it has ended, its role where
    its part's things have one, and the path of its page in the app where it
    has one."""

    ended: bool
    role: str | None = None
    page: str | None = None


@dataclass(frozen=True)
class Baseline:
    """A figure's baseline: its peers' median, their first and third
    quartiles, how many they are, and what they are in words."""

    median: float
    first: float
    third: float
    count: int
    over: str


def told_apart(held: Collection[bool]) -> bool:
    """Whether the thing a view is opened on tells apart what it draws, `held`
    whether each row, point or dot holds it: some do and some do not."""
    return any(held) and not all(held)


def part_of(catalogue: Catalogue, dimension: Dimension) -> Dimension:
    """The dimension whose values those of `dimension` are: its part, where
    it is a part along an order."""
    return dimension if dimension.base is None else catalogue.dimension(dimension.base)


def standings(
    db: Session, dimension: Dimension, keys: Collection[Value]
) -> dict[Value, Standing]:
    """The standing of each thing of `dimension` among `keys`, by its key;
    none for a dimension whose values are no things."""
    thing = dimension.thing
    known = [key for key in keys if key is not None]
    if thing is None or not known:
        return {}
    role = thing.role if thing.role is not None else literal(None)
    page = thing.page if thing.page is not None else literal(None)
    found = db.execute(
        select(thing.key, thing.ended, role, page).where(
            *([thing.kept] if thing.kept is not None else []),
            thing.key == any_(literal(known, ARRAY(thing.key.type))),
        )
    ).all()
    return {row[0]: Standing(bool(row[1]), row[2], row[3]) for row in found}


def unknown(db: Session, dimension: Dimension, focus: Focus) -> Fault | None:
    """The fault of a focus whose key no thing of its part has, with the
    keys nearest it by spelling; none where a thing has it."""
    thing = dimension.thing
    assert thing is not None
    kept = [thing.kept] if thing.kept is not None else []
    if db.execute(select(thing.key).where(*kept, thing.key == focus.key)).first():
        return None
    written = write_value(focus.key)
    keys: Sequence[Value] = db.scalars(select(thing.key).where(*kept)).all()
    return Fault(
        part=f"f={dimension.key}:{written}",
        kind="f",
        wrong=f'no {dimension.one or dimension.key} has the key "{written}"',
        nearest=nearest(written, (write_value(key) for key in keys)),
    )


@dataclass(frozen=True)
class Peers:
    """The peers among the values of `dimension`: `standings` those of its
    things the values are, `role` the role they share, that of the thing the
    view is opened on where it is one of them and has one."""

    dimension: Dimension
    standings: Mapping[Value, Standing]
    role: str | None = None

    def holds(self, key: Value, focus: bool) -> bool:
        """Whether the value `key` is a peer: `focus` whether its row holds
        the thing the view is opened on."""
        if key is None or focus:
            return False
        if self.dimension.thing is None:
            return True
        standing = self.standings.get(key)
        return (
            standing is not None
            and standing.ended
            and (self.role is None or standing.role == self.role)
        )

    def baseline(self, values: Sequence[float]) -> Baseline | None:
        """The baseline of the peers' `values`, none where there are none."""
        if not values:
            return None
        ordered = sorted(values)
        first, median, third = (quantile(ordered, q) for q in (0.25, 0.5, 0.75))
        return Baseline(median, first, third, len(ordered), self.words(len(ordered)))

    def words(self, count: int) -> str:
        """What `count` peers are: "3 ended Pilot sessions"."""
        dimension = self.dimension
        noun = dimension.one if count == 1 else dimension.many
        if noun is None:
            noun = f"value{'' if count == 1 else 's'} of {dimension.label}"
        ended = "ended " if dimension.thing is not None else ""
        role = f" of the role {self.role}" if self.role is not None else ""
        return f"{count} {ended}{noun}{role}"


def peers(
    dimension: Dimension, focus: Focus | None, standings: Mapping[Value, Standing]
) -> Peers:
    """The peers among the values of `dimension`, of the role of the thing
    the view is opened on where it is one of them."""
    role = None
    if focus is not None and focus.dimension == dimension.key:
        standing = standings.get(focus.key)
        role = standing.role if standing is not None else None
    return Peers(dimension, standings, role)
