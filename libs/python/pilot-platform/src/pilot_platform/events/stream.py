"""The stream of an app's events, which the app serves at an address of its own.

A follower asks for it with the number of the last event that it handled. It gets every
event after that one, in order, and each new one within about a second of its commit. It
is SSE, and an event has three fields: `id`, its number, `event`, its kind, and `data`, its
data as JSON. A comment is a sign of life, which the stream begins with, and gives again
where there was nothing to say for a while.

**A follower that has no number yet asks without one,** where the app says what there is. It
gets everything as it stands first, and then each event behind that. It comes as events
too, marked: such a one has no `id`, and has `as_it_stands` in its place, with the number
of the event up to which it is current. An `id` alone, with that same number, ends them, so
that a follower has a number to go on from only once it was given everything.
"""

import json
import threading
import time
from collections.abc import Callable, Iterable, Iterator, Mapping
from contextlib import contextmanager
from typing import Any, NamedTuple

from sqlalchemy import Engine
from sqlalchemy.orm import Session
from werkzeug import Response

from pilot_platform.events.saved import Event, Events

SIGN_OF_LIFE_SECONDS = 15.0
"""For how long a stream says nothing at most. What stands on the way to a follower can
cut off one that is quiet for longer, as nginx does after 60 seconds."""

NEVER_GIVEN_OUT = "EVENT_NEVER_GIVEN_OUT"
"""The `code` of the refusal of a number that the app never gave out."""

_SIGN_OF_LIFE = ":\n\n"

_AT_ONCE = 500
"""How many events a stream reads at once."""


class NeverGivenOutError(Exception):
    """The app never gave out the number that its stream was asked with."""

    def __init__(self, number: int, detail: str) -> None:
        super().__init__(f"Event {number} was never given out")
        self.number = number
        self.detail = detail


class Opened(NamedTuple):
    """An app's stream, as it is read in the app itself."""

    lines: Iterator[str]
    end: Callable[[], None]
    """Ends it at once, from any thread, and with it a read that waits."""


