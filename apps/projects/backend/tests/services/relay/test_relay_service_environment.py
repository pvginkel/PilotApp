"""The relay of a turn its environment restarts or is stopped under (F71; design 2 §9.6; V06)."""

import json
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime
from typing import Any

import pytest
from flask import Flask
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app import models
from app.agents.controller_shapes import EnvironmentStatus
from app.database import scoped_session
from app.engine.bus import EngineEvent, ProjectChanged, WorkMoved
from app.models import (
    Block,
    ClaimAssignment,
    Document,
    DocumentVersion,
    Environment,
    Project,
    Turn,
    User,
)
from app.models.reference import RecordKind, SessionState, TurnCause, VersionCause
from app.schemas.timeline_work import StopCause
from app.services.container import ServiceContainer
from app.services.controller_problems import ControllerUnreachable
from app.services.pilot_server import token_hash
from app.services.relay_send import SESSION_GONE
from app.services.relay_service import (
    CONTINUE,
    ENVIRONMENT_STOPPED,
    RESTARTING,
    RelayService,
)
from app.utils.after_commit import clear_after_commit_callbacks
from tests.services.relay.support import (
    ENV,
    MCP_URL,
    NOTES,
    RELAY_LOGGER,
    SEND_LOGGER,
    SUPERVISOR_LOGGER,
    _carrying_on,
    _claude_committed,
    _closed_for_good,
    _committed_records,
    _committed_session,
    _committed_turns,
    _headless,
    _idle,
    _item_done,
    _moves,
    _opened,
    _read,
    _read_requested,
    _recorded,
    _records,
    _relay,
    _relay_service,
    _row,
    _send,
    _send_committed,
    _SendWatched,
    _servers,
    _Settling,
    _stopped,
    _token,
    _turn_of,
)
from tests.support.agents import no_answer, unanswered
from tests.support.environments import environment_rows
from tests.support.fake_controller import (
    ControllerClient,
    ServedFakeController,
    client_of,
    raw_turn,
)
from tests.support.supervisor import LogWaiter, Supervise, listening, wait_until

pytestmark = pytest.mark.usefixtures("store")


def _claimed_by(
    db: DbSession, container: ServiceContainer, project: Project, run: models.Session
) -> Block:
    """A claimed action of a document another run registered, read at that
    run's end with no pass after it, that the work item `run` is named for:
    while `run` is in flight, its run holds the Block."""
    db.add_all(environment_rows("writer-env", "Writer-1"))
    db.flush()
    writer = models.Session(
        project_id=project.id,
        environment_id="writer-env",
        kind_code="work",
        conversation_id="conv-writer",
        cwd="/work/Example",
        token_hash=uuid.uuid4().hex,
        state_code=SessionState.IDLE,
    )
    db.add(writer)
    db.flush()
    records = container.record_service()
    records.place_work(project, writer, "Writing the cut-over")
    records.work_done(writer.id, datetime.now(UTC))
    documents = container.document_service()
    item = documents.register(project, writer, "/work/Example/docs/cut-over.md").item
    documents.publish_read(
        db.get_one(Document, item.id),
        "# The cut-over\n\n```action id=A1\nanswer: Pilot does it\nby: agent\n"
        "at: 2026-11-02T09:00:00Z\n```\n",
        writer.id,
    )
    block = db.scalars(select(Block).where(Block.document_id == item.id)).one()
    db.add(ClaimAssignment(work_id=run.id, block_id=block.id))
    db.flush()
    clear_after_commit_callbacks()
    return block


def _stopped_by_its_environment(
    run: models.Session, turn: Turn, cause: StopCause, reason: str
) -> list[tuple[int | None, Any]]:
    """`run` stopped as a stop made elsewhere leaves it, its turn `turn` ended
    by the server; the `server` record that ended it."""
    assert run.state_code == SessionState.STOPPED
    assert turn.ended_at is not None and turn.error is None
    assert (run.stopped_at, run.stopped_by_user_id) == (turn.ended_at, None)
    assert run.turn_ended_at == turn.ended_at
    assert run.current_line is None
    return [
        (1, {"type": ENVIRONMENT_STOPPED, "cause": cause, "reason": reason}),
    ]


