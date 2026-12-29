"""The sign-in's calls: the way to Keycloak and back, what it leaves in the browser, who
is signed in, the renewal and the sign-out."""

import re
import threading
from collections.abc import Callable
from typing import Any
from urllib.parse import parse_qs, urlsplit

import httpx
import jwt
import pytest
from flask.testing import FlaskClient
from werkzeug.test import TestResponse

from app.services.fake_keycloak import Person
from tests.support.signing_core import CLIENT, SECRET, SigningCore, cookies_set

LOGIN = "/api/core/ui/auth/login"
LOGOUT = "/api/core/ui/auth/logout"
SELF = "/api/core/ui/auth/self"
RENEW = "/api/core/ui/auth/renew"
CALLBACK = "/api/core/public/auth/callback"
SIGN_IN = "/api/core/public/sign-in"

COOKIES = ("access_token", "refresh_token", "id_token")
"""What a sign-in leaves in the browser."""

AWAY = ("there is none", "it is silent", "it answers an error")
"""How Keycloak is away: no connection, no answer in time, or an error of its own."""

ADA = {
    "subject": "subject-ada",
    "name": "Ada Example",
    "email": "ada@example.com",
    "roles": "editor",
}

FORGOTTEN = dict.fromkeys(COOKIES, ("", "/", "", "0"))
"""Each cookie as it is cleared: its value, its path, its domain and its life."""


def _kept(browser: FlaskClient) -> dict[str, str | None]:
    """What the browser has of a sign-in."""
    held = {name: browser.get_cookie(name) for name in COOKIES}
    return {name: cookie and cookie.value for name, cookie in held.items()}


def _cleared(answer: TestResponse) -> dict[str, tuple[str, str, str, str]]:
    return {
        name: (cookie.value, cookie["path"], cookie["domain"], cookie["max-age"])
        for name, cookie in cookies_set(answer).items()
    }


def _to_the_form(browser: FlaskClient, leads_to: str = "/") -> str:
    """The address of Keycloak's form, as Core sends the browser there."""
    answer = browser.get(LOGIN, query_string={"redirect": leads_to})
    assert answer.status_code == 302
    location: str = answer.location
    return location


def _fill_in(browser: FlaskClient, form: str, **person: str) -> str:
    """The address of the way back, once Keycloak's form is filled in."""
    asked = urlsplit(form)
    answer = browser.post(f"{asked.path}?{asked.query}", data=ADA | person)
    assert answer.status_code == 302, answer.get_data(as_text=True)
    location: str = answer.location
    return location


class TestLogin:
    def test_it_leads_to_keycloaks_form_with_the_way_back_on_the_same_host(
        self, signing_core: SigningCore
    ) -> None:
        form = urlsplit(_to_the_form(signing_core.browser()))

        assert form.path == "/api/core/testing/keycloak/protocol/openid-connect/auth"
        asked = {name: value for name, [value] in parse_qs(form.query).items()}
        assert re.fullmatch(r"[\w-]{43}", asked.pop("code_challenge"))
        assert asked.pop("state")
        assert asked == {
            "client_id": CLIENT,
            "response_type": "code",
            "redirect_uri": f"http://localhost{CALLBACK}",
            "scope": "openid profile email",
            "code_challenge_method": "S256",
        }

    def test_the_way_back_is_on_the_host_that_the_browser_used(
        self, signing_core: SigningCore
    ) -> None:
        answer = signing_core.browser().get(
            LOGIN,
            query_string={"redirect": "/"},
            headers={
                "X-Forwarded-Proto": "https",
                "X-Forwarded-Host": "pilot.example.com",
            },
        )

        [back] = parse_qs(urlsplit(answer.location).query)["redirect_uri"]
        assert back == f"https://pilot.example.com{CALLBACK}"

    @pytest.mark.parametrize(
        "leads_to",
        [
            "https://elsewhere.example.com/",
            "//elsewhere.example.com/",
            "/\\elsewhere.example.com/",
            "/\t/elsewhere.example.com/",
            "projects",
        ],
    )
    def test_it_leads_back_to_no_other_site(
        self, signing_core: SigningCore, leads_to: str
    ) -> None:
        answer = signing_core.browser().get(LOGIN, query_string={"redirect": leads_to})

        assert answer.status_code == 400
        assert "Invalid redirect URL" in answer.get_json()["error"]

    def test_it_asks_where_to_lead_back_to(self, signing_core: SigningCore) -> None:
        answer = signing_core.browser().get(LOGIN)

        assert answer.status_code == 400
        assert "Missing required 'redirect'" in answer.get_json()["error"]

    def test_there_is_no_way_to_a_keycloak_that_never_answered(
        self, make_signing_core: Callable[..., SigningCore]
    ) -> None:
        answer = (
            make_signing_core().browser().get(LOGIN, query_string={"redirect": "/"})
        )

        assert answer.status_code == 503
        assert answer.get_json()["code"] == "SIGN_IN_UNAVAILABLE"

    def test_with_sign_in_off_there_is_none(self, client: FlaskClient) -> None:
        answer = client.get(LOGIN, query_string={"redirect": "/"})

        assert answer.status_code == 400
        assert answer.get_json()["error"] == "Authentication is not enabled"


