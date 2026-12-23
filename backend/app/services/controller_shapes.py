"""The KubeCoder controller's answers as Pilot reads them: the problems it
answers with, and the shapes of what it answers (`ControllerClient`)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError
from pydantic.alias_generators import to_camel

from app.core_exceptions import ExternalServiceException

EnvironmentStatus = Literal[
    "provisioning", "starting", "running", "stopping", "stopped", "deleting", "error"
]
HeadlessStatus = Literal["starting", "idle", "busy", "interrupting", "ended", "error"]
EnvironmentWait = Literal["ready", "settled"]
UsageWindowCode = Literal["five_hour", "seven_day"]


class ControllerProblemType(StrEnum):
    """The controller's problem types its callers switch on."""

    NOT_FOUND = "not-found"
    CONFLICT = "conflict"
    NAME_CONFLICT = "name-conflict"
    SESSION_BUSY = "session-busy"
    ADMISSION_BLOCKED = "admission-blocked"
    NAMESPACE_NOT_WHITELISTED = "namespace-not-whitelisted"
    VALIDATION_ERROR = "validation-error"
    CAPABILITY_UNAVAILABLE = "capability-unavailable"
    WORKER_UNREACHABLE = "worker-unreachable"
    ENVIRONMENT_UNREADABLE = "environment-unreadable"
    PATH_OUTSIDE_WORK = "path-outside-work"
    NOT_A_FILE = "not-a-file"
    NOT_A_DIRECTORY = "not-a-directory"
    FILE_TOO_LARGE = "file-too-large"
    GITHUB_UNREACHABLE = "github-unreachable"


_PROBLEM_STATUS = {
    ControllerProblemType.NOT_FOUND: 404,
    ControllerProblemType.CONFLICT: 409,
    ControllerProblemType.NAME_CONFLICT: 409,
    ControllerProblemType.SESSION_BUSY: 409,
    ControllerProblemType.ADMISSION_BLOCKED: 409,
    ControllerProblemType.NAMESPACE_NOT_WHITELISTED: 403,
    ControllerProblemType.VALIDATION_ERROR: 422,
    ControllerProblemType.CAPABILITY_UNAVAILABLE: 409,
    ControllerProblemType.WORKER_UNREACHABLE: 502,
    ControllerProblemType.ENVIRONMENT_UNREADABLE: 503,
    ControllerProblemType.PATH_OUTSIDE_WORK: 403,
    ControllerProblemType.NOT_A_FILE: 409,
    ControllerProblemType.NOT_A_DIRECTORY: 409,
    ControllerProblemType.FILE_TOO_LARGE: 413,
    ControllerProblemType.GITHUB_UNREACHABLE: 502,
}


class ControllerProblem(ExternalServiceException):
    """The controller answered with a problem its callers switch on.

    A request that lets it through is answered 502, as for any failing upstream.
    """

    def __init__(
        self,
        operation: str,
        problem_type: ControllerProblemType,
        title: str,
        detail: str | None = None,
        *,
        cause: str | None = None,
    ) -> None:
        """`cause` replaces the controller's answer as what went wrong, for a
        problem Pilot reads from an answer that is no problem."""
        self.problem_type = problem_type
        self.title = title
        self.detail = detail
        super().__init__(
            operation,
            cause
            or f"the controller answered {_PROBLEM_STATUS[problem_type]} "
            f"{problem_type}: {_reason(title, detail)}",
        )


class ControllerUnreachable(ExternalServiceException):
    """The controller did not answer: a connection error, a timeout, or a 5xx
    without its own problem+json, which an ingress in front of it writes. The
    call turned the outage on (review O2)."""


class _ControllerModel(BaseModel):
    """A shape of the controller's: camelCase on the wire, fields Pilot reads."""

    model_config = ConfigDict(
        alias_generator=to_camel, populate_by_name=True, extra="ignore", frozen=True
    )


class ControllerPod(_ControllerModel):
    started_at: datetime | None = None
    """When the pod started, the kubelet's stamp: one pod's identity, which a
    container's restart in it leaves as it is."""
    restart_count: int
    restart_reason: str | None = None


class _Enabled(_ControllerModel):
    enabled: bool


class EnvironmentEditor(_ControllerModel):
    """VS Code's web server in the environment, behind KubeCoder's gate. Its
    token is on no read."""

    state: str
    """`none` where the controller holds no status of the pod's worker,
    `starting`, `running` or `failed`."""
    address: str | None
    """`<pod IP>:<port>`, the gate's, reachable in the cluster alone; None
    unless `running`."""
    base_path: str
    """`/code/<env id>`, the path it serves under, in every status."""
    opens: str | None
    """The absolute path it opens for a page that names none, a folder or a
    `.code-workspace` file; None unless `running`."""


class _Capabilities(_ControllerModel):
    capacity_exempt: _Enabled
    editor: EnvironmentEditor


