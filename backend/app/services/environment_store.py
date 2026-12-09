"""The store: the environment where Pilot's brain runs, its every chat,
conversation and job, and whose sidecar syncs the record's tree (design 6
decision 2; F170.2; DB 645).

The record names it: the one Environment of use `store` not gone. While the
record names none, the store is the environment `STORE_ENVIRONMENT_ID` names,
the hand-made store until the switch; with neither, there is no store. Every
reader asks for it at its use and keeps nothing: the record's store is
recorded at run time, in whichever process makes the switch.
"""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Environment
from app.models.reference import EnvironmentUse
from app.services.environment_service import GONE

STORE_REPOSITORY = "pvginkel/PilotProjects"
"""The repository the store is created from (F170.1)."""

NO_STORE = "Pilot has no store environment"
"""The cause of a refusal while there is no store."""


def recorded_store(db: Session) -> str | None:
    """The id of the store the record names, the Environment of use `store`
    not gone; None while it names none."""
    return db.scalar(
        select(Environment.id).where(
            Environment.use_code == EnvironmentUse.STORE,
            Environment.last_state.is_distinct_from(GONE),
        )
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
