"""The one stream of a page's, on which it gets the events of the channels that it asked
for, and the call by which it asks for others.

The stream takes a thread of the server for as long as it is open, and speaks as the shared
worker of Pilot's page listens:

- ``ready``, a named event, once the stream is accepted, its data how often it is heard at
  the least, ``{"heartbeat": <seconds>}``. The channels of the address count by then.
- The events, as unnamed messages, ``{"type": ..., "payload": ..., "channel": ...}``. One
  that came by no channel, as a task's, has no ``channel``.
- ``heartbeat``, a named event with no data, after ``SSE_HEARTBEAT_INTERVAL`` seconds with
  nothing to say. A page that heard nothing for two of them takes its stream for lost, and
  the stream of a page that is gone ends as the write fails.
- ``rejected``, a named event, ``{"status": <code>, "message": <its phrase>}``, and then the
  end, in a ``200``: a page can't read the status of a stream that is refused by one.

The suites can take the streams away, or have them say nothing (`testing_sse.py`).
"""

import json
import logging
import warnings
from collections.abc import Callable, Generator, Iterable
from queue import Empty
from typing import Any

from dependency_injector.wiring import Provide, inject
from flask import Blueprint, abort, request
from pydantic import ValidationError
from spectree import Response as SpectreeResponse
from werkzeug import Response
from werkzeug.http import HTTP_STATUS_CODES

from app.api.caller import caller
from app.config import Settings
from app.exceptions import AuthenticationException, AuthorizationException
from app.schemas.common import ApiErrorResponseSchema
from app.schemas.sse_schema import ChannelsChangeSchema, StreamQuerySchema
from app.services.auth_service import LOCAL_ADMIN, AuthService
from app.services.channels_service import ChannelsService
from app.services.container import ServiceContainer
from app.services.sse_connection_manager import SSEConnection, SSEConnectionManager
from app.services.testing_service import TestingService
from app.utils.auth import authenticate_person, public
from app.utils.spectree_config import api

logger = logging.getLogger(__name__)

sse_bp = Blueprint("sse", __name__, url_prefix="/sse")

_HEARTBEAT = "event: heartbeat\ndata:\n\n"

# The call is described and not validated: Spectree would read an answer to its end to
# validate it, and a stream has none. It warns that such an endpoint gets no argument by
# its annotation, which this one has none of.
with warnings.catch_warnings():
    warnings.simplefilter("ignore", UserWarning)
    _described = api.validate(
        query=StreamQuerySchema,
        resp=SpectreeResponse(
            HTTP_200=(
                None,
                "The stream, as text/event-stream: ready, the events and a heartbeat"
                " where there are none, or rejected where the caller or the request_id is"
                " no good",
            ),
            HTTP_503=ApiErrorResponseSchema,
        ),
        skip_validation=True,
    )


@sse_bp.route("/stream", methods=["GET"])
# Checked here and not by the gate, whose refusal a page couldn't read.
@public
@_described
@inject
def stream(
    auth_service: AuthService = Provide[ServiceContainer.auth_service],
    config: Settings = Provide[ServiceContainer.config],
    pages: SSEConnectionManager = Provide[ServiceContainer.sse_connection_manager],
    testing_service: TestingService = Provide[ServiceContainer.testing_service],
) -> Any:
    """The page's stream, with the events of the channels that it asks for.

    It takes the place of an open one with the same request_id, and has the channels of its
    own address alone. Whoever is signed in is checked as it opens, and not again. It ends
    as Core stops, where the page doesn't take what it is sent, and where an app's backend
    is back that was gone, whose events may have been lost: the page opens it again and
    reads its data again.
    """
    if testing_service.streams_out():
        abort(503)

    try:
        person = authenticate_person(auth_service, config)
        asked = StreamQuerySchema(
            request_id=request.args.get("request_id", ""),
            channel=request.args.getlist("channel"),
        )
    except AuthenticationException as refusal:
        return _rejected(401, refusal)
    except AuthorizationException as refusal:
        return _rejected(403, refusal)
    except ValidationError as refusal:
        return _rejected(400, refusal)

    connection = pages.on_connect(
        asked.request_id,
        person.subject,
        local_admin=person is LOCAL_ADMIN,
        channels=asked.channel,
    )
    answer = _event_stream(
        _frames(
            pages,
            connection,
            heartbeat_after=config.sse_heartbeat_interval,
            wait_while_silent=testing_service.wait_while_silent,
        )
    )
    # A body that never starts, as that of a HEAD, doesn't get to the end of its own.
    answer.call_on_close(lambda: pages.on_disconnect(connection))
    return answer


def _frames(
    pages: SSEConnectionManager,
    connection: SSEConnection,
    *,
    heartbeat_after: float,
    wait_while_silent: Callable[[], None],
) -> Generator[str]:
    """What an accepted stream says. The request is over by the first of it, and has given
    its connection to the database back, so nothing here asks for either."""
    try:
        if connection.closed:
            return
        yield _named("ready", {"heartbeat": heartbeat_after})
        while True:
            try:
                frame = connection.next_frame(heartbeat_after)
            except Empty:
                frame = _HEARTBEAT
            wait_while_silent()
            if frame is None:
                return
            yield frame
    finally:
        pages.on_disconnect(connection)


def _rejected(status: int, refusal: Exception) -> Response:
    logger.info("A page's stream was refused with %d: %s", status, refusal)
    said = {"status": status, "message": HTTP_STATUS_CODES[status].upper()}
    return _event_stream([_named("rejected", said)])


def _named(event: str, data: dict[str, Any]) -> str:
    return f"event: {event}\ndata: {json.dumps(data, separators=(',', ':'))}\n\n"


def _event_stream(frames: Iterable[str]) -> Response:
    """The answer, of Werkzeug's class: Spectree would read one of Flask's to its end."""
    return Response(
        frames,
        mimetype="text/event-stream",
        # nginx must not buffer it.
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@sse_bp.route("/channels", methods=["POST"])
@api.validate(
    json=ChannelsChangeSchema,
    resp=SpectreeResponse(
        HTTP_204=None,
        HTTP_400=ApiErrorResponseSchema,
        HTTP_401=ApiErrorResponseSchema,
        HTTP_403=ApiErrorResponseSchema,
        HTTP_409=ApiErrorResponseSchema,
        HTTP_503=ApiErrorResponseSchema,
    ),
)
@inject
def change_channels(
    channels_service: ChannelsService = Provide[ServiceContainer.channels_service],
) -> Any:
    """Add channels to the page's stream, and take some away.

    Once it is answered the stream has every event of an added channel from here on, so a
    page that reads its data behind the answer misses nothing.

    Returns:
        204: The stream has the added ones, and the dropped ones no longer
        400: It names no stream or a channel without a name
        401: Nobody is signed in
        403: The stream is somebody else's, or whoever is signed in lacks the role editor
        409: There is no such stream at this moment. The page asks again once it has one
        503: No token can be checked yet
    """
    change = ChannelsChangeSchema.model_validate(request.get_json())
    channels_service.change(
        change.request_id, caller(), add=change.add, drop=change.drop
    )
    return "", 204
