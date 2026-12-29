"""The stream of Core's events, over HTTP on Core as it signs in. That none is passed over,
and what a stream says while there is none, is in pilot-platform's own suite."""

import time
from collections.abc import Iterator
from contextlib import contextmanager

import httpx
import pytest
from pilot_platform.events.stream import Event, read
from sqlalchemy import select

from app.database import scoped_session
from app.models import User
from tests.support.people import a_person
from tests.support.signing_core import SigningCore, bearer

EVENTS = "/api/core/events"


def _make(core: SigningCore, handle: str, avatar_slot: int) -> None:
    with scoped_session(core.container):
        core.container.people_service().make(a_person(handle, avatar_slot))


@contextmanager
def _following(core: SigningCore, after: int) -> Iterator[Iterator[str]]:
    """The lines of a stream while it is open. One that says nothing for five seconds
    fails the test."""
    with httpx.stream(
        "GET",
        f"{core.url}{EVENTS}",
        params={"after": after},
        headers=bearer(core.services_token()),
        timeout=5,
    ) as answer:
        assert answer.status_code == 200
        assert answer.headers["Content-Type"].startswith("text/event-stream")
        yield answer.iter_lines()


def _handle(event: Event) -> tuple[int, str, str]:
    return event.id, event.kind, event.data["handle"]


class TestTheStream:
    def test_it_gives_each_event_after_the_number_and_then_each_new_one(
        self, committed_core: SigningCore
    ) -> None:
        _make(committed_core, "ada", 1)
        _make(committed_core, "ben", 2)

        with _following(committed_core, after=1) as lines:
            events = read(lines)
            assert _handle(next(events)) == (2, "person_changed", "ben")

            _make(committed_core, "eve", 3)
            assert _handle(next(events)) == (3, "person_changed", "eve")

            with scoped_session(committed_core.container) as session:
                ada = session.scalars(select(User).where(User.handle == "ada")).one()
                committed_core.container.people_service().change(ada, alarms=False)
            event = next(events)
            assert _handle(event) == (4, "person_changed", "ada")
            assert event.data["alarms"] is False

    def test_an_open_one_ends_at_once_as_core_begins_to_stop(
        self, committed_core: SigningCore
    ) -> None:
        with _following(committed_core, after=0) as lines:
            assert next(lines) == ":"
            began = time.perf_counter()
            committed_core.container.lifecycle_coordinator().shutdown()

            assert [line for line in lines if line] == []

        # Its next sign of life would be at 15 seconds.
        assert time.perf_counter() - began < 3

    def test_one_that_is_asked_for_while_core_stops_ends_as_it_opens(
        self, committed_core: SigningCore
    ) -> None:
        committed_core.container.event_stream_service()
        committed_core.container.lifecycle_coordinator().shutdown()

        with _following(committed_core, after=0) as lines:
            assert [line for line in lines if line] == [":"]


class TestARefusal:
    def test_a_number_that_was_never_given_out(
        self, committed_core: SigningCore
    ) -> None:
        answer = committed_core.browser().get(
            EVENTS,
            query_string={"after": 1},
            headers=bearer(committed_core.services_token()),
        )

        assert answer.status_code == 409
        assert answer.get_json()["code"] == "EVENT_NEVER_GIVEN_OUT"

    @pytest.mark.parametrize(
        "query", [{}, {"after": ""}, {"after": "x"}, {"after": -1}]
    )
    def test_no_number(
        self, signing_core: SigningCore, query: dict[str, object]
    ) -> None:
        answer = signing_core.browser().get(
            EVENTS,
            query_string=query,
            headers=bearer(signing_core.services_token()),
        )

        assert answer.status_code == 400
        assert [each["field"] for each in answer.get_json()["details"]["errors"]] == [
            "after"
        ]
