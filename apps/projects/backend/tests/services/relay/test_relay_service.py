"""The send and the relay (design 2 §9, §9.6; D004; F40.1's records, F40.4's
relay; V03, V06, V13, V15).

The send's tests and the relay's run on the test's session: the relay's run is
called as its loop calls it, once the fake holds the turn. The loop's tests run
it on a database of its own, from the send's commit, as the supervisor does."""

import json
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from queue import Empty
from typing import Any

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession
from werkzeug.wrappers import Request, Response

from app import models
from app.engine.bus import EngineEvent
from app.models import DocumentVersion, Launch, Project, Turn, User
from app.models.reference import RecordKind, SessionState, TurnCause, VersionCause
from app.schemas.timeline_work import StopCause
from app.services.container import ServiceContainer
from app.services.fake_controller_state import FinishOutcome
from app.services.relay_send import Words
from app.services.relay_service import (
    PARTIALS_FORWARDED_TOTAL,
    RELAYS_RUNNING,
    RelayService,
    _opening,
)
from app.services.session_record_service import RECORDS_WRITTEN_TOTAL
from app.services.sse_connection_manager import SSEConnection
from app.utils.after_commit import (
    clear_after_commit_callbacks,
    run_after_commit_callbacks,
)
from tests.services.relay.support import (
    ENV,
    STOP_AFTER,
    SUBJECT,
    _agent_session,
    _carrying_on,
    _claude,
    _environment_row,
    _headless,
    _recorded,
    _records,
    _relay,
    _relay_service,
    _row,
    _send,
    _turn_of,
    _turns,
)
from tests.support import publications
from tests.support.fake_controller import (
    ControllerClient,
    ServedFakeController,
    client_in,
    client_of,
    raw_turn,
)
from tests.support.leases import send_leases
from tests.support.statements import row_locks, sent
from tests.support.supervisor import Supervise, metric_value
from tests.support.uses import PROBE_KIND

pytestmark = pytest.mark.usefixtures("store")


class _NoTimer:
    """A hub's timer that never runs."""

    def cancel(self) -> None:
        pass


@pytest.fixture
def connect(container: ServiceContainer) -> Iterator[Any]:
    """Opens a test connection and subscribes a view of the Session on it."""
    manager = container.sse_connection_manager()
    opened: list[SSEConnection] = []

    def open_view(run: models.Session, request_id: str = "req-1") -> SSEConnection:
        connection = manager.on_connect(request_id, SUBJECT)
        opened.append(connection)
        container.session_stream_service().subscribe(
            run.id, request_id, "chat", SUBJECT
        )
        return connection

    yield open_view
    for connection in opened:
        manager.on_disconnect(connection)


def _frames(connection: SSEConnection) -> list[dict[str, Any]]:
    """The `session` events queued on the connection, in order."""
    queued = []
    while True:
        try:
            frame = connection.next_frame(timeout=0)
        except Empty:
            return queued
        assert frame is not None
        queued.append(json.loads(frame.removeprefix("data: "))["payload"])


