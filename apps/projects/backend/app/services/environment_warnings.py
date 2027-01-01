"""The facts of Pilot's warnings on an act of the Environments popup's, read as the
question of the act opens (F177.9, F177.13): the work items an act that stops or
replaces the environment's pod breaks, and whether it is the store Pilot's brain
runs in.

The work items are those that hold a lease on the environment, each by the lease's
reason, which is its title. The lease's strength says whether one runs there, its turn
running, starting or held to resume, or is bound there between its turns, waiting on
you (F143.2). A chat's lease is no work item's, and adds nothing, nor does that of the
hand-made store a `create` replaced, which is an ordinary environment. The store is the
one the record names, or the setting's while it names none.

A list of the leases goes out first, so that the question has what the record says as
it opens, and not what it said at the last list.
"""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.calls import Agents, EnvironmentLease, LeaseStrength
from app.models import Item
from app.schemas.environments import EnvironmentWarningsSchema
from app.services.environment_store import EnvironmentStore
from app.services.lease_registrations import work_held_for
from app.services.lease_sender import HOLDER, LeaseSender


class EnvironmentWarnings:
    """Reads the facts of Pilot's warnings on an environment."""

    def __init__(
        self,
        db: Session,
        agents: Agents,
        lease_sender: LeaseSender,
        environment_store: EnvironmentStore,
    ) -> None:
        """
        Args:
            db: The request's session
            agents: Has the leases on an environment
            lease_sender: Brings them up to date
            environment_store: Says which environment is the store
        """
        self._db = db
        self._agents = agents
        self._sender = lease_sender
        self._store = environment_store

    def read(self, env_id: str) -> EnvironmentWarningsSchema:
        """The titles of the work items running there and of those waiting
        there, each in the order they were placed, and whether it is the
        store. The caller has no transaction open.

        Raises:
            ControllerUnreachable: Agents did not answer
        """
        self._sender.send_on(self._db)
        answer = self._agents.known_environment(env_id)
        leases = () if answer is None else answer.leases
        works = self._works_leases(leases)
        return EnvironmentWarningsSchema(
            running=[
                lease.reason
                for lease in works
                if lease.strength is not LeaseStrength.RESERVED
            ],
            waiting=[
                lease.reason
                for lease in works
                if lease.strength is LeaseStrength.RESERVED
            ],
            store=self._store.store_id(self._db) == env_id,
        )

    def _works_leases(
        self, leases: tuple[EnvironmentLease, ...]
    ) -> list[EnvironmentLease]:
        """The work items' and the jobs' leases among them, in the order in which those
        were placed: ones placed in one transaction have the same `since`, and their
        Items' order on the timeline is theirs."""
        of_works = {
            work_id: lease
            for lease in leases
            if lease.holder == HOLDER
            and (work_id := work_held_for(lease.held_for)) is not None
        }
        placed = self._db.execute(
            select(Item.id, Item.seq).where(Item.id.in_(of_works))
        ).all()
        by_placing = sorted(
            placed, key=lambda item: (of_works[item.id].since, item.seq)
        )
        return [of_works[item.id] for item in by_placing]
