"""The outage of the pages' streams, which the browser suites have Core make."""

import httpx
import pytest

from tests.support.channels import STREAM, Site, happened, send

OUTAGE = "/api/core/testing/sse/outage"
FEED = "projects/ship-7/feed"


def _start(site: Site, *, silent: bool) -> None:
    answer = httpx.post(site.url + OUTAGE, json={"silent": silent})
    assert answer.status_code == 204


def _end(site: Site) -> None:
    assert httpx.delete(site.url + OUTAGE).status_code == 204


def _asks_for_a_stream(site: Site) -> int:
    with httpx.stream(
        "GET",
        site.url + STREAM,
        params={"request_id": "another"},
        cookies=site.cookies("subject-ada"),
    ) as answer:
        return answer.status_code


def test_the_open_ones_end_and_nobody_gets_another_until_it_is_over(
    signed_site: Site,
) -> None:
    with signed_site.page(FEED) as page:
        _start(signed_site, silent=False)

        assert page.rest() == []
        assert _asks_for_a_stream(signed_site) == 503

    _end(signed_site)
    with signed_site.app_socket() as web_socket, signed_site.page(FEED) as page:
        send(web_socket, FEED)
        assert page.event() == happened(FEED)


def test_a_silent_one_leaves_them_open_and_they_say_nothing_not_even_their_end(
    signed_site: Site,
) -> None:
    with signed_site.page(FEED) as page:
        _start(signed_site, silent=True)
        try:
            assert _asks_for_a_stream(signed_site) == 503
            # Core ends every stream as an app's web socket opens, and has it no longer.
            with signed_site.app_socket():
                assert signed_site.change(add=[FEED]) == (409, "INVALID_OPERATION")
                # Core's heartbeat is a second here, and a read waits for five.
                with pytest.raises(httpx.ReadTimeout):
                    page.frame()
        finally:
            _end(signed_site)
