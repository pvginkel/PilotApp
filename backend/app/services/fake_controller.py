"""A fake of the KubeCoder controller, for the suites (design 2 §12, Q6).

A WSGI application the real ControllerClient reaches by URL: served on a thread
under pytest (`tests/support/fake_controller.py`), and mounted for Playwright
under `/api/testing/controller` (`app/api/testing_controller.py`). It holds
environments and headless sessions with the controller's state machines,
answers with the controller's status codes and problem+json, and serves the
response stream and the fleet stream in the controller's SSE framing, and
reads, writes, deletes and lists the files of an environment's `/work`,
whatever its status, as the controller does off its share. A boxed headless
session keeps the worker's rules: its create refused for a folder not on that
tree or a pod without the sandbox profile, and a turn failing at its spawn
once a folder of its box is gone. It lists each environment's declared repositories, its
primary first and then the extras a test gives it. It serves the subscription's usage reading as a
test sets it, on its route and as the fleet stream's `usage` frame. Its node's cap is a count of the
environments holding a slot, which a stop frees and a create takes before any exemption is
read; a node with no limit configured refuses every bring-up, an exempt one's too. It
restarts an environment onto a new pod, and serves its image drift, its last use
and the timers' runs as a test sets them. It serves an environment's reason, its issues, its
setup's steps and its ports as a test sets them, each bring-up clearing its issues as it begins
and a stop or a kill its errors; it kills an environment from any status; it answers the
folders a session may launch in, which only a running environment's worker reads, and the
repositories, the recent ones and those a search matches, a create putting its own first among
the recent ones, and holds a search's answer while a test holds it.

A test drives it through its verbs, the public methods below: in process under
pytest, and over HTTP as `POST /fake/<verb>`, the verb's name hyphenated and its
keyword arguments the JSON body.

A headless session takes the lowest free name, as KubeCoder's do, a name freed
when its session ends or its environment restarts or loses its pod, so that a
name may come back holding another conversation; the fake numbers its names
from `claude-1`, where KubeCoder's first is `claude`. A session's conversation
is the one its create resumed, else the first its lines name. Its title is the
worker's, in Claude Code's order: one a test sets, standing for a title set or
generated, then the last prompt it was sent as Claude Code records it, then its
name. Claude Code records a prompt whole, and one that opens with a slash
command as the command, a space and the rest, its lines joined and cut at 200
UTF-16 units with "…".

Simplifications of the real controller: a session keeps the first conversation
it is bound to, where the worker takes the last id a turn's stream reports, so
no suite meets a conversation bound anew; a title reads the prompts the session
itself was sent, never its conversation's before a resume, and no summary or first
prompt; an environment that is not `running` holds no headless session;
`wait=settled` is `wait=ready`, since no setup runs here; the
create and the reset answer at once, taking no `wait`; a restart goes from
`running` to `starting`, with no `stopped` between, and validates no manifest; a
stop's and a delete's teardown end as they are answered, the pod gone with them;
the node's cap is set as the slots held at a test's word, and one environment's
bring-up may be refused whatever the count; a timer is a run a test names, with
no schedule. An environment's `/work` holds files alone, with no link, shared
repo or mode, a folder there while a file is under it, and its path is
normalised before it is checked; a write takes no `expectedSha256`, and a
write or a delete is refused while the environment reads `provisioning` or
`starting`, a bring-up under way, or `deleting`; a reset clears the tree, and a bring-up clones nothing
into it. A primary's URL is on the fake's own clone host, `CLONE_HOST`, and an
extra's `ref` is null. A box's roots on that tree are its cwd and its writable folders:
`$HOME` and `/tmp`, writable roots of every box, are off it, so a read-only cwd
meets no writable root but a listed folder. The usage reading is the one a
verb last set, with no poll behind it. A kill is the fake's stop, which takes no
time either. The reason is the newest error's detail, else the phrase a test
gives while the environment comes up. The profile is `default`, every service
`ready` with no termination, and every port given a URL an `http` one, `tcp`
without. The search matches where each word of the query begins the owner or
the name, with no typo allowed, every match at a distance of 0; the fake serves
the search alone, never the namespaces' whole list.
"""

from __future__ import annotations

import hashlib
import itertools
import json
import posixpath
import re
import secrets
import socket
import threading
import time
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from functools import partial
from typing import (
    TYPE_CHECKING,
    Annotated,
    Any,
    Literal,
    NotRequired,
    TypedDict,
    get_args,
)

from pydantic import (
    AfterValidator,
    AwareDatetime,
    NonNegativeInt,
    ValidationError,
    validate_call,
)
from werkzeug.exceptions import HTTPException
from werkzeug.routing import Map, Rule
from werkzeug.wrappers import Request, Response

from app.services.controller_client import (
    CONTENT_SHA256_HEADER,
    FILE_SIZE_CAP,
    LISTING_PAGE_CAP,
    WAIT_HEADER,
    WAIT_MS_CAP,
    EnvironmentStatus,
    HeadlessStatus,
)

if TYPE_CHECKING:
    from _typeshed.wsgi import StartResponse, WSGIEnvironment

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

_ENVIRONMENT_FIELDS = {"repo", "managed", "name"}

_RESERVED_ENV_PREFIX = "KUBECODER_"
"""The environment's own variables: no create's `env` names one."""

_NO_SANDBOX_PROFILE = (
    "sandboxing is not enabled for this environment: its pod was composed "
    "without controllerConfig.sandboxAppArmorProfile; restart the environment "
    "once that key is set"
)
"""The worker's title of a boxed create on a pod without the sandbox profile."""

_NAME_MAX = 64

_LAST_PROMPT_MAX = 200
"""The UTF-16 code units of a slash command's last prompt past which Claude
Code cuts it."""

_WORK = "/work"

_BRINGING_UP: tuple[EnvironmentStatus, ...] = ("provisioning", "starting")
"""The statuses of an environment whose bring-up is under way: its tree takes
no write."""

