"""The committed OpenAPI cache matches the backend's documents.

openapi-cache/ has a committed copy of each of this backend's two documents:
openapi.json, /api/projects/docs/openapi.json, which the frontend generates its
API client from, through the link frontend/openapi-cache, and external.json,
/api/projects/docs/external/openapi.json, which describes the calls that a service's
token alone opens. An API change that is committed without refreshing the cache leaves
them, and the client, describing the old API, and nothing else fails. This test does.

Core's page calls this API for a few things, and has the part of openapi.json that
describes those calls. It is held to the committed file here, where a change of the
API is red, and by its types the page is then held to it.

The documents come from an app built in a process of its own, from the
environment and ``.env`` alone: the suite's fixtures (``test_settings``,
``test_app_settings``) don't reach it. So a setting the app cannot start
without, which the suite gives only through those fixtures, is missing there.
A dev environment's ``.env`` hides that, and CI has none. Give such a setting
a default at the top of ``tests/conftest.py``, which the process inherits:
``os.environ.setdefault("MY_SETTING", "value")``.
"""

import json
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

_BACKEND_DIR = Path(__file__).resolve().parent.parent
_CACHE_DIR = _BACKEND_DIR / "openapi-cache"
_APPS_DIR = _BACKEND_DIR.parents[1]
_PART = _APPS_DIR / "core" / "frontend" / "src" / "exceptions" / "projects-api.json"

_DOCUMENTS = {
    "openapi.json": "/api/projects/docs/openapi.json",
    "external.json": "/api/projects/docs/external/openapi.json",
}

# Spectree documents only the first app a process creates, and the suite
# creates many, so the documents come from an app built in a fresh process.
# They go to files: the app may log to stdout or stderr while it starts.
_DUMP_DOCUMENTS = """
import json
import sys
from pathlib import Path

from app import create_app

app = create_app(skip_background_services=True)
for name, address in json.loads(sys.argv[2]).items():
    response = app.test_client().get(address)
    if response.status_code != 200:
        sys.exit(f"GET {address} answered {response.status_code}")
    (Path(sys.argv[1]) / name).write_text(json.dumps(response.get_json()))
"""


def _differences(cached: dict[str, Any], current: dict[str, Any]) -> list[str]:
    """Name what differs, so the failure says more than "stale"."""
    lines: list[str] = []
    cached_paths = cached.get("paths", {})
    current_paths = current.get("paths", {})
    for path in sorted(current_paths.keys() - cached_paths.keys()):
        lines.append(f"  not in the cache: {path}")
    for path in sorted(cached_paths.keys() - current_paths.keys()):
        lines.append(f"  no longer in the backend: {path}")
    for path in sorted(cached_paths.keys() & current_paths.keys()):
        if cached_paths[path] != current_paths[path]:
            lines.append(f"  changed: {path}")
    for key in sorted((cached.keys() | current.keys()) - {"paths"}):
        if cached.get(key) != current.get(key):
            lines.append(f"  changed: the document's {key!r}")
    return lines


@pytest.fixture(scope="module")
def documents(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """The folder with the backend's documents, each by its name in the cache."""
    folder = tmp_path_factory.mktemp("documents")
    result = subprocess.run(
        [sys.executable, "-c", _DUMP_DOCUMENTS, str(folder), json.dumps(_DOCUMENTS)],
        cwd=_BACKEND_DIR,
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert result.returncode == 0, (
        "Building the app for its OpenAPI documents failed. It is built from the "
        "environment alone, not from the suite's fixtures: a setting it needs "
        "gets a default in tests/conftest.py (see this module's docstring).\n"
        f"{result.stderr[-4000:]}"
    )
    return folder


@pytest.mark.parametrize("name", _DOCUMENTS)
def test_the_openapi_cache_matches_the_backend(documents: Path, name: str) -> None:
    current = json.loads((documents / name).read_text(encoding="utf-8"))
    cached = json.loads((_CACHE_DIR / name).read_text(encoding="utf-8"))

    if cached != current:
        pytest.fail(
            f"apps/projects/backend/openapi-cache/{name} does not match the backend's "
            f"{_DOCUMENTS[name]}. Run scripts/regenerate-openapi.py --frontend from the "
            "repository root, and commit the cache.\n"
            + "\n".join(_differences(cached, current)),
            pytrace=False,
        )


def test_what_cores_page_has_of_the_api_is_as_in_the_committed_file() -> None:
    whole = json.loads((_CACHE_DIR / "openapi.json").read_text(encoding="utf-8"))
    part = json.loads(_PART.read_text(encoding="utf-8"))

    stale = [
        f"  {method.upper()} {path}"
        for path, methods in part["paths"].items()
        for method, call in methods.items()
        if call != whole["paths"].get(path, {}).get(method)
    ] + [
        f"  the schema {name}"
        for name, schema in part["components"]["schemas"].items()
        if schema != whole["components"]["schemas"].get(name)
    ]
    if stale:
        pytest.fail(
            f"apps/{_PART.relative_to(_APPS_DIR)} is not as in "
            "apps/projects/backend/openapi-cache/openapi.json. Run "
            "scripts/regenerate-openapi.py --frontend from the repository root, commit "
            "both, and see what Core's page makes of it: kc project lint --project "
            "core:frontend.\n" + "\n".join(stale),
            pytrace=False,
        )
