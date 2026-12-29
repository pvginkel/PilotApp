"""The list of the apps, and which client each signs in to Core with on a stage."""

import pytest

from app.app_config import AppEnvironment, AppSettings
from app.exceptions import ConfigurationError


def _settings(client: str) -> AppSettings:
    return AppSettings.load(
        AppEnvironment(_env_file=None, PROJECTS_CLIENT_ID=client)  # type: ignore[call-arg]
    )


def test_the_apps_that_have_a_backend_are_these() -> None:
    assert _settings("example-projects").app_clients == {
        "core": None,
        "projects": "example-projects",
    }


def test_a_stage_that_knows_every_client_may_serve() -> None:
    _settings("example-projects").require_every_client()


def test_one_that_doesnt_say_which_client_is_missing() -> None:
    settings = _settings("")

    assert settings.app_clients == {"core": None, "projects": None}
    with pytest.raises(ConfigurationError, match="PROJECTS_CLIENT_ID must be set"):
        settings.require_every_client()
