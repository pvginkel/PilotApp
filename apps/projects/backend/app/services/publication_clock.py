"""The time of one publication's call, from the gate letting it through to
its commit, split by the phases it went through, and the one line logged of
it, so that a slowdown of the collector's publications can be split without
guessing.

A phase runs from its `start` to the next one's; a phase started again adds
to what it took before. The call starts in `body`, its body read and
validated, before the write names it (`names`) and starts its own phases;
`commit` is the request's commit at its teardown, outside the route.
"""

import logging
import time

logger = logging.getLogger(__name__)


class PublicationClock:
    """One publication's call's time, by phase, from its making."""

    def __init__(self) -> None:
        self._began = time.perf_counter()
        self._phase = "body"
        self._since = self._began
        self._took: dict[str, float] = {}
        self._publication: str | None = None

    def names(self, transcript: str, form: str, calls: int) -> None:
        """Name what the call publishes: its Transcript, as a message names
        it, its form and the number of its Calls."""
        self._publication = f"transcript {transcript}, {form}, {calls} calls"

    def start(self, phase: str) -> None:
        """End the phase that runs and start `phase`."""
        now = time.perf_counter()
        self._took[self._phase] = self._took.get(self._phase, 0.0) + now - self._since
        self._phase = phase
        self._since = now

    def committed(self) -> None:
        """Log the call's line once its commit is done: it was answered
        204, and the phase that runs is the commit."""
        self._log("204", committed=True)

    def refused(self, status: int) -> None:
        """Log the line of a call answered `status` without a commit."""
        self._log(str(status), committed=False)

    def _log(self, answer: str, committed: bool) -> None:
        self.start("")
        total = sum(self._took.values())
        figures = ", ".join(
            f"{phase} {seconds * 1000:.0f}" for phase, seconds in self._took.items()
        )
        what = self._publication or "a body not read"
        logger.info(
            "Publication of %s: %s in %.0f ms (%s)%s",
            what,
            answer,
            total * 1000,
            figures,
            "" if committed else ", nothing committed",
        )
