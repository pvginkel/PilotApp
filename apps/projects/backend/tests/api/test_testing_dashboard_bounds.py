"""/api/projects/testing/dashboard-bounds: the dashboard engine's timeout (F154.5),
set on the running app, for the specs that meet the engine's refusal of a
read; its hold of By's counts after their first fact, for those that see
the task between its progress and its end; a series' events strip held, or
refused alone (F164.6); and the answers' limits, for those that read what the
page says past one (F154.1, F165.1, F165.7)."""

import threading
import time
from collections.abc import Iterator
from dataclasses import asdict
from typing import Any

import pytest
from flask import Flask
from flask.testing import FlaskClient
from sqlalchemy import text

from app.exceptions import QueryRefusedException
from app.services.container import ServiceContainer
from tests.support.dashboard import clock_stopped
from tests.support.supervisor import WAIT_SECONDS

BOUNDS = "/api/projects/testing/dashboard-bounds"
ROWS = "/api/projects/ui/dashboard/rows"
SERIES = "/api/projects/ui/dashboard/series"
STRIP = "/api/projects/ui/dashboard/series/events"
STATE = "t=all&by=project&m=cost.sum"
BY_DAY = "t=all&p=time,day&m=cost.sum"

LIMITS = {
    "points": 2_000,
    "dots": 4_000,
    "items": 2_000,
    "calls": 2_000,
    "batch": 200,
}
"""The answers' limits the app boots with."""

# Shorter than any read takes: each is refused at its start.
NONE_LEFT = 1e-9


@pytest.fixture(autouse=True)
def _booted_bounds(client: FlaskClient) -> Iterator[None]:
    """The session app's engine back as it booted."""
    yield
    assert client.put(BOUNDS, json={}).status_code == 200


def _held(**held: Any) -> dict[str, Any]:
    """What the app says it holds, as it booted but for `held`."""
    return {"hold": False, "strip": None, **LIMITS, **held}