_SLOT_HOLDING: tuple[EnvironmentStatus, ...] = ("provisioning", "starting", "running")
"""The statuses in which an environment holds a slot on its node, as one with a
pod does whatever its status."""

_AT_REST: tuple[EnvironmentStatus, ...] = ("running", "error", "stopped", "deleting")
"""The statuses that end a wait: there, or none coming without a new op."""

_RECENT_CAP = 10
"""The most repositories the controller's recent ones hold."""

_SEARCH_HOLD_SECONDS = 30
"""How long a held search waits for its release before it answers anyway:
the controller client's call timeout, past which no caller hears it."""


class ExtraRepo(TypedDict):
    """A repository an environment's `.kubecoder/config.yaml` lists beside its
    own, as the controller's `repos` gives it."""

    url: str
    """As the file writes it."""
    dir: str
    """The checkout's absolute folder in the pod, under `/work`."""
    shared: bool


class Issue(TypedDict):
    """An entry of an environment's `issues`, as a test gives it."""

    severity: Literal["error", "warning"]
    title: str
    detail: NotRequired[str | None]
    time: NotRequired[AwareDatetime | None]
    """When it was recorded; none for one derived afresh at each read."""


class Step(TypedDict):
    """A step of the setup the worker runs in a new pod, as a test gives it."""

    command: str
    status: Literal["running", "succeeded", "failed", "skipped"]
    output_tail: NotRequired[str]


class Port(TypedDict):
    """A port an environment exposes, as a test gives it: an `http` one with
    its `url`, a `tcp` one without."""

    port: int
    url: NotRequired[str | None]


class NamedPort(Port):
    """A port an environment's own repository exposes."""

    name: str


class Service(TypedDict):
    """A service of an environment's pod, by the ports it exposes."""

    name: str
    exposed_ports: list[Port]


class ComposedImage(TypedDict):
    """An image of a pod, named by what carries it there, as the drift route
    lists it."""

    kind: Literal["container", "image-volume"]
    name: str
    image: str


CLONE_HOST = "https://clone.example"
"""The host the fake's environments clone their own repository from: an
environment's primary is listed as `<CLONE_HOST>/<owner>/<Name>.git`."""

CLIENT_NAME = "pilot"
"""The named client the fake's one credential authenticates as: what a managed
create records as the environment's `managedBy`."""

_KEEPALIVE = b": keepalive\n\n"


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
}
"""The usage reading of a controller whose first poll has not answered."""

_INGRESS_PAGE = (
    "<html><head><title>502 Bad Gateway</title></head>"
    "<body><center><h1>502 Bad Gateway</h1></center></body></html>"
)


class FakeControllerProblem(Exception):
    """A problem+json answer of the fake's; a verb called in process raises it."""

    def __init__(
        self, status: int, problem_type: str, title: str, detail: str | None = None
    ) -> None:
        super().__init__(f"{status} {problem_type}: {title}")
        self.status = status
        self.problem_type = problem_type
        self.title = title
        self.detail = detail

    def response(self) -> Response:
        body: dict[str, Any] = {
            "type": self.problem_type,
            "title": self.title,
            "status": self.status,
        }
        if self.detail is not None:
            body["detail"] = self.detail
        return Response(
            _compact(body),
            status=self.status,
            content_type="application/problem+json",
        )


@dataclass(eq=False)
class FakeEnvironment:
    env_id: str
    name: str | None
    repo: str
    status: EnvironmentStatus
    exempt: bool
    restart_count: int = 0
    restart_reason: str | None = None
    settles_to: EnvironmentStatus | None = "running"
    """What a start or a reset brings it to at once; None leaves it `starting`."""
    settle_issue: Issue | None = None
    """The issue a bring-up that settles records there."""
    managed_by: str | None = None
    resets: int = 0
    """How many resets cleared its folder."""
    unreachable: bool = False
    capped: bool = False
    unprojectable: bool = False
    unreadable: bool = False
    served_status: str | None = None
    """The status it is reported in, in place of `status`: one Pilot may not
    know."""
    sandbox_profile: bool = True
    """Whether its pod was composed with the sandbox AppArmor profile, which a
    boxed create needs."""
    pod_started_at: datetime | None = None
    """Its pod's `startedAt`; None while it has no pod, `stopped`."""
    files: dict[str, bytes] = field(default_factory=dict)
    """Its `/work`: each file's bytes by its absolute path."""
    mode: str = "normal"
    """The mode its pod was composed in: one Pilot may not know."""
    setup_running: bool = False
    """A setup step of its pod is under way."""
    last_use: datetime | None = None
    """The last use KubeCoder recorded; None while none is."""
    in_use: bool = False
    """A window, an SSH session or a Claude turn is in it now: its last use
    reads the read's own instant."""
    stale: list[ComposedImage] = field(default_factory=list)
    """Its pod's images whose tag moved on, until the pod is gone."""
    unchecked: list[ComposedImage] = field(default_factory=list)
    """Its pod's images whose tag got no answer, until the pod is gone."""
    extras: list[ExtraRepo] = field(default_factory=list)
    """The repositories its `config.yaml` lists beside its own, in its order;
    listed while its mode is not `recovery`."""
    reason: str | None = None
    """The controller's phrase while it comes up, served as its reason while
    it is `provisioning` or `starting` with no error issue, until it leaves
    them."""
    issues: list[Issue] = field(default_factory=list)
    """Its `issues`, which each bring-up clears as it begins."""
    setup_steps: list[Step] = field(default_factory=list)
    """The steps of its pod's setup, served while it runs, until a new pod."""
    ports: list[NamedPort] = field(default_factory=list)
    services: list[Service] = field(default_factory=list)
    """Its ports and its services', served while its mode is not `recovery`."""
    cwds: list[str] | None = None
    configured_cwd: str | None = None
    """The folders its launch-folder read answers, in KubeCoder's display form,
    and the configured one; None for its own repository's folder alone."""

    @property
    def holds_slot(self) -> bool:
        """Whether it counts against its node's cap: not exempt, and coming
        up, running or holding a pod."""
        return not self.exempt and (
            self.status in _SLOT_HOLDING or self.pod_started_at is not None
        )

    def holds_folder(self, path: str) -> bool:
        """Whether `path`, normalised, is a folder: `/work`, or one a file is under."""
        return path == _WORK or any(key.startswith(f"{path}/") for key in self.files)

    def to_json(self) -> dict[str, Any]:
        running = self.status == "running"
        pod = None
        if self.pod_started_at is not None:
            pod = {
                "phase": "Running" if running else "Pending",
                "ready": running,
                "startedAt": self.pod_started_at.strftime("%Y-%m-%dT%H:%M:%SZ"),
                "restartCount": self.restart_count,
                "restartReason": self.restart_reason,
                "restartExitCode": None,
            }
        last_use = datetime.now(UTC) if self.in_use else self.last_use
        recovery = self.mode == "recovery"
        ref = None if recovery else "main"
        primary = {
            "url": f"{CLONE_HOST}/{self.repo}.git",
            "dir": f"{_WORK}/{self.own_folder}",
            "shared": False,
            "ref": ref,
        }
        extras = [] if recovery else self.extras
        return {
            "envId": self.env_id,
            "name": self.name,
            "managedBy": self.managed_by,
            "repo": self.repo,
            "ref": ref,
            "repos": [primary, *({**extra, "ref": None} for extra in extras)],
            "profile": "default",
            "status": self.served_status or self.status,
            "mode": self.mode,
            "statusReason": self.status_reason,
            "pod": pod,
            "setup": _setup(self.setup_steps) if running else None,
            "setupRunning": self.setup_running,
            "issues": [_issue(issue) for issue in self.issues],
            "capabilities": {"capacityExempt": {"enabled": self.exempt}},
            "services": [] if recovery else [_service(s) for s in self.services],
            "ports": [] if recovery else [_port(port) for port in self.ports],
            "lastEnvActivity": None if last_use is None else _utc_second(last_use),
        }

    @property
    def own_folder(self) -> str:
        """Its own repository's folder, relative to `/work`: the repository's name."""
        return self.repo.partition("/")[2]

    @property
    def status_reason(self) -> str | None:
        """The newest error issue's detail, else the phrase while it comes up."""
        errors = [issue for issue in self.issues if issue["severity"] == "error"]
        if errors:
            return errors[-1].get("detail")
        return self.reason if self.status in _BRINGING_UP else None


