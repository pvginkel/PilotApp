"""Who gets what at every route of Core's API. Pilot's address leads to all of them, so
whoever calls may be anyone: with nothing, with something made up, or with what is good
at another part of the API. That the suites' own routes are refused on a stage is in
`test_testing_guard.py`."""

import re
from collections.abc import Callable
from typing import Any

import pytest
from flask.testing import FlaskClient

from tests.support.signing_core import SigningCore

SERVICES = "GET /api/core/ships"
"""A route of the test's own that says nothing of its callers, as another service's."""

OPEN = {
    # They say what they miss, a code and where to lead back to.
    "GET /api/core/public/auth/callback": 400,
    "GET /api/core/ui/auth/login": 400,
    "GET /api/core/public/sign-in": 200,
    "GET /api/core/ui/auth/logout": 302,
    **{
        f"GET {docs}{page}": status
        for docs in ("/api/core/docs", "/api/core/ui/docs")
        for page, status in (
            ("", 302),
            ("/", 302),
            ("/openapi.json", 200),
            ("/swagger/", 200),
            ("/swagger/oauth2-redirect.html/", 200),
            ("/redoc/", 200),
            ("/scalar/", 200),
        )
    },
}
"""What answers anyone, and what it answers to a call that says nothing more."""

MADE_UP = {
    "access_token": "made-up",
    "refresh_token": "made-up",
    "id_token": "made-up",
}


@pytest.fixture
def signing_core(make_signing_core: Callable[..., SigningCore]) -> SigningCore:
    core = make_signing_core()
    # Flask has it inside the blueprint that its endpoint's name says.
    core.app.add_url_rule(SERVICES.removeprefix("GET "), "api.ships", lambda: "")
    core.container.auth_service().read_at_first()
    return core


def _answers(
    core: SigningCore,
    browser: Callable[[], FlaskClient],
    headers: dict[str, str] | None = None,
) -> dict[str, int]:
    """The status that every route answers a caller with, by its method and its rule.
    `browser` makes one for each, since a sign-out empties its own."""
    return {
        f"{method} {rule.rule}": browser()
        .open(re.sub("<.*?>", "none", rule.rule), method=method, headers=headers)
        .status_code
        for rule in core.app.url_map.iter_rules()
        if rule.rule.startswith("/api") and "/testing/" not in rule.rule
        for method in (rule.methods or set()) - {"HEAD", "OPTIONS"}
    }


def _bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _closed(answers: dict[str, int]) -> dict[str, int]:
    """Those of the routes that check who calls. The others have answered as they do."""
    assert {route: answers.pop(route) for route in OPEN} == OPEN
    assert SERVICES in answers and len(answers) > 5
    return answers


def _of_the_screen(route: str) -> bool:
    return " /api/core/ui/" in route


class TestEveryRoute:
    def test_a_caller_with_nothing_is_not_signed_in(
        self, signing_core: SigningCore
    ) -> None:
        answers = _closed(_answers(signing_core, signing_core.browser))

        assert answers == dict.fromkeys(answers, 401)

    def test_nor_is_one_with_something_made_up(self, signing_core: SigningCore) -> None:
        def browser() -> FlaskClient:
            made = signing_core.browser()
            for name, value in MADE_UP.items():
                made.set_cookie(name, value)
            return made

        answers = _closed(_answers(signing_core, browser, _bearer("made-up")))

        assert answers == dict.fromkeys(answers, 401)

    def test_a_pages_sign_in_is_none_at_the_external_api(
        self, signing_core: SigningCore
    ) -> None:
        answers = _closed(_answers(signing_core, signing_core.signed_in))

        external = {
            route: status
            for route, status in answers.items()
            if not _of_the_screen(route)
        }
        assert external == {SERVICES: 401, "POST /api/core/token": 401}
        # At the screen's it is one, so that it is no broken sign-in that is refused.
        assert answers["GET /api/core/ui/auth/self"] == 200
        assert 401 not in {answers[each] for each in answers if _of_the_screen(each)}

    def test_a_services_token_is_none_at_the_screens(
        self, signing_core: SigningCore
    ) -> None:
        ferry = {"client_id": "the-ferry", "client_secret": "its-secret"}
        signing_core.keycloak.add_service(*ferry.values(), ["editor"])
        given: dict[str, Any] = (
            signing_core.browser()
            .post("/api/core/token", data={"grant_type": "client_credentials", **ferry})
            .get_json()
        )

        answers = _closed(
            _answers(signing_core, signing_core.browser, _bearer(given["access_token"]))
        )

        assert answers.pop(SERVICES) == 200
        # The call for a token takes a name and a secret alone.
        assert answers == dict.fromkeys(answers, 401)

    def test_a_person_without_the_role_gets_nothing_but_the_renewal(
        self, signing_core: SigningCore
    ) -> None:
        answers = _closed(
            _answers(signing_core, lambda: signing_core.signed_in(roles=["reader"]))
        )

        screens = {each: answers[each] for each in answers if _of_the_screen(each)}
        assert screens.pop("POST /api/core/ui/auth/renew") == 200
        assert screens == dict.fromkeys(screens, 403)
