"""Authentication utilities for OIDC integration."""

import logging
import time
from collections.abc import Callable
from typing import Any

import jwt
from cryptography.fernet import Fernet, InvalidToken
from flask import g, request

from app.config import Settings
from app.exceptions import (
    AuthenticationException,
    AuthorizationException,
    SignInUnavailableException,
    ValidationException,
)
from app.services.auth_service import EDITOR, LOCAL_ADMIN, AuthContext, AuthService
from app.services.oidc_client_service import AuthState
from app.services.testing_service import TestingService

logger = logging.getLogger(__name__)

# The cookie that a sign-in leaves its access token in.
ACCESS_TOKEN_COOKIE = "access_token"

# Prefix of every test session token (TestingService.create_session).
TEST_SESSION_PREFIX = "test-session-"


def get_token_expiry_seconds(token: str) -> int | None:
    """Extract remaining lifetime from a JWT token's exp claim.

    Decodes the token without signature verification (we just need the exp claim).

    Args:
        token: JWT token string

    Returns:
        Seconds until expiration, or None if token is not a JWT or has no exp claim
    """
    try:
        # Decode without verification - we only need the payload
        payload = jwt.decode(token, options={"verify_signature": False})
        exp = payload.get("exp")
        if exp is None:
            return None

        # time.time() is correct here: exp is an absolute Unix timestamp
        remaining = int(exp - time.time())
        return max(remaining, 0)  # Don't return negative

    except jwt.DecodeError:
        # Not a valid JWT (opaque token) - return None
        return None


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
    role gets 403. The auth-flow endpoints add ``@no_role_check``.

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

    This is meant for the auth-flow endpoints (``/api/projects/ui/auth/login``,
    ``/api/projects/public/auth/callback`` and ``/api/projects/ui/auth/logout``), which
    must stay reachable for a signed-in caller without the role, so that they can
    still log out, and for the event stream, which makes the check itself. On any
    other endpoint it silently removes the role gate.

    Usage:
        @auth_bp.route("/logout")
        @public
        @no_role_check
        def logout():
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


def resolve_auth_identity(
    token: str | None,
    auth_service: AuthService,
    config: Settings,
    testing_service: TestingService,
) -> AuthContext:
    """Resolve the caller's identity from a token.

    The one identity-resolution path: a test session, in testing mode only,
    for a token with the ``test-session-`` prefix that names a live session,
    and else whoever ``AuthService.caller_of`` says.

    This resolves identity only: it checks no role and touches neither the
    request nor ``flask.g``.

    Args:
        token: The access token from the request, or None
        auth_service: AuthService for the check of a token
        config: Application settings
        testing_service: TestingService for test sessions (testing mode only)

    Raises:
        AuthenticationException: There is no token, or it isn't good
        SignInUnavailableException: Nothing can be said of anyone yet
    """
    if (
        config.is_testing
        and token is not None
        and token.startswith(TEST_SESSION_PREFIX)
    ):
        test_session = testing_service.get_session(token)
        if test_session:
            return AuthContext(
                subject=test_session.subject,
                email=test_session.email,
                name=test_session.name,
                roles=set(test_session.roles),
                let_in=EDITOR in test_session.roles,
            )
        # A cleared or unknown test session falls through

    return auth_service.caller_of(token)


