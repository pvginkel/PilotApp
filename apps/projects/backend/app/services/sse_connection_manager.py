"""The clients' SSE connections, and event delivery to them, in-process.

Each client holds one stream, ``GET /api/projects/sse/stream`` (``app/api/sse.py``),
on a request thread of its own. The route registers the stream here as an
``SSEConnection`` and writes out what arrives on the connection's queue;
``send_event`` formats an event once and queues it, without blocking, on
every connection of the subject it is for. There is no broadcast.

Key responsibilities:
- The registry: one connection per request_id, a new one replacing the old
- Identity: the subject a connection is bound to, and the local admin
- Delivery: a bounded queue per connection; a full one (a client that has
  stalled) closes that connection, and the client reconnects
- On ``PREPARE_SHUTDOWN``, every connection closed, so every stream ends

Thread safety: the registry changes under one lock; frames are queued outside
it.
"""

import json
import logging
import threading
from queue import Full, Queue
from typing import Any

from prometheus_client import Counter, Gauge

from app.utils.lifecycle_coordinator import LifecycleCoordinatorProtocol, LifecycleEvent

# SSE metrics
SSE_CONNECTIONS_TOTAL = Counter(
    "sse_connections_total",
    "Total SSE connection lifecycle events",
    ["action"],
)
SSE_EVENTS_SENT_TOTAL = Counter(
    "sse_events_sent_total",
    "Total SSE events queued for a connection, or dropped on a full queue",
    ["service", "status"],
)
SSE_ACTIVE_CONNECTIONS = Gauge(
    "sse_active_connections",
    "Current number of active SSE connections",
)
SSE_IDENTITY_BINDING_TOTAL = Counter(
    "sse_identity_binding_total",
    "Total SSE identity binding attempts",
    ["status"],
)

# The frames a connection's queue holds before it counts as stalled
DEFAULT_QUEUE_MAX_FRAMES = 1000

logger = logging.getLogger(__name__)


def format_event_frame(event_name: str, event_data: dict[str, Any]) -> str:
    """Format a domain event as the client receives it.

    An unnamed message whose data is the envelope
    ``{"type": <event name>, "payload": <data>}``. No ``id:``, no ``retry:``.
    """
    return (
        f'data: {{"type":{json.dumps(event_name)},'
        f'"payload":{json.dumps(event_data)}}}\n\n'
    )


class SSEConnection:
    """One client's stream: its identity and its queue of frames.

    The stream route reads the queue (``next_frame``). Build one with
    ``SSEConnectionManager.on_connect``.
    """

    def __init__(
        self,
        request_id: str,
        subject: str | None,
        *,
        local_admin: bool,
        max_frames: int,
    ) -> None:
        self.request_id = request_id
        self.subject = subject
        self.local_admin = local_admin
        # Formatted frames; None wakes a reader blocked on an empty queue
        # when the connection closes
        self._frames: Queue[str | None] = Queue(maxsize=max_frames)
        self._closed = threading.Event()

    @property
    def closed(self) -> bool:
        """Whether the connection has closed: its stream ends."""
        return self._closed.is_set()

    def offer(self, frame: str) -> bool:
        """Queue a frame for the stream without blocking.

        Returns:
            False when the queue is full
        """
        try:
            self._frames.put_nowait(frame)
        except Full:
            return False
        return True

    def close(self) -> None:
        """End the stream: ``next_frame`` answers None from now on. Idempotent."""
        self._closed.set()
        try:
            self._frames.put_nowait(None)
        except Full:
            # The reader is not blocked: it takes a frame, then sees the flag
            pass

    def next_frame(self, timeout: float) -> str | None:
        """Wait for the next frame to write to the stream.

        Frames still queued when the connection closes are dropped.

        Args:
            timeout: How long to wait, in seconds

        Returns:
            The frame, or None once the connection has closed

        Raises:
            queue.Empty: Nothing arrived within ``timeout``
        """
        if self._closed.is_set():
            return None
        frame = self._frames.get(timeout=timeout)
        if frame is None or self._closed.is_set():
            return None
        return frame


