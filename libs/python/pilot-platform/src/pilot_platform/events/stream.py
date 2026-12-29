"""The stream of an app's events, which the app serves at an address of its own.

A follower asks for it with the number of the last event that it handled. It gets every
event after that one, in order, and each new one within about a second of its commit. It
is SSE, and an event has three fields: `id`, its number, `event`, its kind, and `data`, its
data as JSON. A comment is a sign of life, which the stream begins with, and gives again
where there was nothing to say for a while.
"""

import json
import threading
import time
from collections.abc import Iterable, Iterator

from sqlalchemy import Engine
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


class EventStream:
    """An app's one stream, of all its events. The app makes this once, answers a request
    with `answer()` and calls `end()` as it stops.

    A stream holds a thread of the app's server for as long as it is open. It holds a
    connection of the engine's only while it looks for new events."""

    def __init__(
        self,
        engine: Engine,
        events: Events,
        *,
        look_every: float = 1.0,
        sign_of_life_after: float = SIGN_OF_LIFE_SECONDS,
    ) -> None:
        self._engine = engine
        self._events = events
        self._look_every = look_every
        self._sign_of_life_after = sign_of_life_after
        self._ended = threading.Event()

    def answer(self, after: int) -> Response:
        """The stream from behind a number on, 0 for all of it.

        A number that the app never gave out is refused with a 409, which has
        `NEVER_GIVEN_OUT` as its `code`: the app's database was made anew or set back since
        the follower got it, and the events behind it would be others than it takes them
        for."""
        with self._engine.connect() as connection:
            given_out = self._events.given_out(connection)
        if after > given_out:
            refusal = {
                "error": f"Event {after} was never given out",
                "details": {"message": f"The last one given out is {given_out}"},
                "code": NEVER_GIVEN_OUT,
            }
            return Response(
                json.dumps(refusal), status=409, mimetype="application/json"
            )
        return Response(
            self._frames(after),
            mimetype="text/event-stream",
            # nginx must not buffer it.
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    def end(self) -> None:
        """End every open stream at once, and each that is asked for from here on as it
        opens. A follower takes it for a lost connection."""
        self._ended.set()

    def _frames(self, number: int) -> Iterator[str]:
        # A server sends the head of an answer with the first of its body, so a follower
        # learns by this that its stream is open.
        yield _SIGN_OF_LIFE
        said = time.monotonic()
        while not self._ended.is_set():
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
            self._ended.wait(min(self._look_every, quiet))


def _frame(event: Event) -> str:
    # The JSON is in one line, whatever line breaks are in the data.
    return f"id: {event.id}\nevent: {event.kind}\ndata: {json.dumps(event.data)}\n\n"


def read(lines: Iterable[str]) -> Iterator[Event]:
    """The events in the lines of a stream. A comment is passed over, and so is a field
    that isn't one of the three. One that breaks off before its blank line is none."""
    fields: dict[str, str] = {}
    for line in lines:
        if line:
            field, _, value = line.partition(": ")
            fields[field] = value
            continue
        if "id" in fields:
            yield Event(int(fields["id"]), fields["event"], json.loads(fields["data"]))
        fields = {}
