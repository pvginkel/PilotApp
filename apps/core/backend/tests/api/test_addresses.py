"""Where the API answers, by who calls a route (`app/api/__init__.py`): another
service under `/api/core`, the screen under `/api/core/ui`, and anyone, with no
credential, under `/api/core/public`; and which description each route is in."""

import json
import re
from pathlib import Path

import pytest
from flask import Flask
from flask.testing import FlaskClient

API = "/api/core"

EXTERNAL = {
    "POST /token",
    "GET /people",
    "GET /events",
    "GET /apps",
    "PUT /apps/<name>",
    "GET /apps/<name>/channels",
    "PUT /apps/<name>/badges",
    "PUT /apps/<name>/conditions",
}
"""What another service calls, each as its method and its address after `API`."""

PUBLIC = {"GET /auth/callback", "GET /sign-in"}
"""What asks for no credential, each as its method and its address after
`API` and `/public`."""

CACHE = Path(__file__).resolve().parents[2] / "openapi-cache"


def _operations(app: Flask) -> set[str]:
    """Each operation of the API, as its method and its rule; the pages of its
    descriptions are none."""
    return {
        f"{method} {rule.rule}"
        for rule in app.url_map.iter_rules()
        if rule.rule.startswith("/api")
        and not re.match(f"{API}/(ui/)?docs(/|$)", rule.rule)
        for method in (rule.methods or set()) - {"HEAD", "OPTIONS"}
    }


def _under(operations: set[str], address: str) -> set[str]:
    """The operations under an address, each without it."""
    return {
        operation.replace(f" {address}/", " /")
        for operation in operations
        if f" {address}/" in operation
    }


def _described(name: str) -> set[str]:
    """The operations of a committed description, which
    `tests/test_openapi_cache.py` holds to be the backend's."""
    paths = json.loads((CACHE / name).read_text(encoding="utf-8"))["paths"]
    return {
        f"{method.upper()} {path}"
        for path, operations in paths.items()
        for method in operations
    }


class TestTheAddresses:
    def test_no_route_of_the_api_is_outside_the_apps_own_address(
        self, app: Flask
    ) -> None:
        assert [
            operation
            for operation in sorted(_operations(app))
            if f" {API}/" not in operation
        ] == []

    def test_another_services_are_these_and_no_other(self, app: Flask) -> None:
        inside = ("ui", "public", "testing")

        external = {
            operation
            for operation in _under(_operations(app), API)
            if operation.split("/")[1] not in inside
        }

        assert external == EXTERNAL

    def test_what_asks_for_no_credential_is_these_and_no_other(
        self, app: Flask
    ) -> None:
        assert _under(_operations(app), f"{API}/public") == PUBLIC

    def test_the_sign_in_and_what_the_template_gives_are_the_screens(
        self, app: Flask
    ) -> None:
        assert _under(_operations(app), f"{API}/ui") >= {
            "GET /auth/login",
            "GET /auth/logout",
            "GET /auth/self",
            "POST /auth/renew",
            "GET /ui-setup",
            "GET /tasks/<task_id>/status",
            "POST /tasks/<task_id>/cancel",
            "DELETE /tasks/<task_id>",
        }


class TestTheDescriptions:
    def test_each_route_is_in_the_description_of_its_own_api(self, app: Flask) -> None:
        operations = {
            re.sub(r"<(?:\w+:)?(\w+)>", r"{\1}", operation)
            for operation in _operations(app)
        }
        screens = {each for each in operations if f" {API}/ui/" in each}
        suites = {each for each in operations if f" {API}/testing/" in each}

        assert _described("ui.json") == screens
        assert _described("external.json") == operations - screens - suites

    @pytest.mark.parametrize("docs", [f"{API}/docs", f"{API}/ui/docs"])
    def test_a_description_has_its_pages_beside_it(
        self, client: FlaskClient, docs: str
    ) -> None:
        for address in (docs, f"{docs}/"):
            sent_on = client.get(address)
            assert (sent_on.status_code, sent_on.location) == (302, f"{docs}/swagger/")

        page = client.get(f"{docs}/swagger/")

        assert page.status_code == 200
        assert f"{docs}/openapi.json" in page.get_data(as_text=True)


class TestTheScreens:
    def test_the_deployments_facts_are_there(self, client: FlaskClient) -> None:
        answer = client.get(f"{API}/ui/ui-setup")

        assert answer.status_code == 200
        assert answer.get_json() == {"stage": "local-tst", "expose_internals": True}

    def test_the_tasks_are_there(self, client: FlaskClient) -> None:
        answers = [
            client.get(f"{API}/ui/tasks/none/status"),
            client.post(f"{API}/ui/tasks/none/cancel"),
            client.delete(f"{API}/ui/tasks/none"),
        ]

        assert [answer.status_code for answer in answers] == [404] * 3
        assert ["none" in answer.get_json()["error"] for answer in answers] == [
            True
        ] * 3


@pytest.mark.parametrize(
    "path",
    [
        API,
        f"{API}/none",
        "/api/ui-setup",
        "/api/tasks/none/status",
        "/api/docs",
        "/api/docs/openapi.json",
    ],
)
def test_an_address_that_no_route_has_is_not_found_in_json(
    client: FlaskClient, path: str
) -> None:
    response = client.get(path)

    assert response.status_code == 404
    assert response.get_json()["error"] == "Resource not found"


@pytest.mark.parametrize(
    "path", ["/health/healthz", "/health/readyz", "/health/drain", "/metrics"]
)
def test_the_probes_and_the_metrics_stay_outside_the_api(app: Flask, path: str) -> None:
    assert path in {rule.rule for rule in app.url_map.iter_rules()}
