"""The channels, from an app's backend on its web socket to the pages on their streams, by
real connections. What a stream says of itself, and how its channels change, is in
`test_sse.py`, and what a web socket does on each server in `tests/utils/test_web_socket.py`.
"""

import json
import logging
import time
from functools import partial
from typing import Any

import pytest
from pilot_core_client.channels import MAX_MESSAGE_BYTES
from websockets.exceptions import ConnectionClosed, InvalidStatus
from websockets.frames import Frame, Opcode
from websockets.sync.client import ClientConnection

from app.utils.web_socket import run_web_socket
from tests.support.channels import NOTHING, Site, happened, send
from tests.support.servers import opened_by_hand
from tests.support.signing_core import PROJECTS, SigningCore, bearer, persons_token

FEED = "projects/ship-7/feed"
CREW = "projects/ship-7/crew"


def _refusal(web_socket: ClientConnection) -> dict[str, Any]:
    said: dict[str, Any] = json.loads(web_socket.recv(5))
    return said


class TestAnEventOnItsWay:
    def test_a_page_gets_those_of_its_channels_as_they_were_sent(
        self, every_site: Site
    ) -> None:
        any_json = [
            None,
            0,
            1.5,
            "a ⛵ in\ntwo lines",
            "half of a character: \ud83d",
            [1, [2]],
            {"up_to": 41, "of": {}},
        ]
        with (
            every_site.app_socket() as web_socket,
            every_site.page(FEED, CREW, request_id="one") as one,
            every_site.page(CREW, request_id="another") as another,
        ):
            for data in any_json:
                send(web_socket, FEED, data)
                send(web_socket, "projects/ship-8/feed", "asked for by nobody")
                send(web_socket, CREW, data)

            assert one.events(2 * len(any_json)) == [
                happened(channel, data) for data in any_json for channel in (FEED, CREW)
            ]
            assert another.events(len(any_json)) == [
                happened(CREW, data) for data in any_json
            ]

    def test_some_thousands_are_in_their_order(self, signed_site: Site) -> None:
        with (
            signed_site.app_socket() as web_socket,
            signed_site.page(FEED, CREW) as page,
        ):
            # A page that is a thousand behind is ended, so it is given time.
            for start in range(0, 4000, 500):
                sent = [
                    (CREW if number % 3 else FEED, number)
                    for number in range(start, start + 500)
                ]
                for channel, number in sent:
                    send(web_socket, channel, number)
                assert page.events(500) == [happened(*each) for each in sent]

    def test_one_that_no_page_has_asked_for_is_gone(self, signed_site: Site) -> None:
        with signed_site.app_socket() as web_socket:
            send(web_socket, FEED, "before the page")
            send(web_socket, "nobody's", "to know that Core has read the other")
            _refusal(web_socket)

            with signed_site.page(FEED) as page:
                send(web_socket, FEED, "behind it")

                assert page.event() == happened(FEED, "behind it")

    def test_a_field_that_core_doesnt_know_is_passed_over(
        self, signed_site: Site
    ) -> None:
        with (
            signed_site.app_socket() as web_socket,
            signed_site.page(FEED) as page,
        ):
            event = {"channel": FEED, "name": "happened", "data": 1, "sent_at": "now"}
            web_socket.send(json.dumps(event))

            assert page.event() == happened(FEED, 1)


class TestAnEventThatIsDropped:
    @pytest.mark.parametrize(
        "channel",
        [
            "ships/7/feed",
            "projects-old/feed",
            "core/conditions",
            "projects",
            "projects/",
            "",
            "ships/half of a character: \ud83d",
        ],
    )
    def test_one_on_a_channel_that_isnt_the_apps(
        self, signed_site: Site, channel: str, caplog: pytest.LogCaptureFixture
    ) -> None:
        # No address of a page's can have the last two.
        asked = [each for each in (channel, FEED) if each and each.isprintable()]
        with (
            signed_site.app_socket() as web_socket,
            signed_site.page(*asked) as page,
        ):
            send(web_socket, channel, "a secret")
            send(web_socket, FEED, "the next one")

            why = "The name of a channel of projects begins with projects/ and goes on behind it"
            assert _refusal(web_socket) == {"refused": why, "channel": channel}
            assert page.event() == happened(FEED, "the next one")
        assert f"Dropped an event of projects on the channel {channel!r}: {why}" in (
            _warnings(caplog)
        )
        assert "a secret" not in caplog.text

    @pytest.mark.parametrize(
        ("message", "why", "channel"),
        [
            ("ahoy", "can't be read as JSON: Expecting value", None),
            (
                f'{{"channel": "{FEED}", "name": "happened", "data": NaN}}',
                "can't be read as JSON: NaN is no JSON",
                None,
            ),
            ("[" * 200_000, "can't be read as JSON: maximum recursion depth", None),
            ("[]", "is no event: all of it: ", None),
            (f'{{"channel": "{FEED}", "data": 1}}', "name: Field required", FEED),
            (f'{{"channel": "{FEED}", "name": "x"}}', "data: Field required", FEED),
            ('{"channel": 7, "name": "x", "data": 1}', "channel: Input should be", None),
            ('{"name": "x", "data": 1}', "is no event: channel: Field required", None),
        ],
    )  # fmt: skip
    def test_one_that_cant_be_read(
        self, signed_site: Site, message: str, why: str, channel: str | None
    ) -> None:
        with (
            signed_site.app_socket() as web_socket,
            signed_site.page(FEED) as page,
        ):
            web_socket.send(message)
            send(web_socket, FEED, "the next one")

            said = _refusal(web_socket)
            assert why in said.pop("refused")
            assert said == ({} if channel is None else {"channel": channel})
            assert page.event() == happened(FEED, "the next one")

    def test_a_message_over_the_limit_ends_the_web_socket(
        self, signed_site: Site
    ) -> None:
        around = len(json.dumps({"channel": FEED, "name": "happened", "data": ""}))
        largest = "x" * (MAX_MESSAGE_BYTES - around)
        with (
            signed_site.app_socket(compression=None) as web_socket,
            signed_site.page(FEED) as page,
        ):
            send(web_socket, FEED, largest)
            assert page.event() == happened(FEED, largest)

            send(web_socket, FEED, largest + "x")

            with pytest.raises(ConnectionClosed):
                web_socket.recv(5)
            assert web_socket.close_code == 1009


