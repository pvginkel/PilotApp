"""A hold on a read of the app's, for a Playwright spec that sees the page
between the read's request and its answer: while held, each read waits
before it reads, until the hold ends. Only a testing endpoint holds one
(app/api/testing_permalink_reads.py); outside the tests none is ever held.
"""

import threading


class ReadHold:
    """A hold, not held as the app starts."""

    def __init__(self) -> None:
        self._unheld = threading.Event()
        self._unheld.set()

    @property
    def held(self) -> bool:
        return not self._unheld.is_set()

    def hold(self, held: bool) -> None:
        """Held, the reads from then on wait; not held, every read waiting
        goes on."""
        if held:
            self._unheld.clear()
        else:
            self._unheld.set()

    def wait(self) -> None:
        """Returns once the hold is not held."""
        self._unheld.wait()
