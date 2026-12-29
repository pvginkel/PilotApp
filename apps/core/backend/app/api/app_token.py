"""The call for a token: an app, or a program, signs in as itself."""

import logging
import warnings
from typing import Any

from dependency_injector.wiring import Provide, inject
from flask import Blueprint, request
from pilot_core_client.app_token import (
    AppTokenRequestSchema,
    AppTokenSchema,
    TokenRefusalSchema,
)
from spectree import Response as SpectreeResponse

from app.config import Settings
from app.exceptions import TokenRefusedException, ValidationException
from app.schemas.common import ApiErrorResponseSchema
from app.services.auth_service import AuthService
from app.services.container import ServiceContainer
from app.services.oidc_client_service import OidcClientService
from app.utils.auth import public
from app.utils.spectree_config import api

logger = logging.getLogger(__name__)

app_token_bp = Blueprint("app_token", __name__, url_prefix="/token")

# The call is described and not validated: Spectree logs a form that it refuses, with the
# secret in it, and refuses it in words that are not Keycloak's. It warns that such an
# endpoint gets no argument by its annotation, which this one has none of.
with warnings.catch_warnings():
    warnings.simplefilter("ignore", UserWarning)
    _described = api.validate(
        form=AppTokenRequestSchema,
        resp=SpectreeResponse(
            HTTP_200=AppTokenSchema,
            HTTP_400=TokenRefusalSchema,
            HTTP_401=TokenRefusalSchema,
            HTTP_503=ApiErrorResponseSchema,
        ),
        skip_validation=True,
    )


@app_token_bp.route("", methods=["POST"])
@public
@_described
@inject
def get_app_token(
    oidc_client_service: OidcClientService = Provide[
        ServiceContainer.oidc_client_service
    ],
    auth_service: AuthService = Provide[ServiceContainer.auth_service],
    config: Settings = Provide[ServiceContainer.config],
) -> Any:
    """Give an app a token of its own, for its name and its secret.

    Another app that is called with the token checks it as it checks a person's, and
    reads in it which app is calling. The form, as application/x-www-form-urlencoded,
    and the answers are those of Keycloak's own token endpoint for the grant
    client_credentials. This endpoint is @public because the name and the secret are
    what the caller is checked by.

    Returns:
        200: The token
        400: Refused for another reason than the name and the secret, such as another
            grant_type
        401: There is no such name, or the secret isn't its own
        503: There is none to be had at this moment: ask again
    """
    if not config.oidc_enabled:
        raise ValidationException("Authentication is not enabled")

    client_id = request.form.get("client_id", "")
    client_secret = request.form.get("client_secret", "")
    if not client_id or not client_secret:
        raise TokenRefusedException(
            client_id,
            TokenRefusalSchema(
                error="invalid_client",
                error_description="The form has no client_id or no client_secret",
            ),
            401,
        )
    if request.form.get("grant_type") != "client_credentials":
        raise TokenRefusedException(
            client_id,
            TokenRefusalSchema(
                error="unsupported_grant_type",
                error_description="The grant_type is not client_credentials",
            ),
            400,
        )

    token = oidc_client_service.app_token(client_id, client_secret)
    caller = auth_service.check_new(token.access_token, "give an app its token")
    logger.info("Token given: app=%s subject=%s", caller.app, caller.subject)
    return token.model_dump(), 200, {"Cache-Control": "no-store"}
