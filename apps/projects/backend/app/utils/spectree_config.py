"""
Spectree configuration with Pydantic v2 compatibility.

The app has two OpenAPI descriptions, each of the routes that its own instance
validates: `external_api`'s, of the calls that a service's token alone opens
(`app/api/external/`), and `api`'s, of every other route.
"""

import logging
import re
from typing import Any

from flask import Flask, Request, redirect
from pydantic import ValidationError
from spectree import SecurityScheme, SecuritySchemeData, SpecTree
from spectree.models import SecureType

from app.consts import API_DESCRIPTION, API_TITLE
from app.exceptions import ValidationException
from app.schemas.common import ApiErrorResponseSchema
from app.services.auth_service import EDITOR

logger = logging.getLogger(__name__)

# Global Spectree instances that can be imported by API modules.
# These will be initialized by configure_spectree() before any imports of the API modules.
# The type is being ignored to not over complicate the code and
# make the type checker happy.
api: SpecTree = None  # type: ignore
external_api: SpecTree = None  # type: ignore

# Security scheme name used across the OpenAPI spec
BEARER_AUTH_SCHEME_NAME = "BearerAuth"

# Regex to convert Flask path params to OpenAPI format:
# <int:id>, <string:key>, <key> -> {id}, {key}, {key}
_FLASK_PARAM_RE = re.compile(r"<(?:\w+:)?(\w+)>")


def configure_spectree(app: Flask) -> SpecTree:
    """
    Configure Spectree with proper Pydantic v2 integration and custom settings.

    Defines a BearerAuth security scheme so that per-endpoint security
    annotations can reference it.

    Returns:
        SpecTree: Configured Spectree instance, `api`
    """
    global api, external_api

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
        backend_name="flask",
        title=API_TITLE,
        version="1.0.0",
        description=API_DESCRIPTION,
        path="api/projects/docs",  # OpenAPI docs available at /api/projects/docs
        validation_error_status=400,
        security_schemes=[bearer_scheme],
    )

    external_api = SpecTree(
        backend_name="flask",
        title=f"{API_TITLE} for services",
        version="1.0.0",
        description=f"{API_DESCRIPTION}. What a service calls, with a token of its own.",
        path="api/projects/docs/external",
        # The routes that it validates, and no other.
        mode="strict",
        before=refuse_in_words,
        validation_error_status=400,
        validation_error_model=ApiErrorResponseSchema,
        security_schemes=[bearer_scheme],
        security={BEARER_AUTH_SCHEME_NAME: []},
    )

    for description in (api, external_api):
        # Register the SpecTree with the Flask app to create documentation routes
        description.register(app)
        _redirect_to_the_pages(app, f"/{description.config.path}")

    return api


def _redirect_to_the_pages(app: Flask, docs: str) -> None:
    """Add redirect routes for convenience."""

    def docs_redirect() -> Any:
        return redirect(f"{docs}/swagger/", code=302)

    for rule in (docs, f"{docs}/"):
        app.add_url_rule(rule, endpoint=f"openapi_{docs}", view_func=docs_redirect)


def refuse_in_words(
    request: Request, _response: Any, error: ValidationError | None, _instance: Any
) -> None:
    """Refuse a request that the validator doesn't take in the error envelope of the app,
    with what is wrong with it. By itself the validator answers a bare list, and reads a
    body that is no JSON as an empty one.

    Raises:
        ValidationException: The body isn't a JSON object, or a value isn't one that the
            route takes
    """
    if request.get_data() and not isinstance(request.get_json(silent=True), dict):
        raise ValidationException("The body of the request is not a JSON object")
    if error is not None:
        raise ValidationException(_in_words(error)) from error


def _in_words(error: ValidationError) -> str:
    """Each value that is wrong, by its name, and what is wrong with it."""
    words = []
    for each in error.errors():
        name = ".".join(map(str, each["loc"]))
        wrong = each["msg"].removeprefix("Value error, ")
        words.append(f"{name}: {wrong}" if name else wrong)
    return "; ".join(words)


def annotate_openapi_security(app: Any) -> None:
    """Post-process the OpenAPI spec to add per-endpoint security annotations.

    Injects ``security`` and ``x-required-role``, the one role that lets
    somebody in, into the Spectree spec for each registered route that asks
    for it.  Also stores the per-endpoint role map on the app as
    ``app.openapi_role_map`` for programmatic consumption.

    This function is best-effort: if the spec annotation fails it logs a
    warning and continues rather than crashing the app.

    Args:
        app: The Flask application instance (App with container attribute)
    """
    try:
        with app.app_context():
            # Build a role map: {openapi_path: {method: role_label}}
            # This is independent of Spectree's spec and works regardless
            # of global SpecTree instance state.
            role_map = _role_map(app)

            # Store the role map on the app for tests and frontend consumption
            app.openapi_role_map = role_map

            # Build the role configuration summary for the spec root
            auth_roles: dict[str, Any] = {
                "read": EDITOR,
                "write": EDITOR,
                "admin": None,
                "hierarchy": {},
            }
            app.openapi_auth_roles = auth_roles

            # Now inject into the Spectree spec if it's available.  The
            # spec may not be fully populated when multiple create_app()
            # calls occur (test fixtures), so this is best-effort.
            try:
                _annotate_spec(api.spec, role_map, auth_roles)
            except Exception:
                logger.debug(
                    "Could not annotate Spectree spec (may be stale in test)",
                    exc_info=True,
                )

        logger.info("OpenAPI spec annotated with per-endpoint security")

    except Exception:
        logger.warning(
            "Failed to annotate OpenAPI spec with security information",
            exc_info=True,
        )


def _role_map(app: Any) -> dict[str, dict[str, str]]:
    """The required role of each operation under /api/ that is not public:
    ``{openapi_path: {method: role}}``."""
    role_map: dict[str, dict[str, str]] = {}

    for rule in app.url_map.iter_rules():
        if not rule.rule.startswith("/api/"):
            continue

        view_func = app.view_functions.get(rule.endpoint)
        if view_func is None:
            continue

        if getattr(view_func, "is_public", False):
            continue

        openapi_path = _FLASK_PARAM_RE.sub(r"{\1}", rule.rule)

        for method in rule.methods:
            method_lower = method.lower()
            if method_lower in ("options", "head"):
                continue

            role_map.setdefault(openapi_path, {})[method_lower] = EDITOR

    return role_map


def _annotate_spec(
    spec: dict[str, Any],
    role_map: dict[str, dict[str, str]],
    auth_roles: dict[str, Any],
) -> None:
    """Inject the role configuration at the spec's root, and ``security`` and
    ``x-required-role`` into each operation of the role map the spec holds."""
    spec["x-auth-roles"] = auth_roles

    for path, methods in role_map.items():
        path_item = spec.get("paths", {}).get(path)
        if path_item is None:
            continue
        for method_lower, role_label in methods.items():
            operation = path_item.get(method_lower)
            if operation is None:
                continue
            operation["security"] = [{BEARER_AUTH_SCHEME_NAME: []}]
            operation["x-required-role"] = role_label
