"""The read a work item's estimate makes, in one statement (`_read`): each
running work item's run with its list, and the last timings of each kind its
estimate can read, in its repo's own and in all repos' (`step_estimate`)."""

import uuid
from collections.abc import Collection
from dataclasses import dataclass
from datetime import datetime
from functools import cached_property
from typing import Any

from sqlalchemy import (
    Boolean,
    ColumnElement,
    Row,
    Select,
    Subquery,
    column,
    func,
    literal_column,
    null,
    or_,
    select,
    true,
    union,
    union_all,
    values,
)
from sqlalchemy.orm import Session, aliased

from app.models import Item, ProgressStep, StepTiming, Turn
from app.models import Session as AgentSession
from app.models.reference import ProgressState, SessionState
from app.models.step import repo_of_work


@dataclass(frozen=True)
class _Step:
    """A step of a run's list, as the estimate reads it."""

    code: str
    label: str
    state_code: ProgressState
    kind_code: str | None
    started_at: datetime | None
    listed_ahead: bool | None
    marked: bool | None


@dataclass(frozen=True)
class _Run:
    """An open work item whose Session runs, with its list in order, and
    what its run holds beside: the work items on its conversation, the work
    item alone where it has none."""

    id: uuid.UUID
    turn_started_at: datetime | None
    repo: str | None
    steps: tuple[_Step, ...]
    started: datetime | None
    """The run's start: the start of its first work item's first turn."""
    timed: int
    """The seconds of the Step Timings its run's work items wrote."""
    listings: dict[str, bool]
    """Whether the run's other work items listed a step ahead, by its code,
    where one knows: the earliest that does."""

    @cached_property
    def left(self) -> list[_Step]:
        """The steps left to do: those not begun and those running."""
        return [step for step in self.steps if step.state_code != ProgressState.DONE]

    @cached_property
    def owing(self) -> list[str]:
        """The kind of each step that owes its kind's repeats' share: one
        listed ahead while it runs and, done, until the next listed step on
        the list is done or an unlisted step of its kind has begun after it;
        with no listed step after it, for as long as a step is left to do."""
        repeats: dict[str, datetime] = {}
        for step in self.steps:
            if step.kind_code is None or step.started_at is None:
                continue
            if step.listed_ahead is False:
                last = repeats.get(step.kind_code, step.started_at)
                repeats[step.kind_code] = max(last, step.started_at)
        owing = []
        after: _Step | None = None
        for step in reversed(self.steps):
            if step.started_at is None:
                # Not begun, it stands pending on the list, listed ahead:
                # its `listed_ahead` is written with its first start.
                after = step
                continue
            if not step.listed_ahead:
                continue
            if step.kind_code is not None and self._owes(
                step, step.started_at, after, repeats.get(step.kind_code)
            ):
                owing.append(step.kind_code)
            after = step
        return owing

    @staticmethod
    def _owes(
        step: _Step,
        began: datetime,
        after: _Step | None,
        repeat: datetime | None,
    ) -> bool:
        """Whether a step listed ahead, which began at `began`, owes: `after`
        is the next listed step on the list, `repeat` the last start of an
        unlisted step of its kind."""
        if step.state_code != ProgressState.DONE:
            return step.state_code == ProgressState.ACTIVE
        if repeat is not None and repeat > began:
            return False
        return after is None or after.state_code != ProgressState.DONE

    @cached_property
    def kinds(self) -> set[str] | None:
        """The kinds whose prices the estimate reads; none where a step
        left to do has no kind."""
        kinds = set(self.owing)
        for step in self.left:
            if step.kind_code is None:
                return None
            kinds.add(step.kind_code)
        return kinds

    @cached_property
    def active(self) -> list[_Step]:
        """The running steps, in the list's order."""
        return [step for step in self.steps if step.state_code == ProgressState.ACTIVE]

    def began(self, step: _Step) -> "_Read | None":
        """The read of the timings the running `step` is read against, those
        of its kind that had ended when it began; none where it has no
        kind."""
        if step.kind_code is None:
            return None
        assert step.started_at is not None
        return _Read(step.kind_code, self.repo, step.started_at)

    @cached_property
    def priced(self) -> list[str] | None:
        """The kind of each step the run's normal prices, those on the list
        listed ahead; none on a list of one step, or where the run has no
        start or such a step has no kind."""
        if len(self.steps) < 2 or self.started is None:
            return None
        kinds = []
        for step in self.steps:
            if not self._listed(step):
                continue
            if step.kind_code is None:
                return None
            kinds.append(step.kind_code)
        return kinds

    def _listed(self, step: _Step) -> bool:
        """Whether `step` stood on the run's list ahead: as its listing says,
        a step never begun standing pending; a begun one whose listing this
        work item does not know, one a continuation's first list brings, as
        the run's other work items listed it, and listed where none knows."""
        if step.listed_ahead is not None:
            return step.listed_ahead
        if step.started_at is None:
            return True
        return self.listings.get(step.code, True)

    @cached_property
    def reads(self) -> set["_Read"]:
        """The reads of the timings the estimate makes: each kind it prices
        as its timings stand, none where it prices nothing, each running
        step's kind as they stood when it began, and each kind the run's
        normal prices as they stood at the run's start."""
        reads = {_Read(kind, self.repo, None) for kind in self.kinds or ()}
        for step in self.active:
            began = self.began(step)
            if began is not None:
                reads.add(began)
        reads.update(_Read(kind, self.repo, self.started) for kind in self.priced or ())
        return reads

    def ran(self, step: _Step, now: datetime) -> float:
        """The seconds the running `step` has run at `now`, by Pilot's clock,
        from the later of its start and the start of the running turn."""
        assert step.started_at is not None
        since = max(step.started_at, self.turn_started_at or step.started_at)
        return max(0.0, (now - since).total_seconds())

    def so_far(self, now: datetime) -> float:
        """The seconds the run has taken at `now`: its work items' Step
        Timings and its running steps' time run."""
        return self.timed + sum(self.ran(step, now) for step in self.active)


