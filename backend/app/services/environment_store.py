"""The store: the environment where Pilot's brain runs, its every chat,
conversation and job, and whose sidecar syncs the record's tree (design 6
decision 2; F170.2; DB 645, 647).

The record names it: the one Environment of use `store` not gone. While the
record names none, the store is the environment `STORE_ENVIRONMENT_ID` names,
the hand-made store until the switch; with neither, there is no store. Every
reader asks for it at its use and keeps nothing: the record's store is
recorded at run time, in whichever process makes the switch, the store's
update of act `create` (`StoreUpdater`). The store a `create` replaces is the
one the setting names, and the server never starts, resets or stops it again.

The switch's transaction holds the store's turn alone, and every sync call
holds it beside the others from before it reads the store to its commit
(`store_turn`): a call from the replaced store either commits before the
switch moves its rows, or reads the new store and is refused.
"""

from sqlalchemy import Integer, cast, func, literal, select
from sqlalchemy.orm import Session

from app.models import Environment
from app.models.reference import EnvironmentUse
from app.services.environment_service import GONE

STORE_REPOSITORY = "pvginkel/PilotProjects"
"""The repository the store is created from (F170.1)."""

STORE_NAME = "pilot-store"
"""The name the store is created with, on every stage (F170.1)."""

NO_STORE = "Pilot has no store environment"
"""The cause of a refusal while there is no store."""

STORE_LOCK = 645
"""The advisory lock's class of the store's turn, its second key 0."""


def recorded_store(db: Session) -> str | None:
    """The id of the store the record names, the Environment of use `store`
    not gone; None while it names none."""
    return db.scalar(
        select(Environment.id).where(
            Environment.use_code == EnvironmentUse.STORE,
            Environment.last_state.is_distinct_from(GONE),
        )
    )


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

    def store_id(self, db: Session) -> str | None:
        """The store's environment id: the record's store, else the
        setting's; None with neither."""
        return recorded_store(db) or self._setting or None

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
