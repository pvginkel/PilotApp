"""The gate of the external API: who may call it, and who a call is then from."""

import logging

from dependency_injector.wiring import Provide, inject
from flask import g, request

from app.exceptions import AuthenticationException, AuthorizationException
from app.services.auth_service import LOCAL_ADMIN, AuthContext, AuthService
from app.services.container import ServiceContainer
from app.utils.auth import check_authorization

logger = logging.getLogger(__name__)


@inject
def admit_a_service(
    auth_service: AuthService = Provide[ServiceContainer.auth_service],
) -> None:
    """Let a call through that brings a service's own token in its Authorization header.
    No cookie is read, so a page of the site calls nothing with its person's sign-in.

    A route has the caller by `caller()`: the app that calls is its `app`, and the User
    that stands behind it is `PeopleService`'s to find. With sign-in off everybody is let
    in, as the local admin, who is no service.

    Raises:
        AuthenticationException: There is no token, or it isn't good
        AuthorizationException: It is a person's, or its service isn't let in
        SignInUnavailableException: No token can be checked yet
    """
    g.auth_context = _calling(auth_service)


def _calling(auth_service: AuthService) -> AuthContext:
    if not auth_service.enabled:
        return LOCAL_ADMIN
    scheme, _, token = request.headers.get("Authorization", "").partition(" ")
    if scheme.lower() != "bearer" or not token:
        raise AuthenticationException("No valid token provided")
    calling = auth_service.caller_of(token.strip())
    check_authorization(calling)
    if calling.app is None:
        raise AuthorizationException("Only another service may call this")
    logger.info(
        "Request authenticated: subject=%s app=%s", calling.subject, calling.app
    )
    return calling
