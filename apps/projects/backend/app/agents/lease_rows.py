"""Agents' rows of the leases: how a holder's list is taken, and which an environment has.

An app has registrations of its own, which are the truth, and sends the whole list of them,
one list after the other. The rows here are the copy: whatever a list has is there behind
it, and nothing else of that holder's, all in one transaction. So one lease takes the place
of another with no moment in between. There is no other call for a lease, and neither a
lease's age nor a holder's silence takes one away.

**Each list has a number, and none is taken that isn't above the last.** Two processes of
the holder's can have a list under way at once, and the older one may come in last.

**What is locked, and in what order:** the holder, by which its lists follow each other;
then the environments that a lease comes to be on, by their ids; then the holder's leases,
by theirs. Whoever puts a lease on an environment, or decides by the leases on it, locks in
this order too. The key from a lease to its environment has a list wait for whoever has that
environment's row.
"""

import logging
import uuid
from collections.abc import Collection

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.agents.lease_answers import EnvironmentLease, LeasesAnswer, ListedLease
from app.agents.models import Environment, Lease, LeaseHolder

logger = logging.getLogger(__name__)


def take_list(
    db: Session, holder: str, number: int, listed: Collection[ListedLease]
) -> LeasesAnswer:
    """Have the holder's leases be those of its list `number`, unless a newer one was
    taken. A lease on an environment that Agents has none of is left out, and one that was
    there under its id goes."""
    if not _is_the_newest(db, holder, number):
        logger.info(
            "A newer list of the leases of %s than %d was taken already", holder, number
        )
        return LeasesAnswer(taken=False, leases=_environments_of(db, holder))

    there = _lock_newly_named(db, holder, listed)
    left_out = {
        lease.id: lease.environment_id
        for lease in listed
        if lease.environment_id is not None and lease.environment_id not in there
    }
    for lease_id, env_id in left_out.items():
        logger.info(
            "The lease %s of %s is left out: Agents has no environment %s",
            lease_id,
            holder,
            env_id,
        )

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
    taken = [lease for lease in listed if lease.id not in left_out]
    for lease in taken:
        row = rows.pop(lease.id, None)
        if row is None:
            row = Lease(id=lease.id, holder=holder)
            db.add(row)
        for column, value in lease._asdict().items():
            setattr(row, column, value)
    for row in rows.values():
        db.delete(row)
    db.flush()
    return LeasesAnswer(
        taken=True,
        leases={lease.id: lease.environment_id for lease in taken},
        left_out=frozenset(left_out),
    )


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


def _lock_newly_named(
    db: Session, holder: str, listed: Collection[ListedLease]
) -> set[str]:
    """The environments of the list that Agents has, those that a lease comes to be on
    locked as its key locks them. One that a lease of the holder's is on already is there,
    since Agents keeps the row of an environment that is gone."""
    known = {env_id for env_id in _environments_of(db, holder).values() if env_id}
    named = {lease.environment_id for lease in listed if lease.environment_id}
    return (named & known) | set(
        db.scalars(
            select(Environment.id)
            .where(Environment.id.in_(named - known))
            .order_by(Environment.id)
            .with_for_update(read=True, key_share=True)
        )
    )


def _environments_of(db: Session, holder: str) -> dict[uuid.UUID, str | None]:
    """Each lease of the holder's, with the environment that it is on."""
    leases = select(Lease.id, Lease.environment_id).where(Lease.holder == holder)
    return dict(db.execute(leases).all())
