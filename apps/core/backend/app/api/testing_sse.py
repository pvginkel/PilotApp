"""The outage of the pages' streams, for the suites: no caller can take away or keep silent
a stream that isn't its own.
"""

from dependency_injector.wiring import Provide, inject
from flask import Blueprint, request

from app.schemas.testing_schema import StreamsOutageSchema
from app.services.container import ServiceContainer
from app.services.sse_connection_manager import SSEConnectionManager
from app.services.testing_service import TestingService

testing_sse_bp = Blueprint("sse", __name__, url_prefix="/sse")


@testing_sse_bp.route("/outage", methods=["POST"])
@inject
def start_outage(
    testing_service: TestingService = Provide[ServiceContainer.testing_service],
    pages: SSEConnectionManager = Provide[ServiceContainer.sse_connection_manager],
) -> tuple[str, int]:
    """Have the pages' streams out until the DELETE of this address.

    Returns:
        204: A page that asks for its stream gets a 503. Those that were open have ended,
            or silent, say nothing more
    """
    outage = StreamsOutageSchema.model_validate(request.get_json())
    testing_service.start_streams_outage(silent=outage.silent)
    if not outage.silent:
        pages.close_all()
    return "", 204


@testing_sse_bp.route("/outage", methods=["DELETE"])
@inject
def end_outage(
    testing_service: TestingService = Provide[ServiceContainer.testing_service],
) -> tuple[str, int]:
    """Have the streams back. A silent one goes on with what it had to say meanwhile.

    Returns:
        204: They are
    """
    testing_service.end_streams_outage()
    return "", 204
