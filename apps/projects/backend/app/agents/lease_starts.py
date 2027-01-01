"""The start of what a lease is for, in the two calls that its holder makes: the lease is
given its environment, and that is brought up (F143.1; DB 239 to 242). One that goes on in
the environment that it is on already makes the second alone.

Each can be made again after an answer that was lost, and goes on from what was saved of
it: which environment the lease has, whether its tree was made afresh, and whether a
bring-up there still awaits its settle. What KubeCoder has answered and was never saved,
since the app ended in between, is lost: then another environment is created, or one is
reset once more.

**A start that wants its tree afresh says for which try of the holder's.** Its environment
is one of the pool: a created one is as it should be, and any other is reset. Asked for
the same try again it is reset no second time, and asked for another one it is. What was
last made afresh for which try stands at the lease (`Lease.fresh_for`).

**One that is still to be reset is under Pilot's claim from the moment on that it is given
for that,** also where nothing of Pilot's has run there yet. So the shutdown timer has it
as soon as its lease no longer keeps it running, whatever became of the start.

An environment that a lease is on by name is never renamed or reset.

One that is closed for starts (`LeaseActs.close`) is brought up under no lease, and the start
is refused in the words that it was closed with.
"""

import uuid
from typing import TYPE_CHECKING, NamedTuple

from sqlalchemy import select

from app.agents.environment_answers import LEAVING, EnvironmentClosed, LeaseUnknown
from app.agents.environment_pool import EnvironmentPool
from app.agents.environment_service import (
    ClaimedStart,
    EnvironmentService,
    claim,
    coming_up,
    lock_environment,
)
from app.agents.lease_rows import give, lock_lease
from app.agents.lease_rules import free
from app.agents.models import Environment, Lease
from app.database import scoped_session

if TYPE_CHECKING:
    from app.services.container import ServiceContainer


class Given(NamedTuple):
    """The environment that a lease has."""

    env_id: str
    is_fresh: bool
    """Whether its tree was made for the try already."""


class _Asked(NamedTuple):
    """What a lease that has no environment yet asks for."""

    repo: str
    name: str | None
    had: str | None
    """The environment that it had, which is being deleted or gone; None for none."""


