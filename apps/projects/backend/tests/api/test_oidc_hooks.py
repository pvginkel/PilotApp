"""The API's gate on a sign-in of Core's: what becomes of one that has run out, which
only Core renews, and of any while Core is away, or never answered."""

import time
from collections.abc import Callable
from pathlib import Path

import pytest
from flask import Flask
from flask.testing import FlaskClient
from sqlalchemy.orm import Session
from werkzeug.test import TestResponse

from app.models import Project, User
from tests.support.core import RunningCore, a_port_where_nobody_answers, tampered

PERSON = "/api/projects/ui/people/self/join-calls"
STREAMS = ["/api/projects/ui/sse/stream", "/api/projects/sse/stream"]


def _signed_in(app: Flask, tokens: dict[str, str]) -> FlaskClient:
    """A browser with the cookies of the tokens that are given."""
    browser = app.test_client()
    for name, token in tokens.items():
        browser.set_cookie(name, token, path="/")
    return browser


def _calls(browser: FlaskClient, project: Project) -> list[TestResponse]:
    """A read of a person's, a write, and another program's read."""
    return [
        browser.get(PERSON),
        browser.post(f"/api/projects/ui/projects/{project.id}/membership"),
        browser.get("/api/projects/projects"),
    ]


class TestASignInThatRanOut:
    """It is over here, though the browser has what Core would renew it by, and that
    is left as it is."""

    @pytest.fixture
    def browser(self, oidc_app: Flask, core: RunningCore) -> FlaskClient:
        return _signed_in(oidc_app, core.sign_in(expires_in=-60))

    def test_every_call_is_a_401(self, browser: FlaskClient, project: Project) -> None:
        for answer in _calls(browser, project):
            assert answer.status_code == 401
            assert answer.get_json()["error"] == "Token has expired"
            assert "Set-Cookie" not in answer.headers

    @pytest.mark.parametrize("stream", STREAMS)
    def test_the_stream_refuses_it_with_a_401(
        self, browser: FlaskClient, stream: str
    ) -> None:
        answer = browser.get(f"{stream}?request_id=req-over")

        assert answer.status_code == 200
        assert answer.get_data(as_text=True) == (
            'event: rejected\ndata: {"status":401,"message":"UNAUTHORIZED"}\n\n'
        )
        assert "Set-Cookie" not in answer.headers

    def test_so_it_is_once_the_browser_has_dropped_its_access_cookie(
        self, oidc_app: Flask, core: RunningCore, project: Project
    ) -> None:
        refresh_token = core.sign_in()["refresh_token"]
        browser = _signed_in(oidc_app, {"refresh_token": refresh_token})

        for answer in _calls(browser, project):
            assert answer.status_code == 401
            assert answer.get_json()["error"] == "No valid token provided"
            assert "Set-Cookie" not in answer.headers


class TestASignInThatIsNoGood:
    def test_it_is_a_401_and_its_cookies_are_left(
        self, oidc_app: Flask, core: RunningCore, project: Project
    ) -> None:
        tokens = core.sign_in()
        browser = _signed_in(
            oidc_app, {**tokens, "access_token": tampered(tokens["access_token"])}
        )

        for answer in _calls(browser, project):
            assert answer.status_code == 401
            assert answer.get_json()["error"] == "Invalid token signature"
            assert "Set-Cookie" not in answer.headers


class TestWhileCoreNeverAnswered:
    """Nobody is let in, and nobody is told to sign in either."""

    @pytest.mark.parametrize("brings", ["a good sign-in", "one that ran out", "none"])
    def test_every_call_that_needs_a_sign_in_is_a_503(
        self, coreless_app: Flask, core: RunningCore, project: Project, brings: str
    ) -> None:
        tokens = {
            "a good sign-in": core.sign_in(),
            "one that ran out": core.sign_in(expires_in=-60),
            "none": {},
        }[brings]
        browser = _signed_in(coreless_app, tokens)

        for answer in _calls(browser, project):
            assert answer.status_code == 503
            assert answer.get_json()["code"] == "SIGN_IN_UNAVAILABLE"
            assert "Set-Cookie" not in answer.headers

    def test_so_is_one_with_a_services_token(
        self, coreless_client: FlaskClient, core: RunningCore
    ) -> None:
        token = core.service_token("subject-fleet")

        answer = coreless_client.get(
            "/api/projects/projects", headers={"Authorization": f"Bearer {token}"}
        )

        assert answer.status_code == 503

    @pytest.mark.parametrize("stream", STREAMS)
    def test_the_stream_fails_and_refuses_nobody(
        self, coreless_app: Flask, core: RunningCore, stream: str
    ) -> None:
        browser = _signed_in(coreless_app, core.sign_in())

        answer = browser.get(f"{stream}?request_id=req-early")

        assert answer.status_code == 503
        assert "rejected" not in answer.get_data(as_text=True)


class TestACoreThatComesAndGoes:
    def test_it_is_heard_once_it_is_there_and_not_missed_when_it_is_gone(
        self,
        session: Session,
        person: User,
        gated_app_of: Callable[[str], Flask],
        core_database: str,
        tmp_path: Path,
    ) -> None:
        # The rollback of a call that is refused keeps them.
        session.commit()
        with a_port_where_nobody_answers() as port:
            app = gated_app_of(f"http://127.0.0.1:{port}")
            assert app.test_client().get(PERSON).status_code == 503

        core = RunningCore(core_database, tmp_path, port)
        try:
            signed_in = _signed_in(app, core.sign_in())
            over = _signed_in(app, core.sign_in(expires_in=-60))
            deadline = time.perf_counter() + 30
            while signed_in.get(PERSON).status_code == 503:
                assert time.perf_counter() < deadline
                time.sleep(0.05)
            for _ in ("while it is there", "once it is gone"):
                assert signed_in.get(PERSON).status_code == 200
                assert over.get(PERSON).status_code == 401
                assert app.test_client().get(PERSON).status_code == 401
                core.stop()
        finally:
            core.stop()


class TestANewKeyOfKeycloaks:
    def test_a_token_of_it_is_good_at_once(
        self, oidc_client: FlaskClient, core: RunningCore
    ) -> None:
        core.change_key()

        # Core has checked it by the time that it gives it, and so knows the key.
        token = core.service_token("subject-fleet")
        answer = oidc_client.get(
            "/api/projects/projects", headers={"Authorization": f"Bearer {token}"}
        )

        assert answer.status_code == 200
