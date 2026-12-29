"""Authentication endpoints for OIDC BFF pattern."""

import logging
from typing import Any
from urllib.parse import urlencode

from dependency_injector.wiring import Provide, inject
from flask import (
    Blueprint,
    Response,
    after_this_request,
    make_response,
    redirect,
    request,
)
from pilot_core_client.sign_in import SignInCheckSchema
from spectree import Response as SpectreeResponse

from app.config import Settings
from app.exceptions import AuthenticationException, ValidationException
from app.schemas.auth_schema import RenewalSchema, UserInfoResponseSchema
from app.schemas.common import ApiErrorResponseSchema
from app.services.auth_service import AuthService
from app.services.container import ServiceContainer
from app.services.oidc_client_service import OidcClientService
from app.services.renewal_service import RenewalService
from app.services.testing_service import TestingService
from app.utils.auth import (
    ID_TOKEN_COOKIE,
    authenticate_person,
    clear_auth_cookies,
    deserialize_auth_state,
    get_request_origin,
    get_token_expiry_seconds,
    public,
    renew_in,
    serialize_auth_state,
    set_renewed_cookies,
    set_sign_in_cookies,
    validate_redirect_url,
)
from app.utils.flask_error_handlers import build_error_response
from app.utils.spectree_config import api

logger = logging.getLogger(__name__)

# The screen's: who is signed in, the way out to Keycloak, the renewal and the sign-out.
auth_bp = Blueprint("auth", __name__, url_prefix="/auth")
# Keycloak's way back, which comes with no credential.
public_auth_bp = Blueprint("auth", __name__, url_prefix="/auth")
# What another app checks a sign-in with.
sign_in_bp = Blueprint("sign_in", __name__, url_prefix="/sign-in")


@sign_in_bp.route("", methods=["GET"])
@api.validate(
    resp=SpectreeResponse(HTTP_200=SignInCheckSchema, HTTP_503=ApiErrorResponseSchema)
)
@inject
def get_sign_in_check(
    auth_service: AuthService = Provide[ServiceContainer.auth_service],
) -> Any:
    """Return what a sign-in is checked with: all that a valid token says, and the keys
    that it may be signed with.

    An app reads it at its start, keeps it, and reads it again now and then. By it the
    app checks the token of a person or of a service by itself. It is no secret.

    Returns:
        200: All of it
        503: None of it yet, since Core has no keys: ask again. Until then an app lets
            nobody in
    """
    return auth_service.given.model_dump(exclude_none=True)


@auth_bp.route("/self", methods=["GET"])
@public
@api.validate(
    resp=SpectreeResponse(
        HTTP_200=UserInfoResponseSchema,
        HTTP_401=ApiErrorResponseSchema,
        HTTP_403=ApiErrorResponseSchema,
        HTTP_503=ApiErrorResponseSchema,
    )
)
@inject
def get_current_user(
    auth_service: AuthService = Provide[ServiceContainer.auth_service],
    testing_service: TestingService = Provide[ServiceContainer.testing_service],
    config: Settings = Provide[ServiceContainer.config],
) -> Any:
    """Get current authenticated user information.

    This endpoint is @public so that a test's error comes before the check of the
    caller, which it makes itself, as the gate does for every other of the screen's.

    Returns:
        200: User information, and when the page is to renew the sign-in
        401: No valid token provided or token invalid
        403: User authenticated but without the role that lets them in
        503: No token can be checked yet
    """
    # In testing mode, a forced error comes first (single-shot)
    if config.is_testing:
        forced_error = testing_service.consume_forced_auth_error()
        if forced_error:
            return build_error_response(
                f"Simulated error for testing (status {forced_error})",
                {"message": "Simulated error for testing"},
                status_code=forced_error,
            )

    person = authenticate_person(auth_service, config)

    user_info = UserInfoResponseSchema(
        subject=person.subject,
        email=person.email,
        name=person.name,
        roles=sorted(person.roles),
        renew_in=_renew_in_by_cookie(config),
    )

    logger.info("Returned user info for subject=%s", person.subject)

    return user_info.model_dump()


def _renew_in_by_cookie(config: Settings) -> int | None:
    if not config.oidc_enabled:
        return None
    # The token was checked by now, so it says when it ends.
    expires_in = get_token_expiry_seconds(request.cookies[config.oidc_cookie_name])
    return renew_in(expires_in or 0)


@auth_bp.route("/renew", methods=["POST"])
@public
@api.validate(
    resp=SpectreeResponse(
        HTTP_200=RenewalSchema,
        HTTP_401=ApiErrorResponseSchema,
        HTTP_503=ApiErrorResponseSchema,
    )
)
@inject
def renew(
    renewal_service: RenewalService = Provide[ServiceContainer.renewal_service],
    config: Settings = Provide[ServiceContainer.config],
) -> Any:
    """Renew the sign-in of the refresh cookie, which alone is asked for.

    Pages that ask for the same sign-in at the same moment, or a few seconds apart, get
    the same answer.

    Returns:
        200: Renewed, with the new cookies, and when to renew it next
        401: There is no sign-in to renew, or Keycloak says that it is over, which
            clears its cookies
        503: Nobody can say so at this moment. The cookies stay as they are: ask again
    """
    if not config.oidc_enabled:
        return RenewalSchema(renew_in=None).model_dump()

    refresh_token = request.cookies.get(config.oidc_refresh_cookie_name)
    if not refresh_token:
        raise AuthenticationException("There is no sign-in to renew")

    try:
        tokens = renewal_service.renew(refresh_token)
    except AuthenticationException:

        @after_this_request
        def clear(response: Response) -> Response:
            clear_auth_cookies(response, config)
            return response

        raise

    response = make_response(
        RenewalSchema(renew_in=renew_in(tokens.expires_in)).model_dump()
    )
    set_renewed_cookies(response, tokens, config)
    return response


