"""Who a call is from, by the token that it brings. Core says what a sign-in is checked
with and whom it lets in, and the check is that of its client package, which Core
checks by too."""

import logging
from dataclasses import dataclass

from pilot_core_client.core import Core
from pilot_core_client.errors import UnavailableError
from pilot_core_client.kept import KeptCheck
from pilot_core_client.tokens import (
    Caller,
    CannotCheckYetError,
    TokenExpiredError,
    TokenInvalidError,
)
from prometheus_client import Counter, Histogram

from app.exceptions import AuthenticationException, SignInUnavailableException
from app.services.health_service import CheckResult, CheckStatus, HealthService
from app.utils.lifecycle_coordinator import (
    LifecycleCoordinatorProtocol,
    LifecycleEvent,
)

# Auth metrics, the status one of success, expired, invalid and unavailable
AUTH_VALIDATION_TOTAL = Counter(
    "auth_validation_total",
    "Total auth token validations by status",
    ["status"],
)
AUTH_VALIDATION_DURATION_SECONDS = Histogram(
    "auth_validation_duration_seconds",
    "Auth token validation duration in seconds",
)

logger = logging.getLogger(__name__)

EDITOR = "editor"
"""The role that lets somebody in, by the name that the API's description has for it.
Whether a token has it is Core's to say, `AuthContext.let_in`."""


@dataclass
class AuthContext:
    """Who a request is from."""

    subject: str
    email: str | None
    name: str | None
    roles: set[str]
    let_in: bool = False
    """Whether they have the role that lets somebody in, by whoever checked them."""


LOCAL_ADMIN = AuthContext(
    subject="local-user",
    email="admin@local",
    name="Local Admin",
    roles={"admin"},
    let_in=True,
)
"""Whom every request is from while sign-in is off."""


class AuthService:
    """Checks a token by what Core gave for it, which is read on a thread of its own
    from `startup()` on. Pilot starts without Core, goes on trying, and goes on with
    what it read last while Core is away."""

    def __init__(
        self,
        core_url: str | None,
        sign_in_enabled: bool,
        health_service: HealthService,
        lifecycle_coordinator: LifecycleCoordinatorProtocol,
    ) -> None:
        """Without `core_url`, where Core answers, sign-in is off, whatever
        `sign_in_enabled` says."""
        self._core = Core(core_url) if core_url and sign_in_enabled else None
        self._check = (
            None if self._core is None else KeptCheck(self._core.sign_in_check)
        )
        # Not critical: who is signed in stays so while Core is away, and what checks a
        # token of its own needs no Core.
        health_service.register_check("core", self.check_readiness, critical=False)
        lifecycle_coordinator.register_lifecycle_notification(self._on_lifecycle_event)

    @property
    def enabled(self) -> bool:
        """Whether a caller has to be signed in."""
        return self._core is not None

    def startup(self) -> None:
        if self._check is not None:
            self._check.start()

    def check_readiness(self) -> CheckResult:
        """Readiness check: Core says what a sign-in is checked with."""
        if self._core is None:
            return CheckResult(CheckStatus.DISABLED)
        try:
            self._core.sign_in_check()
        except UnavailableError as e:
            return CheckResult(CheckStatus.ERROR, str(e))
        return CheckResult(CheckStatus.OK)

    def caller_of(self, token: str | None) -> AuthContext:
        """Who the token is of, without the role that lets somebody in too, and the
        local admin while sign-in is off.

        Raises:
            AuthenticationException: There is no token, or it has run out or is no good
            SignInUnavailableException: Nothing can be said of anyone yet, since Core
                hasn't answered. Whoever brings no token gets this too: told to sign
                in, a page would leave for the sign-in while it may well have one.
        """
        if self._check is None:
            return LOCAL_ADMIN
        if token is None:
            if self._check.given is None:
                raise _core_never_answered()
            raise AuthenticationException("No valid token provided")
        with AUTH_VALIDATION_DURATION_SECONDS.time():
            caller = self._checked(self._check, token)
        logger.info(
            "Token validated successfully for subject=%s roles=%s",
            caller.subject,
            sorted(caller.roles),
        )
        return AuthContext(
            subject=caller.subject,
            email=caller.email,
            name=caller.name,
            roles=set(caller.roles),
            let_in=caller.let_in,
        )

    def _checked(self, check: KeptCheck, token: str) -> Caller:
        try:
            caller = check.check(token)
        except CannotCheckYetError as e:
            AUTH_VALIDATION_TOTAL.labels(status="unavailable").inc()
            raise _core_never_answered() from e
        except (TokenExpiredError, TokenInvalidError) as e:
            expired = isinstance(e, TokenExpiredError)
            AUTH_VALIDATION_TOTAL.labels(
                status="expired" if expired else "invalid"
            ).inc()
            raise AuthenticationException(str(e)) from e
        AUTH_VALIDATION_TOTAL.labels(status="success").inc()
        return caller

    def _on_lifecycle_event(self, event: LifecycleEvent) -> None:
        if event == LifecycleEvent.SHUTDOWN and self._check is not None:
            self._check.stop()


def _core_never_answered() -> SignInUnavailableException:
    return SignInUnavailableException(
        "check the sign-in", "Core hasn't answered since Pilot started"
    )
