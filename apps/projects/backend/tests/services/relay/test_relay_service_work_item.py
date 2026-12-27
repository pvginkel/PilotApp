"""The relay at a work item's turn's end (decision 44; F125). The relay's run is called as its loop calls it, once the fake holds the turn."""

import json
from typing import Any

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app import models
from app.database import scoped_session
from app.engine.bus import EngineEvent, ProjectChanged, TreeHashMoved, WorkMoved
from app.engine.paths import TIMELINE, tree_path
from app.models import Item, Project, Turn, Work
from app.models.reference import SessionState, TurnCause
from app.services.brief_service import RESTARTED
from app.services.container import ServiceContainer
from app.services.fake_controller_state import FinishOutcome
from app.services.job_service import NEXT_TITLE
from app.services.relay_service import CONTINUE, RelayService
from app.services.supervisor import LoopHandle
from app.services.turn_end_read_service import READ_JOB
from tests.services.relay.support import (
    ENV,
    NOTES,
    RESTART_BRIEF,
    TURN_CAME_BACK_EMPTY,
    _item_done,
    _jobs_after,
    _moves,
    _opened,
    _relay,
    _send,
    _turn_of,
    _turn_saying,
)
from tests.support.fake_controller import ServedFakeController, raw_turn

pytestmark = pytest.mark.usefixtures("store")


def _job_after(db: DbSession, run: models.Session) -> Work:
    """The job placed after the run's turn (design 3 D2)."""
    return db.scalars(select(Work).where(Work.trigger_item_id == run.id)).one()


