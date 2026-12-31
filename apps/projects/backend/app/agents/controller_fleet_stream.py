"""The frames of the KubeCoder controller's fleet stream, `/stream`
(`ControllerEnvironments.open_fleet_stream`)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Annotated

from pydantic import Field, RootModel

from app.agents.controller_shapes import (
    AnyEnvironment,
    ControllerUsageReading,
    ReportedEnvironment,
    ReportedSession,
    SessionView,
)
from app.services.controller_stream import StreamEvent
from app.services.controller_transport import ControllerModel, parse_answer


@dataclass(frozen=True)
class StateFrame:
    environment: ReportedEnvironment
    """A ControllerEnvironment, unless its status is one Pilot does not know."""


@dataclass(frozen=True)
class GoneFrame:
    env_id: str


@dataclass(frozen=True)
class SessionsFrame:
    """An environment's whole session set."""

    env_id: str
    sessions: tuple[ReportedSession, ...]
    """Each a SessionView, unless its state or mode is one Pilot does not know."""


@dataclass(frozen=True)
class UsageFrame:
    """The subscription's usage reading, whole: the seed on connect, then one
    at each poll."""

    reading: ControllerUsageReading


FleetFrame = StateFrame | GoneFrame | SessionsFrame | UsageFrame


class _GoneData(ControllerModel):
    env_id: str


class _SessionsData(ControllerModel):
    env_id: str
    sessions: list[
        Annotated[SessionView | ReportedSession, Field(union_mode="left_to_right")]
    ]


class _StateData(RootModel[AnyEnvironment]):
    pass


def fleet_frame(event: StreamEvent, operation: str) -> FleetFrame | None:
    if event.name == "state":
        return StateFrame(parse_answer(_StateData, event.data, operation).root)
    if event.name == "gone":
        return GoneFrame(parse_answer(_GoneData, event.data, operation).env_id)
    if event.name == "sessions":
        sessions = parse_answer(_SessionsData, event.data, operation)
        return SessionsFrame(sessions.env_id, tuple(sessions.sessions))
    if event.name == "usage":
        return UsageFrame(parse_answer(ControllerUsageReading, event.data, operation))
    # An `enrollment` frame carries the one secret of an enrolling machine's
    # handoff: it is skipped unread, never logged.
    return None
