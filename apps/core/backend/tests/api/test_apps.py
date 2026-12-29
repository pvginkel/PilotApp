"""How the apps are, as another app's backend asks for it and tells it. What a caller gets
who is let in nowhere is in `test_every_route.py`, and what the client package makes of the
answers in `test_client_package.py`."""

from datetime import datetime

import pytest
from flask.testing import FlaskClient
from sqlalchemy.orm import Session
from werkzeug.test import TestResponse

from app.models import PilotApp
from tests.support.signing_core import PROJECTS, SigningCore, bearer, persons_token

APPS = "/api/core/apps"


def _tell(core: SigningCore, app: str, token: str) -> TestResponse:
    return core.browser().put(
        f"{APPS}/{app}", json={"without_trouble_seconds": 720}, headers=bearer(token)
    )


def _who_told(core: SigningCore) -> list[str]:
    """The apps that told anything, as any app that is let in reads it."""
    answer = core.browser().get(APPS, headers=bearer(core.services_token()))
    return [app["name"] for app in answer.get_json()["apps"] if app["told"]]


def _refusal(answer: TestResponse) -> tuple[int, str]:
    return answer.status_code, answer.get_json()["code"]


class TestGetApps:
    def test_one_that_never_told_anything_is_there_without_a_time(
        self, client: FlaskClient
    ) -> None:
        client.put(f"{APPS}/projects", json={"without_trouble_seconds": 720})

        answer = client.get(APPS)

        assert answer.status_code == 200
        core, projects = answer.get_json()["apps"]
        assert core == {"name": "core", "told": None}
        assert projects.keys() == {"name", "told"}
        assert projects["told"].keys() == {"at", "without_trouble_seconds"}
        assert projects["told"]["without_trouble_seconds"] == 720
        assert datetime.fromisoformat(projects["told"]["at"]).tzinfo is not None


class TestTell:
    def test_an_app_tells_for_itself(self, committed_core: SigningCore) -> None:
        token = committed_core.services_token(client=PROJECTS)

        answer = _tell(committed_core, "projects", token)

        assert (answer.status_code, answer.get_data()) == (204, b"")
        assert _who_told(committed_core) == ["projects"]

    @pytest.mark.parametrize("name", ["core", "projects"])
    def test_no_other_client_tells_for_it(
        self, committed_core: SigningCore, name: str
    ) -> None:
        """As the MCP server's, or the LED board's, each of which has the role too."""
        token = committed_core.services_token(client="the-ferry")

        answer = _tell(committed_core, name, token)

        assert _refusal(answer) == (403, "AUTHORIZATION_FAILED")
        assert _who_told(committed_core) == []

    def test_an_app_doesnt_tell_for_core(self, committed_core: SigningCore) -> None:
        token = committed_core.services_token(client=PROJECTS)

        answer = _tell(committed_core, "core", token)

        assert _refusal(answer) == (403, "AUTHORIZATION_FAILED")

    def test_nor_does_a_person_or_an_app_without_the_role(
        self, committed_core: SigningCore
    ) -> None:
        for token in (
            persons_token(committed_core.signed_in()),
            committed_core.services_token(roles=[], client=PROJECTS),
        ):
            answer = _tell(committed_core, "projects", token)

            assert _refusal(answer) == (403, "AUTHORIZATION_FAILED")

    def test_an_app_that_isnt_on_the_list_is_none(
        self, committed_core: SigningCore
    ) -> None:
        token = committed_core.services_token(client=PROJECTS)

        answer = _tell(committed_core, "ships", token)

        assert _refusal(answer) == (404, "RECORD_NOT_FOUND")

    @pytest.mark.parametrize(
        "body",
        [{}, {"without_trouble_seconds": None}, {"without_trouble_seconds": -1}],
        ids=["nothing", "trouble", "less than nothing"],
    )
    def test_it_is_a_length_of_time(
        self, client: FlaskClient, session: Session, body: dict[str, object]
    ) -> None:
        answer = client.put(f"{APPS}/projects", json=body)

        assert answer.status_code == 400
        assert session.query(PilotApp).all() == []
