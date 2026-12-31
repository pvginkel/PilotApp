"""What the KubeCoder controller answers of a session, and what it is asked for
one, as Pilot reads and writes it, with the frames of a turn's response stream
(`ControllerSessions`)."""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any, Literal

from app.core_exceptions import ExternalServiceException
from app.services.controller_stream import StreamEvent
from app.services.controller_transport import ControllerModel, parse_answer

HeadlessStatus = Literal["starting", "idle", "busy", "interrupting", "ended", "error"]


class SessionSnapshot(ControllerModel):
    """A session's status snapshot; the headless fields are null on an interactive one."""

    name: str
    title: str
    """The worker's display title: the session's transcript's, in Claude
    Code's own order, else its name; never empty."""
    mode: Literal["interactive", "headless"]
    status: HeadlessStatus | None = None
    turn: int | None = None
    session_id: str | None = None


class SessionLog(ControllerModel):
    lines: list[str]


class HeadlessCreateRequest(ControllerModel):
    """The headless create's body; a field left None is not sent."""

    cwd: str | None = None
    resume: str | None = None
    """A Claude conversation id: the Session's `conversation_id`."""
    agent: str | None = None
    model: str | None = None
    reasoning_effort: str | None = None
    env: list[str] | None = None
    mcp_config: list[str] | None = None
    strict_mcp_config: bool | None = None
    disable_slash_commands: bool | None = None
    enable_cross_session_messaging: bool | None = None
    sandbox: bool | None = None
    """Box every turn in a kernel-enforced write scope: `$HOME`, `/tmp`, the
    cwd and each of `sandbox_writable_dirs` writable, every other mount
    read-only. A turn whose box cannot be built fails at its spawn."""
    sandbox_read_only_cwd: bool | None = None
    """The cwd a read-only root of the box; True implies `sandbox`."""
    sandbox_writable_dirs: list[str] | None = None
    """Absolute paths of existing folders, writable roots of the box; a
    non-empty list implies `sandbox`."""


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


class _ResultData(ControllerModel):
    turn: int
    result: str | None = None
    is_error: bool = False
    interrupted: bool = False


def response_frame(event: StreamEvent, operation: str) -> ResponseFrame:
    if event.name == "raw":
        if event.id is None:
            raise ExternalServiceException(operation, "a raw frame came without its id")
        return RawFrame(int(event.id), event.data)
    if event.name == "result":
        result = parse_answer(_ResultData, event.data, operation)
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
