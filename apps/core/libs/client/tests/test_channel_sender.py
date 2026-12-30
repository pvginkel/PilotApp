"""What the sending of events does by itself, while there is no Core. The suite's port has
nobody behind it; Core's suite has the sending on a real one."""

import logging
import socket
import time
from collections.abc import Callable, Iterator

import pytest

from pilot_core_client import channel_sender
from pilot_core_client.channel_sender import ChannelSender
from pilot_core_client.channels import MAX_MESSAGE_BYTES
from pilot_core_client.core import Core
from pilot_core_client.errors import RefusedError, UnavailableError

LOG = "ships/7/log"


@pytest.fixture
def nobody() -> Iterator[Core]:
    """A Core that isn't there."""
    with socket.socket() as line:
        # Bound, so that nobody else gets the port, and with nobody who listens.
        line.bind(("127.0.0.1", 0))
        yield Core(f"http://127.0.0.1:{line.getsockname()[1]}")


@pytest.fixture
def start() -> Iterator[Callable[[ChannelSender], ChannelSender]]:
    """Starts a sender, which the test's end stops."""
    started: list[ChannelSender] = []

    def begin(sender: ChannelSender) -> ChannelSender:
        started.append(sender)
        sender.start()
        return sender

    yield begin
    for sender in started:
        sender.stop()


class Token:
    """What gives an app's token, or raises, and how often it was asked."""

    def __init__(self, *failures: Exception) -> None:
        self.failures = failures
        self.asked = 0

    def __call__(self) -> str:
        failure = self.failures[min(self.asked, len(self.failures) - 1)]
        self.asked += 1
        raise failure


def until(there: Callable[[], bool]) -> None:
    deadline = time.perf_counter() + 5
    while not there():
        assert time.perf_counter() < deadline, "it did not come in time"
        time.sleep(0.005)


class Health:
    """What an app's health service is told of, one behind the other."""

    def __init__(self) -> None:
        self.told: list[tuple[str, ...]] = []

    def report_problem(self, name: str, words: str) -> None:
        self.told.append((name, words))

    def end_problem(self, name: str) -> None:
        self.told.append((name,))


def said(caplog: pytest.LogCaptureFixture) -> list[str]:
    return [record.getMessage() for record in caplog.records]


@pytest.mark.parametrize(
    ("url", "address"),
    [
        ("http://pilot-core", "ws://pilot-core/api/core/apps/ships/channels"),
        (
            "http://localhost:3521",
            "ws://localhost:3521/api/core/apps/ships/channels",
        ),
        (
            "https://pilot.example.com",
            "wss://pilot.example.com/api/core/apps/ships/channels",
        ),
    ],
)
def test_the_web_socket_is_where_core_is(url: str, address: str) -> None:
    assert Core(url).channels_url("ships") == address


def test_the_pauses_and_the_ping_that_an_app_gets() -> None:
    """The other tests give their own. A page is back within five seconds of Core, so an app
    tries again by then too, and the page server cuts a line on which nothing was said for
    60 seconds."""
    assert channel_sender.RETRY_SECONDS == 2
    assert channel_sender.FIRST_PAUSE_SECONDS == 1
    assert channel_sender.LONGEST_PAUSE_SECONDS == 30
    assert channel_sender.STOOD_SECONDS == 60
    assert channel_sender.PING_SECONDS == 20


