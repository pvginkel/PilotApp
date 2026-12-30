"""Who gets in at the external API: a service with a token of its own, and nobody else, at
every route there is. They are taken off the app, so that a new one is held to it too."""

import re
from uuid import uuid4

import pytest
from flask import Flask
from flask.testing import FlaskClient
from sqlalchemy.orm import Session
from werkzeug.test import TestResponse

from app.models import User
from app.schemas.common import ApiErrorResponseSchema
from tests.support.core import RunningCore

SHIPS = "GET /api/projects/ships"
"""A route of the tests' own behind the gate, which says who calls."""

LIST = "GET /api/projects/list"

MADE_UP = dict.fromkeys(("access_token", "refresh_token", "id_token"), "made-up")

Answers = dict[str, TestResponse]


def _bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _with_ships(app: Flask) -> Flask:
    def ships() -> dict[str, str | None]:
        from app.api.caller import caller

        user = app.container.people_service().find(caller())
        return {"app": caller().app, "user": None if user is None else user.handle}

    # Flask has it inside the blueprint that its endpoint's name says.
    app.add_url_rule(SHIPS.removeprefix("GET "), "external.ships", ships)
    return app


@pytest.fixture
def gated(oidc_app: Flask) -> Flask:
    return _with_ships(oidc_app)


def _ask(
    app: Flask,
    headers: dict[str, str] | None = None,
    cookies: dict[str, str] | None = None,
) -> Answers:
    """What every route behind the gate answers a caller with, by its method and its
    rule."""

    def caller() -> FlaskClient:
        client = app.test_client()
        for name, value in (cookies or {}).items():
            client.set_cookie(name, value, path="/")
        return client

    answers = {
        f"{method} {rule.rule}": caller().open(
            re.sub("<.*?>", str(uuid4()), rule.rule), method=method, headers=headers
        )
        for rule in app.url_map.iter_rules()
        if rule.endpoint.startswith("external.")
        for method in (rule.methods or set()) - {"HEAD", "OPTIONS"}
    }
    assert {SHIPS, LIST} <= answers.keys()
    return answers


def _refusals(answers: Answers) -> set[tuple[int, str]]:
    """Each status and each reason that the routes refuse with, in the app's envelope."""
    said = set()
    for answer in answers.values():
        refusal = ApiErrorResponseSchema.model_validate(answer.get_json())
        assert refusal.code is not None
        said.add((answer.status_code, refusal.error))
    return said


class TestWhoIsKeptOut:
    def test_whoever_brings_nothing(self, gated: Flask) -> None:
        assert _refusals(_ask(gated)) == {(401, "No valid token provided")}

    @pytest.mark.parametrize(
        "header", ["Bearer", "Bearer ", "Basic bWFkZTp1cA==", "made-up"]
    )
    def test_whoever_brings_no_bearer(self, gated: Flask, header: str) -> None:
        answers = _ask(gated, {"Authorization": header})

        assert _refusals(answers) == {(401, "No valid token provided")}

    def test_whoever_brings_something_made_up(self, gated: Flask) -> None:
        (refusal,) = _refusals(_ask(gated, _bearer("made-up"), MADE_UP))

        assert refusal[0] == 401
        assert refusal[1].startswith("Invalid token: ")

    def test_a_service_whose_token_has_run_out(
        self, gated: Flask, core: RunningCore
    ) -> None:
        token = core.token("subject-fleet", expires_in=-60)

        assert _refusals(_ask(gated, _bearer(token))) == {(401, "Token has expired")}

    def test_a_page_with_its_persons_sign_in(
        self, gated: Flask, core: RunningCore, person: User
    ) -> None:
        cookies = core.sign_in()

        assert _refusals(_ask(gated, cookies=cookies)) == {
            (401, "No valid token provided")
        }
        # At today's address it is one, so that it is no broken sign-in that is refused.
        page = gated.test_client()
        page.set_cookie("access_token", cookies["access_token"], path="/")
        assert page.get("/api/projects/projects").status_code == 200

    def test_a_persons_token_in_the_header_of_a_service(
        self, gated: Flask, core: RunningCore, person: User
    ) -> None:
        assert _refusals(_ask(gated, _bearer(core.token()))) == {
            (403, "Only another service may call this")
        }

    def test_a_service_without_the_role(self, gated: Flask, core: RunningCore) -> None:
        token = core.service_token("the-reader", ["reader"])

        assert _refusals(_ask(gated, _bearer(token))) == {
            (403, "No recognized role -- access denied")
        }

    def test_any_service_while_core_has_not_said_what_a_token_is_checked_with(
        self, coreless_app: Flask, core: RunningCore
    ) -> None:
        app = _with_ships(coreless_app)
        token = core.service_token("the-ferry")

        assert _refusals(_ask(app, _bearer(token))) == {
            (
                503,
                "Cannot check the sign-in because Core hasn't answered since Pilot"
                " started",
            )
        }
        # Who brings no token is told so, whatever could be said of one.
        assert _refusals(_ask(app)) == {(401, "No valid token provided")}


class TestWhoIsLetIn:
    @pytest.mark.parametrize(
        ("subject", "user"), [("subject-fleet", "fleet"), ("the-ferry", None)]
    )
    def test_a_service_beside_whatever_sign_in_its_call_has(
        self,
        gated: Flask,
        core: RunningCore,
        session: Session,
        person: User,
        service_user: User,
        subject: str,
        user: str | None,
    ) -> None:
        """By its token, one whom no User stands for too, which its route finds out."""
        session.commit()

        answers = _ask(gated, _bearer(core.service_token(subject)), core.sign_in())

        assert answers[SHIPS].get_json() == {"app": subject, "user": user}
        assert answers[LIST].status_code == 200
        assert not {401, 403, 503} & {each.status_code for each in answers.values()}

    def test_everybody_where_nobody_signs_in(self, client: FlaskClient) -> None:
        assert client.get("/api/projects/list").status_code == 200
