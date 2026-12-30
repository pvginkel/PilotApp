"""When a list is read and sent, and what comes of one that isn't. What reads and what sends
it are the suite's own functions; Core's suite has both on a real Core."""

import logging
import threading
import time
from collections.abc import Callable, Iterator
from uuid import UUID

import pytest

from pilot_core_client import list_sender
from pilot_core_client.errors import RefusedError, UnavailableError
from pilot_core_client.list_sender import ListSender

ADA = UUID("0b0c4c1e-6d5b-4f0e-9a51-7f1c4b9a2d10")
BEN = UUID("5b5a6d0f-3f0e-4d3a-8a55-0f6f0c1f7b21")

type Sent = tuple[UUID | None, int]
"""A list as the suite has it: whom it is about, and the state that it was read in."""


class Ships:
    """An app with one source, whose state is a number, and what Core got of it."""

    def __init__(self) -> None:
        self.state = 1
        self.sent: list[Sent] = []
        self.fails_to_read: Exception | None = None
        self.answers: list[Exception] = []
        """What the next calls come to, one each. Behind them each is taken."""
        self.calls = 0
        self.during_a_call: Callable[[], None] = lambda: None
        self.goes_on = threading.Event()
        self.goes_on.set()
        self._one_at_a_time = threading.Lock()

    def read(self, user_id: UUID | None) -> Sent:
        assert not self._one_at_a_time.locked(), "it is read while a call is under way"
        if self.fails_to_read is not None:
            raise self.fails_to_read
        return user_id, self.state

    def send(self, listed: Sent) -> None:
        assert self._one_at_a_time.acquire(blocking=False), "two calls at once"
        try:
            self.calls += 1
            self.during_a_call()
            assert self.goes_on.wait(5)
            if self.answers:
                raise self.answers.pop(0)
            self.sent.append(listed)
        finally:
            self._one_at_a_time.release()


@pytest.fixture
def ships() -> Ships:
    return Ships()


type Start = Callable[..., ListSender[Sent]]


@pytest.fixture
def start(ships: Ships) -> Iterator[Start]:
    """Starts a sender of the ships', which the test's end stops."""
    started: list[ListSender[Sent]] = []

    def begin(every: float = 60, retry: float = 0.01) -> ListSender[Sent]:
        sender = ListSender(
            "ships/crew", ships.read, ships.send, every=every, retry=retry
        )
        started.append(sender)
        sender.start()
        return sender

    yield begin
    ships.goes_on.set()
    for sender in started:
        sender.stop()


def until(there: Callable[[], bool]) -> None:
    deadline = time.perf_counter() + 5
    while not there():
        assert time.perf_counter() < deadline, "it did not come in time"
        time.sleep(0.005)


def said(caplog: pytest.LogCaptureFixture) -> list[str]:
    return [record.getMessage() for record in caplog.records]


class TestWhenItIsSent:
    def test_the_times_that_an_app_gets(self) -> None:
        """The other tests give their own."""
        assert list_sender.EVERY_SECONDS == 180
        assert list_sender.RETRY_SECONDS == 5

    def test_whole_at_the_start_and_then_nothing(
        self, ships: Ships, start: Start
    ) -> None:
        start()
        until(lambda: ships.sent == [(None, 1)])

        time.sleep(0.05)

        assert ships.sent == [(None, 1)]

    def test_after_a_change_of_everybody_or_of_one_person(
        self, ships: Ships, start: Start
    ) -> None:
        sender = start()
        until(lambda: len(ships.sent) == 1)

        ships.state = 2
        sender.changed(ADA)
        until(lambda: len(ships.sent) == 2)
        ships.state = 3
        sender.changed()
        until(lambda: len(ships.sent) == 3)

        assert ships.sent == [(None, 1), (ADA, 2), (None, 3)]

    def test_whole_every_few_minutes(self, ships: Ships, start: Start) -> None:
        start(every=0.02)

        until(lambda: len(ships.sent) > 3)

        assert set(ships.sent) == {(None, 1)}

    def test_whole_then_too_where_one_person_changes_all_the_time(
        self, ships: Ships, start: Start
    ) -> None:
        sender = start(every=0.05)
        # So there is always a list to send.
        ships.during_a_call = lambda: sender.changed(ADA)
        sender.changed(ADA)

        until(lambda: ships.sent.count((None, 1)) > 2)

        assert (ADA, 1) in ships.sent


