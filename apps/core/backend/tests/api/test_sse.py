"""A page's stream, by a real connection: whom it is refused, what it says while nothing
happens, and from when on a channel counts. How an event gets to it is in
`test_channels.py`."""

import time
from collections.abc import Callable
from typing import Any

import pytest

from tests.support.channels import STREAM, Site, happened, send
from tests.support.servers import until
from tests.support.signing_core import SigningCore

FEED = "projects/ship-7/feed"
CREW = "projects/ship-7/crew"


class TestTheStream:
    def test_it_says_how_often_it_is_heard_and_is_heard_so(
        self, signed_site: Site
    ) -> None:
        with signed_site.page() as page:
            began = time.perf_counter()

            assert [page.frame() for _ in range(2)] == [("heartbeat", None)] * 2
            assert 1.9 < time.perf_counter() - began < 4

    def test_nothing_on_its_way_keeps_it(self, signing_core: SigningCore) -> None:
        answer = signing_core.signed_in().get(STREAM, query_string={"request_id": "a"})

        assert answer.headers["X-Accel-Buffering"] == "no"
        assert answer.headers["Cache-Control"] == "no-cache"
        answer.close()

    def test_a_channel_of_its_address_counts_once_it_is_ready(
        self, every_site: Site
    ) -> None:
        with every_site.app_socket() as web_socket:
            for number in range(20):
                with every_site.page(FEED, CREW, request_id=f"{number}") as page:
                    send(web_socket, FEED, number)
                    send(web_socket, CREW, number)

                    assert page.events(2) == [
                        happened(FEED, number),
                        happened(CREW, number),
                    ]

    def test_one_with_the_same_id_takes_its_place_with_its_own_channels_alone(
        self, signed_site: Site
    ) -> None:
        with (
            signed_site.app_socket() as web_socket,
            signed_site.page(FEED) as before,
        ):
            assert signed_site.change(add=[CREW]) == (204, None)

            with signed_site.page("projects/other") as page:
                assert before.rest() == []
                for channel in (FEED, CREW, "projects/other"):
                    send(web_socket, channel)

                assert page.event() == happened("projects/other")

    def test_core_has_nothing_left_of_one_whose_page_is_gone(
        self, every_site: Site
    ) -> None:
        pages = every_site.container.sse_connection_manager()
        with every_site.page(FEED):
            assert pages.has_connection("page")

        until(lambda: not pages.has_connection("page"), "the end of the stream")

    def test_nor_of_one_that_was_asked_for_its_head_alone(
        self, signing_core: SigningCore
    ) -> None:
        answer = signing_core.signed_in().head(STREAM, query_string={"request_id": "a"})
        answer.close()

        assert answer.status_code == 200
        assert not signing_core.container.sse_connection_manager().has_connection("a")


class TestARefusal:
    @pytest.mark.parametrize("query", [{}, {"request_id": ""}, {"request_id": "a:b"}])
    def test_an_id_that_is_none(self, signed_site: Site, query: dict[str, Any]) -> None:
        with signed_site.said(query, signed_site.cookies("subject-ada")) as page:
            assert page.frame() == (
                "rejected",
                {"status": 400, "message": "BAD REQUEST"},
            )
            assert page.rest() == []

    def test_nobody_or_somebody_without_the_role(
        self, signed_site: Site, signing_core: SigningCore
    ) -> None:
        reader = signing_core.signed_in(subject="subject-eve", roles=["reader"])
        cookie = reader.get_cookie("access_token")
        assert cookie is not None
        for cookies, status, message in (
            ({}, 401, "UNAUTHORIZED"),
            ({"access_token": "made-up"}, 401, "UNAUTHORIZED"),
            ({"access_token": cookie.value}, 403, "FORBIDDEN"),
        ):
            query = {"request_id": "page", "channel": FEED}
            with signed_site.said(query, cookies) as page:
                assert page.frame() == (
                    "rejected",
                    {"status": status, "message": message},
                )
                assert page.rest() == []
            pages = signed_site.container.sse_connection_manager()
            assert not pages.has_connection("page")

    def test_while_no_sign_in_can_be_checked_it_fails_and_says_nothing_of_the_caller(
        self, make_signing_core: Callable[..., SigningCore]
    ) -> None:
        core = make_signing_core()
        browser = core.browser()
        browser.set_cookie("access_token", "whichever")

        answer = browser.get(STREAM, query_string={"request_id": "a"})

        assert answer.status_code == 503
        assert answer.mimetype == "application/json"


class TestChangeChannels:
    def test_an_added_one_counts_once_it_is_answered(self, every_site: Site) -> None:
        with (
            every_site.app_socket() as web_socket,
            every_site.page(CREW) as page,
        ):
            for number in range(20):
                channel = f"projects/ship-{number}/feed"
                assert every_site.change(add=[channel]) == (204, None)
                send(web_socket, channel, number)

                assert page.event() == happened(channel, number)

    def test_one_call_adds_some_and_takes_some_away(self, signed_site: Site) -> None:
        with (
            signed_site.app_socket() as web_socket,
            signed_site.page("projects/a", "projects/b") as page,
        ):
            dropped = ["projects/a", "projects/c", "projects/never"]

            # One that is in both is there.
            added = ["projects/c", "projects/d"]
            assert signed_site.change(add=added, drop=dropped) == (204, None)
            for channel in "abcd":
                send(web_socket, f"projects/{channel}")

            assert page.events(3) == [happened(f"projects/{each}") for each in "bcd"]

    def test_any_channel_can_be_asked_for(self, signed_site: Site) -> None:
        with signed_site.page("ships/7/feed"):
            assert signed_site.change(add=["core/x", "no slash", "⛵"]) == (204, None)

    def test_a_stream_that_isnt_there_is_a_conflict(self, signed_site: Site) -> None:
        assert signed_site.change(add=[FEED]) == (409, "INVALID_OPERATION")
        with signed_site.page() as page, signed_site.app_socket():
            assert page.rest() == []

            assert signed_site.change(add=[FEED]) == (409, "INVALID_OPERATION")

    def test_nobody_changes_the_stream_of_somebody_else(
        self, signed_site: Site
    ) -> None:
        with (
            signed_site.app_socket() as web_socket,
            signed_site.page(FEED, subject="subject-ada") as page,
        ):
            answer = signed_site.change(add=[CREW], drop=[FEED], subject="subject-ben")

            assert answer == (403, "AUTHORIZATION_FAILED")
            send(web_socket, CREW)
            send(web_socket, FEED)
            assert page.event() == happened(FEED)

    @pytest.mark.parametrize(
        "body",
        [{"add": [FEED]}, {"request_id": "a:b"}, {"request_id": "page", "add": [""]}],
        ids=["no stream", "no id", "no name"],
    )
    def test_a_call_that_says_too_little(
        self, signing_core: SigningCore, body: dict[str, Any]
    ) -> None:
        answer = signing_core.signed_in().post("/api/core/ui/sse/channels", json=body)

        assert answer.status_code == 400
