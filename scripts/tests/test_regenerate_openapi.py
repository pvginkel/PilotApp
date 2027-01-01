"""The OpenAPI cache made again (`scripts/regenerate-openapi.py`), over a tree of
two apps of the test's own, whose backends are a file server on the documents each
would answer."""

import json
import re
import runpy
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from scripts.tests.support import ROOT, Command

DOCUMENTS = {
    "core": {"external.json": "api/core/docs", "ui.json": "api/core/ui/docs"},
    "projects": {
        "openapi.json": "api/projects/docs",
        "external.json": "api/projects/docs/external",
    },
}
"""The folder of each app's documents, as its backend answers them, by the file of
its cache that each is written to."""

COPY = "apps/projects/frontend/openapi-core/ui.json"
"""Where today's app has its copy of Core's `ui.json`."""

PART = "apps/core/frontend/src/exceptions/projects-api.json"
"""Where Core's page has its part of today's app's `openapi.json`."""

_SHIP = {"$ref": "#/components/schemas/Ship"}

API = {
    "openapi": "3.1.0",
    "paths": {
        "/api/ships": {"get": {"answer": _SHIP}, "post": {"body": _SHIP}},
        "/api/crew": {"get": {"answer": {"$ref": "#/components/schemas/Crew"}}},
    },
    "components": {
        "schemas": {
            "Crew": {"names": "text"},
            "Mast": {"sails": "number"},
            "Ship": {"masts": {"$ref": "#/components/schemas/Mast"}},
        }
    },
}
"""The calls that each document describes."""

BACKEND = f'cd served && exec {shlex.quote(sys.executable)} -m http.server "$PORT"'


@pytest.fixture
def tree(tmp_path: Path) -> Path:
    """The script's repository, with an app `core` and an app `projects`."""
    root = tmp_path / "PilotApp"
    (root / "scripts").mkdir(parents=True)
    shutil.copy(ROOT / "scripts" / "regenerate-openapi.py", root / "scripts")
    for app, folders in DOCUMENTS.items():
        for folder in folders.values():
            served = root / "apps" / app / "backend" / "served" / folder
            served.mkdir(parents=True)
            (served / "openapi.json").write_text(
                f'{{"info":{{"title":"{folder} – é"}},"least":1.0,"step":1e-9,'
                f"{json.dumps(API)[1:]}"
            )
        (root / "apps" / app / "frontend").mkdir()
    _have_part(root, {"/api/ships": {"get": {}}})
    return root


def _have_part(tree: Path, paths: dict[str, dict[str, object]]) -> None:
    part = tree / PART
    part.parent.mkdir(parents=True, exist_ok=True)
    part.write_text(json.dumps({"paths": paths}))