class TestRelayWorkItem:
    """A work item's turn's end (decision 44; DB Session State, F125)."""

    @pytest.mark.parametrize("outcome", ["success", "error", "interrupted"])
    def test_its_end_opens_the_slot_once_it_commits(
        self,
        session: DbSession,
        relays: RelayService,
        fake_controller: ServedFakeController,
        controller_session: str,
        work_item: models.Session,
        outcome: FinishOutcome,
    ) -> None:
        """F143.4: a work item ending opens the gate."""
        _send(relays, session, work_item)
        opened = _opened(relays)
        _turn_of(fake_controller, controller_session, raw_turn("turn_text"), outcome)

        _relay(relays, work_item)

        assert work_item.state_code != SessionState.RUNNING
        assert opened.calls == 1

    @pytest.mark.parametrize(
        ("outcome", "result", "state", "error"),
        [
            ("error", "The tests failed.", SessionState.FAILED, "The tests failed."),
            ("error", "", SessionState.FAILED, "The turn ended in an error"),
            (
                "spawn-failure",
                "claude would not start",
                SessionState.FAILED,
                "claude would not start",
            ),
            ("ended", "", SessionState.FAILED, "The turn ended in an error"),
            ("interrupted", "", SessionState.STOPPED, None),
        ],
    )
    def test_a_turn_that_did_not_end_well_leaves_the_item_open_waiting_on_you(
        self,
        session: DbSession,
        relays: RelayService,
        fake_controller: ServedFakeController,
        controller_session: str,
        project: Project,
        work_item: models.Session,
        engine_events: list[EngineEvent],
        outcome: FinishOutcome,
        result: str,
        state: SessionState,
        error: str | None,
    ) -> None:
        turn = _send(relays, session, work_item)
        _turn_of(
            fake_controller, controller_session, raw_turn("turn_text"), outcome, result
        )

        _relay(relays, work_item)

        # The badge counts it: the project's screens are read again (R20).
        assert _moves(engine_events)[-2:] == [
            WorkMoved(project.id, work_item.id),
            ProjectChanged(project.id),
        ]

        assert work_item.state_code == state
        assert turn.ended_at is not None
        assert turn.error == error
        # A turn's failure is its Turn's; the Session's error is a create's.
        assert work_item.error is None
        assert work_item.current_line is None
        assert _item_done(session, work_item) == (None, None, None)

    def test_a_turn_that_ended_well_makes_the_item_done(
        self,
        session: DbSession,
        relays: RelayService,
        fake_controller: ServedFakeController,
        controller_session: str,
        project: Project,
        work_item: models.Session,
        engine_events: list[EngineEvent],
    ) -> None:
        turn = _send(relays, session, work_item)
        _turn_of(fake_controller, controller_session, raw_turn("turn_text"))
        engine_events.clear()

        _relay(relays, work_item)

        assert work_item.state_code == SessionState.IDLE
        assert turn.error is None
        assert _item_done(session, work_item) == (turn.ended_at, "turn_ended", None)
        assert ProjectChanged(project.id) in engine_events

    @pytest.mark.parametrize(
        ("outcome", "read"),
        [("success", True), ("error", False), ("interrupted", False)],
    )
    def test_a_run_that_ended_well_has_its_documents_read_once_it_commits(
        self,
        session: DbSession,
        container: ServiceContainer,
        relays: RelayService,
        fake_controller: ServedFakeController,
        controller_session: str,
        project: Project,
        work_item: models.Session,
        outcome: FinishOutcome,
        read: bool,
    ) -> None:
        # A stopped or failed run's documents await the end of its Resume's.
        container.document_service().register(project, work_item, NOTES)
        _send(relays, session, work_item)
        _turn_of(fake_controller, controller_session, raw_turn("turn_text"), outcome)

        _relay(relays, work_item)

        # Its read loop waits for a STARTUP that never fires here, and a
        # second request of it is none.
        requested = not relays._supervisor.start_loop(
            READ_JOB, lambda handle: None, key=str(work_item.id)
        )
        assert requested is read
        # The job after its turn waits for the reads (design 3 D2).
        assert _jobs_after(session, work_item.id) == []

    @pytest.mark.parametrize(
        ("outcome", "jobs"),
        [
            ("success", [NEXT_TITLE]),
            ("error", []),
            ("ended", []),
            ("interrupted", []),
        ],
    )
    def test_a_run_that_registered_nothing_has_its_job_at_its_end_if_it_ended_well(
        self,
        session: DbSession,
        relays: RelayService,
        fake_controller: ServedFakeController,
        controller_session: str,
        project: Project,
        work_item: models.Session,
        outcome: FinishOutcome,
        jobs: list[str],
    ) -> None:
        """Design 3 D2: a run whose turn failed, or was interrupted, waits
        on a person, and gets no job."""
        _send(relays, session, work_item)
        _turn_of(fake_controller, controller_session, raw_turn("turn_text"), outcome)

        _relay(relays, work_item)

        assert _jobs_after(session, work_item.id) == jobs

    def test_each_record_that_moves_its_line_moves_the_item_alone(
        self,
        session: DbSession,
        relays: RelayService,
        fake_controller: ServedFakeController,
        controller_session: str,
        project: Project,
        work_item: models.Session,
        engine_events: list[EngineEvent],
    ) -> None:
        _send(relays, session, work_item)
        _turn_of(fake_controller, controller_session, raw_turn("turn_tool"))
        engine_events.clear()

        _relay(relays, work_item)

        moved = WorkMoved(project.id, work_item.id)
        # The tool call's block start, its `assistant` line, its result, the
        # text block's start and its `assistant` line move the line; the
        # `system`, `rate_limit_event` and `result` lines and the deltas do
        # not. The turn's end moves its state, and makes it done, placing the
        # job after it.
        assert _moves(engine_events) == [
            *[moved] * 5,
            ProjectChanged(project.id),
            WorkMoved(project.id, _job_after(session, work_item).id),
            moved,
        ]

    def test_a_calls_block_start_names_it_until_its_line_fills_its_input_in(
        self,
        session: DbSession,
        relays: RelayService,
        fake_controller: ServedFakeController,
        controller_session: str,
        work_item: models.Session,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """P-48 (V16): the line between two tool calls names the one whose
        input streams in."""
        _send(relays, session, work_item)
        _turn_of(fake_controller, controller_session, raw_turn("turn_tool"))
        lines: list[Any] = []
        moved = relays._moved

        def seen(db: DbSession, run: models.Session, **kwargs: Any) -> None:
            lines.append(run.current_line)
            moved(db, run, **kwargs)

        monkeypatch.setattr(relays, "_moved", seen)

        _relay(relays, work_item)

        streaming, called = lines[:2]
        assert (streaming["state"], streaming["step"]) == (
            "working",
            {"tool": "Read", "input": None},
        )
        assert called == {
            "state": "working",
            "since": streaming["since"],
            "step": {"tool": "Read", "input": {"file_path": "/work/Example/README.md"}},
        }

    def test_a_resume_of_its_gone_controller_session_moves_the_item(
        self,
        session: DbSession,
        relays: RelayService,
        fake_controller: ServedFakeController,
        project: Project,
        work_item: models.Session,
        engine_events: list[EngineEvent],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        _send(relays, session, work_item)
        fake_controller.restart(ENV)
        fake_controller.set_status(ENV, "running")
        handle = LoopHandle(f"relay:{work_item.id}")
        resume = relays._resume

        def resume_once(*args: Any) -> None:
            resume(*args)
            handle._request_stop()

        monkeypatch.setattr(relays, "_resume", resume_once)
        engine_events.clear()

        relays.relay(work_item.id, handle)

        # The re-create leaves it idle, and the resume's Turn runs it again
        # on a line moved on: the browsers read the item and the project again
        # (F71).
        assert work_item.state_code == SessionState.RUNNING
        line = work_item.current_line
        assert line is not None and line["state"] == "thinking"
        assert _moves(engine_events) == [
            WorkMoved(project.id, work_item.id),
            ProjectChanged(project.id),
        ]

    def test_a_resume_of_its_gone_controller_session_moves_the_timeline(
        self,
        session: DbSession,
        container: ServiceContainer,
        relays: RelayService,
        fake_controller: ServedFakeController,
        project: Project,
        work_item: models.Session,
        engine_events: list[EngineEvent],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        _send(relays, session, work_item)
        gone = work_item.token_hash
        fake_controller.restart(ENV)
        fake_controller.set_status(ENV, "running")
        handle = LoopHandle(f"relay:{work_item.id}")
        resume = relays._resume

        def resume_once(*args: Any) -> None:
            resume(*args)
            handle._request_stop()

        monkeypatch.setattr(relays, "_resume", resume_once)
        engine_events.clear()

        relays.relay(work_item.id, handle)

        # Its new controller session is the one its row names.
        assert work_item.token_hash != gone
        timeline = container.view_service().timeline(project)
        [row] = json.loads(timeline.text)["items"]
        assert row["session"] == work_item.controller_session
        # The re-create leaves it idle and the resume runs it again, each
        # telling the hash it leaves: the last is the file's as committed.
        assert [
            event
            for event in engine_events
            if isinstance(event, TreeHashMoved)
            and event.path == tree_path(project, TIMELINE)
        ][-1:] == [TreeHashMoved(tree_path(project, TIMELINE), timeline.hash)]
        assert row["state"] == "running"

    @pytest.mark.parametrize(
        ("restart", "kinds", "result", "done"),
        [
            pytest.param(True, (), "", False, id="restart-empty"),
            pytest.param(True, (), "Carrying on.", True, id="restart-result-text"),
            pytest.param(True, ("text",), "", True, id="restart-text"),
            pytest.param(True, ("tool_use",), "", True, id="restart-tool-call"),
            pytest.param(False, (), "", True, id="resume-empty"),
        ],
    )
    def test_the_turn_its_restart_left_it_fails_it_only_when_it_came_back_empty(
        self,
        session: DbSession,
        container: ServiceContainer,
        relays: RelayService,
        fake_controller: ServedFakeController,
        controller_session: str,
        project: Project,
        work_item: models.Session,
        restart: bool,
        kinds: tuple[str, ...],
        result: str,
        done: bool,
    ) -> None:
        """A person's Resume, "continue", ends as any turn ends (F67.2); the
        restart's turn that said nothing and called nothing fails the item,
        its documents unread until its Resume's run ends (F71)."""
        container.document_service().register(project, work_item, NOTES)
        message = (
            f"{RESTARTED} You registered no documents. Your brief again, whole:"
            f"\n\n{RESTART_BRIEF}"
            if restart
            else CONTINUE
        )
        turn = _send(relays, session, work_item, message)
        _turn_of(
            fake_controller, controller_session, _turn_saying(*kinds), result=result
        )

        _relay(relays, work_item)

        requested = not relays._supervisor.start_loop(
            READ_JOB, lambda handle: None, key=str(work_item.id)
        )
        assert requested is done
        if done:
            assert (work_item.state_code, turn.error) == (SessionState.IDLE, None)
            assert _item_done(session, work_item) == (turn.ended_at, "turn_ended", None)
        else:
            assert (work_item.state_code, turn.error) == (
                SessionState.FAILED,
                TURN_CAME_BACK_EMPTY,
            )
            assert work_item.error is None
            assert _item_done(session, work_item) == (None, None, None)
            assert _jobs_after(session, work_item.id) == []

    def test_a_send_to_a_stopped_item_moves_its_state(
        self,
        container: ServiceContainer,
        relays: RelayService,
        project: Project,
        work_item: models.Session,
        engine_events: list[EngineEvent],
    ) -> None:
        work_item.state_code = SessionState.STOPPED

        with scoped_session(container) as db:
            relays.send(db, work_item.id, CONTINUE, TurnCause.RESUME)

        assert work_item.state_code == SessionState.RUNNING
        assert _moves(engine_events) == [
            WorkMoved(project.id, work_item.id),
            ProjectChanged(project.id),
        ]

    def test_a_send_committed_before_the_turns_end_keeps_the_item_open(
        self,
        session: DbSession,
        relays: RelayService,
        fake_controller: ServedFakeController,
        controller_session: str,
        work_item: models.Session,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        lines = raw_turn("turn_text")
        _send(relays, session, work_item, "One")
        _turn_of(fake_controller, controller_session, lines)
        sent: list[Turn] = []
        end_turn = relays._end_turn

        def send_first(*args: Any) -> None:
            sent.append(_send(relays, session, work_item, CONTINUE))
            end_turn(*args)

        monkeypatch.setattr(relays, "_end_turn", send_first)
        _relay(relays, work_item)
        monkeypatch.undo()

        assert work_item.state_code == SessionState.RUNNING
        assert _item_done(session, work_item) == (None, None, None)

        # The server's own turn stays inside the one item (F26.7).
        _turn_of(fake_controller, controller_session, lines)
        _relay(relays, work_item)

        [second] = sent
        assert work_item.state_code == SessionState.IDLE
        assert _item_done(session, work_item) == (
            second.ended_at,
            "turn_ended",
            None,
        )
        # The job after its turn is placed at the run's end alone.
        assert session.scalars(select(Item).order_by(Item.seq)).all() == [
            session.get_one(Item, work_item.id),
            session.get_one(Item, _job_after(session, work_item).id),
        ]
