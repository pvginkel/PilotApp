"""Testing authentication endpoints for the suites' support.

They sign a test person in without the way over Keycloak's form, sign them out again,
and have the next read of who is signed in answer an error.
"""

from typing import Any

from dependency_injector.wiring import Provide, inject
from flask import Blueprint, Response, make_response, request

from app.config import Settings
from app.exceptions import InvalidOperationException
from app.schemas.testing_schema import (
    ForceErrorQuerySchema,
    TestSessionCreateSchema,
    TestSessionResponseSchema,
)
from app.services.auth_service import AuthService
from app.services.container import ServiceContainer
from app.services.fake_keycloak import FakeKeycloak, Person
from app.services.oidc_client_service import TokenResponse
from app.services.testing_service import TestingService
from app.utils.auth import (
    ID_TOKEN_COOKIE,
    clear_auth_cookies,
    set_sign_in_cookies,
)

testing_auth_bp = Blueprint("auth", __name__, url_prefix="/auth")


@testing_auth_bp.route("/session", methods=["POST"])
@inject
def create_test_session(
    fake_keycloak: FakeKeycloak = Provide[ServiceContainer.fake_keycloak],
    auth_service: AuthService = Provide[ServiceContainer.auth_service],
    config: Settings = Provide[ServiceContainer.config],
) -> Any:
    """Sign a test person in: the fake Keycloak's tokens, in the cookies that its way
    back would leave.

    Returns:
        201: Signed in, with the sign-in's cookies set
        409: Sign-in is off, so that every caller is the local admin
    """
    asked = TestSessionCreateSchema.model_validate(request.get_json())
    if not config.oidc_enabled:
        raise InvalidOperationException("sign a test person in", "sign-in is off")

    person = Person(asked.subject, asked.name, asked.email, asked.roles)
    tokens = TokenResponse.model_validate(
        fake_keycloak.sign_in(person, asked.expires_in)
    )
    # Core reads the fake's keys over its own port, which it hears only once it has
    # started. Until its next read the first test would be told to come back.
    auth_service.read_at_first()

    response = make_response(
        TestSessionResponseSchema.model_validate(tokens.model_dump()).model_dump(), 201
    )
    set_sign_in_cookies(response, tokens, config)
    return response


@testing_auth_bp.route("/clear", methods=["POST"])
@inject
def clear_test_session(
    fake_keycloak: FakeKeycloak = Provide[ServiceContainer.fake_keycloak],
    config: Settings = Provide[ServiceContainer.config],
) -> Response:
    """End the browser's sign-in for test isolation, and clear its cookies.

    Returns:
        204: Nobody is signed in there any more
    """
    id_token = request.cookies.get(ID_TOKEN_COOKIE)
    if id_token:
        fake_keycloak.sign_out(id_token)
    response = make_response("", 204)
    clear_auth_cookies(response, config)
    return response


@testing_auth_bp.route("/force-error", methods=["POST"])
@inject
def force_auth_error(
    testing_service: TestingService = Provide[ServiceContainer.testing_service],
) -> tuple[str, int]:
    """Configure /api/core/ui/auth/self to return an error on the next request.

    This is a single-shot error - subsequent requests resume normal behavior.

    Query Parameters:
        status: HTTP status code to return (e.g., 500, 503)

    Returns:
        204: Error configured successfully
    """
    query = ForceErrorQuerySchema.model_validate(request.args.to_dict())
    testing_service.set_forced_auth_error(query.status)
    return "", 204
