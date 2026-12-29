"""Who a call is from: the check of its token by what Core gives, on the real Core."""

import pytest
from flask import Flask

from app.exceptions import AuthenticationException, SignInUnavailableException
from app.services.auth_service import LOCAL_ADMIN, AuthContext, AuthService
from app.services.container import ServiceContainer
from app.services.health_service import CheckStatus
from tests.support.core import RunningCore, tampered


@pytest.fixture
def auth_service(oidc_app: Flask) -> AuthService:
    """The check of an app that has heard from its Core."""
    service: AuthService = oidc_app.container.auth_service()
    return service


@pytest.fixture
def coreless(coreless_app: Flask) -> AuthService:
    """The check of an app whose Core is not there."""
    service: AuthService = coreless_app.container.auth_service()
    return service


class TestCallerOf:
    def test_it_is_who_core_signed_in(
        self, auth_service: AuthService, core: RunningCore
    ) -> None:
        token = core.token("subject-ada", ["editor", "baker"], "Ada", "ada@example.com")

        assert auth_service.caller_of(token) == AuthContext(
            subject="subject-ada",
            email="ada@example.com",
            name="Ada",
            roles={"editor", "baker"},
            let_in=True,
        )

    def test_a_service_has_no_name_and_no_email(
        self, auth_service: AuthService, core: RunningCore
    ) -> None:
        assert auth_service.caller_of(core.service_token("the-ferry")) == AuthContext(
            subject="the-ferry", email=None, name=None, roles={"editor"}, let_in=True
        )

    def test_whom_core_does_not_let_in_is_known_and_not_let_in(
        self, auth_service: AuthService, core: RunningCore
    ) -> None:
        caller = auth_service.caller_of(core.token("subject-ben", ["baker"]))

        assert (caller.subject, caller.let_in) == ("subject-ben", False)

    def test_a_token_that_is_no_good_says_why(
        self, auth_service: AuthService, core: RunningCore
    ) -> None:
        for token, why in (
            (None, "No valid token provided"),
            (core.token(expires_in=-60), "Token has expired"),
            (tampered(core.token()), "Invalid token signature"),
            ("no-token-at-all", "Invalid token: "),
        ):
            with pytest.raises(AuthenticationException, match=why):
                auth_service.caller_of(token)

    def test_nothing_is_said_of_anyone_before_core_answered(
        self, coreless: AuthService, core: RunningCore
    ) -> None:
        for token in (None, core.token(), core.token(expires_in=-60), "no-token"):
            with pytest.raises(
                SignInUnavailableException, match="Core hasn't answered"
            ):
                coreless.caller_of(token)

    def test_with_no_address_of_core_everyone_is_the_local_admin(
        self, container: ServiceContainer
    ) -> None:
        service = container.auth_service()

        assert not service.enabled
        for token in (None, "a-token-of-whoever"):
            assert service.caller_of(token) is LOCAL_ADMIN


class TestStartup:
    def test_with_no_address_of_core_it_reads_nothing(
        self, container: ServiceContainer
    ) -> None:
        service = container.auth_service()

        service.startup()

        assert service.caller_of(None) is LOCAL_ADMIN


class TestCheckReadiness:
    def test_it_says_whether_core_answers(
        self, auth_service: AuthService, coreless: AuthService
    ) -> None:
        assert auth_service.check_readiness().status is CheckStatus.OK
        missing = coreless.check_readiness()
        assert missing.status is CheckStatus.ERROR
        assert missing.detail is not None and "ConnectError" in missing.detail

    def test_the_app_is_ready_without_core(self, coreless_app: Flask) -> None:
        answer = coreless_app.test_client().get("/health/readyz")

        assert answer.status_code == 200
        check = answer.get_json()["checks"]["core"]
        assert (check["status"], check["critical"]) == ("error", False)

    def test_with_sign_in_off_there_is_nothing_to_say(
        self, container: ServiceContainer
    ) -> None:
        assert container.auth_service().check_readiness().status is CheckStatus.DISABLED
