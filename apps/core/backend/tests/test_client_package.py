"""Core's client package on Core's own routes: what another app's backend does with
them, `pilot_core_client.kept` on `pilot_core_client.core`."""

import time
from collections.abc import Callable
from typing import Any

import pytest
from flask import request
from pilot_core_client.core import Core
from pilot_core_client.errors import RefusedError, UnavailableError
from pilot_core_client.kept import KeptCheck, KeptToken
from pilot_core_client.tokens import (
    CannotCheckYetError,
    TokenExpiredError,
    UnknownKeyError,
)

from app.services.fake_keycloak import Person
from tests.support.signing_core import AWAY, SigningCore

FERRY = ("the-ferry", "the-secret-of-the-ferry")
"""The name and the secret of an app."""

ADA = Person("subject-ada", "Ada Example", "ada@example.com", ["editor"])


def _token(core: SigningCore, expires_in: int = 300) -> str:
    token: str = core.keycloak.sign_in(ADA, expires_in)["access_token"]
    return token


@pytest.fixture
def kept(signing_core: SigningCore) -> KeptCheck:
    """What another app has of a Core that answers."""
    check = KeptCheck(Core(signing_core.url).sign_in_check)
    assert check.read()
    return check


class TestCore:
    def test_it_reads_what_a_sign_in_is_checked_with(
        self, signing_core: SigningCore
    ) -> None:
        given = Core(signing_core.url).sign_in_check()

        assert given == signing_core.container.auth_service().given

    def test_a_core_that_has_nothing_yet_is_no_answer(
        self, make_signing_core: Callable[..., SigningCore]
    ) -> None:
        core = make_signing_core()

        with pytest.raises(UnavailableError, match="503"):
            Core(core.url).sign_in_check()

    def test_a_core_that_is_not_there_is_none(self, signing_core: SigningCore) -> None:
        signing_core.stop()

        with pytest.raises(UnavailableError, match="ConnectError"):
            Core(signing_core.url).sign_in_check()

        signing_core.start_again()


class TestKeptCheck:
    def test_a_core_that_was_not_there_yet_comes(
        self, signing_core: SigningCore
    ) -> None:
        token = _token(signing_core)
        signing_core.stop()
        check = KeptCheck(Core(signing_core.url).sign_in_check, retry=0.05)
        check.start()
        time.sleep(0.2)
        with pytest.raises(CannotCheckYetError):
            check.check(token)

        signing_core.start_again()

        deadline = time.perf_counter() + 10
        while check.given is None:
            assert time.perf_counter() < deadline
            time.sleep(0.02)
        check.stop()
        assert check.check(token).subject == "subject-ada"

    def test_it_goes_on_while_core_is_stopped_and_after(
        self, signing_core: SigningCore, kept: KeptCheck
    ) -> None:
        signing_core.stop()
        assert not kept.read()

        assert kept.check(_token(signing_core)).let_in
        with pytest.raises(TokenExpiredError):
            kept.check(_token(signing_core, expires_in=-60))

        signing_core.start_again()
        assert kept.read()
        assert kept.check(_token(signing_core)).let_in

    def test_a_new_key_of_keycloaks_is_taken_once_core_has_it(
        self, signing_core: SigningCore, kept: KeptCheck
    ) -> None:
        signing_core.keycloak.change_key()
        # A browser gets no token that Core hasn't checked, by which it has the key.
        browser = signing_core.signed_in()
        assert browser.get("/api/core/ui/auth/self").status_code == 200

        assert kept.check(_token(signing_core)).let_in

    def test_a_made_up_token_is_refused_whether_core_answers_or_not(
        self, signing_core: SigningCore, kept: KeptCheck
    ) -> None:
        # Of a sign-in of the same names, with a key that no Core has.
        another = signing_core.keycloak.__class__(
            kept.given.issuer, kept.given.audience, kept.given.client, "a-secret"
        ).sign_in(ADA)["access_token"]
        for _ in range(2):
            with pytest.raises(UnknownKeyError):
                kept.check(another)
            signing_core.stop()

        signing_core.start_again()


@pytest.fixture
def ferrys(signing_core: SigningCore) -> KeptToken:
    """The token of an app that calls another one."""
    signing_core.keycloak.add_service(*FERRY, ["editor"])
    core = Core(signing_core.url)
    return KeptToken(lambda: core.app_token(*FERRY))


class TestAnAppCallsAnother:
    def test_the_one_that_is_called_reads_which_app_is_calling(
        self, ferrys: KeptToken, kept: KeptCheck
    ) -> None:
        caller = kept.check(ferrys.token())

        assert (caller.app, caller.let_in) == ("the-ferry", True)

    def test_a_persons_token_names_no_app(
        self, signing_core: SigningCore, kept: KeptCheck
    ) -> None:
        assert kept.check(_token(signing_core)).app is None

    def test_one_of_a_new_key_is_good_at_once(
        self, signing_core: SigningCore, ferrys: KeptToken, kept: KeptCheck
    ) -> None:
        signing_core.keycloak.change_key()

        assert kept.check(ferrys.token()).app == "the-ferry"

    def test_the_calls_after_the_first_ask_nobody(
        self, signing_core: SigningCore, ferrys: KeptToken
    ) -> None:
        first = ferrys.token()
        signing_core.stop()

        assert ferrys.token() == first

        signing_core.start_again()
        assert signing_core.keycloak.asked == ["client_credentials"]


class TestAppToken:
    def test_a_wrong_secret_is_a_refusal(self, signing_core: SigningCore) -> None:
        signing_core.keycloak.add_service(*FERRY, ["editor"])

        with pytest.raises(RefusedError) as refused:
            Core(signing_core.url).app_token("the-ferry", "another-secret")

        assert (refused.value.status, refused.value.error) == (401, "invalid_client")
        assert str(refused.value) == (
            "invalid_client: Invalid client or Invalid client credentials"
        )

    @pytest.mark.parametrize("away", AWAY)
    def test_while_keycloak_or_core_is_away_there_is_no_answer(
        self, signing_core: SigningCore, ferrys: KeptToken, away: str
    ) -> None:
        # In the suite, one that is not there is a Core that is not there too.
        signing_core.take_keycloak_away(away)

        with pytest.raises(UnavailableError, match="ConnectError|503") as failed:
            ferrys.token()

        assert FERRY[1] not in f"{failed.value} {failed.value.__cause__!r}"
        signing_core.bring_keycloak_back()
        assert ferrys.token()

    def test_a_core_that_never_heard_from_keycloak_has_none(
        self, make_signing_core: Callable[..., SigningCore]
    ) -> None:
        core = make_signing_core()
        core.keycloak.add_service(*FERRY, ["editor"])

        with pytest.raises(UnavailableError, match="503"):
            Core(core.url).app_token(*FERRY)

    @pytest.mark.parametrize(
        "answer",
        [
            ("Unauthorized", 401),
            ({"error": "Resource not found", "details": {}}, 404),
            ({"access_token": "a-token-of-the-ferrys"}, 200),
        ],
        ids=["not Core's word", "an older Core", "no end"],
    )
    def test_an_answer_that_is_of_no_use_is_none(
        self, make_signing_core: Callable[..., SigningCore], answer: tuple[Any, int]
    ) -> None:
        core = make_signing_core()
        core.app.before_request(
            lambda: answer if request.path == "/api/core/token" else None
        )

        with pytest.raises(UnavailableError) as failed:
            Core(core.url).app_token(*FERRY)

        assert "a-token-of-the-ferrys" not in str(failed.value)
