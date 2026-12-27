"""The digest of a thing, for a data tool (F150.19): `read_work`'s route of
its own over the engine the screen reads, which no control of the screen
calls, for a thing of any part, `<dimension>:<key>` as a view's focus names
it, under the rules every data tool's answer holds to.

- The thing is read as the entry `f=<thing>` is: a part with no things, or a
  key no thing of its part has, is refused as a focus is, every fault named
  with the nearest names, and the entry's view is `now`'s address, the thing
  drilled into By its parts: its part's `next`, a project's its Pilot
  sessions, also where a click on its row opens another part (`opens`).
- **`now`**: running, held or waiting on a person, or ended, and since when:
  the kind of its open Hold, the asks handed to a person and still open,
  each document's; each run of it still going, a Pilot session of Pilot's
  with its own steps, how many are done, those in progress and since when,
  and the time it still takes as the app's badge words it (`WorkEstimate`),
  no more; its last Call; and for a thing that ended, when and how.
- A thing's Sessions are its own where it is one, a project's those it
  works, and any other thing's those its Calls ran in; its asks are those
  of the items its Sessions put, a project's those of its items.
- **`figures`**: cost, Calls, the time from its first Call to its last, the
  time held and waited on a person in it and the active time that leaves;
  its parts one level down, each kind's count and cost per part, the
  labeller's own measures, the rework share, the misses' cost and its peak
  context. Each figure the engine reads is a measure of a view By the
  thing's part opened on it, over all time, read twice: among every
  project's things and among those of its project. Its baseline is the
  peers' rule (`things`), its multiple of their median and its rank among
  them and it; its times, from its first Call to its last, held, waited on
  a person and active, are set against the peers' own, each peer's read as
  the thing's is. A running thing's figures are partial.
- **`timeline`**: its parts one level down in the order they began, each
  from its first Call to its last, with the active time in it, its cost,
  and its round and how it ended where its part says; and every gap of
  `gap_min` minutes or more between two of its Calls, with its cause: the
  hold, the ask, the wait of Pilot's or the CI build whose spells, added up
  within it, cover the most of it, else unknown, and the part that ended
  it. Its address is its parts in lanes.
- **`problems`**: each kind of trouble the thing's part has measures for,
  its count, and its cost where it has one, against the median of the
  peers among every project's, the events and the misses split by their
  kind or cause; the flaky test runs, counted alike; and its parts far
  above their role's usual cost by the outlier rule the screen draws
  (`outliers`), judged among the ended parts of their role, the furthest
  first. `none` where no trouble is above its peers' median, or above none
  where it has no peers, and no part is far above. Its address is its
  events by kind.
- Each section ends on its `address`, its time fixed (`planner.fixed`).
  Times are in the catalogue's zone with their offset, a duration a number
  of seconds, a figure rounded to four significant digits. An answer is
  16 KB at most (`cap`), aimed at some 6 KB: past its budget it cuts the
  timeline's parts and gaps, the parts far above, the asks, the runs and
  the figures, each from its last, and names each cut.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable, Collection
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from typing import Any, Literal, get_args
from zoneinfo import ZoneInfo

from sqlalchemy import select

from app.dashboard.address import View
from app.dashboard.cap import Cut, within
from app.dashboard.catalogue import Dimension
from app.dashboard.digest_figures import Figures, _span
from app.dashboard.digest_now import Now, _or_none
from app.dashboard.digest_problems import Problems, ProblemsLayer
from app.dashboard.digest_timeline import Timeline
from app.dashboard.refusal import Fault, refused_thing
from app.dashboard.search import thing_calls
from app.dashboard.state import PREFIX, write
from app.dashboard.words_state import Named, token
from app.exceptions import StateRefusedException
from app.services.walk_service import latest_walk_end

Section = Literal["now", "figures", "timeline", "problems"]
SECTIONS: tuple[Section, ...] = get_args(Section)
"""The sections a digest holds, each by default."""

GAP_MIN = 30
"""The shortest gap between two Calls the timeline names, in minutes, where
none is asked for."""

GAP_MIN_MOST = timedelta.max // timedelta(minutes=1)
"""The longest shortest gap that may be asked for, in minutes: the most a
duration holds."""


@dataclass(frozen=True)
class Digest:
    """The digest of a thing: its token, its part's key and noun, its name
    and its project, and the sections asked for, none for one not asked."""

    thing: str
    kind: str
    kind_name: str
    name: str | None
    project: Named | None
    as_of: datetime | None
    now: Now | None
    figures: Figures | None
    timeline: Timeline | None = None
    problems: Problems | None = None
    cut: tuple[str, ...] = ()


class DigestService(ProblemsLayer):
    """The digest of a thing of any part."""

    def read(
        self,
        thing: str,
        sections: Collection[Section] = SECTIONS,
        now: datetime | None = None,
        gap_min: int = GAP_MIN,
    ) -> Digest:
        """The digest of `thing`, `<dimension>:<key>`, at `now`: the
        `sections` asked for, all of them where none is, its timeline naming
        the gaps of `gap_min` minutes or more.

        Raises:
            StateRefusedException: the thing is no thing: its part has no
                things, or no thing of it has its key
            QueryRefusedException: a statement passed the engine's bounds
        """
        now = now or datetime.now(UTC)
        asked = set(sections or SECTIONS)
        if "&" in thing:
            raise refused_thing(
                [
                    Fault(
                        part=f"f={thing}",
                        kind="thing",
                        wrong="a thing is one token and no other part of a view's state",
                    )
                ]
            )
        try:
            entry = self.address_service.view(f"f={thing}", now=now)
        except StateRefusedException as error:
            raise refused_thing(error.faults) from error
        catalogue = entry.catalogue
        focus = entry.address.state.focus
        assert focus is not None
        part = catalogue.dimension(focus.dimension)
        entry = _by_its_parts(entry, part)
        held = part.thing
        assert held is not None
        zone = ZoneInfo(catalogue.zone)
        own = self.db.execute(
            select(
                held.name,
                held.ended,
                _or_none(held.project),
                _or_none(held.ended_at),
                _or_none(held.outcome),
            ).where(held.key == focus.key)
        ).one()
        with self.bounds.read(self.db) as db:
            calls = thing_calls(db, catalogue, part, [focus.key]).get(focus.key)
        project: uuid.UUID | None = (
            own[2] if own[2] is not None else (None if calls is None else calls.project)
        )
        span = _span(calls)
        walked = latest_walk_end(self.db)
        sessions = self.sessions(catalogue, part, focus.key)
        parts = (
            self.parts(catalogue, part, focus.key)
            if asked & {"timeline", "problems"}
            else []
        )
        return Digest(
            thing=token(part, focus.key),
            kind=part.key,
            kind_name=part.one or part.label,
            name=own[0],
            project=None if project is None else self.project(catalogue, project),
            as_of=None if walked is None else walked.astimezone(zone),
            now=self.now(
                entry,
                part,
                focus.key,
                sessions,
                ended=bool(own[1]),
                ended_at=own[3],
                outcome=own[4],
                last_call=None if calls is None else calls.last,
                at=now,
            )
            if "now" in asked
            else None,
            figures=self.figures(
                entry,
                part,
                focus.key,
                sessions,
                project=project,
                partial=not own[1],
                span=span,
                at=now,
            )
            if "figures" in asked
            else None,
            timeline=self.timeline(
                entry, part, focus.key, sessions, parts, span, gap_min, now
            )
            if "timeline" in asked
            else None,
            problems=self.problems(entry, part, focus.key, parts, now)
            if "problems" in asked
            else None,
        )


def _by_its_parts(entry: View, part: Dimension) -> View:
    """`entry`, a thing of `part`'s, By the parts the digest lists, the
    part's `next`: a project's its Pilot sessions, whatever its row opens."""
    state = replace(entry.address.state, by=part.next or part.key)
    return replace(
        entry,
        address=replace(entry.address, state=state, address=PREFIX + write(state)),
    )


def capped(digest: Digest, budget: int, size: Callable[[Digest], int]) -> Digest:
    """`digest` within `budget` bytes as `size` measures it: the timeline's
    parts cut first, then its gaps, the parts far above their role's usual
    cost, the asks, the runs and the figures, each from its last, each cut
    named."""
    return within(
        digest,
        budget,
        size,
        (
            Cut(
                lambda one: 0 if one.timeline is None else len(one.timeline.parts),
                lambda one, count: _timeline_cut(one, "parts", count, budget),
            ),
            Cut(
                lambda one: 0 if one.timeline is None else len(one.timeline.gaps),
                lambda one, count: _timeline_cut(one, "gaps", count, budget),
            ),
            Cut(
                lambda one: 0 if one.problems is None else len(one.problems.outliers),
                lambda one, count: _outliers_cut(one, count, budget),
            ),
            Cut(
                lambda one: 0 if one.now is None else len(one.now.asks),
                lambda one, count: _now_cut(one, "asks", count, budget),
            ),
            Cut(
                lambda one: 0 if one.now is None else len(one.now.runs),
                lambda one, count: _now_cut(one, "runs", count, budget),
            ),
            Cut(
                lambda one: 0 if one.figures is None else len(one.figures.figures),
                lambda one, count: _figures_cut(one, count, budget),
            ),
        ),
    )


def _timeline_cut(
    digest: Digest, field: Literal["parts", "gaps"], count: int, budget: int
) -> Digest:
    timeline = digest.timeline
    assert timeline is not None
    listed: tuple[Any, ...] = getattr(timeline, field)
    return replace(
        digest,
        timeline=replace(timeline, parts=timeline.parts[:-count])
        if field == "parts"
        else replace(timeline, gaps=timeline.gaps[:-count]),
        cut=(
            *digest.cut,
            f"timeline.{field}: the last {count} of {len(listed)}, past the "
            f"answer's {budget} bytes",
        ),
    )


def _outliers_cut(digest: Digest, count: int, budget: int) -> Digest:
    problems = digest.problems
    assert problems is not None
    listed = problems.outliers
    return replace(
        digest,
        problems=replace(problems, outliers=listed[:-count]),
        cut=(
            *digest.cut,
            f"problems.outliers: the last {count} of {len(listed)}, past the "
            f"answer's {budget} bytes",
        ),
    )


def _now_cut(
    digest: Digest, field: Literal["asks", "runs"], count: int, budget: int
) -> Digest:
    now = digest.now
    assert now is not None
    listed: tuple[Any, ...] = getattr(now, field)
    return replace(
        digest,
        now=replace(now, asks=now.asks[:-count])
        if field == "asks"
        else replace(now, runs=now.runs[:-count]),
        cut=(
            *digest.cut,
            f"now.{field}: the last {count} of {len(listed)}, past the answer's "
            f"{budget} bytes",
        ),
    )


def _figures_cut(digest: Digest, count: int, budget: int) -> Digest:
    assert digest.figures is not None
    listed = digest.figures.figures
    return replace(
        digest,
        figures=replace(digest.figures, figures=listed[:-count]),
        cut=(
            *digest.cut,
            f"figures: the last {count} of {len(listed)}, past the answer's "
            f"{budget} bytes",
        ),
    )
