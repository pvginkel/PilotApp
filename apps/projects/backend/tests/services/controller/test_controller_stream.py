"""The controller's streams through its client, against the fake over real HTTP and SSE (design 2 §12, §14)."""

import json
import threading
import time
import traceback
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

import pytest

from app.core_exceptions import ExternalServiceException
from app.services.container import ServiceContainer
from app.services.controller_client import (
    STREAM_READ_TIMEOUT_SECONDS,
    ControllerClient,
)
from app.services.controller_outage import ControllerOutage
from app.services.controller_shapes import (
    ControllerEnvironment,
    ControllerProblem,
    ControllerProblemType,
    ControllerUsageReading,
    ControllerUsageWindow,
    HeadlessCreateRequest,
    ReportedUsageWindow,
    SessionView,
)
from app.services.controller_stream import (
    GoneFrame,
    IncompleteFrame,
    RawFrame,
    ResultFrame,
    SessionsFrame,
    StateFrame,
    UsageFrame,
)
from app.services.fake_controller_state import FinishOutcome
from app.services.health_service import HealthService
from tests.services.controller.support import _ENVIRONMENT, ENV, _offsets, _scripted
from tests.support.fake_controller import (
    FAKE_CONTROLLER_TOKEN,
    ServedFakeController,
    raw_turn,
)
from tests.support.supervisor import WAIT_SECONDS
from tests.support.usage_answers import usage_answer


