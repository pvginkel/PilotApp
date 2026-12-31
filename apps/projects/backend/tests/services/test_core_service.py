"""Core as this app calls it, the real one: as itself, or as nobody where nobody signs in."""

import pytest
from pilot_core_client.errors import RefusedError, UnavailableError

from app.services.core_service import CoreService
from tests.support.core import (
    APPS_CLIENT_ID,
    SERVICES_SECRET,
    RunningCore,
    a_port_where_nobody_answers,
)

NOWHERE = "http://core.example"


def test_it_calls_as_itself(core: RunningCore) -> None:
    service = CoreService(core.url, True, APPS_CLIENT_ID, SERVICES_SECRET)

    given = service.users()

    assert given.users == core.users()
    assert "agent" in {user.handle for user in given.users}
    assert service.user("subject-nobody") is None
    assert service.token is not None and service.token()
    assert service.events_url == f"{core.url}/api/core/events"


def test_it_tells_how_this_app_is(core: RunningCore) -> None:
    service = CoreService(core.url, True, APPS_CLIENT_ID, SERVICES_SECRET)

    service.tell(720.9)

    told = core.told()
    assert told is not None and told.without_trouble_seconds == 720
    how_they_are = {app.name: app.told for app in service.apps()}
    assert how_they_are["projects"] == told
    assert "core" in how_they_are


def test_as_another_app_it_may_not(core: RunningCore) -> None:
    core.add_service("another-app")
    service = CoreService(core.url, True, "another-app", SERVICES_SECRET)

    with pytest.raises(RefusedError, match="Only projects itself"):
        service.tell(720)


def test_a_wrong_secret_is_refused(core: RunningCore) -> None:
    service = CoreService(core.url, True, APPS_CLIENT_ID, "not-the-secret")

    with pytest.raises(RefusedError, match="invalid_client"):
        service.users()
    with pytest.raises(RefusedError):
        service.user("subject-ada")


def test_with_the_sign_in_off_it_has_no_token(core: RunningCore) -> None:
    service = CoreService(core.url, False, APPS_CLIENT_ID, SERVICES_SECRET)

    assert service.token is None
    # This Core signs people in, and so refuses a call that brings none.
    with pytest.raises(RefusedError):
        service.users()


def test_a_core_that_is_not_there_has_no_answer() -> None:
    with a_port_where_nobody_answers() as port:
        service = CoreService(
            f"http://127.0.0.1:{port}", False, APPS_CLIENT_ID, SERVICES_SECRET
        )
        with pytest.raises(UnavailableError):
            service.users()


def test_there_may_be_none() -> None:
    assert not CoreService(None, True, "", "").there_is_one
    assert CoreService(NOWHERE, True, "", "").there_is_one