def authenticate_request(
    auth_service: AuthService,
    config: Settings,
    view_func: Callable[..., Any] | None,
    testing_service: TestingService,
    *,
    throw_on_error: bool,
) -> None:
    """Authenticate the current request and store auth context in flask.g.

    The single entry point for the API's authentication, called by the
    before_request hook for every request to `api_bp`. It resolves the caller
    with ``resolve_auth_identity``. A sign-in that has run out is refused as any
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
        config: Application settings
        view_func: The view function being called (checked for decorator attributes)
        testing_service: TestingService for test sessions (testing mode only)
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
        auth_context = resolve_auth_identity(
            access_token, auth_service, config, testing_service
        )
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


def _derive_fernet_key(secret_key: str) -> bytes:
    """Derive a Fernet-compatible key from the application secret key.

    Args:
        secret_key: Application secret key (arbitrary string)

    Returns:
        32-byte base64-encoded key suitable for Fernet
    """
    import base64
    import hashlib

    # SHA-256 produces 32 bytes, which is what Fernet expects (after base64 encoding)
    raw = hashlib.sha256(secret_key.encode()).digest()
    return base64.urlsafe_b64encode(raw)


def serialize_auth_state(auth_state: AuthState, secret_key: str) -> str:
    """Serialize and encrypt AuthState for use as the OAuth state parameter.

    Uses Fernet symmetric encryption so that the code_verifier (PKCE secret)
    is not readable in the URL.  The encrypted token embeds a timestamp that
    ``deserialize_auth_state`` checks against *max_age*.

    Args:
        auth_state: AuthState to serialize
        secret_key: Secret key for encryption

    Returns:
        URL-safe encrypted auth state string
    """
    import json

    fernet = Fernet(_derive_fernet_key(secret_key))
    data = json.dumps(
        {
            "code_verifier": auth_state.code_verifier,
            "redirect_url": auth_state.redirect_url,
            "nonce": auth_state.nonce,
            "origin": auth_state.origin,
        }
    ).encode()
    return fernet.encrypt(data).decode("ascii")


def deserialize_auth_state(
    encrypted_data: str, secret_key: str, max_age: int = 600
) -> AuthState:
    """Decrypt and deserialize AuthState from the OAuth state parameter.

    Args:
        encrypted_data: Encrypted auth state (from the ``state`` query parameter)
        secret_key: Secret key for decryption
        max_age: Maximum age in seconds (default 10 minutes)

    Returns:
        AuthState instance

    Raises:
        ValidationException: If decryption fails, data expired, or payload is malformed
    """
    import json

    fernet = Fernet(_derive_fernet_key(secret_key))
    try:
        plaintext = fernet.decrypt(encrypted_data.encode("ascii"), ttl=max_age)
        data = json.loads(plaintext)
        return AuthState(
            code_verifier=data["code_verifier"],
            redirect_url=data["redirect_url"],
            nonce=data["nonce"],
            origin=data.get("origin"),
        )
    except InvalidToken as e:
        # Fernet raises InvalidToken for bad key, bad data, OR expired TTL
        raise ValidationException("Invalid or expired authentication state") from e
    except (KeyError, TypeError, json.JSONDecodeError) as e:
        raise ValidationException("Malformed authentication state") from e


def get_cookie_kwargs(config: Settings) -> dict[str, Any]:
    """Return the common keyword arguments for ``response.set_cookie()``.

    Centralises httponly / secure / samesite / partitioned so that every
    call-site stays consistent.
    """
    return {
        "httponly": True,
        "secure": config.oidc_cookie_secure,
        "samesite": config.oidc_cookie_samesite,
        "partitioned": config.oidc_cookie_partitioned,
    }


def get_request_origin() -> str:
    """Return the origin (scheme://host) the current request came in on.

    ``create_app`` wraps the app in ProxyFix, which trusts one proxy hop's
    X-Forwarded-Proto and X-Forwarded-Host, so this is the browser-facing
    origin when the hop in front passes them on: the frontend's nginx in
    production (an edge's values pass through it), Vite's proxy in
    development and the Playwright run. The OIDC ``redirect_uri`` and
    ``post_logout_redirect_uri`` are built from it.
    """
    return f"{request.scheme}://{request.host}"


def validate_redirect_url(redirect_url: str) -> None:
    """Accept only a path on the app's own origin, to prevent open redirects.

    The redirect parameter must be an absolute path, such as
    ``/items?filter=1``; the origin always comes from the request. Rejected:
    a scheme or host (``https://evil.com``, ``//evil.com``); backslashes and
    control characters, because browsers read a backslash as a slash and
    drop tabs and newlines, so both can turn a path into ``//evil.com``; and
    paths without a leading slash, which would resolve against
    ``/api/projects/ui/auth/``.

    Args:
        redirect_url: URL to validate

    Raises:
        ValidationException: If the redirect URL is not a path on this origin
    """
    if (
        not redirect_url.startswith("/")
        or redirect_url.startswith("//")
        or "\\" in redirect_url
        or any(ord(char) < 0x20 or ord(char) == 0x7F for char in redirect_url)
    ):
        raise ValidationException("Invalid redirect URL - must be a path on this site")