class TestControllerClient:
    @pytest.fixture
    def boxed_name(
        self, running: ServedFakeController, controller_client: ControllerClient
    ) -> str:
        """A boxed session in ``ENV``, idle: ``/work/Example`` its read-only
        cwd and ``/work/Projects/acme`` its one writable folder."""
        running.put_file(ENV, "/work/Example/notes.md", b"Notes.")
        running.put_file(ENV, "/work/Projects/acme/notes.md", b"Notes.")
        request = HeadlessCreateRequest(
            cwd="Example",
            sandbox_read_only_cwd=True,
            sandbox_writable_dirs=["/work/Projects/acme"],
        )
        return controller_client.create_headless_session(ENV, request).name

    # -- The response stream ------------------------------------------------

    @pytest.mark.parametrize("turn", ["turn_text", "turn_tool", "turn_subagent"])
    def test_a_turn_comes_back_line_for_line_then_its_result(
        self,
        running: ServedFakeController,
        controller_client: ControllerClient,
        session_name: str,
        turn: str,
    ) -> None:
        lines = raw_turn(turn)
        controller_client.send_message(ENV, session_name, "Check the badge.")
        running.play(ENV, session_name, lines)
        running.finish(ENV, session_name, result="The badge reads green.")

        with controller_client.open_response_stream(ENV, session_name, 0) as stream:
            frames = list(stream)

        assert frames[:-1] == [
            RawFrame(offset, line)
            for offset, line in zip(_offsets(lines), lines, strict=True)
        ]
        assert frames[-1] == ResultFrame(
            turn=1,
            result="The badge reads green.",
            is_error=False,
            interrupted=False,
            payload={
                "turn": 1,
                "result": "The badge reads green.",
                "isError": False,
                "interrupted": False,
            },
        )
        assert running.calls[-1] == (
            f"GET /environments/{ENV}/sessions/headless/{session_name}/response"
            "?format=raw&offset=0"
        )

    def test_frames_come_as_the_lines_are_printed(
        self,
        running: ServedFakeController,
        controller_client: ControllerClient,
        session_name: str,
    ) -> None:
        first, second = raw_turn("turn_text")[:2]
        controller_client.send_message(ENV, session_name, "Check the badge.")
        running.play(ENV, session_name, [first])

        with controller_client.open_response_stream(ENV, session_name, 0) as stream:
            frames = iter(stream)
            assert next(frames).line == first
            # Keepalives pass while the stream is open and quiet.
            time.sleep(0.5)
            running.play(ENV, session_name, [second])
            assert next(frames).line == second
            running.finish(ENV, session_name)
            assert isinstance(next(frames), ResultFrame)

    def test_a_stream_resumes_after_the_offset_it_is_opened_at(
        self,
        running: ServedFakeController,
        controller_client: ControllerClient,
        session_name: str,
    ) -> None:
        lines = raw_turn("turn_text")
        controller_client.send_message(ENV, session_name, "Check the badge.")
        offsets = running.play(ENV, session_name, lines)
        running.finish(ENV, session_name)

        with controller_client.open_response_stream(
            ENV, session_name, offsets[4]
        ) as stream:
            frames = list(stream)

        assert [f.line for f in frames if isinstance(f, RawFrame)] == lines[5:]
        assert isinstance(frames[-1], ResultFrame)

    def test_the_result_stays_until_the_next_send(
        self,
        running: ServedFakeController,
        controller_client: ControllerClient,
        session_name: str,
    ) -> None:
        controller_client.send_message(ENV, session_name, "Check the badge.")
        offsets = running.play(ENV, session_name, raw_turn("turn_text"))
        running.finish(ENV, session_name)

        with controller_client.open_response_stream(
            ENV, session_name, offsets[-1]
        ) as stream:
            assert [type(f) for f in stream] == [ResultFrame]

        controller_client.send_message(ENV, session_name, "And the layout?")
        with controller_client.open_response_stream(
            ENV, session_name, offsets[-1]
        ) as stream:
            frames = iter(stream)
            running.play(ENV, session_name, ["second turn"])
            assert next(frames) == RawFrame(
                offsets[-1] + len("second turn") + 1, "second turn"
            )
            running.finish(ENV, session_name)
            result = next(frames)
        assert isinstance(result, ResultFrame) and result.turn == 2

    @pytest.mark.parametrize(
        ("outcome", "is_error", "interrupted", "status"),
        [
            ("success", False, False, "idle"),
            ("error", True, False, "idle"),
            ("interrupted", False, True, "idle"),
            ("spawn-failure", True, False, "error"),
            ("ended", True, False, "ended"),
        ],
    )
    def test_each_outcome_reaches_the_result_frame(
        self,
        running: ServedFakeController,
        controller_client: ControllerClient,
        session_name: str,
        outcome: FinishOutcome,
        is_error: bool,
        interrupted: bool,
        status: str,
    ) -> None:
        controller_client.send_message(ENV, session_name, "Check the badge.")
        running.finish(ENV, session_name, outcome=outcome, result="text")

        with controller_client.open_response_stream(ENV, session_name, 0) as stream:
            (frame,) = list(stream)

        assert isinstance(frame, ResultFrame)
        assert (frame.is_error, frame.interrupted, frame.result) == (
            is_error,
            interrupted,
            "text",
        )
        assert controller_client.get_session(ENV, session_name).status == status

    def test_lines_pass_verbatim_and_offsets_count_bytes(
        self,
        running: ServedFakeController,
        controller_client: ControllerClient,
        session_name: str,
    ) -> None:
        lines = ["", "not json at all", '{"type":"assistant","text":"grün ✓"}', "a\rb"]
        controller_client.send_message(ENV, session_name, "Check the badge.")
        running.play(ENV, session_name, lines)
        running.finish(ENV, session_name)

        with controller_client.open_response_stream(ENV, session_name, 0) as stream:
            frames = list(stream)[:-1]

        assert frames == [
            RawFrame(o, line) for o, line in zip(_offsets(lines), lines, strict=True)
        ]
        assert (
            frames[2].offset
            == 1 + 16 + len('{"type":"assistant","text":"grün ✓"}'.encode()) + 1
        )

    def test_a_bounded_stream_ends_incomplete(
        self,
        running: ServedFakeController,
        controller_client: ControllerClient,
        session_name: str,
    ) -> None:
        controller_client.send_message(ENV, session_name, "Check the badge.")

        with controller_client.open_response_stream(
            ENV, session_name, 0, wait_ms=300
        ) as stream:
            frames = list(stream)

        assert frames == [IncompleteFrame("busy")]

    @pytest.mark.parametrize(
        ("arrange", "problem_type"),
        [
            (lambda fake, name: fake.set_status(ENV, "stopping"), "conflict"),
            (lambda fake, name: fake.unreachable(ENV), "worker-unreachable"),
            (lambda fake, name: fake.restart(ENV), "conflict"),
        ],
    )
    def test_open_response_stream_behind_the_gate(
        self,
        running: ServedFakeController,
        controller_client: ControllerClient,
        session_name: str,
        arrange: Callable[[ServedFakeController, str], Any],
        problem_type: str,
    ) -> None:
        arrange(running, session_name)

        with pytest.raises(ControllerProblem) as caught:
            controller_client.open_response_stream(ENV, session_name, 0)

        assert caught.value.problem_type == problem_type

    def test_open_response_stream_of_a_reaped_session_is_not_found(
        self,
        running: ServedFakeController,
        controller_client: ControllerClient,
        session_name: str,
    ) -> None:
        running.restart(ENV)
        running.set_status(ENV, "running")

        with pytest.raises(ControllerProblem) as caught:
            controller_client.open_response_stream(ENV, session_name, 0)

        assert caught.value.problem_type is ControllerProblemType.NOT_FOUND

    @pytest.mark.parametrize(
        "cut",
        [
            lambda fake: fake.drop_streams(),
            lambda fake: fake.restart(ENV),
        ],
    )
    def test_a_stream_cut_before_the_result_raises(
        self,
        running: ServedFakeController,
        controller_client: ControllerClient,
        session_name: str,
        cut: Callable[[ServedFakeController], None],
    ) -> None:
        controller_client.send_message(ENV, session_name, "Check the badge.")
        running.play(ENV, session_name, ["one line"])

        with controller_client.open_response_stream(ENV, session_name, 0) as stream:
            frames = iter(stream)
            assert next(frames).line == "one line"
            cut(running)
            with pytest.raises(ExternalServiceException) as caught:
                next(frames)

        assert caught.value.cause == "the stream ended before the turn's result"

    def test_a_silent_stream_drops_at_the_read_timeout(
        self,
        container: ServiceContainer,
        health_service: HealthService,
    ) -> None:
        fake = ServedFakeController(keepalive_seconds=30)
        try:
            fake.add_environment(ENV, status="running")
            client = ControllerClient(
                fake.url, FAKE_CONTROLLER_TOKEN, health_service, ControllerOutage()
            )
            name = client.create_headless_session(ENV, HeadlessCreateRequest()).name
            client.send_message(ENV, name, "Check the badge.")

            with client.open_response_stream(ENV, name, 0) as stream:
                # The socket keeps the read timeout the call was made with. It
                # is cut short once the stream is open, not for the opening.
                socket = stream._response.raw._fp.fp.raw._sock
                assert socket.gettimeout() == STREAM_READ_TIMEOUT_SECONDS
                socket.settimeout(0.3)
                with pytest.raises(ExternalServiceException) as caught:
                    list(stream)

            assert caught.value.cause.startswith("the stream dropped:")
        finally:
            fake.close()

    def test_close_wakes_a_blocked_read_and_ends_the_stream_quietly(
        self, container: ServiceContainer, health_service: HealthService
    ) -> None:
        # No keepalive comes while the reader is waited for: only the close
        # under test wakes it.
        fake = ServedFakeController(keepalive_seconds=2 * WAIT_SECONDS)
        try:
            fake.add_environment(ENV, status="running")
            client = ControllerClient(
                fake.url, FAKE_CONTROLLER_TOKEN, health_service, ControllerOutage()
            )
            name = client.create_headless_session(ENV, HeadlessCreateRequest()).name
            client.send_message(ENV, name, "Check the badge.")
            fake.play(ENV, name, ["one line"])
            stream = client.open_response_stream(ENV, name, 0)
            first = threading.Event()
            outcome: list[object] = []

            def read() -> None:
                try:
                    for frame in stream:
                        outcome.append(frame)
                        first.set()
                    outcome.append("ended")
                except Exception as error:
                    outcome.append(error)

            reader = threading.Thread(target=read)
            reader.start()
            assert first.wait(WAIT_SECONDS)

            stream.close()
            reader.join(WAIT_SECONDS)

            assert not reader.is_alive()
            assert outcome == [RawFrame(9, "one line"), "ended"]
        finally:
            fake.close()

    # -- The fleet stream ---------------------------------------------------

    def test_the_fleet_stream_seeds_each_environments_sessions(
        self,
        running: ServedFakeController,
        controller_client: ControllerClient,
        session_name: str,
    ) -> None:
        running.add_environment("env-2")

        with controller_client.open_fleet_stream() as stream:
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
        with controller_client.open_fleet_stream() as stream:
            frames = iter(stream)
            assert isinstance(next(frames), UsageFrame)
            fake_controller.add_environment(ENV, exempt=True)
            added = next(frames)
            controller_client.start_environment(ENV)
            starting, running = next(frames), next(frames)
            controller_client.create_headless_session(ENV, HeadlessCreateRequest())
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
        with controller_client.open_fleet_stream() as stream:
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
        with controller_client.open_fleet_stream() as stream:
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
        with _scripted("200 OK", [("Content-Type", "text/event-stream")], body) as url:
            client = ControllerClient(url, "t", health_service, ControllerOutage())
            with client.open_fleet_stream() as stream:
                with pytest.raises(ExternalServiceException) as caught:
                    next(iter(stream))

        assert caught.value.cause.startswith("the controller's answer does not parse")

    def test_the_fleet_stream_carries_a_create_rename_reset_and_delete(
        self, fake_controller: ServedFakeController, controller_client: ControllerClient
    ) -> None:
        with controller_client.open_fleet_stream() as stream:
            frames = iter(stream)
            assert isinstance(next(frames), UsageFrame)
            env_id = controller_client.create_environment("example/Example").env_id
            created = [next(frames), next(frames)]
            controller_client.rename_environment(env_id, "example")
            renamed = next(frames)
            controller_client.stop_environment(env_id)
            stopped = [next(frames), next(frames)]
            controller_client.reset_environment(env_id)
            reset = [next(frames), next(frames)]
            controller_client.delete_environment(env_id)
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
        environment = _ENVIRONMENT
        body = [
            b": keepalive\n\n",
            b'event: notification\nid: 7\ndata: {"envId":"x","message":"hi"}\n\n',
            b'event: enrollment\ndata: {"requestId":"secret"}\n\n',
            b'event: timer-gone\ndata: {"timerId":"t"}\n\n',
            b"event: state\ndata: " + json.dumps(environment).encode() + b"\n\n",
        ]
        with _scripted("200 OK", [("Content-Type", "text/event-stream")], body) as url:
            client = ControllerClient(url, "t", health_service, ControllerOutage())
            with client.open_fleet_stream() as stream:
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

        with controller_client.open_fleet_stream() as stream:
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
        with controller_client.open_fleet_stream() as stream:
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
        with _scripted("200 OK", [("Content-Type", "text/event-stream")], body) as url:
            client = ControllerClient(url, "t", health_service, ControllerOutage())
            with client.open_fleet_stream() as stream:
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
        with _scripted("200 OK", [("Content-Type", "text/event-stream")], body) as url:
            client = ControllerClient(url, "t", health_service, ControllerOutage())
            with client.open_fleet_stream() as stream:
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

        with controller_client.open_fleet_stream() as stream:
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
        with _scripted("200 OK", [("Content-Type", "text/event-stream")], body) as url:
            client = ControllerClient(url, "t", health_service, ControllerOutage())
            with client.open_fleet_stream() as stream:
                with pytest.raises(ExternalServiceException) as caught:
                    next(iter(stream))

        assert caught.value.cause.startswith("the controller's answer does not parse")

    def test_a_usage_frame_of_another_shape_fails_the_stream(
        self, health_service: HealthService
    ) -> None:
        body = [b'event: usage\ndata: {"takenAt":null,"stale":"often"}\n\n']
        with _scripted("200 OK", [("Content-Type", "text/event-stream")], body) as url:
            client = ControllerClient(url, "t", health_service, ControllerOutage())
            with client.open_fleet_stream() as stream:
                with pytest.raises(ExternalServiceException) as caught:
                    next(iter(stream))

        assert caught.value.cause.startswith("the controller's answer does not parse")

    def test_close_ends_the_fleet_stream_quietly(
        self, fake_controller: ServedFakeController, controller_client: ControllerClient
    ) -> None:
        stream = controller_client.open_fleet_stream()
        threading.Timer(0.3, stream.close).start()

        assert [type(frame) for frame in stream] == [UsageFrame]

    @pytest.mark.parametrize(
        ("body", "cause"),
        [
            (b"event: raw\ndata: a line\n\n", "a raw frame came without its id"),
            (
                b'event: message\ndata: {"text":"hi"}\n\n',
                "the stream sent a 'message' frame, not one of format=raw's",
            ),
        ],
    )
    def test_a_response_frame_outside_the_contract_raises(
        self, health_service: HealthService, body: bytes, cause: str
    ) -> None:
        with _scripted(
            "200 OK", [("Content-Type", "text/event-stream")], [body]
        ) as url:
            client = ControllerClient(url, "t", health_service, ControllerOutage())
            with client.open_response_stream(ENV, "claude-1", 0) as stream:
                with pytest.raises(ExternalServiceException) as caught:
                    list(stream)

        assert caught.value.cause == cause

    def test_frames_split_across_reads_and_joined_in_one_parse_alike(
        self, health_service: HealthService
    ) -> None:
        body = [
            b"event: ra",
            b"w\nid: 4\ndata: abc\n",
            b"\nevent: raw\nid: 9\ndata: defg\n\nevent: result\ndata: ",
            b'{"turn":1}\n\n',
        ]
        with _scripted("200 OK", [("Content-Type", "text/event-stream")], body) as url:
            client = ControllerClient(url, "t", health_service, ControllerOutage())
            with client.open_response_stream(ENV, "claude-1", 0) as stream:
                frames = list(stream)

        assert frames == [
            RawFrame(4, "abc"),
            RawFrame(9, "defg"),
            ResultFrame(1, None, False, False, {"turn": 1}),
        ]
