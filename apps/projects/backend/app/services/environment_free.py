"""The pool's free environments, the order a start takes them in, and which
environment a start of Pilot's that waits will take (design 2 §13.5; F171.1,
F171.5; DB 240, 649).

An environment of the pool is free while it is neither gone nor deleting and
no Session there is `running`, `starting` or `held`, nor an open work item's
`stopped` or `failed`, which may resume (DB 240, as slice 020's refinement D1
rules it; a done one's holds it no more, DB 347), nor `idle` an open work item
owed its nudge (DB 232), nor is a document a run registered there still open:
derived wherever it is read, no column.

An environment a waiting start will take is stopped neither by the claim's
stop (`ClaimStop`) nor to make room at the node's cap (`EnvironmentRoom`), so
that the start reuses its place on the node (`awaited`). It is the one a
Session `held` is in, or, for each work item placed by repository that has no
environment yet, one free environment of that repository. A start its
project's pause or a usage halt holds waits for no environment: either can
last for days, and its environment goes by the shutdown timer meanwhile. What
holds a start is its open Hold's kind (`holds`).
"""

import uuid
from collections.abc import Collection
from typing import Any

from sqlalchemy import (
    ColumnElement,
    Exists,
    UnaryExpression,
    and_,
    exists,
    func,
    or_,
    select,
)
from sqlalchemy.orm import InstrumentedAttribute, Session

from app.models import Document, Environment, Hold, Item, Work
from app.models import Session as AgentSession
from app.models.reference import EnvironmentUse, SessionState
from app.services.environment_service import LEAVING
from app.services.holds import KEEPS_NOTHING_UP

_UNDER_WAY_STATES = (
    SessionState.RUNNING,
    SessionState.STARTING,
    SessionState.HELD,
)
"""The states of a Session that holds its environment whatever its item: it
is under way there."""
_RESUMABLE_STATES = (SessionState.STOPPED, SessionState.FAILED)
"""The states of a Session that holds its environment while its work item is
open: it may resume there (refinement D1; DB 347)."""
_COMING_UP = ("provisioning", "starting")
"""The statuses of an environment whose bring-up has yet to end."""


def under_way_there(env_id: InstrumentedAttribute[str] | str) -> ColumnElement[bool]:
    """Whether a Session is under way in the environment, whatever its item:
    `running`, `starting` or `held` there."""
    return and_(
        AgentSession.environment_id == env_id,
        AgentSession.state_code.in_(_UNDER_WAY_STATES),
    )


def resumable_there(env_id: InstrumentedAttribute[str] | str) -> ColumnElement[bool]:
    """Whether a Session and the Item of its id are an open work item's run
    in the environment that is bound there between its turns: stopped or
    failed, which may resume there, or owed its nudge, which goes on there
    (DB 232), a done one's holding it no more, closed for good or by Finish
    (DB 347)."""
    return and_(
        AgentSession.environment_id == env_id,
        or_(
            AgentSession.state_code.in_(_RESUMABLE_STATES),
            AgentSession.nudge_owed_at.is_not(None),
        ),
        Item.id == AgentSession.id,
        Item.done_at.is_(None),
    )


def open_document_there(
    env_id: InstrumentedAttribute[str] | str,
) -> ColumnElement[bool]:
    """Whether a Document and the Item of its id are a document a work
    item's run registered in the environment that is still open, which binds
    the run there: its conversation goes on there once each is closed (DB
    240; design 2 §13.5)."""
    return and_(
        Document.source_environment_id == env_id,
        Item.id == Document.id,
        Item.done_at.is_(None),
    )


def _bound(env_id: InstrumentedAttribute[str] | str) -> ColumnElement[bool]:
    """Whether a Session holds the environment (refinement D1): one under
    way there, or a work item bound there between its turns."""
    return or_(
        exists().where(under_way_there(env_id)),
        exists().where(resumable_there(env_id)),
        exists().where(open_document_there(env_id)),
    )


