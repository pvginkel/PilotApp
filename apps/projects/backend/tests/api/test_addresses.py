"""Where the API answers, by who calls a route (`app/api/__init__.py`): another
program under `/api/projects`, and the screen under `/api/projects/ui`; and which of the
app's two descriptions a route is in."""

import json
import re
import uuid
from collections import Counter
from pathlib import Path
from typing import Any

import pytest
from flask import Flask
from flask.testing import FlaskClient

from app.models import User
from tests.api.projects.support import _make
from tests.support.core import RunningCore
from tests.support.unrouted_requests import UnroutedRequests

API = "/api/projects"

BOTH = {
    "GET /projects",
    "POST /projects",
    "GET /projects/<uuid:project_id>",
    "GET /sse/stream",
}
"""What the screen and another program both call, under the address of each."""

EXTERNAL = BOTH | {
    "GET /collector/files",
    "GET /collector/inventory",
    "GET /collector/repositories",
    "GET /conversations",
    "GET /conversations/<uuid:conversation_id>",
    "GET /conversations/<uuid:conversation_id>/response",
    "GET /dashboard/digest",
    "GET /dashboard/master-data",
    "GET /dashboard/things",
    "GET /dashboard/words",
    "GET /projects/head",
    "GET /projects/items",
    "GET /repositories",
    "GET /sync/events",
    "GET /sync/files/<path:path>",
    "GET /tree/entries",
    "GET /tree/matches",
    "GET /tree/text",
    "POST /collector/commits",
    "POST /collector/labels",
    "POST /collector/publications",
    "POST /collector/walks",
    "POST /conversations",
    "POST /conversations/<uuid:conversation_id>/end",
    "POST /conversations/<uuid:conversation_id>/interrupt",
    "POST /conversations/<uuid:conversation_id>/messages",
    "POST /sync/check",
    "POST /sync/manifest",
    "POST /tracker-events/<tracker>",
    "PUT /collector/classes",
    "PUT /collector/vocabularies",
    "PUT /dashboard/workflow",
    "PUT /sync/files/<path:path>",
}
"""What another program calls: Pilot's MCP server, the collector, the store's
sidecar, the tracker and the LED board, each written against these addresses."""

SERVICES = {
    "GET /files",
    "GET /files/matches",
    "GET /files/text",
    "GET /list",
    "GET /pilot-conversations",
    "GET /pilot-conversations/<uuid:conversation_id>",
    "GET /pilot-conversations/<uuid:conversation_id>/response",
    "GET /project",
    "GET /project-items",
    "GET /work-item",
    "POST /pilot-conversations",
    "POST /pilot-conversations/<uuid:conversation_id>/end",
    "POST /pilot-conversations/<uuid:conversation_id>/interrupt",
    "POST /pilot-conversations/<uuid:conversation_id>/messages",
    "POST /start",
}
"""What a service calls by the client package (`app/api/external/`), a gate and a
description of their own over it. Each address is there for good, and was never
another's."""

CACHE = Path(__file__).resolve().parents[2] / "openapi-cache"


def _operations(app: Flask) -> dict[str, str]:
    """Each operation of the API, as its method and its rule, with the endpoint
    that answers it; the API's description of itself is none."""
    return {
        f"{method} {rule.rule}": rule.endpoint
        for rule in app.url_map.iter_rules()
        if rule.rule.startswith("/api") and not rule.rule.startswith(f"{API}/docs")
        for method in (rule.methods or set()) - {"HEAD", "OPTIONS"}
    }


def _under(operations: dict[str, str], address: str) -> dict[str, str]:
    """The operations under an address, each without it."""
    return {
        operation.replace(f" {address}/", " /"): endpoint
        for operation, endpoint in operations.items()
        if f" {address}/" in operation
    }


