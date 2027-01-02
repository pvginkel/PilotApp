"""The SSE stream of another program, ``GET /api/projects/sse/stream?request_id=<id>``,
on which it follows the projects (``app/services/project_event_service.py``). The app's own
page has none here: it hears everything on Core's.

The backend serves the stream itself, on the request thread, which stays with
the stream until it ends. The connection manager delivers events to it
in-process. A client opens it with the bearer token it calls the rest of the
API with.

The wire protocol:

- ``ready``, a named event, once the stream is accepted, its data the
  heartbeat's cadence, ``{"heartbeat": <seconds>}``; a client counts as
  connected from it, not from the open.
- Domain events as unnamed messages, ``data: {"type": ..., "payload": ...}``
  (``format_event_frame``).
- ``heartbeat``, a named event with an empty data line, after
  ``SSE_HEARTBEAT_INTERVAL`` seconds idle, so that no two frames are further
  apart: a client that has heard nothing for longer counts the stream as
  gone, and a client that has gone is noticed when the write fails.
- A refusal answers ``200`` too, with one named event ``rejected``,
  ``{"status": <code>, "message": <reason phrase>}``, and ends: an
  ``EventSource`` does not reconnect a non-200. A ``request_id`` that is
  missing or holds a colon is a 400, a caller the API would not authenticate
  a 401, one it would not serve a GET a 403, whether its token came as the
  cookie or as the bearer.
- While no sign-in can be checked yet, since Core hasn't answered, a connect
  fails with a ``503``, and the client tries again.
"""

import json
import logging
from collections.abc import Generator
from dataclasses import dataclass
from queue import Empty

from dependency_injector.wiring import Provide, inject
from flask import Blueprint, Response, request
from werkzeug.http import HTTP_STATUS_CODES

from app.config import Settings
from app.exceptions import (
    AuthenticationException,
    AuthorizationException,
    BusinessLogicException,
    ValidationException,
)
from app.services.auth_service import LOCAL_ADMIN
from app.services.container import ServiceContainer
from app.services.sse_connection_manager import SSEConnection, SSEConnectionManager
from app.utils.auth import (
    check_authorization,
    no_role_check,
    public,
    reads_bearer,
    require_auth_context,
)
from app.utils.sse_utils import create_sse_response

logger = logging.getLogger(__name__)

sse_bp = Blueprint("sse", __name__, url_prefix="/sse")

HEARTBEAT_FRAME = "event: heartbeat\ndata:\n\n"


@dataclass(frozen=True)
class _AcceptedIdentity:
    """Who an accepted connection is bound to."""

    subject: str
    local_admin: bool


def _refusal_status(error: BusinessLogicException) -> int | None:
    """The status a refusal stands for, or None for an error that is no refusal."""
    if isinstance(error, ValidationException):
        return 400
    if isinstance(error, AuthenticationException):
        return 401
    if isinstance(error, AuthorizationException):
        return 403
    return None


def _rejected_frame(status: int) -> str:
    """The ``rejected`` event for a refusal.

    The message is the reason phrase as Werkzeug writes it in a status line
    (``UNAUTHORIZED``).
    """
    payload = {"status": status, "message": HTTP_STATUS_CODES[status].upper()}
    return f"event: rejected\ndata: {json.dumps(payload, separators=(',', ':'))}\n\n"


def _ready_frame(heartbeat_interval: float) -> str:
    """The ``ready`` event, naming the heartbeat's cadence in seconds."""
    payload = {"heartbeat": heartbeat_interval}
    return f"event: ready\ndata: {json.dumps(payload, separators=(',', ':'))}\n\n"


def _rejected_stream(status: int) -> Generator[str]:
    yield _rejected_frame(status)


