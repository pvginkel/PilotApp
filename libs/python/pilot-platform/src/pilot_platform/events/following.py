"""The following of another app's events: an app opens their stream and acts on each, once
and in their order. The other one can be a part of the same app too, which hands its stream
over in place of an address.

**The app saves the number of an event in one transaction with what it does about it,** so
one is acted on once, also where the app dies halfway. The number's row is locked first,
and so two processes of one app can follow at the same time for a while: the second finds
the event handled, and goes on to the next.

**It starts with the whole.** Where the app has no number yet it asks the other one for
all that there is, which says up to which event it is current, and saves both in one
transaction. It has a call for that, or the stream itself gives everything as it stands,
in events marked as such. A number that is refused as one that was never given out is
forgotten, and the app starts so again: the other one's database was made anew or set
back.

**It tries on until it works,** behind a pause that grows. Each try begins at the number in
the database. What goes wrong is one of two problems, which the app's health service is
told of, each by a name of its own:

- `<name>_connection`: the stream isn't open. It is over once it is, or once the other app
  has given the whole.
- `<name>_event`: the app is stuck. It can't handle an event, and handles none behind it, or
  can't take the whole. `pilot_stuck_event_seconds` says for how long.
"""

import logging
import socket
import threading
import time
from collections.abc import Callable, Iterator, Mapping
from contextlib import AbstractContextManager, contextmanager, suppress
from functools import partial
from typing import Any, NamedTuple, overload

import httpx
from prometheus_client import Gauge
from sqlalchemy import (
    BigInteger,
    Column,
    MetaData,
    Select,
    Table,
    Text,
    delete,
    select,
    update,
)
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from pilot_platform.events.saved import Event
from pilot_platform.events.stream import (
    NEVER_GIVEN_OUT,
    SIGN_OF_LIFE_SECONDS,
    EventStream,
    NeverGivenOutError,
    read,
    read_as_it_stands,
)

logger = logging.getLogger(__name__)

FIRST_PAUSE_SECONDS = 1.0
LONGEST_PAUSE_SECONDS = 30.0
"""How long a follower waits from one try to the next: twice as long each time, from the
first of these to the second."""

LOST_AFTER_SECONDS = 3 * SIGN_OF_LIFE_SECONDS
"""For how long a stream can say nothing before it is taken for lost."""

_CONNECT_SECONDS = 5.0

STUCK_EVENT_SECONDS = Gauge(
    "pilot_stuck_event_seconds",
    "For how long the app has been stuck on the same event of the app that it follows, "
    "or on the whole that it starts with, and 0 while it is not",
    ["follows"],
)


class FollowedApps:
    """The apps that an app follows, each with the number of the last event handled, in a
    table of its database. One that it hasn't started to follow has no row.

    The app makes this once, beside its models, on their `MetaData`. Its migration makes
    the table as it stands here, the same in every app."""

    def __init__(self, metadata: MetaData) -> None:
        self.table = Table(
            "followed_apps",
            metadata,
            Column("name", Text, primary_key=True),
            Column("last_event", BigInteger, nullable=False),
        )


class Whole[T](NamedTuple):
    """All that there is, as the followed app gives it to start with."""

    up_to: int
    """The number of the event up to which it is current."""
    content: T


class _StuckAt(NamedTuple):
    number: int | None
    """The last event handled, behind which the app doesn't get. None is before the
    whole."""
    since: float
    """When it first failed there. time.perf_counter()"""


class _StuckError(Exception):
    """An event can't be handled, or the whole can't be taken."""

    def __init__(self, what: str, number: int | None, cause: Exception) -> None:
        super().__init__(what)
        self.number = number
        """The last event handled, None before the whole."""
        self.cause = cause


class _NotOpenError(Exception):
    """The stream isn't open."""


