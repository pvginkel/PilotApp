"""The addresses that the dev stack and the scripts call, and those of the dev stack's
own services. One of a backend's is today's app's or Core's, by their committed
descriptions, but for the roll check's, which none of them is. Nothing here runs them,
and each fails on a stale one only once it is run."""

import json
import re
from urllib.parse import urlsplit

import pytest
import yaml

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


def _found(app: str) -> dict[str, str]:
    """Where an app's dev server looks for each of the others, by its variable, where
    the dev stack doesn't say."""
    settings = "".join(
        (ROOT / "apps" / app / "frontend" / name).read_text()
        for name in ("vite.config.ts", "vite-proxy-extensions.ts")
    )
    return dict(
        re.findall(r"process\.env\.(\w+)_URL \|\| 'http://localhost:(\d+)'", settings)
    )


def _page_port(app: str) -> str:
    """The port of an app's dev server."""
    package = ROOT / "apps" / app / "frontend/package.json"
    _, _, port = json.loads(package.read_text())["scripts"]["dev"].partition("--port ")
    assert isinstance(port, str)
    return port


def test_the_dev_stacks_pages_find_each_backend_where_the_stack_starts_it() -> None:
    procfile = (ROOT / "Procfile.dev").read_text()

    started = dict(re.findall(r"cd apps/(\w+)/backend && .*PORT=(\d+)", procfile))

    assert started == {"projects": "3501", "core": "3521"}
    assert _found("core") == {"BACKEND": started["core"]}
    assert _found("projects") == {
        "BACKEND": started["projects"],
        "CORE": started["core"],
        "CODE_PROXY": "3504",
    }


def test_the_dev_stack_has_todays_page_in_the_shell_at_the_published_address() -> None:
    procfile = (ROOT / "Procfile.dev").read_text()
    config = yaml.safe_load((ROOT / ".kubecoder/config.yaml").read_text())

    shell = f"http://localhost:{_page_port('core')}"
    behind = re.findall(r"cd apps/core/frontend && APPS_URL=(\S+) pnpm dev", procfile)
    pilots = re.findall(r"cd apps/projects/backend && .*BASEURL=(\S+)", procfile)
    [published] = [port for port in config["ports"] if port["name"] == "frontend"]

    assert behind == [f"http://localhost:{_page_port('projects')}"]
    assert pilots == [shell]
    assert shell == f"http://localhost:{published['port']}"


def test_the_roll_check_reads_the_page_that_the_shell_has_in_its_frame(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    door, page, _ = load("roll-check", monkeypatch).PROBES
    apps = ROOT / "apps/core/frontend/other-apps/apps.json"
    pages = {app["name"]: app["page"] for app in json.loads(apps.read_text())}

    assert urlsplit(door).path == "/"
    assert urlsplit(page).path == f"{pages['projects']}/"


def test_the_roll_check_reads_an_address_that_no_route_has(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    *_, probe = load("roll-check", monkeypatch).PROBES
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
    *_, answer = load("roll-check", monkeypatch).PROBES.values()
    handlers = ROOT / "apps/projects/backend/app/utils/flask_error_handlers.py"
    snippet = ROOT / "apps/core/frontend/snippets/no-address.conf"
    said = re.search(r"^return 404 '(.*)';$", snippet.read_text(), re.M)
    assert said is not None

    status, _, error = answer.partition(" ")

    assert status == "404"
    assert f'"{error}"' in handlers.read_text()
    assert json.loads(said[1])["error"] != error
