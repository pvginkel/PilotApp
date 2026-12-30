"""The session outside Pilot that a call about its conversations comes from."""

from collections.abc import Callable
from functools import partial

from flask import request

from app.api.caller import caller
from app.models import User
from app.services.auth_service import AuthContext
from app.services.caller_environment_service import (
    CALLER_ENVIRONMENT_HEADER,
    CALLER_SESSION_HEADER,
)
from app.services.conversation_call_service import CallingSession


def calling_session(who: Callable[[AuthContext, str], User]) -> CallingSession:
    """The session as the request says it, by its two headers, each none where
    it is absent or empty; and the User behind the request's caller, whom `who`
    finds or refuses."""
    return CallingSession(
        service_user=partial(who, caller()),
        environment_id=request.headers.get(CALLER_ENVIRONMENT_HEADER) or None,
        name=request.headers.get(CALLER_SESSION_HEADER) or None,
    )
