"""The fleet stream through the client's half that is Agents', against the fake over real
HTTP and SSE (design 2 §12, §14)."""

import json
import threading
import traceback
from datetime import UTC, datetime

import pytest

from app.agents.controller_fleet_stream import (
    GoneFrame,
    SessionsFrame,
    StateFrame,
    UsageFrame,
)
from app.agents.controller_shapes import (
    ControllerEnvironment,
    ControllerUsageReading,
    ControllerUsageWindow,
    ReportedUsageWindow,
    SessionView,
)
from app.core_exceptions import ExternalServiceException
from app.services.controller_outage import ControllerOutage
from app.services.controller_session_shapes import (
    HeadlessCreateRequest,
)
from app.services.health_service import HealthService
from tests.support.controller_answers import ENV, ENVIRONMENT, scripted
from tests.support.fake_controller import (
    ControllerClient,
    ServedFakeController,
    client_at,
)
from tests.support.usage_answers import usage_answer


class TestControllerFleetStream:
    def test_the_fleet_stream_seeds_each_environments_sessions(
        self,
        running: ServedFakeController,
        controller_client: ControllerClient,
        session_name: str,
    ) -> None:
        running.add_environment("env-2")

        with controller_client.environments.open_fleet_stream() as stream:
            frames = iter(stream)
            usage = next(frames)
            seeded = [next(frames), next(frames)]

        assert isinstance(usage, UsageFrame)
        assert [(f.env_id, [s.name for s in f.sessions]) for f in seeded] == [  # type: ignore[union-attr]
            (ENV, [session_name]),
            ("env-2", []),
        ]

    def test_the_fleet_stream_carries_state_sessions_and_gone(
        self, fake_controller: ServedFakeController, controller_client: ControllerClient
    ) -> None:
        with controller_client.environments.open_fleet_stream() as stream:
            frames = iter(stream)
            assert isinstance(next(frames), UsageFrame)
            fake_controller.add_environment(ENV, exempt=True)
            added = next(frames)
            controller_client.environments.start_environment(ENV)
            starting, running = next(frames), next(frames)
            controller_client.sessions.create_headless_session(
                ENV, HeadlessCreateRequest()
            )
            sessions = next(frames)
            fake_controller.remove_environment(ENV)
            swept, gone = next(frames), next(frames)

        assert isinstance(added, StateFrame) and added.environment.exempt is True
        assert added.environment.mode == "normal"
        assert added.environment.last_env_activity is None
        assert [starting.environment.status, running.environment.status] == [  # type: ignore[union-attr]
            "starting",
            "running",
        ]
        assert isinstance(sessions, SessionsFrame)
        assert [s.name for s in sessions.sessions] == ["claude-1"]
        assert swept == SessionsFrame(ENV, ())
        assert gone == GoneFrame(ENV)

    def test_the_fleet_stream_gives_a_status_pilot_does_not_know_as_reported(
        self, running: ServedFakeController, controller_client: ControllerClient
    ) -> None:
        with controller_client.environments.open_fleet_stream() as stream:
            frames = iter(stream)
            assert isinstance(next(frames), UsageFrame)
            assert isinstance(next(frames), SessionsFrame)
            running.serve_status(ENV, "hibernating")
            unknown = next(frames)
            running.serve_status(ENV, None)
            known = next(frames)

        assert isinstance(unknown, StateFrame) and isinstance(known, StateFrame)
        assert not isinstance(unknown.environment, ControllerEnvironment)
        assert (unknown.environment.env_id, unknown.environment.status) == (
            ENV,
            "hibernating",
        )
        assert isinstance(known.environment, ControllerEnvironment)
        assert known.environment.status == "running"

    def test_the_fleet_stream_gives_a_session_pilot_does_not_know_as_reported(
        self,
        running: ServedFakeController,
        controller_client: ControllerClient,
        session_name: str,
    ) -> None:
        with controller_client.environments.open_fleet_stream() as stream:
            frames = iter(stream)
            assert isinstance(next(frames), UsageFrame)
            assert isinstance(next(frames), SessionsFrame)
            running.serve_session(ENV, session_name, state="parked")
            parked = next(frames)
            running.serve_session(ENV, session_name, mode="scheduled")
            scheduled = next(frames)

        assert isinstance(parked, SessionsFrame) and isinstance(
            scheduled, SessionsFrame
        )
        [parked_view], [scheduled_view] = parked.sessions, scheduled.sessions
        assert not isinstance(parked_view, SessionView)
        assert not isinstance(scheduled_view, SessionView)
        assert (parked_view.name, parked_view.state, parked_view.mode) == (
            session_name,
            "parked",
            "headless",
        )
        assert (scheduled_view.state, scheduled_view.mode) == ("running", "scheduled")

    @pytest.mark.parametrize("status", ["running", "hibernating"])
    def test_a_state_frame_of_another_shape_fails_the_stream(
        self, health_service: HealthService, status: str
    ) -> None:
        body = [
            b"event: state\ndata: "
            + json.dumps({"envId": ENV, "status": status}).encode()
            + b"\n\n"
        ]
        with scripted("200 OK", [("Content-Type", "text/event-stream")], body) as url:
            client = client_at(url, "t", health_service, ControllerOutage())
            with client.environments.open_fleet_stream() as stream:
                with pytest.raises(ExternalServiceException) as caught:
                    next(iter(stream))

        assert caught.value.cause.startswith("the controller's answer does not parse")

    def test_the_fleet_stream_carries_a_create_rename_reset_and_delete(
        self, fake_controller: ServedFakeController, controller_client: ControllerClient
    ) -> None:
        with controller_client.environments.open_fleet_stream() as stream:
            frames = iter(stream)
            assert isinstance(next(frames), UsageFrame)
            env_id = controller_client.environments.create_environment(
                "example/Example"
            ).env_id
            created = [next(frames), next(frames)]
            controller_client.environments.rename_environment(env_id, "example")
            renamed = next(frames)
            controller_client.environments.stop_environment(env_id)
            stopped = [next(frames), next(frames)]
            controller_client.environments.reset_environment(env_id)
            reset = [next(frames), next(frames)]
            controller_client.environments.delete_environment(env_id)
            deleting, gone = next(frames), next(frames)

        states = [*created, *stopped, *reset, deleting]
        assert [f.environment.status for f in states] == [  # type: ignore[union-attr]
            "provisioning",
            "running",
            "stopping",
            "stopped",
            "starting",
            "running",
            "deleting",
        ]
        assert isinstance(renamed, StateFrame) and renamed.environment.name == "example"
        assert gone == GoneFrame(env_id)

    def test_the_fleet_stream_skips_the_channels_pilot_does_not_read(
        self, health_service: HealthService
    ) -> None:
        environment = ENVIRONMENT
        body = [
            b": keepalive\n\n",
            b'event: notification\nid: 7\ndata: {"envId":"x","message":"hi"}\n\n',
            b'event: enrollment\ndata: {"requestId":"secret"}\n\n',
            b'event: timer-gone\ndata: {"timerId":"t"}\n\n',
            b"event: state\ndata: " + json.dumps(environment).encode() + b"\n\n",
        ]
        with scripted("200 OK", [("Content-Type", "text/event-stream")], body) as url:
            client = client_at(url, "t", health_service, ControllerOutage())
            with client.environments.open_fleet_stream() as stream:
                frames = iter(stream)
                frame = next(frames)
                with pytest.raises(ExternalServiceException) as caught:
                    next(frames)

        assert isinstance(frame, StateFrame) and frame.environment.env_id == ENV
        assert caught.value.cause == "the controller ended the stream"

    def test_the_fleet_streams_first_frame_is_the_usage_reading(
        self, fake_controller: ServedFakeController, controller_client: ControllerClient
    ) -> None:
        fake_controller.add_environment(ENV)
        fake_controller.usage(
            five_hour=0.08,
            seven_day=1.02,
            five_hour_resets_at=datetime(2026, 10, 26, 21, tzinfo=UTC),
            seven_day_resets_at=datetime(2026, 10, 29, 10, tzinfo=UTC),
            taken_at=datetime(2026, 10, 26, 19, 51, 20, tzinfo=UTC),
            answer=usage_answer(102),
        )

        with controller_client.environments.open_fleet_stream() as stream:
            frames = iter(stream)
            usage, sessions = next(frames), next(frames)

        assert usage == UsageFrame(
            ControllerUsageReading(
                taken_at=datetime(2026, 10, 26, 19, 51, 20, tzinfo=UTC),
                stale=False,
                stale_reason=None,
                windows=[
                    ControllerUsageWindow(
                        window="five_hour",
                        share=0.08,
                        resets_at=datetime(2026, 10, 26, 21, tzinfo=UTC),
                    ),
                    ControllerUsageWindow(
                        window="seven_day",
                        share=1.02,
                        resets_at=datetime(2026, 10, 29, 10, tzinfo=UTC),
                    ),
                ],
                answer=usage_answer(102),
            )
        )
        assert sessions == SessionsFrame(ENV, ())
        assert "GET /usage" not in fake_controller.calls

    def test_the_fleet_stream_carries_the_usage_reading_of_each_poll(
        self, fake_controller: ServedFakeController, controller_client: ControllerClient
    ) -> None:
        with controller_client.environments.open_fleet_stream() as stream:
            frames = iter(stream)
            seed = next(frames)
            fake_controller.usage(seven_day=0.4)
            fresh = next(frames)
            fake_controller.usage_stale("rate-limited")
            stale = next(frames)
            fake_controller.usage_stale("rate-limited")
            again = next(frames)

        assert seed == UsageFrame(
            ControllerUsageReading(
                taken_at=None, stale=True, stale_reason="no-reading-yet", windows=[]
            )
        )
        assert isinstance(fresh, UsageFrame) and isinstance(stale, UsageFrame)
        assert [w.window for w in fresh.reading.windows] == ["seven_day"]
        assert (stale.reading.stale, stale.reading.stale_reason) == (
            True,
            "rate-limited",
        )
        assert stale.reading.taken_at == fresh.reading.taken_at
        assert stale.reading.windows == fresh.reading.windows
        assert again == stale

    def test_a_usage_frame_without_the_answer_reads_as_none_came(
        self, health_service: HealthService
    ) -> None:
        """A controller from before it sent one."""
        body = [
            b'event: usage\ndata: {"takenAt":null,"stale":true,'
            b'"staleReason":"no-reading-yet","windows":[]}\n\n'
        ]
        with scripted("200 OK", [("Content-Type", "text/event-stream")], body) as url:
            client = client_at(url, "t", health_service, ControllerOutage())
            with client.environments.open_fleet_stream() as stream:
                usage = next(iter(stream))

        assert isinstance(usage, UsageFrame)
        assert usage.reading.answer is None

    @pytest.mark.parametrize(
        "other",
        [{}, {"stale": False, "answer": ["Heron 12.75"]}],
        ids=["a field missing", "the answer no object"],
    )
    def test_the_error_of_a_usage_frame_that_does_not_parse_shows_nothing_of_it(
        self, health_service: HealthService, other: dict[str, object]
    ) -> None:
        """The answer holds what the subscription spends, and the fleet
        consumer's loop logs the error."""
        reading: dict[str, object] = {
            "takenAt": "2026-10-26T19:00:00Z",
            "staleReason": None,
            "windows": [],
            "answer": {"spent": "Heron 12.75"},
            **other,
        }
        body = [b"event: usage\ndata: " + json.dumps(reading).encode() + b"\n\n"]
        with scripted("200 OK", [("Content-Type", "text/event-stream")], body) as url:
            client = client_at(url, "t", health_service, ControllerOutage())
            with client.environments.open_fleet_stream() as stream:
                with pytest.raises(ExternalServiceException) as caught:
                    next(iter(stream))

        logged = "".join(traceback.format_exception(caught.value))
        assert "the controller's answer does not parse" in logged
        assert "12.75" not in logged

    def test_a_usage_frame_reads_a_stale_reason_and_a_window_pilot_does_not_know(
        self, fake_controller: ServedFakeController, controller_client: ControllerClient
    ) -> None:
        resets_at = datetime(2026, 10, 29, 10, tzinfo=UTC)
        fake_controller.usage(
            seven_day=0.4,
            seven_day_resets_at=resets_at,
            other_windows={"seven_day_opus": 0.2},
            taken_at=datetime(2026, 10, 26, 19, tzinfo=UTC),
        )
        fake_controller.usage_stale("quota-endpoint-moved")

        with controller_client.environments.open_fleet_stream() as stream:
            usage = next(iter(stream))

        assert isinstance(usage, UsageFrame)
        assert usage.reading.stale_reason == "quota-endpoint-moved"
        week, opus = usage.reading.windows
        assert week == ControllerUsageWindow(
            window="seven_day", share=0.4, resets_at=resets_at
        )
        assert not isinstance(opus, ControllerUsageWindow)
        assert isinstance(opus, ReportedUsageWindow)
        assert (opus.window, opus.share) == ("seven_day_opus", 0.2)

    @pytest.mark.parametrize("window", ["seven_day", "seven_day_opus"])
    def test_a_usage_window_of_another_shape_fails_the_stream(
        self, health_service: HealthService, window: str
    ) -> None:
        reading = {
            "takenAt": "2026-10-26T19:00:00Z",
            "stale": False,
            "staleReason": None,
            "windows": [{"window": window, "share": 0.4}],
        }
        body = [b"event: usage\ndata: " + json.dumps(reading).encode() + b"\n\n"]
        with scripted("200 OK", [("Content-Type", "text/event-stream")], body) as url:
            client = client_at(url, "t", health_service, ControllerOutage())
            with client.environments.open_fleet_stream() as stream:
                with pytest.raises(ExternalServiceException) as caught:
                    next(iter(stream))

        assert caught.value.cause.startswith("the controller's answer does not parse")

    def test_a_usage_frame_of_another_shape_fails_the_stream(
        self, health_service: HealthService
    ) -> None:
        body = [b'event: usage\ndata: {"takenAt":null,"stale":"often"}\n\n']
        with scripted("200 OK", [("Content-Type", "text/event-stream")], body) as url:
            client = client_at(url, "t", health_service, ControllerOutage())
            with client.environments.open_fleet_stream() as stream:
                with pytest.raises(ExternalServiceException) as caught:
                    next(iter(stream))

        assert caught.value.cause.startswith("the controller's answer does not parse")

    def test_close_ends_the_fleet_stream_quietly(
        self, fake_controller: ServedFakeController, controller_client: ControllerClient
    ) -> None:
        stream = controller_client.environments.open_fleet_stream()
        threading.Timer(0.3, stream.close).start()

        assert [type(frame) for frame in stream] == [UsageFrame]
