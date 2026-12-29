"""What Core makes of Keycloak's answers: which are a refusal of the sign-in, and which
are none."""

from collections.abc import Callable
from typing import Any

import pytest
from flask import Flask, request
from pilot_core_client.errors import UnavailableError

from app.exceptions import (
    AuthenticationException,
    SignInUnavailableException,
    TokenRefusedException,
)
from app.services.fake_keycloak import Person
from app.services.health_service import CheckStatus
from app.services.oidc_client_service import OidcClientService
from tests.support.signing_core import SigningCore

DESCRIPTION = "/.well-known/openid-configuration"
KEYS = "/protocol/openid-connect/certs"
TOKEN = "/protocol/openid-connect/token"

type Said = dict[str, tuple[Any, int]]


@pytest.fixture
def said() -> Said:
    """What the suite's Keycloak answers at the end of an address in place of its own
    word: what whatever stands before a real one says for it."""
    return {}


@pytest.fixture
def core(make_signing_core: Callable[..., SigningCore], said: Said) -> SigningCore:
    core = make_signing_core()

    @core.app.before_request
    def say() -> Any:
        for address, answer in said.items():
            if request.path.endswith(address):
                return answer
        return None

    return core


@pytest.fixture
def keycloak(core: SigningCore) -> OidcClientService:
    """Core's client, which knows where Keycloak answers."""
    core.container.auth_service().read_at_first()
    return core.container.oidc_client_service()


@pytest.fixture
def refresh_token(core: SigningCore) -> str:
    token: str = core.keycloak.sign_in(Person("subject-ada"))["refresh_token"]
    return token


class TestReadSignInCheck:
    def test_it_is_what_keycloak_says_with_what_core_is_told(
        self, core: SigningCore
    ) -> None:
        given = core.container.oidc_client_service().read_sign_in_check()

        assert (given.issuer, given.audience, given.client, given.role) == (
            core.settings.oidc_issuer_url,
            core.settings.oidc_audience,
            core.settings.oidc_client_id,
            "editor",
        )
        published = core.keycloak.published_keys()["keys"]
        assert [key.model_dump() for key in given.keys] == published

    @pytest.mark.parametrize(
        ("address", "answer"),
        [
            (DESCRIPTION, ("Bad Gateway", 502)),
            (DESCRIPTION, ("<html>", 200)),
            (DESCRIPTION, ({"token_endpoint": "/token"}, 200)),
            (KEYS, ("Internal Server Error", 500)),
            (KEYS, ({}, 200)),
            (KEYS, ({"keys": []}, 200)),
        ],
    )
    def test_a_part_of_it_is_nothing(
        self, core: SigningCore, said: Said, address: str, answer: tuple[Any, int]
    ) -> None:
        said[address] = answer

        with pytest.raises(UnavailableError):
            core.container.oidc_client_service().read_sign_in_check()

        # Nor does Core know from it where to send anyone.
        assert core.container.oidc_client_service().end_session_endpoint is None


class TestRefreshAccessToken:
    def test_a_grant_that_is_no_longer_good_is_a_refusal(
        self, keycloak: OidcClientService, said: Said, refresh_token: str
    ) -> None:
        said[TOKEN] = ({"error": "invalid_grant"}, 400)

        with pytest.raises(AuthenticationException):
            keycloak.refresh_access_token(refresh_token)

    @pytest.mark.parametrize(
        "answer",
        [
            ({"error": "unauthorized_client"}, 401),
            ({"error": "invalid_client", "error_description": "It changed"}, 401),
            ({"error": "server_error"}, 500),
            ({"error": "invalid_grant"}, 502),
            ("Not Found", 404),
            ({"message": "slow down"}, 429),
            ("<html>", 200),
            ({"access_token": "a-token"}, 200),
        ],
    )
    def test_nothing_else_is(
        self,
        keycloak: OidcClientService,
        said: Said,
        refresh_token: str,
        answer: tuple[Any, int],
    ) -> None:
        said[TOKEN] = answer

        with pytest.raises(SignInUnavailableException):
            keycloak.refresh_access_token(refresh_token)

    def test_no_answer_is_none(
        self, core: SigningCore, keycloak: OidcClientService, refresh_token: str
    ) -> None:
        core.stop()

        with pytest.raises(SignInUnavailableException, match="didn't answer"):
            keycloak.refresh_access_token(refresh_token)

        core.start_again()

    def test_an_answer_that_cannot_be_read_is_not_told(
        self,
        keycloak: OidcClientService,
        said: Said,
        refresh_token: str,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        said[TOKEN] = ({"access_token": "a-token-of-adas"}, 200)

        with pytest.raises(SignInUnavailableException) as refused:
            keycloak.refresh_access_token(refresh_token)

        assert "a-token-of-adas" not in f"{refused.value} {refused.value.__cause__}"
        assert refresh_token not in caplog.text


class TestAppToken:
    @pytest.mark.parametrize(
        "answer",
        [
            ({"error": "unauthorized_client", "error_description": "It is off"}, 401),
            ({"error": "invalid_client"}, 400),
            ({"error": "a-newer-kind", "error_description": "Said later"}, 400),
        ],
    )
    def test_a_refusal_is_told_in_keycloaks_words(
        self, keycloak: OidcClientService, said: Said, answer: tuple[Any, int]
    ) -> None:
        said[TOKEN] = answer

        with pytest.raises(TokenRefusedException) as refused:
            keycloak.app_token("the-ferry", "its-secret")

        told = refused.value.refusal.model_dump(exclude_unset=True)
        assert (told, refused.value.status_code) == answer

    @pytest.mark.parametrize(
        "answer",
        [
            ("Unauthorized", 401),
            ({"error": "invalid_request", "error_description": "HTTPS required"}, 403),
            ({"error": "Realm does not exist"}, 404),
            ({"error": "slow_down"}, 429),
            ({"error": "server_error"}, 500),
            ({"error": "invalid_client"}, 502),
            ("<html>", 200),
            ({"access_token": "a-token"}, 200),
        ],
    )
    def test_nothing_else_is_a_refusal(
        self, keycloak: OidcClientService, said: Said, answer: tuple[Any, int]
    ) -> None:
        said[TOKEN] = answer

        with pytest.raises(SignInUnavailableException):
            keycloak.app_token("the-ferry", "its-secret")

    def test_an_answer_that_cannot_be_read_is_not_told(
        self, keycloak: OidcClientService, said: Said
    ) -> None:
        said[TOKEN] = ({"access_token": "a-token-of-the-ferrys"}, 200)

        with pytest.raises(SignInUnavailableException) as failed:
            keycloak.app_token("the-ferry", "its-secret")

        told = f"{failed.value} {failed.value.__cause__!r}"
        assert "a-token-of-the-ferrys" not in told


class TestCheckReadiness:
    def test_readyz_says_whether_keycloak_answers_and_does_not_go_by_it(
        self, core: SigningCore, keycloak: OidcClientService
    ) -> None:
        core.keycloak.start_outage()
        away = core.browser().get("/health/readyz")
        core.keycloak.end_outage()
        back = core.browser().get("/health/readyz")

        assert (away.status_code, away.get_json()["ready"]) == (200, True)
        assert away.get_json()["checks"]["keycloak"] == {
            "status": "error",
            "critical": False,
            "detail": "Keycloak answered 503",
        }
        assert back.get_json()["checks"]["keycloak"]["status"] == "ok"

    def test_with_sign_in_off_there_is_none_to_ask(self, app: Flask) -> None:
        keycloak = app.container.oidc_client_service()  # type: ignore[attr-defined]

        assert keycloak.check_readiness().status is CheckStatus.DISABLED
