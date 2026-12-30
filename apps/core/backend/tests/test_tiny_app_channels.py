"""The sending of events, `pilot_core_client.channel_sender`, on the real Core, from the
backend of the tiny app of these tests to its page. What Core does with an event is in
`api/test_channels.py`, and what the sending does with no Core at all in the package's own
suite."""

import logging
import math
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from itertools import pairwise
from typing import Any

import pytest
from flask import Flask
from pilot_core_client.channels import MAX_MESSAGE_BYTES
from pilot_core_client.errors import RefusedError

from tests.support.channels import Page, Site
from tests.support.line import Line
from tests.support.servers import on_the_stages_server, until
from tests.support.signing_core import SigningCore
from tests.support.tiny_app import (
    CLIENT,
    LOG,
    ItsCore,
    TinyApp,
    TinyPage,
    log_grew,
)

type MakeTinyApp = Callable[..., TinyApp]

LOST = "The web socket to Core is lost, and events are dropped until it is back: "
CANNOT = "Cannot open the web socket to Core, and events are dropped until it is open: "
OPEN = "The web socket to Core is open"


@pytest.fixture
def line(its_core: ItsCore, monkeypatch: pytest.MonkeyPatch) -> Iterator[Line]:
    """The line of the app to its Core. Where that is silent, so is the end of a web socket,
    which the app then waits less long for."""
    monkeypatch.setattr("pilot_core_client.channel_sender._CLOSE_SECONDS", 0.3)
    line = Line(its_core.core.url)
    yield line
    line.close()


@pytest.fixture
def its_log(caplog: pytest.LogCaptureFixture) -> Callable[[], list[str]]:
    """What the sending has said in the app's log."""
    caplog.set_level(logging.INFO)
    return lambda: [
        record.getMessage()
        for record in caplog.records
        if record.name.startswith("pilot_core_client.channel_sender")
    ]


type Opened = Callable[[TinyApp], None]


@pytest.fixture
def opened(caplog: pytest.LogCaptureFixture) -> Opened:
    """Waits until the web socket is open on both ends, so that Core has ended the streams of
    the pages that there were."""
    caplog.set_level(logging.INFO)

    def wait(tiny: TinyApp) -> None:
        def on_both_ends() -> bool:
            said = [record.getMessage() for record in list(caplog.records)]
            cores = [line for line in said if "harbour has a web socket open" in line]
            return tiny.channels.is_open and len(cores) >= said.count(OPEN)

        until(on_both_ends, "the web socket")

    return wait


@contextmanager
def _page(site: Site, tiny: TinyApp, opened: Opened) -> Iterator[Page]:
    """The page that asked for the channel of the log, once the web socket is open."""
    opened(tiny)
    with site.page(LOG) as page:
        yield page


