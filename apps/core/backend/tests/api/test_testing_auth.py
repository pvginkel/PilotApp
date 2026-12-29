"""The suites' endpoints of the sign-in: a test person signed in and out again, and the
error of the next read."""

from collections.abc import Callable

import pytest
from flask.testing import FlaskClient

from tests.support.signing_core import SigningCore, cookies_set

SESSION = "/api/core/testing/auth/session"
CLEAR = "/api/core/testing/auth/clear"
FORCE_ERROR = "/api/core/testing/auth/force-error"
SELF = "/api/core/ui/auth/self"
RENEW = "/api/core/ui/auth/renew"
ADA = {"subject": "subject-ada", "roles": ["editor"]}


class TestCreateTestSession:
    def test_the_browser_has_what_the_real_way_back_leaves(
        self, signing_core: SigningCore
    ) -> None:
        browser = signing_core.browser()
        person = {**ADA, "name": "Ada Example", "email": "ada@example.com"}

        answer = browser.post(SESSION, json=person)

        assert answer.status_code == 201
        left = {
            name: (cookie["max-age"], cookie["path"], cookie["samesite"])
            for name, cookie in cookies_set(answer).items()
        }
        assert left.keys() == {"access_token", "refresh_token", "id_token"}
        assert left["access_token"] == ("300", "/", "Lax")
        said = browser.get(SELF).get_json()
        del said["renew_in"]
        assert said == person
        assert browser.post(RENEW).status_code == 200

    def test_it_gives_the_tokens_to_a_caller_without_cookies(
        self, signing_core: SigningCore
    ) -> None:
        answer = signing_core.browser().post(SESSION, json=ADA)

        left = cookies_set(answer)
        assert answer.get_json() == {
            name: left[name].value for name in ("access_token", "refresh_token")
        }

    def test_core_is_told_of_its_keycloak_by_then(
        self, make_signing_core: Callable[..., SigningCore]
    ) -> None:
        # The first test of a Core that has just started, before its first read.
        browser = make_signing_core().signed_in()

        assert browser.get(SELF).status_code == 200

    def test_a_token_may_have_run_out_by_then(self, signing_core: SigningCore) -> None:
        answer = signing_core.browser().post(SESSION, json={**ADA, "expires_in": -60})
        browser = signing_core.browser()
        browser.set_cookie("access_token", answer.get_json()["access_token"])

        assert browser.get(SELF).get_json()["error"] == "Token has expired"

    def test_it_asks_for_a_subject(self, signing_core: SigningCore) -> None:
        assert signing_core.browser().post(SESSION, json={}).status_code == 400

    def test_with_sign_in_off_nobody_can_be_signed_in(
        self, client: FlaskClient
    ) -> None:
        answer = client.post(SESSION, json=ADA)

        assert answer.status_code == 409
        assert "sign-in is off" in answer.get_json()["error"]


class TestClearTestSession:
    def test_the_browser_is_nobodys_and_the_sign_in_over(
        self, signing_core: SigningCore
    ) -> None:
        browser = signing_core.signed_in()
        refresh_token = browser.get_cookie("refresh_token")
        assert refresh_token is not None

        assert browser.post(CLEAR).status_code == 204

        assert browser.get(SELF).status_code == 401
        browser.set_cookie("refresh_token", refresh_token.value)
        assert browser.post(RENEW).status_code == 401

    def test_a_browser_that_is_nobodys_stays_so(
        self, signing_core: SigningCore
    ) -> None:
        assert signing_core.browser().post(CLEAR).status_code == 204


class TestForceAuthError:
    @pytest.mark.parametrize("status", [401, 403, 500, 503])
    def test_the_next_read_alone_answers_it_whoever_asks(
        self, signing_core: SigningCore, status: int
    ) -> None:
        browser = signing_core.signed_in()

        assert browser.post(f"{FORCE_ERROR}?status={status}").status_code == 204

        refused = signing_core.browser().get(SELF)
        assert refused.status_code == status
        assert "Simulated error" in refused.get_json()["error"]
        assert browser.get(SELF).status_code == 200

    def test_it_asks_which(self, signing_core: SigningCore) -> None:
        assert signing_core.browser().post(FORCE_ERROR).status_code == 400
