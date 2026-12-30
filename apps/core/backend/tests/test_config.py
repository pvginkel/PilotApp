"""The settings of the sign-in: what one leaves out is taken from, and what production
does not start without; and how often a page's stream says that it is there."""

from typing import Any

import pytest

from app.config import Environment, Settings
from app.exceptions import ConfigurationError

SIGN_IN = {
    "BASEURL": "https://pilot.example.com/",
    "OIDC_ENABLED": True,
    "OIDC_ISSUER_URL": "https://sign-in.example.com/realms/example",
    "OIDC_CLIENT_ID": "example-app",
    "OIDC_CLIENT_SECRET": "a-secret",
}


def _settings(**env: Any) -> Settings:
    given = {"FLASK_ENV": "production", "SECRET_KEY": "a-secret-key", **env}
    return Settings.load(Environment(_env_file=None, **given))  # type: ignore[call-arg]


@pytest.fixture(autouse=True)
def nothing_of_the_shells(monkeypatch: pytest.MonkeyPatch) -> None:
    """The settings are the test's alone."""
    for name in Environment.model_fields:
        monkeypatch.delenv(name, raising=False)


class TestLoad:
    def test_the_audience_is_the_client_unless_it_is_given(self) -> None:
        assert _settings(**SIGN_IN).oidc_audience == "example-app"
        assert _settings(**SIGN_IN, OIDC_AUDIENCE="ships").oidc_audience == "ships"

    @pytest.mark.parametrize(
        ("env", "secure"),
        [
            ({"BASEURL": "https://pilot.example.com"}, True),
            ({"BASEURL": "http://localhost:3520"}, False),
            ({}, False),
            ({"OIDC_COOKIE_SECURE": True}, True),
            (
                {"BASEURL": "https://pilot.example.com", "OIDC_COOKIE_SECURE": False},
                False,
            ),
        ],
    )
    def test_the_cookies_are_secure_where_the_site_is(
        self, env: dict[str, Any], secure: bool
    ) -> None:
        assert _settings(**env).oidc_cookie_secure is secure

    def test_the_boot_log_has_no_secret(self) -> None:
        said = _settings(**SIGN_IN).dump_for_logging()

        assert said["oidc_client_secret"] == "***"
        assert said["oidc_client_id"] == "'example-app'"

    def test_a_quiet_stream_says_so_every_five_seconds(self) -> None:
        assert _settings().sse_heartbeat_interval == 5
        with pytest.raises(ValueError):
            _settings(SSE_HEARTBEAT_INTERVAL=0)


class TestValidateProductionConfig:
    def test_it_serves_with_its_sign_in(self) -> None:
        _settings(**SIGN_IN).validate_production_config(serves=True)

    @pytest.mark.parametrize(
        ("other", "named"),
        [
            ({"OIDC_ENABLED": False}, "OIDC_ENABLED must be true in production"),
            ({"OIDC_ISSUER_URL": None}, "OIDC_ISSUER_URL is required"),
            ({"OIDC_CLIENT_ID": None}, "OIDC_CLIENT_ID is required"),
            ({"OIDC_CLIENT_SECRET": ""}, "OIDC_CLIENT_SECRET is required"),
            ({"BASEURL": "http://localhost:3520"}, "BASEURL must be the site's https"),
        ],
    )
    def test_it_does_not_serve_without_any_part_of_it(
        self, other: dict[str, Any], named: str
    ) -> None:
        with pytest.raises(ConfigurationError, match=named):
            _settings(**SIGN_IN | other).validate_production_config(serves=True)

    def test_with_no_setting_of_it_at_all_it_does_not_serve(self) -> None:
        with pytest.raises(ConfigurationError, match="OIDC_ENABLED"):
            _settings().validate_production_config(serves=True)

    def test_a_command_runs_with_no_setting_of_it(self) -> None:
        _settings().validate_production_config(serves=False)

    @pytest.mark.parametrize("flask_env", ["development", "testing"])
    def test_anywhere_else_sign_in_may_be_off(self, flask_env: str) -> None:
        _settings(FLASK_ENV=flask_env).validate_production_config(serves=True)