class TestAnEventOfTheApps:
    @pytest.fixture(params=["signed in", "on the stage's server", "sign-in off"])
    def either(
        self,
        request: pytest.FixtureRequest,
        committed_app: Flask,
        make_signing_core: Callable[..., SigningCore],
    ) -> Iterator[Site]:
        database_url: str = committed_app.config["SQLALCHEMY_DATABASE_URI"]
        signs_in = request.param != "sign-in off"
        its_core = ItsCore(make_signing_core, database_url, oidc_enabled=signs_in)
        if request.param == "on the stage's server":
            with on_the_stages_server(its_core.core.app) as url:
                yield Site(url, its_core.core.app, its_core.core)
        else:
            yield its_core.site

    def test_gets_to_its_page(self, either: Site, opened: Opened) -> None:
        with (
            TinyApp(either.url, signs_in=either.signs_in) as tiny,
            _page(either, tiny, opened) as page,
        ):
            for number in range(500):
                tiny.write(f"ship {number}")

            assert page.events(500) == [log_grew(number + 1) for number in range(500)]

    def test_those_of_several_threads_are_each_in_their_order(
        self, its_core: ItsCore, make_tiny_app: MakeTinyApp, opened: Opened
    ) -> None:
        tiny = make_tiny_app()
        tiny.start()
        opened(tiny)

        def send(quay: int) -> None:
            for number in range(200):
                tiny.channels.send(LOG, f"quay {quay}", number)

        with its_core.site.page(LOG) as page:
            quays = [threading.Thread(target=send, args=(quay,)) for quay in range(4)]
            for each in quays:
                each.start()
            came = page.events(800)

        for quay in range(4):
            assert [
                event["payload"] for event in came if event["type"] == f"quay {quay}"
            ] == list(range(200))

    def test_so_do_those_of_two_processes_of_it(
        self, its_core: ItsCore, make_tiny_app: MakeTinyApp, opened: Opened
    ) -> None:
        # As for a while where a pod was deleted: the new one is there before the old one has
        # ended.
        old, new = make_tiny_app(), make_tiny_app()
        for each in (old, new):
            each.channels.start()
            opened(each)
        with its_core.site.page(LOG) as page:
            old.write("a ship")
            assert page.event() == log_grew(1)
            new.log = old.log
            new.write("another one")
            assert page.event() == log_grew(2)
            old.write("the last of the old one")
            old.stop()
            assert page.event() == log_grew(3)
            new.write("one more")
            assert page.event() == log_grew(4)


class TestWhatTheAppDoesWrong:
    """The web socket stays open, which would otherwise end the stream of the page, and what
    comes behind goes out as before."""

    def test_an_event_that_core_drops_is_in_its_log_with_cores_words(
        self,
        its_core: ItsCore,
        make_tiny_app: MakeTinyApp,
        its_log: Callable[[], list[str]],
        opened: Opened,
    ) -> None:
        tiny = make_tiny_app()
        tiny.start()
        opened(tiny)
        with its_core.site.page(LOG, "core/conditions") as page:
            tiny.channels.send("core/conditions", "conditions_changed", {})
            tiny.channels.send("the lighthouse's \ud83d", "lit", "a secret")
            tiny.channels.send(LOG, "depth", math.nan)
            tiny.write("a ship")

            assert page.event() == log_grew(1)
        # Core has sent what it says of the others before the last one was on its way, and
        # the app reads it in a moment.
        until(lambda: len(its_log()) == 4)
        why = "The name of a channel of harbour begins with harbour/ and goes on behind it"
        assert its_log() == [
            OPEN,
            f"Core dropped an event on the channel 'core/conditions': {why}",
            f'Core dropped an event on the channel "the lighthouse\'s \\ud83d": {why}',
            "Core dropped an event on the channel None: The message can't be read as JSON:"
            " NaN is no JSON",
        ]

    def test_so_is_one_over_the_limit_which_never_leaves(
        self,
        its_core: ItsCore,
        make_tiny_app: MakeTinyApp,
        its_log: Callable[[], list[str]],
        opened: Opened,
    ) -> None:
        tiny = make_tiny_app()
        tiny.start()
        opened(tiny)
        around = len(f'{{"channel": "{LOG}", "name": "chart", "data": ""}}')
        largest = "x" * (MAX_MESSAGE_BYTES - around)
        with its_core.site.page(LOG) as page:
            tiny.channels.send(LOG, "chart", largest + "x")
            tiny.channels.send(LOG, "chart", largest)
            tiny.write("a ship")

            assert page.event()["payload"] == largest
            assert page.event() == log_grew(1)
        [_, dropped] = its_log()
        assert dropped.startswith("Dropped an event on the channel 'harbour/log'")


