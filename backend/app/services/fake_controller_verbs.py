"""The fake controller's verbs: what a test sets on it and plays through it,
in process under pytest or over HTTP as `POST /fake/<verb>`
(`FakeController`)."""

from __future__ import annotations

import json
import posixpath
import secrets
from datetime import UTC, datetime, timedelta
from typing import Annotated, Any

from pydantic import AfterValidator, AwareDatetime, NonNegativeInt, validate_call

from app.services.controller_shapes import EnvironmentStatus
from app.services.fake_controller_records import (
    _WORK,
    ComposedImage,
    ExtraRepo,
    FakeControllerProblem,
    FakeEnvironment,
    FakeTimer,
    Issue,
    NamedPort,
    Service,
    Step,
    _utc_second,
)
from app.services.fake_controller_state import FinishOutcome, StateLayer, Unanswered

_EDITOR_ADDRESS = "192.0.2.10:44558"
"""The address of a running editor given none, on KubeCoder's port of its gate:
one kept for documentation, where nothing answers."""

_RECENT_CAP = 10
"""The most repositories the controller's recent ones hold."""


def _failed_poll(reason: str) -> str:
    if reason == "no-reading-yet":
        raise ValueError("no-reading-yet is no reason of a poll that ran")
    return reason


StaleCause = Annotated[str, AfterValidator(_failed_poll)]
"""Why a poll that ran got no answer: any stale reason but `no-reading-yet`,
`no-credential`, `token-expired`, `token-rejected`, `rate-limited` and
`endpoint-error` among them, or one Pilot does not know."""

_WINDOW_LENGTH: dict[str, timedelta] = {
    "five_hour": timedelta(hours=5),
    "seven_day": timedelta(days=7),
}
"""Each window's length; a window of another code is a week long."""

_NO_READING_YET: dict[str, Any] = {
    "takenAt": None,
    "stale": True,
    "staleReason": "no-reading-yet",
    "windows": [],
    "answer": None,
}
"""The usage reading of a controller whose first poll has not answered."""


