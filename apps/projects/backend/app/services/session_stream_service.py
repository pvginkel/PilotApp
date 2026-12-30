"""The hub: a Session's live frames, on the browsers' SSE connections (design 2
§11.1, §11.3; F40.3's stream) and on the Session's channel at Core.

A browser's view of a Session subscribes its one connection to the Session's
channel; its history it reads by REST. On Core's channel the frames go whether
anybody looks or not. So where there is a Core a Session has its hub from its
first frame on this process to its end, and one that a Resume brings up again
gets a new one. Without a Core it has one while a view of it is open here.

The hub holds the views per connection, a queue of what is to go out, and a
cursor, the last `seq` that did. A record comes from its writer, as
`session_writes.py` has it, and takes its place in the queue just before its
transaction commits. That also says where a new hub begins: at the first record
that this process writes, with none of those before it. Whatever comes behind
it in the queue waits for the commit, so that no text passes a record that was
written before it. A record is read back only where its writer didn't have it
whole, or where one before it is missing here, as one that another process
wrote.

A record that is larger than Core takes an event goes on its channel by its
number alone, the frame `too_large`, and a page reads it.

A turn's text goes out as one `partial` frame per `PARTIAL_WINDOW_SECONDS` at
most (F40.4): a text delta that comes inside the window its Session's last text
frame opened is held, the deltas after it joined to it, and the window's end
pushes them as one delta. What is held goes out before any record, before the
next block's start and before `end`.

Only the process that holds a connection delivers to it (§11.1): a subscribe
for a connection this process does not hold is refused, and the browser
retries.
"""

import logging
import threading
import time
import uuid
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass
from functools import partial
from typing import TYPE_CHECKING, Any, Protocol

from prometheus_client import Gauge
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.exceptions import AuthorizationException, StreamNotConnectedException
from app.models import Session as AgentSession
from app.models import SessionRecord
from app.services.core_service import CoreService
from app.services.page_events import PageEvents
from app.services.session_record_service import (
    STREAM_ENDED_STATES,
    last_record,
    read_records,
    to_record_schema,
)
from app.services.session_writes import SessionWrites, hand_over
from app.services.sse_connection_manager import SSEConnectionManager, Target

if TYPE_CHECKING:
    from app.services.container import ServiceContainer

logger = logging.getLogger(__name__)

EVENT_NAME = "session"
"""The SSE event every frame of a session stream travels as."""

PARTIAL_WINDOW_SECONDS = 0.2
"""The least time between two text frames of one Session's stream, unless a record,
the next block's start or the stream's end flushes the held text sooner."""

_PAGE = 200


class Timer(Protocol):
    """A timer started, which `cancel()` keeps from running."""

    def cancel(self) -> None: ...


type StartTimer = Callable[[float, Callable[[], None]], Timer]
"""Runs the callback once, after that many seconds, on a thread of its own."""


def _start_timer(seconds: float, run: Callable[[], None]) -> Timer:
    timer = threading.Timer(seconds, run)
    timer.daemon = True
    timer.start()
    return timer


STREAM_VIEWS = Gauge(
    "pilot_stream_views",
    "Open views of session streams on this process's SSE connections",
)


def session_channel(session_id: uuid.UUID) -> str:
    """The SSE channel a Session's live frames go out on."""
    return f"session:{session_id}"


def core_channel(session_id: uuid.UUID) -> str:
    """The channel of Core's that they go out on."""
    return f"projects/session-{session_id}"


def _not_connected(request_id: str) -> StreamNotConnectedException:
    return StreamNotConnectedException(
        f"subscribe SSE connection {request_id} to a session stream"
    )


@dataclass
class _Held:
    """The text deltas of a window, joined into one line, and the timer that
    ends the window."""

    line: dict[str, Any]
    timer: Timer


class _ReadOn:
    """A place in the queue at which the records after the cursor are read, and
    whether the Session's stream has ended."""