class TestWhileCoreIsAway:
    def test_it_starts_and_goes_on_and_sends_once_core_is_there(
        self,
        its_core: ItsCore,
        make_tiny_app: MakeTinyApp,
        its_log: Callable[[], list[str]],
        opened: Opened,
    ) -> None:
        its_core.end()
        tiny = make_tiny_app()
        tiny.start()
        until(lambda: its_log() != [])
        for number in range(100):
            tiny.write(f"ship {number}")
        assert not tiny.channels.is_open

        its_core.come_back()
        with _page(its_core.site, tiny, opened) as page:
            tiny.write("one more")

            assert page.event() == log_grew(101)
        [cannot, is_open] = its_log()
        assert cannot.startswith(CANNOT)
        assert "ConnectError" in cannot
        assert is_open == OPEN

    def test_core_ends_and_another_one_comes(
        self,
        its_core: ItsCore,
        make_tiny_app: MakeTinyApp,
        its_log: Callable[[], list[str]],
        opened: Opened,
    ) -> None:
        tiny = make_tiny_app()
        tiny.start()
        opened(tiny)

        its_core.end()
        until(lambda: not tiny.channels.is_open)
        began = time.perf_counter()
        for number in range(1000):
            tiny.write(f"ship {number}")
        assert time.perf_counter() - began < 1
        time.sleep(0.3)
        its_core.come_back()
        opened(tiny)

        with its_core.site.page(LOG) as page:
            tiny.write("one more")
            assert page.event() == log_grew(1001)
        # Once each, and not for each event or each try.
        [_, lost, is_open] = its_log()
        assert lost.startswith(LOST)
        assert "1001 (going away) Core is stopping" in lost
        assert is_open == OPEN


class TestTheToken:
    def test_each_opening_has_one_of_its_own(
        self, its_core: ItsCore, make_tiny_app: MakeTinyApp, line: Line, opened: Opened
    ) -> None:
        asked: list[str] = []

        def token() -> str:
            asked.append(its_core.core.services_token(client=CLIENT[0]))
            return asked[-1]

        tiny = make_tiny_app(line.url, token=token)
        tiny.channels.start()
        for opening in range(1, 4):
            opened(tiny)
            assert len(asked) == opening
            line.cut()
            until(lambda before=opening: len(asked) > before)

    def test_one_that_core_refuses_is_in_the_log_with_cores_words_and_tried_again(
        self,
        its_core: ItsCore,
        make_tiny_app: MakeTinyApp,
        its_log: Callable[[], list[str]],
        opened: Opened,
    ) -> None:
        client = "the-ferry"
        asked: list[str] = []

        def token() -> str:
            asked.append(client)
            return its_core.core.services_token(client=client)

        tiny = make_tiny_app(token=token)
        tiny.channels.start()
        until(lambda: len(asked) > 5)
        [refused] = its_log()
        assert refused.startswith(CANNOT)
        assert "AUTHORIZATION_FAILED: Only harbour itself" in refused

        client = CLIENT[0]
        opened(tiny)

        assert its_log()[1:] == [OPEN]

    def test_a_secret_that_is_no_good_is_too(
        self,
        its_core: ItsCore,
        make_tiny_app: MakeTinyApp,
        its_log: Callable[[], list[str]],
    ) -> None:
        its_core.core.keycloak.add_service(CLIENT[0], "another-secret", ["editor"])
        make_tiny_app().channels.start()

        until(lambda: its_log() != [])

        [refused] = its_log()
        assert f"{RefusedError.__name__}: invalid_client" in refused
        assert CLIENT[1] not in refused

    def test_none_is_ever_in_the_log(
        self,
        its_core: ItsCore,
        make_tiny_app: MakeTinyApp,
        caplog: pytest.LogCaptureFixture,
        opened: Opened,
    ) -> None:
        caplog.set_level(logging.DEBUG)
        given = its_core.core.services_token(client=CLIENT[0])
        tiny = make_tiny_app(token=lambda: given)
        tiny.start()
        opened(tiny)
        tiny.stop()

        assert given not in caplog.text


