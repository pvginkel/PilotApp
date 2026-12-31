"""Testing service for test utilities like forced errors."""

import logging
import threading

logger = logging.getLogger(__name__)


class TestingService:
    """What a test has the app do that no caller can: an error of the sign-in's own read,
    and an outage of the pages' streams. Who is signed in is the fake Keycloak's
    (`fake_keycloak.py`)."""

    def __init__(self) -> None:
        # Forced error status for /api/core/ui/auth/self (single-shot)
        self._forced_auth_error: int | None = None

        self._streams_out = False
        self._streams_silent = False
        # Of the two above.
        self._streams_changed = threading.Condition()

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

    def start_streams_outage(self, *, silent: bool) -> None:
        """Have no page get a stream until `end_streams_outage()`, and with `silent` have
        those that are open say nothing either, not even that they end, as a connection that
        died without a word."""
        with self._streams_changed:
            self._streams_out = True
            self._streams_silent = silent
        logger.info("Started an outage of the streams: silent=%s", silent)

    def end_streams_outage(self) -> None:
        with self._streams_changed:
            self._streams_out = self._streams_silent = False
            self._streams_changed.notify_all()
        logger.info("Ended the outage of the streams")

    def streams_out(self) -> bool:
        with self._streams_changed:
            return self._streams_out

    def wait_while_silent(self) -> None:
        """Hold an open stream back for as long as it is to say nothing."""
        with self._streams_changed:
            self._streams_changed.wait_for(lambda: not self._streams_silent)
