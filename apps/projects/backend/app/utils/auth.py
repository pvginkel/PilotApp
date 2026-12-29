"""Authentication utilities: who a request is from, and whether they are let in."""

import logging
from collections.abc import Callable
from typing import Any

from flask import g, request

from app.exceptions import (
    AuthenticationException,
    AuthorizationException,
    SignInUnavailableException,
)
from app.services.auth_service import LOCAL_ADMIN, AuthContext, AuthService

logger = logging.getLogger(__name__)

# The cookie that a sign-in leaves its access token in.
ACCESS_TOKEN_COOKIE = "access_token"


def public(func: Callable[..., Any]) -> Callable[..., Any]:
    """Decorator to mark an endpoint as publicly accessible (no authentication required).

    Authentication becomes optional, not skipped: the request hook still
    resolves a signed-in caller from the session cookie, so the handler sees
    them through ``get_auth_context()``. When that fails, the request proceeds
    without an auth context instead of being refused, and a handler that needs
    a caller all the same takes them by ``require_auth_context()``. The
    Authorization header is not read, so an endpoint that checks a bearer token
    of its own keeps it to itself; ``@reads_bearer`` is the exception.

    The role check still applies to a caller who did sign in: one without the
    role gets 403, but for an endpoint that is ``@no_role_check`` too.

    Usage:
        @some_bp.route("/health")
        @public
        def health_check():
            return {"status": "healthy"}
    """
    func.is_public = True  # type: ignore[attr-defined]
    return func


def reads_bearer(func: Callable[..., Any]) -> Callable[..., Any]:
    """Decorator to have the gate of a ``@public`` endpoint read a bearer token.

    For an endpoint that a client outside the browser calls as it calls the
    rest of the API, with ``Authorization: Bearer <token>``, as well as the
    browser, with its cookies. The gate stays tolerant, and reads the token as
    it does for an endpoint that is not public: the access-token cookie first,
    then the Authorization header. Every other ``@public`` endpoint leaves the
    header unread.

    Usage:
        @sse_bp.route("/stream")
        @public
        @reads_bearer
        def stream():
            ...
    """
    func.reads_bearer = True  # type: ignore[attr-defined]
    return func


def no_role_check(func: Callable[..., Any]) -> Callable[..., Any]:
    """Decorator to exempt an endpoint from the role check.

    Authentication still runs; only authorization is skipped, the 403 for a
    caller without the role that lets somebody in.

    This is meant for the event stream, which makes the check itself. On any
    other endpoint it silently removes the role gate.

    Usage:
        @sse_bp.route("/stream")
        @public
        @no_role_check
        def stream():
            ...
    """
    func.is_no_role_check = True  # type: ignore[attr-defined]
    return func


def get_auth_context() -> AuthContext | None:
    """Get the current authentication context from flask.g.

    Returns:
        AuthContext if user is authenticated, None otherwise
    """
    return getattr(g, "auth_context", None)


def require_auth_context() -> AuthContext:
    """Get the caller of a ``@public`` endpoint that needs one all the same.

    Raises:
        AuthenticationException: No one is signed in
        SignInUnavailableException: Whether anyone is can't be said yet
    """
    auth_context = get_auth_context()
    if auth_context is None:
        refusal: AuthenticationException | SignInUnavailableException = g.auth_refusal
        raise refusal
    return auth_context


def extract_token_from_request(*, include_header: bool = True) -> str | None:
    """Extract JWT token from request cookie or Authorization header.

    Checks cookie first, then Authorization header with Bearer prefix.

    Args:
        include_header: Whether to fall back to the Authorization header

    Returns:
        JWT token string or None if not found
    """
    # Check cookie first (takes precedence)
    token = request.cookies.get(ACCESS_TOKEN_COOKIE)
    if token:
        logger.debug("Token extracted from cookie")
        return token

    if not include_header:
        return None

    # Check Authorization header
    auth_header = request.headers.get("Authorization")
    if auth_header:
        parts = auth_header.split()
        if len(parts) == 2 and parts[0].lower() == "bearer":
            logger.debug("Token extracted from Authorization header")
            return parts[1]

    return None


def check_authorization(auth_context: AuthContext) -> None:
    """Check that the caller has the role that lets somebody in, which every
    endpoint asks for, whatever its method.

    Its 403 lets the frontend tell "logged in but no access" from "not logged
    in" (401).

    Raises:
        AuthorizationException: The caller doesn't have it
    """
    if not auth_context.let_in:
        logger.debug("Not let in: user_roles=%s", auth_context.roles)
        raise AuthorizationException("No recognized role -- access denied")


def authenticate_request(
    auth_service: AuthService,
    view_func: Callable[..., Any] | None,
    *,
    throw_on_error: bool,
) -> None:
    """Authenticate the current request and store auth context in flask.g.

    The single entry point for the API's authentication, called by the
    before_request hook for every request to `api_bp`. The caller is whoever
    ``AuthService.caller_of`` says. A sign-in that has run out is refused as any
    other that isn't good: only Core renews one, and the page asks it to.

    Two modes:

    - Throwing (``throw_on_error=True``, for endpoints without ``@public``): it
      raises whatever keeps the caller from being known.
    - Tolerant (``throw_on_error=False``, for ``@public`` endpoints): it leaves
      that in ``g.auth_refusal``, for ``require_auth_context()``, and returns
      without setting ``g.auth_context``. The access token is read from the
      cookie only, never from the Authorization header, unless the endpoint is
      ``@reads_bearer``.

    In both modes an authorization failure raises AuthorizationException.

    Args:
        auth_service: AuthService instance for the check of a token
        view_func: The view function being called (checked for decorator attributes)
        throw_on_error: False for tolerant mode

    Raises:
        AuthenticationException: If token is missing, invalid, or expired
            (throwing mode only)
        SignInUnavailableException: If no token can be checked yet (throwing
            mode only)
        AuthorizationException: If user lacks required permissions
    """
    reads_header = throw_on_error or getattr(view_func, "reads_bearer", False)
    access_token = extract_token_from_request(include_header=reads_header)

    try:
        auth_context = auth_service.caller_of(access_token)
    except (AuthenticationException, SignInUnavailableException) as e:
        if throw_on_error:
            raise
        logger.debug("No caller on public endpoint: %s", e)
        g.auth_refusal = e
        return

    g.auth_context = auth_context
    if auth_context is LOCAL_ADMIN:
        logger.debug("Sign-in is off - local admin")
        return

    if not getattr(view_func, "is_no_role_check", False):
        check_authorization(auth_context)
    logger.info(
        "Request authenticated: subject=%s roles=%s",
        auth_context.subject,
        auth_context.roles,
    )
