"""Things found by words, for a data tool (F150.18): `find_work`'s search
across every part that has things, a project, a Session of Pilot's and a
unit of each kind the labeller declares, naming none (F92.13).

- A thing is found where every word searched, the case aside, is held by
  its name or by what else it is found by (`Thing.texts`: a project's
  folder, a unit's key), or where the words are its name, a text, its card
  or its number whole: a work item's run by its number among its project's
  items, `12` or `#12`.
- `kind` narrows the search to one part, `project` to the things of one
  project: by the project its own table says, a unit by its Calls'.
- At most `FOUND` things: those the words are whole first, then by part
  in the catalogue's order, each part's latest begun first; `total` is how
  many the words found, and a note says how to narrow them where some were
  left out.
- Each found thing carries its token, its kind, its name, its project,
  whether it runs or ended, its first and last Call and their cost, read
  down the catalogue's paths over the Calls as the screen's rows read them,
  and its page in the app where it has one.
- Times are in the catalogue's zone with their offset, `as_of` the end of
  the collector's last walk, and a cost is rounded to four significant
  digits. An answer is 16 KB at most (`cap`): past its budget it cuts the
  things from the last, and names the cut.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from datetime import datetime
from typing import Any, Literal
from zoneinfo import ZoneInfo

from sqlalchemy import (
    ARRAY,
    ColumnElement,
    Text,
    and_,
    any_,
    false,
    func,
    literal,
    or_,
    select,
)
from sqlalchemy.orm import Session

from app.dashboard.assembly import CatalogueService
from app.dashboard.bounds import Bounds
from app.dashboard.cap import Cut, within
from app.dashboard.catalogue import Catalogue, Dimension
from app.dashboard.counts import COST
from app.dashboard.reading_measures import TOP
from app.dashboard.refusal import listed, nearest, quoted
from app.dashboard.state import Value
from app.dashboard.statements_rows import LENGTH
from app.dashboard.words_state import Named, figure, token
from app.exceptions import ValidationException
from app.services.project_service import ProjectService
from app.services.walk_service import latest_walk_end

FOUND = 10
"""The things an answer carries at most."""

THINGS_LENGTH = 4_000
"""The bound of the read of one part's things, which carries a Session of
Pilot's name and its page, each from the tables beside its own: some 2,300
characters."""


@dataclass(frozen=True)
class FoundThing:
    """A thing found: its token, `<dimension>:<key>`, its part's key and
    noun, its name and its project; whether it runs or ended; its first and
    last Call and their cost, none where it has none; its page in the app,
    none where it has none."""

    token: str
    kind: str
    kind_name: str
    name: str | None
    project: Named | None
    state: Literal["running", "ended"]
    first_call: datetime | None
    last_call: datetime | None
    cost: float | None
    open: str | None


@dataclass(frozen=True)
class Found:
    """The things the words found, at most `FOUND` of `total`."""

    words: str
    as_of: datetime | None
    things: tuple[FoundThing, ...]
    total: int
    notes: tuple[str, ...] = ()
    cut: tuple[str, ...] = ()


@dataclass(frozen=True)
class _Candidate:
    """A thing the words found on its own table, before its Calls are read:
    `whole` whether the words are one of its names whole, `project` its
    project where its table says."""

    part: Dimension
    key: Value
    name: str | None
    ended: bool
    page: str | None
    project: uuid.UUID | None
    whole: bool


@dataclass(frozen=True)
class ThingCalls:
    """A thing's Calls: the project they are of, the most cost first, their
    first and last moment and their cost."""

    project: uuid.UUID | None
    first: datetime | None
    last: datetime | None
    cost: float | None


class SearchService:
    """Things found by words across every part that has things."""

    def __init__(
        self,
        db: Session,
        catalogue_service: CatalogueService,
        project_service: ProjectService,
        bounds: Bounds,
    ) -> None:
        self.db = db
        self.catalogue_service = catalogue_service
        self.project_service = project_service
        self.bounds = bounds

    def find(
        self, words: str, kind: str | None = None, project: str | None = None
    ) -> Found:
        """The things `words` finds, of the part `kind` where it is given
        and of `project`, the project's id, its folder, a link of the
        stage's or its token.

        Raises:
            ValidationException: no words are given, or `kind` names no part
                that has things
            RecordNotFoundException: no project is at `project`
            QueryRefusedException: a statement passed the engine's bounds
        """
        searched = words.strip()
        if not searched:
            raise ValidationException(
                "Cannot find work because no words are given: a name, a card "
                'or a number, as in find_work("Scale the recipes").'
            )
        catalogue = self.catalogue_service.catalogue(self.db)
        parts = _parts(catalogue, kind)
        of = (
            None
            if project is None
            else self.project_service.at_address(project.removeprefix(f"{TOP}:")).id
        )
        found: list[_Candidate] = []
        calls: dict[tuple[str, Value], ThingCalls] = {}
        total = 0
        with self.bounds.read(self.db) as db:
            for part in parts:
                thing = part.thing
                assert thing is not None
                if of is None or thing.project is not None:
                    held, count = _candidates(db, part, searched, of, FOUND)
                else:
                    held, _ = _candidates(db, part, searched, None, None)
                    read = thing_calls(
                        db, catalogue, part, [one.key for one in held], of
                    )
                    held = [one for one in held if one.key in read]
                    count = len(held)
                    calls |= {(part.key, key): one for key, one in read.items()}
                found += held
                total += count
            found.sort(key=lambda one: (not one.whole, parts.index(one.part)))
            chosen = found[:FOUND]
            for part in parts:
                unread = [
                    one
                    for one in chosen
                    if one.part is part and (part.key, one.key) not in calls
                ]
                read = thing_calls(db, catalogue, part, [one.key for one in unread])
                calls |= {(part.key, key): one for key, one in read.items()}
            projects = _projects(db, catalogue, chosen, calls)
        zone = ZoneInfo(catalogue.zone)
        walked = latest_walk_end(self.db)
        things = tuple(_thing(one, calls, projects, zone) for one in chosen)
        return Found(
            words=searched,
            as_of=None if walked is None else walked.astimezone(zone),
            things=things,
            total=total,
            notes=_notes(searched, len(things), total, kind, project),
        )


def capped(found: Found, budget: int, size: Callable[[Found], int]) -> Found:
    """`found` within `budget` bytes as `size` measures it: its things cut
    from the last, the cut named."""
    return within(
        found,
        budget,
        size,
        (
            Cut(
                lambda one: len(one.things),
                lambda one, count: replace(
                    one,
                    things=one.things[:-count],
                    cut=(
                        *one.cut,
                        f"things: the last {count} of {len(one.things)}, past "
                        f"the answer's {budget} bytes",
                    ),
                ),
            ),
        ),
    )


def _parts(catalogue: Catalogue, kind: str | None) -> list[Dimension]:
    """The parts searched: every one that has things, in the catalogue's
    order, or the one `kind` names.

    Raises:
        ValidationException: `kind` names no part that has things
    """
    parts = [one for one in catalogue.dimensions if one.thing is not None]
    if kind is None:
        return parts
    named = [one for one in parts if one.key == kind]
    if named:
        return named
    near = nearest(kind, [one.key for one in parts])
    raise ValidationException(
        f'Cannot find work of the kind "{kind}" because no thing is of that '
        "kind."
        + (f" Did you mean {listed(quoted(near), 'or')}?" if near else "")
        + f" The kinds are {listed(quoted(one.key for one in parts))}; "
        'describe_data("dimensions") defines each, its focus true.'
    )


def _candidates(
    db: Session,
    part: Dimension,
    words: str,
    project: uuid.UUID | None,
    limit: int | None,
) -> tuple[list[_Candidate], int]:
    """The things of `part` the words find on their own table, those they
    are whole first, then the latest begun, the first `limit` of them, and
    how many the words find in all; of `project` where the table says a
    thing's project."""
    thing = part.thing
    assert thing is not None
    kept = [thing.kept] if thing.kept is not None else []
    if project is not None and thing.project is not None:
        kept.append(thing.project == project)
    things = (
        select(
            thing.key.label("key"),
            thing.name.label("name"),
            *(text.label(f"text_{at}") for at, text in enumerate(thing.texts)),
            _or_none(thing.card).label("card"),
            _or_none(thing.number).label("number"),
            thing.at.label("at"),
            thing.ended.label("ended"),
            _or_none(thing.page).label("page"),
            _or_none(thing.project).label("project"),
        )
        .where(*kept)
        .subquery("things")
    )
    folded = words.lower()
    named = [things.c.name, *(things.c[f"text_{at}"] for at in range(len(thing.texts)))]
    haystack = func.lower(func.concat_ws(" ", *named))
    held = and_(
        *(func.strpos(haystack, literal(word, Text)) > 0 for word in folded.split())
    )
    whole = [func.lower(text) == folded for text in named]
    if thing.card is not None:
        whole.append(func.lower(things.c.card) == folded)
    number = _number(words)
    if thing.number is not None and number is not None:
        whole.append(things.c.number == number)
    is_whole = func.coalesce(or_(*whole), false())
    statement = (
        select(
            things.c.key,
            things.c.name,
            things.c.ended,
            things.c.page,
            things.c.project,
            is_whole,
            func.count().over(),
        )
        .where(or_(held, is_whole))
        .order_by(is_whole.desc(), things.c.at.desc().nulls_last(), things.c.key)
        .execution_options(max_statement_length=THINGS_LENGTH)
    )
    if limit is not None:
        statement = statement.limit(limit)
    rows = db.execute(statement).all()
    return [
        _Candidate(part, row[0], row[1], bool(row[2]), row[3], row[4], bool(row[5]))
        for row in rows
    ], (rows[0][6] if rows else 0)