class VerbsLayer(StateLayer):
    """The verbs a test drives the fake with."""

    # -- Verbs ----------------------------------------------------------------

    @validate_call
    def add_environment(
        self,
        env_id: str,
        name: str | None = None,
        repo: str = "example/Example",
        status: EnvironmentStatus = "stopped",
        exempt: bool = False,
        managed_by: str | None = None,
        extras: list[ExtraRepo] | None = None,
    ) -> None:
        """An environment of the fleet, managed by the client `managed_by`,
        its `config.yaml` listing `extras` beside its own repository; a
        `state` frame announces it."""
        with self._changed:
            environment = FakeEnvironment(
                env_id,
                name,
                repo,
                status,
                exempt,
                managed_by=managed_by,
                extras=list(extras or []),
            )
            if status != "stopped":
                environment.pod_started_at = self._new_pod_started_at()
            self._environments[env_id] = environment
            self._publish(self._state_frame(environment))

    @validate_call
    def set_extras(self, env_id: str, extras: list[ExtraRepo]) -> None:
        """An edit of the environment's `config.yaml`: it lists `extras` beside
        its own repository, which the next read of it lists, whatever its
        status, with no restart and no frame."""
        with self._changed:
            self._environment(env_id).extras = list(extras)

    @validate_call
    def remove_environment(self, env_id: str) -> None:
        """The environment is gone: a `gone` frame, its sessions with it."""
        with self._changed:
            self._remove(self._environment(env_id))

    @validate_call
    def set_status(self, env_id: str, status: EnvironmentStatus) -> None:
        """The environment reaches `status`; waits on it end as it does."""
        with self._changed:
            self._set_status(self._environment(env_id), status)

    @validate_call
    def set_exempt(self, env_id: str, exempt: bool) -> None:
        with self._changed:
            environment = self._environment(env_id)
            environment.exempt = exempt
            self._publish(self._state_frame(environment))

    @validate_call
    def set_mode(self, env_id: str, mode: str) -> None:
        """The mode its pod was composed in, `normal` or `recovery`, in which
        it lists its own repository alone, or one Pilot may not know; a
        `state` frame announces it."""
        with self._changed:
            environment = self._environment(env_id)
            environment.mode = mode
            self._publish(self._state_frame(environment))

    @validate_call
    def setup_running(self, env_id: str, on: bool = True) -> None:
        """A setup step of the environment's pod under way, or (`on` false)
        none; a `state` frame announces it."""
        with self._changed:
            environment = self._environment(env_id)
            environment.setup_running = on
            self._publish(self._state_frame(environment))

    @validate_call
    def setup_steps(self, env_id: str, steps: list[Step]) -> None:
        """The steps of the setup of the environment's pod, as its worker last
        reported them, served while it runs until a new pod; a `state` frame
        announces them. Whether the setup still runs is `setup_running`'s."""
        with self._changed:
            environment = self._environment(env_id)
            environment.setup_steps = list(steps)
            self._publish(self._state_frame(environment))

    @validate_call
    def set_reason(self, env_id: str, reason: str | None) -> None:
        """The controller's phrase for the environment's bring-up, "Starting
        pod" or "Downloading <image>", its reason while it is `provisioning` or
        `starting` with no error issue, until it leaves them; None, no phrase.
        A `state` frame announces it."""
        with self._changed:
            environment = self._environment(env_id)
            environment.reason = reason
            self._publish(self._state_frame(environment))

    @validate_call
    def add_issue(self, env_id: str, issue: Issue) -> None:
        """An issue recorded on the environment, after its others; the newest
        error's detail is its reason. A stop or a kill drops the errors. A
        `state` frame announces it."""
        with self._changed:
            environment = self._environment(env_id)
            environment.issues.append(issue)
            self._publish(self._state_frame(environment))

    @validate_call
    def set_ports(
        self,
        env_id: str,
        ports: list[NamedPort] | None = None,
        services: list[Service] | None = None,
    ) -> None:
        """The ports the environment's repository exposes and its services
        with theirs; a `state` frame announces them."""
        with self._changed:
            environment = self._environment(env_id)
            environment.ports = list(ports or [])
            environment.services = list(services or [])
            self._publish(self._state_frame(environment))

    @validate_call
    def set_editor(
        self,
        env_id: str,
        state: str = "running",
        address: str | None = None,
        opens: str | None = None,
        token: str | None = None,
    ) -> None:
        """The environment's editor, in a pod it has: its `state`, `none`,
        `starting`, `running`, `failed` or one Pilot may not know, and, while
        it is `running`, its `address`, an invented one where none is given,
        and the path it `opens`, its own repository's folder where none is
        given. `token` is the one its gate checks, kept through every state,
        stop and start until a reset gives another; with none given it keeps
        the one it holds, and one `running` that holds none gets one. It is
        `none` once the environment leaves `running`, until this verb sets it
        again. A `state` frame announces it."""
        with self._changed:
            environment = self._environment(env_id)
            if environment.pod_started_at is None:
                raise FakeControllerProblem(
                    409, "conflict", f"{env_id} has no pod for an editor to run in"
                )
            environment.editor_state = state
            environment.editor_address = address or _EDITOR_ADDRESS
            environment.editor_opens = opens or f"{_WORK}/{environment.own_folder}"
            if token is not None:
                environment.editor_token = token
            elif state == "running" and environment.editor_token is None:
                environment.editor_token = secrets.token_hex(32)
            self._publish(self._state_frame(environment))

    @validate_call
    def set_folders(
        self, env_id: str, cwds: list[str], configured_cwd: str | None = None
    ) -> None:
        """The folders the environment's launch-folder read answers, in
        KubeCoder's display form, and the configured one, its own repository's
        folder where none is given."""
        with self._changed:
            environment = self._environment(env_id)
            environment.cwds = list(cwds)
            environment.configured_cwd = configured_cwd

    @validate_call
    def repositories(self, repos: list[str]) -> None:
        """The repositories, `owner/Name`, of the namespaces the controller
        takes, which its search matches over in this order."""
        with self._changed:
            self._repositories = list(repos)

    @validate_call
    def recent_repositories(self, repos: list[str]) -> None:
        """The repositories an environment was last created for, the latest
        first; the first ten are kept, and each create puts its own first."""
        with self._changed:
            self._recent = list(repos)[:_RECENT_CAP]

    @validate_call
    def github_unreachable(self, on: bool = True) -> None:
        """GitHub does not answer the controller: its search of the
        repositories is `502 github-unreachable`."""
        with self._changed:
            self._github_unreachable = on

    @validate_call
    def hold_search(self, query: str, on: bool = True) -> None:
        """The search for `query`, as given, answers only once `on=False`
        releases it, one under way then answering at once; a close, or the
        client's call timeout, ends the hold too."""
        with self._changed:
            if on:
                self._held_searches.add(query)
            else:
                self._held_searches.discard(query)
            self._changed.notify_all()

    @validate_call
    def hold_folders(self, env_id: str, on: bool = True) -> None:
        """The environment's launch-folder read answers only once `on=False`
        releases it, one under way then answering at once; a close, or the
        client's call timeout, ends the hold too."""
        with self._changed:
            if on:
                self._held_folders.add(env_id)
            else:
                self._held_folders.discard(env_id)
            self._changed.notify_all()

    @validate_call
    def last_use(
        self, env_id: str, at: AwareDatetime | None = None, in_use: bool = False
    ) -> None:
        """KubeCoder's last use of the environment: `in_use`, a window, an SSH
        session or a Claude turn in it now, reads each read's own instant;
        else `at`, None while none is recorded. A `state` frame announces it."""
        with self._changed:
            environment = self._environment(env_id)
            environment.last_use = at
            environment.in_use = in_use
            self._publish(self._state_frame(environment))

    @validate_call
    def image_drift(
        self,
        env_id: str,
        stale: list[ComposedImage] | None = None,
        unchecked: list[ComposedImage] | None = None,
    ) -> None:
        """The registry's tags against the environment's pod: `stale` the
        images whose tag moved on, `unchecked` those whose tag got no answer,
        until the pod is gone or replaced."""
        with self._changed:
            environment = self._environment(env_id)
            environment.stale = list(stale or [])
            environment.unchecked = list(unchecked or [])

    @validate_call
    def exempt_repository(self, repo: str, on: bool = True) -> None:
        """The repository's configuration asks for `capacityExempt`: an
        environment a create makes of it is counted at the create, whose answer
        reads it not exempt, and reads exempt from then on."""
        with self._changed:
            if on:
                self._exempt_repositories.add(repo.casefold())
            else:
                self._exempt_repositories.discard(repo.casefold())

    @validate_call
    def timer_run(
        self,
        timer_id: str,
        env_id: str | None = None,
        repo: str = "example/Example",
        on: bool = True,
    ) -> None:
        """A run of the timer `timer_id`, of the project `repo`, in flight: on
        `env_id` once it has picked one, None while it picks one or waits for
        a slot; `on=False`, its run over. The timers' list holds it from its
        first run on."""
        now = datetime.now(UTC)
        with self._changed:
            timer = self._timers.setdefault(timer_id, FakeTimer(timer_id, repo, now))
            timer.repo = repo
            timer.running = None
            if on:
                timer.running = {
                    "scheduledFor": _utc_second(now),
                    "startedAt": _utc_second(now),
                    "envId": env_id,
                    "sessionName": None,
                    "startedEnvironment": False,
                    "queuedUntil": None,
                }

    @validate_call
    def settle_starts(
        self, env_id: str, status: EnvironmentStatus | None, issue: Issue | None = None
    ) -> None:
        """What a start or a reset brings the environment to at once, with
        `issue` recorded there, as a bring-up that fails records its error;
        None leaves it `starting` until `set_status`."""
        with self._changed:
            environment = self._environment(env_id)
            environment.settles_to = status
            environment.settle_issue = issue

    @validate_call
    def settle_creates(self, status: EnvironmentStatus | None) -> None:
        """What a create brings its environment to at once, and that
        environment's starts and resets after it; None leaves it
        `provisioning` until `set_status`."""
        with self._changed:
            self._creates_settle_to = status

    @validate_call
    def restart(self, env_id: str) -> None:
        """The pod's containers restarted: its sessions and their files are
        gone, and the environment reads `starting` until `set_status` brings it
        back. The pod is the same one, its `startedAt` unmoved."""
        with self._changed:
            environment = self._environment(env_id)
            environment.restart_count += 1
            environment.restart_reason = "Error"
            self._set_status(environment, "starting")

    @validate_call
    def recreate_pod(self, env_id: str) -> None:
        """KubeCoder replaced the pod, as its `restart` route does: a new pod
        with a later `startedAt`, its sessions and their files gone, the
        environment `starting` until `set_status` brings it back."""
        with self._changed:
            environment = self._environment(env_id)
            self._new_pod(environment)
            self._set_status(environment, "starting")

    @validate_call
    def unreachable(self, env_id: str, on: bool = True) -> None:
        """The environment's worker cannot be reached: `502 worker-unreachable`."""
        with self._changed:
            self._environment(env_id).unreachable = on

    @validate_call
    def outage(self, on: bool = True, answer: Unanswered = "none") -> None:
        """The controller does not answer as a whole: every call, `/readyz`
        among them and the verbs not, has its connection closed with no
        answer (`none`, under werkzeug's server, which hands the app its
        socket) or a `502` page an ingress writes (`ingress`), and every open
        stream ends at once. `on=False` answers again."""
        with self._changed:
            self._unanswered = answer if on else None
            if on:
                self._drops += 1
                self._changed.notify_all()

    @validate_call
    def capped(
        self,
        env_id: str | None = None,
        on: bool = True,
        max_environments: NonNegativeInt | None = None,
    ) -> None:
        """With no `env_id`, the node at its cap: its `maxEnvironments`
        `max_environments`, else the slots held now, by each environment not
        exempt that is coming up, running or holding a pod. A start, a reset or
        a restart that would take one more is then `409 admission-blocked`, an
        exempt environment's never, and so is every create, before it reads
        any exemption; a stop frees its slot once its pod is gone, and at a
        `max_environments` of 0 frees none enough. `on=False` lifts the cap.
        With an `env_id`, that environment's start, reset and restart are
        refused whatever the count, unless it is exempt."""
        with self._changed:
            if env_id is not None:
                self._environment(env_id).capped = on
            elif not on:
                self._max_environments = None
            elif max_environments is not None:
                self._max_environments = max_environments
            else:
                self._max_environments = sum(
                    environment.holds_slot
                    for environment in self._environments.values()
                )

    @validate_call
    def no_limit(self, on: bool = True) -> None:
        """The node with no environment limit configured, the controller's
        other refusal at admission: every start, reset and restart, an exempt
        environment's included, and every create are `409 admission-blocked`,
        its detail saying how to configure the limit. `on=False` configures
        it again."""
        with self._changed:
            self._no_limit = on

    @validate_call
    def not_whitelisted(self, owner: str, on: bool = True) -> None:
        """The owner is not a whitelisted namespace: a create of a repository
        of its is `403 namespace-not-whitelisted`."""
        with self._changed:
            if on:
                self._unlisted_owners.add(owner.casefold())
            else:
                self._unlisted_owners.discard(owner.casefold())

    @validate_call
    def unprojectable(self, env_id: str, on: bool = True) -> None:
        """The controller cannot describe the environment: its list names it
        under `unprojectable` rather than among its items."""
        with self._changed:
            self._environment(env_id).unprojectable = on

    @validate_call
    def unreadable(self, env_id: str, on: bool = True) -> None:
        """The controller cannot read the environment's record off its share:
        its read and its file routes are `503 environment-unreadable`, and its
        launch-folder read `404 not-found`."""
        with self._changed:
            self._environment(env_id).unreadable = on

    @validate_call
    def serve_status(self, env_id: str, status: str | None) -> None:
        """The controller reports the environment in `status`, one Pilot may not
        know, in its list, its reads and its `state` frames, one of which
        announces it; None reports its own status again."""
        with self._changed:
            environment = self._environment(env_id)
            environment.served_status = status
            self._publish(self._state_frame(environment))

    @validate_call
    def serve_session(
        self,
        env_id: str,
        name: str,
        state: str = "running",
        mode: str = "headless",
    ) -> None:
        """The controller reports the session in `state` and `mode`, ones Pilot
        may not know, in its list and its `sessions` frames, one of which
        announces it."""
        with self._changed:
            session = self._session(env_id, name)
            session.served_state, session.served_mode = state, mode
            self._publish(self._sessions_frame(env_id))

    @validate_call
    def no_sandbox_profile(self, env_id: str, on: bool = True) -> None:
        """The environment's pod was composed without the sandbox AppArmor
        profile: a boxed create is `409 capability-unavailable`."""
        with self._changed:
            self._environment(env_id).sandbox_profile = not on

    @validate_call
    def put_file(self, env_id: str, path: str, content: bytes) -> None:
        """A process in the environment writes `content` as the file at `path`,
        whatever the environment's status and size. Over HTTP, `content` is
        text, its UTF-8 the file's bytes."""
        with self._changed:
            _store(self._environment(env_id), path, content)

    @validate_call
    def file_text(self, env_id: str, path: str) -> str | None:
        """The text of the file at `path`, UTF-8; None when there is none. A
        test in process reads its bytes as `environment(env_id).files`."""
        with self._changed:
            data = self._environment(env_id).files.get(_pod_path(path))
        if data is None:
            return None
        try:
            return data.decode()
        except UnicodeDecodeError as error:
            raise FakeControllerProblem(
                422, "validation-error", f"{path} is not UTF-8 text"
            ) from error

    @validate_call
    def remove_file(self, env_id: str, path: str) -> None:
        """A process in the environment deletes the file at `path`."""
        with self._changed:
            if self._environment(env_id).files.pop(_pod_path(path), None) is None:
                raise _no_such_path(path)

    @validate_call
    def session_env(self, env_id: str, name: str) -> dict[str, str]:
        """The variables the session's create gave its process, its `env` as
        given, by name: a work item's `PILOT_MCP_URL` and `PILOT_TOKEN` among
        them, so that a check calls Pilot's MCP server as the session does."""
        with self._changed:
            given = self._session(env_id, name).create_body.get("env") or []
        return {
            variable: value
            for variable, _, value in (entry.partition("=") for entry in given)
        }

    @validate_call
    def session_prompts(self, env_id: str, name: str) -> list[str]:
        """The messages the session was sent, in order, so that a check tells
        the session its own message began from others made beside it."""
        with self._changed:
            return list(self._session(env_id, name).prompts)

    @validate_call
    def busy(self, env_id: str, name: str) -> None:
        """A turn is in flight: a send is `409 session-busy`. The previous
        turn's result is no longer held, as after a send."""
        with self._changed:
            session = self._session(env_id, name)
            session.status = "busy"
            session.result = None
            self._publish(self._sessions_frame(env_id))

    @validate_call
    def play(self, env_id: str, name: str, lines: list[str]) -> list[int]:
        """`claude` prints `lines`: the raw file grows by them, an open stream
        sends them, and the first line naming a conversation binds a session
        that has none to it. Returns each line's offset."""
        with self._changed:
            session = self._session(env_id, name)
            offsets: list[int] = []
            for line in lines:
                if "\n" in line:
                    raise FakeControllerProblem(
                        422, "validation-error", "a raw line holds no newline"
                    )
                session.size += len(line.encode()) + 1
                session.lines.append((session.size, line))
                offsets.append(session.size)
                session.session_id = session.session_id or _conversation(line) or ""
            self._changed.notify_all()
            return offsets

    @validate_call
    def finish(
        self,
        env_id: str,
        name: str,
        outcome: FinishOutcome = "success",
        result: str = "",
    ) -> None:
        """The turn in flight ends: its result frame is held until the next send."""
        with self._changed:
            session = self._session(env_id, name)
            if session.status not in ("busy", "interrupting"):
                raise FakeControllerProblem(
                    409, "conflict", f"session {name} has no turn in flight"
                )
            self._resolve(session, outcome, result)

    @validate_call
    def title_session(self, env_id: str, name: str, title: str | None) -> None:
        """Claude Code set or generated the session's title; None clears it.
        A `sessions` frame tells it."""
        with self._changed:
            self._session(env_id, name).set_title = title
            self._publish(self._sessions_frame(env_id))

    @validate_call
    def write_log(self, env_id: str, name: str, lines: list[str]) -> None:
        """The session's condensed log grows by `lines`."""
        with self._changed:
            self._session(env_id, name).log.extend(lines)

    @validate_call
    def publish_state(self, env_id: str) -> None:
        with self._changed:
            self._publish(self._state_frame(self._environment(env_id)))

    @validate_call
    def publish_sessions(self, env_id: str) -> None:
        with self._changed:
            self._environment(env_id)
            self._publish(self._sessions_frame(env_id))

    def drop_streams(self) -> None:
        """Every open stream ends at once, as a dropped connection does."""
        with self._changed:
            self._drops += 1
            self._changed.notify_all()

    @validate_call
    def usage(
        self,
        five_hour: float | None = None,
        seven_day: float | None = None,
        five_hour_resets_at: AwareDatetime | None = None,
        seven_day_resets_at: AwareDatetime | None = None,
        taken_at: AwareDatetime | None = None,
        other_windows: dict[str, float] | None = None,
        answer: dict[str, Any] | None = None,
    ) -> None:
        """The poll got an answer, taken at `taken_at`, by default now, or a
        second past the last answer where that is no later: the reading fresh,
        with each window given a share, a window given none left out, and after
        them each of `other_windows`, a code Pilot may not know, with its
        share. A window resets at the time given, else at the one the last
        answer served it with, a restart of the controller's between, else its
        length past `taken_at`. The reading carries `answer`, the endpoint's
        whole, or none. A `usage` frame goes out, also where only `takenAt`
        moved."""
        given: dict[str, tuple[float | None, datetime | None]] = {
            "five_hour": (five_hour, five_hour_resets_at),
            "seven_day": (seven_day, seven_day_resets_at),
        }
        given.update(
            (code, (share, None)) for code, share in (other_windows or {}).items()
        )
        with self._changed:
            taken = self._answered_at(taken_at)
            windows: list[dict[str, Any]] = []
            for window, (share, resets_at) in given.items():
                if share is None:
                    continue
                if resets_at is not None:
                    resets = _utc_second(resets_at)
                else:
                    resets = self._window_resets.get(window) or _utc_second(
                        taken + _WINDOW_LENGTH.get(window, timedelta(days=7))
                    )
                windows.append({"window": window, "share": share, "resetsAt": resets})
            self._window_resets = {w["window"]: w["resetsAt"] for w in windows}
            self._set_usage(
                {
                    "takenAt": _utc_second(taken),
                    "stale": False,
                    "staleReason": None,
                    "windows": windows,
                    "answer": answer,
                }
            )

    @validate_call
    def usage_stale(self, reason: StaleCause = "token-expired") -> None:
        """The latest poll got no answer, for `reason`: the reading stale, its
        `takenAt`, its windows and its `answer` the last ones, none before the
        first. A `usage` frame goes out, also at a poll that fails as the one
        before it did."""
        with self._changed:
            self._set_usage({**self._usage, "stale": True, "staleReason": reason})

    @validate_call
    def usage_unreadable(self, answer: dict[str, Any]) -> None:
        """The poll got `answer`, which the controller cannot read the windows
        from: the reading stale with `endpoint-error`, that answer in it beside
        the `takenAt` and the windows of the last one it could read, none
        before the first."""
        with self._changed:
            self._set_usage(
                {
                    **self._usage,
                    "stale": True,
                    "staleReason": "endpoint-error",
                    "answer": answer,
                }
            )

    def controller_restarted(self) -> None:
        """The controller restarted: every stream ends, and its usage reading
        is `no-reading-yet`, the reconnect's seed, until a verb sets another."""
        with self._changed:
            self._usage = dict(_NO_READING_YET)
            self._drops += 1
            self._changed.notify_all()

    def reset(self) -> None:
        """Forget every environment, session, timer and call, any outage, the
        node's cap and a limit left unconfigured, every owner refused and
        repository exempt, the repositories and the recent ones, every search
        and folder read held, how creates settle and the usage reading; drop
        every stream."""
        with self._changed:
            self._usage = dict(_NO_READING_YET)
            self._window_resets = {}
            self._unanswered = None
            self._repositories = []
            self._recent = []
            self._github_unreachable = False
            self._held_searches.clear()
            self._held_folders.clear()
            self._max_environments = None
            self._no_limit = False
            self._unlisted_owners.clear()
            self._exempt_repositories.clear()
            self._timers.clear()
            self._creates_settle_to = "running"
            self._environments.clear()
            self._sessions.clear()
            self.calls.clear()
            self._drops += 1
            self._changed.notify_all()

    def close(self) -> None:
        """End every open stream and held call, for good."""
        with self._changed:
            self._closed = True
            self._changed.notify_all()