class TestPutDashboardBounds:
    def test_the_reads_from_then_on_take_the_timeout(
        self, client: FlaskClient, container: ServiceContainer
    ) -> None:
        response = client.put(BOUNDS, json={"timeout_seconds": NONE_LEFT})

        assert response.status_code == 200
        assert response.get_json() == _held(timeout_seconds=NONE_LEFT)
        assert container.dashboard_bounds().timeout_seconds == NONE_LEFT
        refused = client.get(ROWS, query_string={"state": STATE})
        assert refused.status_code == 409
        assert refused.get_json()["code"] == "QUERY_TIMEOUT"
        assert "ran past the engine's timeout of 1e-09 s" in refused.get_json()["error"]

    def test_a_timeout_left_out_is_the_one_the_app_booted_with(
        self, client: FlaskClient, container: ServiceContainer
    ) -> None:
        booted = container.app_config().dashboard_statement_timeout_seconds
        client.put(BOUNDS, json={"timeout_seconds": NONE_LEFT})

        response = client.put(BOUNDS, json={})

        assert response.get_json() == _held(timeout_seconds=booted)
        assert container.dashboard_bounds().timeout_seconds == booted
        assert client.get(ROWS, query_string={"state": STATE}).status_code == 200

    def test_held_the_counts_reads_wait_until_another_put_and_every_other_goes_on(
        self, client: FlaskClient, container: ServiceContainer
    ) -> None:
        bounds = container.dashboard_bounds()
        db = container.db_session()

        response = client.put(
            BOUNDS, json={"timeout_seconds": 2 * WAIT_SECONDS, "hold": True}
        )

        assert response.status_code == 200
        assert response.get_json() == _held(timeout_seconds=2 * WAIT_SECONDS, hold=True)
        for path, state in ((ROWS, STATE), (STRIP, BY_DAY)):
            assert client.get(path, query_string={"state": state}).status_code == 200
        # On a clock standing still only the hold uses the deadline up.
        with (
            clock_stopped(),
            pytest.raises(QueryRefusedException) as refused,
            bounds.read(db, time.monotonic() + 0.5, holdable="counts"),
        ):
            pass
        assert refused.value.reason == "timeout"
        client.put(BOUNDS, json={})
        with bounds.read(db, holdable="counts") as read:
            assert read.execute(text("SELECT 1")).scalar_one() == 1

    def test_the_strip_held_waits_alone_and_is_answered_after_another_put(
        self, committed_app: Flask
    ) -> None:
        with committed_app.test_client() as client:
            client.put(BOUNDS, json={"strip": "held"})
            answered: list[int] = []

            def ask() -> None:
                with committed_app.test_client() as other:
                    found = other.get(STRIP, query_string={"state": BY_DAY})
                    answered.append(found.status_code)

            asking = threading.Thread(target=ask)
            asking.start()
            try:
                asking.join(0.5)
                assert answered == []
                for path, state in ((SERIES, BY_DAY), (ROWS, STATE)):
                    found = client.get(path, query_string={"state": state})
                    assert found.status_code == 200
                assert answered == []
            finally:
                assert client.put(BOUNDS, json={}).get_json()["strip"] is None
                asking.join()

        assert answered == [200]

    def test_the_strip_refused_is_refused_alone_until_another_put(
        self, client: FlaskClient
    ) -> None:
        response = client.put(BOUNDS, json={"strip": "refused"})

        assert response.get_json()["strip"] == "refused"
        refused = client.get(STRIP, query_string={"state": BY_DAY})
        assert (refused.status_code, refused.get_json()["code"]) == (
            409,
            "QUERY_TIMEOUT",
        )
        assert client.get(SERIES, query_string={"state": BY_DAY}).status_code == 200
        client.put(BOUNDS, json={})
        assert client.get(STRIP, query_string={"state": BY_DAY}).status_code == 200

    def test_the_answers_limits_are_set_and_given_back(
        self, client: FlaskClient, container: ServiceContainer
    ) -> None:
        limits = container.dashboard_limits()
        low = {"points": 3, "dots": 5, "items": 6, "calls": 4}

        response = client.put(BOUNDS, json=low)

        assert response.status_code == 200
        body = response.get_json()
        assert {name: body[name] for name in LIMITS} == LIMITS | low
        assert asdict(limits) == LIMITS | low
        client.put(BOUNDS, json={"batch": 2})
        assert asdict(limits) == LIMITS | {"batch": 2}
        client.put(BOUNDS, json={})
        assert asdict(limits) == LIMITS

    @pytest.mark.parametrize(
        "body",
        [{"strip": "gone"}, *({name: 0} for name in LIMITS), {"points": "few"}],
        ids=str,
    )
    def test_a_strip_or_a_limit_out_of_shape_is_refused_and_nothing_is_set(
        self,
        client: FlaskClient,
        container: ServiceContainer,
        body: dict[str, object],
    ) -> None:
        response = client.put(BOUNDS, json={"calls": 7} | body)

        assert response.status_code == 400
        assert container.dashboard_limits().calls == 2_000

    @pytest.mark.parametrize("hold", ["one", -1])
    def test_a_hold_not_true_or_false_is_refused(
        self, client: FlaskClient, hold: object
    ) -> None:
        response = client.put(BOUNDS, json={"hold": hold})

        assert response.status_code == 400

    @pytest.mark.parametrize("timeout", [0, -1, "soon"])
    def test_a_timeout_not_above_zero_is_refused(
        self, client: FlaskClient, container: ServiceContainer, timeout: object
    ) -> None:
        booted = container.app_config().dashboard_statement_timeout_seconds

        response = client.put(BOUNDS, json={"timeout_seconds": timeout})

        assert response.status_code == 400
        assert container.dashboard_bounds().timeout_seconds == booted

    def test_it_is_refused_in_production(
        self,
        app: Flask,
        client: FlaskClient,
        container: ServiceContainer,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        booted = container.app_config().dashboard_statement_timeout_seconds
        monkeypatch.setattr(app.container.config(), "flask_env", "production")

        response = client.put(BOUNDS, json={"timeout_seconds": NONE_LEFT})

        assert response.status_code == 400
        monkeypatch.undo()
        assert container.dashboard_bounds().timeout_seconds == booted
