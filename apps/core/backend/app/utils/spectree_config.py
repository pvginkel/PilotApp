"""
Spectree configuration with Pydantic v2 compatibility.

The app has two APIs, each with an OpenAPI description of its own: the external
one, its part for anyone included, at `/api/core/docs`, and the one of its own
screen at `/api/core/ui/docs`. A route's address says which it is in. The probes,
the metrics and the tests' endpoints are of neither API and in neither.
"""

import json
import logging
import re
from collections.abc import Iterator
from typing import Any

from flask import Flask, redirect
from spectree import SecurityScheme, SecuritySchemeData, SpecTree
from spectree.models import SecureType
from spectree.plugins.flask_plugin import FlaskPlugin
from werkzeug.routing import Rule

from app.consts import API_DESCRIPTION, API_TITLE, PROJECT_NAME

logger = logging.getLogger(__name__)

# Global Spectree instance that can be imported by API modules: it validates the
# routes of both APIs, and the two descriptions are made of what it knows.
# This will be initialized by configure_spectree() before any imports of the API modules.
# The type is being ignored to not over complicate the code and
# make the type checker happy.
api: SpecTree = None  # type: ignore

# Security scheme name used across the OpenAPI spec
BEARER_AUTH_SCHEME_NAME = "BearerAuth"


class _EveryRoute(FlaskPlugin):
    """Spectree on Flask, but that it describes the route of a web socket too, by the call
    that asks for one and by how that is answered. Spectree itself leaves it out."""

    def find_routes(self) -> Iterator[Rule]:
        yield from super().find_routes()
        for rule in self.get_current_app().url_map.iter_rules():
            if rule.websocket:
                yield rule


class _Description(SpecTree):
    """The description of one of the app's APIs, with the pages that show it: of
    what `source` knows, the routes beside its own `path`, but for those under an
    address of `leaves_out`, and the shapes that they use."""

    def __init__(
        self, source: SpecTree, *, leaves_out: tuple[str, ...] = (), **config: Any
    ) -> None:
        super().__init__(backend_name="flask", **config)
        self._source = source
        self._leaves_out = leaves_out

    @property
    def spec(self) -> dict[str, Any]:
        whole = self._source.spec
        address = f"/{self.config.path.removesuffix('docs')}"
        paths = {
            path: operations
            for path, operations in whole["paths"].items()
            if path.startswith(address) and not path.startswith(self._leaves_out)
        }
        components = whole["components"]
        return {
            **whole,
            "info": self.config.openapi_info(),
            "paths": paths,
            "components": {
                **components,
                "schemas": _schemas_of(paths, components["schemas"]),
            },
        }


def _schemas_of(paths: dict[str, Any], schemas: dict[str, Any]) -> dict[str, Any]:
    """The schemas that the paths use, and those that these use in turn."""
    used: dict[str, Any] = {}
    named = _schemas_named_in(paths)
    while named:
        name = named.pop()
        used[name] = schemas[name]
        named |= _schemas_named_in(schemas[name]) - used.keys()
    return used


def _schemas_named_in(part: dict[str, Any]) -> set[str]:
    return set(re.findall(r'"#/components/schemas/([^"]+)"', json.dumps(part)))


def configure_spectree(app: Flask) -> SpecTree:
    """
    Configure Spectree with proper Pydantic v2 integration and custom settings.

    Defines a BearerAuth security scheme so that per-endpoint security
    annotations can reference it, and registers the two descriptions.

    Returns:
        SpecTree: Configured Spectree instance
    """
    global api

    # Define a bearer JWT security scheme for the OpenAPI spec
    bearer_scheme = SecurityScheme(
        name=BEARER_AUTH_SCHEME_NAME,
        data=SecuritySchemeData(  # type: ignore[call-arg]
            type=SecureType.HTTP,
            scheme="bearer",
            bearerFormat="JWT",
        ),
    )

    # Create Spectree instance with Flask backend
    api = SpecTree(
        backend=_EveryRoute,
        validation_error_status=400,
        security_schemes=[bearer_scheme],
    )

    external = _Description(
        api,
        title=API_TITLE,
        version="1.0.0",
        description=f"{API_DESCRIPTION}. Its API for another service, with the part that asks for no credential.",
        path="api/core/docs",
        leaves_out=("/api/core/ui/", "/api/core/testing/"),
    )
    internal = _Description(
        api,
        title=f"{PROJECT_NAME} UI API",
        version="1.0.0",
        description=f"{API_DESCRIPTION}. The API of its own screen.",
        path="api/core/ui/docs",
    )

    for description in (external, internal):
        # Register the description with the Flask app to create documentation routes
        description.register(app)
        _redirect_to_the_pages(app, f"/{description.config.path}")

    return api


def _redirect_to_the_pages(app: Flask, docs: str) -> None:
    """Add redirect routes for convenience, under a name by which Spectree takes
    them for its own and describes neither."""

    def docs_redirect() -> Any:
        return redirect(f"{docs}/swagger/", code=302)

    for rule in (docs, f"{docs}/"):
        app.add_url_rule(rule, endpoint=f"openapi_{docs}", view_func=docs_redirect)