class TestCallback:
    def test_whoever_fills_in_the_form_is_signed_in_and_where_they_were_going(
        self, signing_core: SigningCore
    ) -> None:
        browser = signing_core.browser()
        assert browser.get(SELF).status_code == 401

        back = _fill_in(browser, _to_the_form(browser, "/projects/7?tab=files#end"))
        answer = browser.get(back)

        assert back.startswith(f"http://localhost{CALLBACK}?")
        assert (answer.status_code, answer.location) == (
            302,
            "/projects/7?tab=files#end",
        )
        assert browser.get(SELF).get_json()["subject"] == "subject-ada"

    @pytest.mark.parametrize("secure", [True, False])
    def test_it_leaves_the_three_cookies_that_a_sign_in_has_always_left(
        self, make_signing_core: Callable[..., SigningCore], secure: bool
    ) -> None:
        core = make_signing_core(oidc_cookie_secure=secure)
        core.container.auth_service().read_at_first()
        browser = core.browser()

        answer = browser.get(_fill_in(browser, _to_the_form(browser)))

        left = cookies_set(answer)
        assert {
            name: (int(cookie["max-age"]), cookie["path"], cookie["domain"])
            for name, cookie in left.items()
        } == {
            # Keycloak's `expires_in`, and the end that the refresh token says itself.
            "access_token": (300, "/", ""),
            "refresh_token": (pytest.approx(1800, abs=5), "/", ""),
            "id_token": (300, "/", ""),
        }
        assert {
            (cookie["httponly"], cookie["samesite"], bool(cookie["secure"]))
            for cookie in left.values()
        } == {(True, "Lax", secure)}
        assert _kind_of_each_token(left) == {
            "access_token": "Bearer",
            "refresh_token": "Refresh",
            "id_token": "ID",
        }

    def test_a_code_that_keycloak_refuses_signs_nobody_in(
        self, signing_core: SigningCore
    ) -> None:
        browser = signing_core.browser()
        back = _fill_in(browser, _to_the_form(browser))
        browser.get(back)

        another = signing_core.browser()
        answer = another.get(back)

        assert answer.status_code == 401
        assert "Code not valid" in answer.get_json()["error"]
        assert not cookies_set(answer)

    @pytest.mark.parametrize("away", AWAY)
    def test_a_keycloak_that_is_away_leaves_the_browser_as_it_is(
        self, signing_core: SigningCore, away: str
    ) -> None:
        browser = signing_core.browser()
        back = _fill_in(browser, _to_the_form(browser))
        _take_away(signing_core, away)

        answer = browser.get(back)

        assert answer.status_code == 503
        assert not cookies_set(answer)
        _bring_back(signing_core, away)

    def test_a_refusal_of_cores_own_client_is_none_of_the_persons(
        self, signing_core: SigningCore
    ) -> None:
        browser = signing_core.browser()
        back = _fill_in(browser, _to_the_form(browser))
        signing_core.keycloak.client_secret = "another-secret"

        assert browser.get(back).status_code == 503

    @pytest.mark.parametrize("missing", ["code", "state"])
    def test_it_asks_for_what_keycloak_sends(
        self, signing_core: SigningCore, missing: str
    ) -> None:
        brought = {"code": "a-code", "state": "a-state"}
        del brought[missing]

        answer = signing_core.browser().get(CALLBACK, query_string=brought)

        assert answer.status_code == 400
        assert f"Missing '{missing}' parameter" in answer.get_json()["error"]

    @pytest.mark.parametrize("state", ["made-up", "ångström", ""])
    def test_a_state_that_core_did_not_write_is_refused(
        self, signing_core: SigningCore, state: str
    ) -> None:
        answer = signing_core.browser().get(
            CALLBACK, query_string={"code": "a-code", "state": state}
        )

        assert answer.status_code == 400

    def test_with_sign_in_off_nobody_comes_back(self, client: FlaskClient) -> None:
        answer = client.get(CALLBACK, query_string={"code": "a", "state": "b"})

        assert answer.status_code == 400
        assert answer.get_json()["error"] == "Authentication is not enabled"


