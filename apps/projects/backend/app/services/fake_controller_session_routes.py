"""The fake controller's routes on headless sessions, their response stream,
the fleet stream and the usage reading (`FakeController`)."""

from __future__ import annotations

import json
import posixpath
import time
from collections.abc import Iterable, Iterator
from functools import partial
from typing import Any

from werkzeug.wrappers import Request, Response

from app.services.fake_controller_environment_routes import (
    _HOLD_SECONDS,
    EnvironmentRoutesLayer,
    _json,
)
from app.services.fake_controller_records import (
    FakeControllerProblem,
    FakeEnvironment,
    FakeSession,
    _compact,
    _Subscriber,
)

_CREATE_FIELDS = {
    "cwd",
    "resume",
    "agent",
    "model",
    "reasoningEffort",
    "env",
    "mcpConfig",
    "strictMcpConfig",
    "disableSlashCommands",
    "enableCrossSessionMessaging",
    "sandbox",
    "sandboxReadOnlyCwd",
    "sandboxWritableDirs",
}

_RESERVED_ENV_PREFIX = "KUBECODER_"
"""The environment's own variables: no create's `env` names one."""

_NO_SANDBOX_PROFILE = (
    "sandboxing is not enabled for this environment: its pod was composed "
    "without controllerConfig.sandboxAppArmorProfile; restart the environment "
    "once that key is set"
)
"""The worker's title of a boxed create on a pod without the sandbox profile."""

_KEEPALIVE = b": keepalive\n\n"


