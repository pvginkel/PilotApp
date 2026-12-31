"""What the KubeCoder controller answers of environments, as Agents reads it
(`ControllerEnvironments`): an environment and its parts, the files in one, the
sets of sessions that a stop goes by, and the usage reading that the fleet's
stream carries."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Annotated, Any, Literal

from pydantic import ConfigDict, Field

from app.services.controller_transport import ControllerModel

EnvironmentStatus = Literal[
    "provisioning", "starting", "running", "stopping", "stopped", "deleting", "error"
]
EnvironmentWait = Literal["ready", "settled"]
UsageWindowCode = Literal["five_hour", "seven_day"]


class ControllerPod(ControllerModel):
    started_at: datetime | None = None
    """When the pod started, the kubelet's stamp: one pod's identity, which a
    container's restart in it leaves as it is."""
    restart_count: int
    restart_reason: str | None = None


class _Enabled(ControllerModel):
    enabled: bool


class EnvironmentEditor(ControllerModel):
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


class _Capabilities(ControllerModel):
    capacity_exempt: _Enabled
    editor: EnvironmentEditor


class DeclaredRepo(ControllerModel):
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


class EnvironmentIssue(ControllerModel):
    """An entry of the environment's one channel of errors and warnings: prose,
    with nothing to branch on but its severity."""

    severity: str
    """`error` where the environment cannot start, else `warning`."""
    title: str
    detail: str | None = None
    time: datetime | None = None
    """When it was recorded; None for one derived afresh at each read."""


class SetupStep(ControllerModel):
    command: str
    status: str
    """`running`, `succeeded`, `failed` or `skipped`."""
    output_tail: str = ""
    """The end of its output, as the worker cut it."""


class SetupStatus(ControllerModel):
    """The setup the worker runs in a new pod: advisory, it holds nothing back."""

    overall: str
    """`running`, `succeeded` or `failed`: `failed` once a step failed, while
    later steps may still run."""
    steps: list[SetupStep] = Field(default_factory=list)


class ExposedPort(ControllerModel):
    port: int
    url: str | None = None
    """`http(s)://…` for an `http` or `https` port; None for one addressed as
    `host:port`."""


class ApplicationPort(ExposedPort):
    """A port the environment's own repository exposes."""

    name: str


class ServicePorts(ControllerModel):
    """A service of the environment's pod, by the ports it exposes."""

    name: str
    exposed_ports: list[ExposedPort] = Field(default_factory=list)


class ReportedEnvironment(ControllerModel):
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


AnyEnvironment = Annotated[
    ControllerEnvironment | ReportedEnvironment, Field(union_mode="left_to_right")
]
"""An environment in a status Pilot knows, else one in any other: a projection
that is neither fails the parse."""


class EnvironmentList(ControllerModel):
    items: list[AnyEnvironment]
    unprojectable: list[str]
    """Environments still there that the controller could not describe."""


class ReportedSession(ControllerModel):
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


class SessionList(ControllerModel):
    sessions: list[SessionView]


class ReportedUsageWindow(ControllerModel):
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


class ControllerUsageReading(ControllerModel):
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


class DriftedImage(ControllerModel):
    """An image of the environment's pod, named by what carries it there."""

    kind: str
    """`container`, or `image-volume` for the volume `home-local`, which
    carries Claude Code."""
    name: str
    image: str
    """The catalog's reference, repository and tag."""


class ImageDrift(ControllerModel):
    """The environment's pod's images against the registry as it stands; both
    lists are empty while it has no pod."""

    stale: list[DriftedImage]
    """The images whose tag resolves to another digest than the pod's."""
    unchecked: list[DriftedImage]
    """The images whose tag the registry did not answer for: no verdict."""


class _TimerRun(ControllerModel):
    env_id: str | None = None
    """None until the run has picked an environment, as while it waits for a
    slot."""


class _Timer(ControllerModel):
    running: _TimerRun | None


class TimerList(ControllerModel):
    items: list[_Timer]


class LaunchFolders(ControllerModel):
    """The folders a session of the environment may launch in, each in
    KubeCoder's display form: relative to `/work` where it is under it, else
    absolute."""

    cwds: list[str]
    """In KubeCoder's order."""
    configured_cwd: str
    """Where a session given no folder launches; it need not be among `cwds`."""


class _Repository(ControllerModel):
    repo: str


class RepositoryList(ControllerModel):
    items: list[_Repository]


@dataclass(frozen=True)
class FileContent:
    """A file as a read of it answered."""

    data: bytes
    sha256: str
    """The controller's lowercase hex SHA-256 of `data`."""


class FileEntry(ControllerModel):
    path: str
    """Its absolute path under the listed folder's resolved path; a folder's ends in `/`."""
    is_directory: bool


class FileListing(ControllerModel):
    files: list[FileEntry]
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
