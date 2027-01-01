"""Agents' rows of the leases: how a holder's list is taken, and which an environment has.

An app has registrations of its own, which are the truth, and sends the whole list of them,
one list after the other. The rows here are the copy: whatever a list has is there behind
it, and nothing else of that holder's, all in one transaction. So one lease takes the place
of another with no moment in between. There is no other call for a lease, and neither a
lease's age nor a holder's silence takes one away.

**Which environment a lease of the pool's has is Agents' own,** whatever a list says: the
holder saves it behind Agents, so that a list can come in which doesn't have it yet. Only
once that environment is being deleted or gone does Agents go by the list. So it is with one
that was created under a lease (`LeaseActs.create`), for as long as the list has none for
that. For which try its tree was made afresh is Agents' own too, and goes with the
environment.

**When an environment is to be stopped follows from the lists.** Its deadline is set as the
last lease goes that keeps it running, and cleared as one comes.

**Each list has a number, and none is taken that isn't above the last.** Two processes of
the holder's can have a list under way at once, and the older one may come in last.

**What is locked, and in what order:** the holder, by which its lists follow each other;
then the environments that a lease comes to or leaves, or is of another strength on, by
their ids; then the holder's leases, by theirs. Whoever gives a lease its environment, or
decides by the leases on one (`lease_rules`), locks in this order too, or locks the lease
and then only environments whose row nobody has. So a list waits for whoever has such an
environment's row, and who finds one locked passes over it.
"""

import logging
import uuid
from collections.abc import Callable, Collection
from typing import NamedTuple

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.agents.environment_answers import LEAVING
from app.agents.lease_answers import (
    EnvironmentLease,
    LeasesAnswer,
    LeaseStrength,
    ListedLease,
)
from app.agents.models import Environment, Lease, LeaseHolder

logger = logging.getLogger(__name__)


class _Stands(NamedTuple):
    """Where a lease is, and how strong."""

    environment_id: str | None
    strength: LeaseStrength


def take_list(
    db: Session,
    holder: str,
    number: int,
    listed: Collection[ListedLease],
    arm: Callable[[Environment], None],
) -> LeasesAnswer:
    """Have the holder's leases be those of its list `number`, unless a newer one was
    taken. A lease on an environment that Agents has none of is left out, and one that was
    there under its id goes. `arm` sets the deadline of an environment, its row locked, that
    no lease keeps running."""
    if not _is_the_newest(db, holder, number):
        logger.info(
            "A newer list of the leases of %s than %d was taken already", holder, number
        )
        return LeasesAnswer(taken=False, leases=_environments_of(db, holder))

    before = _standing(db, holder)
    leaving = _leaving(db, before)
    after = {
        lease.id: _Stands(_environment_of(lease, before, leaving), lease.strength)
        for lease in listed
    }
    locked = _lock(
        db,
        {
            stands.environment_id
            for _, stands in before.items() ^ after.items()
            if stands.environment_id is not None
        },
    )

    kept_running = _kept_running(db, locked)
    left_out = _write(db, holder, listed, leaving, locked)
    _set_deadlines(db, locked, kept_running, arm)
    return LeasesAnswer(
        taken=True, leases=_environments_of(db, holder), left_out=left_out
    )


