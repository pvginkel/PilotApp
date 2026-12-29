"""The service user's token (F150.13), which the projects surface's calls to the
API carry: Core gives it for the name and the secret of the service user's
client, and one is kept until shortly before its end."""

import asyncio

import httpx
from mcp.server.fastmcp.exceptions import ToolError
from pilot_core_client.core import Core
from pilot_core_client.errors import RefusedError, UnavailableError
from pilot_core_client.kept import KeptToken


class ServiceCredential:
    def __init__(self, core_url: str, client_id: str, client_secret: str) -> None:
        core = Core(core_url)
        self._core_url = core_url
        self._kept = KeptToken(lambda: core.app_token(client_id, client_secret))

    async def authorization(self) -> str:
        """The `Authorization` of a call to the API, `Bearer <token>`: the
        token kept, or a new one of Core's.

        Raises:
            ToolError: Core did not answer, refused the client or gave no
                token.
        """
        try:
            # On a thread: the package's calls block while Core answers.
            token = await asyncio.to_thread(self._kept.token)
        except (RefusedError, UnavailableError) as exc:
            raise ToolError(no_token(self._core_url, exc)) from exc
        return f"Bearer {token}"


def no_token(core_url: str, error: RefusedError | UnavailableError) -> str:
    """What a tool's caller is told where Core at `core_url` gave no token."""
    match error, error.__cause__:
        case RefusedError(status=status), _:
            pass
        case _, httpx.HTTPStatusError(response=response) if response.is_error:
            status = response.status_code
        case _, httpx.RequestError() as unanswered:
            return (
                f"Cannot call Pilot because its sign-in service at {core_url} did not"
                f" answer ({type(unanswered).__name__})"
            )
        case _:
            return "Cannot call Pilot because its sign-in service answered no token"
    # An error of its own, as while Keycloak is away, and no refusal of who asked.
    said = (
        "gives no token at this moment"
        if httpx.codes.is_server_error(status)
        else "refused Pilot's own client"
    )
    return (
        f"Cannot call Pilot because its sign-in service {said}"
        f" ({status} {httpx.codes.get_reason_phrase(status)})"
    )