class EventStream:
    """An app's one stream, of all its events. The app makes this once, answers a request
    with `answer()` and calls `end()` as it stops. Where a part of the app itself follows
    it, that reads the same lines by `opened()`.

    A stream holds a thread of the app's server for as long as it is open. It holds a
    connection of the engine's only while it looks for new events."""

    def __init__(
        self,
        engine: Engine,
        events: Events,
        *,
        everything: Callable[[Session], Iterable[tuple[str, Mapping[str, Any]]]]
        | None = None,
        look_every: float = 1.0,
        sign_of_life_after: float = SIGN_OF_LIFE_SECONDS,
    ) -> None:
        """`everything` says what there is, for a follower that asks without a number:
        each thing as the event that would tell of it, a kind and its data as
        `Events.save()` takes them. It reads the app's data in the session. None is for an
        app that gives it in another way."""
        self._engine = engine
        self._events = events
        self._everything = everything
        self._look_every = look_every
        self._sign_of_life_after = sign_of_life_after
        self._ended = threading.Event()
        self._lock = threading.Lock()
        self._read_here: set[threading.Event] = set()
        """What ends each that is read in the app itself."""

    def answer(self, after: int | None) -> Response:
        """The stream from behind a number on, 0 for all of it. None is for everything as
        it stands, and then what comes behind that.

        A number that the app never gave out is refused with a 409, which has
        `NEVER_GIVEN_OUT` as its `code`: the app's database was made anew or set back since
        the follower got it, and the events behind it would be others than it takes them
        for."""
        try:
            number, first = self._begin(after)
        except NeverGivenOutError as error:
            refusal = {
                "error": str(error),
                "details": {"message": error.detail},
                "code": NEVER_GIVEN_OUT,
            }
            return Response(
                json.dumps(refusal), status=409, mimetype="application/json"
            )
        return Response(
            self._frames(number, first, self._ended),
            mimetype="text/event-stream",
            # nginx must not buffer it.
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    @contextmanager
    def opened(self, after: int | None) -> Iterator[Opened]:
        """The same stream without HTTP, for as long as the block lasts. It is read on the
        caller's own thread, and holds no connection of the engine's between two lines.

        Raises:
            NeverGivenOutError: The app never gave the number out.
        """
        number, first = self._begin(after)
        over = threading.Event()
        with self._lock:
            self._read_here.add(over)
            if self._ended.is_set():
                over.set()
        try:
            frames = self._frames(number, first, over)
            yield Opened(
                (line for each in frames for line in each.splitlines()), over.set
            )
        finally:
            with self._lock:
                self._read_here.remove(over)

    def end(self) -> None:
        """End every open stream at once, and each that is asked for from here on as it
        opens. A follower takes it for a lost connection."""
        self._ended.set()
        with self._lock:
            for over in self._read_here:
                over.set()

    def _begin(self, after: int | None) -> tuple[int, list[str]]:
        """The number that the events begin behind, and what the stream gives before
        them."""
        if after is None:
            return self._as_it_stands()
        with self._engine.connect() as connection:
            given_out = self._events.given_out(connection)
        if after > given_out:
            raise NeverGivenOutError(after, f"The last one given out is {given_out}")
        return after, []

    def _as_it_stands(self) -> tuple[int, list[str]]:
        if self._everything is None:
            raise ValueError("Nothing says what there is, so a number is needed")
        with Session(self._engine) as session:
            up_to = self._events.up_to(session)
            frames = [
                _frame(Event(up_to, kind, dict(data), as_it_stands=True))
                for kind, data in self._everything(session)
            ]
        return up_to, [*frames, f"id: {up_to}\n\n"]

    def _frames(
        self, number: int, first: list[str], over: threading.Event
    ) -> Iterator[str]:
        # A server sends the head of an answer with the first of its body, so a follower
        # learns by this that its stream is open.
        yield _SIGN_OF_LIFE
        for frame in first:
            if over.is_set():
                return
            yield frame
        said = time.monotonic()
        while not over.is_set():
            with self._engine.connect() as connection:
                events, number = self._events.after(connection, number, _AT_ONCE)
            if events:
                yield from map(_frame, events)
                said = time.monotonic()
                continue
            quiet = self._sign_of_life_after - (time.monotonic() - said)
            if quiet <= 0:
                yield _SIGN_OF_LIFE
                said = time.monotonic()
                continue
            over.wait(min(self._look_every, quiet))


def _frame(event: Event) -> str:
    number = "as_it_stands" if event.as_it_stands else "id"
    # The JSON is in one line, whatever line breaks are in the data.
    data = json.dumps(event.data)
    return f"{number}: {event.id}\nevent: {event.kind}\ndata: {data}\n\n"


def read(lines: Iterable[str]) -> Iterator[Event]:
    """The events in the lines of a stream, those that have happened. A comment is passed
    over, and so is a field that isn't one of the three. One that breaks off before its
    blank line is none."""
    for fields in _read_frames(lines):
        if "id" in fields and "event" in fields:
            yield _event(fields, fields["id"])


def read_as_it_stands(lines: Iterator[str]) -> tuple[int, list[Event]] | None:
    """Everything as it stands, from the lines of a stream that was asked without a number:
    the number of the event up to which it is current, and the marked events. None where the
    stream breaks off before its end. The events behind it are in the lines that are left."""
    events: list[Event] = []
    for fields in _read_frames(lines):
        if "id" in fields:
            return int(fields["id"]), events
        if "as_it_stands" in fields:
            number = fields["as_it_stands"]
            events.append(_event(fields, number)._replace(as_it_stands=True))
    return None


def _event(fields: Mapping[str, str], number: str) -> Event:
    return Event(int(number), fields["event"], json.loads(fields["data"]))


def _read_frames(lines: Iterable[str]) -> Iterator[dict[str, str]]:
    fields: dict[str, str] = {}
    for line in lines:
        if line:
            field, _, value = line.partition(": ")
            fields[field] = value
            continue
        yield fields
        fields = {}