class SSEConnectionManager:
    """The registry of SSE connections and the delivery of events to them."""

    def __init__(
        self,
        lifecycle_coordinator: LifecycleCoordinatorProtocol,
        queue_max_frames: int = DEFAULT_QUEUE_MAX_FRAMES,
    ):
        """Initialize SSEConnectionManager.

        Args:
            lifecycle_coordinator: Notifies ``PREPARE_SHUTDOWN``, on which
                every connection closes
            queue_max_frames: The frames a connection's queue holds; a
                connection whose queue is full is closed
        """
        self.queue_max_frames = queue_max_frames

        # request_id -> the current connection
        self._connections: dict[str, SSEConnection] = {}
        # Set on PREPARE_SHUTDOWN: no new connection is accepted after it
        self._shutting_down = False

        # Thread safety
        self._lock = threading.RLock()

        lifecycle_coordinator.register_lifecycle_notification(self._on_lifecycle_event)

    def on_connect(
        self, request_id: str, subject: str | None, *, local_admin: bool = False
    ) -> SSEConnection:
        """Register a new connection, bound to its identity.

        A connection already registered under the request_id is replaced and
        closed, so its stream ends.

        After ``PREPARE_SHUTDOWN`` the connection comes back closed and
        unregistered.

        Args:
            request_id: The client's request ID (from the stream's query)
            subject: The accepted caller's subject, or None for an unbound
                connection, which gets no event
            local_admin: The connection is the local admin's (sign-in
                off), which receives every subject's events. Only the stream
                route decides this; a subject string alone,
                ``local-user`` included, never makes a connection the local
                admin's.

        Returns:
            The connection, for the stream to read and to pass to
            ``on_disconnect`` when it ends
        """
        connection = SSEConnection(
            request_id,
            subject,
            local_admin=local_admin,
            max_frames=self.queue_max_frames,
        )

        with self._lock:
            if self._shutting_down:
                connection.close()
                logger.info(
                    "SSE connection refused: shutting down",
                    extra={"request_id": request_id},
                )
                return connection

            replaced = self._connections.get(request_id)
            self._connections[request_id] = connection
            if replaced is not None:
                SSE_CONNECTIONS_TOTAL.labels(action="disconnect").inc()
            SSE_CONNECTIONS_TOTAL.labels(action="connect").inc()
            SSE_ACTIVE_CONNECTIONS.set(len(self._connections))

        if subject is not None:
            SSE_IDENTITY_BINDING_TOTAL.labels(status="success").inc()

        # Close the replaced connection outside the lock: its stream ends,
        # and its own on_disconnect finds it is no longer current
        if replaced is not None:
            replaced.close()
            logger.debug(
                "Replaced SSE connection",
                extra={"request_id": request_id},
            )

        logger.info(
            "Registered SSE connection",
            extra={
                "request_id": request_id,
                "subject": subject,
                "local_admin": local_admin,
            },
        )

        return connection

    def on_disconnect(self, connection: SSEConnection) -> None:
        """Remove a connection whose stream has ended.

        Closes the connection, then removes it only if it is still the
        current one for its request_id: a connection that was replaced, or
        already removed, changes nothing. Idempotent.

        Args:
            connection: The connection ``on_connect`` returned
        """
        self._remove(connection)

    def _remove(self, connection: SSEConnection, reason: str | None = None) -> None:
        """Close a connection, and unregister it if it is the current one."""
        request_id = connection.request_id
        with self._lock:
            removed = self._connections.get(request_id) is connection
            if removed:
                del self._connections[request_id]
                SSE_CONNECTIONS_TOTAL.labels(action="disconnect").inc()
                SSE_ACTIVE_CONNECTIONS.set(len(self._connections))

        connection.close()

        if not removed:
            logger.debug(
                "SSE connection already gone or replaced",
                extra={"request_id": request_id},
            )
            return

        if reason is None:
            logger.info("Unregistered SSE connection", extra={"request_id": request_id})
        else:
            logger.warning(
                f"Closed SSE connection: {reason}", extra={"request_id": request_id}
            )

    def _on_lifecycle_event(self, event: LifecycleEvent) -> None:
        """Close every connection on PREPARE_SHUTDOWN, so every stream ends.

        Each stream's own end unregisters its connection; the clients
        reconnect, to the next process.
        """
        if event != LifecycleEvent.PREPARE_SHUTDOWN:
            return
        with self._lock:
            self._shutting_down = True
            connections = list(self._connections.values())
        for connection in connections:
            connection.close()
        logger.info(
            "Closed every SSE connection for shutdown",
            extra={"connection_count": len(connections)},
        )

    def send_event(
        self,
        subject: str,
        event_data: dict[str, Any],
        event_name: str,
        service_type: str,
    ) -> bool:
        """Queue an event on the connections of a subject.

        Those are the ones bound to it, and the local admin's too: the local
        admin (sign-in off, subject ``local-user``) sees every subject's events.

        Never blocks: a connection whose queue is full is closed (its
        client has stalled; it reconnects) and does not count as reached.

        Args:
            subject: Whose connections the event is for
            event_data: Event payload (will be JSON-serialized)
            event_name: SSE event name
            service_type: Service type for metrics

        Returns:
            True if at least one connection took the event, False otherwise
        """
        with self._lock:
            recipients = [
                connection
                for connection in self._connections.values()
                if connection.local_admin or connection.subject == subject
            ]

        if not recipients:
            logger.debug(
                "Event not sent: the subject has no connection",
                extra={"event_name": event_name, "subject": subject},
            )
            return False

        frame = format_event_frame(event_name, event_data)

        success_count = 0
        stalled: list[SSEConnection] = []
        for connection in recipients:
            if connection.closed:
                # Closed since the recipients were read; its stream is ending
                continue
            if connection.offer(frame):
                success_count += 1
                SSE_EVENTS_SENT_TOTAL.labels(
                    service=service_type, status="success"
                ).inc()
            else:
                SSE_EVENTS_SENT_TOTAL.labels(
                    service=service_type, status="dropped"
                ).inc()
                stalled.append(connection)

        for connection in stalled:
            self._remove(
                connection,
                reason=f"its queue is full ({self.queue_max_frames} frames)",
            )

        logger.debug(
            "Queued event for the subject",
            extra={
                "event_name": event_name,
                "subject": subject,
                "success_count": success_count,
                "total_count": len(recipients),
            },
        )
        return success_count > 0
