"""Authentication utilities for OIDC integration: who a request is from, the cookies of
a sign-in, and the state of one on its way."""

import base64
import hashlib
import json
import logging
import time
from collections.abc import Callable
from dataclasses import asdict
from typing import Any

import jwt
from cryptography.fernet import Fernet, InvalidToken
from flask import Response, g, request
from pilot_core_client.tokens import Caller

from app.config import Settings
from app.exceptions import (
    AuthenticationException,
    AuthorizationException,
    SignInUnavailableException,
    ValidationException,
)
from app.services.auth_service import LOCAL_ADMIN, AuthService
from app.services.oidc_client_service import AuthState, TokenResponse

logger = logging.getLogger(__name__)

ID_TOKEN_COOKIE = "id_token"

# How long before a sign-in runs out the page renews it. A page in use looks every
# thirty seconds, so it has two looks for it.
RENEW_AHEAD_SECONDS = 60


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
    """Decorator to have the gate let every call of an endpoint through.

    For an endpoint of the screen's or of another service's that anyone may call, or
    that checks its caller itself. One under ``/api/core/public`` needs no decorator.

    Usage:
        @auth_bp.route("/login")
        @public
        def login():
            ...
    """
    func.is_public = True  # type: ignore[attr-defined]
    return func


def get_auth_context() -> Caller | None:
    """Get who the current request is from, by its gate.

    Returns:
        The caller, None on an endpoint whose callers nobody checks
    """
    return getattr(g, "auth_context", None)


def authenticate_person(auth_service: AuthService, config: Settings) -> Caller:
    """The person whose page sends the request, by the access cookie alone.

    Raises:
        AuthenticationException: There is no cookie, or its token isn't good
        AuthorizationException: The person doesn't have the role that lets them in
        SignInUnavailableException: No token can be checked yet
    """
    if not config.oidc_enabled:
        return LOCAL_ADMIN
    token = request.cookies.get(config.oidc_cookie_name)
    if token is None:
        raise AuthenticationException("No valid token provided")
    return _let_in(auth_service.check(token))


def authenticate_service(auth_service: AuthService, config: Settings) -> Caller:
    """The service that sends the request, by the token in its Authorization header. No
    cookie is read, so a page of the site calls nothing with its person's sign-in.

    Raises:
        AuthenticationException: There is no token, or it isn't good
        AuthorizationException: It is a person's, or its service isn't let in
        SignInUnavailableException: No token can be checked yet
    """
    if not config.oidc_enabled:
        return LOCAL_ADMIN
    scheme, _, token = request.headers.get("Authorization", "").partition(" ")
    if scheme.lower() != "bearer" or not token:
        raise AuthenticationException("No valid token provided")
    caller = _let_in(auth_service.check(token.strip()))
    if caller.app is None:
        raise AuthorizationException("Only another service may call this")
    return caller


def _let_in(caller: Caller) -> Caller:
    if not caller.let_in:
        raise AuthorizationException("No recognized role -- access denied")
    return caller


def set_sign_in_cookies(
    response: Response, tokens: TokenResponse, config: Settings
) -> None:
    """Leave a new sign-in in the browser: what a renewal leaves, and the ID token, by
    which Keycloak ends the sign-in without asking.

    Raises:
        SignInUnavailableException: The refresh token doesn't say when it ends
    """
    set_renewed_cookies(response, tokens, config)
    if tokens.id_token is not None:
        response.set_cookie(
            ID_TOKEN_COOKIE,
            tokens.id_token,
            max_age=tokens.expires_in,
            **get_cookie_kwargs(config),
        )


def set_renewed_cookies(
    response: Response, tokens: TokenResponse, config: Settings
) -> None:
    """Leave the access token in the browser, and the refresh token where Keycloak gave
    one, each for as long as it is good.

    Raises:
        SignInUnavailableException: The refresh token doesn't say when it ends
    """
    cookie_kw = get_cookie_kwargs(config)
    if tokens.refresh_token is not None:
        refresh_max_age = get_token_expiry_seconds(tokens.refresh_token)
        if refresh_max_age is None:
            raise SignInUnavailableException(
                "keep the sign-in", "Keycloak's refresh token doesn't say when it ends"
            )
        response.set_cookie(
            config.oidc_refresh_cookie_name,
            tokens.refresh_token,
            max_age=refresh_max_age,
            **cookie_kw,
        )
    response.set_cookie(
        config.oidc_cookie_name,
        tokens.access_token,
        max_age=tokens.expires_in,
        **cookie_kw,
    )


def clear_auth_cookies(response: Response, config: Settings) -> None:
    """Take a sign-in out of the browser."""
    cookie_kw = get_cookie_kwargs(config)
    for name in (
        config.oidc_cookie_name,
        config.oidc_refresh_cookie_name,
        ID_TOKEN_COOKIE,
    ):
        response.set_cookie(name, "", max_age=0, **cookie_kw)


def renew_in(expires_in: int) -> int:
    """In how many seconds the page is to renew a sign-in that runs out in
    ``expires_in``."""
    return max(expires_in - RENEW_AHEAD_SECONDS, 0)


def _derive_fernet_key(secret_key: str) -> bytes:
    """Derive a Fernet-compatible key from the application secret key.

    Args:
        secret_key: Application secret key (arbitrary string)

    Returns:
        32-byte base64-encoded key suitable for Fernet
    """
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
    fernet = Fernet(_derive_fernet_key(secret_key))
    return fernet.encrypt(json.dumps(asdict(auth_state)).encode()).decode("ascii")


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
        ValidationException: If decryption fails or the data expired
    """
    fernet = Fernet(_derive_fernet_key(secret_key))
    try:
        plaintext = fernet.decrypt(encrypted_data.encode(), ttl=max_age)
    except InvalidToken as e:
        # Fernet raises InvalidToken for bad key, bad data, OR expired TTL
        raise ValidationException("Invalid or expired authentication state") from e
    return AuthState(**json.loads(plaintext))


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
    ``/api/core/ui/auth/``.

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