def _described(name: str) -> set[str]:
    """The operations of a committed description, which `tests/test_openapi_cache.py`
    holds to be the backend's."""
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
        rules = {rule.rule for rule in app.url_map.iter_rules()}

        assert [
            rule
            for rule in sorted(rules)
            if rule.startswith("/api") and not rule.startswith(f"{API}/")
        ] == []

    def test_another_programs_are_these_and_no_other(self, app: Flask) -> None:
        inside = ("ui", "testing")

        external = {
            operation
            for operation in _under(_operations(app), API)
            if operation.split("/")[1] not in inside
        }

        assert external == EXTERNAL | SERVICES

    def test_the_gate_for_a_services_token_alone_is_over_these_and_no_other(
        self, app: Flask
    ) -> None:
        gated = {
            operation
            for operation, endpoint in _operations(app).items()
            if endpoint.startswith("external.")
        }

        assert {each.replace(f" {API}/", " /") for each in gated} == SERVICES

    def test_no_address_has_two_routes(self, app: Flask) -> None:
        """The one registered first would answer, and nothing would say so."""
        routes = Counter(
            f"{method} {re.sub('<.*?>', '<>', rule.rule)}"
            for rule in app.url_map.iter_rules()
            for method in (rule.methods or set()) - {"HEAD", "OPTIONS"}
        )

        assert [route for route, count in routes.items() if count > 1] == []

    def test_the_stream_alone_is_let_through_the_gate_to_check_its_caller_itself(
        self, app: Flask
    ) -> None:
        gated = {
            operation: app.view_functions[endpoint]
            for operation, endpoint in _operations(app).items()
            if endpoint.startswith("api.")
        }

        assert {
            operation
            for operation, view in gated.items()
            if getattr(view, "is_public", False)
        } == {f"GET {API}/sse/stream", f"GET {API}/ui/sse/stream"}

    def test_the_four_that_both_call_are_at_both_addresses_by_one_handler(
        self, app: Flask
    ) -> None:
        operations = _operations(app)
        external = _under(operations, API)
        screens = _under(operations, f"{API}/ui")

        assert external.keys() & screens.keys() == BOTH
        for operation in BOTH:
            ours, theirs = screens[operation], external[operation]
            assert ours != theirs
            assert app.view_functions[ours] is app.view_functions[theirs]


class TestTheDescriptions:
    def test_what_a_service_calls_is_in_its_own_and_in_no_other(self) -> None:
        services = {each.replace(" /", f" {API}/") for each in SERVICES}

        assert _described("external.json") == {
            re.sub(r"<(?:\w+:)?(\w+)>", r"{\1}", each) for each in services
        }
        assert not _described("external.json") & _described("openapi.json")


@pytest.mark.parametrize("address", [API, f"{API}/ui"], ids=["external", "the-screens"])
class TestWhatBothCall:
    """The three on projects, behind the sign-in's gate at both addresses; the
    stream, which checks its caller itself, is `tests/test_sse_stream.py`'s."""

    @pytest.fixture
    def project_id(self, oidc_app: Flask, person: User) -> uuid.UUID:
        return _make(oidc_app.container)

    @pytest.fixture
    def signed_in(self, oidc_client: FlaskClient, core: RunningCore) -> Any:
        """Signs in to `oidc_client` with the roles given."""

        def sign_in(*roles: str) -> None:
            token = core.token("subject-ada", roles)
            oidc_client.set_cookie("access_token", token, path="/")

        return sign_in

    def test_the_list_and_one_project_are_read(
        self,
        address: str,
        oidc_client: FlaskClient,
        signed_in: Any,
        project_id: uuid.UUID,
    ) -> None:
        signed_in("editor")

        listed = oidc_client.get(f"{address}/projects")
        head = oidc_client.get(f"{address}/projects/{project_id}")

        assert (listed.status_code, head.status_code) == (200, 200)
        assert [row["id"] for row in listed.get_json()["projects"]] == [str(project_id)]
        assert head.get_json()["id"] == str(project_id)

    def test_a_start_is_read_by_the_same_rules(
        self, address: str, oidc_client: FlaskClient, signed_in: Any
    ) -> None:
        signed_in("editor")

        response = oidc_client.post(f"{address}/projects", json={"words": " "})

        assert response.status_code == 400

    @pytest.mark.parametrize(
        ("roles", "refusal"), [(None, 401), (["reader"], 403)], ids=["no-one", "reader"]
    )
    def test_the_gate_refuses_who_may_not(
        self,
        address: str,
        oidc_client: FlaskClient,
        signed_in: Any,
        project_id: uuid.UUID,
        roles: list[str] | None,
        refusal: int,
    ) -> None:
        if roles is not None:
            signed_in(*roles)

        answers = [
            oidc_client.get(f"{address}/projects"),
            oidc_client.get(f"{address}/projects/{project_id}"),
            oidc_client.post(f"{address}/projects", json={"words": "Hi"}),
        ]

        assert [answer.status_code for answer in answers] == [refusal] * 3


@pytest.mark.parametrize(
    "path",
    [
        API,
        "/api/items",
        f"{API}/none",
        # Core's, who has the people and signs them in.
        f"{API}/ui/people/self",
        f"{API}/ui/people/self/handle",
        f"{API}/ui/people/self/alarms",
        f"{API}/testing/service-users",
        f"{API}/ui/auth/self",
        f"{API}/ui/auth/login",
        f"{API}/ui/auth/logout",
        f"{API}/public/auth/callback",
        f"{API}/testing/auth/session",
    ],
)
def test_an_address_that_no_route_has_is_not_found_in_json(
    client: FlaskClient, unrouted_requests: UnroutedRequests, path: str
) -> None:
    response = client.get(path)

    assert response.status_code == 404
    assert response.get_json()["error"] == "Resource not found"
    assert [request.path for request in unrouted_requests.drain()] == [path]
