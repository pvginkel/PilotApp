"""The facts of Pilot's warnings on an act of the Environments popup's, read
from Pilot's record as the question of the act opens (F177.9, F177.13): the
work items an act that stops or replaces the environment's pod breaks, and
whether it is the store Pilot's brain runs in.

A work item is running there while its turn is running, starting or held to
resume there; one is waiting there while it is bound there between its turns,
waiting on you (F143.2), by the rule of what binds an environment of the pool. A
chat answering there is no work item, and adds nothing. The store is the one
the record names, or the setting's while it names none: the hand-made store a
`create` replaced is an ordinary environment, with no warning.
"""

from collections.abc import Sequence

from sqlalchemy import select, union
from sqlalchemy.orm import Session, aliased

from app.models import Item
from app.models import Session as AgentSession
from app.schemas.environments import EnvironmentWarningsSchema
from app.services.environment_free import (
    open_document_there,
    resumable_there,
    under_way_there,
)
from app.services.environment_store import EnvironmentStore


class EnvironmentWarnings:
    """Reads the facts of Pilot's warnings on an environment."""

    def __init__(self, db: Session, environment_store: EnvironmentStore) -> None:
        self._db = db
        self._store = environment_store

    def read(self, env_id: str) -> EnvironmentWarningsSchema:
        """The titles of the work items running there and of those waiting
        there, each in the order they were placed, and whether it is the
        store."""
        running = self._db.execute(
            select(Item.id, Item.title)
            .where(Item.id == AgentSession.id, under_way_there(env_id))
            .order_by(Item.created_at, Item.seq)
        ).all()
        work = aliased(Item)
        bound = union(
            select(Item.id, Item.title, Item.created_at, Item.seq).where(
                resumable_there(env_id)
            ),
            select(work.id, work.title, work.created_at, work.seq).where(
                open_document_there(env_id), work.id == Item.created_by_session_id
            ),
        ).subquery()
        waiting: Sequence[str] = self._db.scalars(
            select(bound.c.title)
            .where(bound.c.id.not_in([row.id for row in running]))
            .order_by(bound.c.created_at, bound.c.seq)
        ).all()
        return EnvironmentWarningsSchema(
            running=[row.title for row in running],
            waiting=list(waiting),
            store=self._store.store_id(self._db) == env_id,
        )