@dataclass(eq=False)
class FakeTimer:
    """A timer of a project, which a test names by a run of it."""

    timer_id: str
    repo: str
    created_at: datetime
    running: dict[str, Any] | None = None
    """Its run in flight, as the controller's `running` reads it."""

    def to_json(self) -> dict[str, Any]:
        return {
            "timerId": self.timer_id,
            "repo": self.repo,
            "title": "An example timer",
            "prompt": "An example prompt.",
            "at": None,
            "cron": "0 3 * * *",
            "timezone": "UTC",
            "model": None,
            "reasoningEffort": None,
            "createdAt": _utc_second(self.created_at),
            "nextRunAt": None,
            "lastScheduledFor": None,
            "running": self.running,
            "lastSuccess": None,
            "lastFailure": None,
            "lastForcedStop": None,
            "failedRuns": None,
            "retryAt": None,
            "inError": False,
        }


@dataclass(eq=False)
class FakeSession:
    """A headless session, its raw file as `lines`: each line with the file's
    byte offset after it."""

    env_id: str
    name: str
    cwd: str
    session_id: str
    status: HeadlessStatus = "idle"
    turn: int = 0
    size: int = 0
    lines: list[tuple[int, str]] = field(default_factory=list)
    log: list[str] = field(default_factory=list)
    result: dict[str, Any] | None = None
    """The last turn's result frame, held until the next send."""
    create_body: dict[str, Any] = field(default_factory=dict)
    """The headless create's body as it came: its `env` and `mcpConfig`
    among it."""
    box: tuple[str, ...] | None = None
    """The roots of its box on its environment's tree, which every turn's spawn
    rebuilds the box from; None for a session with no box."""
    served_state: str = "running"
    served_mode: str = "headless"
    """The state and the mode its view reports: ones Pilot may not know."""
    prompts: list[str] = field(default_factory=list)
    """The messages it was sent, in order."""
    set_title: str | None = None
    """A title a test set, standing for one Claude Code set or generated."""

    @property
    def title(self) -> str:
        """The worker's title: a title set, else the last prompt as Claude
        Code records it (`_last_prompt`), else its name."""
        if self.set_title:
            return self.set_title
        if self.prompts and self.prompts[-1]:
            return _last_prompt(self.prompts[-1])
        return self.name

    def snapshot(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "title": self.title,
            "mode": "headless",
            "cwd": self.cwd,
            "lastActivityAt": "2026-01-01T00:00:00Z",
            "attached": None,
            "status": self.status,
            "turn": self.turn,
            "sessionId": self.session_id,
            "agent": None,
            "model": None,
        }

    def view(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "title": self.title,
            "state": self.served_state,
            "mode": self.served_mode,
            "cwd": self.cwd,
            "lastActivityAt": "2026-01-01T00:00:00Z",
            "working": self.status in ("busy", "interrupting"),
            "sessionId": self.session_id,
        }


@dataclass(eq=False)
class _Subscriber:
    frames: list[bytes] = field(default_factory=list)
    usage: bytes | None = None
    """The usage channel's one slot, latest-wins, sent ahead of `frames`."""


