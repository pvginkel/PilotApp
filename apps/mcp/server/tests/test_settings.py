"""The server's settings."""

import pytest
from pydantic import ValidationError

from pilot_tools.settings import Settings

GIVEN = {
    "PILOT_TOOLS_TOKEN": "an-invented-token",
    "PILOT_TOOLS_CORE_URL": "http://core.example:3500",
    "PILOT_TOOLS_PROJECTS_URL": "http://projects.example",
    "PILOT_TOOLS_CLIENT_ID": "the-fleets-tools",
    "PILOT_TOOLS_CLIENT_SECRET": "an-invented-secret",
}
"""The settings with no default."""


@pytest.fixture(autouse=True)
def given(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in Settings.model_fields:
        monkeypatch.delenv(name, raising=False)
    for name, value in GIVEN.items():
        monkeypatch.setenv(name, value)


def test_each_is_read_from_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PILOT_TOOLS_HOST", "127.0.0.1")
    monkeypatch.setenv("PILOT_TOOLS_PORT", "8088")
    monkeypatch.setenv("PILOT_TOOLS_LOG_LEVEL", "WARNING")

    settings = Settings()

    assert settings.PILOT_TOOLS_TOKEN.get_secret_value() == "an-invented-token"
    assert str(settings.PILOT_TOOLS_CORE_URL) == "http://core.example:3500/"
    assert str(settings.PILOT_TOOLS_PROJECTS_URL) == "http://projects.example/"
    assert settings.PILOT_TOOLS_CLIENT_ID == "the-fleets-tools"
    assert settings.PILOT_TOOLS_CLIENT_SECRET.get_secret_value() == "an-invented-secret"
    assert settings.PILOT_TOOLS_HOST == "127.0.0.1"
    assert settings.PILOT_TOOLS_PORT == 8088
    assert settings.PILOT_TOOLS_LOG_LEVEL == "WARNING"


def test_it_listens_everywhere_on_port_3506_and_logs_from_info_on() -> None:
    settings = Settings()

    assert settings.PILOT_TOOLS_HOST == "0.0.0.0"
    assert settings.PILOT_TOOLS_PORT == 3506
    assert settings.PILOT_TOOLS_LOG_LEVEL == "INFO"


@pytest.mark.parametrize("value", [None, ""])
@pytest.mark.parametrize("missing", GIVEN)
def test_one_that_is_missing_is_named_and_no_other_is_shown(
    monkeypatch: pytest.MonkeyPatch, missing: str, value: str | None
) -> None:
    if value is None:
        monkeypatch.delenv(missing)
    else:
        monkeypatch.setenv(missing, value)

    with pytest.raises(ValidationError) as refused:
        Settings()

    assert [each["loc"] for each in refused.value.errors()] == [(missing,)]
    said = str(refused.value)
    assert missing in said
    assert "an-invented" not in said


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("PILOT_TOOLS_CORE_URL", "core.example:3500"),
        ("PILOT_TOOLS_PROJECTS_URL", "ftp://projects.example"),
        ("PILOT_TOOLS_PORT", "eighty"),
        ("PILOT_TOOLS_PORT", "65536"),
        ("PILOT_TOOLS_LOG_LEVEL", "CHATTY"),
    ],
)
def test_one_that_is_no_good_is_named(
    monkeypatch: pytest.MonkeyPatch, name: str, value: str
) -> None:
    monkeypatch.setenv(name, value)

    with pytest.raises(ValidationError, match=name):
        Settings()


def test_the_two_secrets_are_not_in_what_the_settings_print() -> None:
    assert "an-invented" not in repr(Settings())