class _Hub:
    """One Session's views, queue, cursor and held text. The views, the queue
    and whether it runs change under the service's lock, which also gives the
    cursor its first value; what is in the queue goes out, and the held text
    changes, under the hub's own."""

    def __init__(self, session_id: uuid.UUID) -> None:
        self.session_id = session_id
        self.views: dict[str, set[str]] = {}
        self.queue: deque[SessionWrites | dict[str, Any] | _ReadOn] = deque()
        # Whether anything of the Session has come since its last end, or yet
        self.runs = False
        self.lock = threading.Lock()
        # None until a record is about to come, or the Session's last is read
        self.cursor: int | None = None
        # Whether the views have had the `end`, which they get once
        self.end_pushed = False
        self.held: _Held | None = None
        # The clock's time at the last text frame; None before the first
        self.text_at: float | None = None
        # Counts the windows held, so that a timer cancelled too late finds
        # another window's text and leaves it.
        self.window = 0


class SessionStreamService:
    """The hubs of this process, and the views browsers subscribe."""

    def __init__(
        self,
        container: "ServiceContainer",
        sse_connection_manager: SSEConnectionManager,
        page_events: PageEvents,
        core_service: CoreService,
    ) -> None:
        """Drop a connection's views when it goes, or is replaced.

        Args:
            container: Gives each read a database session of its own
            sse_connection_manager: The browsers' connections
            page_events: Sends each frame
            core_service: Says whether there is a Core, for which each Session
                has a hub
        """
        self._container = container
        self._manager = sse_connection_manager
        self._events = page_events
        self._for_core = core_service.there_is_one
        # A window's clock and the timer that ends it; the tests put their own
        # in their place.
        self._clock: Callable[[], float] = time.perf_counter
        self._start_timer: StartTimer = _start_timer
        self._lock = threading.Lock()
        self._hubs: dict[uuid.UUID, _Hub] = {}
        # A replaced connection fires the connect observer alone (§11.1).
        sse_connection_manager.register_on_connect(self._drop_connection)
        sse_connection_manager.register_on_disconnect(self._drop_connection)

    def subscribe(
        self, session_id: uuid.UUID, request_id: str, view: str, subject: str | None
    ) -> None:
        """Add the view on the caller's connection, which then receives the
        Session's live frames until its last view of the Session goes.

        Args:
            subject: The caller's subject

        Raises:
            StreamNotConnectedException: This process holds no connection under
                `request_id`
            AuthorizationException: The connection is another user's (SSE-6)
        """
        self.check_connection(request_id, subject)
        with self._lock:
            hub = self._hubs.get(session_id)
            if hub is None:
                hub = self._hubs[session_id] = _Hub(session_id)
            if not hub.views:
                hub.end_pushed = False
            hub.views.setdefault(request_id, set()).add(view)
            # Under the lock that the observers take: a connection that goes
            # after this drops the view, one gone before it is refused here.
            subscribed = self._manager.subscribe(
                request_id, session_channel(session_id)
            )
            if not subscribed:
                self._discard(session_id, request_id, view)
            self._count_views()
        if not subscribed:
            raise _not_connected(request_id)
        with hub.lock:
            # On the request's session: a session of its own would wait on
            # the pool for a connection beside the one the request holds.
            self._prime(self._container.db_session(), hub)

    def unsubscribe(
        self, session_id: uuid.UUID, request_id: str, view: str, subject: str | None
    ) -> None:
        """Drop the view; once the connection holds no view of the Session, it
        leaves the Session's channel. Idempotent.

        Args:
            subject: The caller's subject

        Raises:
            AuthorizationException: The connection is another user's (SSE-6)
        """
        self.check_owner(request_id, subject)
        with self._lock:
            self._discard(session_id, request_id, view)
            hub = self._hubs.get(session_id)
            if hub is None or request_id not in hub.views:
                self._manager.unsubscribe(request_id, session_channel(session_id))
            self._count_views()

    def written(
        self,
        db: Session,
        session: AgentSession,
        record: SessionRecord,
        turn: int | None,
    ) -> None:
        """The record writer's call for each record it writes, under the lock of
        its Session's row: the record goes out once the transaction of `db` has
        committed, and `end` behind the transaction's last one where it leaves
        the Session `ended` or `failed`. Each transaction that ends a Session's
        stream writes a record of it, so that this is told of every end.

        Args:
            turn: The number of the record's Turn, where the writer has it
        """
        hand_over(db, self, session, record, turn)

    def announce(self, writes: SessionWrites) -> None:
        """The records of a transaction that is about to commit take their
        place in their Session's queue. A new hub begins with the first of
        them, and not at the Session's last one, which is theirs once they are
        there."""
        with self._lock:
            hub = self._hub_to_send(writes.session_id)
            if hub is None:
                return
            if hub.cursor is None:
                hub.cursor = writes.records[0].seq - 1
            hub.queue.append(writes)
            writes.queue_of = hub

    def deliver(self, writes: SessionWrites) -> None:
        """Send the records of a transaction that has committed, and what waits
        behind them. A hub that came since they were announced reads them."""
        hub = self._hub(writes.session_id)
        if hub is None:
            return
        if writes.queue_of is hub:
            self._send(hub)
        else:
            self.wake(writes.session_id)

    def withdraw(self, writes: SessionWrites) -> None:
        """Send what waits behind the records of a commit that failed. Did one
        of them get there after all, the next record finds it missing here."""
        hub = self._hub(writes.session_id)
        if hub is None or writes.queue_of is not hub:
            return
        with self._lock:
            hub.queue.remove(writes)
        self._send(hub)

    def wake(self, session_id: uuid.UUID) -> None:
        """Read the Session's records after the hub's cursor and send them, then
        `end` once its stream has ended: for what another process may have
        written. Nothing without a hub."""
        with self._lock:
            hub = self._hubs.get(session_id)
            if hub is None:
                return
            hub.queue.append(_ReadOn())
        self._send(hub)

    def forward_partial(self, session_id: uuid.UUID, line: dict[str, Any]) -> bool:
        """Send a `stream_event` line of the Session as a `partial`, after the
        records before it, with no read of the database. A block's start goes
        out as it is, and at once. A text delta goes out at once when the
        Session's last text frame is `PARTIAL_WINDOW_SECONDS` old or older; one
        that comes sooner is held to that window's end, and goes out joined
        with the deltas that came after it, as one delta.

        Returns:
            False when the Session has no hub, and the line went nowhere
        """
        with self._lock:
            hub = self._hub_to_send(session_id)
            if hub is None:
                return False
            hub.queue.append(line)
        self._send(hub)
        return True

    def _hub(self, session_id: uuid.UUID) -> _Hub | None:
        with self._lock:
            return self._hubs.get(session_id)

    def _hub_to_send(self, session_id: uuid.UUID) -> _Hub | None:
        """The hub that something of the Session is to go out by: with a Core
        a new one where there is none."""
        # Under the lock
        hub = self._hubs.get(session_id)
        if hub is None and self._for_core:
            hub = self._hubs[session_id] = _Hub(session_id)
        if hub is not None:
            hub.runs = True
        return hub

    def _forget_done(self, hub: _Hub) -> None:
        """Let go of the hub where nobody has a view of it and, with a Core,
        its Session is at its end, or nothing of it came."""
        # Under the lock
        if (
            not hub.views
            and not (self._for_core and hub.runs)
            and self._hubs.get(hub.session_id) is hub
        ):
            del self._hubs[hub.session_id]

    def _send(self, hub: _Hub) -> None:
        """Send what is in the queue, up to the records of a commit that is
        still under way, whose own thread sends the rest."""
        with hub.lock:
            while (first := self._first(hub)) is not None:
                match first:
                    case SessionWrites():
                        self._send_written(hub, first)
                    case _ReadOn():
                        self._read_on(hub)
                    case line:
                        self._partial(hub, line)

    def _first(self, hub: _Hub) -> SessionWrites | dict[str, Any] | _ReadOn | None:
        with self._lock:
            if not hub.queue:
                return None
            first = hub.queue[0]
            if isinstance(first, SessionWrites) and not first.committed:
                return None
            return hub.queue.popleft()

    def _send_written(self, hub: _Hub, writes: SessionWrites) -> None:
        # Under the hub's lock
        for written in writes.records:
            # Set as they were announced
            assert hub.cursor is not None
            if written.seq <= hub.cursor:
                continue
            if written.is_whole and written.seq == hub.cursor + 1:
                self._record(hub, written.seq, written.frame())
                continue
            with self._open_session() as db:
                self._read_back(db, hub, before=written.seq + 1)
        if writes.ends:
            self._end(hub)

    def _read_on(self, hub: _Hub) -> None:
        # Under the hub's lock
        with self._lock:
            # They come with their own, behind the text that is before them.
            following = next(
                (each for each in hub.queue if isinstance(each, SessionWrites)), None
            )
        with self._open_session() as db:
            # The state is read before the records, so `end` follows every
            # record committed before the stream ended.
            state = db.scalar(
                select(AgentSession.state_code).where(AgentSession.id == hub.session_id)
            )
            self._prime(db, hub)
            self._read_back(
                db, hub, before=None if following is None else following.records[0].seq
            )
        if state in STREAM_ENDED_STATES and following is None:
            self._end(hub)

    def _read_back(self, db: Session, hub: _Hub, before: int | None) -> None:
        """Send the records after the cursor, up to the one before the `seq`
        `before`."""
        # Under the hub's lock
        while True:
            assert hub.cursor is not None
            page = read_records(
                db, hub.session_id, after=hub.cursor, before=before, limit=_PAGE
            )
            for stored in page:
                data = to_record_schema(stored).model_dump(mode="json")
                self._record(hub, stored.record.seq, data)
            if len(page) < _PAGE:
                return

    def _record(self, hub: _Hub, seq: int, data: dict[str, Any]) -> None:
        # Under the hub's lock
        self._flush(hub)
        if not self._push(hub, "record", data):
            self._push(hub, "too_large", {"seq": seq}, to_views=False)
        hub.cursor = seq

    def _end(self, hub: _Hub) -> None:
        """The Session's `end`: on its channel where anything of it came since
        the last one, and to the views once."""
        # Under the hub's lock
        to_views, to_core = not hub.end_pushed, hub.runs
        if to_views or to_core:
            self._flush(hub)
            self._push(hub, "end", None, to_views=to_views, to_core=to_core)
        hub.end_pushed = True
        with self._lock:
            hub.runs = any(not isinstance(each, _ReadOn) for each in hub.queue)
            self._forget_done(hub)

    def _partial(self, hub: _Hub, line: dict[str, Any]) -> None:
        # Under the hub's lock
        if not _is_text(line):
            self._flush(hub)
            self._push(hub, "partial", line)
            return
        if hub.held is not None:
            hub.held.line = _joined(hub.held.line, line)
            return
        now = self._clock()
        left = (
            0.0 if hub.text_at is None else hub.text_at + PARTIAL_WINDOW_SECONDS - now
        )
        if left <= 0:
            self._push(hub, "partial", line)
            hub.text_at = now
            return
        hub.window += 1
        ended = partial(self._window_ended, hub, hub.window)
        hub.held = _Held(line, self._start_timer(left, ended))

    def _window_ended(self, hub: _Hub, window: int) -> None:
        """The timer's run: push the window's text, unless it went out
        already or the hub is gone, its last view with it."""
        if self._hub(hub.session_id) is not hub:
            return
        with hub.lock:
            if hub.window == window:
                self._flush(hub)

    def _flush(self, hub: _Hub) -> None:
        # Under the hub's lock
        if hub.held is None:
            return
        hub.held.timer.cancel()
        self._push(hub, "partial", hub.held.line)
        hub.text_at = self._clock()
        hub.held = None

    def _prime(self, db: Session, hub: _Hub) -> None:
        """Give a hub without a cursor the Session's last record for one: what
        came before it, a view reads by REST. A record that is announced
        meanwhile says it better."""
        if hub.cursor is None:
            last = last_record(db, hub.session_id)
            with self._lock:
                if hub.cursor is None:
                    hub.cursor = 0 if last is None else last.record.seq

    def _push(
        self,
        hub: _Hub,
        frame: str,
        data: dict[str, Any] | None,
        *,
        to_views: bool = True,
        to_core: bool = True,
    ) -> bool:
        """Send a frame to the views and on Core's channel. The answer is False
        where Core takes none as large."""
        payload: dict[str, Any] = {"session": str(hub.session_id), "frame": frame}
        if data is not None:
            payload["data"] = data
        return self._events.send(
            [Target.channel(session_channel(hub.session_id))]
            if to_views and hub.views
            else [],
            payload,
            EVENT_NAME,
            "session",
            channel=core_channel(hub.session_id) if to_core else None,
        )

    def _open_session(self) -> Session:
        # Not `scoped_session`, which is not for use inside a request: a read
        # runs inside `run_after_commit_callbacks()`, which a request's teardown
        # runs before it resets the request's session.
        session: Session = self._container.session_maker()()
        return session

    def check_connection(self, request_id: str, subject: str | None) -> None:
        """Refuse the connection under `request_id` where this process does
        not hold it, or it is not the caller's, signed in as `subject`.

        Raises:
            StreamNotConnectedException: This process holds no connection under
                `request_id`
            AuthorizationException: The connection is another user's (SSE-6)
        """
        info = self._manager.get_connection_info(request_id)
        if info is None:
            raise _not_connected(request_id)
        self._check_owner(request_id, info.subject, info.local_admin, subject)

    def check_owner(self, request_id: str, subject: str | None) -> None:
        """Refuse the connection under `request_id` where it is not the
        caller's, signed in as `subject`; one this process does not hold
        passes, as a view's close of a connection gone does.

        Raises:
            AuthorizationException: The connection is another user's (SSE-6)
        """
        info = self._manager.get_connection_info(request_id)
        if info is not None:
            self._check_owner(request_id, info.subject, info.local_admin, subject)

    @staticmethod
    def _check_owner(
        request_id: str,
        connection_subject: str | None,
        local_admin: bool,
        subject: str | None,
    ) -> None:
        if not (local_admin or (subject is not None and connection_subject == subject)):
            raise AuthorizationException(
                f"SSE connection {request_id} is not the caller's"
            )

    def _drop_connection(self, request_id: str) -> None:
        with self._lock:
            for session_id in list(self._hubs):
                hub = self._hubs[session_id]
                hub.views.pop(request_id, None)
                self._forget_done(hub)
            self._count_views()

    def _discard(self, session_id: uuid.UUID, request_id: str, view: str) -> None:
        # Under the lock
        hub = self._hubs.get(session_id)
        if hub is None:
            return
        views = hub.views.get(request_id)
        if views is not None:
            views.discard(view)
            if not views:
                del hub.views[request_id]
        self._forget_done(hub)

    def _count_views(self) -> None:
        # Under the lock
        STREAM_VIEWS.set(
            sum(
                len(views)
                for hub in self._hubs.values()
                for views in hub.views.values()
            )
        )


def _is_text(line: dict[str, Any]) -> bool:
    """Whether a forwarded `stream_event` line is a text delta; the other
    kind the relay forwards is a block's start."""
    kind: str = line["event"]["type"]
    return kind == "content_block_delta"


def _joined(held: dict[str, Any], line: dict[str, Any]) -> dict[str, Any]:
    """The held text delta with the next one's text after its own."""
    event = held["event"]
    delta = event["delta"]
    text = delta["text"] + line["event"]["delta"]["text"]
    return {**held, "event": {**event, "delta": {**delta, "text": text}}}
