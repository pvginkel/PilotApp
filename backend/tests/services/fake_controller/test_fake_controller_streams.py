"""The fake controller's own surface over HTTP (design 2 §12): its pods, its outage and reset, the fleet stream and the usage reading."""

import json
import socket
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from pydantic import ValidationError
from werkzeug.test import Client

from app.services.fake_controller import FakeController
from tests.services.fake_controller.support import BEARER, _create
from tests.support.usage_answers import usage_answer

NO_READING_YET = {
    "takenAt": None,
    "stale": True,
    "staleReason": "no-reading-yet",
    "windows": [],
    "answer": None,
}


class TestFakeController:
    def test_a_stopped_environment_holds_no_session(self, fake: FakeController) -> None:
        fake.add_environment("env-1", status="running")
        Client(fake).post("/environments/env-1/sessions/headless", headers=BEARER)

        fake.set_status("env-1", "stopped")

        assert fake.sessions("env-1") == []

    def test_a_held_start_stays_starting(
        self, fake: FakeController, http: Client
    ) -> None:
        fake.add_environment("env-1")
        fake.settle_starts("env-1", None)

        response = http.post("/environments/env-1/start", headers=BEARER)

        assert response.status_code == 202
        assert fake.environment("env-1").status == "starting"

    def test_a_start_can_settle_in_error(
        self, fake: FakeController, http: Client
    ) -> None:
        fake.add_environment("env-1")
        fake.settle_starts("env-1", "error")

        http.post("/environments/env-1/start", headers=BEARER)

        assert fake.environment("env-1").status == "error"

    def test_each_new_pod_reports_a_later_start(
        self, fake: FakeController, http: Client
    ) -> None:
        def started_at() -> str | None:
            pod = http.get("/environments/env-1", headers=BEARER).get_json()["pod"]
            return None if pod is None else pod["startedAt"]

        fake.add_environment("env-1")
        assert started_at() is None

        http.post("/environments/env-1/start", headers=BEARER)
        brought_up = started_at()
        fake.restart("env-1")
        fake.set_status("env-1", "running")
        assert started_at() == brought_up

        fake.set_status("env-1", "stopped")
        assert started_at() is None
        fake.set_status("env-1", "running")
        started_again = started_at()
        fake.recreate_pod("env-1")
        fake.set_status("env-1", "running")
        recreated = started_at()

        assert brought_up is not None and started_again is not None
        assert recreated is not None
        assert brought_up < started_again < recreated
        assert recreated.endswith("Z")

    def test_a_recreated_pod_holds_no_session(self, fake: FakeController) -> None:
        fake.add_environment("env-1", status="running")
        Client(fake).post("/environments/env-1/sessions/headless", headers=BEARER)

        fake.recreate_pod("env-1")

        assert fake.sessions("env-1") == []
        assert fake.environment("env-1").status == "starting"

    def test_an_outage_answers_every_call_as_an_ingress_and_still_takes_verbs(
        self, fake: FakeController, http: Client
    ) -> None:
        fake.outage(answer="ingress")

        listing = http.get("/environments", headers=BEARER)
        ready = http.get("/readyz")
        added = http.post("/fake/add-environment", json={"env_id": "env-1"})

        for response in (listing, ready):
            assert response.status_code == 502
            assert response.headers["Content-Type"].startswith("text/html")
            assert "502 Bad Gateway" in response.get_data(as_text=True)
        assert added.status_code == 204
        assert fake.calls == []

    def test_an_outage_with_no_answer_shuts_the_calls_connection(
        self, fake: FakeController, http: Client
    ) -> None:
        class _Connection:
            shut: int | None = None

            def shutdown(self, how: int) -> None:
                self.shut = how

        connection = _Connection()
        fake.outage()

        http.get(
            "/environments",
            headers=BEARER,
            environ_overrides={"werkzeug.socket": connection},
        )

        assert connection.shut == socket.SHUT_RDWR
        assert fake.calls == []

    def test_an_outage_ends_every_open_stream(
        self, fake: FakeController, http: Client
    ) -> None:
        fake.add_environment("env-1")
        response = http.get("/stream", headers=BEARER, buffered=False)
        frames = iter(response.response)
        assert next(frames) == b""
        next(frames)
        next(frames)

        fake.outage(answer="ingress")

        assert list(frames) == []
        response.close()

    def test_answering_again_ends_the_outage(
        self, fake: FakeController, http: Client
    ) -> None:
        fake.outage(answer="ingress")

        fake.outage(on=False)

        assert http.get("/environments", headers=BEARER).status_code == 200

    def test_reset_forgets_everything(self, fake: FakeController, http: Client) -> None:
        fake.add_environment("env-1")
        http.get("/environments", headers=BEARER)
        fake.outage(answer="ingress")
        fake.capped()
        fake.no_limit()
        fake.not_whitelisted("example")
        fake.settle_creates(None)
        fake.exempt_repository("example/Example")
        fake.timer_run("timer-1", "env-1")
        fake.usage(seven_day=0.5)
        fake.repositories(["example/Example"])
        fake.recent_repositories(["example/Example"])
        fake.github_unreachable()

        fake.reset()

        assert fake.calls == []
        assert http.get("/usage", headers=BEARER).get_json() == NO_READING_YET
        recent = http.get("/repos/recent", headers=BEARER)
        assert recent.get_json() == {"items": []}
        search = http.get("/repos?q=example", headers=BEARER)
        assert (search.status_code, search.get_json()) == (200, {"items": []})
        listing = http.get("/environments", headers=BEARER).get_json()
        assert listing == {"items": [], "unprojectable": []}
        assert http.get("/timers", headers=BEARER).get_json() == {"items": []}
        created = _create(http, {"repo": "example/Example"})
        assert created.status_code == 202
        environment = fake.environment(created.get_json()["envId"])
        assert (environment.status, environment.exempt) == ("running", False)

    def test_the_fleet_stream_carries_the_frames_published_on_demand(
        self, fake: FakeController, http: Client
    ) -> None:
        fake.add_environment("env-1")
        response = http.get("/stream", headers=BEARER, buffered=False)
        frames = iter(response.response)
        assert next(frames) == b""
        assert next(frames).startswith(b"event: usage\n")
        seed = next(frames)

        fake.publish_state("env-1")
        fake.set_exempt("env-1", True)
        fake.publish_sessions("env-1")
        published = [next(frames), next(frames), next(frames)]
        fake.close()
        response.close()

        assert seed == b'event: sessions\ndata: {"envId":"env-1","sessions":[]}\n\n'
        state, exempt, sessions = (frame.decode() for frame in published)
        assert state.startswith("event: state\ndata: ")
        environment = json.loads(exempt.removeprefix("event: state\ndata: "))
        assert environment["capabilities"] == {"capacityExempt": {"enabled": True}}
        assert sessions == seed.decode()

    # -- The subscription's usage ---------------------------------------------

    def test_the_usage_route_answers_no_reading_yet_at_the_start(
        self, http: Client
    ) -> None:
        response = http.get("/usage", headers=BEARER)

        assert response.status_code == 200
        assert response.get_json() == NO_READING_YET

    def test_the_usage_route_needs_the_bearer(self, http: Client) -> None:
        assert http.get("/usage").status_code == 401

    def test_a_reading_with_figures_is_served_as_the_controller_writes_it(
        self, fake: FakeController, http: Client
    ) -> None:
        fake.usage(
            five_hour=0.08,
            seven_day=0.77,
            five_hour_resets_at=datetime(2026, 10, 26, 21, tzinfo=UTC),
            seven_day_resets_at=datetime(2026, 10, 29, 10, tzinfo=UTC),
            taken_at=datetime(2026, 10, 26, 19, 51, 20, 500, tzinfo=UTC),
            answer={"seven_day": None, "limits": [{"percent": 12.5}]},
        )

        assert http.get("/usage", headers=BEARER).data == (
            b'{"takenAt":"2026-10-26T19:51:20Z","stale":false,"staleReason":null,'
            b'"windows":[{"window":"five_hour","share":0.08,'
            b'"resetsAt":"2026-10-26T21:00:00Z"},{"window":"seven_day",'
            b'"share":0.77,"resetsAt":"2026-10-29T10:00:00Z"}],'
            b'"answer":{"seven_day":null,"limits":[{"percent":12.5}]}}'
        )

    def test_polls_within_a_second_are_answered_a_second_apart(
        self, fake: FakeController, http: Client
    ) -> None:
        """Two polls' answers are never taken at one time, also where the
        controller restarted or the fake was reset between them."""

        def taken_at() -> datetime:
            fake.usage(seven_day=0.5)
            reading = http.get("/usage", headers=BEARER).get_json()
            return datetime.fromisoformat(reading["takenAt"])

        first, second = taken_at(), taken_at()
        fake.controller_restarted()
        third = taken_at()
        fake.reset()
        fourth = taken_at()

        assert first < second < third < fourth

    def test_a_window_given_no_share_is_left_out(
        self, fake: FakeController, http: Client
    ) -> None:
        fake.usage(five_hour=0.3, seven_day=0.5)

        fake.usage(seven_day=0.6)

        windows = http.get("/usage", headers=BEARER).get_json()["windows"]
        assert [(w["window"], w["share"]) for w in windows] == [("seven_day", 0.6)]

    def test_a_windows_reset_is_its_length_past_the_answer_until_it_moves(
        self, fake: FakeController, http: Client
    ) -> None:
        taken = datetime(2026, 10, 26, 19, 51, 20, tzinfo=UTC)
        fake.usage(five_hour=0.1, seven_day=0.5, taken_at=taken)
        first = _resets(http)

        fake.usage(five_hour=0.2, seven_day=0.6, taken_at=taken + timedelta(hours=1))
        kept = _resets(http)
        fake.usage(
            five_hour=0.0,
            seven_day=0.6,
            five_hour_resets_at=datetime(2026, 10, 27, 2, tzinfo=UTC),
        )

        assert first == {
            "five_hour": "2026-10-27T00:51:20Z",
            "seven_day": "2026-11-02T19:51:20Z",
        }
        assert kept == first
        assert _resets(http) == {**first, "five_hour": "2026-10-27T02:00:00Z"}

    def test_a_windows_reset_outlives_a_controller_restart(
        self, fake: FakeController, http: Client
    ) -> None:
        taken = datetime(2026, 10, 26, 19, tzinfo=UTC)
        fake.usage(five_hour=0.1, seven_day=0.5, taken_at=taken)
        served = _resets(http)

        fake.controller_restarted()
        fake.usage(five_hour=0.2, seven_day=0.6, taken_at=taken + timedelta(hours=1))

        assert _resets(http) == served

    def test_a_window_left_out_resets_anew_when_it_is_back(
        self, fake: FakeController, http: Client
    ) -> None:
        taken = datetime(2026, 10, 26, 19, tzinfo=UTC)
        fake.usage(five_hour=0.3, seven_day=0.5, taken_at=taken)
        fake.usage(seven_day=0.5, taken_at=taken + timedelta(hours=6))

        fake.usage(five_hour=0.1, seven_day=0.5, taken_at=taken + timedelta(hours=7))

        assert _resets(http) == {
            "five_hour": "2026-10-27T07:00:00Z",
            "seven_day": "2026-11-02T19:00:00Z",
        }

    def test_a_stale_reading_keeps_the_last_answers_figures(
        self, fake: FakeController, http: Client
    ) -> None:
        fake.usage(
            seven_day=0.5,
            taken_at=datetime(2026, 10, 26, 19, tzinfo=UTC),
            answer=usage_answer(50),
        )
        answered = http.get("/usage", headers=BEARER).get_json()
        assert answered["answer"] == usage_answer(50)

        fake.usage_stale("token-rejected")

        assert http.get("/usage", headers=BEARER).get_json() == {
            **answered,
            "stale": True,
            "staleReason": "token-rejected",
        }

    def test_an_answer_it_cannot_read_leaves_the_last_figures_beside_it(
        self, fake: FakeController, http: Client
    ) -> None:
        fake.usage(
            seven_day=0.5,
            taken_at=datetime(2026, 10, 26, 19, tzinfo=UTC),
            answer=usage_answer(50),
        )
        answered = http.get("/usage", headers=BEARER).get_json()

        fake.usage_unreadable({"error": "Heron is resting"})
        unread = http.get("/usage", headers=BEARER).get_json()
        fake.usage_stale("rate-limited")

        assert unread == {
            **answered,
            "stale": True,
            "staleReason": "endpoint-error",
            "answer": {"error": "Heron is resting"},
        }
        # The last answer again, whether it could be read or not.
        assert http.get("/usage", headers=BEARER).get_json() == {
            **unread,
            "staleReason": "rate-limited",
        }

    def test_an_answer_it_cannot_read_before_the_first_comes_with_no_figures(
        self, fake: FakeController, http: Client
    ) -> None:
        fake.usage_unreadable({"error": "Heron is resting"})

        assert http.get("/usage", headers=BEARER).get_json() == {
            **NO_READING_YET,
            "staleReason": "endpoint-error",
            "answer": {"error": "Heron is resting"},
        }

    def test_an_answer_with_neither_window_is_a_fresh_reading_of_none(
        self, fake: FakeController, http: Client
    ) -> None:
        answer = {"five_hour": None, "seven_day": None}

        fake.usage(taken_at=datetime(2026, 10, 26, 19, tzinfo=UTC), answer=answer)

        assert http.get("/usage", headers=BEARER).get_json() == {
            "takenAt": "2026-10-26T19:00:00Z",
            "stale": False,
            "staleReason": None,
            "windows": [],
            "answer": answer,
        }

    def test_a_poll_failing_before_the_first_answer_has_no_figures(
        self, fake: FakeController, http: Client
    ) -> None:
        fake.usage_stale("no-credential")

        assert http.get("/usage", headers=BEARER).get_json() == {
            **NO_READING_YET,
            "staleReason": "no-credential",
        }

    def test_usage_stale_takes_no_reason_but_a_failed_polls(
        self, fake: FakeController
    ) -> None:
        with pytest.raises(ValidationError):
            fake.usage_stale("no-reading-yet")

    def test_usage_stale_takes_a_reason_pilot_does_not_know(
        self, fake: FakeController, http: Client
    ) -> None:
        fake.usage_stale("quota-endpoint-moved")

        assert http.get("/usage", headers=BEARER).get_json() == {
            **NO_READING_YET,
            "staleReason": "quota-endpoint-moved",
        }

    def test_other_windows_are_served_after_the_known_ones(
        self, fake: FakeController, http: Client
    ) -> None:
        taken = datetime(2026, 10, 26, 19, tzinfo=UTC)

        fake.usage(seven_day=0.5, other_windows={"seven_day_opus": 0.2}, taken_at=taken)

        windows = http.get("/usage", headers=BEARER).get_json()["windows"]
        assert windows == [
            {"window": "seven_day", "share": 0.5, "resetsAt": "2026-11-02T19:00:00Z"},
            {
                "window": "seven_day_opus",
                "share": 0.2,
                "resetsAt": "2026-11-02T19:00:00Z",
            },
        ]

    def test_a_verb_takes_a_reset_in_utc_alone(self, http: Client) -> None:
        naive = http.post(
            "/fake/usage",
            json={"seven_day": 0.5, "seven_day_resets_at": "2026-10-29T10:00:00"},
        )
        aware = http.post(
            "/fake/usage",
            json={"seven_day": 0.5, "seven_day_resets_at": "2026-10-29T11:00:00+01:00"},
        )

        assert naive.status_code == 422
        assert aware.status_code == 204
        assert _resets(http) == {"seven_day": "2026-10-29T10:00:00Z"}

    def test_the_usage_seed_is_the_fleet_streams_first_frame(
        self, fake: FakeController, http: Client
    ) -> None:
        fake.add_environment("env-1")
        fake.usage(seven_day=0.5, taken_at=datetime(2026, 10, 26, 19, tzinfo=UTC))
        reading = http.get("/usage", headers=BEARER).data
        response = http.get("/stream", headers=BEARER, buffered=False)
        frames = iter(response.response)

        seeded = [next(frames), next(frames), next(frames)]
        fake.close()
        response.close()

        assert seeded[0] == b""
        assert seeded[1] == b"event: usage\ndata: " + reading + b"\n\n"
        assert seeded[2].startswith(b"event: sessions\n")

    def test_every_poll_is_pushed(self, fake: FakeController, http: Client) -> None:
        taken = datetime(2026, 10, 26, 19, tzinfo=UTC)
        response = http.get("/stream", headers=BEARER, buffered=False)
        frames = iter(response.response)
        assert next(frames) == b""
        next(frames)

        fake.usage(seven_day=0.5, taken_at=taken)
        fresh = next(frames)
        fake.usage(seven_day=0.5, taken_at=taken + timedelta(minutes=10))
        unchanged = next(frames)
        fake.usage_stale()
        stale = next(frames)
        fake.usage_stale()
        failing_on = next(frames)
        fake.usage_unreadable({"error": "Heron is resting"})
        unread = next(frames)
        fake.usage(seven_day=0.5, taken_at=taken + timedelta(minutes=20))
        fresh_again = next(frames)
        fake.close()
        response.close()

        assert _usage(fresh)["windows"][0]["share"] == 0.5
        assert _usage(unchanged) == {
            **_usage(fresh),
            "takenAt": "2026-10-26T19:10:00Z",
        }
        assert failing_on == stale
        assert _usage(unread)["answer"] == {"error": "Heron is resting"}
        assert (_usage(stale)["stale"], _usage(stale)["takenAt"]) == (
            True,
            "2026-10-26T19:10:00Z",
        )
        assert _usage(fresh_again)["takenAt"] == "2026-10-26T19:20:00Z"

    def test_the_usage_frame_is_latest_wins_and_goes_first(
        self, fake: FakeController, http: Client
    ) -> None:
        fake.add_environment("env-1")
        response = http.get("/stream", headers=BEARER, buffered=False)
        frames = iter(response.response)
        assert next(frames) == b""
        next(frames)
        next(frames)

        fake.publish_state("env-1")
        fake.usage(seven_day=0.5)
        fake.usage(seven_day=0.6)
        drained = [next(frames), next(frames), next(frames)]
        fake.close()
        response.close()

        assert _usage(drained[0])["windows"][0]["share"] == 0.6
        assert drained[1].startswith(b"event: state\n")
        assert drained[2] == b": keepalive\n\n"

    def test_a_controller_restart_ends_every_stream_and_seeds_no_reading_yet(
        self, fake: FakeController, http: Client
    ) -> None:
        fake.usage(seven_day=0.5)
        response = http.get("/stream", headers=BEARER, buffered=False)
        frames = iter(response.response)
        assert next(frames) == b""
        next(frames)

        fake.controller_restarted()

        assert list(frames) == []
        response.close()
        assert http.get("/usage", headers=BEARER).get_json() == NO_READING_YET
        again = http.get("/stream", headers=BEARER, buffered=False)
        reconnected = iter(again.response)
        assert next(reconnected) == b""
        assert _usage(next(reconnected)) == NO_READING_YET
        fake.close()
        again.close()


def _resets(http: Client) -> dict[str, str]:
    """Each window's `resetsAt` in the reading the route answers."""
    reading = http.get("/usage", headers=BEARER).get_json()
    return {window["window"]: window["resetsAt"] for window in reading["windows"]}


def _usage(frame: bytes) -> Any:
    """The reading a `usage` frame carries."""
    event, _, data = frame.decode().partition("\ndata: ")
    assert event == "event: usage"
    return json.loads(data)