class TestALineThatBreaks:
    def test_one_that_is_cut_without_a_word_is_opened_anew(
        self,
        its_core: ItsCore,
        make_tiny_app: MakeTinyApp,
        line: Line,
        its_log: Callable[[], list[str]],
        opened: Opened,
    ) -> None:
        tiny = make_tiny_app(line.url)
        tiny.start()
        with _page(its_core.site, tiny, opened) as page:
            line.cut()

            # It has to read again: the app may have had something meanwhile.
            assert page.rest() == []
        with _page(its_core.site, tiny, opened) as page:
            tiny.write("a ship")
            assert page.event() == log_grew(1)
        [_, lost, _] = its_log()
        assert lost.startswith(LOST)

    @pytest.mark.parametrize("busy", [False, True])
    def test_one_that_falls_silent_is_given_up(
        self,
        its_core: ItsCore,
        make_tiny_app: MakeTinyApp,
        line: Line,
        its_log: Callable[[], list[str]],
        busy: bool,
        opened: Opened,
    ) -> None:
        # With what the line itself holds, the busy one's sending waits in the middle of a
        # message, and never comes to a ping.
        chart = "x" * (MAX_MESSAGE_BYTES // 2)
        tiny = make_tiny_app(line.url, ping=0.3, room=100 * MAX_MESSAGE_BYTES)
        tiny.start()
        opened(tiny)

        line.fall_silent()
        for _ in range(60 if busy else 0):
            tiny.channels.send(LOG, "chart", chart)
        until(lambda: len(its_log()) > 1)
        opened(tiny)

        with its_core.site.page(LOG) as page:
            tiny.write("a ship")
            assert page.event() == log_grew(1)
        [_, lost, _] = its_log()
        assert lost.startswith(LOST)
        assert "time" in lost

    def test_what_the_app_has_while_a_web_socket_opens_goes_out_on_it(
        self, its_core: ItsCore, make_tiny_app: MakeTinyApp, line: Line
    ) -> None:
        token = its_core.core.services_token(client=CLIENT[0])
        tiny = make_tiny_app(line.url, token=lambda: token)
        with its_core.site.page(LOG) as page:
            line.hold_back_answers()
            tiny.channels.start()
            # Core has the web socket and has ended the streams, and the app doesn't know of
            # it yet.
            assert page.rest() == []
            assert not tiny.channels.is_open
        with its_core.site.page(LOG) as page:
            tiny.write("a ship")
            line.let_go()

            assert page.event() == log_grew(1)

    def test_no_page_misses_anything_in_silence(
        self, its_core: ItsCore, make_tiny_app: MakeTinyApp, line: Line
    ) -> None:
        tiny = make_tiny_app(line.url, retry=0.01, first_pause=0.01, stood=0.02)
        tiny.start()
        page = TinyPage(its_core.site, tiny)
        page.open()
        done = threading.Event()

        def write() -> None:
            number = 0
            while not done.wait(0.002):
                tiny.write(f"ship {number}")
                number += 1

        writing = threading.Thread(target=write)
        writing.start()
        for _ in range(15):
            time.sleep(0.05)
            line.cut()
        done.set()
        writing.join()

        # What was dropped of the last lines too, however the last cut fell.
        until(lambda: page.shown == len(tiny.log), "the last line of the log")
        page.close()
        assert page.reads > 5
        assert len(tiny.log) > 100


class TestThePauses:
    @pytest.fixture
    def ends_the_first(
        self, its_core: ItsCore, monkeypatch: pytest.MonkeyPatch
    ) -> Callable[[int], list[float]]:
        """Has Core end so many web sockets as soon as each is open, and gives the list of
        when one was opened."""
        channels = its_core.site.container.channels_service()
        hold = channels.hold
        opened_at: list[float] = []

        def end(count: int) -> list[float]:
            def hold_the_others(app: str, web_socket: Any) -> None:
                opened_at.append(time.perf_counter())
                if len(opened_at) > count:
                    hold(app, web_socket)

            monkeypatch.setattr(channels, "hold", hold_the_others)
            return opened_at

        return end

    def test_it_grows_behind_those_that_break_at_once_until_one_has_stood(
        self,
        make_tiny_app: MakeTinyApp,
        line: Line,
        ends_the_first: Callable[[int], list[float]],
    ) -> None:
        opened_at = ends_the_first(6)
        tiny = make_tiny_app(line.url, first_pause=0.02, longest_pause=60, stood=0.2)
        tiny.channels.start()
        until(lambda: len(opened_at) == 7)

        pauses = [later - one for one, later in pairwise(opened_at)]
        for number, pause in enumerate(pauses):
            assert pause >= 0.02 * 2**number

        # The seventh stands. Behind one more that breaks at once it would be 1.28 seconds.
        time.sleep(0.3)
        line.cut()
        cut_at = time.perf_counter()
        until(lambda: len(opened_at) == 8)
        assert opened_at[-1] - cut_at < 1

    def test_it_grows_no_longer_than_the_longest(
        self, make_tiny_app: MakeTinyApp, ends_the_first: Callable[[int], list[float]]
    ) -> None:
        opened_at = ends_the_first(10)
        tiny = make_tiny_app(first_pause=0.04, longest_pause=0.05)
        began = time.perf_counter()
        tiny.channels.start()

        until(lambda: len(opened_at) == 11)

        # Doubled each time it would have come to 40 seconds.
        assert time.perf_counter() - began < 5


class TestCoreTakesThemTooSlowly:
    def test_a_new_web_socket_is_opened_in_place_of_dropping_some_in_silence(
        self,
        its_core: ItsCore,
        make_tiny_app: MakeTinyApp,
        line: Line,
        its_log: Callable[[], list[str]],
        opened: Opened,
    ) -> None:
        chart = "x" * (MAX_MESSAGE_BYTES // 2)
        tiny = make_tiny_app(line.url, ping=1, room=2 * MAX_MESSAGE_BYTES)
        tiny.channels.start()
        with _page(its_core.site, tiny, opened) as page:
            line.fall_silent()
            began = time.perf_counter()
            while tiny.channels.is_open:
                tiny.channels.send(LOG, "chart", chart)
            assert time.perf_counter() - began < 0.9

            assert page.rest() == []
        with _page(its_core.site, tiny, opened) as page:
            tiny.write("a ship")
            assert page.event() == log_grew(1)
        [_, lost, _] = its_log()
        assert lost == LOST + "Core takes the events more slowly than they come"


class TestTheAppStops:
    def test_what_it_had_still_goes_out_and_then_core_is_rid_of_it(
        self,
        its_core: ItsCore,
        make_tiny_app: MakeTinyApp,
        its_log: Callable[[], list[str]],
        caplog: pytest.LogCaptureFixture,
        opened: Opened,
    ) -> None:
        tiny = make_tiny_app()
        tiny.channels.start()
        with _page(its_core.site, tiny, opened) as page:
            for number in range(300):
                tiny.write(f"ship {number}")
            tiny.channels.stop()

            until(lambda: "A web socket of harbour has ended" in caplog.text)
            assert page.events(300)[-1] == log_grew(300)
            assert not tiny.channels.is_open
            tiny.write("behind the end")
            assert page.frame() == ("heartbeat", None)
        # It is no loss.
        assert its_log() == [OPEN]

    def test_a_core_that_takes_nothing_holds_it_up_for_a_short_while_alone(
        self, make_tiny_app: MakeTinyApp, line: Line, opened: Opened
    ) -> None:
        tiny = make_tiny_app(line.url)
        tiny.channels.start()
        opened(tiny)
        line.fall_silent()
        for _ in range(12):
            tiny.channels.send(LOG, "chart", "x" * (MAX_MESSAGE_BYTES // 2))
        began = time.perf_counter()

        tiny.channels.stop(within=0.2)

        assert 0.2 <= time.perf_counter() - began < 1
