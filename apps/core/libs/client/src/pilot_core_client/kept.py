"""What an app keeps of Core's answers, so that few of its calls wait for one: what it
checks a token with, which goes on while nobody answers who could give it anew, and the
token that it calls another app with."""

import logging
import math
import threading
import time
from collections.abc import Callable
from concurrent.futures import Future

from pilot_core_client.app_token import AppTokenSchema
from pilot_core_client.errors import UnavailableError
from pilot_core_client.sign_in import SignInCheckSchema
from pilot_core_client.tokens import Caller, TokenCheck, UnknownKeyError

logger = logging.getLogger(__name__)

EVERY_SECONDS = 300.0
"""How long what was read is kept before it is read again."""

RETRY_SECONDS = 2.0
"""How long after a read that failed the next one is."""

PAUSE_SECONDS = 10.0
"""The least time from one read for an unknown key to the next, so that whoever sends
made-up tokens has it read no more than this."""

AHEAD_SECONDS = 30.0
"""How long before its end a kept token is used no more, so that it is still good when
the call that it goes out with arrives."""


class KeptCheck:
    """The check of a token by what `read` gives, `Core.sign_in_check` for an app. From
    `start()` on a thread of its own reads it, tries on until it is there, and then
    reads it again now and then. A read that fails leaves what is kept as it is, however
    long that goes on. A check may be made from any thread."""

    def __init__(
        self,
        read: Callable[[], SignInCheckSchema],
        *,
        every: float = EVERY_SECONDS,
        retry: float = RETRY_SECONDS,
        pause: float = PAUSE_SECONDS,
    ) -> None:
        """`read` raises an UnavailableError where nobody answers it."""
        self._read = read
        self._every = every
        self._retry = retry
        self._pause = pause
        self._check = TokenCheck()
        self._given: SignInCheckSchema | None = None
        self._failing = False
        self._stopped = threading.Event()
        # One read after another, so that none writes over what a later one was given.
        self._reading = threading.Lock()
        self._asking = threading.Lock()
        self._asked_at: float | None = None

    @property
    def given(self) -> SignInCheckSchema | None:
        """What a token is checked with now, and None as long as nothing was read."""
        return self._given

    def start(self) -> None:
        threading.Thread(target=self._keep, name="sign-in-check", daemon=True).start()

    def stop(self) -> None:
        """Reads no more by itself. What is kept goes on being checked with."""
        self._stopped.set()

    def read(self) -> bool:
        """Reads it now, and says whether there was an answer."""
        with self._reading:
            try:
                given = self._read()
            except UnavailableError as error:
                if not self._failing:
                    logger.warning(
                        "Cannot read what a sign-in is checked with: %s", error
                    )
                self._failing = True
                return False
            self._check.use(given)
            self._given = given
            if self._failing:
                logger.info("What a sign-in is checked with was read again")
            self._failing = False
            return True

    def check(self, token: str) -> Caller:
        """Who the token is of, as `TokenCheck.check` says it. For one whose key isn't
        known it is read again first, where that wasn't done a short while ago.

        Raises:
            TokenExpiredError: the token has run out.
            TokenInvalidError: it is no good.
            CannotCheckYetError: nothing was read yet.
        """
        try:
            return self._check.check(token)
        except UnknownKeyError:
            self._read_for_a_key()
            return self._check.check(token)

    def _read_for_a_key(self) -> None:
        # Whoever waits here for the read of another finds its key by that one.
        with self._asking:
            now = time.perf_counter()
            if self._asked_at is not None and now - self._asked_at < self._pause:
                return
            self._asked_at = now
            self.read()

    def _keep(self) -> None:
        while not self._stopped.is_set():
            self._stopped.wait(self._every if self.read() else self._retry)


class KeptToken:
    """The token that an app calls another app with, as itself. `ask` gives a new one,
    for an app by `Core.app_token` with the app's name and secret. One is kept until
    shortly before its end, and is asked for when a call needs it: nothing asks by
    itself. It may be called from any thread."""

    def __init__(
        self,
        ask: Callable[[], AppTokenSchema],
        *,
        clock: Callable[[], float] = time.perf_counter,
    ) -> None:
        self._ask = ask
        self._clock = clock
        self._lock = threading.Lock()
        # The one that is kept, or is being asked for, and until when it is.
        self._given: Future[AppTokenSchema] = Future()
        self._over_at = -math.inf

    def token(self) -> str:
        """The token, a new one where none is kept. Those that need one at the same
        moment wait for one asking, and get what it gives or raises. The next call after
        a failure asks again.

        Raises:
            RefusedError: the app's name or secret is no good.
            UnavailableError: there is none to be had at this moment.
        """
        with self._lock:
            asks = self._clock() >= self._over_at
            if asks:
                self._given = Future()
                self._over_at = math.inf
            given = self._given
        if asks:
            self._fill(given)
        return given.result().access_token

    def _fill(self, given: Future[AppTokenSchema]) -> None:
        asked_at = self._clock()
        try:
            token = self._ask()
        except BaseException as error:
            self._keep_until(-math.inf)
            given.set_exception(error)
        else:
            self._keep_until(asked_at + token.expires_in - AHEAD_SECONDS)
            given.set_result(token)

    def _keep_until(self, over_at: float) -> None:
        with self._lock:
            self._over_at = over_at