class TestOneAtATime:
    def test_what_changes_during_a_call_goes_behind_it_as_it_is_by_then(
        self, ships: Ships, start: Start
    ) -> None:
        sender = start()
        until(lambda: len(ships.sent) == 1)
        ships.goes_on.clear()
        sender.changed(BEN)
        until(lambda: ships.calls == 2)

        for state in range(2, 100):
            ships.state = state
            sender.changed(ADA)
            sender.changed(BEN)
        ships.goes_on.set()
        until(lambda: len(ships.sent) == 4)
        time.sleep(0.02)

        # One call for each of them, however often they changed.
        assert ships.sent == [(None, 1), (BEN, 1), (ADA, 99), (BEN, 99)]

    def test_the_whole_list_has_those_of_one_person_too(
        self, ships: Ships, start: Start
    ) -> None:
        sender = start()
        until(lambda: len(ships.sent) == 1)
        ships.goes_on.clear()
        sender.changed(BEN)
        until(lambda: ships.calls == 2)

        ships.state = 2
        sender.changed(ADA)
        sender.changed()
        ships.goes_on.set()
        until(lambda: len(ships.sent) == 3)
        time.sleep(0.02)

        assert ships.sent == [(None, 1), (BEN, 1), (None, 2)]


class TestWhatGoesWrong:
    def test_while_core_is_away_it_goes_on_and_core_gets_the_list_as_it_is_then(
        self, ships: Ships, start: Start, caplog: pytest.LogCaptureFixture
    ) -> None:
        caplog.set_level(logging.INFO)
        ships.answers = [UnavailableError(f"away, try {n}") for n in range(5)]
        sender = start()
        for state in range(2, 10):
            ships.state = state
            sender.changed(ADA)

        until(lambda: ships.sent != [])

        assert ships.calls >= 6
        assert ships.sent[0] == (None, 9)
        assert said(caplog) == [
            "The list of ships/crew isn't sent: away, try 0",
            "The list of ships/crew is sent again",
        ]

    def test_one_persons_list_that_didnt_arrive_goes_with_the_whole(
        self, ships: Ships, start: Start
    ) -> None:
        sender = start()
        until(lambda: len(ships.sent) == 1)
        ships.answers = [UnavailableError("away")]

        sender.changed(ADA)

        until(lambda: len(ships.sent) == 2)
        assert ships.sent[1] == (None, 1)

    def test_what_the_app_cant_read_isnt_sent_and_is_read_again(
        self, ships: Ships, start: Start, caplog: pytest.LogCaptureFixture
    ) -> None:
        caplog.set_level(logging.INFO)
        ships.fails_to_read = OSError("the ships' books are closed")
        start()
        until(lambda: said(caplog) != [])
        time.sleep(0.05)
        assert ships.calls == 0

        ships.fails_to_read = None
        until(lambda: ships.sent == [(None, 1)])

        assert said(caplog) == [
            "The list of ships/crew isn't sent: the app can't read it:"
            ' OSError("the ships\' books are closed")',
            "The list of ships/crew is sent again",
        ]
        assert caplog.records[0].exc_info is not None

    def test_a_refused_one_isnt_sent_again_at_once(
        self, ships: Ships, start: Start, caplog: pytest.LogCaptureFixture
    ) -> None:
        ships.answers = [RefusedError(400, "VALIDATION_FAILED", "Core has no User 7")]
        sender = start()
        until(lambda: said(caplog) != [])
        time.sleep(0.05)
        assert (ships.calls, ships.sent) == (1, [])

        sender.changed(ADA)

        until(lambda: ships.sent == [(ADA, 1)])
        assert said(caplog) == [
            "Core refuses the list of ships/crew: VALIDATION_FAILED: Core has no User 7"
        ]

    def test_a_refused_one_is_sent_again_at_the_next_of_its_few_minutes(
        self, ships: Ships, start: Start
    ) -> None:
        ships.answers = [RefusedError(400, "VALIDATION_FAILED", "Core has no User 7")]
        start(every=0.05)

        until(lambda: ships.sent != [])

        assert ships.sent[0] == (None, 1)

    def test_what_nobody_thought_of_doesnt_end_it(
        self, ships: Ships, start: Start, caplog: pytest.LogCaptureFixture
    ) -> None:
        ships.answers = [KeyError("the secret")]
        start()

        until(lambda: ships.sent == [(None, 1)])

        assert "the app can't send it: KeyError('the secret')" in caplog.text


class TestStop:
    def test_it_waits_for_the_call_that_is_under_way_and_sends_no_more(
        self, ships: Ships, start: Start
    ) -> None:
        ships.goes_on.clear()
        sender = start()
        until(lambda: ships.calls == 1)
        sender.changed()
        threading.Timer(0.1, ships.goes_on.set).start()

        sender.stop()

        assert ships.sent == [(None, 1)]
        time.sleep(0.05)
        assert ships.calls == 1

    def test_but_not_for_long(self, ships: Ships, start: Start) -> None:
        ships.goes_on.clear()
        sender = start()
        until(lambda: ships.calls == 1)
        began = time.perf_counter()

        sender.stop(within=0.05)

        assert 0.05 <= time.perf_counter() - began < 1

    def test_one_that_was_never_started_stops_too(self, ships: Ships) -> None:
        ListSender("ships/crew", ships.read, ships.send).stop()

        assert ships.calls == 0
