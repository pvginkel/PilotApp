"""A session's response stream through the controller's client, against the fake over real HTTP and SSE (design 2 §12, §14)."""

import threading
import time
from collections.abc import Callable
from typing import Any

import pytest

from app.core_exceptions import ExternalServiceException
from app.services.container import ServiceContainer
from app.services.controller_outage import ControllerOutage
from app.services.controller_problems import ControllerProblem, ControllerProblemType
from app.services.controller_session_shapes import (
    HeadlessCreateRequest,
    IncompleteFrame,
    RawFrame,
    ResultFrame,
)
from app.services.controller_transport import STREAM_READ_TIMEOUT_SECONDS
from app.services.fake_controller_state import FinishOutcome
from app.services.health_service import HealthService
from tests.support.controller_answers import ENV, offsets, scripted
from tests.support.fake_controller import (
    FAKE_CONTROLLER_TOKEN,
    ControllerClient,
    ServedFakeController,
    client_at,
    raw_turn,
)
from tests.support.supervisor import WAIT_SECONDS


class TestControllerStream:
    @pytest.mark.parametrize("turn", ["turn_text", "turn_tool", "turn_subagent"])
    def test_a_turn_comes_back_line_for_line_then_its_result(
        self,
        running: ServedFakeController,
        controller_client: ControllerClient,
        session_name: str,
        turn: str,
    ) -> None:
        lines = raw_turn(turn)
        controller_client.sessions.send_message(ENV, session_name, "Check the badge.")
        running.play(ENV, session_name, lines)
        running.finish(ENV, session_name, result="The badge reads green.")

        with controller_client.sessions.open_response_stream(
            ENV, session_name, 0
        ) as stream:
            frames = list(stream)

        assert frames[:-1] == [
            RawFrame(offset, line)
            for offset, line in zip(offsets(lines), lines, strict=True)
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
        controller_client.sessions.send_message(ENV, session_name, "Check the badge.")
        running.play(ENV, session_name, [first])

        with controller_client.sessions.open_response_stream(
            ENV, session_name, 0
        ) as stream:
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
        controller_client.sessions.send_message(ENV, session_name, "Check the badge.")
        offsets = running.play(ENV, session_name, lines)
        running.finish(ENV, session_name)

        with controller_client.sessions.open_response_stream(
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
        controller_client.sessions.send_message(ENV, session_name, "Check the badge.")
        offsets = running.play(ENV, session_name, raw_turn("turn_text"))
        running.finish(ENV, session_name)

        with controller_client.sessions.open_response_stream(
            ENV, session_name, offsets[-1]
        ) as stream:
            assert [type(f) for f in stream] == [ResultFrame]

        controller_client.sessions.send_message(ENV, session_name, "And the layout?")
        with controller_client.sessions.open_response_stream(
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
        controller_client.sessions.send_message(ENV, session_name, "Check the badge.")
        running.finish(ENV, session_name, outcome=outcome, result="text")

        with controller_client.sessions.open_response_stream(
            ENV, session_name, 0
        ) as stream:
            (frame,) = list(stream)

        assert isinstance(frame, ResultFrame)
        assert (frame.is_error, frame.interrupted, frame.result) == (
            is_error,
            interrupted,
            "text",
        )
        assert (
            controller_client.sessions.get_session(ENV, session_name).status == status
        )

    def test_lines_pass_verbatim_and_offsets_count_bytes(
        self,
        running: ServedFakeController,
        controller_client: ControllerClient,
        session_name: str,
    ) -> None:
        lines = ["", "not json at all", '{"type":"assistant","text":"grün ✓"}', "a\rb"]
        controller_client.sessions.send_message(ENV, session_name, "Check the badge.")
        running.play(ENV, session_name, lines)
        running.finish(ENV, session_name)

        with controller_client.sessions.open_response_stream(
            ENV, session_name, 0
        ) as stream:
            frames = list(stream)[:-1]

        assert frames == [
            RawFrame(o, line) for o, line in zip(offsets(lines), lines, strict=True)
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
        controller_client.sessions.send_message(ENV, session_name, "Check the badge.")

        with controller_client.sessions.open_response_stream(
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
            controller_client.sessions.open_response_stream(ENV, session_name, 0)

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
            controller_client.sessions.open_response_stream(ENV, session_name, 0)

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
        controller_client.sessions.send_message(ENV, session_name, "Check the badge.")
        running.play(ENV, session_name, ["one line"])

        with controller_client.sessions.open_response_stream(
            ENV, session_name, 0
        ) as stream:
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
            client = client_at(
                fake.url, FAKE_CONTROLLER_TOKEN, health_service, ControllerOutage()
            )
            name = client.sessions.create_headless_session(
                ENV, HeadlessCreateRequest()
            ).name
            client.sessions.send_message(ENV, name, "Check the badge.")

            with client.sessions.open_response_stream(ENV, name, 0) as stream:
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
            client = client_at(
                fake.url, FAKE_CONTROLLER_TOKEN, health_service, ControllerOutage()
            )
            name = client.sessions.create_headless_session(
                ENV, HeadlessCreateRequest()
            ).name
            client.sessions.send_message(ENV, name, "Check the badge.")
            fake.play(ENV, name, ["one line"])
            stream = client.sessions.open_response_stream(ENV, name, 0)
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
        with scripted("200 OK", [("Content-Type", "text/event-stream")], [body]) as url:
            client = client_at(url, "t", health_service, ControllerOutage())
            with client.sessions.open_response_stream(ENV, "claude-1", 0) as stream:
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
        with scripted("200 OK", [("Content-Type", "text/event-stream")], body) as url:
            client = client_at(url, "t", health_service, ControllerOutage())
            with client.sessions.open_response_stream(ENV, "claude-1", 0) as stream:
                frames = list(stream)

        assert frames == [
            RawFrame(4, "abc"),
            RawFrame(9, "defg"),
            ResultFrame(1, None, False, False, {"turn": 1}),
        ]