class TestWithoutCore:
    def test_neither_starting_nor_sending_waits_or_fails(
        self, nobody: Core, start: Callable[[ChannelSender], ChannelSender]
    ) -> None:
        began = time.perf_counter()
        sender = start(ChannelSender(nobody, "ships", retry=0.01))
        for number in range(1000):
            sender.send(LOG, "grew", {"up_to": number})

        assert time.perf_counter() - began < 1
        assert not sender.is_open

    def test_the_log_says_so_once_and_nothing_of_an_event(
        self,
        nobody: Core,
        start: Callable[[ChannelSender], ChannelSender],
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        caplog.set_level(logging.DEBUG)
        token = Token(UnavailableError("no token"), UnavailableError("still none"))
        sender = start(ChannelSender(nobody, "ships", token=token, retry=0.01))
        while token.asked < 4:
            sender.send(LOG, "grew", {"up_to": 41})

        assert said(caplog) == [
            "Cannot open the web socket to Core, and events are dropped until it is"
            " open: UnavailableError: no token"
        ]

    def test_it_says_beside_that_once_what_doesnt_go_by_itself(
        self,
        nobody: Core,
        start: Callable[[ChannelSender], ChannelSender],
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        refused = RefusedError(401, "invalid_client", "Invalid client credentials")
        broken = KeyError("the secret")
        token = Token(
            UnavailableError("no token"), refused, refused, broken, broken, refused
        )
        start(ChannelSender(nobody, "ships", token=token, retry=0.01))
        until(lambda: token.asked > 6)

        assert [line.rpartition(" open: ")[2] for line in said(caplog)] == [
            "UnavailableError: no token",
            "RefusedError: invalid_client: Invalid client credentials",
            "KeyError: 'the secret'",
            "RefusedError: invalid_client: Invalid client credentials",
        ]
        # Only what is the app's own mistake has to be looked for in its code.
        assert [record.exc_info is not None for record in caplog.records] == [
            False,
            False,
            True,
            False,
        ]

    def test_it_is_a_problem_of_the_apps_from_the_start_in_the_words_of_each_try(
        self, nobody: Core, start: Callable[[ChannelSender], ChannelSender]
    ) -> None:
        health = Health()
        refused = RefusedError(401, "invalid_client", "Invalid client credentials")
        token = Token(UnavailableError("no token"), refused, KeyError("the secret"))
        sender = ChannelSender(
            nobody,
            "ships",
            token=token,
            retry=0.01,
            report_problem=health.report_problem,
            end_problem=health.end_problem,
        )
        assert health.told == []

        start(sender)
        assert health.told[0] == (
            "core_channels",
            "The web socket to Core is not open yet",
        )

        until(lambda: len(health.told) > 4)
        why = "The web socket to Core is not open: "
        assert health.told[1:5] == [
            ("core_channels", f"{why}UnavailableError: no token"),
            (
                "core_channels",
                f"{why}RefusedError: invalid_client: Invalid client credentials",
            ),
            *[("core_channels", f"{why}KeyError: 'the secret'")] * 2,
        ]

    def test_a_stop_says_nothing_of_it(self, nobody: Core) -> None:
        health = Health()
        sender = ChannelSender(
            nobody,
            "ships",
            token=Token(UnavailableError("no token")),
            retry=60,
            report_problem=health.report_problem,
            end_problem=health.end_problem,
        )
        sender.start()
        until(lambda: len(health.told) == 2)

        sender.stop()

        assert len(health.told) == 2

    def test_each_try_comes_as_soon_as_the_one_before(
        self, nobody: Core, start: Callable[[ChannelSender], ChannelSender]
    ) -> None:
        token = Token(UnavailableError("no token"))
        began = time.perf_counter()
        start(ChannelSender(nobody, "ships", token=token, retry=0.05, first_pause=60))

        until(lambda: token.asked == 11)

        # Pauses that grew would have come to a minute.
        assert 0.5 <= time.perf_counter() - began < 5

    def test_it_stops_at_once(self, nobody: Core) -> None:
        sender = ChannelSender(nobody, "ships", retry=60)
        sender.start()
        time.sleep(0.05)
        began = time.perf_counter()

        sender.stop()
        sender.send(LOG, "grew", None)

        assert time.perf_counter() - began < 1

    def test_one_that_was_never_started_stops_too(self, nobody: Core) -> None:
        ChannelSender(nobody, "ships").stop()


class TestAnEvent:
    def test_one_over_the_limit_is_dropped_and_the_log_and_the_answer_say_so(
        self, nobody: Core, caplog: pytest.LogCaptureFixture
    ) -> None:
        sender = ChannelSender(nobody, "ships")
        around = len('{"channel": "ships/7/log", "name": "grew", "data": ""}')

        assert sender.send(LOG, "grew", "x" * (MAX_MESSAGE_BYTES - around)) is True
        assert said(caplog) == []
        assert (
            sender.send(LOG, "grew", "x" * (MAX_MESSAGE_BYTES - around + 1)) is False
        )

        assert said(caplog) == [
            "Dropped an event on the channel 'ships/7/log': it makes a message of"
            " 1048577 bytes, and Core takes 1048576"
        ]

    def test_it_counts_by_the_bytes_that_go_over_the_line(
        self, nobody: Core, caplog: pytest.LogCaptureFixture
    ) -> None:
        ChannelSender(nobody, "ships").send(
            LOG, "grew", "⛵" * (MAX_MESSAGE_BYTES // 6)
        )

        assert "it makes a message of" in caplog.text

    def test_what_is_no_json_is_the_apps_own_mistake(self, nobody: Core) -> None:
        with pytest.raises(TypeError):
            ChannelSender(nobody, "ships").send(LOG, "grew", object())