@dataclass(frozen=True)
class _Read:
    """A kind's timings as a repo's runs read them: the repo's own where
    `repo` names one, all repos' where it is none; those that had ended by
    `as_of`, every one where it is none."""

    kind: str
    repo: str | None
    as_of: datetime | None

    @property
    def everywhere(self) -> "_Read":
        """The same read in all repos."""
        return _Read(self.kind, None, self.as_of)


@dataclass(frozen=True)
class _Timing:
    duration: int
    listed: bool


_Timings = dict[_Read, tuple[_Timing, ...]]
"""The last timings of each read, the newest first: the `last` that were
listed ahead and the `last` that were not."""


_READ_LENGTH = 5_800
"""The longest `_read()` compiles to for PostgreSQL: one statement over 2,000
characters, kept whole so that an estimate reads one snapshot of the
record."""


def _read(
    db: Session, work_ids: Collection[uuid.UUID], last: int
) -> tuple[list[_Run], _Timings]:
    """Those of `work_ids` that are open, whose Session is `running` and has
    a step left to do, each with its whole list and its run's start, its
    Step Timings and its other work items' listings; and the last timings of
    every read its estimate can make, in its repo's own and in all repos',
    each kind on its list as they stand, as they stood at its start and as
    they stood when each running step began.

    One statement, so that an estimate reads one snapshot of the record: a
    progress write commits a list's steps and the Step Timings of those it
    ends at once, and statements of their own read on either side of the
    commit.
    """
    if not work_ids:
        return [], {}
    run, part = aliased(AgentSession), aliased(AgentSession)
    # A Session with no conversation is a run of its own.
    of_run = or_(part.id == run.id, part.conversation_id == run.conversation_id)
    started = (
        select(func.min(Turn.started_at))
        .select_from(Turn)
        .join(part, part.id == Turn.session_id)
        .where(of_run)
        .scalar_subquery()
    )
    # A seeded timing hangs on the Work that ran the seed: only the live
    # ones, which hold their step's code, are the run's.
    timed = (
        select(func.coalesce(func.sum(StepTiming.duration), 0))
        .select_from(StepTiming)
        .join(part, part.id == StepTiming.work_id)
        .where(of_run, StepTiming.code.is_not(None))
        .scalar_subquery()
    )
    running = (
        select(
            run.id,
            run.conversation_id,
            run.turn_started_at,
            repo_of_work(run.id).scalar_subquery().label("repo"),
            started.label("started"),
            timed.label("timed"),
        )
        .join(Item, Item.id == run.id)
        .where(
            run.id.in_(list(work_ids)),
            run.state_code == SessionState.RUNNING,
            Item.done_at.is_(None),
        )
        .cte("runs")
    )
    # The runs' work items, and the others on their conversations.
    member = aliased(AgentSession)
    members = union(
        select(running.c.id, running.c.conversation_id),
        select(member.id, member.conversation_id).join(
            running, running.c.conversation_id == member.conversation_id
        ),
    ).subquery("members")
    steps = (
        select(
            ProgressStep.work_id,
            ProgressStep.code,
            ProgressStep.label,
            ProgressStep.position,
            ProgressStep.state_code,
            ProgressStep.kind_code,
            ProgressStep.started_at,
            ProgressStep.listed_ahead,
            ProgressStep.marked,
            members.c.conversation_id.label("conversation"),
            Item.seq,
        )
        .join(members, members.c.id == ProgressStep.work_id)
        .join(Item, Item.id == ProgressStep.work_id)
        .where(
            or_(
                ProgressStep.work_id.in_(select(running.c.id)),
                ProgressStep.listed_ahead.is_not(None),
            )
        )
        .cte("steps")
    )
    own_steps = steps.join(running, running.c.id == steps.c.work_id)
    kind = steps.c.kind_code.label("kind")
    reads = union(
        select(kind, running.c.repo, null().label("as_of")).select_from(own_steps),
        select(kind, running.c.repo, steps.c.started_at)
        .select_from(own_steps)
        .where(steps.c.state_code == ProgressState.ACTIVE),
        select(kind, running.c.repo, running.c.started).select_from(own_steps),
    ).cte("reads")
    known = reads.c.kind.is_not(None)
    own = select(reads).where(known, reads.c.repo.is_not(None)).subquery("own")
    every = (
        select(reads.c.kind, reads.c.as_of).where(known).distinct().subquery("every")
    )
    rows = union_all(
        select(
            steps.c.work_id,
            steps.c.code,
            steps.c.label,
            steps.c.state_code,
            steps.c.kind_code,
            steps.c.started_at,
            steps.c.listed_ahead,
            steps.c.marked,
            steps.c.conversation,
            steps.c.seq,
            steps.c.position,
            running.c.id.label("run"),
            running.c.turn_started_at,
            running.c.repo,
            running.c.started,
            running.c.timed,
            *_NO_TIMING,
        ).select_from(steps.outerjoin(running, running.c.id == steps.c.work_id)),
        _last(own, own.c.repo, last),
        _last(every, None, last),
    ).subquery("rows")
    run_rows: dict[uuid.UUID, Row[Any]] = {}
    lists: dict[uuid.UUID, list[_Step]] = {}
    listings: dict[str, dict[str, bool]] = {}
    found: dict[_Read, list[tuple[datetime, int, _Timing]]] = {}
    for row in db.execute(
        select(rows)
        .order_by(rows.c.seq, rows.c.work_id, rows.c.position)
        .execution_options(max_statement_length=_READ_LENGTH)
    ):
        if row.read_kind is not None:
            # Each read stands once with no timing found for a listing.
            of_read = found.setdefault(
                _Read(row.read_kind, row.read_repo, row.read_as_of), []
            )
            if row.timing_id is not None:
                of_read.append(
                    (
                        row.timing_ended_at,
                        row.timing_id,
                        _Timing(row.duration, row.timing_listed),
                    )
                )
            continue
        step = _Step(
            row.code,
            row.label,
            row.state_code,
            row.kind_code,
            row.started_at,
            row.listed_ahead,
            row.marked,
        )
        if row.run is not None:
            run_rows.setdefault(row.run, row)
            lists.setdefault(row.run, []).append(step)
        else:
            # Another work item's, by its conversation, the earliest first.
            assert row.conversation is not None and row.listed_ahead is not None
            listings.setdefault(row.conversation, {}).setdefault(
                row.code, row.listed_ahead
            )
    runs = [
        _Run(
            work_id,
            row.turn_started_at,
            row.repo,
            tuple(lists[work_id]),
            started=row.started,
            timed=row.timed,
            listings=(
                {} if row.conversation is None else listings.get(row.conversation, {})
            ),
        )
        for work_id, row in run_rows.items()
    ]
    timings = {
        read: tuple(
            timing
            for *_, timing in sorted(
                of_read, key=lambda each: (each[0], each[1]), reverse=True
            )
        )
        for read, of_read in found.items()
    }
    return [run for run in runs if run.left], timings