@pytest.fixture
def uv(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Command:
    command = Command(tmp_path, "uv", monkeypatch)
    command.answers("run dev", BACKEND)
    return command


@pytest.fixture
def pnpm(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Command:
    command = Command(tmp_path, "pnpm", monkeypatch)
    command.answers("generate:api:build", "pwd > generated; exit 0")
    return command


def _regenerate(tree: Path, *arguments: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(tree / "scripts" / "regenerate-openapi.py"), *arguments],
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )


def _caches(tree: Path) -> dict[str, dict[str, str]]:
    """Each app's cache, by the app, of those that have one: its files by name."""
    return {
        cache.parents[1].name: {file.name: file.read_text() for file in cache.iterdir()}
        for cache in tree.glob("apps/*/backend/openapi-cache")
    }


def _written(app: str) -> dict[str, str]:
    """The app's documents as `JSON.stringify(…, null, 2)` writes them."""
    return {
        name: f"""{{
  "info": {{
    "title": "{folder} – é"
  }},
  "least": 1,
  "step": 1e-9,
{json.dumps(API, indent=2)[2:]}"""
        for name, folder in DOCUMENTS[app].items()
    }


def _copies(tree: Path) -> dict[str, str]:
    """What the frontends have of other apps' documents, by the path of each."""
    return {
        str(copy.relative_to(tree)): copy.read_text()
        for copy in tree.glob("apps/*/frontend/openapi-*/*")
    }


def test_each_app_answers_its_documents_at_the_addresses_the_script_asks() -> None:
    folders = {
        config.parents[3].name: set(
            re.findall(r'^ +path="(.*?)",', config.read_text(), re.M)
        )
        for config in (ROOT / "apps").glob("*/backend/app/utils/spectree_config.py")
    }
    script = runpy.run_path(str(ROOT / "scripts" / "regenerate-openapi.py"))

    assert folders == {app: set(each.values()) for app, each in DOCUMENTS.items()}
    assert script["DOCUMENTS"] == {
        app: {name: f"/{folder}/openapi.json" for name, folder in each.items()}
        for app, each in DOCUMENTS.items()
    }


def test_the_app_named_has_its_cache_written_with_its_copies_and_no_other(
    tree: Path, uv: Command, pnpm: Command
) -> None:
    ended = _regenerate(tree, "--app", "core")

    assert ended.returncode == 0, ended.stderr
    assert _caches(tree) == {"core": _written("core")}
    assert _copies(tree) == {COPY: _written("core")["ui.json"]}
    assert pnpm.calls() == []


def test_with_the_frontend_todays_app_has_its_client_made_from_the_cache(
    tree: Path, uv: Command, pnpm: Command
) -> None:
    ended = _regenerate(tree, "--frontend")

    assert ended.returncode == 0, ended.stderr
    assert _caches(tree) == {"projects": _written("projects")}
    assert _copies(tree) == {}
    assert pnpm.calls() == ["generate:api:build"]
    frontend = tree / "apps" / "projects" / "frontend"
    assert (frontend / "generated").read_text().strip() == str(frontend)


def test_cores_page_has_the_calls_that_its_part_names_as_they_are_now(
    tree: Path, uv: Command, pnpm: Command
) -> None:
    ended = _regenerate(tree)

    assert ended.returncode == 0, ended.stderr
    schemas = API["components"]["schemas"]
    assert json.loads((tree / PART).read_text()) == {
        "openapi": "3.1.0",
        "info": {"title": "api/projects/docs – é"},
        "paths": {"/api/ships": {"get": API["paths"]["/api/ships"]["get"]}},
        "components": {"schemas": {name: schemas[name] for name in ("Mast", "Ship")}},
    }


def test_a_call_of_cores_page_that_the_api_has_no_longer_is_named_and_nothing_written(
    tree: Path, uv: Command, pnpm: Command
) -> None:
    _have_part(tree, {"/api/ships": {"get": {}, "delete": {}}})
    before = (tree / PART).read_text()

    ended = _regenerate(tree)

    assert ended.returncode != 0
    assert f"DELETE /api/ships is in {PART}, and in the backend's API no longer" in (
        ended.stderr
    )
    assert _caches(tree) == {}
    assert (tree / PART).read_text() == before


def test_a_document_that_does_not_come_leaves_the_others_as_they_were(
    tree: Path, uv: Command, pnpm: Command
) -> None:
    served = tree / "apps" / "core" / "backend" / "served"
    (served / DOCUMENTS["core"]["ui.json"] / "openapi.json").unlink()

    ended = _regenerate(tree, "--app", "core", "--timeout", "3")

    assert ended.returncode != 0
    assert "/api/core/ui/docs/openapi.json" in ended.stderr
    assert _caches(tree) == {}
    assert _copies(tree) == {}


def test_a_backend_that_does_not_start_leaves_the_cache_as_it_was(
    tree: Path, uv: Command, pnpm: Command
) -> None:
    uv.answers("run dev", "exit 3")

    ended = _regenerate(tree, "--app", "core", "--frontend")

    assert ended.returncode != 0
    assert "Backend exited before becoming ready (exit code 3)" in ended.stderr
    assert _caches(tree) == {}
    assert pnpm.calls() == []