class DeclaredRepo(_ControllerModel):
    """A repository an environment declares: its primary, or an extra its
    `.kubecoder/config.yaml` lists."""

    url: str
    """The primary's on the deployment's clone host; an extra's as its
    `config.yaml` writes it."""
    dir: str
    """The checkout's absolute folder in the pod: `/work/<Name>` for the
    primary, `/work/<path>` for an extra, a shared one's where the pod mounts
    the project's clone."""
    shared: bool
    """The project's one clone, mounted into each of its environments; never
    the primary."""


class EnvironmentIssue(_ControllerModel):
    """An entry of the environment's one channel of errors and warnings: prose,
    with nothing to branch on but its severity."""

    severity: str
    """`error` where the environment cannot start, else `warning`."""
    title: str
    detail: str | None = None
    time: datetime | None = None
    """When it was recorded; None for one derived afresh at each read."""


class SetupStep(_ControllerModel):
    command: str
    status: str
    """`running`, `succeeded`, `failed` or `skipped`."""
    output_tail: str = ""
    """The end of its output, as the worker cut it."""


class SetupStatus(_ControllerModel):
    """The setup the worker runs in a new pod: advisory, it holds nothing back."""

    overall: str
    """`running`, `succeeded` or `failed`: `failed` once a step failed, while
    later steps may still run."""
    steps: list[SetupStep] = Field(default_factory=list)


class ExposedPort(_ControllerModel):
    port: int
    url: str | None = None
    """`http(s)://…` for an `http` or `https` port; None for one addressed as
    `host:port`."""


class ApplicationPort(ExposedPort):
    """A port the environment's own repository exposes."""

    name: str


class ServicePorts(_ControllerModel):
    """A service of the environment's pod, by the ports it exposes."""

    name: str
    exposed_ports: list[ExposedPort] = Field(default_factory=list)


class ReportedEnvironment(_ControllerModel):
    """An environment as the controller projects it, its status in the
    controller's words. The fleet stream and its connect's list give one in a
    status Pilot does not know as this alone, every other as a
    ControllerEnvironment."""

    env_id: str
    name: str | None = None
    managed_by: str | None = None
    """The client that manages it, recorded by a create with `managed: true`."""
    repo: str
    ref: str | None = None
    """The branch its manifest names; None in `recovery` mode."""
    repos: Annotated[list[DeclaredRepo], Field(min_length=1)]
    """Every repository it declares, its primary first, then its extras in
    their declared order; one with no readable manifest, in `recovery` mode
    among them, lists its primary alone. Read off the manifest on disk at each
    read, so after an edit it may list what the pod has not cloned yet."""
    profile: str
    """The profile it is composed on."""
    status: str
    mode: str
    """`normal`, its pod composed from its own `.kubecoder/config.yaml`, or
    `recovery`, from KubeCoder's floor where that file was refused; a stopped
    environment keeps the mode of its last bring-up."""
    status_reason: str | None = None
    """The controller's reason, in its words: the newest error issue's detail,
    else a phrase while it comes up, "Downloading <image>" or "Starting pod";
    None where it gives none, as for an error issue with no detail."""
    pod: ControllerPod | None = None
    setup: SetupStatus | None = None
    """None while the controller holds no status of the pod's worker: stopped,
    or not heard from yet."""
    setup_running: bool
    issues: list[EnvironmentIssue] = Field(default_factory=list)
    """A stop or a kill drops the errors and keeps the warnings."""
    capabilities: _Capabilities
    services: list[ServicePorts] = Field(default_factory=list)
    """The services the pod holds; empty in `recovery` mode."""
    ports: list[ApplicationPort] = Field(default_factory=list)
    """Empty in `recovery` mode."""
    last_env_activity: datetime | None
    """When the environment was last used: the read's own instant while a
    window, an SSH or SFTP session or a Claude turn is in it, else the newest
    use KubeCoder recorded; None while none is. A state frame carries it as of
    that frame, which moves only when use starts or ends: a read of it now is
    the list or the environment's own read."""

    @property
    def exempt(self) -> bool:
        """`capabilities.capacityExempt.enabled`: the environment stands outside
        its node's count (F73.1)."""
        return self.capabilities.capacity_exempt.enabled

    @property
    def editor(self) -> EnvironmentEditor:
        """`capabilities.editor` (F193.2)."""
        return self.capabilities.editor


class ControllerEnvironment(ReportedEnvironment):
    """An environment as the controller projects it, in a status Pilot knows."""

    status: EnvironmentStatus


_Environment = Annotated[
    ControllerEnvironment | ReportedEnvironment, Field(union_mode="left_to_right")
]
"""An environment in a status Pilot knows, else one in any other: a projection
that is neither fails the parse."""


class EnvironmentList(_ControllerModel):
    items: list[_Environment]
    unprojectable: list[str]
    """Environments still there that the controller could not describe."""


class ReportedSession(_ControllerModel):
    """A row of an environment's session set, its state and mode in the
    controller's words. A `sessions` frame gives one in a state or a mode Pilot
    does not know as this alone, every other as a SessionView."""

    name: str
    title: str
    state: str
    mode: str
    working: bool
    session_id: str | None = None


