"""The addresses of the two backends that the dev stack and the scripts call: each is
one of today's app's or of Core's, by their committed descriptions, but for the roll
check's, which none of them is. Nothing here runs them, and each fails on a stale one
only once it is run against a backend."""

import json
import re
from urllib.parse import urlsplit

import pytest

from scripts.tests.support import ROOT, load

DESCRIPTION = ROOT / "apps/projects/backend/openapi-cache/openapi.json"
EXTERNAL = DESCRIPTION.with_name("external.json")
CORES = [
    ROOT / "apps/core/backend/openapi-cache" / name
    for name in ("external.json", "ui.json")
]

CALLED = re.compile(r"(?:\{base\}|\{BACKEND\}|localhost:3501)(/api/[\w/{}.-]*)")
"""An address behind the backend's origin, as each caller writes it."""


@pytest.mark.parametrize(
    ("caller", "called"),
    [
        (
            "scripts/dev-sign-in.py",
            {
                "/api/core/public/auth/callback",
                "/api/core/ui/auth/login",
                "/api/core/ui/auth/self",
            },
        ),
        (
            "scripts/sync-live-proof.py",
            {
                "/api/projects/sync/files/{path}",
                "/api/projects/sync/manifest",
                "/api/projects/testing/sync/answer",
                "/api/projects/testing/sync/manifest",
            },
        ),
    ],
)
def test_a_script_calls_addresses_that_a_backend_has(
    caller: str, called: set[str]
) -> None:
    paths = {
        path
        for description in (DESCRIPTION, *CORES)
        for path in json.loads(description.read_text())["paths"]
    }

    assert set(CALLED.findall((ROOT / caller).read_text())) == called
    assert called <= paths


def test_the_editors_proxy_calls_the_fake_controller_where_the_backend_has_it() -> None:
    paths = json.loads(DESCRIPTION.read_text())["paths"]
    procfile = (ROOT / "Procfile.dev").read_text()

    fakes = {address.removesuffix("/fake") for address in CALLED.findall(procfile)}

    assert fakes == {"/api/projects/testing/controller"}
    assert "/api/projects/testing/controller/{path}" in paths


def test_the_dev_stacks_page_finds_each_backend_where_the_stack_starts_it() -> None:
    procfile = (ROOT / "Procfile.dev").read_text()
    frontend = ROOT / "apps/projects/frontend"
    settings = "".join(
        (frontend / name).read_text()
        for name in ("vite.config.ts", "vite-proxy-extensions.ts")
    )

    started = re.findall(r"cd apps/(\w+)/backend && .*PORT=(\d+)", procfile)
    found = re.findall(
        r"process\.env\.(\w+)_URL \|\| 'http://localhost:(\d+)'", settings
    )

    assert dict(started) == {"projects": "3501", "core": "3521"}
    assert dict(found) == {
        "BACKEND": dict(started)["projects"],
        "CORE": dict(started)["core"],
        "CODE_PROXY": "3504",
    }


def test_the_roll_check_reads_an_address_that_no_route_has(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _, probe = load("roll-check", monkeypatch).PROBES
    address = urlsplit(probe).path
    paths = {
        path
        for description in (DESCRIPTION, EXTERNAL)
        for path in json.loads(description.read_text())["paths"]
    }
    routes = [re.sub(r"\{\w+\}", "[^/]+", path) for path in paths]

    assert address.startswith("/api/projects/")
    assert not [route for route in routes if re.fullmatch(route, address)]


def test_the_roll_check_tells_the_backends_answer_there_from_cores(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _, answer = load("roll-check", monkeypatch).PROBES.values()
    handlers = ROOT / "apps/projects/backend/app/utils/flask_error_handlers.py"
    snippet = ROOT / "apps/core/frontend/snippets/no-address.conf"
    said = re.search(r"^return 404 '(.*)';$", snippet.read_text(), re.M)
    assert said is not None

    status, _, error = answer.partition(" ")

    assert status == "404"
    assert f'"{error}"' in handlers.read_text()
    assert json.loads(said[1])["error"] != error