_ROUTES = Map(
    [
        Rule("/readyz", endpoint="readyz", methods=["GET"]),
        Rule("/stream", endpoint="fleet_stream", methods=["GET"]),
        Rule("/usage", endpoint="usage", methods=["GET"]),
        Rule("/timers", endpoint="list_timers", methods=["GET"]),
        Rule("/repos", endpoint="search_repositories", methods=["GET"]),
        Rule("/repos/recent", endpoint="recent_repositories", methods=["GET"]),
        Rule("/environments", endpoint="list_environments", methods=["GET"]),
        Rule("/environments", endpoint="create_environment", methods=["POST"]),
        Rule("/environments/<env_id>", endpoint="get_environment", methods=["GET"]),
        Rule(
            "/environments/<env_id>", endpoint="delete_environment", methods=["DELETE"]
        ),
        Rule("/environments/<env_id>/start", endpoint="start", methods=["POST"]),
        Rule("/environments/<env_id>/stop", endpoint="stop", methods=["POST"]),
        Rule("/environments/<env_id>/kill", endpoint="kill", methods=["POST"]),
        Rule(
            "/environments/<env_id>/restart",
            endpoint="restart_environment",
            methods=["POST"],
        ),
        Rule(
            "/environments/<env_id>/image-drift",
            endpoint="image_drift",
            methods=["GET"],
        ),
        Rule(
            "/environments/<env_id>/reset",
            endpoint="reset_environment",
            methods=["POST"],
        ),
        Rule("/environments/<env_id>/rename", endpoint="rename", methods=["POST"]),
        Rule("/environments/<env_id>/file", endpoint="read_file", methods=["GET"]),
        Rule("/environments/<env_id>/file", endpoint="write_file", methods=["PUT"]),
        Rule("/environments/<env_id>/file", endpoint="delete_file", methods=["DELETE"]),
        Rule("/environments/<env_id>/files", endpoint="list_files", methods=["GET"]),
        Rule(
            "/environments/<env_id>/sessions",
            endpoint="list_sessions",
            methods=["GET"],
        ),
        Rule(
            "/environments/<env_id>/sessions/cwds",
            endpoint="launch_folders",
            methods=["GET"],
        ),
        Rule(
            "/environments/<env_id>/sessions/headless",
            endpoint="create_session",
            methods=["POST"],
        ),
        Rule(
            "/environments/<env_id>/sessions/<name>",
            endpoint="get_session",
            methods=["GET"],
        ),
        Rule(
            "/environments/<env_id>/sessions/<name>",
            endpoint="end_session",
            methods=["DELETE"],
        ),
        Rule(
            "/environments/<env_id>/sessions/headless/<name>/messages",
            endpoint="send",
            methods=["POST"],
        ),
        Rule(
            "/environments/<env_id>/sessions/headless/<name>/interrupt",
            endpoint="interrupt",
            methods=["POST"],
        ),
        Rule(
            "/environments/<env_id>/sessions/headless/<name>/response",
            endpoint="response",
            methods=["GET"],
        ),
        Rule(
            "/environments/<env_id>/sessions/headless/<name>/log",
            endpoint="log",
            methods=["GET"],
        ),
        Rule("/fake/<verb>", endpoint="verb", methods=["POST"]),
    ]
)


