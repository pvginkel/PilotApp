"""The fake controller's records: its environments, timers and headless
sessions, the problem+json it answers with, and the shapes a test gives an
environment (`FakeController`)."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Literal, NotRequired, TypedDict

from pydantic import AwareDatetime
from werkzeug.wrappers import Response

from app.agents.calls import EnvironmentStatus
from app.services.controller_session_shapes import HeadlessStatus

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
    editor_state: str = "none"
    """Its editor's state, `none` once it leaves `running`: one Pilot may not
    know."""
    editor_address: str | None = None
    editor_opens: str | None = None
    """Its editor's address and the path it opens, served while the editor's
    state is `running`."""
    editor_token: str | None = None
    """The token its editor's gate checks, kept until a reset gives another;
    None while its editor holds none yet."""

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
            "capabilities": {
                "capacityExempt": {"enabled": self.exempt},
                "editor": self._editor(),
            },
            "services": [] if recovery else [_service(s) for s in self.services],
            "ports": [] if recovery else [_port(port) for port in self.ports],
            "lastEnvActivity": None if last_use is None else _utc_second(last_use),
        }

    def _editor(self) -> dict[str, Any]:
        up = self.editor_state == "running"
        return {
            "state": self.editor_state,
            "address": self.editor_address if up else None,
            "basePath": f"/code/{self.env_id}",
            "opens": self.editor_opens if up else None,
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


def _compact(body: Any) -> str:
    """JSON as the controller and the worker write it, with no spaces."""
    return json.dumps(body, separators=(",", ":"))


def _utc_second(at: datetime) -> str:
    """A time as the controller writes it: UTC, to the whole second."""
    return at.astimezone(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")
