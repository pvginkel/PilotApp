"""Pilot's MCP server, handed to every headless session Pilot creates (TD §4.5;
F84, F87).

Each create mints a token of its own. Its plaintext goes into the create's
`env` as `PILOT_TOKEN=<token>` and nowhere else: no row, log line or record.
The create's `mcpConfig` gets one inline entry naming the server at the
endpoint of the create's surface, `pilot-work` at the server's URL and
`pilot-store` at `<URL>/store`, its bearer `${PILOT_TOKEN}`, which `claude`
expands from the environment of the process the controller spawns, so the
token is in neither argv nor a file. The same endpoint goes into the `env`
beside the token as `PILOT_MCP_URL=<endpoint>`, for a process the session
runs that calls a tool with no MCP client (F84.1). `strictMcpConfig` is left
unset, and the session keeps its environment's own servers. The token's sha256
is the Session's `token_hash`, which its creator writes with the controller
session the create made. A create with no surface, a finished project's brain
session's (F5.5), or with no server's URL configured, carries neither variable
nor the entry, so no bearer reaches either surface's routes from it.
"""

import hashlib
import json
import secrets
import uuid
from dataclasses import dataclass

from sqlalchemy import ColumnElement, Integer, cast, func, literal, select
from sqlalchemy.orm import Session

from app.exceptions import AuthenticationException
from app.models import Session as AgentSession
from app.models import SessionKind
from app.models.reference import SessionState, Surface
from app.services.advisory_turn import let_go, turn_key
from app.services.controller_session_shapes import HeadlessCreateRequest
from app.services.session_scope import ScopedCreate
from app.services.session_use import SessionUse

TOKEN_VARIABLE = "PILOT_TOKEN"

URL_VARIABLE = "PILOT_MCP_URL"

SERVER_KEY = "pilot"
"""The server's `mcpServers` key, whichever its surface: `claude` names each of
its tools `mcp__pilot__<tool>`."""

STORE_PATH = "/store"
"""`pilot-store`'s endpoint under `pilot-work`'s, as the MCP process serves
them (`pilot_mcp/server.py`)."""


_BEARER = "Bearer "

SEND_LOCK = 226
"""The first key of a Session's send lock, an advisory lock of two keys, its
second drawn from the Session's id (`turn_key`)."""


def token_hash(token: str) -> str:
    """The token's sha256 as the record keeps it, lowercase hex."""
    return hashlib.sha256(token.encode()).hexdigest()


def unheld_token_hash() -> str:
    """The hash of a token no one holds: a Session's from its placement until
    its create mints the one its controller session carries."""
    return token_hash(secrets.token_urlsafe(32))


def bearer_session(
    db: Session, authorization: str | None, surface: Surface
) -> tuple[AgentSession, Surface | None]:
    """The Session whose bearer `authorization` carries, and its kind's
    surface, None for a kind with none, for a call to `surface`'s routes.

    Raises:
        AuthenticationException: no bearer, or one no Session has.
    """
    if authorization is None or not authorization.startswith(_BEARER):
        raise AuthenticationException(
            f"Cannot call {surface} because the request carries no bearer"
        )
    found = db.execute(
        select(AgentSession, SessionKind.surface)
        .join(SessionKind, SessionKind.code == AgentSession.kind_code)
        .where(
            AgentSession.token_hash == token_hash(authorization.removeprefix(_BEARER))
        )
    ).one_or_none()
    if found is None:
        raise AuthenticationException(
            f"Cannot call {surface} because no session has the request's bearer"
        )
    session, its_surface = found
    return session, None if its_surface is None else Surface(its_surface)


def hold_send(db: Session, session_id: uuid.UUID) -> None:
    """Hold the Session's send lock until the transaction ends. The start
    loop's send takes it before any row and before the controller's call
    (`RelayService.send_turn`), so that a gate reading the Session with no
    turn running waits for that send's commit (`turn_running`) while no
    Project row is locked across the call."""
    db.execute(select(func.pg_advisory_xact_lock(*_send_keys(session_id))))


def turn_running(db: Session, session: AgentSession, use: SessionUse) -> bool:
    """Whether `session`, of the use `use`, as a gate's lookup read it, has a
    turn running. One read with none is read again once a send under way has
    committed: the start loop's holds the Session's send lock from before the
    controller's call to its commit (`hold_send`), a chat's the rows its use
    takes before its Session's, held shared (`RelayService.send`). The gate
    waits for the lock shared, then takes those rows exclusively, the first
    lock of a tool call (`SessionUse.lock`), and lets both go with the
    savepoint that took them (`let_go`). A call its turn
    makes once the controller answered `202` so reads the Session as that
    commit left it (§9.6)."""
    if session.state_code == SessionState.RUNNING:
        return True
    with let_go(db):
        db.execute(select(func.pg_advisory_xact_lock_shared(*_send_keys(session.id))))
        use.lock(db, session, exclusive=True)
        state = db.get_one(AgentSession, session.id, populate_existing=True).state_code
    return state == SessionState.RUNNING


def _send_keys(
    session_id: uuid.UUID,
) -> tuple[ColumnElement[int], ColumnElement[int]]:
    return (
        cast(literal(SEND_LOCK), Integer),
        cast(literal(turn_key(session_id.bytes)), Integer),
    )


def no_turn(surface: Surface, session_id: uuid.UUID) -> str:
    """The refusal of a call to `surface`'s routes by a Session with no turn
    running: a bearer acts only while its turn does."""
    return f"Cannot call {surface} because session {session_id} has no turn running"


@dataclass(frozen=True)
class Injected:
    """A headless create with Pilot's server handed to it."""

    request: HeadlessCreateRequest
    """The create's body, its `env` holding the token's plaintext."""
    token_hash: str


class PilotServer:
    """Hands Pilot's MCP server, at `url`, to each headless create."""

    def __init__(self, url: str | None) -> None:
        """Hand the server at `url` to each create.

        Args:
            url: `pilot-work`'s endpoint as a session reaches it, `pilot-store`'s
                under it; None hands a create no server
        """
        self._url = url

    def inject(self, create: ScopedCreate) -> Injected:
        """`create`'s request with a token minted for it, the server of its
        surface named in its `mcpConfig` with the token as its bearer, and the
        token and the server's endpoint in its `env`; a create with no surface
        is handed none of them."""
        token = secrets.token_urlsafe(32)
        request = create.request
        if self._url is None or create.surface is None:
            return Injected(request, token_hash(token))
        endpoint = self._endpoint(self._url, create.surface)
        registration = {
            "mcpServers": {
                SERVER_KEY: {
                    "type": "http",
                    "url": endpoint,
                    "headers": {"Authorization": f"Bearer ${{{TOKEN_VARIABLE}}}"},
                }
            }
        }
        return Injected(
            request.model_copy(
                update={
                    "env": [
                        *(request.env or []),
                        f"{TOKEN_VARIABLE}={token}",
                        f"{URL_VARIABLE}={endpoint}",
                    ],
                    "mcp_config": [
                        *(request.mcp_config or []),
                        json.dumps(registration),
                    ],
                }
            ),
            token_hash(token),
        )

    @staticmethod
    def _endpoint(url: str, surface: Surface) -> str:
        match surface:
            case Surface.WORK:
                return url
            case Surface.STORE:
                return f"{url.rstrip('/')}{STORE_PATH}"
