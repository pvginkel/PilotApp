"""When Core knows what to check a sign-in with: it starts without Keycloak, goes on
trying, and keeps what it has."""

import time
from collections.abc import Callable

import pytest

from app.exceptions import AuthenticationException, SignInUnavailableException
from app.services.fake_keycloak import Person
from tests.support.signing_core import SigningCore

ADA = Person("subject-ada", "Ada Example", "ada@example.com", ["editor"])


def _token(core: SigningCore, expires_in: int = 300) -> str:
    token: str = core.keycloak.sign_in(ADA, expires_in)["access_token"]
    return token


class TestStartup:
    def test_core_starts_without_keycloak_and_goes_on_trying(
        self, make_signing_core: Callable[..., SigningCore]
    ) -> None:
        core = make_signing_core()
        auth_service = core.container.auth_service()
        core.keycloak.start_outage()
        auth_service.startup()
        time.sleep(0.1)
        with pytest.raises(SignInUnavailableException):
            auth_service.check(_token(core))

        core.keycloak.end_outage()

        # The next try is two seconds after the last.
        deadline = time.perf_counter() + 10
        while core.browser().get("/api/core/public/sign-in").status_code != 200:
            assert time.perf_counter() < deadline
            time.sleep(0.05)
        assert auth_service.check(_token(core)).subject == "subject-ada"

    def test_with_sign_in_off_nothing_is_read(
        self, make_signing_core: Callable[..., SigningCore]
    ) -> None:
        core = make_signing_core(oidc_enabled=False)
        auth_service = core.container.auth_service()

        auth_service.startup()
        time.sleep(0.1)

        with pytest.raises(SignInUnavailableException):
            _ = auth_service.given


class TestCheck:
    def test_it_says_who_a_token_is_of(self, signing_core: SigningCore) -> None:
        caller = signing_core.container.auth_service().check(_token(signing_core))

        assert (caller.subject, caller.name, caller.email) == (
            "subject-ada",
            "Ada Example",
            "ada@example.com",
        )
        assert (caller.roles, caller.let_in, caller.app) == ({"editor"}, True, None)

    def test_it_goes_on_while_keycloak_is_away(self, signing_core: SigningCore) -> None:
        token = _token(signing_core)
        signing_core.stop()

        assert signing_core.container.auth_service().check(token).let_in

        signing_core.start_again()

    def test_one_that_ran_out_says_so(self, signing_core: SigningCore) -> None:
        with pytest.raises(AuthenticationException, match="Token has expired"):
            signing_core.container.auth_service().check(_token(signing_core, -60))

    def test_one_with_the_signature_of_another_is_no_good(
        self, signing_core: SigningCore
    ) -> None:
        said = _token(signing_core).rpartition(".")[0]
        signature = _token(signing_core).rpartition(".")[2]

        with pytest.raises(AuthenticationException, match="Invalid token signature"):
            signing_core.container.auth_service().check(f"{said}.{signature}")


class TestCheckNew:
    def test_core_knows_the_key_of_the_token_from_then_on(
        self, signing_core: SigningCore
    ) -> None:
        auth_service = signing_core.container.auth_service()
        signing_core.keycloak.change_key()

        caller = auth_service.check_new(_token(signing_core), "renew the sign-in")

        assert caller.subject == "subject-ada"
        published = signing_core.keycloak.published_keys()["keys"]
        assert [key.kid for key in auth_service.given.keys] == [
            key["kid"] for key in published
        ]

    def test_one_that_is_no_good_says_nothing_against_who_asks(
        self, signing_core: SigningCore
    ) -> None:
        with pytest.raises(
            SignInUnavailableException,
            match="Cannot renew the sign-in because Keycloak gave a token that is no"
            " good: Token has expired",
        ):
            signing_core.container.auth_service().check_new(
                _token(signing_core, -60), "renew the sign-in"
            )
