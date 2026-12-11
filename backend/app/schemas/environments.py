"""Schemas for the fleet's environments as the browser reads them, live, and
for what the environment picker asks of one: Pilot's start of it for a person
and its folders (F176.3, F176.6 to F176.8, F177.5, F177.12, F183.1, F183.4;
F88 as changed)."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.services.controller_client import EnvironmentStatus

EnvironmentMode = Literal["normal", "recovery"]
IssueSeverity = Literal["error", "warning"]
SetupOverall = Literal["running", "succeeded", "failed"]
SetupStepStatus = Literal["running", "succeeded", "failed", "skipped"]
PersonStartState = Literal["waiting", "accepted", "running", "failed"]


class _FromController(BaseModel):
    """A shape read off the client's own, attribute by attribute."""

    model_config = ConfigDict(from_attributes=True)


class EnvironmentIssueSchema(_FromController):
    """An entry of the environment's one channel of errors and warnings."""

    severity: IssueSeverity = Field(
        description="`error` where the environment cannot start, else `warning`"
    )
    title: str = Field(examples=["The environment's pod cannot start"])
    detail: str | None = Field(
        description="What the controller says beyond the title; null where it says nothing",
        examples=["Its container keeps crashing"],
    )
    time: datetime | None = Field(
        description="When it was recorded; null for one derived afresh at each read"
    )


class SetupStepSchema(_FromController):
    """A step of the setup the environment's pod runs."""

    command: str = Field(examples=["uv sync"])
    status: SetupStepStatus = Field(description="How the step stands")
    output_tail: str = Field(
        description="The end of its output, as the worker cut it; empty where it has none"
    )


class SetupSchema(_FromController):
    """The setup the worker runs in a new pod, as it last reported it."""

    overall: SetupOverall = Field(
        description="`failed` once a step failed, while later steps may still run"
    )
    steps: list[SetupStepSchema] = Field(description="In the order they run")


class ExposedPortSchema(_FromController):
    """A port the pod exposes."""

    port: int = Field(examples=[3500])
    url: str | None = Field(
        description="`http(s)://…` for an `http` or `https` port; null for one addressed as `host:port`"
    )


class ApplicationPortSchema(ExposedPortSchema):
    """A port the environment's own repository exposes."""

    name: str = Field(examples=["frontend"])


class ServicePortsSchema(_FromController):
    """A service of the environment's pod, by the ports it exposes."""

    name: str = Field(examples=["postgres"])
    exposed_ports: list[ExposedPortSchema]


class EnvironmentSchema(_FromController):
    """An environment of the fleet as Pilot last read it from KubeCoder's
    controller: what the environment picker and the Environments popup show
    and decide on, a row's tooltip included."""

    env_id: str = Field(
        description="KubeCoder's id of it", examples=["example-recipebox-1a2b3c"]
    )
    name: str | None = Field(
        description="Its display name; null where it has none, the id standing for it",
        examples=["RecipeBox-2"],
    )
    repo: str = Field(
        description="Its own repository, `owner/Name`", examples=["example/RecipeBox"]
    )
    ref: str | None = Field(
        description="The branch its manifest names; null in recovery mode",
        examples=["main"],
    )
    profile: str = Field(
        description="The profile it is composed on", examples=["default"]
    )
    managed_by: str | None = Field(
        description="The client that manages it; null for one no client manages",
        examples=["pilot"],
    )
    status: EnvironmentStatus = Field(description="Its status, KubeCoder's")
    mode: EnvironmentMode = Field(
        description=(
            "`normal`, its pod composed from its own configuration, or "
            "`recovery`, from KubeCoder's floor where that was refused; a "
            "stopped one keeps the mode of its last bring-up"
        )
    )
    status_reason: str | None = Field(
        description=(
            "The controller's reason, in its words: the newest error issue's "
            'detail, else a phrase while it comes up, "Downloading <image>" or '
            '"Starting pod"; null where it gives none'
        ),
        examples=["Starting pod"],
    )
    issues: list[EnvironmentIssueSchema] = Field(
        description="In the order KubeCoder recorded them; a stop or a kill drops the errors"
    )
    setup: SetupSchema | None = Field(
        description="Null while the controller holds no status of its worker: stopped, or not heard from yet"
    )
    ports: list[ApplicationPortSchema] = Field(
        description="The ports its own repository exposes; empty in recovery mode"
    )
    services: list[ServicePortsSchema] = Field(
        description="The services its pod holds, with their exposed ports; empty in recovery mode"
    )


class FleetSchema(BaseModel):
    """The fleet's environments as Pilot last read them, kept while the
    controller does not answer."""

    read: bool = Field(
        description=(
            "Whether Pilot has read the fleet since it started; false, with no "
            "environment, before its first read"
        )
    )
    environments: list[EnvironmentSchema] = Field(
        description=(
            "Each environment in a status Pilot knows, by its id; KubeCoder's "
            "order is the reader's to put them in"
        )
    )


class FleetChangedSchema(BaseModel):
    """The payload of `fleet_changed`: the environments of the fleet that
    changed since the event before, whole, and those that left it. Pilot has
    read the fleet once it sends one."""

    environments: list[EnvironmentSchema] = Field(
        description="Each environment that came or changed, as Pilot reads it now, by its id"
    )
    left: list[str] = Field(
        description=(
            "The ids of the environments that left it: deleted, or now in a "
            "status Pilot does not know"
        )
    )


class PersonStartSchema(BaseModel):
    """Pilot's start of an environment for a person, as it stands: the
    answer to the ask, and the payload of `environment_start_ended` at its
    end."""

    env_id: str = Field(examples=["example-recipebox-1a2b3c"])
    state: PersonStartState = Field(
        description=(
            "`waiting`, under way, KubeCoder not having accepted it yet; "
            "`accepted`, under way, KubeCoder having accepted it or the "
            "environment coming up already; `running`, ended with the "
            "environment running, at once for one found running; `failed`, "
            "ended in a failure. The end of one `waiting` or `accepted` comes "
            "as `environment_start_ended`, never another answer"
        )
    )
    reason: str | None = Field(
        description=(
            "A failure's reason, the controller's words: the title of the "
            "newest error issue of one that settled in error, a refusal's "
            'title, "It was deleted", or "the controller does not answer"; '
            'null where the controller gives none, the failure "Failed" '
            "alone, and unless `failed`"
        ),
        examples=["node example-node is at its environment limit"],
    )
    status: EnvironmentStatus | None = Field(
        description=(
            "Where a failed start left the environment, where it came to rest; "
            "`stopped` for one stopped meanwhile; null otherwise"
        )
    )
    title: str | None = Field(
        description="The title of the controller's refusal that failed it; null where none did",
        examples=["node example-node is at its environment limit"],
    )
    detail: str | None = Field(
        description="That refusal's detail; null where it has none or none failed it"
    )


class LaunchFoldersSchema(BaseModel):
    """The folders a session of the running environment may launch in, as
    KubeCoder reads them now, or the read's failure."""

    folders: list[str] | None = Field(
        description=(
            "Each an absolute path, `/work/` put before one KubeCoder gave "
            "relative, in KubeCoder's order, the configured folder first where "
            "the read left it out; null where the read failed"
        ),
        examples=[["/work/RecipeBox", "/work/RecipeBoxSpecs"]],
    )
    reason: str | None = Field(
        description=(
            "A failed read's: the title of the controller's answer, or "
            '"the controller does not answer"; null where the controller '
            'gives none, the failure "Failed" alone, and where it read them'
        ),
        examples=["Environment is not running"],
    )
    detail: str | None = Field(
        description="The detail of the controller's answer; null where it has none"
    )
