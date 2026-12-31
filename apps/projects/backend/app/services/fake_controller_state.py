"""The fake controller's first layer: its state, the reads a test makes of it,
and the moves of its state machines under the lock (`FakeController`)."""

from __future__ import annotations

import itertools
import re
import secrets
import threading
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any, Literal

from werkzeug.wrappers import Response

from app.agents.calls import EnvironmentStatus
from app.services.controller_session_shapes import HeadlessStatus
from app.services.fake_controller_records import (
    _BRINGING_UP,
    FakeControllerProblem,
    FakeEnvironment,
    FakeSession,
    FakeTimer,
    _compact,
    _Subscriber,
)

Unanswered = Literal["none", "ingress"]
"""How a call goes unanswered while the controller is down as a whole: its
connection closed with no answer, or a `502` page an ingress writes."""

FinishOutcome = Literal["success", "error", "interrupted", "spawn-failure", "ended"]
"""How a turn ends: `claude`'s own result, a failed one, an interrupt, or one of
the failures the worker alone reports — the spawn failing, the session ending."""

# outcome: (isError, interrupted, the session's status after it)
_OUTCOMES: dict[FinishOutcome, tuple[bool, bool, HeadlessStatus]] = {
    "success": (False, False, "idle"),
    "error": (True, False, "idle"),
    "interrupted": (False, True, "idle"),
    "spawn-failure": (True, False, "error"),
    "ended": (True, False, "ended"),
}