@auth_bp.route("/login", methods=["GET"])
@public
@inject
def login(
    oidc_client_service: OidcClientService = Provide[
        ServiceContainer.oidc_client_service
    ],
    config: Settings = Provide[ServiceContainer.config],
) -> Any:
    """Initiate OIDC login flow with PKCE.

    Generates authorization URL and redirects to OIDC provider.
    PKCE state is encrypted into the OAuth state parameter. The
    ``redirect_uri`` is the callback on the origin the request came in on,
    so the app signs in on every hostname it is served on (each one
    registered at the IdP).

    Query Parameters:
        redirect: Path to redirect to after successful login (required)

    Returns:
        302: Redirect to OIDC provider authorization endpoint
        400: Missing or invalid redirect parameter
        503: The provider hasn't answered since Core started
    """
    # Check if OIDC is enabled
    if not config.oidc_enabled:
        raise ValidationException("Authentication is not enabled")

    # Get and validate redirect parameter
    redirect_url = request.args.get("redirect")
    if not redirect_url:
        raise ValidationException("Missing required 'redirect' parameter")

    # Only a path on this origin, to prevent open redirects
    validate_redirect_url(redirect_url)

    origin = get_request_origin()

    # Generate authorization URL with PKCE.
    # The auth state (containing the PKCE code_verifier, redirect URL
    # and origin) is encrypted and carried as the OAuth ``state`` parameter
    # instead of being stored in a cookie.  This avoids third-party cookie
    # blocking when the app runs inside a cross-origin iframe (e.g. Home
    # Assistant).
    auth_state = oidc_client_service.create_auth_state(redirect_url, origin)
    encrypted_state = serialize_auth_state(auth_state, config.secret_key)
    authorization_url = oidc_client_service.build_authorization_url(
        auth_state, encrypted_state
    )

    logger.info("Login initiated: origin=%s, redirecting to OIDC provider", origin)

    return redirect(authorization_url)


@public_auth_bp.route("/callback", methods=["GET"])
@inject
def callback(
    oidc_client_service: OidcClientService = Provide[
        ServiceContainer.oidc_client_service
    ],
    auth_service: AuthService = Provide[ServiceContainer.auth_service],
    config: Settings = Provide[ServiceContainer.config],
) -> Any:
    """Handle OIDC callback after user authorization.

    Exchanges authorization code for tokens and leaves them in the browser as cookies.

    Query Parameters:
        code: Authorization code from OIDC provider
        state: The encrypted state of the login

    Returns:
        302: Redirect to original redirect URL with the sign-in's cookies set
        400: Invalid or missing callback parameters
        401: The provider refuses the code
        503: The provider gives no answer
    """
    # Check if OIDC is enabled
    if not config.oidc_enabled:
        raise ValidationException("Authentication is not enabled")

    # Get callback parameters
    code = request.args.get("code")
    state = request.args.get("state")

    if not code:
        raise ValidationException("Missing 'code' parameter in callback")
    if not state:
        raise ValidationException("Missing 'state' parameter in callback")

    # The ``state`` parameter carries the encrypted auth state (code_verifier,
    # redirect URL, origin).  Decrypt and verify it.  This replaces the
    # former cookie-based approach which failed inside cross-origin iframes.
    auth_state = deserialize_auth_state(state, config.secret_key)

    # Exchange authorization code for tokens
    tokens = oidc_client_service.exchange_code_for_tokens(code, auth_state)

    # Validate access token
    person = auth_service.check(tokens.access_token)

    logger.info(
        "OIDC callback completed: subject=%s redirecting to %s",
        person.subject,
        auth_state.redirect_url,
    )

    # Create response with redirect to original URL
    response = make_response(redirect(auth_state.redirect_url))
    set_sign_in_cookies(response, tokens, config)
    return response


@auth_bp.route("/logout", methods=["GET"])
@public
@inject
def logout(
    oidc_client_service: OidcClientService = Provide[
        ServiceContainer.oidc_client_service
    ],
    config: Settings = Provide[ServiceContainer.config],
) -> Any:
    """Log out current user.

    Clears the sign-in's cookies and redirects to OIDC provider's logout endpoint
    to terminate the session at the IdP level.

    Query Parameters:
        redirect: Path to redirect to after logout (default: /)

    Returns:
        302: Redirect to OIDC logout endpoint, or to the path itself where the provider
            has none, hasn't answered since Core started or sign-in is off
        400: Invalid redirect parameter
    """
    # Get redirect parameter (default to /)
    redirect_url = request.args.get("redirect", "/")

    # Only a path on this origin, to prevent open redirects
    validate_redirect_url(redirect_url)

    leads_to = redirect_url
    end_session_endpoint = oidc_client_service.end_session_endpoint
    if end_session_endpoint is not None:
        logout_params = {
            "client_id": config.oidc_client_id or "",
            # It must be absolute: the path on the origin the request came in on
            "post_logout_redirect_uri": f"{get_request_origin()}{redirect_url}",
        }
        # Include ID token hint to skip confirmation prompt
        id_token = request.cookies.get(ID_TOKEN_COOKIE)
        if id_token:
            logout_params["id_token_hint"] = id_token
        leads_to = f"{end_session_endpoint}?{urlencode(logout_params)}"

    logger.info("User logged out: at the OIDC provider=%s", bool(end_session_endpoint))

    response = make_response(redirect(leads_to))
    clear_auth_cookies(response, config)
    return response
