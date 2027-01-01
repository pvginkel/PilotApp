"""Agents' rows of its environments: what KubeCoder reports of each written there, what
is told of one that changed, and how one stands.

Agents has a row of every environment of the fleet, from the first report of it on, and
keeps it, `gone`, once the environment has left the fleet.

**A change of an environment's name, its repository or its state is told of by an event,
`environment_changed`, and so is its first row.** KubeCoder reports one far more often
than any of these changes, and then there is none. Whoever writes one of the three does it
by `write`, or by one of the functions here that report, and has the event with it.

**The events are the last that their transaction saves.** The first of them takes a lock
that no follower gets past until the transaction is over (`pilot_platform.events.saved`),
so one that worked on behind it, or waited for KubeCoder, would hold up every other event.
They are therefore saved as the transaction commits, one for each environment that
changed in it, with what its row then has.
"""

from collections.abc import Iterable, Iterator
from datetime import datetime
from typing import Any

from sqlalchemy import Select, event, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session, SessionTransaction

from app.agents.controller_shapes import EnvironmentList, ReportedEnvironment
from app.agents.environment_answers import (
    ENVIRONMENT_CHANGED,
    GONE,
    EnvironmentAnswer,
    ToldEnvironment,
)
from app.agents.lease_rows import leases_on
from app.agents.models import EVENTS, Environment

_CHANGED = "agents_environments_changed"
"""Under this a Session's `info` has the environments to tell of, by the transaction or
the savepoint that changed them."""


def write(row: Environment, **told: str | None) -> None:
    """Write what is told of the environment, its `name`, `repo` or `last_state`, and
    have its transaction tell of it where that changes any. The row is locked."""
    before = {column: getattr(row, column) for column in told}
    if told == before:
        return
    for column, value in told.items():
        setattr(row, column, value)
    db = Session.object_session(row)
    assert db is not None
    _has_changed(db, row.id)


def reported_columns(
    environment: ReportedEnvironment, seen_at: datetime
) -> dict[str, Any]:
    """The columns of an environment's row the controller's report gives (§13.1).

    A null `name` is unset at the controller, whose callers fall back to the
    environment id. The repository is the environment's own, never one of its
    extras (DB 644).
    """
    return {
        "name": environment.name or environment.env_id,
        "repo": environment.repo,
        "last_state": environment.status,
        "last_seen_at": seen_at,
        "exempt": environment.exempt,
    }


def report_first(
    db: Session, environment: ReportedEnvironment, seen_at: datetime
) -> bool:
    """Make the environment's row from the controller's report, and say whether there was
    none. One that is there has a report that may be newer, and is left as it is,
    unlocked."""
    columns = reported_columns(environment, seen_at)
    return _make(db, environment.env_id, columns)


def report(db: Session, environment: ReportedEnvironment, seen_at: datetime) -> None:
    """The environment's row brought up to date from the controller's report, and made
    where there is none."""
    held = _locked().where(Environment.id == environment.env_id)
    row = db.scalars(held).one_or_none()
    if row is None:
        if report_first(db, environment, seen_at):
            return
        # Another transaction has made it meanwhile.
        row = db.scalars(held).one()
    _report(row, environment, seen_at)


def report_list(db: Session, listing: EnvironmentList, seen_at: datetime) -> None:
    """The rows brought up to date from the controller's list, the whole fleet: each
    environment on it as `report` has it, and any other `gone`. One that the list names
    and nobody can read is left as it is."""
    reported = {environment.env_id: environment for environment in listing.items}
    rows = {
        row.id: row
        for row in db.scalars(
            _locked()
            .where(
                or_(
                    Environment.id.in_(reported),
                    Environment.last_state.is_distinct_from(GONE),
                )
            )
            .order_by(Environment.id)
        )
    }
    for env_id, row in rows.items():
        if env_id in reported:
            _report(row, reported[env_id], seen_at)
        elif env_id not in listing.unprojectable:
            write(row, last_state=GONE)
    for env_id in sorted(reported.keys() - rows.keys()):
        report(db, reported[env_id], seen_at)


