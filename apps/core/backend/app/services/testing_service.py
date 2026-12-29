"""Testing service for test utilities like forced errors."""

import logging

logger = logging.getLogger(__name__)


class TestingService:
    """What a test has the app do that no caller can: for now, one error of the sign-in's
    own read. Who is signed in is the fake Keycloak's (`fake_keycloak.py`)."""

    def __init__(self) -> None:
        # Forced error status for /api/core/ui/auth/self (single-shot)
        self._forced_auth_error: int | None = None

    def set_forced_auth_error(self, status_code: int) -> None:
        """Set a forced error for the next /api/core/ui/auth/self request.

        Args:
            status_code: HTTP status code to return
        """
        self._forced_auth_error = status_code
        logger.info("Set forced auth error: status=%d", status_code)

    def consume_forced_auth_error(self) -> int | None:
        """Consume and return the forced auth error (single-shot).

        Returns:
            HTTP status code if set, None otherwise
        """
        error, self._forced_auth_error = self._forced_auth_error, None
        if error:
            logger.info("Consumed forced auth error: status=%d", error)
        return error
