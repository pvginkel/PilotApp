"""The store's refresh: the upkeep sweep's rule for the store, the one
environment of Pilot's that never rests, restarted onto current images (design
6 decision 8; F172.1, F172.2; DB 648).

Every hour it reads the store's image drift, the store as it stands then
(`EnvironmentStore`), the setting's while the record names none. When an image
of its pod is `stale` and no update is unlifted and the store's work is not
under way, the server makes a Store Update of act `restart`
(`StoreUpdateService.make_restart`), which the store's update runs
(`StoreUpdater`); `unchecked` alone never restarts. A refresh owed for more
than a day, stale at every read since and never made, is logged at each read.
"""

import logging
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING

from sqlalchemy.orm import Session

from app.agents.controller_environments import ControllerEnvironments
from app.agents.environment_upkeep import EnvironmentUpkeep
from app.services.environment_store import EnvironmentStore
from app.services.store_update_service import StoreUpdateService
from app.services.store_updater import StoreUpdater

if TYPE_CHECKING:
    from app.services.container import ServiceContainer

logger = logging.getLogger(__name__)

REFRESH_RULE = "store-refresh"

REFRESH_EVERY = timedelta(hours=1)
"""How often the rule reads the store's image drift (F172.1)."""

OWED_TOO_LONG = timedelta(days=1)
"""How long a refresh is owed before each read logs it."""


class StoreRefresh:
    """Restarts the store when its images drift and it is at rest."""

    def __init__(
        self,
        container: "ServiceContainer",
        upkeep: EnvironmentUpkeep,
        environment_store: EnvironmentStore,
        store_updater: StoreUpdater,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        """Register the rule on the sweep, every hour.

        Args:
            container: Gives the rule the client
            upkeep: The sweep the rule runs in
            environment_store: Names the store
            store_updater: Runs the restart's sequence once it is made
            clock: The time a refresh is owed since
        """
        self._container = container
        self._store = environment_store
        self._updater = store_updater
        self._clock = clock
        self._owed_since: datetime | None = None
        upkeep.register_rule(REFRESH_RULE, self.run, every=REFRESH_EVERY)

    def run(self, db: Session) -> None:
        """The rule's round: the store's drift read, and its restart made when
        it is stale and the store at rest."""
        store = self._store.store_id(db)
        if store is None:
            return
        stale = self._client().image_drift(store).stale
        if not stale:
            self._owed_since = None
            return
        drifted = ", ".join(image.name for image in stale)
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
        now = self._clock()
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

    def _client(self) -> ControllerEnvironments:
        client: ControllerEnvironments = self._container.controller_environments()
        return client