def report_gone(db: Session, env_id: str) -> None:
    """The environment's row `gone`; nothing where there is none."""
    row = db.scalars(_locked().where(Environment.id == env_id)).one_or_none()
    if row is not None:
        write(row, last_state=GONE)


def put(
    db: Session, env_id: str, name: str, repo: str | None, exempt: bool, at: datetime
) -> None:
    """An environment that KubeCoder never told of, as a report of its would leave it at
    `at`; one of Pilot's own that is not the pool's where it was created from `repo`."""
    _make(db, env_id, {"name": name, "exempt": exempt, "last_seen_at": at})
    row = db.scalars(_locked().where(Environment.id == env_id)).one()
    row.exempt = exempt
    if repo is None:
        write(row, name=name)
    else:
        row.server_created_at = at
        write(row, name=name, repo=repo)


def as_it_is(db: Session, env_id: str) -> EnvironmentAnswer | None:
    """The environment as its row has it, the caller's own changes with it; None where
    there is none. Where the caller has changed it, the event of that is still to come,
    and has a number above this answer's."""
    # In this order: what is read behind the number has the change of every event up to
    # it.
    as_of = EVENTS.up_to(db)
    told = next(_told(db, [env_id]), None)
    if told is None:
        return None
    return EnvironmentAnswer(told, as_of, leases_on(db, env_id))


def told_of(db: Session, env_ids: Iterable[str]) -> dict[str, ToldEnvironment]:
    """Each of the environments as its row has it, by its id; one with no row is left
    out."""
    return {told.id: told for told in _told(db, env_ids)}


def everything(db: Session) -> Iterator[tuple[str, dict[str, Any]]]:
    """Every environment as the event that would tell of it, for an app that begins to
    follow, the gone ones too: its copy can have one that went since."""
    for told in _told(db, None):
        yield ENVIRONMENT_CHANGED, told.model_dump(mode="json")


def _make(db: Session, env_id: str, columns: dict[str, Any]) -> bool:
    """Make an environment's row, of no pool, and say whether there was none."""
    made = db.scalar(
        insert(Environment)
        .values(id=env_id, pooled=False, **columns)
        .on_conflict_do_nothing(index_elements=[Environment.id])
        .returning(Environment.id)
    )
    if made is None:
        return False
    _has_changed(db, made)
    return True


def _report(
    row: Environment, environment: ReportedEnvironment, seen_at: datetime
) -> None:
    columns = reported_columns(environment, seen_at)
    row.last_seen_at = columns.pop("last_seen_at")
    row.exempt = columns.pop("exempt")
    write(row, **columns)


def _locked() -> Select[Environment]:
    return (
        select(Environment).with_for_update().execution_options(populate_existing=True)
    )


def _told(db: Session, env_ids: Iterable[str] | None) -> Iterator[ToldEnvironment]:
    rows = select(
        Environment.id, Environment.name, Environment.repo, Environment.last_state
    ).order_by(Environment.id)
    if env_ids is not None:
        rows = rows.where(Environment.id.in_(env_ids))
    for row in db.execute(rows).all():
        yield ToldEnvironment(
            id=row.id, name=row.name, repo=row.repo, state=row.last_state
        )


def _has_changed(db: Session, env_id: str) -> None:
    transaction = db.get_nested_transaction() or db.get_transaction()
    assert transaction is not None
    changed = db.info.setdefault(_CHANGED, {})
    changed.setdefault(transaction, set()).add(env_id)


@event.listens_for(Session, "before_commit")
def _tell(db: Session) -> None:
    if db.in_nested_transaction() or _CHANGED not in db.info:
        return
    changed: set[str] = set().union(*db.info.pop(_CHANGED).values())
    db.flush()
    for told in _told(db, changed):
        EVENTS.save(db, ENVIRONMENT_CHANGED, told.model_dump(mode="json"))


@event.listens_for(Session, "after_soft_rollback")
def _forget(db: Session, rolled_back: SessionTransaction) -> None:
    db.info.get(_CHANGED, {}).pop(rolled_back, None)


@event.listens_for(Session, "after_transaction_end")
def _forget_all(db: Session, ended: SessionTransaction) -> None:
    if ended.parent is None:
        db.info.pop(_CHANGED, None)
