"""The digest's first layer: the thing's Sessions and its project, and
`now`, where it stands, its runs still going and the asks a person was
handed (`digest.DigestService`)."""

from __future__ import annotations

import uuid
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, replace
from datetime import datetime
from typing import Any, Literal, cast
from zoneinfo import ZoneInfo

from sqlalchemy import ARRAY, ColumnElement, any_, func, literal, select
from sqlalchemy.orm import Session

from app.dashboard.address import AddressService, View
from app.dashboard.bounds import Bounds
from app.dashboard.catalogue import Catalogue, Dimension, Row
from app.dashboard.counts import COST
from app.dashboard.opens import TOP
from app.dashboard.planner import fixed
from app.dashboard.rows import RowsService
from app.dashboard.state import PREFIX, State, Value, write
from app.dashboard.statements_rows import LENGTH
from app.dashboard.words_state import Named, token
from app.models import Block, Hold, Item, ProgressStep, Work
from app.models import Session as AgentSession
from app.models.reference import ProgressState, SessionState
from app.services.step_estimate import StepEstimates
from app.services.working_on_reading import unanswered

SESSION = "psession"
"""The part of Pilot's Sessions, of which a run is one."""

ON_THE_MOVE = (SessionState.STARTING, SessionState.RUNNING)
"""The states of a Session whose turn goes on, which no ask waits on."""


@dataclass(frozen=True)
class Eta:
    """The time a run still takes as the app's badge words it, and the
    running step's kind."""

    line: str
    kind: str | None


@dataclass(frozen=True)
class Steps:
    """The steps a run published: how many are done of how many, the labels
    of those in progress in its list's order, and when the first of them
    began."""

    done: int
    of: int
    in_progress: tuple[str, ...]
    since: datetime | None


@dataclass(frozen=True)
class RunNow:
    """A run of the thing still going: its token and name, its steps, its
    time left and its page in the app."""

    token: str
    name: str | None
    steps: Steps | None
    eta: Eta | None
    open: str | None


@dataclass(frozen=True)
class Asked:
    """A document whose asks are a person's to answer: its title, how many
    are open and when the first of them came to the person."""

    document: str | None
    asks: int
    since: datetime


@dataclass(frozen=True)
class Now:
    """Where a thing stands: `state`, and `since` when; `held` its open
    Hold's kind; `asks` those handed to a person and still open; `runs` its
    runs still going; its last Call; and for one that ended, when and how."""

    state: Literal["running", "held", "waiting", "ended"]
    since: datetime | None
    held: str | None
    asks: tuple[Asked, ...]
    runs: tuple[RunNow, ...]
    last_call: datetime | None
    ended_at: datetime | None
    outcome: str | None
    address: str


