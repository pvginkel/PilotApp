"""A route's web socket, on the server that a stage runs and on Flask's own. The route is
one of the test's, on the whole of Core."""

import gc
import inspect
import logging
import os
import socket
import struct
import threading
import time
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager, suppress
from typing import Any

import httpx
import pytest
from flask import Flask, request
from flask.typing import ResponseReturnValue
from websockets.exceptions import ConnectionClosed, InvalidStatus
from websockets.frames import Frame, Opcode
from websockets.sync.client import ClientConnection, connect
from websockets.sync.connection import Connection

from app.app_config import AppSettings
from app.config import Settings
from app.exceptions import AuthenticationException
from app.utils.web_socket import run_web_socket
from tests.conftest_infrastructure import _app_on
from tests.support.servers import KEY, SERVERS, THREADS, opened_by_hand, until

MAX_SIZE = 300_000

A_LOT = 60
"""How many messages of that size are more than what is on its way can be."""

GOOD = {"Authorization": "Bearer good"}


class Site:
    """Core at an address of its own, with a web socket that says back what it is told."""

    def __init__(self, url: str) -> None:
        self.url = url
        self.at_rest = _held()

    @contextmanager
    def talk(self, path: str = "/talk", **other: Any) -> Iterator[ClientConnection]:
        with connect(
            self.url.replace("http://", "ws://") + path,
            additional_headers=GOOD,
            proxy=None,
            **other,
        ) as web_socket:
            yield web_socket

    def get(self, path: str, headers: dict[str, str] | None = None) -> httpx.Response:
        return httpx.get(self.url + path, headers=headers, timeout=10)

    def answers_and_has_all_back(self) -> None:
        """The server answers as many calls at once as it has threads, and nothing of a web
        socket is left: no thread of its own, and no open file."""
        with ThreadPoolExecutor(THREADS) as callers:
            answers = list(callers.map(self.get, ["/all-at-once"] * THREADS))
        assert [answer.text for answer in answers] == ["here"] * THREADS

        def is_left() -> bool:
            threads, files, selectors = _held()
            threads_at_rest, files_at_rest, selectors_at_rest = self.at_rest
            if threads - threads_at_rest or files > files_at_rest:
                return True
            if selectors <= selectors_at_rest:
                return False
            # Flask's own server reads what is left on a line behind its answer, with a
            # selector that it leaves open where that read fails, as on a line that the
            # other side reset. Nothing has it any more, and the collector closes it.
            gc.collect()
            return _held()[2] > selectors_at_rest

        until(lambda: not is_left(), "the end of all that a web socket had")


def _held() -> tuple[set[threading.Thread], int, int]:
    """The threads, the open files that are no selector, and the selectors."""
    names = os.listdir("/proc/self/fd")
    selectors = 0
    for name in names:
        # The one that the list was read through is closed by now.
        with suppress(FileNotFoundError):
            selectors += (
                os.readlink(f"/proc/self/fd/{name}") == "anon_inode:[eventpoll]"
            )
    return set(threading.enumerate()), len(names) - selectors, selectors


def _say_back(web_socket: Connection) -> None:
    for said in web_socket:
        match said:
            case "leave":
                return
            case "go away":
                web_socket.close(1001, "as you ask")
            case "a lot":
                for _ in range(A_LOT):
                    web_socket.send("x" * MAX_SIZE)
            case "fail":
                raise RuntimeError("the route's own")
            case _:
                web_socket.send(f"you said {said!s}")


@pytest.fixture
def own_app(
    app: Flask, test_settings: Settings, test_app_settings: AppSettings
) -> Iterator[Flask]:
    database_url = app.config["SQLALCHEMY_DATABASE_URI"]
    with _app_on(database_url, test_settings, test_app_settings) as own_app:
        together = threading.Barrier(THREADS, timeout=10)

        @own_app.get("/talk", websocket=True)
        def talk() -> ResponseReturnValue:
            if request.headers.get("Authorization") != "Bearer good":
                raise AuthenticationException("No valid token")
            patience = request.args.get("patience", 10, float)
            return run_web_socket(
                _say_back,
                max_size=MAX_SIZE,
                ping_seconds=patience,
                close_seconds=patience,
            )

        @own_app.get("/all-at-once")
        def all_at_once() -> ResponseReturnValue:
            together.wait()
            return "here"

        yield own_app


@pytest.fixture(params=SERVERS)
def site(request: pytest.FixtureRequest, own_app: Flask) -> Iterator[Site]:
    with SERVERS[request.param](own_app) as url:
        yield Site(url)


def test_the_ping_that_a_route_gets() -> None:
    """The other tests give their own. The page server cuts a line on which nothing was said
    for 60 seconds."""
    given = inspect.signature(run_web_socket).parameters

    assert given["ping_seconds"].default == 20