class TestGetCurrentUser:
    def test_it_is_who_signed_in_and_says_when_to_renew(
        self, signing_core: SigningCore
    ) -> None:
        browser = signing_core.signed_in(name="Ada Example", email="ada@example.com")

        answer = browser.get(SELF)

        assert answer.status_code == 200
        said = answer.get_json()
        # A minute ahead of the end of Keycloak's five.
        assert said.pop("renew_in") == pytest.approx(240, abs=5)
        assert said == {
            "subject": "subject-ada",
            "name": "Ada Example",
            "email": "ada@example.com",
            "roles": ["editor"],
        }

    def test_a_sign_in_that_is_about_to_run_out_is_to_be_renewed_now(
        self, signing_core: SigningCore
    ) -> None:
        browser = signing_core.signed_in(expires_in=20)

        assert browser.get(SELF).get_json()["renew_in"] == 0

    def test_without_a_sign_in_it_is_nobody(self, signing_core: SigningCore) -> None:
        answer = signing_core.browser().get(SELF)

        assert answer.status_code == 401
        assert not cookies_set(answer)

    def test_one_that_ran_out_is_not_renewed_and_not_cleared(
        self, signing_core: SigningCore
    ) -> None:
        browser = signing_core.signed_in()
        ran_out = signing_core.keycloak.sign_in(
            Person("subject-ada", roles=["editor"]), expires_in=-60
        )["access_token"]
        browser.set_cookie("access_token", ran_out)

        answer = browser.get(SELF)

        assert answer.status_code == 401
        assert answer.get_json()["error"] == "Token has expired"
        assert not cookies_set(answer)
        assert signing_core.keycloak.asked == []

    def test_a_person_without_the_role_has_no_access(
        self, signing_core: SigningCore
    ) -> None:
        answer = signing_core.signed_in(roles=["reader"]).get(SELF)

        assert answer.status_code == 403
        assert not cookies_set(answer)

    def test_with_sign_in_off_it_is_the_local_admin_whose_sign_in_never_ends(
        self, client: FlaskClient
    ) -> None:
        answer = client.get(SELF)

        assert answer.status_code == 200
        assert answer.get_json() == {
            "subject": "local-user",
            "name": "Local Admin",
            "email": "admin@local",
            "roles": ["admin"],
            "renew_in": None,
        }


