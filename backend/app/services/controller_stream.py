"""The controller's two SSE streams, a session's response stream on
`format=raw` and the fleet `/stream`: their frames, and `ControllerStream`,
which yields them (`ControllerClient`)."""

from __future__ import annotations

import json
import threading
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from types import TracebackType
from typing import Annotated, Any

import requests
from pydantic import Field, RootModel
from urllib3.exceptions import HTTPError

from app.core_exceptions import ExternalServiceException
from app.services.controller_shapes import (
    ControllerUsageReading,
    HeadlessStatus,
    ReportedEnvironment,
    ReportedSession,
    SessionView,
    _ControllerModel,
    _Environment,
    _parse,
)

_READ_CHUNK_BYTES = 65536


@dataclass(frozen=True)
class RawFrame:
    """One line of the session's raw file, as `claude` printed it."""

    offset: int
    """The raw file's byte offset after the line: the `offset` that resumes after it."""
    line: str


@dataclass(frozen=True)
class ResultFrame:
    """The worker's terminal frame of a turn. It carries no offset."""

    turn: int
    result: str | None
    is_error: bool
    interrupted: bool
    payload: dict[str, Any]
    """The frame's data, as the worker sent it."""


@dataclass(frozen=True)
class IncompleteFrame:
    """A bounded stream's end before the turn's result."""

    status: HeadlessStatus


ResponseFrame = RawFrame | ResultFrame | IncompleteFrame


@dataclass(frozen=True)
class StateFrame:
    environment: ReportedEnvironment
    """A ControllerEnvironment, unless its status is one Pilot does not know."""


@dataclass(frozen=True)
class GoneFrame:
    env_id: str


@dataclass(frozen=True)
class SessionsFrame:
    """An environment's whole session set."""

    env_id: str
    sessions: tuple[ReportedSession, ...]
    """Each a SessionView, unless its state or mode is one Pilot does not know."""


@dataclass(frozen=True)
class UsageFrame:
    """The subscription's usage reading, whole: the seed on connect, then each
    change of anything but its `takenAt`."""

    reading: ControllerUsageReading


FleetFrame = StateFrame | GoneFrame | SessionsFrame | UsageFrame


@dataclass(frozen=True)
class _Event:
    name: str
    data: str
    id: str | None


class _ResultData(_ControllerModel):
    turn: int
    result: str | None = None
    is_error: bool = False
    interrupted: bool = False


class _GoneData(_ControllerModel):
    env_id: str


class _SessionsData(_ControllerModel):
    env_id: str
    sessions: list[
        Annotated[SessionView | ReportedSession, Field(union_mode="left_to_right")]
    ]


class _StateData(RootModel[_Environment]):
    pass


def _events(chunks: Iterator[bytes]) -> Iterator[_Event]:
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
                    yield _Event(name, "\n".join(data), event_id)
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
        decode: Callable[[_Event], FrameT | None],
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


def _response_frame(event: _Event, operation: str) -> ResponseFrame:
    if event.name == "raw":
        if event.id is None:
            raise ExternalServiceException(operation, "a raw frame came without its id")
        return RawFrame(int(event.id), event.data)
    if event.name == "result":
        result = _parse(_ResultData, event.data, operation)
        return ResultFrame(
            result.turn,
            result.result,
            result.is_error,
            result.interrupted,
            json.loads(event.data),
        )
    if event.name == "incomplete":
        status: HeadlessStatus = json.loads(event.data)
        return IncompleteFrame(status)
    raise ExternalServiceException(
        operation, f"the stream sent a {event.name!r} frame, not one of format=raw's"
    )


def _fleet_frame(event: _Event, operation: str) -> FleetFrame | None:
    if event.name == "state":
        return StateFrame(_parse(_StateData, event.data, operation).root)
    if event.name == "gone":
        return GoneFrame(_parse(_GoneData, event.data, operation).env_id)
    if event.name == "sessions":
        sessions = _parse(_SessionsData, event.data, operation)
        return SessionsFrame(sessions.env_id, tuple(sessions.sessions))
    if event.name == "usage":
        return UsageFrame(_parse(ControllerUsageReading, event.data, operation))
    # An `enrollment` frame carries the one secret of an enrolling machine's
    # handoff: it is skipped unread, never logged.
    return None