class SessionRoutesLayer(EnvironmentRoutesLayer):
    """Answers the controller's routes on headless sessions, and serves its two
    streams and the usage reading."""

    def _list_sessions(self, request: Request, env_id: str) -> Response:
        with self._changed:
            self._gate(env_id)
            views = [s.view() for s in self._sessions.values() if s.env_id == env_id]
        return _json({"sessions": views})

    def _launch_folders(self, request: Request, env_id: str) -> Response:
        """The controller's own read, in every status and off no worker:
        `404 not-found` for an environment it does not have, one whose record
        does not read included; a read held answers once it is released."""
        with self._changed:
            self._changed.wait_for(
                lambda: self._closed or env_id not in self._held_folders,
                timeout=_HOLD_SECONDS,
            )
            environment = self._environments.get(env_id)
            if environment is None or environment.unreadable:
                raise FakeControllerProblem(
                    404, "not-found", f"environment {env_id!r} not found"
                )
            own = environment.own_folder
            cwds = [own] if environment.cwds is None else environment.cwds
            configured = environment.configured_cwd or own
        return _json({"cwds": cwds, "configuredCwd": configured})

    def _create_session(self, request: Request, env_id: str) -> Response:
        body = request.get_json(silent=True) or {}
        unknown = set(body) - _CREATE_FIELDS
        if unknown:
            raise FakeControllerProblem(
                422, "validation-error", f"unknown fields {sorted(unknown)}"
            )
        with self._changed:
            environment = self._gate(env_id)
            for entry in body.get("env") or []:
                if entry.partition("=")[0].startswith(_RESERVED_ENV_PREFIX):
                    raise FakeControllerProblem(
                        422,
                        "validation-error",
                        f"invalid env {entry!r}: NAME must not begin with "
                        f"{_RESERVED_ENV_PREFIX} (reserved for the environment's "
                        "own variables)",
                    )
            cwd = body.get("cwd") or "Example"
            cwd = cwd if cwd.startswith("/") else f"/work/{cwd}"
            box = _box(environment, body, cwd)
            session = FakeSession(
                env_id,
                self._free_name(env_id),
                cwd,
                body.get("resume") or "",
                create_body=body,
                box=box,
            )
            self._sessions[(env_id, session.name)] = session
            self._publish(self._sessions_frame(env_id))
            snapshot = session.snapshot()
        return _json(snapshot)

    def _get_session(self, request: Request, env_id: str, name: str) -> Response:
        with self._changed:
            self._gate(env_id)
            snapshot = self._session(env_id, name).snapshot()
        return _json(snapshot)

    def _end_session(self, request: Request, env_id: str, name: str) -> Response:
        with self._changed:
            self._gate(env_id)
            if self._sessions.pop((env_id, name), None) is not None:
                self._publish(self._sessions_frame(env_id))
        return Response(status=204)

    def _send(self, request: Request, env_id: str, name: str) -> Response:
        body = request.get_json(silent=True)
        if not isinstance(body, dict) or not isinstance(body.get("message"), str):
            raise FakeControllerProblem(422, "validation-error", "message is required")
        with self._changed:
            environment = self._gate(env_id)
            session = self._session(env_id, name)
            if session.status not in ("idle", "error"):
                raise FakeControllerProblem(
                    409, "session-busy", f"session {name} has a turn in flight"
                )
            session.status = "busy"
            session.result = None
            session.prompts.append(body["message"])
            failure = _spawn_failure(environment, session.box or ())
            self._publish(self._sessions_frame(env_id))
            if failure is not None:
                self._resolve(session, "spawn-failure", failure)
        return Response(status=202)

    def _interrupt(self, request: Request, env_id: str, name: str) -> Response:
        with self._changed:
            self._gate(env_id)
            session = self._session(env_id, name)
            if session.status == "busy":
                self._resolve(session, "interrupted", "")
        return Response(status=204)

    def _log(self, request: Request, env_id: str, name: str) -> Response:
        head = request.args.get("head", type=int)
        tail = request.args.get("tail", type=int)
        with self._changed:
            self._gate(env_id)
            lines = list(self._session(env_id, name).log)
        if head is not None:
            lines = lines[:head]
        if tail is not None:
            lines = lines[-tail:] if tail else []
        return _json({"lines": lines})

    def _response(self, request: Request, env_id: str, name: str) -> Response:
        stream_format = request.args.get("format", "")
        if stream_format != "raw":
            raise FakeControllerProblem(
                422, "validation-error", "the fake serves format=raw alone"
            )
        offset = max(request.args.get("offset", 0, type=int), 0)
        wait_ms = request.args.get("waitMs", type=int)
        deadline = None if wait_ms is None else time.perf_counter() + wait_ms / 1000
        with self._changed:
            self._gate(env_id)
            session = self._session(env_id, name)
            sent = sum(
                1
                for end, line in session.lines
                if end - len(line.encode()) - 1 < offset
            )
            frames = self._response_frames(session, sent, deadline, self._drops)
        return _event_stream(frames)

    def _response_frames(
        self, session: FakeSession, sent: int, deadline: float | None, drops: int
    ) -> Iterator[bytes]:
        while True:
            with self._changed:
                self._changed.wait_for(
                    partial(self._response_due, session, sent, deadline, drops),
                    timeout=_until(deadline, self._keepalive),
                )
                if self._cut(session, drops):
                    return
                lines = session.lines[sent:]
                result = session.result
                status = session.status
            sent += len(lines)
            for end, line in lines:
                yield f"event: raw\nid: {end}\ndata: {line}\n\n".encode()
            if result is not None:
                yield f"event: result\ndata: {_compact(result)}\n\n".encode()
                return
            if _past(deadline):
                yield f"event: incomplete\ndata: {_compact(status)}\n\n".encode()
                return
            if not lines:
                yield _KEEPALIVE

    def _response_due(
        self, session: FakeSession, sent: int, deadline: float | None, drops: int
    ) -> bool:
        """Whether a response stream that sent `sent` lines has more to send."""
        return (
            self._cut(session, drops)
            or len(session.lines) > sent
            or session.result is not None
            or _past(deadline)
        )

    def _fleet_stream(self, request: Request) -> Response:
        """Seeded with the usage reading, its first frame, and each
        environment's session set."""
        with self._changed:
            subscriber = _Subscriber(
                [self._sessions_frame(env_id) for env_id in self._environments],
                self._usage_frame(),
            )
            self._subscribers.append(subscriber)
            frames = self._fleet_frames(subscriber, self._drops)
        return _event_stream(frames)

    def _fleet_frames(self, subscriber: _Subscriber, drops: int) -> Iterator[bytes]:
        try:
            while True:
                with self._changed:
                    self._changed.wait_for(
                        lambda: (
                            subscriber.usage is not None
                            or subscriber.frames
                            or self._closed
                            or self._drops != drops
                        ),
                        timeout=self._keepalive,
                    )
                    if self._closed or self._drops != drops:
                        return
                    frames = list(subscriber.frames)
                    if subscriber.usage is not None:
                        frames.insert(0, subscriber.usage)
                    subscriber.frames.clear()
                    subscriber.usage = None
                yield from frames or [_KEEPALIVE]
        finally:
            with self._changed:
                self._subscribers.remove(subscriber)

    def _usage_reading(self, request: Request) -> Response:
        with self._changed:
            return _json(self._usage)


