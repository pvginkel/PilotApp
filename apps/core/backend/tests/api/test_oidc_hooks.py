"""The gate of the API: how a route's caller is checked goes by the address it is at."""

import re
from collections.abc import Callable

import pytest
from flask import Flask
from flask.testing import FlaskClient

from app.utils.auth import get_auth_context, public
from tests.support.signing_core import SigningCore, cookies_set

SCREENS = "/api/core/ui/ships"
SERVICES = "/api/core/ships"
ANYONES = "/api/core/public/ships"
PLANTED = {"api.ui.ships": SCREENS, "api.ships": SERVICES, "api.public.ships": ANYONES}

OPEN_TO_ANYONE = {
    "GET /api/core/public/auth/callback",
    "GET /api/core/public/sign-in",
    "GET /api/core/ui/auth/login",
    "GET /api/core/ui/auth/logout",
}
"""What answers a caller who brings nothing, but for the suites' own."""


@pytest.fixture
def signing_core(make_signing_core: Callable[..., SigningCore]) -> SigningCore:
    """With a route of the test's own at each kind of address, which says who calls it.
    Flask has it inside the blueprints that its endpoint's name says."""
    core = make_signing_core()
    for endpoint, rule in PLANTED.items():
        core.app.add_url_rule(rule, endpoint, _who_calls)
    core.app.add_url_rule(f"{SERVICES}/any", "api.any", public(lambda: ""))
    core.container.auth_service().read_at_first()
    return core


def _who_calls() -> dict[str, str | None]:
    caller = get_auth_context()
    if caller is None:
        return {"subject": None, "app": None}
    return {"subject": caller.subject, "app": caller.app}


def _bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _persons_token(browser: FlaskClient) -> str:
    cookie = browser.get_cookie("access_token")
    assert cookie is not None
    return cookie.value


def _services_token(core: SigningCore, roles: tuple[str, ...] = ("editor",)) -> str:
    core.keycloak.add_service("the-ferry", "its-secret", list(roles))
    token: str = core.keycloak.token(
        {
            "grant_type": "client_credentials",
            "client_id": "the-ferry",
            "client_secret": "its-secret",
        }
    )["access_token"]
    return token


class TestTheScreensRoutes:
    def test_a_person_who_is_signed_in_is_let_in(
        self, signing_core: SigningCore
    ) -> None:
        answer = signing_core.signed_in().get(SCREENS)

        assert answer.get_json() == {"subject": "subject-ada", "app": None}

    def test_nobody_else_is(self, signing_core: SigningCore) -> None:
        signed_in = signing_core.signed_in()
        token = _persons_token(signed_in)
        browser = signing_core.browser()

        assert browser.get(SCREENS).status_code == 401
        # The cookie alone is read.
        assert browser.get(SCREENS, headers=_bearer(token)).status_code == 401
        browser.set_cookie("access_token", token + "x")
        assert browser.get(SCREENS).status_code == 401

    def test_a_person_without_the_role_is_not(self, signing_core: SigningCore) -> None:
        browser = signing_core.signed_in(roles=["reader"])

        answer = browser.get(SCREENS)

        assert answer.status_code == 403
        assert answer.get_json()["code"] == "AUTHORIZATION_FAILED"
        assert not cookies_set(answer)

    def test_a_token_of_a_key_that_is_new_is_good_at_once(
        self, signing_core: SigningCore
    ) -> None:
        signing_core.keycloak.change_key()

        assert signing_core.signed_in().get(SCREENS).status_code == 200


class TestARouteThatSaysNothingOfItsCallers:
    def test_another_service_is_let_in_and_named(
        self, signing_core: SigningCore
    ) -> None:
        answer = signing_core.browser().get(
            SERVICES, headers=_bearer(_services_token(signing_core))
        )

        assert answer.get_json() == {"subject": "the-ferry", "app": "the-ferry"}

    def test_a_pages_sign_in_is_not_read(self, signing_core: SigningCore) -> None:
        answer = signing_core.signed_in().get(SERVICES)

        assert answer.status_code == 401
        assert not cookies_set(answer)

    @pytest.mark.parametrize("header", ["", "Bearer", "Bearer ", "Basic YTpi", "x y z"])
    def test_a_header_without_a_token_is_none(
        self, signing_core: SigningCore, header: str
    ) -> None:
        answer = signing_core.browser().get(SERVICES, headers={"Authorization": header})

        assert answer.status_code == 401

    def test_a_persons_token_is_of_the_wrong_kind(
        self, signing_core: SigningCore
    ) -> None:
        token = _persons_token(signing_core.signed_in())

        answer = signing_core.browser().get(SERVICES, headers=_bearer(token))

        assert answer.status_code == 403
        assert answer.get_json()["error"] == "Only another service may call this"

    def test_a_service_without_the_role_is_not_let_in(
        self, signing_core: SigningCore
    ) -> None:
        token = _services_token(signing_core, roles=())

        answer = signing_core.browser().get(SERVICES, headers=_bearer(token))

        assert answer.status_code == 403

    def test_one_that_checks_its_callers_itself_says_so(
        self, signing_core: SigningCore
    ) -> None:
        assert signing_core.browser().get(f"{SERVICES}/any").status_code == 200


class TestWhatAnyoneMayCall:
    def test_whoever_calls_is_nobody(self, signing_core: SigningCore) -> None:
        for browser in (signing_core.browser(), signing_core.signed_in()):
            answer = browser.get(ANYONES)

            assert answer.get_json() == {"subject": None, "app": None}

    def test_no_other_route_of_the_app_answers_a_caller_who_brings_nothing(
        self, signing_core: SigningCore
    ) -> None:
        browser = signing_core.browser()

        open_to_anyone = {
            f"{method} {rule}"
            for method, rule in _routes(signing_core.app)
            if browser.open(re.sub("<.*?>", "none", rule), method=method).status_code
            != 401
        }

        assert open_to_anyone == OPEN_TO_ANYONE


class TestBeforeKeycloakAnswered:
    def test_nobody_is_let_in_and_nobody_is_told_to_sign_in(
        self, make_signing_core: Callable[..., SigningCore]
    ) -> None:
        core = make_signing_core()
        browser = core.browser()
        browser.set_cookie("access_token", "left-by-a-sign-in")

        answer = browser.get("/api/core/ui/ui-setup")

        assert answer.status_code == 503
        assert answer.get_json()["code"] == "SIGN_IN_UNAVAILABLE"
        assert not cookies_set(answer)


class TestWithSignInOff:
    def test_every_caller_is_the_local_admin(
        self, make_signing_core: Callable[..., SigningCore]
    ) -> None:
        core = make_signing_core(oidc_enabled=False)
        for endpoint, rule in PLANTED.items():
            core.app.add_url_rule(rule, endpoint, _who_calls)

        for rule in (SCREENS, SERVICES):
            answer = core.browser().get(rule)

            assert answer.get_json() == {"subject": "local-user", "app": None}


def _routes(app: Flask) -> list[tuple[str, str]]:
    """Every route of the app's API but the suites' and those of this module, each by
    its method and its rule; the descriptions' pages are none."""
    left_out = re.compile(
        r"/api/core/((ui/)?docs(/|$)|testing/|((ui|public)/)?ships(/|$))"
    )
    return [
        (method, rule.rule)
        for rule in app.url_map.iter_rules()
        if rule.rule.startswith("/api") and not left_out.match(rule.rule)
        for method in (rule.methods or set()) - {"HEAD", "OPTIONS"}
    ]
