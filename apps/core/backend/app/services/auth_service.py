"""Who a call is from, by the token that it brings. The check is that of Core's client
package, which every app checks a sign-in by."""

from pilot_core_client.kept import KeptCheck
from pilot_core_client.sign_in import SignInCheckSchema
from pilot_core_client.tokens import (
    Caller,
    CannotCheckYetError,
    TokenExpiredError,
    TokenInvalidError,
)

from app.config import Settings
from app.exceptions import AuthenticationException, SignInUnavailableException
from app.services.oidc_client_service import OidcClientService
from app.utils.lifecycle_coordinator import (
    LifecycleCoordinatorProtocol,
    LifecycleEvent,
)

# How long Keycloak's keys are kept before they are read again. The apps ask Core for
# them, some only when they meet a new one, so Core has to have that by then.
_READ_EVERY_SECONDS = 60.0

LOCAL_ADMIN = Caller(
    subject="local-user",
    name="Local Admin",
    email="admin@local",
    roles=frozenset({"admin"}),
    let_in=True,
    app=None,
)
"""Whom every request is from while sign-in is off."""


class AuthService:
    """Checks a token by what Keycloak says of its sign-ins, which is read on a thread
    of its own from `startup()` on. Core starts without Keycloak, and goes on with what
    it read last while Keycloak is away."""

    def __init__(
        self,
        config: Settings,
        oidc_client_service: OidcClientService,
        lifecycle_coordinator: LifecycleCoordinatorProtocol,
    ) -> None:
        self._enabled = config.oidc_enabled
        self._check = KeptCheck(
            oidc_client_service.read_sign_in_check, every=_READ_EVERY_SECONDS
        )
        lifecycle_coordinator.register_lifecycle_notification(self._on_lifecycle_event)

    def startup(self) -> None:
        if self._enabled:
            self._check.start()

    def read_at_first(self) -> None:
        """Reads what a sign-in is checked with, where nothing was read yet, without
        the wait for the thread's next try."""
        if self._check.given is None:
            self._check.read()

    @property
    def given(self) -> SignInCheckSchema:
        """What a sign-in is checked with.

        Raises:
            SignInUnavailableException: There is nothing to give: Keycloak hasn't
                answered since Core started, or sign-in is off.
        """
        if self._check.given is None:
            raise SignInUnavailableException(
                "say what a sign-in is checked with",
                "there is nothing to check it with",
            )
        return self._check.given

    def check(self, token: str) -> Caller:
        """Who the token is of, without a role too.

        Raises:
            AuthenticationException: The token has run out or is no good
            SignInUnavailableException: Nothing can be said of any token yet
        """
        try:
            return self._check.check(token)
        except (TokenExpiredError, TokenInvalidError) as e:
            raise AuthenticationException(str(e)) from e
        except CannotCheckYetError as e:
            raise SignInUnavailableException(
                "check the sign-in", "Keycloak hasn't answered since Core started"
            ) from e

    def check_new(self, token: str, operation: str) -> Caller:
        """Who a token is of that Keycloak gave just now, before it goes to anyone. By
        it Core reads Keycloak's keys again where the token names a new one, so that it
        has that key by the time an app meets the token and asks for it.

        Args:
            operation: What the token was asked for

        Raises:
            SignInUnavailableException: It is no good, or can't be checked
        """
        try:
            return self.check(token)
        except AuthenticationException as e:
            raise SignInUnavailableException(
                operation, f"Keycloak gave a token that is no good: {e}"
            ) from e

    def _on_lifecycle_event(self, event: LifecycleEvent) -> None:
        if event == LifecycleEvent.SHUTDOWN:
            self._check.stop()