def _box(
    environment: FakeEnvironment, body: dict[str, Any], cwd: str
) -> tuple[str, ...] | None:
    """The roots of the box a headless create asks for, writable then
    read-only, as the worker resolves them; None for a create that asks for
    none. The worker's refusals, in its order."""
    sandbox = body.get("sandbox", False)
    read_only = body.get("sandboxReadOnlyCwd", False)
    dirs = body.get("sandboxWritableDirs") or []
    if (
        not isinstance(sandbox, bool)
        or not isinstance(read_only, bool)
        or not isinstance(dirs, list)
        or not all(isinstance(entry, str) for entry in dirs)
    ):
        raise FakeControllerProblem(
            422,
            "validation-error",
            "sandbox and sandboxReadOnlyCwd are booleans, sandboxWritableDirs "
            "a list of strings",
        )
    if not (sandbox or read_only or dirs):
        return None
    if not environment.sandbox_profile:
        raise FakeControllerProblem(409, "capability-unavailable", _NO_SANDBOX_PROFILE)
    cwd_root = _box_root(environment, cwd, f"the cwd {_quoted(cwd)}")
    listed = [
        _box_root(environment, entry, f"sandboxWritableDirs entry {_quoted(entry)}")
        for entry in dirs
    ]
    if not read_only:
        return (cwd_root, *listed)
    for entry, root in zip(dirs, listed, strict=True):
        if root == cwd_root:
            raise _invalid_scope(
                f"the read-only cwd {cwd_root} is also a writable root, "
                f"the sandboxWritableDirs entry {_quoted(entry)}"
            )
    return (*listed, cwd_root)


def _box_root(environment: FakeEnvironment, path: str, named: str) -> str:
    """`path` normalised, a folder on the environment's tree; `named` is what
    the refusal calls it."""
    if not path.startswith("/"):
        raise _invalid_scope(f"{named} is not an absolute path")
    root = posixpath.normpath(path)
    if environment.holds_folder(root):
        return root
    if root in environment.files:
        raise _invalid_scope(f"{named} is not a directory")
    raise _invalid_scope(f"{named} does not exist")


def _invalid_scope(cause: str) -> FakeControllerProblem:
    return FakeControllerProblem(
        422, "validation-error", f"invalid sandbox scope: {cause}"
    )


def _spawn_failure(environment: FakeEnvironment, box: Iterable[str]) -> str | None:
    """The result of a turn whose box cannot be built from `box`: a root no
    longer a folder on the environment's tree. None when every root is one."""
    for root in box:
        if environment.holds_folder(root):
            continue
        if root in environment.files:
            return f"spawn failed: sandbox: scope root {root} is not a directory"
        return (
            f"spawn failed: sandbox: scope root {root}: "
            f"lstat {root}: no such file or directory"
        )
    return None


def _quoted(text: str) -> str:
    """`text` as Go's `%q` writes it, as the worker's titles quote a path."""
    return json.dumps(text, ensure_ascii=False)


def _event_stream(frames: Iterator[bytes]) -> Response:
    return Response(
        _headers_first(frames),
        content_type="text/event-stream",
        headers={"Cache-Control": "no-cache"},
    )


def _headers_first(frames: Iterator[bytes]) -> Iterator[bytes]:
    """The frames after an empty write, which sends the headers at once, as the
    controller does when a stream opens."""
    yield b""
    yield from frames


def _past(deadline: float | None) -> bool:
    return deadline is not None and time.perf_counter() >= deadline


def _until(deadline: float | None, keepalive: float) -> float:
    if deadline is None:
        return keepalive
    return max(0.0, min(keepalive, deadline - time.perf_counter()))
