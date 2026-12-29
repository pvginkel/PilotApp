"""Who calls an endpoint behind the gate (`app/api/oidc_hooks.py`)."""

from pilot_core_client.tokens import Caller

from app.exceptions import AuthenticationException
from app.utils.auth import get_auth_context


def caller() -> Caller:
    """The caller, as the gate checked them.

    Raises:
        AuthenticationException: Nobody checked who calls
    """
    checked = get_auth_context()
    if checked is None:
        raise AuthenticationException("No valid token provided")
    return checked
