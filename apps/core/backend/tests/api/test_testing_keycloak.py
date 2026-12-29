"""The fake Keycloak as a browser and a test meet it: its pages, and what a test has it
do. What Core asks it for is in `test_auth.py`, by Core's own calls."""

from urllib.parse import parse_qs, urlsplit

import pytest

from app.services.oidc_client_service import pkce_challenge
from tests.support.signing_core import CLIENT, SECRET, SigningCore

KEYCLOAK = "/api/core/testing/keycloak"
PROTOCOL = f"{KEYCLOAK}/protocol/openid-connect"
RENEW = "/api/core/ui/auth/renew"
SELF = "/api/core/ui/auth/self"
BACK = "http://localhost/api/core/public/auth/callback"

ASKED = {
    "client_id": CLIENT,
    "response_type": "code",
    "redirect_uri": BACK,
    "scope": "openid profile email",
    "state": "a-state",
    "code_challenge": pkce_challenge("a-verifier"),
    "code_challenge_method": "S256",
}


def _code(core: SigningCore) -> str:
    answer = core.browser().post(
        f"{PROTOCOL}/auth", query_string=ASKED, data={"subject": "subject-ada"}
    )
    [code] = parse_qs(urlsplit(answer.location).query)["code"]
    return code


class TestTheForm:
    def test_it_is_a_page_to_fill_in(self, signing_core: SigningCore) -> None:
        page = signing_core.browser().get(f"{PROTOCOL}/auth", query_string=ASKED)

        assert page.status_code == 200
        assert page.mimetype == "text/html"
        for name in ("subject", "name", "email", "roles"):
            assert f'name="{name}"' in page.get_data(as_text=True)

    @pytest.mark.parametrize(
        ("name", "value"),
        [
            ("client_id", "another-app"),
            ("response_type", "token"),
            ("code_challenge_method", "plain"),
            ("code_challenge", ""),
            ("redirect_uri", ""),
            ("scope", "email"),
        ],
    )
    def test_there_is_none_for_a_request_that_keycloak_would_refuse(
        self, signing_core: SigningCore, name: str, value: str
    ) -> None:
        answer = signing_core.browser().get(
            f"{PROTOCOL}/auth", query_string=ASKED | {name: value}
        )

        assert answer.status_code == 400


class TestTokens:
    @pytest.mark.parametrize(
        ("other", "status", "error"),
        [
            ({}, 200, None),
            ({"client_secret": "another-secret"}, 401, "invalid_client"),
            ({"code": "made-up"}, 400, "invalid_grant"),
            ({"code_verifier": "another-verifier"}, 400, "invalid_grant"),
            ({"redirect_uri": "http://localhost/"}, 400, "invalid_grant"),
            ({"grant_type": "password"}, 400, "unsupported_grant_type"),
        ],
    )
    def test_a_code_is_good_with_all_that_belongs_to_it(
        self,
        signing_core: SigningCore,
        other: dict[str, str],
        status: int,
        error: str | None,
    ) -> None:
        form = {
            "grant_type": "authorization_code",
            "client_id": CLIENT,
            "client_secret": SECRET,
            "redirect_uri": BACK,
            "code_verifier": "a-verifier",
        }

        answer = signing_core.browser().post(
            f"{PROTOCOL}/token", data={**form, "code": _code(signing_core), **other}
        )

        assert answer.status_code == status
        assert answer.get_json().get("error") == error

    def test_a_service_gets_one_for_its_name_and_its_secret(
        self, signing_core: SigningCore
    ) -> None:
        browser = signing_core.browser()
        ferry = {"client_id": "the-ferry", "client_secret": "its-secret"}
        form = {"grant_type": "client_credentials", **ferry}
        assert browser.post(f"{PROTOCOL}/token", data=form).status_code == 401

        added = browser.post(
            f"{KEYCLOAK}/services", json={**ferry, "roles": ["editor"], "expires_in": 9}
        )

        assert added.status_code == 204
        answer = browser.post(f"{PROTOCOL}/token", data=form).get_json()
        assert (answer["expires_in"], answer["token_type"]) == (9, "Bearer")
        caller = signing_core.container.auth_service().check(answer["access_token"])
        assert (caller.app, caller.let_in) == ("the-ferry", True)
        form["client_secret"] = "another-secret"
        assert browser.post(f"{PROTOCOL}/token", data=form).status_code == 401

    @pytest.mark.parametrize("token", ["", "made-up"])
    def test_a_made_up_refresh_token_is_refused(
        self, signing_core: SigningCore, token: str
    ) -> None:
        browser = signing_core.browser()
        browser.set_cookie("refresh_token", token)

        assert browser.post(RENEW).status_code == 401


class TestTheSignOut:
    def test_without_a_hint_keycloak_asks_first(
        self, signing_core: SigningCore
    ) -> None:
        browser = signing_core.browser()
        asked = {"post_logout_redirect_uri": "http://localhost/goodbye"}

        page = browser.get(f"{PROTOCOL}/logout", query_string=asked)
        answer = browser.post(f"{PROTOCOL}/logout", query_string=asked)

        assert "<title>Sign out</title>" in page.get_data(as_text=True)
        assert answer.location == "http://localhost/goodbye"


class TestWhatATestHasItDo:
    @pytest.mark.parametrize("silent", [True, False])
    def test_it_is_away_and_back(self, signing_core: SigningCore, silent: bool) -> None:
        browser = signing_core.signed_in()
        address = f"{KEYCLOAK}/outage"
        assert browser.post(address, json={"silent": silent}).status_code == 204
        if not silent:
            assert browser.post(RENEW).status_code == 503

        assert browser.delete(address).status_code == 204

        assert browser.post(RENEW).status_code == 200

    def test_it_refuses_every_sign_in_that_there_was(
        self, signing_core: SigningCore
    ) -> None:
        browser = signing_core.signed_in()

        assert browser.delete(f"{KEYCLOAK}/sign-ins").status_code == 204

        assert browser.get(SELF).status_code == 200
        assert browser.post(RENEW).status_code == 401
        assert signing_core.signed_in().post(RENEW).status_code == 200

    def test_it_signs_with_another_key(self, signing_core: SigningCore) -> None:
        before = signing_core.signed_in()
        known = len(signing_core.keycloak.published_keys()["keys"])

        assert before.post(f"{KEYCLOAK}/key").status_code == 204

        assert len(signing_core.keycloak.published_keys()["keys"]) == known + 1
        for browser in (before, signing_core.signed_in()):
            assert browser.get(SELF).status_code == 200
