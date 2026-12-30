"""What an app's backend tells Core of what stands now with: it sends the whole list of a
source at its start, after every change and every few minutes.

So a list that got lost is made good by the next, and the app has nothing to keep of what
Core has. While Core is away the app goes on, and Core then gets the list as it is by that
time."""

import logging
import threading
import time
from collections.abc import Callable, Iterable
from typing import NamedTuple
from uuid import UUID

from pilot_core_client.core import Core
from pilot_core_client.errors import RefusedError, UnavailableError
from pilot_core_client.lists import (
    BadgeSchema,
    BadgesSchema,
    ConditionSchema,
    ConditionsSchema,
)

logger = logging.getLogger(__name__)

EVERY_SECONDS = 180.0
"""How long after a whole list the next one is sent, where nothing has changed."""

RETRY_SECONDS = 5.0
"""How long after a list that couldn't be read, or that Core didn't answer to, the next one
is."""

STOP_SECONDS = 5.0
"""How long `stop()` waits at most."""


class _Due(NamedTuple):
    """The list that is to be sent."""

    user_id: UUID | None
    """The one person whom it is about, None where it is about everybody."""


class ListSender[L]:
    """Sends the lists of one source, from `start()` until `stop()` on a thread of its own.
    An app makes one for each of its sources, by `badges_sender` or `conditions_sender`.

    It makes one call at a time, and reads each list behind the end of the call before it,
    so that no older one replaces a newer one. Neither `start()` nor `changed()` waits, and
    neither fails, whatever Core does. They may be called from any thread."""

    def __init__(
        self,
        source: str,
        read: Callable[[UUID | None], L],
        send: Callable[[L], None],
        *,
        every: float = EVERY_SECONDS,
        retry: float = RETRY_SECONDS,
    ) -> None:
        """
        Args:
            source: The source's name, for the log.
            read: Reads the list as it is now, of everybody or of the one person that it is
                asked for. Where it can't it raises, and nothing is sent then.
            send: Sends one to Core, as `Core.send_badges` does, whose errors it raises.
            every: How long after a whole list the next one is sent.
            retry: How long after a failure the whole list is.
        """
        self._source = source
        self._read = read
        self._send = send
        self._every = every
        self._retry = retry
        self._thread = threading.Thread(
            target=self._run, name=f"list-of-{source}", daemon=True
        )
        # What the log was last told of a list that isn't sent, None where one was.
        self._said: str | None = None

        self._condition = threading.Condition()
        # Of all below.
        self._everybody = True
        self._people: dict[UUID, None] = {}
        self._whole_due_at = 0.0
        self._stopping = False

    def start(self) -> None:
        self._thread.start()

    def stop(self, within: float = STOP_SECONDS) -> None:
        """Send no more. It is back once the call that is under way has ended, or after so
        many seconds. A change that wasn't sent is in the list that the app sends at its next
        start."""
        with self._condition:
            self._stopping = True
            self._condition.notify_all()
        if self._thread.is_alive():
            self._thread.join(within)

    def changed(self, user_id: UUID | None = None) -> None:
        """Have the list sent anew, or where the change is of one person alone the list of
        that person. The app calls it once the change is saved."""
        with self._condition:
            if user_id is None:
                self._everybody = True
            else:
                self._people[user_id] = None
            self._condition.notify_all()

    def _run(self) -> None:
        while (due := self._next()) is not None:
            if self._is_done(due.user_id):
                continue
            # The whole one has that person's too.
            self.changed()
            with self._condition:
                self._condition.wait_for(lambda: self._stopping, self._retry)

    def _next(self) -> _Due | None:
        """The next list, once it is time for one, and None once there is to be no more."""
        with self._condition:
            self._condition.wait_for(
                lambda: self._stopping or self._everybody or self._people,
                self._whole_due_at - time.perf_counter(),
            )
            now = time.perf_counter()
            if self._stopping:
                return None
            if self._people and not self._everybody and now < self._whole_due_at:
                user_id = next(iter(self._people))
                del self._people[user_id]
                return _Due(user_id)
            self._everybody = False
            self._people.clear()
            self._whole_due_at = now + self._every
            return _Due(None)

    def _is_done(self, user_id: UUID | None) -> bool:
        """Read the list and send it. One that Core refuses is done with too, since it would
        be refused again."""
        try:
            listed = self._read(user_id)
        except Exception as error:
            self._say(f"the app can't read it: {error!r}", error)
            return False
        try:
            self._send(listed)
        except RefusedError as error:
            logger.warning("Core refuses the list of %s: %s", self._source, error)
            self._said = None
            return True
        except UnavailableError as error:
            self._say(str(error))
            return False
        except Exception as error:
            self._say(f"the app can't send it: {error!r}", error)
            return False
        if self._said is not None:
            logger.info("The list of %s is sent again", self._source)
        self._said = None
        return True

    def _say(self, why: str, error: Exception | None = None) -> None:
        """Tell the log why the list isn't sent: once that Core is away, whatever becomes of
        the tries meanwhile, and once each thing that is the app's own."""
        said = "Core is away" if error is None else why
        if said != self._said:
            logger.warning(
                "The list of %s isn't sent: %s", self._source, why, exc_info=error
            )
        self._said = said


def badges_sender(
    core: Core,
    app: str,
    source: str,
    read: Callable[[UUID | None], Iterable[BadgeSchema]],
    *,
    token: Callable[[], str] | None = None,
    every: float = EVERY_SECONDS,
    retry: float = RETRY_SECONDS,
) -> ListSender[BadgesSchema]:
    """What sends the badges of a source. `read` gives all that the source has now, or all
    that it has for the one person it is asked for. `app` is the app's name in Core's list,
    with which the source's begins, and `token` gives the app's own token, `KeptToken.token`
    for an app, None where nobody signs in."""
    return ListSender(
        source,
        lambda user_id: BadgesSchema(
            source=source, user_id=user_id, badges=list(read(user_id))
        ),
        lambda listed: core.send_badges(app, listed, token and token()),
        every=every,
        retry=retry,
    )


def conditions_sender(
    core: Core,
    app: str,
    source: str,
    read: Callable[[], Iterable[ConditionSchema]],
    *,
    token: Callable[[], str] | None = None,
    every: float = EVERY_SECONDS,
    retry: float = RETRY_SECONDS,
) -> ListSender[ConditionsSchema]:
    """What sends the conditions of a source, as `badges_sender` does the badges. They are
    for everyone, so there is no list of one person's."""
    return ListSender(
        source,
        lambda _: ConditionsSchema(source=source, conditions=list(read())),
        lambda listed: core.send_conditions(app, listed, token and token()),
        every=every,
        retry=retry,
    )
