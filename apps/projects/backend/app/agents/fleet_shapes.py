"""The fleet's environments as a page shows them: of each what the environment picker
and the Environments popup decide on, and nothing that is not for a browser, such as the
address of its editor in the cluster."""

from datetime import datetime
from typing import Literal, NamedTuple

from pydantic import BaseModel, ConfigDict

from app.agents.controller_shapes import EnvironmentStatus

EnvironmentMode = Literal["normal", "recovery"]
IssueSeverity = Literal["error", "warning"]
SetupOverall = Literal["running", "succeeded", "failed"]
SetupStepStatus = Literal["running", "succeeded", "failed", "skipped"]
EditorState = Literal["none", "starting", "running", "failed"]


class _FromController(BaseModel):
    """A shape read off the client's own, attribute by attribute. A value that Pilot
    does not know fails it."""

    model_config = ConfigDict(from_attributes=True)


class FleetIssue(_FromController):
    severity: IssueSeverity
    title: str
    detail: str | None
    time: datetime | None


class FleetSetupStep(_FromController):
    command: str
    status: SetupStepStatus
    output_tail: str


class FleetSetup(_FromController):
    overall: SetupOverall
    steps: list[FleetSetupStep]


class FleetPort(_FromController):
    port: int
    url: str | None


class FleetApplicationPort(FleetPort):
    name: str


class FleetService(_FromController):
    name: str
    exposed_ports: list[FleetPort]


class FleetEditor(_FromController):
    state: EditorState
    opens: str | None


class FleetEnvironment(_FromController):
    """An environment of the fleet; what each field says is with the client's
    (`ReportedEnvironment`)."""

    env_id: str
    name: str | None
    repo: str
    ref: str | None
    profile: str
    managed_by: str | None
    status: EnvironmentStatus
    mode: EnvironmentMode
    status_reason: str | None
    issues: list[FleetIssue]
    setup: FleetSetup | None
    ports: list[FleetApplicationPort]
    services: list[FleetService]
    editor: FleetEditor


class Fleet(NamedTuple):
    """The fleet as Agents last read it, kept while KubeCoder does not answer."""

    read: bool
    """Whether it has been read since the app started."""
    environments: list[FleetEnvironment]
    """Each in a status Pilot knows, by its id."""