class TestRelay:
    def test_each_line_but_a_stream_event_is_a_claude_record(
        self,
        session: DbSession,
        relays: RelayService,
        fake_controller: ServedFakeController,
        controller_session: str,
        idle: models.Session,
        person: User,
    ) -> None:
        lines = raw_turn("turn_subagent")
        _send(relays, session, idle, author=person)
        offsets = _turn_of(fake_controller, controller_session, lines)
        claude_before = metric_value(RECORDS_WRITTEN_TOTAL, kind="claude")

        _relay(relays, idle)

        recorded = _records(session, idle.id)
        assert _claude(session, idle.id) == _recorded(lines, offsets)
        assert all(
            stored.record.controller_session == controller_session and stored.turn == 1
            for stored in recorded[1:]
        )
        assert [stored.record.seq for stored in recorded] == list(
            range(1, len(recorded) + 1)
        )
        assert [stored.record.kind_code for stored in recorded] == (
            [RecordKind.SEND]
            + [RecordKind.CLAUDE] * len(_recorded(lines, offsets))
            + [RecordKind.RESULT]
        )
        assert metric_value(RECORDS_WRITTEN_TOTAL, kind="claude") == (
            claude_before + len(_recorded(lines, offsets))
        )
        assert metric_value(RELAYS_RUNNING) == 0

    def test_a_blank_or_non_json_line_is_a_record_of_its_text(
        self,
        session: DbSession,
        relays: RelayService,
        fake_controller: ServedFakeController,
        controller_session: str,
        idle: models.Session,
    ) -> None:
        _send(relays, session, idle)
        offsets = _turn_of(
            fake_controller,
            controller_session,
            ["", "Error: not a JSON line {", "42", '"a string"'],
        )

        _relay(relays, idle)

        assert _claude(session, idle.id) == [
            (offsets[0], ""),
            (offsets[1], "Error: not a JSON line {"),
            (offsets[2], "42"),
            (offsets[3], '"a string"'),
        ]

    def test_a_line_jsonb_refuses_is_a_record_of_its_text(
        self,
        session: DbSession,
        relays: RelayService,
        fake_controller: ServedFakeController,
        controller_session: str,
        idle: models.Session,
    ) -> None:
        nul = '{"type": "user", "content": [{"text": "a\\u0000b"}]}'
        nul_key = '{"type": "user", "a\\u0000b": 1}'
        lone = '{"type": "assistant", "text": "cut \\ud83d"}'
        paired = '{"type": "assistant", "text": "whole \\ud83d\\ude00"}'
        _send(relays, session, idle)
        offsets = _turn_of(
            fake_controller, controller_session, [nul, nul_key, lone, paired]
        )

        _relay(relays, idle)

        assert _claude(session, idle.id) == [
            (offsets[0], nul),
            (offsets[1], nul_key),
            (offsets[2], lone),
            (offsets[3], {"type": "assistant", "text": "whole \U0001f600"}),
        ]

    def test_the_main_threads_block_starts_and_text_deltas_reach_a_view(
        self,
        session: DbSession,
        relays: RelayService,
        fake_controller: ServedFakeController,
        controller_session: str,
        idle: models.Session,
        person: User,
        connect: Any,
    ) -> None:
        lines = raw_turn("turn_subagent")
        connection = connect(idle)
        _send(relays, session, idle, author=person)
        _turn_of(fake_controller, controller_session, lines)
        forwarded_before = metric_value(PARTIALS_FORWARDED_TOTAL)

        _relay(relays, idle)

        frames = _frames(connection)
        partials = [frame["data"] for frame in frames if frame["frame"] == "partial"]
        forwarded = [json.loads(line) for line in (lines[3], lines[18], lines[19])]
        assert partials == forwarded
        assert [p["event"]["type"] for p in partials] == [
            "content_block_start",
            "content_block_start",
            "content_block_delta",
        ]
        assert metric_value(PARTIALS_FORWARDED_TOTAL) == forwarded_before + 3
        seqs = [frame["data"]["seq"] for frame in frames if frame["frame"] == "record"]
        assert seqs == [stored.record.seq for stored in _records(session, idle.id)]
        assert frames[-1]["frame"] == "record"
        assert frames[-1]["data"]["kind"] == "result"
        # Each partial follows the records before its line.
        first = frames.index(
            {"session": str(idle.id), "frame": "partial", "data": partials[0]}
        )
        assert [frame["data"]["seq"] for frame in frames[:first]] == [1, 2, 3]

    def test_a_turns_text_deltas_reach_a_view_joined_ahead_of_the_record_after_them(
        self,
        session: DbSession,
        container: ServiceContainer,
        relays: RelayService,
        fake_controller: ServedFakeController,
        controller_session: str,
        idle: models.Session,
        person: User,
        connect: Any,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        def delta(text: str) -> dict[str, Any]:
            return {
                "type": "stream_event",
                "parent_tool_use_id": None,
                "event": {
                    "type": "content_block_delta",
                    "index": 0,
                    "delta": {"type": "text_delta", "text": text},
                },
            }

        start = {
            "type": "stream_event",
            "parent_tool_use_id": None,
            "event": {
                "type": "content_block_start",
                "index": 0,
                "content_block": {"type": "text", "text": ""},
            },
        }
        written = {"type": "assistant", "text": "The dome is lighter."}
        lines = [start, delta("The dome "), delta("is "), delta("lighter."), written]
        # The window of the first delta stays open: the clock stands still,
        # and its timer never runs.
        streams = container.session_stream_service()
        monkeypatch.setattr(streams, "_clock", lambda: 0.0)
        monkeypatch.setattr(streams, "_start_timer", lambda seconds, run: _NoTimer())
        _send(relays, session, idle, author=person)
        connection = connect(idle)
        _turn_of(
            fake_controller, controller_session, [json.dumps(line) for line in lines]
        )

        _relay(relays, idle)

        frames = _frames(connection)
        first = frames.index(
            {"session": str(idle.id), "frame": "partial", "data": start}
        )
        assert [
            (frame["frame"], frame["data"].get("payload", frame["data"]))
            for frame in frames[first : first + 4]
        ] == [
            ("partial", start),
            ("partial", delta("The dome ")),
            ("partial", delta("is lighter.")),
            ("record", written),
        ]
        assert frames[-1]["data"]["kind"] == "result"

    @pytest.mark.parametrize(
        ("outcome", "result", "state", "error"),
        [
            ("success", "Done.", SessionState.IDLE, None),
            ("error", "The tests failed.", SessionState.IDLE, "The tests failed."),
            ("error", "", SessionState.IDLE, "The turn ended in an error"),
            ("interrupted", "", SessionState.STOPPED, None),
            (
                "spawn-failure",
                "claude would not start",
                SessionState.IDLE,
                "claude would not start",
            ),
            ("ended", "", SessionState.IDLE, "The turn ended in an error"),
        ],
    )
    def test_the_result_frame_ends_the_turn(
        self,
        session: DbSession,
        relays: RelayService,
        fake_controller: ServedFakeController,
        controller_session: str,
        idle: models.Session,
        outcome: FinishOutcome,
        result: str,
        state: SessionState,
        error: str | None,
    ) -> None:
        lines = raw_turn("turn_text")
        turn = _send(relays, session, idle)
        offsets = _turn_of(fake_controller, controller_session, lines, outcome, result)
        before = datetime.now(UTC)

        _relay(relays, idle)

        last = _records(session, idle.id)[-1]
        assert last.record.kind_code == RecordKind.RESULT
        assert last.turn == 1
        assert last.record.payload == {
            "turn": 1,
            "result": result,
            "isError": outcome in ("error", "spawn-failure", "ended"),
            "interrupted": outcome == "interrupted",
        }
        # The frame has no offset: it takes the stream's last raw frame's.
        assert last.record.raw_offset == offsets[-1]
        assert last.record.controller_session == controller_session
        assert turn.ended_at is not None and turn.ended_at >= before
        assert turn.error == error
        assert idle.state_code == state
        assert idle.turn_ended_at == turn.ended_at
        assert idle.turns == 1
        assert idle.current_line is None

    def test_a_send_committed_before_the_turns_end_keeps_the_session_running(
        self,
        session: DbSession,
        relays: RelayService,
        fake_controller: ServedFakeController,
        controller_session: str,
        idle: models.Session,
        person: User,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        lines = raw_turn("turn_text")
        first = _send(relays, session, idle, "One", author=person)
        first_offsets = _turn_of(fake_controller, controller_session, lines)
        sent: list[Turn] = []
        end_turn = relays._end_turn

        def send_first(*args: Any) -> None:
            # The controller's session is idle once its result is out: the
            # next send's `202` and commit come before the relay ends the turn.
            sent.append(_send(relays, session, idle, "Two", author=person))
            end_turn(*args)

        monkeypatch.setattr(relays, "_end_turn", send_first)
        _relay(relays, idle)
        monkeypatch.undo()

        [second] = sent
        assert first.ended_at is not None
        first_ended_at = first.ended_at
        assert second.error is None and second.ended_at is None
        assert idle.state_code == SessionState.RUNNING
        assert idle.current_line == {
            "state": "thinking",
            "since": second.started_at.isoformat(),
        }
        assert (idle.turns, idle.turn_started_at, idle.turn_ended_at) == (
            2,
            second.started_at,
            None,
        )

        # The send's run again relays the next turn from the first's end.
        second_offsets = _turn_of(fake_controller, controller_session, lines)
        _relay(relays, idle)

        assert second.ended_at is not None
        # A Turn that ended already keeps its end.
        assert first.ended_at == first_ended_at
        assert idle.state_code == SessionState.IDLE
        results = [
            (stored.turn, stored.record.raw_offset)
            for stored in _records(session, idle.id)
            if stored.record.kind_code == RecordKind.RESULT
        ]
        assert results == [(1, first_offsets[-1]), (2, second_offsets[-1])]
        assert _claude(session, idle.id) == _recorded(
            lines + lines, first_offsets + second_offsets
        )

    def test_an_earlier_turn_whose_result_a_send_discarded_ends_with_the_next(
        self,
        session: DbSession,
        container: ServiceContainer,
        relays: RelayService,
        fake_controller: ServedFakeController,
        controller_session: str,
        idle: models.Session,
        person: User,
    ) -> None:
        lines = raw_turn("turn_text")
        first = _send(relays, session, idle, "One", author=person)
        first_offsets = _turn_of(fake_controller, controller_session, lines)
        # The first turn's relay dropped after three lines. Before its rerun,
        # the next send's `202` discards the first turn's held result.
        for offset, payload in _recorded(lines, first_offsets)[:3]:
            container.session_record_service().append(
                idle.id,
                RecordKind.CLAUDE,
                payload=payload,
                turn_id=first.id,
                raw_offset=offset,
                controller_session=controller_session,
            )
        clear_after_commit_callbacks()
        second = _send(relays, session, idle, "Two", author=person)
        assert second.error is None
        second_offsets = _turn_of(fake_controller, controller_session, lines)

        _relay(relays, idle)

        assert first.ended_at is not None and first.error is None
        assert second.ended_at is not None
        assert idle.state_code == SessionState.IDLE
        assert idle.current_line is None
        assert (idle.turns, idle.turn_started_at, idle.turn_ended_at) == (
            2,
            second.started_at,
            second.ended_at,
        )
        stored = _records(session, idle.id)
        assert [
            (s.turn, s.record.raw_offset)
            for s in stored
            if s.record.kind_code == RecordKind.RESULT
        ] == [(2, second_offsets[-1])]
        # The raw stream marks no boundary between turns: what the first turn
        # printed after the drop falls in the second.
        turns = [s.turn for s in stored if s.record.kind_code == RecordKind.CLAUDE]
        assert turns == [1] * 3 + [2] * (len(turns) - 3)
        assert _claude(session, idle.id) == _recorded(
            lines + lines, first_offsets + second_offsets
        )

    def test_the_turns_end_cuts_its_documents_versions(
        self,
        session: DbSession,
        container: ServiceContainer,
        relays: RelayService,
        fake_controller: ServedFakeController,
        controller_session: str,
        project: Project,
        idle: models.Session,
    ) -> None:
        documents = container.document_service()
        draft = documents.bear_draft(project, "# Badges\n")
        _send(relays, session, idle)
        container.ingest_service().ingest(
            f"draft-{project.number}/project.md",
            b"# Badge colours\n",
            None,
            _row(session),
            idle,
        )
        assert draft.writing_session_id == idle.id
        _turn_of(fake_controller, controller_session, raw_turn("turn_text"))

        _relay(relays, idle)

        versions = session.scalars(
            select(DocumentVersion)
            .where(DocumentVersion.document_id == draft.id)
            .order_by(DocumentVersion.number)
        ).all()
        assert [(v.cause_code, v.text, v.session_id) for v in versions] == [
            (VersionCause.BORN, "# Badges\n", None),
            (VersionCause.TURN, "# Badge colours\n", idle.id),
        ]
        assert draft.writing_session_id is None

    def test_the_turns_end_arms_the_shutdown_timer_behind_the_list(
        self,
        session: DbSession,
        container: ServiceContainer,
        relays: RelayService,
        fake_controller: ServedFakeController,
        controller_session: str,
        idle: models.Session,
    ) -> None:
        container.record_service().place_work(
            session.get_one(Project, idle.project_id), idle, "Renaming the badge"
        )
        _send(relays, session, idle)
        send_leases(container)
        assert _row(session).stop_due_at is None
        _turn_of(fake_controller, controller_session, raw_turn("turn_text"))
        before = datetime.now(UTC)

        _relay(relays, idle)
        send_leases(container)

        due = _row(session).stop_due_at
        assert due is not None
        assert before + STOP_AFTER <= due <= datetime.now(UTC) + STOP_AFTER

    def test_not_while_another_session_runs_there(
        self,
        session: DbSession,
        container: ServiceContainer,
        relays: RelayService,
        fake_controller: ServedFakeController,
        controller_session: str,
        project: Project,
        idle: models.Session,
    ) -> None:
        container.record_service().place_work(project, idle, "Renaming the badge")
        other = _agent_session(session, project, "claude-other", SessionState.RUNNING)
        container.record_service().place_work(project, other, "Another")
        _send(relays, session, idle)
        send_leases(container)
        _turn_of(fake_controller, controller_session, raw_turn("turn_text"))

        _relay(relays, idle)
        send_leases(container)

        assert idle.state_code == SessionState.IDLE
        assert _row(session).stop_due_at is None

    def test_it_opens_at_the_last_recorded_offset_and_records_nothing_twice(
        self,
        session: DbSession,
        container: ServiceContainer,
        relays: RelayService,
        fake_controller: ServedFakeController,
        controller_session: str,
        idle: models.Session,
        person: User,
    ) -> None:
        lines = raw_turn("turn_tool")
        turn = _send(relays, session, idle, author=person)
        offsets = _turn_of(fake_controller, controller_session, lines)
        # An earlier run of the relay recorded the turn up to its tool call.
        earlier = _recorded(lines, offsets)[:3]
        for offset, payload in earlier:
            container.session_record_service().append(
                idle.id,
                RecordKind.CLAUDE,
                payload=payload,
                turn_id=turn.id,
                raw_offset=offset,
                controller_session=controller_session,
            )
        clear_after_commit_callbacks()

        _relay(relays, idle)

        opened = [call for call in fake_controller.calls if "/response?" in call]
        assert opened == [
            f"GET /environments/{ENV}/sessions/headless/{controller_session}"
            f"/response?format=raw&offset={earlier[-1][0]}"
        ]
        assert _claude(session, idle.id) == _recorded(lines, offsets)

    def test_the_first_line_names_the_sessions_conversation(
        self,
        session: DbSession,
        relays: RelayService,
        fake_controller: ServedFakeController,
        controller_session: str,
        idle: models.Session,
    ) -> None:
        lines = raw_turn("turn_text")
        _send(relays, session, idle)
        _turn_of(fake_controller, controller_session, lines)

        _relay(relays, idle)

        assert idle.conversation_id == json.loads(lines[0])["session_id"]

    def test_the_first_line_places_the_launch_its_transcripts_publication_brought(
        self,
        session: DbSession,
        container: ServiceContainer,
        relays: RelayService,
        fake_controller: ServedFakeController,
        controller_session: str,
        idle: models.Session,
    ) -> None:
        """The publication came before the Session's `conversation_id` (DB
        538)."""
        lines = raw_turn("turn_text")
        turn = _send(relays, session, idle)
        started = turn.started_at + timedelta(seconds=3)
        container.publication_service().publish(
            publications.whole(
                session_id=json.loads(lines[0])["session_id"],
                launches=[publications.launch(started_at=started.isoformat())],
            )
        )
        _turn_of(fake_controller, controller_session, lines)

        _relay(relays, idle)

        assert session.execute(select(Launch.session_id, Launch.turn_seq)).all() == [
            (idle.id, turn.seq)
        ]

    def test_a_conversation_the_session_has_is_kept(
        self,
        session: DbSession,
        relays: RelayService,
        fake_controller: ServedFakeController,
        controller_client: ControllerClient,
        idle: models.Session,
    ) -> None:
        idle.conversation_id = "conversation-1"
        idle.controller_session = _carrying_on(controller_client, "conversation-1")
        _send(relays, session, idle)
        _turn_of(fake_controller, idle.controller_session, raw_turn("turn_text"))

        _relay(relays, idle)

        assert idle.conversation_id == "conversation-1"

    def test_a_session_with_no_turn_in_flight_opens_no_stream(
        self,
        session: DbSession,
        relays: RelayService,
        fake_controller: ServedFakeController,
        idle: models.Session,
    ) -> None:
        _relay(relays, idle)

        assert not any("/response?" in call for call in fake_controller.calls)
        assert _records(session, idle.id) == []


class _Replaying(ServedFakeController):
    """A controller that sends a session's raw file from its start, whatever
    the offset asked: what a relay meets when another process's relay has
    recorded the lines it reads."""

    def _response(self, request: Request, env_id: str, name: str) -> Response:
        environ = dict(request.environ, QUERY_STRING="format=raw&offset=0")
        return super()._response(Request(environ), env_id, name)


@pytest.mark.usefixtures("probe_use")
class TestRelayOfAUseOnNoProject:
    """A use added as a module of its own, its answers naming no project, is
    sent to and stopped as the relay asks it, with no change to the relay:
    none of its acts takes a project's row or tells a project (design 7
    decisions 1 and 7; F184.7)."""

    @pytest.mark.parametrize("failure", [None, "unreachable"])
    def test_its_send_takes_no_projects_row(
        self,
        session: DbSession,
        relays: RelayService,
        fake_controller: ServedFakeController,
        controller_session: str,
        idle: models.Session,
        person: User,
        failure: str | None,
    ) -> None:
        idle.kind_code, idle.project_id = PROBE_KIND, None
        session.flush()
        if failure is not None:
            fake_controller.unreachable(ENV)

        with sent(session) as statements:
            turn = _send(relays, session, idle, "Book the hall", author=person)

        assert (turn.error is None) is (failure is None)
        assert row_locks(statements, "projects") == []

    def test_its_failed_send_tells_no_project(
        self,
        session: DbSession,
        relays: RelayService,
        fake_controller: ServedFakeController,
        controller_session: str,
        idle: models.Session,
        person: User,
        engine_events: list[EngineEvent],
    ) -> None:
        idle.kind_code, idle.project_id = PROBE_KIND, None
        session.flush()
        fake_controller.unreachable(ENV)

        turn = relays.send(
            session,
            idle.id,
            "Book the hall",
            TurnCause.PERSON,
            words=Words(person.id, "Book the hall"),
        )
        run_after_commit_callbacks()

        assert turn.error is not None
        assert engine_events == []

    def test_its_stop_under_its_turn_takes_no_projects_row_and_tells_no_project(
        self,
        session: DbSession,
        relays: RelayService,
        controller_session: str,
        idle: models.Session,
        person: User,
        engine_events: list[EngineEvent],
    ) -> None:
        idle.kind_code, idle.project_id = PROBE_KIND, None
        session.flush()
        turn = _send(relays, session, idle, "Book the hall", author=person)
        opening = _opening(session, idle.id)
        assert opening is not None

        with sent(session) as statements:
            relays._stopped_elsewhere(opening, StopCause.ENVIRONMENT_GONE, "gone")

        assert row_locks(statements, "projects") == []
        assert session.get_one(Turn, turn.id).ended_at is not None
        assert idle.state_code == SessionState.STOPPED
        assert engine_events == []

    @pytest.mark.parametrize(
        ("outcome", "state"),
        [
            ("success", SessionState.IDLE),
            ("error", SessionState.IDLE),
            ("interrupted", SessionState.STOPPED),
        ],
    )
    def test_its_turns_end_takes_no_projects_row_and_tells_no_project(
        self,
        session: DbSession,
        relays: RelayService,
        fake_controller: ServedFakeController,
        controller_session: str,
        idle: models.Session,
        person: User,
        engine_events: list[EngineEvent],
        outcome: FinishOutcome,
        state: SessionState,
    ) -> None:
        """The relay's own end: the Session `idle`, or `stopped` when
        interrupted, and nothing its use does not ask for."""
        idle.kind_code, idle.project_id = PROBE_KIND, None
        session.flush()
        turn = _send(relays, session, idle, "Book the hall", author=person)
        _turn_of(fake_controller, controller_session, raw_turn("turn_text"), outcome)

        with sent(session) as statements:
            _relay(relays, idle)

        assert row_locks(statements, "projects") == []
        assert session.get_one(Turn, turn.id).ended_at is not None
        assert idle.state_code == state
        assert [t.id for t in _turns(session, idle)] == [turn.id]
        assert engine_events == []


class TestRelaySkip:
    @pytest.fixture
    def replaying(self, container: ServiceContainer) -> Iterator[_Replaying]:
        fake = _Replaying(keepalive_seconds=0.2)
        client_of(container, fake)
        try:
            yield fake
        finally:
            fake.close()

    def test_a_line_the_record_has_is_skipped_and_wakes_the_hub(
        self,
        session: DbSession,
        container: ServiceContainer,
        supervise: Supervise,
        replaying: _Replaying,
        project: Project,
        person: User,
        connect: Any,
    ) -> None:
        relays, _ = _relay_service(container, supervise)
        name = _headless(replaying, client_in(container))
        _environment_row(session)
        run = _agent_session(session, project, name)
        turn = _send(relays, session, run, author=person)
        lines = raw_turn("turn_tool")
        offsets = _turn_of(replaying, name, lines)
        connection = connect(run)
        # Another process's relay committed these: no wake here.
        for offset, payload in _recorded(lines, offsets)[:3]:
            container.session_record_service().append(
                run.id,
                RecordKind.CLAUDE,
                payload=payload,
                turn_id=turn.id,
                raw_offset=offset,
                controller_session=name,
            )
        clear_after_commit_callbacks()

        _relay(relays, run)

        assert _claude(session, run.id) == _recorded(lines, offsets)
        seqs = [
            frame["data"]["seq"]
            for frame in _frames(connection)
            if frame["frame"] == "record"
        ]
        assert seqs == list(range(2, len(_records(session, run.id)) + 1))