class FakeController:
    """The controller, with the environments and sessions a test gives it.

    `calls` is every controller call it answered, `METHOD /path?query`, in order.
    """

    def __init__(self, token: str, keepalive_seconds: float = 20.0) -> None:
        self._token = token
        self._keepalive = keepalive_seconds
        self._changed = threading.Condition()
        self._environments: dict[str, FakeEnvironment] = {}
        self._sessions: dict[tuple[str, str], FakeSession] = {}
        self._subscribers: list[_Subscriber] = []
        self._drops = 0
        self._closed = False
        self._unanswered: Unanswered | None = None
        self._max_environments: int | None = None
        self._no_limit = False
        self._unlisted_owners: set[str] = set()
        self._exempt_repositories: set[str] = set()
        self._timers: dict[str, FakeTimer] = {}
        self._repositories: list[str] = []
        self._recent: list[str] = []
        self._github_unreachable = False
        self._held_searches: set[str] = set()
        self._creates_settle_to: EnvironmentStatus | None = "running"
        self._last_pod_started_at = datetime.min.replace(tzinfo=UTC)
        self._usage = dict(_NO_READING_YET)
        # The endpoint's, which a restart of the controller leaves as they are.
        self._window_resets: dict[str, str] = {}
        self.calls: list[str] = []
        self._endpoints: dict[str, Callable[..., Response]] = {
            "readyz": self._readyz,
            "fleet_stream": self._fleet_stream,
            "usage": self._usage_reading,
            "list_timers": self._list_timers,
            "search_repositories": self._search_repositories,
            "recent_repositories": self._recent_repositories,
            "list_environments": self._list_environments,
            "create_environment": self._create_environment,
            "get_environment": self._get_environment,
            "delete_environment": self._delete_environment,
            "start": self._start,
            "stop": self._stop,
            "kill": self._kill,
            "restart_environment": self._restart_environment,
            "image_drift": self._image_drift,
            "reset_environment": self._reset_environment,
            "rename": self._rename,
            "read_file": self._read_file,
            "write_file": self._write_file,
            "delete_file": self._delete_file,
            "list_files": self._list_files,
            "list_sessions": self._list_sessions,
            "launch_folders": self._launch_folders,
            "create_session": self._create_session,
            "get_session": self._get_session,
            "end_session": self._end_session,
            "send": self._send,
            "interrupt": self._interrupt,
            "response": self._response,
            "log": self._log,
            "verb": self._verb,
        }
        self._verbs: dict[str, Callable[..., Any]] = {
            "add-environment": self.add_environment,
            "set-extras": self.set_extras,
            "remove-environment": self.remove_environment,
            "set-status": self.set_status,
            "set-exempt": self.set_exempt,
            "set-mode": self.set_mode,
            "setup-running": self.setup_running,
            "setup-steps": self.setup_steps,
            "set-reason": self.set_reason,
            "add-issue": self.add_issue,
            "set-ports": self.set_ports,
            "set-folders": self.set_folders,
            "repositories": self.repositories,
            "recent-repositories": self.recent_repositories,
            "github-unreachable": self.github_unreachable,
            "hold-search": self.hold_search,
            "last-use": self.last_use,
            "image-drift": self.image_drift,
            "exempt-repository": self.exempt_repository,
            "timer-run": self.timer_run,
            "settle-starts": self.settle_starts,
            "settle-creates": self.settle_creates,
            "restart": self.restart,
            "recreate-pod": self.recreate_pod,
            "unreachable": self.unreachable,
            "outage": self.outage,
            "capped": self.capped,
            "no-limit": self.no_limit,
            "not-whitelisted": self.not_whitelisted,
            "unprojectable": self.unprojectable,
            "unreadable": self.unreadable,
            "serve-status": self.serve_status,
            "serve-session": self.serve_session,
            "no-sandbox-profile": self.no_sandbox_profile,
            "put-file": self.put_file,
            "file-text": self.file_text,
            "remove-file": self.remove_file,
            "session-env": self.session_env,
            "busy": self.busy,
            "title-session": self.title_session,
            "play": self.play,
            "finish": self.finish,
            "write-log": self.write_log,
            "publish-state": self.publish_state,
            "publish-sessions": self.publish_sessions,
            "drop-streams": self.drop_streams,
            "usage": self.usage,
            "usage-stale": self.usage_stale,
            "controller-restarted": self.controller_restarted,
            "reset": self.reset,
        }

    def __call__(
        self, environ: WSGIEnvironment, start_response: StartResponse
    ) -> Iterable[bytes]:
        response = self._respond(Request(environ))
        return response(environ, start_response)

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
        its read and its file routes are `503 environment-unreadable`."""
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
    ) -> None:
        """The poll got an answer, taken at `taken_at`, now by default: the
        reading fresh, with each window given a share, a window given none
        left out, and after them each of `other_windows`, a code Pilot may not
        know, with its share. A window resets at the time given, else at the
        one the last answer served it with, a restart of the controller's
        between, else its length past `taken_at`. A `usage` frame goes out
        unless only `takenAt` moved."""
        taken = (taken_at or datetime.now(UTC)).astimezone(UTC).replace(microsecond=0)
        given: dict[str, tuple[float | None, datetime | None]] = {
            "five_hour": (five_hour, five_hour_resets_at),
            "seven_day": (seven_day, seven_day_resets_at),
        }
        given.update(
            (code, (share, None)) for code, share in (other_windows or {}).items()
        )
        with self._changed:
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
                }
            )

    @validate_call
    def usage_stale(self, reason: StaleCause = "token-expired") -> None:
        """The latest poll got no answer, for `reason`: the reading stale, its
        `takenAt` and windows the last answer's, none before the first."""
        with self._changed:
            self._set_usage({**self._usage, "stale": True, "staleReason": reason})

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
        held, how creates settle and the usage reading; drop every stream."""
        with self._changed:
            self._usage = dict(_NO_READING_YET)
            self._window_resets = {}
            self._unanswered = None
            self._repositories = []
            self._recent = []
            self._github_unreachable = False
            self._held_searches.clear()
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

    # -- HTTP -----------------------------------------------------------------

    def _respond(self, request: Request) -> Response:
        adapter = _ROUTES.bind_to_environ(request.environ)
        try:
            endpoint, arguments = adapter.match()
        except HTTPException as error:
            # The controller's router answers a path or method it has no route
            # for itself, with no problem type.
            return Response(
                json.dumps({"detail": error.name}),
                status=error.code,
                content_type="application/json",
            )
        if endpoint != "verb":
            with self._changed:
                unanswered = self._unanswered
            if unanswered is not None:
                return _unanswered(request, unanswered)
        try:
            if endpoint not in ("readyz", "verb"):
                with self._changed:
                    path = request.full_path.removesuffix("?")
                    self.calls.append(f"{request.method} {path}")
                if request.headers.get("Authorization") != f"Bearer {self._token}":
                    raise FakeControllerProblem(
                        401,
                        "unauthenticated",
                        "the bearer is not a client's credential",
                    )
            return self._endpoints[endpoint](request, **arguments)
        except FakeControllerProblem as problem:
            return problem.response()

    def _readyz(self, request: Request) -> Response:
        return _json({"status": "ok", "checks": {}})

    def _verb(self, request: Request, verb: str) -> Response:
        method = self._verbs.get(verb)
        if method is None:
            raise FakeControllerProblem(
                404, "not-found", f"the fake has no verb {verb}"
            )
        arguments = request.get_json(silent=True) or {}
        if not isinstance(arguments, dict):
            raise FakeControllerProblem(
                422, "validation-error", "a verb's body is its keyword arguments"
            )
        try:
            answer = method(**arguments)
        except ValidationError as error:
            raise FakeControllerProblem(422, "validation-error", str(error)) from error
        if answer is None:
            return Response(status=204)
        return _json(answer)

    def _list_environments(self, request: Request) -> Response:
        """The filters combine; `unprojectable` ignores them."""
        status = request.args.get("status")
        if status is not None and status not in get_args(EnvironmentStatus):
            raise FakeControllerProblem(422, "validation-error", f"status={status}")
        repo = request.args.get("repo")
        manager = request.args.get("managedBy")
        if manager is not None:
            manager = manager.strip().lower()
        with self._changed:
            environments = self._environments.values()
            items = [
                e.to_json()
                for e in environments
                if not e.unprojectable
                and status in (None, e.status)
                and repo in (None, e.repo)
                and manager in (None, e.managed_by)
            ]
            unprojectable = [e.env_id for e in environments if e.unprojectable]
        return _json({"items": items, "unprojectable": unprojectable})

    def _create_environment(self, request: Request) -> Response:
        """The controller's synchronous checks, in its order, each refusing
        with no environment created."""
        body = request.get_json(silent=True)
        if not isinstance(body, dict):
            raise FakeControllerProblem(
                422, "validation-error", "the body is an object"
            )
        unknown = set(body) - _ENVIRONMENT_FIELDS
        if unknown:
            raise FakeControllerProblem(
                422, "validation-error", f"unknown fields {sorted(unknown)}"
            )
        repo = body.get("repo")
        managed = body.get("managed", False)
        name = body.get("name")
        if (
            not isinstance(repo, str)
            or not isinstance(managed, bool)
            or not isinstance(name, str | None)
        ):
            raise FakeControllerProblem(
                422,
                "validation-error",
                "repo is a string, managed a boolean, name a string or null",
            )
        owner, _, project = repo.partition("/")
        if not owner or not project or "/" in project:
            raise FakeControllerProblem(
                422, "validation-error", f"repo {repo!r} is not owner/Name"
            )
        label = None if name is None else _display_name(name)
        with self._changed:
            if owner.casefold() in self._unlisted_owners:
                raise FakeControllerProblem(
                    403,
                    "namespace-not-whitelisted",
                    f"namespace {owner!r} is not whitelisted",
                )
            env_id = self._new_env_id(repo)
            if label is not None:
                self._require_unique_label(env_id, label)
            if self._no_limit or self._at_cap(None):
                raise self._admission_blocked()
            environment = FakeEnvironment(
                env_id,
                label,
                repo,
                "provisioning",
                exempt=False,
                settles_to=self._creates_settle_to,
                managed_by=CLIENT_NAME if managed else None,
            )
            self._environments[env_id] = environment
            self._publish(self._state_frame(environment))
            self._recent = [repo, *(r for r in self._recent if r != repo)][:_RECENT_CAP]
            created = environment.to_json()
            environment.exempt = repo.casefold() in self._exempt_repositories
            if environment.settles_to is not None:
                self._set_status(environment, environment.settles_to)
        response = _json(created, 202)
        response.headers["Location"] = f"/environments/{env_id}"
        return response

    def _delete_environment(self, request: Request, env_id: str) -> Response:
        with self._changed:
            environment = self._environment(env_id)
            self._set_status(environment, "deleting")
            body = environment.to_json()
            self._remove(environment)
        return _json(body, 202)

    def _reset_environment(self, request: Request, env_id: str) -> Response:
        """A stopped environment's folder cleared and its bring-up run again,
        ending in a running pod as a start does."""
        with self._changed:
            environment = self._environment(env_id)
            if environment.status != "stopped":
                raise FakeControllerProblem(
                    409,
                    "conflict",
                    f"{env_id} is {environment.status}: it must be stopped to reset",
                )
            if self._blocked(environment):
                raise self._admission_blocked()
            environment.resets += 1
            environment.files.clear()
            body = self._bring_up(environment)
        return _json(body, 202)

    def _rename(self, request: Request, env_id: str) -> Response:
        body = request.get_json(silent=True)
        if (
            not isinstance(body, dict)
            or set(body) != {"name"}
            or not isinstance(body["name"], str)
        ):
            raise FakeControllerProblem(
                422, "validation-error", "the body is {name: string}"
            )
        label = _display_name(body["name"])
        with self._changed:
            environment = self._environment(env_id)
            if environment.status == "deleting":
                raise FakeControllerProblem(409, "conflict", f"{env_id} is deleting")
            if label is not None:
                self._require_unique_label(env_id, label)
            environment.name = label
            self._publish(self._state_frame(environment))
            renamed = environment.to_json()
        return _json(renamed)

    def _get_environment(self, request: Request, env_id: str) -> Response:
        wait = request.args.get("wait", "none")
        if wait not in ("none", "ready", "settled"):
            raise FakeControllerProblem(422, "validation-error", f"wait={wait}")
        with self._changed:
            environment = self._readable(env_id)
            if wait != "none":
                wait_ms = min(
                    request.args.get("waitMs", 900_000, type=int), WAIT_MS_CAP
                )
                self._changed.wait_for(
                    lambda: self._closed or environment.status in _AT_REST,
                    timeout=wait_ms / 1000,
                )
            body = environment.to_json()
        return _json(body)

    def _start(self, request: Request, env_id: str) -> Response:
        with self._changed:
            environment = self._environment(env_id)
            if environment.status == "deleting":
                raise FakeControllerProblem(409, "conflict", f"{env_id} is deleting")
            if environment.status == "running":
                return _json(environment.to_json())
            if self._blocked(environment):
                raise self._admission_blocked()
            body = self._bring_up(environment)
        return _json(body, 202)

    def _stop(self, request: Request, env_id: str) -> Response:
        return self._halt(env_id)

    def _kill(self, request: Request, env_id: str) -> Response:
        """A stop whose pod goes at once: the fake's stop takes no time either."""
        return self._halt(env_id)

    def _halt(self, env_id: str) -> Response:
        """A stop or a kill: from any status but `deleting`, the error issues
        dropped and the warnings kept."""
        with self._changed:
            environment = self._environment(env_id)
            if environment.status == "deleting":
                raise FakeControllerProblem(409, "conflict", f"{env_id} is deleting")
            if environment.status == "stopped":
                return _json(environment.to_json())
            environment.issues = [
                issue for issue in environment.issues if issue["severity"] != "error"
            ]
            self._set_status(environment, "stopping")
            body = environment.to_json()
            self._set_status(environment, "stopped")
        return _json(body, 202)

    def _restart_environment(self, request: Request, env_id: str) -> Response:
        """A running environment onto a new pod, refused before its stop; held
        with `wait` until that pod's bring-up is there or comes to rest."""
        wait = request.args.get("wait", "none")
        if wait not in ("none", "ready", "settled"):
            raise FakeControllerProblem(422, "validation-error", f"wait={wait}")
        with self._changed:
            environment = self._environment(env_id)
            if environment.status != "running":
                raise FakeControllerProblem(
                    409, "conflict", f"{env_id} is {environment.status}, not running"
                )
            if self._blocked(environment):
                raise self._admission_blocked()
            # KubeCoder answers its start's snapshot: the issues cleared, still
            # `running` while the old pod goes.
            environment.issues = []
            snapshot = environment.to_json()
            self._new_pod(environment)
            self._bring_up(environment)
            if wait == "none":
                return _json(snapshot, 202)
            wait_ms = min(request.args.get("waitMs", 900_000, type=int), WAIT_MS_CAP)
            self._changed.wait_for(
                lambda: self._closed or environment.status in _AT_REST,
                timeout=wait_ms / 1000,
            )
            answered = environment.status in _AT_REST
            body = environment.to_json()
        response = _json(body, 202)
        response.headers[WAIT_HEADER] = "answered" if answered else "not-answered"
        return response

    def _image_drift(self, request: Request, env_id: str) -> Response:
        with self._changed:
            environment = self._readable(env_id)
            pod = environment.pod_started_at is not None
            drift = {
                "stale": list(environment.stale) if pod else [],
                "unchecked": list(environment.unchecked) if pod else [],
            }
        return _json(drift)

    def _list_timers(self, request: Request) -> Response:
        with self._changed:
            items = [timer.to_json() for timer in self._timers.values()]
        return _json({"items": items})

    def _search_repositories(self, request: Request) -> Response:
        """A repository matches where each word of the query begins its owner
        or its name, casefolded, at a distance of 0; a search held answers
        once it is released."""
        query = request.args.get("q")
        if query is None:
            raise FakeControllerProblem(
                422, "validation-error", "the fake serves the search alone"
            )
        words = query.casefold().split()
        with self._changed:
            self._changed.wait_for(
                lambda: self._closed or query not in self._held_searches,
                timeout=_SEARCH_HOLD_SECONDS,
            )
        if not words:
            return _json({"items": []})
        with self._changed:
            if self._github_unreachable:
                raise FakeControllerProblem(
                    502,
                    "github-unreachable",
                    "GitHub could not be reached",
                    "no whitelisted namespace could be enumerated",
                )
            repos = [
                repo
                for repo in self._repositories
                if repo.partition("/")[0].casefold() not in self._unlisted_owners
            ]
        items = [
            {**_repository(repo), "distance": 0}
            for repo in repos
            if all(
                any(part.casefold().startswith(word) for part in repo.split("/", 1))
                for word in words
            )
        ]
        return _json({"items": items})

    def _recent_repositories(self, request: Request) -> Response:
        with self._changed:
            items = [_repository(repo) for repo in self._recent]
        return _json({"items": items})

    def _read_file(self, request: Request, env_id: str) -> Response:
        raw = _path_argument(request)
        with self._changed:
            environment = self._readable(env_id)
            path = _pod_path(raw)
            data = environment.files.get(path)
            if data is None and environment.holds_folder(path):
                raise _not_a_file(raw)
        if data is None:
            raise _no_such_path(raw)
        if len(data) > FILE_SIZE_CAP:
            raise _too_large(raw)
        return _file_answer(data, data)

    def _write_file(self, request: Request, env_id: str) -> Response:
        raw = _path_argument(request)
        if "expectedSha256" in request.args:
            raise FakeControllerProblem(
                422, "validation-error", "the fake takes no expectedSha256"
            )
        data = request.get_data()
        if len(data) > FILE_SIZE_CAP:
            raise _too_large(raw)
        with self._changed:
            _store(self._settled(env_id), raw, data)
        return _file_answer(b"", data, 204)

    def _delete_file(self, request: Request, env_id: str) -> Response:
        raw = _path_argument(request)
        with self._changed:
            environment = self._settled(env_id)
            path = _pod_path(raw)
            if environment.holds_folder(path):
                raise _not_a_file(raw)
            if environment.files.pop(path, None) is None:
                raise _no_such_path(raw)
        return Response(status=204)

    def _list_files(self, request: Request, env_id: str) -> Response:
        raw = request.args.get("path", _WORK)
        offset = request.args.get("offset", 0, type=int)
        limit = request.args.get("limit", 100, type=int)
        if offset < 0 or not 1 <= limit <= LISTING_PAGE_CAP:
            raise FakeControllerProblem(
                422,
                "validation-error",
                f"offset is at least 0 and limit 1 to {LISTING_PAGE_CAP}",
            )
        with self._changed:
            environment = self._readable(env_id)
            path = _pod_path(raw)
            if path in environment.files:
                raise FakeControllerProblem(
                    409, "not-a-directory", f"{raw!r} is not a directory"
                )
            if not environment.holds_folder(path):
                raise _no_such_path(raw)
            prefix = f"{path}/"
            folders: set[str] = set()
            files: set[str] = set()
            for key in environment.files:
                if key.startswith(prefix):
                    name, _, rest = key.removeprefix(prefix).partition("/")
                    (folders if rest else files).add(name)
        entries = [
            {"path": f"{prefix}{name}/", "isDirectory": True}
            for name in sorted(folders, key=_name_order)
        ] + [
            {"path": f"{prefix}{name}", "isDirectory": False}
            for name in sorted(files, key=_name_order)
        ]
        return _json(
            {
                "files": entries[offset : offset + limit],
                "totalCount": len(entries),
                "limitHit": offset + limit < len(entries),
            }
        )

    def _list_sessions(self, request: Request, env_id: str) -> Response:
        with self._changed:
            self._gate(env_id)
            views = [s.view() for s in self._sessions.values() if s.env_id == env_id]
        return _json({"sessions": views})

    def _launch_folders(self, request: Request, env_id: str) -> Response:
        with self._changed:
            environment = self._gate(env_id)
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
        """A stopped environment has no pod, and one leaving `stopped` a new one."""
        if status == "stopped":
            environment.pod_started_at = None
            environment.stale, environment.unchecked = [], []
        elif environment.pod_started_at is None:
            self._new_pod(environment)
        environment.status = status
        if status not in _BRINGING_UP:
            environment.reason = None
        if status != "running":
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

    def _set_usage(self, reading: dict[str, Any]) -> None:
        """Hold the reading; each subscriber's slot takes it when anything but
        its `takenAt` changed."""
        before, self._usage = self._usage, reading
        if {**before, "takenAt": None} == {**reading, "takenAt": None}:
            return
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