def freedom() -> tuple[ColumnElement[bool], ...]:
    """The conditions of an Environment row that is free: the pool's,
    neither gone nor deleting, and not bound (DB 240, refinement D1)."""
    return (
        Environment.use_code == EnvironmentUse.POOL,
        Environment.last_state.not_in(LEAVING),
        ~_bound(Environment.id),
    )


def free(db: Session, row: Environment) -> bool:
    """Whether the environment, its row locked, is free, read afresh."""
    return bool(db.scalar(select(exists().where(Environment.id == row.id, *freedom()))))


def takeable(repo: str) -> tuple[ColumnElement[bool], ...]:
    """The conditions of a free environment of `repo` a start takes: stopped,
    stopping, or running under Pilot's claim."""
    return (Environment.repo == repo, *freedom(), _in_a_state_to_take())


def _in_a_state_to_take() -> ColumnElement[bool]:
    return or_(
        Environment.last_state.in_(("stopped", "stopping")),
        and_(
            Environment.last_state == "running",
            Environment.server_started_at.is_not(None),
        ),
    )


def take_order(
    running: ColumnElement[bool] | None = None,
) -> tuple[UnaryExpression[Any], ...]:
    """The order a start takes the free environments of its repository in:
    one that runs before any other, so that the start reuses its place on the
    node, then the most recently freed. `running` says which run, where a
    caller counts one more than the row's status does."""
    if running is None:
        running = Environment.last_state == "running"
    return (
        running.desc(),
        Environment.delete_due_at.desc().nulls_first(),
        Environment.id.asc(),
    )


def awaited(
    db: Session, row: Environment, creating: Collection[uuid.UUID] = ()
) -> bool:
    """Whether a start of Pilot's that waits will take the environment, its
    row locked (F171.1): one `held` there that a pause or a usage halt does
    not hold, or a work item's with no environment yet
    (`awaited_by_new_work`, given `creating`)."""
    return bool(db.scalar(select(_held_there(row.id)))) or awaited_by_new_work(
        db, row, creating
    )


def awaited_by_new_work(
    db: Session, row: Environment, creating: Collection[uuid.UUID] = ()
) -> bool:
    """Whether a work item with no environment yet will take the environment,
    its row locked: it is among the first free ones of its repository in the
    take's order (`take_order`), as many as there are such work items,
    whatever their projects. One whose bring-up of Pilot's has yet to end
    counts as the running one it becomes.

    Such a work item is `held` by anything but a pause or a usage halt, or
    `starting`, from the gate's release to its take. One of `creating` is
    left out: its take found none, and it is creating one of its own."""
    if row.use_code != EnvironmentUse.POOL:
        return False
    waiting = db.scalar(
        select(func.count())
        .select_from(AgentSession)
        .join(Work, Work.id == AgentSession.id)
        .where(
            Work.repo == row.repo,
            AgentSession.environment_id.is_(None),
            or_(
                AgentSession.state_code == SessionState.STARTING,
                _waits_for_an_environment(),
            ),
            AgentSession.id.not_in(creating),
        )
    )
    if not waiting:
        return False
    coming_up = and_(
        Environment.id == row.id,
        Environment.last_state.in_(_COMING_UP),
        Environment.server_started_at.is_not(None),
    )
    next_taken = db.scalars(
        select(Environment.id)
        .where(
            Environment.repo == row.repo,
            *freedom(),
            or_(_in_a_state_to_take(), coming_up),
        )
        .order_by(*take_order(or_(Environment.last_state == "running", coming_up)))
        .limit(waiting)
    ).all()
    return row.id in next_taken


def _held_there(env_id: str) -> Exists:
    """Whether a Session is `held` in the environment by anything but a pause
    or a usage halt."""
    return exists().where(
        AgentSession.environment_id == env_id, _waits_for_an_environment()
    )


def _waits_for_an_environment() -> ColumnElement[bool]:
    """Whether a Session is `held` by anything but a pause or a usage halt,
    as its open Hold reads."""
    return and_(
        AgentSession.state_code == SessionState.HELD,
        ~exists().where(
            Hold.session_id == AgentSession.id,
            Hold.ended_at.is_(None),
            Hold.kind_code.in_(KEEPS_NOTHING_UP),
        ),
    )