def _pod_path(raw: str) -> str:
    """`raw` normalised, the path it names under `/work`."""
    path = posixpath.normpath(raw)
    if raw.startswith("/") and (path == _WORK or path.startswith(f"{_WORK}/")):
        return path
    raise FakeControllerProblem(
        403,
        "path-outside-work",
        "the path is outside the environment's /work",
        f"{raw!r} leaves /work; only absolute paths under /work are reachable",
    )


def _store(environment: FakeEnvironment, raw: str, data: bytes) -> None:
    """`data` as the file at `raw`, the folders it needs made."""
    path = _pod_path(raw)
    if environment.holds_folder(path):
        raise _not_a_file(raw)
    parent = posixpath.dirname(path)
    while parent != _WORK:
        if parent in environment.files:
            raise FakeControllerProblem(
                409,
                "not-a-directory",
                f"{parent!r} is not a directory",
                f"writing {raw!r} needs it as a directory",
            )
        parent = posixpath.dirname(parent)
    environment.files[path] = data


def _no_such_path(raw: str) -> FakeControllerProblem:
    return FakeControllerProblem(
        404, "not-found", f"no such file or directory: {raw!r}"
    )


def _not_a_file(raw: str) -> FakeControllerProblem:
    return FakeControllerProblem(
        409, "not-a-file", f"{raw!r} is not a regular file", "it is a directory"
    )


def _conversation(line: str) -> str | None:
    """The conversation a raw line names; None for one that names none."""
    try:
        payload = json.loads(line)
    except ValueError:
        return None
    conversation = payload.get("session_id") if isinstance(payload, dict) else None
    return conversation if isinstance(conversation, str) and conversation else None
