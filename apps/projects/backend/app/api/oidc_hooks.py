"""The sign-in's gate on the API blueprint."""

import logging

from dependency_injector.wiring import Provide, inject
from flask import Blueprint, current_app, request

from app.exceptions import AuthenticationException, AuthorizationException
from app.services.auth_service import AuthService
from app.services.container import ServiceContainer
from app.utils.auth import authenticate_request

logger = logging.getLogger(__name__)


def authenticate_api_request(
    auth_service: AuthService,
) -> None | tuple[dict[str, str], int]:
    """Authenticate the current /api/projects request.

    Runs ``authenticate_request`` for the endpoint: tolerant for a ``@public``
    one, throwing for any other. Maps AuthenticationException to 401 and
    AuthorizationException to 403. While no sign-in can be checked yet, its
    SignInUnavailableException goes to the app's error handler, as a 503.

    Returns:
        None if the request may proceed, else the error response tuple
    """
    endpoint = request.endpoint
    view_func = current_app.view_functions.get(endpoint) if endpoint else None
    is_public = bool(view_func and getattr(view_func, "is_public", False))

    logger.debug(
        "Authenticating request to %s %s (public=%s)",
        request.method,
        request.path,
        is_public,
    )
    try:
        authenticate_request(auth_service, view_func, throw_on_error=not is_public)
        return None
    except AuthenticationException as e:
        logger.warning("Authentication failed: %s", str(e))
        return {"error": str(e)}, 401
    except AuthorizationException as e:
        logger.warning("Authorization failed: %s", str(e))
        return {"error": str(e)}, 403


def register_oidc_hooks(api_bp: Blueprint) -> None:
    """Register the authentication hook on the API blueprint.

    This sets up before_request authentication on `api_bp`, and so on what is
    nested in it. No answer sets or clears a cookie of the sign-in: people sign
    in and out at Core, and only Core renews a sign-in.
    """

    @api_bp.before_request
    @inject
    def before_request_authentication(
        auth_service: AuthService = Provide[ServiceContainer.auth_service],
    ) -> None | tuple[dict[str, str], int]:
        """Authenticate every request to an endpoint of `api_bp` before it is handled.

        A ``@public`` endpoint still resolves a signed-in caller, but a request
        that fails to authenticate proceeds without an auth context instead of
        answering 401.

        Returns:
            None if the request may proceed, else the error response tuple
        """
        return authenticate_api_request(auth_service)