def _setup(steps: list[Step]) -> dict[str, Any]:
    """The setup as the controller writes it: failed once a step failed, else
    running while one runs."""
    statuses = {step["status"] for step in steps}
    overall = next(
        (status for status in ("failed", "running") if status in statuses),
        "succeeded",
    )
    return {
        "overall": overall,
        "steps": [
            {
                "name": f"setup-{number}",
                "command": step["command"],
                "status": step["status"],
                "outputTail": step.get("output_tail", ""),
            }
            for number, step in enumerate(steps, 1)
        ],
    }


def _issue(issue: Issue) -> dict[str, Any]:
    time = issue.get("time")
    return {
        "severity": issue["severity"],
        "title": issue["title"],
        "detail": issue.get("detail"),
        "time": None if time is None else _utc_second(time),
    }


def _exposed(port: Port) -> dict[str, Any]:
    url = port.get("url")
    return {"port": port["port"], "type": "tcp" if url is None else "http", "url": url}


def _port(port: NamedPort) -> dict[str, Any]:
    return {"name": port["name"], **_exposed(port)}


def _service(service: Service) -> dict[str, Any]:
    return {
        "name": service["name"],
        "state": "ready",
        "exposedPorts": [_exposed(port) for port in service["exposed_ports"]],
        "lastTermination": None,
    }


