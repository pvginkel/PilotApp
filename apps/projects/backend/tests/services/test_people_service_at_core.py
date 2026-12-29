"""A caller whom this app has no row of: Core is asked about them, the real one, once. Most
of these tests let no event come, as where a call is quicker than it."""

from typing import Any

import pytest
from flask import Flask
from flask.testing import FlaskClient
from werkzeug.test import TestResponse

from app.app_config import AppSettings
from app.config import Settings
from app.database import scoped_session
from app.exceptions import InvalidOperationException
from app.services.auth_service import AuthContext
from tests.conftest_infrastructure import _app_on, wait_for_the_sign_in_check
from tests.support.core import OwnCore, RunningCore, as_the_app_of
from tests.support.people import in_the_copy
from tests.worker_database import WorkerDatabase

ADA = {"subject": "subject-ada", "name": "Ada Example", "email": "ada@example.com"}

MINE = "/api/projects/ui/people/self/standing-notifications"
"""A read of a person's own, which needs their row."""


@pytest.fixture
def core(own_core: OwnCore) -> RunningCore:
    return own_core.start(own_core.database())


@pytest.fixture
def asking(core: RunningCore, app_of_own_core: Flask) -> Flask:
    """The app, which can check a sign-in and follows nobody."""
    auth_service = app_of_own_core.container.auth_service()
    auth_service.startup()
    wait_for_the_sign_in_check(auth_service)
    return app_of_own_core


def _browser(app: Flask, core: RunningCore, person: dict[str, Any]) -> FlaskClient:
    browser = app.test_client()
    browser.set_cookie("access_token", core.token(**person), path="/")
    return browser


def _refusal(answer: TestResponse) -> tuple[int, str, str]:
    body = answer.get_json()
    return answer.status_code, body["code"], body["error"]


def test_the_first_call_behind_the_handle_step_goes_through_and_the_next_asks_nobody(
    asking: Flask, core: RunningCore, own_core: OwnCore
) -> None:
    browser = _browser(asking, core, ADA)
    assert _refusal(browser.get(MINE))[2].endswith(
        "you have not chosen your handle yet"
    )

    core.choose_handle("ada", **ADA)
    assert browser.get(MINE).status_code == 200

    (at_core,) = (user for user in core.users() if user.handle == "ada")
    with scoped_session(asking.container) as session:
        assert in_the_copy(session)["ada"] == at_core
    own_core.stop()
    assert browser.get(MINE).status_code == 200


def test_a_service_user_is_known_at_its_first_call(
    asking: Flask, core: RunningCore
) -> None:
    core.make_service_user("fleet", "KubeCoder fleet", "subject-fleet")
    token = core.service_token("subject-fleet")

    answer = asking.test_client().post(
        "/api/projects/conversations",
        json={"address": "recipe-box", "words": "Hello"},
        headers={"Authorization": f"Bearer {token}"},
    )

    # Past the question who calls.
    assert _refusal(answer)[2].endswith(
        "the call names no environment, and a conversation is its calling environment's"
    )


def test_whom_core_does_not_know_either_is_refused_as_ever(
    asking: Flask, core: RunningCore
) -> None:
    fleet = AuthContext("subject-fleet", None, None, {"editor"})

    assert _refusal(_browser(asking, core, ADA).get(MINE)) == (
        409,
        "INVALID_OPERATION",
        "Cannot read which notifications may stand on your devices because you have not"
        " chosen your handle yet",
    )
    with scoped_session(asking.container):
        with pytest.raises(InvalidOperationException, match="not call as a service"):
            asking.container.people_service().require_service_user(fleet, "talk")


class TestWhereCoreHasNoAnswerOfUse:
    """It is a call to wait on, and never a word that somebody has no handle."""

    @staticmethod
    def _expect_a_wait(answer: TestResponse) -> None:
        assert _refusal(answer) == (
            503,
            "SIGN_IN_UNAVAILABLE",
            "Cannot say who is signed in because Core has no answer of use on them",
        )

    def test_it_is_away(
        self, asking: Flask, core: RunningCore, own_core: OwnCore
    ) -> None:
        core.choose_handle("ada", **ADA)
        browser = _browser(asking, core, ADA)
        own_core.stop()

        self._expect_a_wait(browser.get(MINE))
        # The page's first read, too, which would otherwise ask for a handle.
        self._expect_a_wait(browser.get("/api/projects/ui/people/self"))

    def test_it_does_not_let_this_app_in(
        self, asking: Flask, core: RunningCore
    ) -> None:
        core.choose_handle("ada", **ADA)
        client_id = asking.container.app_config().core_client_id
        core.add_service(client_id, roles=["baker"])

        self._expect_a_wait(_browser(asking, core, ADA).get(MINE))

    def test_whom_it_has_does_not_fit_the_copy(
        self, asking: Flask, core: RunningCore
    ) -> None:
        with scoped_session(asking.container):
            asking.container.people_service().choose_handle(
                AuthContext("subject-of-before", None, "Ada", set()), "ada"
            )
        core.choose_handle("ada", **ADA)

        self._expect_a_wait(_browser(asking, core, ADA).get(MINE))


class TestWithTheSignInOff:
    """The dev stack: both know nobody but the local admin, and no token is asked for."""

    @pytest.fixture
    def dev_app(
        self,
        own_core: OwnCore,
        worker_database: WorkerDatabase,
        test_settings: Settings,
        test_app_settings: AppSettings,
    ) -> Any:
        app_settings = test_app_settings.model_copy(
            update={**as_the_app_of(own_core.url), "sign_in_enabled": False}
        )
        with (
            worker_database.lend() as url,
            _app_on(url, test_settings, app_settings) as app,
        ):
            yield app

    def test_a_browser_that_chose_its_handle_at_core_can_work(
        self, dev_app: Flask, own_core: OwnCore
    ) -> None:
        core = own_core.start(own_core.database(), signs_in=False)
        browser = dev_app.test_client()
        assert browser.get(MINE).status_code == 409

        core.choose_handle("admin")

        assert browser.get(MINE).status_code == 200
        assert not dev_app.container.auth_service().enabled
        assert dev_app.container.core_service().users().users == core.users()


def test_with_no_core_nobody_is_asked(client: FlaskClient) -> None:
    assert client.get(MINE).status_code == 409
