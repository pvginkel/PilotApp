"""What Agents may do by itself with an environment, by the leases on it, and which
environments of the pool stay up for a lease that still waits for one (F171.1).

**An environment of the pool is free while no lease is on it,** and it is neither being
deleted nor gone. Only a free one is given to a lease, loses its name and is deleted.

**What may be stopped goes by the strongest lease on it,** whoever holds it:

- with one that is `kept_running`, nothing stops it, and it has no deadline;
- with one that is `kept_idle`, its deadline stops it and so does the room for a lease's
  environment, and neither its being unused nor the room for a person's start;
- with one that is `reserved`, whatever stops one that has none.

What a person does with an environment, and what a lease's holder asks for, is done
whatever leases there are.

**As many free environments of a repository stay up as leases wait for one of it,** so that
each takes over a place on the node that is there already: the first ones in the order in
which they are given (`take_order`). Agents reads nothing here but its own tables. What
has a lease, and how strong it is, is its holder's to say.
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

from app.agents.environment_answers import LEAVING
from app.agents.lease_answers import LeaseStrength
from app.agents.models import Environment, Lease

_COMING_UP = ("provisioning", "starting")
"""The statuses of an environment whose bring-up has yet to end."""


def kept_running(env_id: InstrumentedAttribute[str] | str) -> Exists:
    """Whether a lease keeps the environment from every stop."""
    return _leased(env_id).where(Lease.strength == LeaseStrength.KEPT_RUNNING)


def kept_from_others(env_id: InstrumentedAttribute[str] | str) -> Exists:
    """Whether a lease keeps the environment from a stop because nobody uses it, and from
    making room for a person's start."""
    return _leased(env_id).where(
        Lease.strength.in_((LeaseStrength.KEPT_RUNNING, LeaseStrength.KEPT_IDLE))
    )


def is_free() -> tuple[ColumnElement[bool], ...]:
    """The conditions of an Environment row that is free."""
    return (
        Environment.pooled.is_(True),
        Environment.last_state.not_in(LEAVING),
        ~_leased(Environment.id),
    )


def free(db: Session, row: Environment) -> bool:
    """Whether the environment, its row locked, is free, read afresh."""
    return bool(db.scalar(select(exists().where(Environment.id == row.id, *is_free()))))


def takeable(repo: str) -> tuple[ColumnElement[bool], ...]:
    """The conditions of a free environment of `repo` that is given to a lease: stopped,
    stopping, or running under Pilot's claim."""
    return (Environment.repo == repo, *is_free(), _in_a_state_to_take())


def take_order(
    running: ColumnElement[bool] | None = None,
) -> tuple[UnaryExpression[Any], ...]:
    """The order in which the free environments of a repository are given: one that runs
    before any other, so that its place on the node is used again, then the most recently
    freed. `running` says which run, where a caller counts one more than the row's status
    does."""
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
    """Whether a lease that has no environment yet will get this one: it is among the first
    free ones of its repository in the order of `take_order`, as many as there are such
    leases, whoever holds them. One whose bring-up of Pilot's has yet to end counts as the
    running one that it becomes.

    A lease of `creating` is left out: there was none for it, and one is being created."""
    if not row.pooled:
        return False
    waiting = db.scalar(
        select(func.count())
        .select_from(Lease)
        .where(
            Lease.repo == row.repo,
            Lease.environment_id.is_(None),
            Lease.id.not_in(creating),
        )
    )
    if not waiting:
        return False
    coming_up = and_(
        Environment.id == row.id,
        Environment.last_state.in_(_COMING_UP),
        Environment.server_started_at.is_not(None),
    )
    next_given = db.scalars(
        select(Environment.id)
        .where(
            Environment.repo == row.repo,
            *is_free(),
            or_(_in_a_state_to_take(), coming_up),
        )
        .order_by(*take_order(or_(Environment.last_state == "running", coming_up)))
        .limit(waiting)
    ).all()
    return row.id in next_given


def _leased(env_id: InstrumentedAttribute[str] | str) -> Exists:
    return exists().where(Lease.environment_id == env_id)


def _in_a_state_to_take() -> ColumnElement[bool]:
    return or_(
        Environment.last_state.in_(("stopped", "stopping")),
        and_(
            Environment.last_state == "running",
            Environment.server_started_at.is_not(None),
        ),
    )
