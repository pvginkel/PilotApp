"""Who gets what at every route of Core's API. Pilot's address leads to all of them, so
whoever calls may be anyone: with nothing, with something made up, or with what is good
at another part of the API. That the suites' own routes are refused on a stage is in
`test_testing_guard.py`."""

import json
import re
from collections.abc import Callable

import pytest
from flask.testing import FlaskClient
from werkzeug.routing import Rule
from werkzeug.test import TestResponse

from tests.support.signing_core import SigningCore, bearer, persons_token

SERVICES = "GET /api/core/ships"
"""A route of the test's own that says nothing of its callers, as another service's."""

TOKEN = "POST /api/core/token"
"""The one of another service's that takes a name and a secret, and no token."""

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

WEB_SOCKET = {"Connection": "Upgrade", "Upgrade": "websocket"}
"""How one is asked for. A plain call of its route is refused before anybody asks who
calls."""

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

    def ask(rule: Rule, method: str) -> TestResponse:
        return browser().open(
            re.sub("<.*?>", "none", rule.rule),
            method=method,
            headers={**(headers or {}), **(WEB_SOCKET if rule.websocket else {})},
        )

    return {
        f"{method} {rule.rule}": _status(ask(rule, method))
        for rule in core.app.url_map.iter_rules()
        if rule.rule.startswith("/api") and "/testing/" not in rule.rule
        for method in (rule.methods or set()) - {"HEAD", "OPTIONS"}
    }


def _status(answer: TestResponse) -> int:
    """That of the answer, or for the refusal of a page's stream the one that it says."""
    refused = "event: rejected\ndata: "
    if answer.mimetype != "text/event-stream":
        return answer.status_code
    said = answer.get_data(as_text=True)
    assert said.startswith(refused)
    status: int = json.loads(said.removeprefix(refused))["status"]
    return status


def _closed(answers: dict[str, int]) -> dict[str, int]:
    """Those of the routes that check who calls. The others have answered as they do."""
    assert {route: answers.pop(route) for route in OPEN} == OPEN
    assert SERVICES in answers and len(answers) > 5
    return answers


def _by_who_calls(answers: dict[str, int]) -> tuple[dict[str, int], dict[str, int]]:
    """Those of the routes that the screen calls, and those that another service does."""
    screens = {each: answers[each] for each in answers if " /api/core/ui/" in each}
    services = {each: answers[each] for each in answers if each not in screens}
    assert {SERVICES, TOKEN} < services.keys()
    return screens, services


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

        answers = _closed(_answers(signing_core, browser, bearer("made-up")))

        assert answers == dict.fromkeys(answers, 401)

    def test_a_pages_sign_in_is_none_at_the_external_api(
        self, signing_core: SigningCore
    ) -> None:
        screens, services = _by_who_calls(
            _closed(_answers(signing_core, signing_core.signed_in))
        )

        assert services == dict.fromkeys(services, 401)
        # At the screen's it is one, so that it is no broken sign-in that is refused.
        assert screens["GET /api/core/ui/auth/self"] == 200
        assert 401 not in screens.values()

    def test_nor_is_a_persons_token_in_the_header_of_a_service(
        self, signing_core: SigningCore
    ) -> None:
        token = persons_token(signing_core.signed_in())

        screens, services = _by_who_calls(
            _closed(_answers(signing_core, signing_core.browser, bearer(token)))
        )

        assert services.pop(TOKEN) == 401
        assert services == dict.fromkeys(services, 403)
        assert screens == dict.fromkeys(screens, 401)

    def test_a_services_token_is_none_at_the_screens(
        self, signing_core: SigningCore
    ) -> None:
        token = signing_core.services_token()

        screens, services = _by_who_calls(
            _closed(_answers(signing_core, signing_core.browser, bearer(token)))
        )

        assert screens == dict.fromkeys(screens, 401)
        # At another service's it is one, so that it is no broken token that is refused.
        assert services[SERVICES] == 200
        assert services.pop(TOKEN) == 401
        assert not {401, 403} & set(services.values())

    def test_a_person_without_the_role_gets_nothing_but_the_renewal(
        self, signing_core: SigningCore
    ) -> None:
        screens, _ = _by_who_calls(
            _closed(
                _answers(signing_core, lambda: signing_core.signed_in(roles=["reader"]))
            )
        )

        assert screens.pop("POST /api/core/ui/auth/renew") == 200
        assert screens == dict.fromkeys(screens, 403)
