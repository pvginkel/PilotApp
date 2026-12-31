"""The dot of Chat, as Core is told it, which gives it to any page of Pilot: a badge at the
entry `chat` for each person for whom a chat is unread, by the rule of today's dot
(`StandaloneChatReadService.unread_since`).

**A reply gives its dot two seconds after its end.** A page that shows the chat as the reply
lands has it read by then, and such a reply never gives one. So no list has a younger reply in
it, whatever it is sent for, and a list that leaves one out is sent anew once that reply is old
enough.

A list goes to Core as the app starts to serve, whenever today's page is told that a chat moved,
and every few minutes. For a read mark's move it is the list of its person alone. The app never
waits for it: how it is sent, and sent again once Core is back, is the client package's
(`pilot_core_client.list_sender`).
"""

import threading
import uuid
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING

from pilot_core_client.list_sender import EVERY_SECONDS, RETRY_SECONDS
from pilot_core_client.lists import BadgeSchema

from app.database import scoped_session
from app.services.core_service import CoreService
from app.utils.lifecycle_coordinator import LifecycleCoordinatorProtocol, LifecycleEvent
from app.utils.timers import StartTimer, Timer, start_timer

if TYPE_CHECKING:
    from app.services.container import ServiceContainer

SOURCE = "projects/chats"
"""What the list is called at Core."""

ENTRY = "chat"
"""The word that the navigation has for Chat."""

TIME_TO_READ = timedelta(seconds=2)
"""How long after a reply's end its dot comes."""


def _utc_now() -> datetime:
    return datetime.now(UTC)


class CoreBadges:
    """Sends Core for whom Chat has its dot now, where there is a Core."""

    def __init__(
        self,
        container: "ServiceContainer",
        core_service: CoreService,
        lifecycle_coordinator: LifecycleCoordinatorProtocol,
        every: float = EVERY_SECONDS,
        retry: float = RETRY_SECONDS,
        clock: Callable[[], datetime] = _utc_now,
        start_timer: StartTimer = start_timer,
    ) -> None:
        """Have the list sent from STARTUP on, which no command of the CLI's fires.

        Args:
            container: Gives each read a database session of its own
            core_service: Core
            lifecycle_coordinator: Says when the app starts to serve, and when it ends
            every: Seconds from a list to the next one, where nothing has changed
            retry: Seconds from a list that couldn't be read, or that Core didn't answer
                to, to the next one
            clock: The time now, by the clock that stamps a turn's end
            start_timer: Has the list sent anew once a reply is old enough
        """
        self._core = core_service
        if not core_service.there_is_one:
            return
        self._container = container
        self._clock = clock
        self._start_timer = start_timer
        self._sender = core_service.badges_sender(
            SOURCE, self._held, every=every, retry=retry
        )
        self._lock = threading.Lock()
        # Under the lock: when the list is sent anew for a reply, and the timer for it.
        self._anew: tuple[datetime, Timer] | None = None
        lifecycle_coordinator.register_lifecycle_notification(self._on_lifecycle_event)

    def changed(self, person_id: uuid.UUID | None = None) -> None:
        """Have the list sent, or where only one person's read mark moved the list of that
        person. It is called once the change is saved, and never waits."""
        if self._core.there_is_one:
            self._sender.changed(person_id)

    def _held(self, person_id: uuid.UUID | None) -> list[BadgeSchema]:
        # Before the read, so that a reply which ends meanwhile is too young.
        now = self._clock()
        with scoped_session(self._container):
            unread = self._container.standalone_chat_read_service().unread_since(
                person_id
            )
        begins = {person: ended + TIME_TO_READ for person, ended in unread.items()}
        later = [at for at in begins.values() if at > now]
        if later:
            self._send_anew(min(later))
        return [
            BadgeSchema(user_id=person, entry=ENTRY)
            for person, at in begins.items()
            if at <= now
        ]

    def _send_anew(self, at: datetime) -> None:
        """Have everybody's list sent at that time. The first of several such times is
        enough, since the list that is read then finds the next."""
        with self._lock:
            if self._anew is not None:
                sooner, timer = self._anew
                if sooner <= at:
                    return
                timer.cancel()
            # From now on, and not from before the read, which took a while: the timer would
            # come late by that much, and with it each reply that waits for the same one.
            wait = at - self._clock()
            timer = self._start_timer(wait.total_seconds(), self._is_old_enough)
            self._anew = (at, timer)

    def _is_old_enough(self) -> None:
        with self._lock:
            self._anew = None
        self._sender.changed()

    def _on_lifecycle_event(self, event: LifecycleEvent) -> None:
        match event:
            case LifecycleEvent.STARTUP:
                self._sender.start()
            case LifecycleEvent.SHUTDOWN:
                self._sender.stop()
                with self._lock:
                    if self._anew is not None:
                        self._anew[1].cancel()
