"""One of the KubeCoder controller's SSE streams, open: `ControllerStream`, which
yields the frames its opener decodes. Each half of the client opens one of its
own, Agents' the fleet's and the other a session's response stream."""

from __future__ import annotations

import threading
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from types import TracebackType

import requests
from urllib3.exceptions import HTTPError

from app.core_exceptions import ExternalServiceException

_READ_CHUNK_BYTES = 65536


@dataclass(frozen=True)
class StreamEvent:
    """One event of the stream, as it was sent."""

    name: str
    data: str
    id: str | None


def _events(chunks: Iterator[bytes]) -> Iterator[StreamEvent]:
    """The SSE events of a byte stream. A line ends at `\\n` alone: a raw line's
    data is `claude`'s line as printed, carriage returns included."""
    pending: list[bytes] = []
    name, data, event_id, seen_data = "message", list[str](), None, False
    for chunk in chunks:
        if b"\n" not in chunk:
            pending.append(chunk)
            continue
        lines = (b"".join(pending) + chunk).split(b"\n")
        pending = [lines.pop()]
        for raw in lines:
            line = raw.decode()
            if not line:
                if seen_data:
                    yield StreamEvent(name, "\n".join(data), event_id)
                name, data, event_id, seen_data = "message", [], None, False
            elif not line.startswith(":"):
                field, _, value = line.partition(":")
                value = value.removeprefix(" ")
                if field == "event":
                    name = value
                elif field == "data":
                    data.append(value)
                    seen_data = True
                elif field == "id":
                    event_id = value


class ControllerStream[FrameT]:
    """One of the controller's SSE streams, open: iterate it once for its frames.

    A stream that ends before its terminal frame, or is silent past the read
    timeout, raises ExternalServiceException. `close()` may come from any
    thread: it wakes a read blocked on the socket, and the iteration then ends
    without raising.
    """

    def __init__(
        self,
        response: requests.Response,
        operation: str,
        decode: Callable[[StreamEvent], FrameT | None],
        is_terminal: Callable[[FrameT], bool],
        end_cause: str,
    ) -> None:
        self._response = response
        self._operation = operation
        self._decode = decode
        self._is_terminal = is_terminal
        self._end_cause = end_cause
        self._lock = threading.Lock()
        self._closed = False
        self._released = False

    def __iter__(self) -> Iterator[FrameT]:
        try:
            for event in _events(self._chunks()):
                frame = self._decode(event)
                if frame is None:
                    continue
                yield frame
                if self._is_terminal(frame):
                    return
            if not self._closed:
                raise ExternalServiceException(self._operation, self._end_cause)
        finally:
            self._release()

    def close(self) -> None:
        """End the stream: a read blocked on it returns, and its iteration ends."""
        with self._lock:
            if self._closed:
                return
            self._closed = True
            if self._released:
                return
            try:
                self._response.raw.shutdown()
            except RuntimeError:
                # The body was read to its end, which released the connection:
                # no read is blocked on it.
                pass

    def __enter__(self) -> ControllerStream[FrameT]:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        self.close()
        self._release()

    def _chunks(self) -> Iterator[bytes]:
        try:
            while chunk := self._response.raw.read1(_READ_CHUNK_BYTES):
                yield chunk
        except (HTTPError, OSError) as error:
            if not self._closed:
                raise ExternalServiceException(
                    self._operation, f"the stream dropped: {error}"
                ) from error

    def _release(self) -> None:
        with self._lock:
            if self._released:
                return
            self._released = True
            self._response.close()