def lock_lease(db: Session, lease_id: uuid.UUID) -> Lease | None:
    """The lease, locked and read afresh; None where Agents has none."""
    return db.scalars(
        select(Lease)
        .where(Lease.id == lease_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    ).one_or_none()


def give(
    db: Session, lease_id: uuid.UUID, row: Environment, fresh_for: str | None = None
) -> bool:
    """Give the lease the environment, whose row is locked, and say whether Agents has the
    lease. Its tree was made afresh for the try `fresh_for`, None where it is still to be
    reset."""
    lease = lock_lease(db, lease_id)
    if lease is None:
        return False
    lease.environment_id = row.id
    lease.fresh_for = fresh_for
    db.flush()
    return True


def move_leases(
    db: Session, env_id: str, to_env_id: str, arm: Callable[[Environment], None]
) -> None:
    """Have every lease on the environment, whoever holds it, on the other from here on,
    `arm` as in `take_list`. A holder's next list says where its own are to be."""
    locked = _lock(db, {env_id, to_env_id})
    kept_running = _kept_running(db, locked)
    for lease in db.scalars(
        select(Lease)
        .where(Lease.environment_id == env_id)
        .order_by(Lease.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    ):
        lease.environment_id = to_env_id
        lease.fresh_for = None
    db.flush()
    _set_deadlines(db, locked, kept_running, arm)


def leases_on(db: Session, env_id: str) -> tuple[EnvironmentLease, ...]:
    """The leases on the environment, whoever holds them, the one placed first first."""
    rows = db.execute(
        select(Lease.holder, Lease.held_for, Lease.reason, Lease.strength, Lease.since)
        .where(Lease.environment_id == env_id)
        .order_by(Lease.since, Lease.id)
    )
    return tuple(EnvironmentLease(*row) for row in rows)


def _is_the_newest(db: Session, holder: str, number: int) -> bool:
    """Whether the list is above every one taken of the holder's, which it then is the
    last of. The holder's row is locked from here on, made with its first list."""
    made = db.scalar(
        insert(LeaseHolder)
        .values(name=holder, last_list=number)
        .on_conflict_do_nothing(index_elements=[LeaseHolder.name])
        .returning(LeaseHolder.name)
    )
    if made is not None:
        return True
    row = db.scalars(
        select(LeaseHolder)
        .where(LeaseHolder.name == holder)
        .with_for_update()
        .execution_options(populate_existing=True)
    ).one()
    if number <= row.last_list:
        return False
    row.last_list = number
    return True


def _write(
    db: Session,
    holder: str,
    listed: Collection[ListedLease],
    leaving: Collection[str],
    locked: Collection[str],
) -> frozenset[uuid.UUID]:
    """Have a row for each lease that is listed and no other of the holder's, and say which
    are left out. The environments that any of them comes to are among those `locked`."""
    rows = {
        row.id: row
        for row in db.scalars(
            select(Lease)
            .where(Lease.holder == holder)
            .order_by(Lease.id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
    }
    # One may have been given its environment while the list waited for a lock.
    stands = {
        row.id: _Stands(row.environment_id, row.strength) for row in rows.values()
    }
    there = {*locked, *(its.environment_id for its in stands.values())}
    left_out = set()
    for lease in listed:
        env_id = _environment_of(lease, stands, leaving)
        if env_id is not None and env_id not in there:
            logger.info(
                "The lease %s of %s is left out: Agents has no environment %s",
                lease.id,
                holder,
                env_id,
            )
            left_out.add(lease.id)
            continue
        row = rows.pop(lease.id, None)
        if row is None:
            row = Lease(id=lease.id, holder=holder)
            db.add(row)
        elif row.environment_id != env_id:
            row.fresh_for = None
        for column, value in lease._replace(environment_id=env_id)._asdict().items():
            setattr(row, column, value)
    for row in rows.values():
        db.delete(row)
    db.flush()
    return frozenset(left_out)


def _environment_of(
    lease: ListedLease, stands: dict[uuid.UUID, _Stands], leaving: Collection[str]
) -> str | None:
    """The environment that the lease is on once its list is taken, where the holder's
    leases are as `stands` has them: one of the pool's keeps its own, and so does one that
    the list has none for, unless that is of those `leaving`."""
    is_agents_to_say = lease.repo is not None or lease.environment_id is None
    if is_agents_to_say and lease.id in stands:
        its_own = stands[lease.id].environment_id
        if its_own is not None and its_own not in leaving:
            return its_own
    return lease.environment_id


def _standing(db: Session, holder: str) -> dict[uuid.UUID, _Stands]:
    """Where each lease of the holder's is now, none of them locked."""
    leases = select(Lease.id, Lease.environment_id, Lease.strength).where(
        Lease.holder == holder
    )
    return {
        lease_id: _Stands(env_id, strength)
        for lease_id, env_id, strength in db.execute(leases)
    }


def _leaving(db: Session, stands: dict[uuid.UUID, _Stands]) -> set[str]:
    """Those of the leases' environments that are being deleted or gone."""
    env_ids = {its.environment_id for its in stands.values() if its.environment_id}
    return set(
        db.scalars(
            select(Environment.id).where(
                Environment.id.in_(env_ids), Environment.last_state.in_(LEAVING)
            )
        )
    )


def _lock(db: Session, env_ids: Collection[str]) -> dict[str, Environment]:
    """Those of the environments that Agents has, locked."""
    rows = db.scalars(
        select(Environment)
        .where(Environment.id.in_(env_ids))
        .order_by(Environment.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    return {row.id: row for row in rows}


def _kept_running(db: Session, env_ids: Collection[str]) -> set[str | None]:
    """Those of the environments that a lease, whoever's, keeps running."""
    return set(
        db.scalars(
            select(Lease.environment_id).where(
                Lease.environment_id.in_(env_ids),
                Lease.strength == LeaseStrength.KEPT_RUNNING,
            )
        )
    )


def _set_deadlines(
    db: Session,
    locked: dict[str, Environment],
    kept_running: Collection[str | None],
    arm: Callable[[Environment], None],
) -> None:
    """Clear the deadline of each environment that a lease keeps running now, and set that
    of any other which one kept running before, or which has none. Those that were
    `kept_running` are of those `locked`."""
    keeps_running = _kept_running(db, locked)
    for env_id, environment in locked.items():
        if env_id in keeps_running:
            environment.stop_due_at = None
        elif env_id in kept_running or environment.stop_due_at is None:
            arm(environment)
    db.flush()


def _environments_of(db: Session, holder: str) -> dict[uuid.UUID, str | None]:
    """Each lease of the holder's, with the environment that it is on."""
    leases = select(Lease.id, Lease.environment_id).where(Lease.holder == holder)
    return dict(db.execute(leases).all())
