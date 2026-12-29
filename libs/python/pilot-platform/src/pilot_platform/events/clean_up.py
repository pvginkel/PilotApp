"""The clean-up of an app's own events. No event has an age at which it goes: the old ones
go once every app has been without trouble for an hour, since each app has then handled
what it was to handle, however long it was away before.
"""

import logging
import threading
from collections.abc import Callable, Collection
from datetime import datetime, timedelta
from typing import NamedTuple

from sqlalchemy import Engine

from pilot_platform.events.saved import Events

logger = logging.getLogger(__name__)

WITHOUT_TROUBLE = timedelta(minutes=60)
"""For how long every app has to have been so. An app works off any backlog within it."""

EVERY_SECONDS = 300.0
"""How long after one clean-up the next one is, whatever came of the first."""


class Told(NamedTuple):
    """What an app last told of itself."""

    at: datetime
    """When it did, by the clock of whoever was told."""
    without_trouble: timedelta
    """For how long it had been without trouble then."""


def cutoff(apps: Collection[Told | None]) -> datetime | None:
    """The moment before which the events go, by what each app last told, with None for
    one that never did. None where no event goes."""
    told = [each for each in apps if each is not None]
    if not told or len(told) < len(apps):
        return None
    moment = min(each.at for each in told) - WITHOUT_TROUBLE
    if all(each.at - each.without_trouble <= moment for each in told):
        return moment
    return None


class CleanUp:
    """Cleans up an app's events now and then. The app makes this once and calls `run()`
    on a thread of its own, and `close()` as it stops."""

    def __init__(
        self,
        engine: Engine,
        events: Events,
        how_the_apps_are: Callable[[], Collection[Told | None]],
        *,
        every: float = EVERY_SECONDS,
    ) -> None:
        """`how_the_apps_are` gives what each app last told, every app that there is among
        them: None for one that never told anything. Where nobody can say, it raises."""
        self._engine = engine
        self._events = events
        self._how_the_apps_are = how_the_apps_are
        self._every = every
        self._closed = threading.Event()

    def run(self) -> None:
        """Clean up until `close()`. A clean-up that fails is tried again as the next."""
        while not self._closed.is_set():
            try:
                self.clean_up()
            except Exception:
                logger.exception("Cannot clean up the events, and tries again later")
            self._closed.wait(self._every)

    def close(self) -> None:
        """End `run()`, from any thread: at once, or behind the clean-up that it is at."""
        self._closed.set()

    def clean_up(self) -> None:
        """Delete the events that may go now."""
        moment = cutoff(self._how_the_apps_are())
        if moment is None:
            return
        with self._engine.begin() as connection:
            deleted = self._events.delete_before(connection, moment)
        if deleted:
            logger.info("Deleted %d events from before %s", deleted, moment)