def _repository(repo: str) -> dict[str, Any]:
    namespace, _, name = repo.partition("/")
    return {
        "repo": repo,
        "namespace": namespace,
        "name": name,
        "description": None,
        "lastActivityAt": None,
    }


def _unanswered(request: Request, answer: Unanswered) -> Response:
    if answer == "ingress":
        return Response(_INGRESS_PAGE, status=502, content_type="text/html")
    # The connection shut, the server's write of this answer fails, and it
    # drops the connection with nothing sent.
    request.environ["werkzeug.socket"].shutdown(socket.SHUT_RDWR)
    return Response(status=204)


def _path_argument(request: Request) -> str:
    raw = request.args.get("path")
    if raw is None:
        raise FakeControllerProblem(422, "validation-error", "path is required")
    return raw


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


def _last_prompt(prompt: str) -> str:
    """`prompt` as Claude Code records the last prompt: whole; one that opens
    with a slash command as the command, a space and the rest trimmed, its
    lines joined with spaces and trimmed, then, past `_LAST_PROMPT_MAX` UTF-16
    code units, cut there, a character that would straddle the bound dropped,
    trimmed and ended with "…"."""
    if not prompt.startswith("/"):
        return prompt
    text = " ".join(part.strip() for part in prompt.split(maxsplit=1))
    text = text.replace("\n", " ").strip()
    units = 0
    for index, character in enumerate(text):
        units += 2 if ord(character) > 0xFFFF else 1
        if units > _LAST_PROMPT_MAX:
            return f"{text[:index].strip()}…"
    return text


