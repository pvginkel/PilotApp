"""The store's refresh: the store, the one environment of Pilot's that never
rests, restarted onto current images (design 6 decision 8; F172.1, F172.2; DB
648).

Every hour, at its first tick first, the timer `store-refresh` reads the store's image drift, the store as it stands then
(`EnvironmentStore`), the setting's while the record names none. When an image
of its pod is `stale` and no update is unlifted and the store's work is not
under way, the server makes a Store Update of act `restart`
(`StoreUpdateService.make_restart`), which the store's update runs
(`StoreUpdater`); `unchecked` alone never restarts. A refresh owed for more
than a day, stale at every read since and never made, is logged at each read.
"""

import logging
import time
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING

from sqlalchemy.orm import Session

from app.agents.calls import Agents
from app.services.environment_store import EnvironmentStore
from app.services.store_update_service import StoreUpdateService
from app.services.store_updater import StoreUpdater
from app.services.supervisor import Supervisor

if TYPE_CHECKING:
    from app.services.container import ServiceContainer

logger = logging.getLogger(__name__)

REFRESH_TIMER = "store-refresh"

REFRESH_EVERY = timedelta(hours=1)
"""How often the timer reads the store's image drift (F172.1)."""

OWED_TOO_LONG = timedelta(days=1)
"""How long a refresh is owed before each read logs it."""


class StoreRefresh:
    """Restarts the store when its images drift and it is at rest."""

    def __init__(
        self,
        container: "ServiceContainer",
        supervisor: Supervisor,
        environment_store: EnvironmentStore,
        store_updater: StoreUpdater,
        agents: Agents,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
        clock: Callable[[], float] = time.perf_counter,
    ) -> None:
        """Register the timer.

        Args:
            container: Gives the restart what it is made with
            supervisor: Runs the timer on its tick
            environment_store: Names the store
            store_updater: Runs the restart's sequence once it is made
            agents: Says which of the store's images are stale
            now: The time a refresh is owed since
            clock: Seconds on a clock that only moves forward, which the
                hour is read on
        """
        self._container = container
        self._store = environment_store
        self._updater = store_updater
        self._agents = agents
        self._now = now
        self._clock = clock
        self._due_at: float | None = None
        self._owed_since: datetime | None = None
        supervisor.register_timer(REFRESH_TIMER, self.run_timer, needs_controller=True)

    def run_timer(self, db: Session) -> None:
        """The tick: a read where the hour since the last one is over, one that
        raised too."""
        at = self._clock()
        if self._due_at is not None and at < self._due_at:
            return
        self._due_at = at + REFRESH_EVERY.total_seconds()
        self.run(db)

    def run(self, db: Session) -> None:
        """One read: the store's drift read, and its restart made when
        it is stale and the store at rest."""
        store = self._store.store_id(db)
        if store is None:
            return
        stale = self._agents.stale_images(store)
        if not stale:
            self._owed_since = None
            return
        drifted = ", ".join(stale)
        made = StoreUpdateService(
            db, self._store, self._container.session_uses()
        ).make_restart()
        if made is not None:
            self._owed_since = None
            self._updater.made(made)
            logger.info(
                "The store %s's images drifted (%s): made the store's update %s, "
                "a restart",
                store,
                drifted,
                made.id,
            )
            return
        now = self._now()
        if self._owed_since is None:
            self._owed_since = now
        logger.info(
            "The store %s's images drifted (%s): its restart waits for it at rest",
            store,
            drifted,
        )
        if now - self._owed_since > OWED_TOO_LONG:
            logger.warning(
                "The store %s's refresh is owed since %s: it has not been at rest "
                "at any read since",
                store,
                self._owed_since.isoformat(),
            )