def _or_none(column: ColumnElement[Any] | None) -> ColumnElement[Any]:
    """`column`, or none where a part's things have none."""
    return literal(None) if column is None else column


NUMBER_MOST = 2**31 - 1
"""The largest number an item's number holds, an integer column's."""


def _number(words: str) -> int | None:
    """The number the words are whole, `12` or `#12`; none where they are
    no number, or one past any item's number, which they find as words
    alone."""
    digits = words.removeprefix("#")
    if not (digits.isdigit() and digits.isascii()):
        return None
    number = int(digits)
    return number if number <= NUMBER_MOST else None


def thing_calls(
    db: Session,
    catalogue: Catalogue,
    part: Dimension,
    keys: Sequence[Value],
    project: uuid.UUID | None = None,
) -> dict[Value, ThingCalls]:
    """The Calls of each thing of `part` among `keys`, by its key, read down
    the catalogue's paths over the fact of the Calls, those of `project`
    alone where it is given; none for a thing with no Call."""
    thing = part.thing
    assert thing is not None
    if not keys:
        return {}
    cost = catalogue.figure(COST)
    row = catalogue.row(catalogue.fact(cost.fact))
    key = part.path(row)
    of = catalogue.dimension(TOP).path(row)
    amount = cost.path(row)
    at = row["at"]
    held = literal(list(keys), ARRAY(thing.key.type))
    conditions = [key == any_(held)]
    if part.narrows is not None:
        conditions.append(part.narrows(row, held))
    if project is not None:
        conditions.append(of == project)
    rows = (
        select(key.label("k"), of.label("p"), at.label("at"), amount.label("v"))
        .select_from(row.source())
        .where(*conditions)
        .subquery("found")
    )
    found = db.execute(
        select(
            rows.c.k,
            rows.c.p,
            func.min(rows.c.at),
            func.max(rows.c.at),
            func.sum(rows.c.v),
        )
        .group_by(rows.c.k, rows.c.p)
        .execution_options(max_statement_length=LENGTH)
    ).all()
    read: dict[Value, list[Any]] = {}
    for one in found:
        read.setdefault(one[0], []).append(one)
    return {name: _taken(groups) for name, groups in read.items()}


