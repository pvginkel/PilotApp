"""What a test has the SSE stream do: refuse a connect, or be down."""

import logging

logger = logging.getLogger(__name__)


class TestingService:
    """What the testing endpoints of the SSE stream leave for it.

    It is stored at the class level so it persists across Factory-created
    instances within the same process.
    """

    # Forced refusal status for the next SSE stream connect (single-shot)
    _forced_sse_connect_error: int | None = None

    # The SSE outage: None with none, else whether the open streams are silent
    _sse_outage: bool | None = None

    def set_forced_sse_connect_error(self, status_code: int) -> None:
        """Make the next SSE stream connect refuse the connection.

        Args:
            status_code: HTTP status code to refuse with (401 or 403)
        """
        TestingService._forced_sse_connect_error = status_code
        logger.info("Set forced SSE connect error: status=%d", status_code)

    def consume_forced_sse_connect_error(self) -> int | None:
        """Consume and return the forced SSE connect error (single-shot).

        Returns:
            HTTP status code if set, None otherwise
        """
        error = TestingService._forced_sse_connect_error
        TestingService._forced_sse_connect_error = None
        if error:
            logger.info("Consumed forced SSE connect error: status=%d", error)
        return error

    def start_sse_outage(self, silent: bool) -> None:
        """Fail every SSE stream connect until `end_sse_outage()`.

        Args:
            silent: The streams that are open send nothing either, heartbeat
                included, as a connection that died without saying so
        """
        TestingService._sse_outage = silent
        logger.info("Started SSE outage: silent=%s", silent)

    def end_sse_outage(self) -> None:
        """Let SSE stream connects through again, and open streams speak."""
        TestingService._sse_outage = None
        logger.info("Ended SSE outage")

    def sse_connects_fail(self) -> bool:
        """Whether an SSE outage fails the stream connects."""
        return TestingService._sse_outage is not None

    def sse_streams_silent(self) -> bool:
        """Whether an SSE outage keeps the open streams silent."""
        return TestingService._sse_outage is True