class LeaseStarts:
    """Gives a lease its environment, and brings it up."""

    def __init__(
        self,
        container: "ServiceContainer",
        environment_service: EnvironmentService,
        environment_pool: EnvironmentPool,
    ) -> None:
        """
        Args:
            container: Gives each transaction its database session
            environment_service: Brings an environment up
            environment_pool: Has the free ones, creates one and names it
        """
        self._container = container
        self._environments = environment_service
        self._pool = environment_pool

    def give(self, lease_id: uuid.UUID, afresh_for: str) -> Given:
        """The environment of the lease, one of the pool's, for the try `afresh_for`: the
        one that it has, unless that is being deleted or gone, else a free one of its
        repository, else one that is created. It is named as the lease says by then, and
        its bring-up is not waited for.

        Raises:
            LeaseUnknown: Agents has no such lease, or no longer has it once the
                environment that was created for it is there
            ControllerProblem: The controller refused the create or the name
            ControllerUnreachable: The controller did not answer
            ExternalServiceException: The controller failed otherwise
        """
        given, asked = self._its_own_or_a_free_one(lease_id, afresh_for)
        if given is None:
            given = self._created(lease_id, asked, afresh_for)
        elif not given.is_fresh:
            self._pool.name(given.env_id, asked.name)
        return given

    def bring_up(
        self, env_id: str, lease_id: uuid.UUID | None, afresh_for: str | None
    ) -> None:
        """Bring the environment up for the lease, and wait until that has settled: reset
        where its tree is still to be made for the try `afresh_for`; by the wait alone
        where a bring-up of Pilot's there has yet to settle; else started as it stands,
        which changes nothing of one that runs.

        Raises:
            LeaseUnknown: Agents has no such lease there
            EnvironmentClosed: It is closed for starts
            EnvironmentStartFailed: The controller refused the start or the reset, or the
                environment came to rest otherwise than running
            ControllerProblem: The controller refused a call otherwise
            ControllerUnreachable: The controller did not answer
            ExternalServiceException: The controller failed otherwise
        """
        with scoped_session(self._container) as db:
            is_owed = False
            if lease_id is not None:
                lease = db.get(Lease, lease_id, populate_existing=True)
                if lease is None or lease.environment_id != env_id:
                    raise LeaseUnknown(lease_id)
                closed = db.scalar(
                    select(Environment.closed_for_starts_words).where(
                        Environment.id == env_id
                    )
                )
                if closed is not None:
                    raise EnvironmentClosed(env_id, closed)
                # One by name is never made afresh.
                is_owed = lease.repo is not None and afresh_for not in (
                    None,
                    lease.fresh_for,
                )
            is_coming_up = coming_up(db, env_id)
        if is_owed:
            assert lease_id is not None and afresh_for is not None
            self._environments.reset(
                env_id,
                _Afresh(self._container, self._environments, lease_id, afresh_for),
            )
        elif is_coming_up:
            self._environments.settle(env_id, ClaimedStart(self._environments))
        else:
            self._environments.start(env_id, ClaimedStart(self._environments))

    def leave(
        self, env_id: str, lease_id: uuid.UUID | None, afresh_for: str | None
    ) -> None:
        """An environment that was created for a start that moved on before it was the
        start's: it is the lease's where there is one that has it or waits for one, its
        tree as good as made for the try `afresh_for`, since nobody was in it, and else it
        is stopped (`EnvironmentPool.stop_untaken`).

        Raises:
            ControllerUnreachable: The controller did not answer
            ExternalServiceException: The controller failed otherwise
        """
        if lease_id is not None:
            with scoped_session(self._container) as db:
                row = lock_environment(db, env_id)
                lease = lock_lease(db, lease_id)
                if lease is not None and (
                    lease.environment_id == env_id
                    or (lease.environment_id is None and free(db, row))
                ):
                    give(db, lease_id, row, afresh_for)
                    return
        self._pool.stop_untaken(env_id)

    def _its_own_or_a_free_one(
        self, lease_id: uuid.UUID, afresh_for: str
    ) -> tuple[Given | None, _Asked]:
        """The environment that the lease has or is given now, None where there is none to
        give, and what the lease asks for."""
        while True:
            with scoped_session(self._container) as db:
                env_id = db.scalar(
                    select(Lease.environment_id).where(Lease.id == lease_id)
                )
                row = None if env_id is None else lock_environment(db, env_id)
                lease = lock_lease(db, lease_id)
                if lease is None:
                    raise LeaseUnknown(lease_id)
                if lease.environment_id != env_id:
                    # Given another one just now, by another process's start.
                    continue
                # One by name has its environment from the list.
                assert lease.repo is not None
                asked = _Asked(lease.repo, lease.environment_name, env_id)
                if row is not None and row.last_state not in LEAVING:
                    return _its_own(lease, row, afresh_for), asked
                taken = self._pool.take(db, lease.repo, lease_id)
                return None if taken is None else Given(taken.id, False), asked

    def _created(self, lease_id: uuid.UUID, asked: _Asked, afresh_for: str) -> Given:
        """One that is created for the lease, and is its own from the commit of its row
        on. Where the lease was given another one meanwhile, by another process's start,
        it keeps that, and the one that was created is stopped."""
        created = self._pool.create(asked.repo, asked.name, lease_id)
        with scoped_session(self._container) as db:
            self._pool.record_created(db, created, asked.repo)
            row = lock_environment(db, created.env_id)
            lease = lock_lease(db, lease_id)
            is_known = lease is not None
            is_its_own = lease is not None and lease.environment_id == asked.had
            if is_its_own:
                give(db, lease_id, row, afresh_for)
        if not is_known:
            raise LeaseUnknown(lease_id, made=created.env_id)
        if is_its_own:
            return Given(created.env_id, True)
        self._pool.stop_untaken(created.env_id)
        return self.give(lease_id, afresh_for)


class _Afresh(ClaimedStart):
    """The reset for a lease's try: once the controller has taken it, the lease's tree is
    made for the try, in one transaction with the claim."""

    def __init__(
        self,
        container: "ServiceContainer",
        environment_service: EnvironmentService,
        lease_id: uuid.UUID,
        afresh_for: str,
    ) -> None:
        super().__init__(environment_service)
        self._container = container
        self._lease_id = lease_id
        self._afresh_for = afresh_for

    def scheduled(self, env_id: str) -> None:
        with scoped_session(self._container) as db:
            claim(lock_environment(db, env_id))
            lease = lock_lease(db, self._lease_id)
            if lease is not None and lease.environment_id == env_id:
                lease.fresh_for = self._afresh_for


def _its_own(lease: Lease, row: Environment, afresh_for: str) -> Given:
    """The environment that the lease has, both locked: claimed for its reset, where its
    tree is still to be made for the try."""
    is_fresh = lease.fresh_for == afresh_for
    if not is_fresh:
        claim(row)
    return Given(row.id, is_fresh)
