"""The list of the apps, and which client each signs in to Core with on a stage."""

import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from app import app_config
from app.app_config import AppSettings, apps_with_a_backend
from app.exceptions import ConfigurationError

_BACKEND = Path(__file__).resolve().parent.parent
_LIST = Path("frontend/other-apps/apps.json")
"""The list's place in Core's folder, and in the image from its root."""


def test_the_apps_that_have_a_backend_are_these() -> None:
    settings = AppSettings.load({"PROJECTS_CLIENT_ID": "example-projects"})

    assert list(settings.app_clients.items()) == [
        ("core", None),
        ("projects", "example-projects"),
    ]


def test_an_app_of_the_list_with_a_backend_is_one_by_its_entry_alone(
    tmp_path: Path,
) -> None:
    the_list = tmp_path / "apps.json"
    the_list.write_text(
        json.dumps(
            [
                {
                    "name": "ships",
                    "client_setting": "SHIPS_CLIENT_ID",
                    "title": "Ships",
                },
                {"name": "charts", "title": "Charts"},
                {"name": "harbour", "client_setting": "HARBOUR_CLIENT_ID"},
            ]
        )
    )

    settings = AppSettings.load(
        {"HARBOUR_CLIENT_ID": "example-harbour"}, apps=apps_with_a_backend(the_list)
    )

    assert list(settings.app_clients.items()) == [
        ("core", None),
        ("ships", None),
        ("harbour", "example-harbour"),
    ]
    with pytest.raises(ConfigurationError, match="^SHIPS_CLIENT_ID must be set in"):
        settings.require_every_client()


def test_a_stage_that_knows_every_client_may_serve() -> None:
    AppSettings.load({"PROJECTS_CLIENT_ID": "example-projects"}).require_every_client()


@pytest.mark.parametrize("env", [{}, {"PROJECTS_CLIENT_ID": ""}])
def test_one_that_doesnt_say_which_client_is_missing(env: dict[str, str]) -> None:
    settings = AppSettings.load(env)

    assert settings.app_clients == {"core": None, "projects": None}
    with pytest.raises(ConfigurationError, match="PROJECTS_CLIENT_ID must be set"):
        settings.require_every_client()


def test_a_client_is_by_the_environment_and_else_by_the_env_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / ".env").write_text("PROJECTS_CLIENT_ID=of-the-file\n")
    monkeypatch.setattr(app_config, "_PROJECT_ROOT", tmp_path)

    monkeypatch.delenv("PROJECTS_CLIENT_ID", raising=False)
    assert AppSettings.load().app_clients["projects"] == "of-the-file"

    monkeypatch.setenv("PROJECTS_CLIENT_ID", "of-the-stage")
    assert AppSettings.load().app_clients["projects"] == "of-the-stage"


def test_the_server_doesnt_load_without_the_list(tmp_path: Path) -> None:
    """As the image's last check loads it: an image without the list is never made."""
    backend = tmp_path / "app"
    shutil.copytree(
        _BACKEND / "app", backend / "app", ignore=shutil.ignore_patterns("__pycache__")
    )
    shutil.copy(_BACKEND / "run.py", backend)

    def load() -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, "-c", "import run"],
            cwd=backend,
            capture_output=True,
            text=True,
            timeout=60,
        )

    without = load()
    assert without.returncode != 0
    assert str(tmp_path / _LIST) in without.stderr

    (tmp_path / _LIST).parent.mkdir(parents=True)
    shutil.copy(_BACKEND.parent / _LIST, tmp_path / _LIST)
    assert load().returncode == 0