class TestRenew:
    def test_it_leaves_two_new_cookies_and_the_third_as_it_is(
        self, signing_core: SigningCore
    ) -> None:
        browser = signing_core.signed_in(expires_in=20)
        before = _kept(browser)

        answer = browser.post(RENEW)

        assert answer.status_code == 200
        assert answer.get_json() == {"renew_in": 240}
        left = cookies_set(answer)
        assert {
            name: (
                int(cookie["max-age"]),
                cookie["path"],
                cookie["domain"],
                cookie["httponly"],
                cookie["samesite"],
            )
            for name, cookie in left.items()
        } == {
            "access_token": (300, "/", "", True, "Lax"),
            "refresh_token": (pytest.approx(1800, abs=5), "/", "", True, "Lax"),
        }
        after = _kept(browser)
        assert after["access_token"] != before["access_token"]
        assert after["refresh_token"] != before["refresh_token"]
        assert after["id_token"] == before["id_token"]
        assert browser.get(SELF).get_json()["subject"] == "subject-ada"

    def test_the_refresh_cookie_alone_is_enough(
        self, signing_core: SigningCore
    ) -> None:
        browser = signing_core.signed_in()
        browser.delete_cookie("access_token")
        browser.delete_cookie("id_token")
        assert browser.get(SELF).status_code == 401

        assert browser.post(RENEW).status_code == 200

        assert browser.get(SELF).status_code == 200

    def test_it_asks_for_no_role(self, signing_core: SigningCore) -> None:
        browser = signing_core.signed_in(roles=[])

        assert browser.post(RENEW).status_code == 200

        assert browser.get(SELF).status_code == 403

    def test_no_other_call_renews(self, signing_core: SigningCore) -> None:
        browser = signing_core.signed_in()
        browser.delete_cookie("access_token")

        answer = browser.get("/api/core/ui/ui-setup")

        assert answer.status_code == 401
        assert not cookies_set(answer)
        assert signing_core.keycloak.asked == []

    def test_without_a_refresh_cookie_there_is_nothing_to_renew(
        self, signing_core: SigningCore
    ) -> None:
        browser = signing_core.signed_in()
        browser.delete_cookie("refresh_token")

        answer = browser.post(RENEW)

        assert answer.status_code == 401
        assert not cookies_set(answer)
        assert signing_core.keycloak.asked == []

    def test_only_keycloaks_word_that_it_is_over_clears_the_cookies(
        self, signing_core: SigningCore
    ) -> None:
        browser = signing_core.signed_in()
        signing_core.keycloak.end_sign_ins()

        answer = browser.post(RENEW)

        assert answer.status_code == 401
        assert "Session not active" in answer.get_json()["error"]
        assert _cleared(answer) == FORGOTTEN
        assert _kept(browser) == dict.fromkeys(COOKIES)

    @pytest.mark.parametrize("away", AWAY)
    def test_a_keycloak_that_is_away_signs_nobody_out(
        self, signing_core: SigningCore, away: str
    ) -> None:
        browser = signing_core.signed_in()
        before = _kept(browser)
        _take_away(signing_core, away)

        answer = browser.post(RENEW)

        assert answer.status_code == 503
        assert not cookies_set(answer)
        assert _kept(browser) == before
        _bring_back(signing_core, away)
        assert browser.post(RENEW).status_code == 200

    def test_a_refusal_of_cores_own_client_signs_nobody_out(
        self, signing_core: SigningCore
    ) -> None:
        browser = signing_core.signed_in()
        signing_core.keycloak.client_secret = "another-secret"

        answer = browser.post(RENEW)

        assert answer.status_code == 503
        assert "invalid_client" in answer.get_json()["error"]
        assert not cookies_set(answer)
        signing_core.keycloak.client_secret = SECRET
        assert browser.post(RENEW).status_code == 200

    def test_two_tabs_at_the_same_moment_and_one_a_little_later_get_one_answer(
        self, signing_core: SigningCore
    ) -> None:
        browser = signing_core.signed_in()
        refresh_token = _kept(browser)["refresh_token"]
        assert refresh_token is not None
        signing_core.keycloak.start_outage(silent=True)
        answers: list[TestResponse] = []

        def renew() -> None:
            tab = signing_core.browser()
            tab.set_cookie("refresh_token", refresh_token)
            answers.append(tab.post(RENEW))

        tabs = [threading.Thread(target=renew) for _ in range(2)]
        for tab in tabs:
            tab.start()
        signing_core.keycloak.end_outage()
        for tab in tabs:
            tab.join(10)
        # The browser has the first answer's cookies by now.
        browser.set_cookie(
            "refresh_token", cookies_set(answers[0])["refresh_token"].value
        )
        answers.append(browser.post(RENEW))

        assert [answer.status_code for answer in answers] == [200] * 3
        assert len({_tokens_left(answer) for answer in answers}) == 1
        assert signing_core.keycloak.asked == ["refresh_token"]

    def test_with_sign_in_off_there_is_nothing_that_ends(
        self, client: FlaskClient
    ) -> None:
        answer = client.post(RENEW)

        assert (answer.status_code, answer.get_json()) == (200, {"renew_in": None})


