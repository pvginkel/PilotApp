"""The session start on a supervisor of its own, a controller configured unless
a test says otherwise, for the tests that place work items or talk to Pilot
through a surface of Pilot's: its loops never run, and its creates hand no
MCP server."""

from dependency_injector import providers

from app.agents.environment_pool import EnvironmentPool
from app.agents.environment_service import EnvironmentService
from app.services.chat_close_service import ChatCloseService
from app.services.container import ServiceContainer
from app.services.pilot_server import PilotServer
from app.services.relay_service import RelayService
from app.services.session_start_service import SessionStartService
from app.services.start_gate import WorkSlots
from app.services.turn_end_read_service import TurnEndReadService
from tests.support.supervisor import Supervise


def configured_starts(
    container: ServiceContainer,
    supervise: Supervise,
    *,
    project_max: int = 3,
    controller_configured: bool = True,
) -> SessionStartService:
    """The start on the container's outage and a slot of its own, of
    `project_max` work items per project.

    A test of the start with no controller builds its own with
    `controller_configured` false: the container's start is a singleton that
    keeps the `controller_url` it was first built under, a test's override
    included."""
    starts, _ = configured_starts_and_relays(
        container,
        supervise,
        project_max=project_max,
        controller_configured=controller_configured,
    )
    return starts


def configured_starts_and_relays(
    container: ServiceContainer,
    supervise: Supervise,
    *,
    project_max: int = 3,
    controller_configured: bool = True,
) -> tuple[SessionStartService, RelayService]:
    """The start as `configured_starts` builds it, with the relay it sends
    through, for a test that runs a start and relays its turn by hand."""
    supervisor, _ = supervise(container)
    environments = EnvironmentService(
        container=container,
        stop_after_seconds=1800,
    )
    pool = EnvironmentPool(
        container=container,
        supervisor=supervisor,
        environment_service=environments,
        delete_after_seconds=604800,
    )
    slots = WorkSlots(work_max=3, project_max=project_max)
    pilot_server = PilotServer(None)
    container.turn_end_read_service.override(
        providers.Object(
            TurnEndReadService(
                container=container,
                supervisor=supervisor,
                session_streams=container.session_stream_service(),
            )
        )
    )
    relays = RelayService(
        container=container,
        supervisor=supervisor,
        session_streams=container.session_stream_service(),
        environment_service=environments,
        work_slots=slots,
        pilot_server=pilot_server,
        chat_closes=ChatCloseService(
            container=container,
            supervisor=supervisor,
            session_streams=container.session_stream_service(),
            close_after_seconds=3300,
        ),
    )
    starts = SessionStartService(
        container=container,
        environment_copies=container.environment_copies(),
        lease_sender=container.lease_sender(),
        supervisor=supervisor,
        session_streams=container.session_stream_service(),
        environment_service=environments,
        environment_pool=pool,
        relay_service=relays,
        controller_outage=container.controller_outage(),
        work_slots=slots,
        usage_halts=container.usage_halts(),
        pilot_server=pilot_server,
        controller_configured=controller_configured,
        environment_store=container.environment_store(),
    )
    return starts, relays