def _taken(groups: Sequence[Any]) -> ThingCalls:
    """A thing's Calls from its groups, one a project: the project of the
    most cost, the earliest first moment, the latest last and the cost of
    them all."""
    costs = [None if one[4] is None else float(one[4]) for one in groups]
    most = max(range(len(groups)), key=lambda at: costs[at] or 0.0)
    known = [one for one in costs if one is not None]
    return ThingCalls(
        project=groups[most][1],
        first=min(one[2] for one in groups),
        last=max(one[3] for one in groups),
        cost=sum(known) if known else None,
    )


def _projects(
    db: Session,
    catalogue: Catalogue,
    chosen: Sequence[_Candidate],
    calls: dict[tuple[str, Value], ThingCalls],
) -> dict[uuid.UUID, Named]:
    """The project of each of `chosen`, named, by its id."""
    projects = catalogue.dimension(TOP)
    thing = projects.thing
    assert thing is not None
    ids = {_project(one, calls) for one in chosen} - {None}
    if not ids:
        return {}
    found = db.execute(
        select(thing.key, thing.name).where(
            thing.key == any_(literal(list(ids), ARRAY(thing.key.type)))
        )
    ).all()
    return {row[0]: Named(token(projects, row[0]), row[1]) for row in found}


def _project(
    candidate: _Candidate, calls: dict[tuple[str, Value], ThingCalls]
) -> uuid.UUID | None:
    """A thing's project: the one its table says, else its Calls'."""
    if candidate.project is not None:
        return candidate.project
    read = calls.get((candidate.part.key, candidate.key))
    return None if read is None else read.project


def _thing(
    candidate: _Candidate,
    calls: dict[tuple[str, Value], ThingCalls],
    projects: dict[uuid.UUID, Named],
    zone: ZoneInfo,
) -> FoundThing:
    part = candidate.part
    read = calls.get((part.key, candidate.key))
    project = _project(candidate, calls)
    return FoundThing(
        token=token(part, candidate.key),
        kind=part.key,
        kind_name=part.one or part.label,
        name=candidate.name,
        project=None if project is None else projects.get(project),
        state="ended" if candidate.ended else "running",
        first_call=_in(None if read is None else read.first, zone),
        last_call=_in(None if read is None else read.last, zone),
        cost=None if read is None or read.cost is None else figure(read.cost),
        open=candidate.page,
    )


def _in(moment: datetime | None, zone: ZoneInfo) -> datetime | None:
    return None if moment is None else moment.astimezone(zone)


def _notes(
    words: str, shown: int, total: int, kind: str | None, project: str | None
) -> tuple[str, ...]:
    """What the answer says of what the words found: nothing, or more than
    it shows and how to narrow them."""
    if total == 0:
        return (
            f'No thing holds the words "{words}": every word is looked for in a '
            "name or a key, and a card or a number is matched whole.",
        )
    if total <= shown:
        return ()
    more = total - shown
    narrowing = [
        name for name, given in (("kind", kind), ("project", project)) if given is None
    ]
    return (
        ("1 more thing holds" if more == 1 else f"{more} more things hold")
        + " the words"
        + (f": {listed(narrowing, 'or')} narrows them." if narrowing else "."),
    )
