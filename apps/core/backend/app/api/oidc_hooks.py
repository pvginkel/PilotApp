"""The gate of the API: who may call a route goes by the address that it is at."""

import logging

from dependency_injector.wiring import Provide, inject
from flask import Blueprint, current_app, g, request

from app.config import Settings
from app.services.auth_service import AuthService
from app.services.container import ServiceContainer
from app.utils.auth import authenticate_person, authenticate_service

logger = logging.getLogger(__name__)


def register_oidc_hooks(
    api_bp: Blueprint, ui_bp: Blueprint, *without: Blueprint
) -> None:
    """Have every request to `api_bp`, and to what is nested in it, checked before it is
    handled: at `ui_bp` for a person's sign-in, which the page sends as a cookie, and
    anywhere else for another service's token in the Authorization header. A route that
    says nothing of its callers is so another service's.

    Args:
        without: What nested in `api_bp` asks for neither
    """
    person = _nested(api_bp, ui_bp)
    nobody = {_nested(api_bp, blueprint) for blueprint in without}

    @api_bp.before_request
    @inject
    def authenticate_api_request(
        auth_service: AuthService = Provide[ServiceContainer.auth_service],
        config: Settings = Provide[ServiceContainer.config],
    ) -> None:
        view = current_app.view_functions[request.endpoint or ""]
        inside = request.blueprints
        if nobody.intersection(inside) or getattr(view, "is_public", False):
            return
        authenticate = authenticate_person if person in inside else authenticate_service
        caller = authenticate(auth_service, config)
        g.auth_context = caller
        logger.info(
            "Request authenticated: subject=%s app=%s roles=%s",
            caller.subject,
            caller.app,
            sorted(caller.roles),
        )


def _nested(api_bp: Blueprint, blueprint: Blueprint) -> str:
    """The name that a request has a blueprint nested in `api_bp` by."""
    return f"{api_bp.name}.{blueprint.name}"