_NO_TIMING = tuple(
    null().label(name)
    for name in (
        "read_kind",
        "read_repo",
        "read_as_of",
        "timing_id",
        "timing_ended_at",
        "duration",
        "timing_listed",
    )
)
"""A step's row's columns of a timing's."""


def _last(
    reads: Subquery, repo: ColumnElement[str] | None, last: int
) -> Select[*tuple[Any, ...]]:
    """The rows of the last timings of each of `reads`, kinds as they stood at
    an `as_of` or as they stand, in the repo `repo` names, or in all repos
    where it is none: the `last` that were listed ahead and the `last` that
    were not, and each read once with none for a listing with none.

    A kind's listed and unlisted timings are read apart, so that each read
    ends at its `last` rows of an index, however long the kind's history
    and however few of them the repo's, of one listing or ended by its
    `as_of`.
    """
    began = values(column("listed", Boolean), name="began").data([(True,), (False,)])
    of_kind = (
        select(
            StepTiming.ended_at,
            StepTiming.id,
            StepTiming.duration,
            StepTiming.listed_ahead,
        )
        .where(
            StepTiming.kind_code == reads.c.kind,
            StepTiming.listed_ahead == began.c.listed,
            # A timing that ended at the instant a step began had ended when
            # it began: one publication ends a step and begins the next.
            StepTiming.ended_at
            <= func.coalesce(reads.c.as_of, literal_column("'infinity'")),
        )
        .order_by(StepTiming.ended_at.desc(), StepTiming.id.desc())
        .limit(last)
    )
    if repo is not None:
        of_kind = of_kind.where(StepTiming.repo == repo)
    timings = of_kind.lateral("timings")
    return (
        select(
            *_NO_STEP,
            reads.c.kind.label("read_kind"),
            (null() if repo is None else repo).label("read_repo"),
            reads.c.as_of.label("read_as_of"),
            timings.c.id.label("timing_id"),
            timings.c.ended_at.label("timing_ended_at"),
            timings.c.duration,
            timings.c.listed_ahead.label("timing_listed"),
        )
        .select_from(reads)
        .join(began, true())
        .outerjoin(timings, true())
    )


_NO_STEP = tuple(
    null().label(name)
    for name in (
        "work_id",
        "code",
        "label",
        "state_code",
        "kind_code",
        "started_at",
        "listed_ahead",
        "marked",
        "conversation",
        "seq",
        "position",
        "run",
        "turn_started_at",
        "repo",
        "started",
        "timed",
    )
)
"""A timing's row's columns of a step's and its run's."""