def _connection_identity(request_id: str) -> _AcceptedIdentity:
    """Check the identity the API's gate resolved for the stream.

    The route is ``@public``, so the gate ran tolerant: it resolved the
    caller from the access token cookie or, without one, the
    ``Authorization: Bearer`` token (``@reads_bearer``): whoever Core's check
    says the token is of, or the local admin with sign-in off. A caller it
    could not authenticate has no auth context. ``@no_role_check`` keeps the
    gate from answering a role refusal itself; the role check is done here,
    so that it answers in-stream.

    Returns:
        The identity of the accepted connection

    Raises:
        AuthenticationException: The token is missing or invalid, or has run
            out (401)
        AuthorizationException: The API would refuse the caller (403)
        SignInUnavailableException: No sign-in can be checked yet, which is no
            refusal: the connect fails with 503, and the client comes back
    """
    try:
        auth_context = require_auth_context()
    except AuthenticationException as e:
        raise AuthenticationException(
            f"SSE connect {request_id} refused: not authenticated"
        ) from e

    try:
        check_authorization(auth_context)
    except AuthorizationException as e:
        raise AuthorizationException(
            f"SSE connect {request_id} refused for subject {auth_context.subject} "
            f"with roles {sorted(auth_context.roles)}: {e.message}"
        ) from e

    return _AcceptedIdentity(
        auth_context.subject, local_admin=auth_context is LOCAL_ADMIN
    )


def _accept(request_id: str) -> _AcceptedIdentity:
    """Check a stream request; return who it is for.

    Raises:
        ValidationException: 400, the request_id is missing or has a colon
        AuthenticationException: 401, no or an invalid token
        AuthorizationException: 403, a caller the API would not serve a GET
        SignInUnavailableException: no sign-in can be checked yet
    """
    if not request_id:
        raise ValidationException("SSE connect has no request_id")

    # The colon is reserved in request IDs
    if ":" in request_id:
        raise ValidationException(
            f"SSE connect request_id contains a colon: {request_id}"
        )

    return _connection_identity(request_id)


def _stream(
    manager: SSEConnectionManager,
    connection: SSEConnection,
    heartbeat_interval: float,
) -> Generator[str]:
    """The accepted stream's body: ``ready``, then the connection's frames.

    It runs after Flask has popped the request context (the teardown and the
    database session are done before the body streams), so it touches the
    connection and the manager only: no ``request``, ``g``, database session
    or container. It ends when the connection closes (replaced, its queue
    full, shutdown) or the client goes (a write fails and the server closes
    the generator); either way its ``finally`` unregisters the connection.
    """
    try:
        if connection.closed:
            # Refused by a shutting-down manager: end without ready
            return
        yield _ready_frame(heartbeat_interval)
        while True:
            try:
                frame = connection.next_frame(heartbeat_interval)
            except Empty:
                frame = HEARTBEAT_FRAME
            if frame is None:
                return
            yield frame
    finally:
        manager.on_disconnect(connection)


@sse_bp.route("/stream", methods=["GET"])
# Public and without the gate's role check, so the OIDC gate never answers in
# place of the route: it resolves the caller, from the cookie or a bearer
# token, and the route checks it and answers a refusal in-stream
@public
@reads_bearer
@no_role_check
@inject
def stream(
    sse_connection_manager: SSEConnectionManager = Provide[
        ServiceContainer.sse_connection_manager
    ],
    settings: Settings = Provide[ServiceContainer.config],
) -> Response:
    """The SSE stream of a client outside the browser.

    Accepted only for a caller the API would serve a GET, and refused before
    the connection is registered, so a refused stream never receives an event
    and never counts in the connection metrics.

    Query Parameters:
        request_id: The client's id for its stream; a new stream with the
            same one replaces the old

    Returns:
        200 ``text/event-stream``: ``ready`` and the events, or ``rejected``
    """
    request_id = request.args.get("request_id", "")

    try:
        identity = _accept(request_id)
    except BusinessLogicException as e:
        status = _refusal_status(e)
        if status is None:
            raise
        logger.info("SSE stream refused with %d: %s", status, e.message)
        return create_sse_response(_rejected_stream(status))

    connection = sse_connection_manager.on_connect(
        request_id, identity.subject, local_admin=identity.local_admin
    )
    response = create_sse_response(
        _stream(sse_connection_manager, connection, settings.sse_heartbeat_interval)
    )
    # A body that never starts (a HEAD request, an error before the first
    # write) never runs the generator's finally; closing the response
    # unregisters the connection then
    response.call_on_close(lambda: sse_connection_manager.on_disconnect(connection))
    return response