class SessionView(ReportedSession):
    """A row of an environment's session set, in a state and a mode Pilot
    knows: its list, and a `sessions` frame."""

    state: Literal["running", "stopped"]
    mode: Literal["interactive", "headless"]


class SessionSnapshot(_ControllerModel):
    """A session's status snapshot; the headless fields are null on an interactive one."""

    name: str
    title: str
    """The worker's display title: the session's transcript's, in Claude
    Code's own order, else its name; never empty."""
    mode: Literal["interactive", "headless"]
    status: HeadlessStatus | None = None
    turn: int | None = None
    session_id: str | None = None


class _SessionList(_ControllerModel):
    sessions: list[SessionView]


class _SessionLog(_ControllerModel):
    lines: list[str]


class HeadlessCreateRequest(_ControllerModel):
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


class ReportedUsageWindow(_ControllerModel):
    """One window's figure in a usage reading, its code in the controller's
    words. A reading gives a window whose code Pilot does not know as this
    alone, every other as a ControllerUsageWindow."""

    window: str
    share: float
    """The window's use as a fraction, unclamped: it may pass 1."""
    resets_at: datetime


class ControllerUsageWindow(ReportedUsageWindow):
    """One window's figure in a usage reading, a window Pilot knows."""

    window: UsageWindowCode


class ControllerUsageReading(_ControllerModel):
    """The subscription's usage, as the controller's poll last read it. Neither
    its `repr` nor an error of its parse shows any of `answer`."""

    model_config = ConfigDict(hide_input_in_errors=True)

    taken_at: datetime | None
    """When the endpoint answered these figures; None before the first answer
    the controller could read."""
    stale: bool
    """The latest poll got no answer the controller could read: the figures are
    the last such answer's."""
    stale_reason: str | None
    """Why, in the controller's words: the log's alone (DB decision 67)."""
    windows: list[
        Annotated[
            ControllerUsageWindow | ReportedUsageWindow,
            Field(union_mode="left_to_right"),
        ]
    ]
    """A window the endpoint left out is missing; empty before the first answer
    the controller could read."""
    answer: dict[str, Any] | None = Field(default=None, repr=False)
    """The usage endpoint's last answer, whole, which the figures may be older
    than; None before the first, and from a controller that sends none."""


class DriftedImage(_ControllerModel):
    """An image of the environment's pod, named by what carries it there."""

    kind: str
    """`container`, or `image-volume` for the volume `home-local`, which
    carries Claude Code."""
    name: str
    image: str
    """The catalog's reference, repository and tag."""


class ImageDrift(_ControllerModel):
    """The environment's pod's images against the registry as it stands; both
    lists are empty while it has no pod."""

    stale: list[DriftedImage]
    """The images whose tag resolves to another digest than the pod's."""
    unchecked: list[DriftedImage]
    """The images whose tag the registry did not answer for: no verdict."""


class _TimerRun(_ControllerModel):
    env_id: str | None = None
    """None until the run has picked an environment, as while it waits for a
    slot."""


class _Timer(_ControllerModel):
    running: _TimerRun | None


class _TimerList(_ControllerModel):
    items: list[_Timer]


class LaunchFolders(_ControllerModel):
    """The folders a session of the environment may launch in, each in
    KubeCoder's display form: relative to `/work` where it is under it, else
    absolute."""

    cwds: list[str]
    """In KubeCoder's order."""
    configured_cwd: str
    """Where a session given no folder launches; it need not be among `cwds`."""


class _Repository(_ControllerModel):
    repo: str


class _RepositoryList(_ControllerModel):
    items: list[_Repository]


@dataclass(frozen=True)
class FileContent:
    """A file as a read of it answered."""

    data: bytes
    sha256: str
    """The controller's lowercase hex SHA-256 of `data`."""


class _FileEntry(_ControllerModel):
    path: str
    """Its absolute path under the listed folder's resolved path; a folder's ends in `/`."""
    is_directory: bool


class _FileListing(_ControllerModel):
    files: list[_FileEntry]
    limit_hit: bool


@dataclass(frozen=True)
class StartOutcome:
    environment: ControllerEnvironment
    started: bool
    """True on `202`: this call scheduled the bring-up. False on `200`: the
    environment was running already."""


@dataclass(frozen=True)
class RestartOutcome:
    environment: ControllerEnvironment
    answered: bool
    """True when `environment` is the restart's own bring-up's, there or come
    to rest (`error`, `stopped`, `deleting`). False when the wait ran out
    first: `environment` may then be the old pod's, still `running`."""


def _parse[ModelT: BaseModel](model: type[ModelT], data: str, operation: str) -> ModelT:
    try:
        return model.model_validate_json(data)
    except ValidationError as error:
        raise ExternalServiceException(
            operation, f"the controller's answer does not parse: {error}"
        ) from error


def _reason(title: str, detail: str | None) -> str:
    return title if detail is None else f"{title}; {detail}"
