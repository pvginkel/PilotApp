"""The call for a token: an app signs in as itself, by its name and its secret."""

import logging
from typing import Any

import pytest
from flask.testing import FlaskClient
from werkzeug.test import TestResponse

from tests.support.signing_core import AWAY, CLIENT, SECRET, SigningCore

TOKEN = "/api/core/token"

NAME = "the-ferry"
ITS_SECRET = "the-secret-of-the-ferry"

FORM = {
    "grant_type": "client_credentials",
    "client_id": NAME,
    "client_secret": ITS_SECRET,
}


@pytest.fixture
def signing_core(signing_core: SigningCore) -> SigningCore:
    """With an app of the test's own at its Keycloak."""
    signing_core.keycloak.add_service(NAME, ITS_SECRET, ["editor"])
    return signing_core


def _ask(core: SigningCore, **other: str | None) -> TestResponse:
    """The answer to the form of the app, with `other` in it."""
    form = {name: value for name, value in (FORM | other).items() if value is not None}
    return core.browser().post(TOKEN, data=form)


class TestGetAppToken:
    def test_an_app_gets_one_for_its_name_and_its_secret(
        self, signing_core: SigningCore
    ) -> None:
        answer = _ask(signing_core)

        assert answer.status_code == 200
        given = answer.get_json()
        token = given.pop("access_token")
        assert given == {"expires_in": 300, "token_type": "Bearer"}
        assert answer.headers["Cache-Control"] == "no-store"
        caller = signing_core.container.auth_service().check(token)
        assert (caller.app, caller.let_in) == (NAME, True)

    @pytest.mark.parametrize(
        "wrong", [{"client_secret": "another-secret"}, {"client_id": "no-app"}]
    )
    def test_a_wrong_name_or_secret_gets_keycloaks_word(
        self, signing_core: SigningCore, wrong: dict[str, str]
    ) -> None:
        answer = _ask(signing_core, **wrong)

        assert answer.status_code == 401
        assert answer.get_json() == {
            "error": "invalid_client",
            "error_description": "Invalid client or Invalid client credentials",
        }

    @pytest.mark.parametrize("missing", ["client_id", "client_secret"])
    @pytest.mark.parametrize("value", ["", None])
    def test_without_either_there_is_none_and_keycloak_is_not_asked(
        self, signing_core: SigningCore, missing: str, value: str | None
    ) -> None:
        answer = _ask(signing_core, **{missing: value})

        assert answer.status_code == 401
        assert answer.get_json()["error"] == "invalid_client"
        assert signing_core.keycloak.asked == []

    @pytest.mark.parametrize(
        "sent",
        [
            {"query_string": FORM},
            {"json": FORM},
            {"headers": {"Authorization": "Basic dGhlLWZlcnJ5OnNlY3JldA=="}},
        ],
        ids=["query", "json", "header"],
    )
    def test_the_form_alone_is_read(
        self, signing_core: SigningCore, sent: dict[str, Any]
    ) -> None:
        answer = signing_core.browser().post(TOKEN, **sent)

        assert answer.status_code == 401
        assert signing_core.keycloak.asked == []

    @pytest.mark.parametrize(
        "kind", ["password", "refresh_token", "authorization_code", "", None]
    )
    def test_no_other_grant_goes_to_keycloak(
        self, signing_core: SigningCore, kind: str | None
    ) -> None:
        # By Core's own client, for which Keycloak would grant it.
        answer = _ask(
            signing_core, grant_type=kind, client_id=CLIENT, client_secret=SECRET
        )

        assert answer.status_code == 400
        assert answer.get_json()["error"] == "unsupported_grant_type"
        assert signing_core.keycloak.asked == []

    @pytest.mark.parametrize("away", AWAY)
    def test_while_keycloak_is_away_it_is_no_refusal(
        self, signing_core: SigningCore, away: str
    ) -> None:
        signing_core.take_keycloak_away(away)

        # Nor for a wrong secret, of which nobody can say so now.
        for secret in (ITS_SECRET, "another-secret"):
            answer = _ask(signing_core, client_secret=secret)

            assert answer.status_code == 503
            assert answer.get_json()["code"] == "SIGN_IN_UNAVAILABLE"
        signing_core.bring_keycloak_back()
        assert _ask(signing_core).status_code == 200

    def test_a_token_that_core_itself_finds_no_good_is_not_given(
        self, signing_core: SigningCore
    ) -> None:
        signing_core.keycloak.add_service(NAME, ITS_SECRET, ["editor"], expires_in=-60)

        answer = _ask(signing_core)

        assert answer.status_code == 503
        assert "access_token" not in answer.get_json()

    @pytest.mark.parametrize("away", [None, "it answers an error"])
    def test_neither_the_secret_nor_the_token_is_in_the_log(
        self,
        signing_core: SigningCore,
        caplog: pytest.LogCaptureFixture,
        away: str | None,
    ) -> None:
        caplog.set_level(logging.DEBUG)
        if away is not None:
            signing_core.take_keycloak_away(away)
        said = [
            _ask(signing_core).get_json().get("access_token"),
            _ask(signing_core, client_id="no-app").get_data(as_text=True),
            _ask(signing_core, grant_type="password").get_data(as_text=True),
            _ask(signing_core, client_id=None).get_data(as_text=True),
        ]

        logged = "\n".join(
            f"{record.getMessage()} {record.exc_text}" for record in caplog.records
        )
        assert NAME in logged
        assert ITS_SECRET not in logged
        assert (said[0] is None) == (away is not None)
        assert said[0] is None or said[0] not in logged

    def test_a_name_in_the_log_is_quoted_and_cut_short(
        self, signing_core: SigningCore, caplog: pytest.LogCaptureFixture
    ) -> None:
        _ask(signing_core, client_id="no-app\nWARNING: " + "x" * 5000)

        [line] = [
            record.getMessage()
            for record in caplog.records
            if record.getMessage().startswith("Token refused")
        ]
        assert "'no-app\\nWARNING: xx" in line
        assert len(line) < 300

    def test_with_sign_in_off_there_is_none(self, client: FlaskClient) -> None:
        answer = client.post(TOKEN, data=FORM)

        assert answer.status_code == 400
        assert answer.get_json()["error"] == "Authentication is not enabled"
