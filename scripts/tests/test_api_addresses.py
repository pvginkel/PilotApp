"""The addresses of today's app that the dev stack and the scripts call: each is
one of the backend's, by its committed description. Nothing here runs them, and
each fails on a stale one only once it is run against a backend."""

import json
import re

import pytest

from scripts.tests.support import ROOT

DESCRIPTION = ROOT / "apps/projects/backend/openapi-cache/openapi.json"

CALLED = re.compile(r"(?:\{base\}|\{BACKEND\}|localhost:3501)(/api/[\w/{}.-]*)")
"""An address behind the backend's origin, as each caller writes it."""


@pytest.mark.parametrize(
    ("caller", "called"),
    [
        (
            "scripts/dev-sign-in.py",
            {
                "/api/projects/public/auth/callback",
                "/api/projects/ui/auth/login",
                "/api/projects/ui/auth/self",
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
def test_a_script_calls_addresses_that_the_backend_has(
    caller: str, called: set[str]
) -> None:
    paths = json.loads(DESCRIPTION.read_text())["paths"]

    assert set(CALLED.findall((ROOT / caller).read_text())) == called
    assert called <= paths.keys()


def test_the_editors_proxy_calls_the_fake_controller_where_the_backend_has_it() -> None:
    paths = json.loads(DESCRIPTION.read_text())["paths"]
    procfile = (ROOT / "Procfile.dev").read_text()

    fakes = {address.removesuffix("/fake") for address in CALLED.findall(procfile)}

    assert fakes == {"/api/projects/testing/controller"}
    assert "/api/projects/testing/controller/{path}" in paths