class TestWhoSends:
    def test_an_app_does_by_its_own_client_and_nobody_else(
        self, signed_site: Site, signing_core: SigningCore
    ) -> None:
        its_own = bearer(signing_core.services_token(client=PROJECTS))
        others = bearer(signing_core.services_token(client="the-ferry"))
        without_the_role = bearer(signing_core.services_token([], client=PROJECTS))
        a_person = bearer(persons_token(signing_core.signed_in()))

        with signed_site.page(FEED) as page:
            for app, headers, status in (
                ("projects", {}, 401),
                ("projects", others, 403),
                ("projects", without_the_role, 403),
                ("projects", a_person, 403),
                ("core", its_own, 403),
                ("ships", its_own, 404),
            ):
                with pytest.raises(InvalidStatus) as refused:
                    with signed_site.app_socket(app=app, headers=headers):
                        pass
                assert refused.value.response.status_code == status

            # No page has to read its data again for any of them.
            assert page.frame() == ("heartbeat", None)


class TestAWebSocketThatOpens:
    def test_every_stream_ends_before_an_event_of_it_is_handed_on(
        self, every_site: Site
    ) -> None:
        with (
            every_site.page(FEED, request_id="one") as one,
            every_site.page(FEED, request_id="another", subject="subject-ben") as other,
            every_site.app_socket(at_once=True) as web_socket,
        ):
            send(web_socket, FEED, "at once")
            assert (one.rest(), other.rest()) == ([], [])

            with every_site.page(FEED, request_id="one") as again:
                send(web_socket, FEED, "to the page that is back")

                assert again.event() == happened(FEED, "to the page that is back")

    def test_a_second_one_of_the_same_app_is_as_good(self, signed_site: Site) -> None:
        with signed_site.app_socket() as first:
            with signed_site.page(FEED) as page, signed_site.app_socket() as second:
                assert page.rest() == []

                with signed_site.page(FEED) as again:
                    send(first, FEED, "by the first")
                    assert again.event() == happened(FEED, "by the first")
                    send(second, FEED, "by the second")
                    assert again.event() == happened(FEED, "by the second")
                    # One that ends takes nothing from a page.
                    second.close()
                    send(first, FEED, "by the first still")
                    assert again.event() == happened(FEED, "by the first still")


class TestWhileTheyWait:
    def test_neither_holds_a_connection_of_the_database(self, every_site: Site) -> None:
        with (
            every_site.app_socket() as web_socket,
            every_site.page(FEED) as page,
        ):
            send(web_socket, FEED)
            page.event()

            assert every_site.container.engine().pool.checkedout() == 0  # type: ignore[attr-defined]


class TestCoresStop:
    def test_each_is_told_to_go_away_and_the_pages_streams_end(
        self, every_site: Site
    ) -> None:
        with (
            every_site.app_socket() as one,
            every_site.app_socket() as another,
            every_site.page(FEED) as page,
        ):
            began = time.perf_counter()
            every_site.container.lifecycle_coordinator().shutdown()

            assert time.perf_counter() - began < 3
            assert page.rest() == []
            for web_socket in (one, another):
                with pytest.raises(ConnectionClosed):
                    web_socket.recv(5)
                assert web_socket.close_code == 1001

    def test_those_whose_app_answers_nothing_dont_hold_it_up(
        self, signed_site: Site, signing_core: SigningCore, monkeypatch: Any
    ) -> None:
        monkeypatch.setattr(
            "app.api.channels.run_web_socket",
            partial(run_web_socket, close_seconds=0.5),
        )
        token = bearer(signing_core.services_token(client=PROJECTS))
        address = f"{signed_site.url}/api/core/apps/projects/channels"
        lines = [opened_by_hand(address, token) for _ in range(5)]
        for line in lines:
            line.sendall(Frame(Opcode.TEXT, NOTHING.encode()).serialize(mask=True))
            assert b"refused" in line.recv(4096)
        with signed_site.page(FEED) as page:
            began = time.perf_counter()
            signed_site.container.lifecycle_coordinator().shutdown()

            # It waits for them, and for all of them at once.
            assert 0.5 <= time.perf_counter() - began < 2
            assert page.rest() == []
        for line in lines:
            line.close()

    def test_one_that_opens_meanwhile_is_told_so_at_once(
        self, signed_site: Site
    ) -> None:
        signed_site.container.channels_service()
        signed_site.container.lifecycle_coordinator().shutdown()

        with signed_site.app_socket(at_once=True) as web_socket:
            with pytest.raises(ConnectionClosed):
                web_socket.recv(5)

        assert web_socket.close_code == 1001


def _warnings(caplog: pytest.LogCaptureFixture) -> list[str]:
    return [
        record.getMessage()
        for record in caplog.records
        if record.levelno == logging.WARNING
    ]
