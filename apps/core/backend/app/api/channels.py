"""The web socket on which an app's backend sends its events to the pages."""

from functools import partial
from typing import Any

from dependency_injector.wiring import Provide, inject
from flask import Blueprint
from pilot_core_client.channels import MAX_MESSAGE_BYTES
from spectree import Response as SpectreeResponse

from app.api.caller import caller
from app.schemas.common import ApiErrorResponseSchema
from app.services.apps_service import AppsService
from app.services.channels_service import ChannelsService
from app.services.container import ServiceContainer
from app.utils.spectree_config import api
from app.utils.web_socket import run_web_socket

channels_bp = Blueprint("channels", __name__, url_prefix="/apps/<name>/channels")


@channels_bp.route("", methods=["GET"], websocket=True)
@api.validate(
    resp=SpectreeResponse(
        HTTP_101=(None, "The web socket is open"),
        HTTP_400=ApiErrorResponseSchema,
        HTTP_401=ApiErrorResponseSchema,
        HTTP_403=ApiErrorResponseSchema,
        HTTP_404=ApiErrorResponseSchema,
        HTTP_503=ApiErrorResponseSchema,
    )
)
@inject
def send_events(
    name: str,
    apps_service: AppsService = Provide[ServiceContainer.apps_service],
    channels_service: ChannelsService = Provide[ServiceContainer.channels_service],
) -> Any:
    """Send events to the pages, on a web socket that the app holds open.

    Each text message is one event, as JSON: `channel`, whose name begins with the app's
    own and a slash, `name`, what happened, and `data`, any JSON. Every page that has the
    channel at that moment gets it, in the order in which the app sent them. An event that
    no page has asked for is gone.

    Core answers with a message only where it dropped an event, with `refused`, why, and
    `channel`. It ends the web socket for a message of more than 1 MiB, and as it stops.
    The caller is checked as the web socket opens, and not again. Each opening ends the
    streams of all pages, which come back and read their data again.

    Returns:
        101: The web socket is open
        400: The call asks for no web socket
        401: There is no good token
        403: The token is a person's, or of another app, or lacks the role editor
        404: No app has the name
        503: No token can be checked yet
    """
    apps_service.require_itself(name, caller())
    # The request lasts as long as the web socket does. Nothing before this has read the
    # database, or it would hold a connection to it for all that time.
    return run_web_socket(
        partial(channels_service.hold, name), max_size=MAX_MESSAGE_BYTES
    )