class TestLogout:
    def test_it_ends_the_sign_in_here_and_at_keycloak(
        self, signing_core: SigningCore
    ) -> None:
        browser = signing_core.signed_in()
        before = _kept(browser)

        answer = browser.get(LOGOUT, query_string={"redirect": "/goodbye"})

        assert _cleared(answer) == FORGOTTEN
        assert _kept(browser) == dict.fromkeys(COOKIES)
        asked = urlsplit(answer.location)
        assert parse_qs(asked.query) == {
            "client_id": [CLIENT],
            "post_logout_redirect_uri": ["http://localhost/goodbye"],
            "id_token_hint": [before["id_token"]],
        }
        ended = browser.get(f"{asked.path}?{asked.query}")
        assert ended.location == "http://localhost/goodbye"
        browser.set_cookie("refresh_token", before["refresh_token"] or "")
        assert browser.post(RENEW).status_code == 401

    def test_without_the_id_token_keycloak_gets_no_hint(
        self, signing_core: SigningCore
    ) -> None:
        browser = signing_core.signed_in()
        browser.delete_cookie("id_token")

        answer = browser.get(LOGOUT)

        assert "id_token_hint" not in answer.location
        assert _kept(browser) == dict.fromkeys(COOKIES)

    def test_a_person_without_the_role_can_sign_out(
        self, signing_core: SigningCore
    ) -> None:
        browser = signing_core.signed_in(roles=[])

        assert browser.get(LOGOUT).status_code == 302

        assert _kept(browser) == dict.fromkeys(COOKIES)

    def test_with_a_keycloak_that_never_answered_the_browser_forgets_it_all_the_same(
        self, make_signing_core: Callable[..., SigningCore]
    ) -> None:
        browser = make_signing_core().browser()
        for name in COOKIES:
            browser.set_cookie(name, "left-by-a-sign-in")

        answer = browser.get(LOGOUT, query_string={"redirect": "/goodbye"})

        assert (answer.status_code, answer.location) == (302, "/goodbye")
        assert _kept(browser) == dict.fromkeys(COOKIES)

    def test_it_leads_to_no_other_site(self, signing_core: SigningCore) -> None:
        answer = signing_core.browser().get(
            LOGOUT, query_string={"redirect": "https://elsewhere.example.com/"}
        )

        assert answer.status_code == 400

    def test_with_sign_in_off_it_leads_straight_back(self, client: FlaskClient) -> None:
        answer = client.get(LOGOUT, query_string={"redirect": "/goodbye"})

        assert (answer.status_code, answer.location) == (302, "/goodbye")


class TestGetSignInCheck:
    def test_anyone_gets_all_of_it(self, signing_core: SigningCore) -> None:
        answer = signing_core.browser().get(SIGN_IN)

        assert answer.status_code == 200
        assert answer.get_json() == {
            "issuer": f"{signing_core.url}/api/core/testing/keycloak",
            "audience": CLIENT,
            "client": CLIENT,
            "role": "editor",
            "role_claims": [
                ["realm_access", "roles"],
                ["resource_access", CLIENT, "roles"],
            ],
            "algorithms": ["RS256", "RS384", "RS512"],
            "keys": signing_core.keycloak.published_keys()["keys"],
        }

    def test_there_is_none_of_it_before_keycloak_answered(
        self, make_signing_core: Callable[..., SigningCore]
    ) -> None:
        answer = make_signing_core().browser().get(SIGN_IN)

        assert answer.status_code == 503
        assert answer.get_json()["code"] == "SIGN_IN_UNAVAILABLE"

    def test_it_stays_while_keycloak_is_away(self, signing_core: SigningCore) -> None:
        before = signing_core.browser().get(SIGN_IN).get_json()
        signing_core.keycloak.start_outage()
        signing_core.container.auth_service().read_at_first()

        assert signing_core.browser().get(SIGN_IN).get_json() == before

    def test_with_sign_in_off_it_does_not_say_so(self, client: FlaskClient) -> None:
        assert client.get(SIGN_IN).status_code == 503


def _take_away(core: SigningCore, away: str) -> None:
    if away == "there is none":
        core.stop()
        return
    core.keycloak.start_outage(silent=away == "it is silent")
    # What is no answer in time comes sooner than on a stage.
    core.container.oidc_client_service()._http.timeout = httpx.Timeout(0.5)


def _bring_back(core: SigningCore, away: str) -> None:
    if away == "there is none":
        core.start_again()
    else:
        core.keycloak.end_outage()


def _tokens_left(answer: TestResponse) -> tuple[tuple[str, str], ...]:
    left = cookies_set(answer)
    return tuple(sorted((name, cookie.value) for name, cookie in left.items()))


def _kind_of_each_token(left: dict[str, Any]) -> dict[str, str]:
    return {
        name: jwt.decode(cookie.value, options={"verify_signature": False})["typ"]
        for name, cookie in left.items()
    }
