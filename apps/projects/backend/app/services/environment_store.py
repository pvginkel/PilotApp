"""The store: the environment where Pilot's brain runs, its every chat,
conversation and job, and whose sidecar syncs the record's tree (design 6
decision 2; F170.2; DB 645, 647).

The record names it: the Environment the latest Store Update of act `create`
made, unless that is gone. While the record names none, the store is the
environment `STORE_ENVIRONMENT_ID` names, the hand-made store until the switch;
with neither, there is no store. Every reader asks for it at its use and keeps
nothing: the record's store is recorded at run time, in whichever process makes
the switch, the store's update of act `create` (`StoreUpdater`). The store a
`create` replaces is the one the setting names, and the server never starts,
resets or stops it again.

The switch's transaction holds the store's turn alone, and every sync call
holds it beside the others from before it reads the store to its commit
(`store_turn`): a call from the replaced store either commits before the
switch moves its rows, or reads the new store and is refused.

The store's acts, its update's stop and its restart's wait and check, take a
Session by where it runs (DB decision 96; `in_store`).
"""

from collections.abc import Iterable
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import (
    ColumnElement,
    Integer,
    Select,
    and_,
    cast,
    exists,
    false,
    func,
    literal,
    or_,
    select,
)
from sqlalchemy.orm import Session

from app.agents.calls import GONE
from app.models import Environment, StoreUpdate
from app.models import Session as AgentSession
from app.models.reference import StoreUpdateAct

if TYPE_CHECKING:
    from app.services.session_use import SessionUse

STORE_REPOSITORY = "pvginkel/PilotProjects"
"""The repository the store is created from (F170.1)."""

STORE_NAME = "pilot-store"
"""The name the store is created with, on every stage (F170.1)."""

NO_STORE = "Pilot has no store environment"
"""The cause of a refusal while there is no store."""

STORE_LOCK = 645
"""The advisory lock's class of the store's turn, its second key 0."""


def the_recorded_store() -> Select[str, datetime]:
    """The store the record names, its `id` and when it was `made`: the
    Environment the latest Store Update of act `create` made, unless that is
    gone, and no row while it names none. An update that has made none yet, or
    never did, names no store, and leaves the one before it the store."""
    latest = (
        select(
            Environment.id, Environment.last_state, StoreUpdate.made_at.label("made")
        )
        .join(StoreUpdate, StoreUpdate.environment_id == Environment.id)
        .where(StoreUpdate.act_code == StoreUpdateAct.CREATE)
        .order_by(StoreUpdate.made_at.desc(), StoreUpdate.id.desc())
        .limit(1)
        .subquery()
    )
    return select(latest.c.id, latest.c.made).where(
        latest.c.last_state.is_distinct_from(GONE)
    )


def recorded_store(db: Session) -> str | None:
    """The id of the store the record names (`the_recorded_store`); None while
    it names none."""
    return db.scalars(the_recorded_store()).one_or_none()


def store_turn(db: Session, *, switch: bool = False) -> None:
    """Take the store's turn, held until `db`'s transaction ends: the
    switch's alone, a sync call's beside every other sync call's."""
    lock = func.pg_advisory_xact_lock if switch else func.pg_advisory_xact_lock_shared
    db.execute(
        select(lock(cast(literal(STORE_LOCK), Integer), cast(literal(0), Integer)))
    )


class EnvironmentStore:
    """Resolves the store: the record's, else the setting's."""

    def __init__(self, store_environment_id: str) -> None:
        """Keep the setting the store falls back on.

        Args:
            store_environment_id: `STORE_ENVIRONMENT_ID`, the store while the
                record names none; empty for none
        """
        self._setting = store_environment_id

    @property
    def named_by_the_setting(self) -> str | None:
        """The store the setting names, whatever the record names; None where
        it names none."""
        return self._setting or None

    def store_id(self, db: Session) -> str | None:
        """The store's environment id: the record's store, else the
        setting's; None with neither."""
        return recorded_store(db) or self._setting or None

    def every_one(self, db: Session) -> list[str]:
        """Every environment that an update has had for the store, and the one the setting
        names."""
        named = set(
            db.scalars(
                select(StoreUpdate.environment_id)
                .where(StoreUpdate.environment_id.is_not(None))
                .distinct()
            )
        )
        return sorted({env_id for env_id in (*named, self._setting) if env_id})

    def replaced(self, created_id: str) -> str | None:
        """The store a `create` of the store `created_id` replaces: the one
        the setting names, unless it names that one; None when it names
        none (DB 647)."""
        if not self._setting or self._setting == created_id:
            return None
        return self._setting

    def is_a_store(self, db: Session, env_id: str) -> bool:
        """Whether `env_id` is the store, or the one a `create` replaced,
        which the setting names once the record names another."""
        return env_id == self._setting or env_id == self.store_id(db)

    def in_store(self, uses: Iterable["SessionUse"]) -> ColumnElement[bool]:
        """Whether a Session is in the store, to the store's acts (DB
        decision 96): it runs in an Environment that is or was the store
        (`was_a_store`), or it holds none and its use's start takes the store
        (`SessionUse.takes_store`; design 7 decision 8)."""
        stores = select(StoreUpdate.environment_id).where(
            StoreUpdate.act_code == StoreUpdateAct.CREATE,
            StoreUpdate.environment_id.is_not(None),
        )
        runs: ColumnElement[bool] = AgentSession.environment_id.in_(stores)
        if self._setting:
            runs = or_(runs, AgentSession.environment_id == self._setting)
        taking = [
            condition for use in uses if (condition := use.takes_store()) is not None
        ]
        return or_(
            runs,
            and_(AgentSession.environment_id.is_(None), or_(false(), *taking)),
        )

    def was_a_store(self, db: Session, env_id: str) -> bool:
        """Whether `env_id` is or was the store, as the store's acts read a
        Session's Environment (`in_store`): the one the setting names, the
        hand-made store, which no update made, or one a Store Update of act
        `create` made, gone or not. A store the record named and lost keeps
        its Sessions when a `create` records another, which moves the
        setting's alone (`replaced`)."""
        return env_id == self._setting or bool(
            db.scalar(
                select(
                    exists().where(
                        StoreUpdate.environment_id == env_id,
                        StoreUpdate.act_code == StoreUpdateAct.CREATE,
                    )
                )
            )
        )
