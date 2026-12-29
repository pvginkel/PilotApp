"""The service user's token (F150.13), which the real Core gives: the call it goes
out with, and what a tool's caller is told where there is none. How long one is kept
is the package's (`apps/core/libs/client/tests/test_kept.py`)."""

import asyncio
from pathlib import Path

import pytest
from mcp.server.fastmcp.exceptions import ToolError
from pilot_core_client.app_token import AppTokenSchema
from pilot_core_client.errors import UnavailableError
from pydantic import ValidationError

from pilot_mcp.credential import ServiceCredential, no_token
from tests.support.core import (
    SERVICES_SECRET,
    RunningCore,
    a_port_where_nobody_answers,
    start_core,
)
from tests.support.sign_in import Gate

SERVICE = "subject-fleet"


async def _refused(credential: ServiceCredential) -> str:
    with pytest.raises(ToolError) as refused:
        await credential.authorization()
    return str(refused.value)


@pytest.mark.anyio
class TestServiceCredential:
    async def test_it_is_the_services_token_which_the_api_lets_in(
        self, gate: Gate
    ) -> None:
        gate.core.add_service(SERVICE)
        credential = ServiceCredential(gate.core.url, SERVICE, SERVICES_SECRET)

        scheme, token = (await credential.authorization()).split()

        assert scheme == "Bearer"
        caller = gate.check.caller_of(token)
        assert (caller.subject, caller.let_in) == (SERVICE, True)

    async def test_calls_at_once_and_after_share_one_token(
        self, core: RunningCore
    ) -> None:
        core.add_service(SERVICE)
        credential = ServiceCredential(core.url, SERVICE, SERVICES_SECRET)

        at_once = await asyncio.gather(*(credential.authorization() for _ in range(5)))
        after = await credential.authorization()

        assert {*at_once, after} == {after}

    async def test_a_refused_client_is_a_tool_error_that_names_no_secret(
        self, core: RunningCore
    ) -> None:
        core.add_service(SERVICE)
        credential = ServiceCredential(core.url, SERVICE, "not-the-secret")

        assert await _refused(credential) == (
            "Cannot call Pilot because its sign-in service refused Pilot's own"
            " client (401 Unauthorized)"
        )

    async def test_a_core_that_does_not_answer_is_a_tool_error_naming_it(self) -> None:
        with a_port_where_nobody_answers() as port:
            url = f"http://127.0.0.1:{port}"
            credential = ServiceCredential(url, SERVICE, SERVICES_SECRET)

            assert await _refused(credential) == (
                f"Cannot call Pilot because its sign-in service at {url} did not"
                " answer (ConnectError)"
            )

    async def test_while_keycloak_is_away_there_is_none_and_the_next_call_asks_again(
        self, core_database: str, tmp_path: Path
    ) -> None:
        core = start_core(core_database, tmp_path)
        try:
            core.add_service(SERVICE)
            credential = ServiceCredential(core.url, SERVICE, SERVICES_SECRET)

            with core.without_keycloak():
                assert await _refused(credential) == (
                    "Cannot call Pilot because its sign-in service gives no token at"
                    " this moment (503 Service Unavailable)"
                )

            assert (await credential.authorization()).startswith("Bearer ")
        finally:
            core.stop()


class TestNoToken:
    def test_an_answer_that_is_no_token_is_said_to_be_none(self) -> None:
        with pytest.raises(ValidationError) as unread:
            AppTokenSchema.model_validate_json("<html>Sign in</html>")
        error = UnavailableError("Core gave the app no token")
        error.__cause__ = unread.value

        assert no_token("http://core.example/", error) == (
            "Cannot call Pilot because its sign-in service answered no token"
        )