def _quoted(text: str) -> str:
    """`text` as Go's `%q` writes it, as the worker's titles quote a path."""
    return json.dumps(text, ensure_ascii=False)


def _no_such_path(raw: str) -> FakeControllerProblem:
    return FakeControllerProblem(
        404, "not-found", f"no such file or directory: {raw!r}"
    )


def _not_a_file(raw: str) -> FakeControllerProblem:
    return FakeControllerProblem(
        409, "not-a-file", f"{raw!r} is not a regular file", "it is a directory"
    )


def _too_large(raw: str) -> FakeControllerProblem:
    return FakeControllerProblem(
        413,
        "file-too-large",
        f"{raw!r} is too large",
        f"the file surface reads and writes files of at most {FILE_SIZE_CAP} bytes",
    )


def _file_answer(body: bytes, data: bytes, status: int = 200) -> Response:
    """`body`, with the SHA-256 of `data` as the controller's header."""
    return Response(
        body,
        status=status,
        content_type="application/octet-stream",
        headers={CONTENT_SHA256_HEADER: hashlib.sha256(data).hexdigest()},
    )


def _conversation(line: str) -> str | None:
    """The conversation a raw line names; None for one that names none."""
    try:
        payload = json.loads(line)
    except ValueError:
        return None
    conversation = payload.get("session_id") if isinstance(payload, dict) else None
    return conversation if isinstance(conversation, str) and conversation else None


def _name_order(name: str) -> tuple[str, str]:
    """A listing's order within its folders and within its files: case-insensitive."""
    return name.casefold(), name


def _display_name(raw: str) -> str | None:
    """A display name as the controller stores it: trimmed, None when blank;
    `422` past 64 characters or with a control character."""
    name = raw.strip()
    if not name:
        return None
    if len(name) > _NAME_MAX or not name.isprintable():
        raise FakeControllerProblem(
            422,
            "validation-error",
            f"a display name is at most {_NAME_MAX} printable characters",
        )
    return name


def _compact(body: Any) -> str:
    """JSON as the controller and the worker write it, with no spaces."""
    return json.dumps(body, separators=(",", ":"))


def _json(body: Any, status: int = 200) -> Response:
    return Response(_compact(body), status=status, content_type="application/json")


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


def _utc_second(at: datetime) -> str:
    """A time as the controller writes it: UTC, to the whole second."""
    return at.astimezone(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _past(deadline: float | None) -> bool:
    return deadline is not None and time.perf_counter() >= deadline


def _until(deadline: float | None, keepalive: float) -> float:
    if deadline is None:
        return keepalive
    return max(0.0, min(keepalive, deadline - time.perf_counter()))