class NowLayer:
    """Reads the thing's Sessions and its project, and where it stands."""

    def __init__(
        self,
        db: Session,
        address_service: AddressService,
        rows_service: RowsService,
        step_estimates: StepEstimates,
        bounds: Bounds,
    ) -> None:
        self.db = db
        self.address_service = address_service
        self.rows_service = rows_service
        self.step_estimates = step_estimates
        self.bounds = bounds

    # ------------------------------------------------------------ the thing

    def sessions(
        self, catalogue: Catalogue, part: Dimension, key: Value
    ) -> tuple[uuid.UUID, ...]:
        """The Sessions of the thing: its own where it is one, those a
        project works, else those its Calls ran in."""
        return self.sessions_of(catalogue, part, [key]).get(key, ())

    def sessions_of(
        self, catalogue: Catalogue, part: Dimension, keys: Sequence[Value]
    ) -> dict[Value, tuple[uuid.UUID, ...]]:
        """The Sessions of each thing of `part` among `keys`, by its key, as
        `sessions` reads one thing's."""
        if part.key == SESSION:
            return {key: (cast(uuid.UUID, key),) for key in keys}
        found: dict[Value, list[uuid.UUID]] = {key: [] for key in keys}
        if part.key == TOP:
            listed = select(AgentSession.project_id, AgentSession.id).where(
                AgentSession.project_id == any_(_array(keys, AgentSession.project_id))
            )
            for project, run in self.db.execute(listed):
                found[project].append(run)
            return {key: tuple(sessions) for key, sessions in found.items()}
        row = catalogue.row(catalogue.fact(catalogue.figure(COST).fact))
        path = part.path(row)
        session = row["session_id"]
        conditions = _of(part, row, keys)
        with self.bounds.read(self.db) as db:
            ran: Sequence[Any] = db.execute(
                select(path, session)
                .select_from(row.source())
                .where(*conditions, session.is_not(None))
                .distinct()
                .execution_options(max_statement_length=LENGTH)
            ).all()
        for key, one in ran:
            found[key].append(one)
        return {key: tuple(sessions) for key, sessions in found.items()}

    def project(self, catalogue: Catalogue, project: uuid.UUID) -> Named:
        projects = catalogue.dimension(TOP)
        thing = projects.thing
        assert thing is not None
        name = self.db.execute(select(thing.name).where(thing.key == project))
        return Named(token(projects, project), name.scalar_one())

    # ------------------------------------------------------------ now

    def now(
        self,
        entry: View,
        part: Dimension,
        key: Value,
        sessions: Sequence[uuid.UUID],
        *,
        ended: bool,
        ended_at: datetime | None,
        outcome: str | None,
        last_call: datetime | None,
        at: datetime,
    ) -> Now:
        """Where the thing stands at `at`."""
        catalogue = entry.catalogue
        zone = ZoneInfo(catalogue.zone)
        runs = () if ended else self.runs(catalogue, sessions, at)
        hold = (
            None
            if ended
            else self.db.execute(
                select(Hold.kind_code, Hold.started_at)
                .where(Hold.session_id.in_(sessions), Hold.ended_at.is_(None))
                .order_by(Hold.started_at)
                .limit(1)
            ).first()
        )
        asks = () if ended else self.asks(part, key, sessions)
        state: Literal["running", "held", "waiting", "ended"]
        since: datetime | None
        if ended:
            state, since = "ended", ended_at
        elif hold is not None:
            state, since = "held", hold[1]
        elif asks and not self.on_the_move(sessions):
            state, since = "waiting", min(one.since for one in asks)
        else:
            state = "running"
            since = min(
                (run.steps.since for run in runs if run.steps and run.steps.since),
                default=None,
            )
        return Now(
            state=state,
            since=_in(since, zone),
            held=None if hold is None else hold[0].value,
            asks=tuple(replace(one, since=one.since.astimezone(zone)) for one in asks),
            runs=tuple(
                replace(
                    run,
                    steps=None
                    if run.steps is None
                    else replace(run.steps, since=_in(run.steps.since, zone)),
                )
                for run in runs
            ),
            last_call=_in(last_call, zone),
            ended_at=_in(ended_at, zone) if ended else None,
            outcome=outcome if ended else None,
            address=_address(entry, at),
        )

    def runs(
        self, catalogue: Catalogue, sessions: Sequence[uuid.UUID], at: datetime
    ) -> tuple[RunNow, ...]:
        """The runs among `sessions` still going, the earliest begun first:
        each a Work's Session, with its steps and its time left."""
        part = catalogue.dimension(SESSION)
        thing = part.thing
        assert thing is not None
        found = self.db.execute(
            select(thing.key, thing.name, _or_none(thing.page))
            .join(Work, Work.id == thing.key)
            .where(thing.key.in_(sessions), ~thing.ended)
            .order_by(thing.at, thing.key)
        ).all()
        ids = [row[0] for row in found]
        steps = self.steps(ids)
        estimates = self.step_estimates.of(self.db, ids, at)
        return tuple(
            RunNow(
                token=token(part, row[0]),
                name=row[1],
                steps=steps.get(row[0]),
                eta=None
                if row[0] not in estimates
                else Eta(estimates[row[0]].line, estimates[row[0]].kind),
                open=row[2],
            )
            for row in found
        )

    def steps(self, work_ids: Sequence[uuid.UUID]) -> dict[uuid.UUID, Steps]:
        """The steps each run published, a run with none left out."""
        if not work_ids:
            return {}
        listed: dict[uuid.UUID, list[ProgressStep]] = {}
        for step in self.db.scalars(
            select(ProgressStep)
            .where(ProgressStep.work_id.in_(work_ids))
            .order_by(ProgressStep.work_id, ProgressStep.position)
        ):
            listed.setdefault(step.work_id, []).append(step)
        return {
            work_id: Steps(
                done=sum(step.state_code == ProgressState.DONE for step in each),
                of=len(each),
                in_progress=tuple(
                    step.label
                    for step in each
                    if step.state_code == ProgressState.ACTIVE
                ),
                since=min(
                    (
                        step.started_at
                        for step in each
                        if step.state_code == ProgressState.ACTIVE
                        and step.started_at is not None
                    ),
                    default=None,
                ),
            )
            for work_id, each in listed.items()
        }

    def asks(
        self, part: Dimension, key: Value, sessions: Sequence[uuid.UUID]
    ) -> tuple[Asked, ...]:
        """The asks a person was handed and has not answered, by document:
        of the items the thing's Sessions put, a project's of its items."""
        of = (
            Item.project_id == key
            if part.key == TOP
            else Item.created_by_session_id.in_(sessions)
        )
        found = self.db.execute(
            select(Item.title, func.count(Block.id), func.min(Block.handed_at))
            .select_from(Block)
            .join(Item, Item.id == Block.document_id)
            .where(
                of, Item.done_at.is_(None), Block.handed_at.is_not(None), unanswered()
            )
            .group_by(Item.id, Item.title)
            .order_by(func.min(Block.handed_at), Item.id)
        ).all()
        return tuple(Asked(row[0], row[1], cast(datetime, row[2])) for row in found)

    def on_the_move(self, sessions: Sequence[uuid.UUID]) -> bool:
        """Whether a turn of one of `sessions` goes on."""
        return (
            self.db.scalar(
                select(AgentSession.id)
                .where(
                    AgentSession.id.in_(sessions),
                    AgentSession.state_code.in_(ON_THE_MOVE),
                )
                .limit(1)
            )
            is not None
        )


def _address(view: View, at: datetime, state: State | None = None) -> str:
    """The address of `view`, or of `state` read as it was, with its time
    fixed as it stands at `at`."""
    state = state or view.address.state
    time = fixed(state.time, view.catalogue, view.weeks, at)
    return PREFIX + write(replace(state, time=time))


def _in(moment: datetime | None, zone: ZoneInfo) -> datetime | None:
    return None if moment is None else moment.astimezone(zone)


def _or_none(column: Any) -> Any:
    return literal(None) if column is None else column


def _of(part: Dimension, row: Row, keys: Sequence[Value]) -> list[ColumnElement[bool]]:
    """The conditions that keep the rows of the things of `part` among
    `keys`, a part's `narrows` among them."""
    thing = part.thing
    assert thing is not None
    held = _array(keys, thing.key)
    conditions = [part.path(row) == any_(held)]
    if part.narrows is not None:
        conditions.append(part.narrows(row, held))
    return conditions


def _array(keys: Iterable[Any], column: Any) -> Any:
    """`keys` as one array of `column`'s type."""
    return literal(list(keys), ARRAY(column.type))