class TestEnvironmentUnderATurn:
    """An environment that restarts, or is stopped elsewhere, under a work
    item's turn (F71, F26.1, F69.2; design 2 §9.6; V06, V19)."""

    @pytest.fixture
    def fake_controller(self) -> Iterator[_Settling]:
        fake = _Settling(keepalive_seconds=0.2)
        try:
            yield fake
        finally:
            fake.close()

    @pytest.fixture
    def turn(
        self, session: DbSession, relays: RelayService, work_item: models.Session
    ) -> Turn:
        """The work item's turn, in flight."""
        return _send(relays, session, work_item)

    @pytest.mark.parametrize(
        ("status", "cause"),
        [
            ("stopped", StopCause.ENVIRONMENT_STOPPED),
            ("deleting", StopCause.ENVIRONMENT_DELETING),
        ],
    )
    def test_an_environment_that_settles_stopped_stops_the_item(
        self,
        container: ServiceContainer,
        session: DbSession,
        relays: RelayService,
        fake_controller: _Settling,
        project: Project,
        work_item: models.Session,
        turn: Turn,
        engine_events: list[EngineEvent],
        status: EnvironmentStatus,
        cause: StopCause,
    ) -> None:
        fake_controller.set_status(ENV, status)
        engine_events.clear()

        _relay(relays, work_item)

        reason = f"environment {ENV} is {status}"
        assert _servers(session, work_item) == _stopped_by_its_environment(
            work_item, turn, cause, reason
        )
        assert [
            stored.record.kind_code
            for stored in _records(session, work_item.id)
            if stored.record.kind_code == RecordKind.RESULT
        ] == []
        # It waits on you, open, as a Stop leaves it.
        assert _item_done(session, work_item) == (None, None, None)
        work = container.timeline_service().work(work_item.id)
        assert (work.state, work.stopped_cause, work.stopped_by) == (
            SessionState.STOPPED,
            cause,
            None,
        )
        assert work.stopped_at == turn.ended_at
        assert _row(session).stop_due_at is not None
        assert _moves(engine_events) == [
            WorkMoved(project.id, work_item.id),
            ProjectChanged(project.id),
        ]

    def test_the_stop_hands_the_block_the_items_run_held(
        self,
        container: ServiceContainer,
        session: DbSession,
        relays: RelayService,
        fake_controller: _Settling,
        project: Project,
        work_item: models.Session,
        turn: Turn,
    ) -> None:
        block = _claimed_by(session, container, project, work_item)
        fake_controller.set_status(ENV, "stopped")

        _relay(relays, work_item)

        assert work_item.state_code == SessionState.STOPPED
        session.expire_all()
        assert session.get_one(Block, block.id).handed_at == turn.ended_at

    def test_a_closed_runs_turn_its_environment_stopped_under_is_read(
        self,
        container: ServiceContainer,
        session: DbSession,
        relays: RelayService,
        fake_controller: _Settling,
        project: Project,
        work_item: models.Session,
        turn: Turn,
        person: User,
    ) -> None:
        """DB 349: stopped and closed for good under its turn, which its
        environment's stop then ends with no `result`."""
        container.document_service().register(project, work_item, NOTES)
        _stopped(work_item, person)
        _closed_for_good(container, project, work_item, person)
        fake_controller.set_status(ENV, "stopped")

        _relay(relays, work_item)

        assert turn.ended_at is not None
        assert _read_requested(relays, work_item)

    def test_a_stop_made_elsewhere_opens_the_slot_once_it_commits(
        self,
        session: DbSession,
        relays: RelayService,
        fake_controller: _Settling,
        work_item: models.Session,
        turn: Turn,
    ) -> None:
        """F143.4: a work item ending opens the gate."""
        fake_controller.set_status(ENV, "stopped")
        opened = _opened(relays)

        _relay(relays, work_item)

        assert work_item.state_code == SessionState.STOPPED
        assert opened.calls == 1

    def test_an_environment_the_resume_does_not_find_is_gone_and_stops_the_item(
        self,
        session: DbSession,
        relays: RelayService,
        fake_controller: _Settling,
        controller_session: str,
        work_item: models.Session,
        turn: Turn,
    ) -> None:
        fake_controller.remove_environment(ENV)

        _relay(relays, work_item)

        [(at, payload)] = _servers(session, work_item)
        reason = payload["reason"]
        assert f"404 not-found: no environment {ENV}" in reason
        assert [(at, payload)] == _stopped_by_its_environment(
            work_item, turn, StopCause.ENVIRONMENT_GONE, reason
        )
        # Nothing of the resume is written: no `session-gone`, no next Turn.
        assert work_item.controller_session == controller_session
        assert work_item.turns == 1

    def test_an_environment_gone_while_waited_for_stops_the_item(
        self,
        session: DbSession,
        relays: RelayService,
        fake_controller: _Settling,
        work_item: models.Session,
        turn: Turn,
    ) -> None:
        fake_controller.set_status(ENV, "stopping")
        fake_controller.script = [None]

        _relay(relays, work_item)

        [(at, payload)] = _servers(session, work_item)
        reason = payload["reason"]
        assert "404 not-found" in reason
        assert [(at, payload)] == _stopped_by_its_environment(
            work_item, turn, StopCause.ENVIRONMENT_GONE, reason
        )

    @no_answer
    def test_a_wait_that_agents_does_not_answer_is_made_again_by_the_relays_next_run(
        self,
        container: ServiceContainer,
        session: DbSession,
        relays: RelayService,
        fake_controller: _Settling,
        work_item: models.Session,
        turn: Turn,
        arrived: bool,
    ) -> None:
        """The relay's loop is restarted, as at KubeCoder's silence, and nothing is said
        of the turn meanwhile."""
        fake_controller.set_status(ENV, "stopping")
        fake_controller.script = ["stopping", "stopped"]

        with (
            unanswered(container, "settling_environment", arrived=arrived, after=1),
            pytest.raises(ControllerUnreachable),
        ):
            _relay(relays, work_item)
        assert (work_item.state_code, turn.ended_at) == (SessionState.RUNNING, None)
        assert _servers(session, work_item) == []

        _relay(relays, work_item)

        assert work_item.state_code == SessionState.STOPPED

    def test_what_kubecoder_says_of_it_is_in_pilots_copy_at_once(
        self,
        session: DbSession,
        relays: RelayService,
        fake_controller: _Settling,
        work_item: models.Session,
        turn: Turn,
    ) -> None:
        fake_controller.set_status(ENV, "stopping")
        fake_controller.script = ["stopped"]
        copy = session.get_one(Environment, ENV)
        copy.as_of = -1
        session.flush()

        _relay(relays, work_item)

        session.refresh(copy)
        assert copy.last_state == "stopped"

    def test_a_restart_says_so_on_the_items_line_once(
        self,
        session: DbSession,
        relays: RelayService,
        fake_controller: _Settling,
        project: Project,
        work_item: models.Session,
        turn: Turn,
        engine_events: list[EngineEvent],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        fake_controller.set_status(ENV, "starting")
        fake_controller.script = ["provisioning", "starting", "stopped"]
        lines: list[Any] = []
        stopped_elsewhere = relays._stopped_elsewhere

        def seen_first(*args: Any) -> None:
            lines.append(work_item.current_line)
            stopped_elsewhere(*args)

        monkeypatch.setattr(relays, "_stopped_elsewhere", seen_first)
        engine_events.clear()

        _relay(relays, work_item)

        text = "Env-A is restarting…"
        [line] = lines
        assert (line["state"], line["text"]) == ("starting", text)
        [restarting, _stop] = _servers(session, work_item)
        assert restarting == (1, {"type": RESTARTING, "text": text})
        moved = WorkMoved(project.id, work_item.id)
        assert _moves(engine_events) == [moved, moved, ProjectChanged(project.id)]

    def test_a_stopping_environment_is_no_restart(
        self,
        session: DbSession,
        relays: RelayService,
        fake_controller: _Settling,
        work_item: models.Session,
        turn: Turn,
    ) -> None:
        fake_controller.set_status(ENV, "stopping")
        fake_controller.script = ["stopping", "stopped"]

        _relay(relays, work_item)

        assert [payload["type"] for _, payload in _servers(session, work_item)] == [
            ENVIRONMENT_STOPPED
        ]

    def test_a_session_stopped_already_keeps_its_stop_and_its_turn_ends(
        self,
        container: ServiceContainer,
        session: DbSession,
        relays: RelayService,
        fake_controller: _Settling,
        project: Project,
        work_item: models.Session,
        turn: Turn,
        person: User,
        engine_events: list[EngineEvent],
    ) -> None:
        at = _stopped(work_item, person)
        fake_controller.set_status(ENV, "stopped")
        engine_events.clear()

        _relay(relays, work_item)

        assert turn.ended_at is not None
        assert work_item.state_code == SessionState.STOPPED
        assert (work_item.stopped_at, work_item.stopped_by_user_id) == (at, person.id)
        assert _servers(session, work_item) == [
            (
                1,
                {
                    "type": ENVIRONMENT_STOPPED,
                    "cause": StopCause.ENVIRONMENT_STOPPED,
                    "reason": f"environment {ENV} is stopped",
                },
            )
        ]
        # Its stop is the person's: its line names no other cause.
        assert container.timeline_service().work(work_item.id).stopped_cause is None
        assert ProjectChanged(project.id) not in engine_events

    def test_the_stop_lets_go_of_the_documents_it_was_writing(
        self,
        session: DbSession,
        container: ServiceContainer,
        relays: RelayService,
        fake_controller: _Settling,
        project: Project,
        work_item: models.Session,
    ) -> None:
        documents = container.document_service()
        draft = documents.bear_draft(project, "# Badges\n")
        _send(relays, session, work_item)
        container.ingest_service().ingest(
            f"draft-{project.number}/project.md",
            b"# Badge colours\n",
            None,
            _row(session),
            work_item,
        )
        fake_controller.set_status(ENV, "stopped")

        _relay(relays, work_item)

        assert draft.writing_session_id is None
        versions = session.scalars(
            select(DocumentVersion.cause_code)
            .where(DocumentVersion.document_id == draft.id)
            .order_by(DocumentVersion.number)
        ).all()
        assert versions == [VersionCause.BORN, VersionCause.TURN]

    def test_an_environment_that_settles_error_stops_the_item(
        self,
        container: ServiceContainer,
        session: DbSession,
        relays: RelayService,
        fake_controller: _Settling,
        project: Project,
        work_item: models.Session,
        turn: Turn,
        engine_events: list[EngineEvent],
    ) -> None:
        """P-46 as D2 rules it (V15): a fourth stop made elsewhere, the slot
        open at once."""
        fake_controller.set_status(ENV, "starting")
        fake_controller.script = ["starting", "error"]
        opened = _opened(relays)
        engine_events.clear()

        _relay(relays, work_item)

        [restarting, stop] = _servers(session, work_item)
        assert restarting[1]["type"] == RESTARTING
        assert [stop] == _stopped_by_its_environment(
            work_item,
            turn,
            StopCause.ENVIRONMENT_ERROR,
            f"environment {ENV} is in error",
        )
        work = container.timeline_service().work(work_item.id)
        assert (work.state, work.stopped_cause, work.stopped_by) == (
            SessionState.STOPPED,
            StopCause.ENVIRONMENT_ERROR,
            None,
        )
        assert opened.calls == 1
        assert _row(session).stop_due_at is not None
        assert ProjectChanged(project.id) in engine_events


class TestEnvironmentRestartUnderARun:
    """F71 under a run (§9.6; V17)."""

    @pytest.fixture
    def relay_log(self) -> Iterator[LogWaiter]:
        with listening(SUPERVISOR_LOGGER, RELAY_LOGGER, SEND_LOGGER) as waiter:
            yield waiter

    @pytest.fixture
    def relaying(
        self,
        committed_app: Flask,
        committed_controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        supervise: Supervise,
    ) -> tuple[str, uuid.UUID, list[str], list[int]]:
        """A Session's turn in flight, its first lines recorded by its relay:
        the controller session's name, the Session's id, the turn's lines and
        the recorded ones' offsets."""
        container = committed_app.container
        relays, coordinator = _relay_service(container, supervise)
        name = _headless(fake_controller, committed_controller_client)
        run_id, person_id = _committed_session(container, name)
        coordinator.fire_startup()
        _send_committed(container, relays, run_id, person_id)
        lines = raw_turn("turn_tool")
        offsets = fake_controller.play(ENV, name, lines[:11])
        wait_until(
            lambda: (
                _claude_committed(container, run_id) == _recorded(lines[:11], offsets)
            ),
            "the first lines recorded",
        )
        return name, run_id, lines, offsets

    def _assert_resumed(
        self,
        container: ServiceContainer,
        run_id: uuid.UUID,
        name: str,
        lines: list[str],
        offsets: list[int],
        second: list[int],
    ) -> None:
        """Turn 1 ended by the server, with no result; the server's record
        outside any Turn; Turn 2, "continue", relayed from offset 0 of the new
        controller session to its result, under the name the gone one had."""
        records = _committed_records(container, run_id)
        first_turn = [s.record.seq for s in records if s.turn == 1]
        [gone] = [
            s
            for s in records
            if s.record.kind_code == RecordKind.SERVER
            and s.record.payload["type"] == SESSION_GONE
        ]
        assert gone.turn is None
        assert "404 not-found" in gone.record.payload["reason"]
        assert max(first_turn) < gone.record.seq
        assert all(s.turn == 2 for s in records if s.record.seq > gone.record.seq)
        assert [s.turn for s in records if s.record.kind_code == RecordKind.RESULT] == [
            2
        ]
        resumed = [
            (s.record.controller_session, s.record.raw_offset)
            for s in records
            if s.turn == 2 and s.record.kind_code == RecordKind.CLAUDE
        ]
        text = raw_turn("turn_text")
        assert resumed == [(name, offset) for offset, _ in _recorded(text, second)]
        assert _claude_committed(container, run_id) == (
            _recorded(lines[:11], offsets) + _recorded(text, second)
        )
        [brief, carried_on] = _committed_turns(container, run_id)
        assert brief.ended_at is not None and brief.error is None
        assert (carried_on.message, carried_on.author_user_id) == (CONTINUE, None)
        assert carried_on.cause_code is TurnCause.CARRY_ON
        assert carried_on.ended_at is not None
        run = _read(container, run_id)
        assert run.controller_session == name
        assert run.conversation_id == json.loads(lines[0])["session_id"]

    def test_an_environment_restart_is_waited_for_then_resumed_and_continued(
        self,
        committed_app: Flask,
        fake_controller: ServedFakeController,
        relaying: tuple[str, uuid.UUID, list[str], list[int]],
        relay_log: LogWaiter,
    ) -> None:
        container = committed_app.container
        name, run_id, lines, offsets = relaying

        fake_controller.restart(ENV)

        relay_log.wait_for(
            rf"Environment {ENV} is not running: waiting for it to settle"
        )
        wait_until(
            lambda: _line_text(container, run_id) == "Env-A is restarting…",
            "the line says it restarts",
        )
        assert _read(container, run_id).state_code == SessionState.RUNNING
        fake_controller.set_status(ENV, "running")
        relay_log.wait_for(
            rf"Session {run_id} lost controller session {name}; resumed as "
            rf"{name} in environment {ENV}"
        )
        wait_until(
            lambda: fake_controller.session(ENV, name).status == "busy",
            "the continue sent",
        )
        # The resume moved the line on, before its Turn was sent.
        line = _read(container, run_id).current_line
        assert line is not None and line["state"] == "thinking"
        assert (
            fake_controller.session(ENV, name).session_id
            == json.loads(lines[0])["session_id"]
        )
        second = _turn_of(fake_controller, name, raw_turn("turn_text"))
        _idle(container, run_id)

        self._assert_resumed(container, run_id, name, lines, offsets, second)
        assert [
            (s.turn, s.record.payload)
            for s in _committed_records(container, run_id)
            if s.record.kind_code == RecordKind.SERVER
            and s.record.payload["type"] == RESTARTING
        ] == [(1, {"type": RESTARTING, "text": "Env-A is restarting…"})]
        path = f"GET /environments/{ENV}/sessions/headless/{name}/response"
        recreated = max(
            index
            for index, call in enumerate(fake_controller.calls)
            if call == f"POST /environments/{ENV}/sessions/headless"
        )
        assert [c for c in fake_controller.calls[recreated:] if c.startswith(path)][
            0
        ] == f"{path}?format=raw&offset=0"

    def test_a_controller_session_gone_under_a_run_is_resumed(
        self,
        committed_app: Flask,
        committed_controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        relaying: tuple[str, uuid.UUID, list[str], list[int]],
        relay_log: LogWaiter,
    ) -> None:
        container = committed_app.container
        name, run_id, lines, offsets = relaying

        committed_controller_client.sessions.end_session(ENV, name)

        relay_log.wait_for(rf"Session {run_id} lost controller session {name}; .*")
        wait_until(
            lambda: fake_controller.session(ENV, name).status == "busy",
            "the continue sent",
        )
        second = _turn_of(fake_controller, name, raw_turn("turn_text"))
        _idle(container, run_id)

        self._assert_resumed(container, run_id, name, lines, offsets, second)
        assert not relay_log.matching(r"Environment .* waiting for it to settle")

    def test_the_resumes_token_hash_is_committed_before_its_turn_is_sent(
        self,
        committed_app: Flask,
        supervise: Supervise,
        relay_log: LogWaiter,
    ) -> None:
        container = committed_app.container
        fake = _SendWatched(keepalive_seconds=0.2)
        try:
            client = client_of(container, fake)
            relays, coordinator = _relay_service(container, supervise, mcp_url=MCP_URL)
            name = _headless(fake, client)
            run_id, person_id = _committed_session(container, name)
            coordinator.fire_startup()
            _send_committed(container, relays, run_id, person_id)
            before = _read(container, run_id).token_hash
            at_send: list[tuple[str, str]] = []
            fake.on_send = lambda sent: at_send.append(
                (sent, _read(container, run_id).token_hash)
            )

            client.sessions.end_session(ENV, name)

            relay_log.wait_for(rf"Session {run_id} lost controller session {name}; .*")
            wait_until(
                lambda: fake.session(ENV, name).status == "busy",
                "the continue sent",
            )
            token = _token(fake.session(ENV, name).create_body)
            assert at_send == [(name, token_hash(token))]
            assert token_hash(token) != before
        finally:
            fake.close()

    def test_a_restart_before_the_first_line_resumes_with_the_ended_turns_message(
        self,
        committed_app: Flask,
        committed_controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        supervise: Supervise,
        relay_log: LogWaiter,
    ) -> None:
        container = committed_app.container
        relays, coordinator = _relay_service(container, supervise)
        name = _headless(fake_controller, committed_controller_client)
        run_id, person_id = _committed_session(container, name)
        coordinator.fire_startup()
        _send_committed(container, relays, run_id, person_id)

        fake_controller.restart(ENV)

        relay_log.wait_for(
            rf"Environment {ENV} is not running: waiting for it to settle"
        )
        # No line was recorded: there is no conversation to carry on.
        assert _read(container, run_id).conversation_id is None
        fake_controller.set_status(ENV, "running")
        relay_log.wait_for(rf"Session {run_id} lost controller session {name}; .*")
        wait_until(
            lambda: fake_controller.session(ENV, name).status == "busy",
            "the brief sent again",
        )
        _turn_of(fake_controller, name, raw_turn("turn_text"))
        _idle(container, run_id)
        brief, again = _committed_turns(container, run_id)
        assert (again.message, again.author_user_id) == (brief.message, None)
        assert brief.message == "Rename the badge"

    def test_a_continuations_restart_before_its_first_line_resumes_with_its_message(
        self,
        committed_app: Flask,
        committed_controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        supervise: Supervise,
        relay_log: LogWaiter,
    ) -> None:
        container = committed_app.container
        relays, coordinator = _relay_service(container, supervise)
        # A continuation carries on the run's conversation from its placement.
        conversation = "5b0e7c2a-9d41-4f36-8a1e-3c7d6f2b9e10"
        fake_controller.add_environment(ENV, status="running")
        name = _carrying_on(committed_controller_client, conversation)
        run_id, person_id = _committed_session(container, name)
        with scoped_session(container) as db:
            db.get_one(models.Session, run_id).conversation_id = conversation
        coordinator.fire_startup()
        _send_committed(container, relays, run_id, person_id)

        fake_controller.restart(ENV)

        relay_log.wait_for(
            rf"Environment {ENV} is not running: waiting for it to settle"
        )
        fake_controller.set_status(ENV, "running")
        relay_log.wait_for(rf"Session {run_id} lost controller session {name}; .*")
        wait_until(
            lambda: fake_controller.session(ENV, name).status == "busy",
            "its message sent again",
        )
        assert fake_controller.session(ENV, name).session_id == conversation
        _turn_of(fake_controller, name, raw_turn("turn_text"))
        _idle(container, run_id)
        brief, again = _committed_turns(container, run_id)
        assert (again.message, again.author_user_id) == (brief.message, None)
        assert brief.message == "Rename the badge"

    def test_an_environment_stopped_under_a_run_stops_it(
        self,
        committed_app: Flask,
        committed_controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        relaying: tuple[str, uuid.UUID, list[str], list[int]],
        relay_log: LogWaiter,
    ) -> None:
        container = committed_app.container
        name, run_id, lines, offsets = relaying

        committed_controller_client.environments.stop_environment(ENV)

        wait_until(
            lambda: _read(container, run_id).state_code == SessionState.STOPPED,
            "the session stopped",
        )
        run = _read(container, run_id)
        assert (run.stopped_by_user_id, run.current_line) == (None, None)
        assert run.controller_session == name
        last = _committed_records(container, run_id)[-1]
        assert (last.turn, last.record.payload["cause"]) == (
            1,
            StopCause.ENVIRONMENT_STOPPED,
        )
        [turn] = _committed_turns(container, run_id)
        assert turn.ended_at == run.stopped_at
        assert _claude_committed(container, run_id) == _recorded(lines[:11], offsets)
        assert fake_controller.sessions(ENV) == []
        assert relay_log.matching(rf"Session {run_id} stopped under its turn: .*")


def _line_text(container: ServiceContainer, run_id: uuid.UUID) -> str | None:
    line = _read(container, run_id).current_line
    return None if line is None else line.get("text")