class TestRunWebSocket:
    def test_messages_go_both_ways_in_their_order(self, site: Site) -> None:
        with site.talk() as web_socket:
            told = [f"{number}" for number in range(2000)]
            teller = threading.Thread(target=lambda: [*map(web_socket.send, told)])
            teller.start()

            assert [web_socket.recv(10) for _ in told] == [
                f"you said {each}" for each in told
            ]
            teller.join()
            # As large as they come, and more than either side reads at once.
            web_socket.send("x" * MAX_SIZE)
            assert web_socket.recv(10) == "you said " + "x" * MAX_SIZE

        site.answers_and_has_all_back()

    def test_the_route_waits_for_the_other_side_to_read(self, site: Site) -> None:
        with site.talk(max_queue=1) as web_socket:
            web_socket.send("a lot")

            for _ in range(A_LOT):
                assert len(web_socket.recv(10)) == MAX_SIZE

        site.answers_and_has_all_back()

    def test_it_stays_open_while_nothing_is_said(self, site: Site) -> None:
        with site.talk("/talk?patience=0.5", ping_interval=None) as web_socket:
            with pytest.raises(TimeoutError):
                web_socket.recv(1.5)

            web_socket.send("still here")
            assert web_socket.recv(10) == "you said still here"

        site.answers_and_has_all_back()

    def test_several_are_open_at_once_beside_other_calls(self, site: Site) -> None:
        with site.talk() as one, site.talk() as another, site.talk() as third:
            for number, web_socket in enumerate((one, another, third)):
                web_socket.send(f"{number}")

            assert site.get("/health/healthz").status_code == 200
            assert [each.recv(10) for each in (third, another, one)] == [
                "you said 2",
                "you said 1",
                "you said 0",
            ]
            another.close()
            one.send("again")
            assert one.recv(10) == "you said again"

        site.answers_and_has_all_back()

    def test_a_refusal_before_it_opens_is_a_plain_answer(self, site: Site) -> None:
        with pytest.raises(InvalidStatus) as refused:
            connect(site.url.replace("http://", "ws://") + "/talk", proxy=None)

        assert refused.value.response.status_code == 401
        assert b'"No valid token"' in refused.value.response.body
        site.answers_and_has_all_back()

    @pytest.mark.parametrize(
        ("given", "why"),
        [
            ({"Sec-WebSocket-Key": KEY}, "missing Sec-WebSocket-Version header"),
            ({"Sec-WebSocket-Version": "13"}, "missing Sec-WebSocket-Key header"),
        ],
    )
    def test_a_request_that_no_web_socket_can_follow_is_refused(
        self, site: Site, given: dict[str, str], why: str
    ) -> None:
        answer = site.get(
            "/talk",
            {
                **GOOD,
                "Connection": "Upgrade",
                "Upgrade": "websocket",
                **given,
            },
        )

        assert answer.status_code == 400
        assert why in answer.json()["error"]
        site.answers_and_has_all_back()

    def test_the_other_side_ends_it(self, site: Site) -> None:
        with site.talk() as web_socket:
            web_socket.close(1000, "that was all")

            assert web_socket.close_code == 1000
        site.answers_and_has_all_back()

    @pytest.mark.parametrize(
        ("asked", "code", "reason"),
        [("leave", 1000, ""), ("go away", 1001, "as you ask"), ("fail", 1011, "")],
    )
    def test_the_route_ends_it(
        self,
        site: Site,
        asked: str,
        code: int,
        reason: str,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        with site.talk() as web_socket:
            web_socket.send(asked)

            with pytest.raises(ConnectionClosed):
                web_socket.recv(10)
            assert (web_socket.close_code, web_socket.close_reason) == (code, reason)
        site.answers_and_has_all_back()
        failed = ["Unhandled exception: the route's own"] if asked == "fail" else []
        assert _errors(caplog) == failed

    def test_a_message_over_the_limit_ends_it(self, site: Site) -> None:
        with site.talk() as web_socket:
            web_socket.send("x" * (MAX_SIZE + 1))

            with pytest.raises(ConnectionClosed):
                web_socket.recv(10)
            assert web_socket.close_code == 1009
        site.answers_and_has_all_back()

    @pytest.mark.parametrize("cut", ["closed", "reset"])
    def test_the_other_side_is_gone_without_a_word(
        self, site: Site, cut: str, caplog: pytest.LogCaptureFixture
    ) -> None:
        line = _opened_by_hand(site)

        if cut == "reset":
            line.setsockopt(
                socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("ii", 1, 0)
            )
        line.close()

        site.answers_and_has_all_back()
        assert _errors(caplog) == []

    def test_the_other_side_that_answers_no_ping_is_given_up(self, site: Site) -> None:
        with _opened_by_hand(site, "/talk?patience=0.2") as line:
            said = b""
            while more := line.recv(4096):
                said += more

        assert said.endswith(b"keepalive ping timeout")
        site.answers_and_has_all_back()

    def test_the_other_side_that_only_talks_on_is_cut_off(self, site: Site) -> None:
        with (
            _opened_by_hand(site, "/talk?patience=0.2") as line,
            pytest.raises(ConnectionError),
        ):
            for _ in range(500):
                line.sendall(Frame(Opcode.TEXT, b"but").serialize(mask=True))
                time.sleep(0.005)

        site.answers_and_has_all_back()


def _errors(caplog: pytest.LogCaptureFixture) -> list[str]:
    return [
        record.getMessage()
        for record in caplog.records
        if record.levelno >= logging.ERROR
    ]


def _opened_by_hand(site: Site, path: str = "/talk") -> socket.socket:
    return opened_by_hand(site.url + path, GOOD)