class Follower[T]:
    """Follows one app. The app that follows makes this once and calls `run()` on a thread
    of its own, and `close()` as it stops.

    With a call for the whole it is given data. Without one it is given events, each with
    its number: those that say how everything stands, to start with, and those that have
    happened since."""

    @overload
    def __init__(
        self,
        name: str,
        stream: str | EventStream,
        *,
        followed_apps: FollowedApps,
        transaction: Callable[[], AbstractContextManager[Session]],
        ask_for_all: Callable[[], Whole[T]],
        take_all: Callable[[Session, Whole[T]], None],
        handle: Mapping[str, Callable[[Session, dict[str, Any]], None]],
        report_problem: Callable[[str, str], None],
        end_problem: Callable[[str], None],
        token: Callable[[], str] | None = None,
        first_pause: float = FIRST_PAUSE_SECONDS,
        longest_pause: float = LONGEST_PAUSE_SECONDS,
        lost_after: float = LOST_AFTER_SECONDS,
    ) -> None: ...

    @overload
    def __init__(
        self: "Follower[list[Event]]",
        name: str,
        stream: str | EventStream,
        *,
        followed_apps: FollowedApps,
        transaction: Callable[[], AbstractContextManager[Session]],
        ask_for_all: None = None,
        take_all: Callable[[Session, Whole[list[Event]]], None],
        handle: Mapping[str, Callable[[Session, Event], None]],
        report_problem: Callable[[str, str], None],
        end_problem: Callable[[str], None],
        token: Callable[[], str] | None = None,
        first_pause: float = FIRST_PAUSE_SECONDS,
        longest_pause: float = LONGEST_PAUSE_SECONDS,
        lost_after: float = LOST_AFTER_SECONDS,
    ) -> None: ...

    def __init__(
        self,
        name: str,
        stream: str | EventStream,
        *,
        followed_apps: FollowedApps,
        transaction: Callable[[], AbstractContextManager[Session]],
        ask_for_all: Callable[[], Whole[Any]] | None = None,
        take_all: Callable[[Session, Whole[Any]], None],
        handle: Mapping[str, Callable[[Session, Any], None]],
        report_problem: Callable[[str, str], None],
        end_problem: Callable[[str], None],
        token: Callable[[], str] | None = None,
        first_pause: float = FIRST_PAUSE_SECONDS,
        longest_pause: float = LONGEST_PAUSE_SECONDS,
        lost_after: float = LOST_AFTER_SECONDS,
    ) -> None:
        """
        Args:
            name: The name of the app that is followed
            stream: The address of its stream, which is asked with the number as `after`,
                and without one for everything as it stands. Or the stream itself, where
                the two are one app
            followed_apps: The table that has the number
            transaction: Gives a session of the app's for the time of a transaction,
                which is over with the block: committed, or rolled back where that raises.
                A `sessionmaker`'s `begin` is one
            ask_for_all: Asks the other app for the whole. It is called outside any
                transaction, and one that raises is a lost connection. None where the
                stream is to give it
            take_all: Makes the whole the app's own, in the session's transaction. From
                the stream its content is the marked events, of whatever kind
            handle: What the app does about an event, by its kind and in the session's
                transaction: with its data where there is an `ask_for_all`, and else with
                the event. One of any other kind is passed over
            report_problem: Takes a problem's name and what is wrong, in words. It is the
                app's health service's, as the next one is. A problem is reported again
                at each try that meets it
            end_problem: Takes the name of a problem that is over, or that there wasn't
            token: What the app signs in with there, asked for at each try. None where
                nobody signs in. A stream that is handed over asks for none
            lost_after: For how long an address can say nothing. One that is handed over
                is read on the follower's own thread, and has no such time
        """
        self._name = name
        self._stream = stream
        self._followed_apps = followed_apps.table
        self._transaction = transaction
        self._ask_for_all = ask_for_all
        self._take_all = take_all
        self._handlers = handle
        self._report_problem = report_problem
        self._end_problem = end_problem
        self._token = token
        self._first_pause = first_pause
        self._longest_pause = longest_pause
        self._timeout = httpx.Timeout(lost_after, connect=_CONNECT_SECONDS)

        self._pause = first_pause
        self._stuck: _StuckAt | None = None
        self._connection_problem = f"{name}_connection"
        self._event_problem = f"{name}_event"
        # What was last said of each problem, so that the log has it once.
        self._said: dict[str, str] = {}

        self._closed = threading.Event()
        self._lock = threading.Lock()
        self._end_the_read: Callable[[], None] | None = None

        STUCK_EVENT_SECONDS.labels(follows=name).set_function(self._stuck_seconds)

    def run(self) -> None:
        """Follow the app until `close()`. Neither what the other app does nor a failure
        of this one's ends it."""
        while not self._closed.is_set():
            try:
                self._follow()
            except Exception as error:
                # `close()` ends a read, which is no problem.
                if not self._closed.is_set():
                    self._report(error)
            self._closed.wait(self._pause)
            self._pause = min(self._pause * 2, self._longest_pause)

    def close(self) -> None:
        """End `run()`, from any thread: at once where it waits, and else behind the event,
        the whole or the call that it is at."""
        self._closed.set()
        with self._lock:
            if self._end_the_read is not None:
                self._end_the_read()

    def _follow(self) -> None:
        """One try: from the number in the database on, for as long as it goes well. It
        returns where the next try is to begin at another number."""
        while (number := self._last_event()) is None and self._ask_for_all is not None:
            whole = self._ask_for_all()
            self._is_over(self._connection_problem)
            self._begin_with(whole)

        try:
            with self._opened(number) as lines:
                if number is None:
                    whole = _the_whole(lines)
                    self._is_over(self._connection_problem)
                    if not self._begin_with(whole):
                        return
                    number = whole.up_to
                    self._stands_at(number)
                self._is_open(number)
                for event in read(lines):
                    if self._closed.is_set():
                        return
                    stands_at = self._handle(event, number)
                    if stands_at is None:
                        return
                    self._stands_at(stands_at)
                    number = stands_at
        except NeverGivenOutError as error:
            self._forget(error.number)
            return
        raise _NotOpenError("it ended")

    def _opened(self, number: int | None) -> AbstractContextManager[Iterator[str]]:
        """The lines of the stream from behind a number on, for as long as the block
        lasts. `close()` ends a read of them that waits."""
        if isinstance(self._stream, EventStream):
            return self._handed_over(self._stream, number)
        return self._over_http(self._stream, number)

    @contextmanager
    def _handed_over(
        self, stream: EventStream, number: int | None
    ) -> Iterator[Iterator[str]]:
        with stream.opened(number) as opened, self._ended_by_close(opened.end):
            yield opened.lines

    @contextmanager
    def _over_http(self, url: str, number: int | None) -> Iterator[Iterator[str]]:
        headers = {}
        if self._token is not None:
            headers["Authorization"] = f"Bearer {self._token()}"
        with httpx.stream(
            "GET",
            url,
            params={} if number is None else {"after": number},
            headers=headers,
            timeout=self._timeout,
        ) as answer:
            if number is not None and _was_never_given_out(answer):
                raise NeverGivenOutError(number, "The answer was a 409")
            if not answer.is_success:
                raise _NotOpenError(f"the answer was a {answer.status_code}")
            network = answer.extensions["network_stream"]
            reads_from = network.get_extra_info("socket")
            with self._ended_by_close(partial(_shut, reads_from)):
                yield answer.iter_lines()

    def _last_event(self) -> int | None:
        with self._transaction() as session:
            number = session.scalar(self._number())
        self._stands_at(number)
        return number

    def _number(self) -> Select[int]:
        table = self._followed_apps.c
        return select(table.last_event).where(table.name == self._name)

    def _begin_with(self, whole: Whole[Any]) -> bool:
        """Take the whole. It says whether it did: not where another process of the app
        has done so meanwhile."""
        try:
            with self._transaction() as session:
                # It waits for another process that is at it.
                began = session.scalar(
                    insert(self._followed_apps)
                    .values(name=self._name, last_event=whole.up_to)
                    .on_conflict_do_nothing()
                    .returning(self._followed_apps.c.name)
                )
                if began is None:
                    return False
                self._take_all(session, whole)
        except Exception as error:
            raise _StuckError(
                f"The whole of {self._name} can't be taken", None, error
            ) from error
        logger.info("Took the whole of %s, up to event %d", self._name, whole.up_to)
        return True

    def _handle(self, event: Event, stood_at: int) -> int | None:
        """Handle an event where no other process of the app has. It says at which number
        the app then stands, and None where another process started anew meanwhile: the
        event is then one of a stream that is no more."""
        try:
            with self._transaction() as session:
                last = session.scalar(self._number().with_for_update())
                if last is None or last < stood_at:
                    return None
                if last >= event.id:
                    return last
                handle = self._handlers.get(event.kind)
                if handle is not None:
                    handle(session, event if self._ask_for_all is None else event.data)
                session.execute(
                    update(self._followed_apps)
                    .where(self._followed_apps.c.name == self._name)
                    .values(last_event=event.id)
                )
        except Exception as error:
            raise _StuckError(
                f"Event {event.id} of {self._name}, {event.kind}, can't be handled",
                stood_at,
                error,
            ) from error
        return event.id

    def _forget(self, number: int) -> None:
        """Have the next try start with the whole. The number goes first, and not with the
        whole: until that can be taken, the other app can come to give the number out,
        and would then refuse it no more."""
        logger.warning(
            "%s never gave out event %d: its database was made anew or set back",
            self._name,
            number,
        )
        table = self._followed_apps
        with self._transaction() as session:
            session.execute(
                delete(table).where(
                    table.c.name == self._name, table.c.last_event == number
                )
            )

    def _is_open(self, number: int) -> None:
        self._is_over(self._connection_problem)
        if self._stuck is None:
            self._pause = self._first_pause
            logger.info("Following %s from event %d on", self._name, number)

    def _stands_at(self, number: int | None) -> None:
        """The app has handled the events up to this number. Where it was stuck at another
        one it is so no more, whichever of its processes got it past that."""
        if self._stuck is not None and self._stuck.number != number:
            self._stuck = None
            self._pause = self._first_pause
            self._is_over(self._event_problem)

    def _stuck_seconds(self) -> float:
        stuck = self._stuck
        return 0.0 if stuck is None else time.perf_counter() - stuck.since

    def _report(self, error: Exception) -> None:
        if isinstance(error, _StuckError):
            if self._stuck is None:
                self._stuck = _StuckAt(error.number, time.perf_counter())
            words = f"{error}: {_in_words(error.cause)}"
            self._is_problem(self._event_problem, words, error.cause)
            return
        words = f"The stream of {self._name} is not open: {_in_words(error)}"
        # Of a connection that is lost the words are enough.
        lost = isinstance(error, (httpx.HTTPError, _NotOpenError))
        self._is_problem(self._connection_problem, words, None if lost else error)

    def _is_problem(self, problem: str, words: str, error: Exception | None) -> None:
        self._report_problem(problem, words)
        if error is not None and self._said.get(problem) != words:
            logger.error(words, exc_info=error)
        self._said[problem] = words

    def _is_over(self, problem: str) -> None:
        self._said.pop(problem, None)
        self._end_problem(problem)

    @contextmanager
    def _ended_by_close(self, end: Callable[[], None]) -> Iterator[None]:
        """While it lasts, `close()` ends a read of the stream that waits, by a call."""
        with self._lock:
            self._end_the_read = end
            if self._closed.is_set():
                end()
        try:
            yield
        finally:
            with self._lock:
                self._end_the_read = None


def _the_whole(lines: Iterator[str]) -> Whole[list[Event]]:
    """Everything as it stands, as the stream gives it to start with."""
    given = read_as_it_stands(lines)
    if given is None:
        raise _NotOpenError("it ended before everything was given")
    return Whole(*given)


def _shut(reads_from: socket.socket) -> None:
    # The other end can be gone, and nothing waits then.
    with suppress(OSError):
        reads_from.shutdown(socket.SHUT_RDWR)


def _was_never_given_out(answer: httpx.Response) -> bool:
    if answer.status_code != httpx.codes.CONFLICT:
        return False
    answer.read()
    return bool(answer.json()["code"] == NEVER_GIVEN_OUT)


def _in_words(error: Exception) -> str:
    return f"{type(error).__name__}: {error}"