class StateLayer:
    """Declares the state every layer of `FakeController` reads, which its
    constructor sets, and moves it under the lock."""

    _token: str
    _keepalive: float
    _changed: threading.Condition
    _environments: dict[str, FakeEnvironment]
    _sessions: dict[tuple[str, str], FakeSession]
    _subscribers: list[_Subscriber]
    _drops: int
    _closed: bool
    _unanswered: Unanswered | None
    _max_environments: int | None
    _no_limit: bool
    _unlisted_owners: set[str]
    _exempt_repositories: set[str]
    _timers: dict[str, FakeTimer]
    _repositories: list[str]
    _recent: list[str]
    _github_unreachable: bool
    _held_searches: set[str]
    _held_folders: set[str]
    _creates_settle_to: EnvironmentStatus | None
    _last_pod_started_at: datetime
    _usage: dict[str, Any]
    _last_answered_at: datetime
    _window_resets: dict[str, str]
    calls: list[str]
    _endpoints: dict[str, Callable[..., Response]]
    _verbs: dict[str, Callable[..., Any]]

    # -- Reads, for a test ----------------------------------------------------

    def environment(self, env_id: str) -> FakeEnvironment:
        with self._changed:
            return self._environment(env_id)

    def session(self, env_id: str, name: str) -> FakeSession:
        with self._changed:
            return self._session(env_id, name)

    def sessions(self, env_id: str) -> list[FakeSession]:
        with self._changed:
            return [s for s in self._sessions.values() if s.env_id == env_id]

    # -- State, under the lock ------------------------------------------------

    def _environment(self, env_id: str) -> FakeEnvironment:
        environment = self._environments.get(env_id)
        if environment is None:
            raise FakeControllerProblem(404, "not-found", f"no environment {env_id}")
        return environment

    def _readable(self, env_id: str) -> FakeEnvironment:
        """The environment, unless its record does not read off the share."""
        environment = self._environment(env_id)
        if environment.unreadable:
            raise FakeControllerProblem(
                503,
                "environment-unreadable",
                f"environment {env_id!r} could not be read",
                "the environment is still there but the controller could not "
                "read its record; try again",
            )
        return environment

    def _settled(self, env_id: str) -> FakeEnvironment:
        """The environment, readable, unless the controller's own work on its
        tree — a bring-up or a delete — refuses a write or a delete there."""
        environment = self._readable(env_id)
        if environment.status == "deleting":
            raise FakeControllerProblem(
                409,
                "conflict",
                "the environment is being deleted",
                "its files are no longer written or deleted",
            )
        if environment.status in _BRINGING_UP:
            raise FakeControllerProblem(
                409,
                "conflict",
                "the controller is building or removing the environment's /work",
                "a create, start, reset or delete of the environment is pending "
                "or under way; write or delete once the environment has settled",
            )
        return environment

    def _free_name(self, env_id: str) -> str:
        """The lowest name no session of the environment holds."""
        taken = {name for held, name in self._sessions if held == env_id}
        return next(
            name
            for name in (f"claude-{number}" for number in itertools.count(1))
            if name not in taken
        )

    def _session(self, env_id: str, name: str) -> FakeSession:
        session = self._sessions.get((env_id, name))
        if session is None:
            raise FakeControllerProblem(
                404, "not-found", "no headless session with that name"
            )
        return session

    def _new_env_id(self, repo: str) -> str:
        """`<slug>-<6 hex>`, the slug the repository lowercased, as the
        controller mints an env id."""
        slug = re.sub(r"[^a-z0-9]+", "-", repo.lower()).strip("-")
        while True:
            env_id = f"{slug}-{secrets.token_hex(3)}"
            if env_id not in self._environments:
                return env_id

    def _require_unique_label(self, env_id: str, name: str) -> None:
        """`409 name-conflict` when `name` casefold-matches another
        environment's label: its name, else its env id."""
        target = name.casefold()
        for other in self._environments.values():
            if (
                other.env_id != env_id
                and target == (other.name or other.env_id).casefold()
            ):
                raise FakeControllerProblem(
                    409,
                    "name-conflict",
                    "display name is already in use by another environment",
                )

    def _blocked(self, environment: FakeEnvironment) -> bool:
        """Whether a start, a reset or a restart of the environment is refused
        at admission: the node with no limit configured, or at its cap, its own
        slot left out of the count."""
        return self._no_limit or (
            not environment.exempt and (environment.capped or self._at_cap(environment))
        )

    def _admission_blocked(self) -> FakeControllerProblem:
        """The refusal at admission, in the controller's words for its trigger."""
        if self._no_limit:
            return FakeControllerProblem(
                409,
                "admission-blocked",
                "node example-node has no environment limit configured",
                "The controller config's nodes map carries no maxEnvironments entry "
                "for example-node, so the admission gate cannot bound it and refuses "
                "rather than admitting unbounded environments. Add "
                "controllerConfig.nodes.example-node.maxEnvironments to the chart "
                "values and redeploy.",
            )
        return FakeControllerProblem(
            409, "admission-blocked", "node example-node is at its environment limit"
        )

    def _at_cap(self, admitted: FakeEnvironment | None) -> bool:
        """Whether the slots held, `admitted`'s left out, have reached the
        node's cap; a create is admitted with no environment."""
        if self._max_environments is None:
            return False
        held = sum(
            environment.holds_slot
            for environment in self._environments.values()
            if environment is not admitted
        )
        return held >= self._max_environments

    def _bring_up(self, environment: FakeEnvironment) -> dict[str, Any]:
        """A start's bring-up, a reset's and a restart's with it, its issues
        cleared as it begins: the `starting` snapshot it answers, the
        environment then brought to where its starts settle."""
        environment.issues = []
        self._set_status(environment, "starting")
        body = environment.to_json()
        if environment.settles_to is not None:
            if environment.settle_issue is not None:
                environment.issues.append(environment.settle_issue)
            self._set_status(environment, environment.settles_to)
        return body

    def _remove(self, environment: FakeEnvironment) -> None:
        """The environment is gone: a `gone` frame, its sessions with it."""
        self._sweep(environment)
        del self._environments[environment.env_id]
        gone = _compact({"envId": environment.env_id})
        self._publish(f"event: gone\ndata: {gone}\n\n".encode())

    def _gate(self, env_id: str) -> FakeEnvironment:
        """The worker-proxied routes' gate, in the controller's order."""
        environment = self._environment(env_id)
        if environment.status != "running":
            raise FakeControllerProblem(
                409, "conflict", f"{env_id} is {environment.status}, not running"
            )
        if environment.unreachable:
            raise FakeControllerProblem(
                502, "worker-unreachable", f"the worker of {env_id} does not answer"
            )
        return environment

    def _set_status(
        self, environment: FakeEnvironment, status: EnvironmentStatus
    ) -> None:
        """A stopped environment has no pod, and one leaving `stopped` a new
        one. One that leaves `running` loses its sessions and its editor."""
        if status == "stopped":
            environment.pod_started_at = None
            environment.stale, environment.unchecked = [], []
        elif environment.pod_started_at is None:
            self._new_pod(environment)
        environment.status = status
        if status not in _BRINGING_UP:
            environment.reason = None
        if status != "running":
            environment.editor_state = "none"
            self._sweep(environment)
        self._publish(self._state_frame(environment))

    def _sweep(self, environment: FakeEnvironment) -> None:
        """The pod is gone or going: its headless sessions and their files with it."""
        names = [
            key
            for key, session in self._sessions.items()
            if session.env_id == environment.env_id
        ]
        for key in names:
            del self._sessions[key]
        if names:
            self._publish(self._sessions_frame(environment.env_id))

    def _new_pod(self, environment: FakeEnvironment) -> None:
        """A new pod, composed from the images as they stand: no drift, and
        its setup not reported yet."""
        environment.pod_started_at = self._new_pod_started_at()
        environment.stale, environment.unchecked = [], []
        environment.setup_steps = []

    def _new_pod_started_at(self) -> datetime:
        """A new pod's `startedAt`, in the controller's whole seconds and later
        than every pod's before it, so that a stop and a start within one second
        is another pod."""
        now = datetime.now(UTC).replace(microsecond=0)
        self._last_pod_started_at = max(
            now, self._last_pod_started_at + timedelta(seconds=1)
        )
        return self._last_pod_started_at

    def _resolve(self, session: FakeSession, outcome: FinishOutcome, text: str) -> None:
        is_error, interrupted, status = _OUTCOMES[outcome]
        session.turn += 1
        session.result = {
            "turn": session.turn,
            "result": text,
            "isError": is_error,
            "interrupted": interrupted,
        }
        session.status = status
        self._publish(self._sessions_frame(session.env_id))

    def _cut(self, session: FakeSession, drops: int) -> bool:
        """Whether a response stream of `session` opened at `drops` has dropped."""
        return (
            self._closed
            or self._drops != drops
            or self._sessions.get((session.env_id, session.name)) is not session
        )

    def _publish(self, frame: bytes) -> None:
        for subscriber in self._subscribers:
            subscriber.frames.append(frame)
        self._changed.notify_all()

    def _answered_at(self, given: datetime | None) -> datetime:
        """When the poll's answer was taken, in the controller's whole seconds:
        at `given`, else now, later than the answer before it, so that two
        polls within one second are two readings."""
        if given is not None:
            taken = given.astimezone(UTC).replace(microsecond=0)
        else:
            now = datetime.now(UTC).replace(microsecond=0)
            taken = max(now, self._last_answered_at + timedelta(seconds=1))
        self._last_answered_at = taken
        return taken

    def _set_usage(self, reading: dict[str, Any]) -> None:
        """Hold the poll's reading; each subscriber's slot takes it, whatever
        it changes."""
        self._usage = reading
        frame = self._usage_frame()
        for subscriber in self._subscribers:
            subscriber.usage = frame
        self._changed.notify_all()

    def _usage_frame(self) -> bytes:
        return f"event: usage\ndata: {_compact(self._usage)}\n\n".encode()

    def _state_frame(self, environment: FakeEnvironment) -> bytes:
        data = _compact(environment.to_json())
        return f"event: state\ndata: {data}\n\n".encode()

    def _sessions_frame(self, env_id: str) -> bytes:
        views = [s.view() for s in self._sessions.values() if s.env_id == env_id]
        data = _compact({"envId": env_id, "sessions": views})
        return f"event: sessions\ndata: {data}\n\n".encode()
