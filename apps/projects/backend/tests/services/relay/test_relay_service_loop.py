"""The relay's loop (design 2 §9; D004). The loop's tests run it on a database of its own, from the send's commit, as the supervisor does."""

import json
import threading
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from flask import Flask
from sqlalchemy import text as sql
from sqlalchemy.orm import Session as DbSession

from app import extensions, models
from app.database import scoped_session
from app.engine.documents import DocumentService
from app.engine.record_close import MARKED, TURN_ENDED
from app.models import Chat, Document, Item, Project, Turn, User
from app.models.reference import (
    ChatKind,
    ProjectState,
    RecordKind,
    SessionState,
    TurnCause,
    UserKind,
    WorkTrigger,
)
from app.schemas.timeline_work import StopCause
from app.services.container import ServiceContainer
from app.services.controller_problems import ControllerProblem
from app.services.job_service import NEXT_TITLE
from app.services.pilot_server import token_hash
from app.services.pilot_store_brain import Brain
from app.services.pilot_work_service import Worker
from app.services.relay_service import RELAYS_RUNNING, RelayService, _opening
from tests.services.relay.support import (
    CREATABLE,
    ENV,
    MCP_URL,
    NOTES,
    SUBJECT,
    SUPERVISOR_LOGGER,
    _claude_committed,
    _committed_session,
    _committed_turns,
    _environment_row,
    _headless,
    _idle,
    _jobs_after,
    _read,
    _recorded,
    _records,
    _relay_service,
    _running_committed,
    _send_committed,
    _SendWatched,
    _turn_of,
)
from tests.support.environments import store_environment
from tests.support.fake_controller import (
    ControllerClient,
    ServedFakeController,
    client_of,
    raw_turn,
)
from tests.support.locks import in_thread, lock_waits
from tests.support.supervisor import (
    WAIT_SECONDS,
    LogWaiter,
    Supervise,
    listening,
    metric_value,
    reconciled,
    wait_until,
)

pytestmark = pytest.mark.usefixtures("store")


TOKEN = "the-runs-token"


def _committed_wait_run(
    container: ServiceContainer, controller_session: str
) -> tuple[uuid.UUID, uuid.UUID, uuid.UUID]:
    """A person, an open project, its timed wait and the wait's run, an idle
    `wait_fired` job on the fake's headless session, committed: the run's
    id, the wait's and the person's."""
    with scoped_session(container) as db:
        store_environment(db)
        person = User(
            kind_code=UserKind.PERSON,
            subject=SUBJECT,
            handle="ada",
            name="Ada Example",
            avatar_slot=1,
        )
        db.add(person)
        db.flush()
        project = Project(
            created_by_user_id=person.id,
            state_code=ProjectState.OPEN,
            slug="camp",
            name="Camp",
        )
        db.add(project)
        _environment_row(db)
        run = models.Session(
            project_id=project.id,
            environment_id=ENV,
            kind_code="job",
            cwd="/work/PilotProjects",
            controller_session=controller_session,
            token_hash=uuid.uuid4().hex,
            state_code=SessionState.IDLE,
        )
        db.add(run)
        db.flush()
        wait = container.wait_service().add_timed_wait(
            project, run, "The release", datetime.now(UTC) + timedelta(hours=1), None
        )
        container.record_service().place_work(
            project,
            run,
            "Checking the wait",
            trigger=WorkTrigger.WAIT_FIRED,
            trigger_item_id=wait.id,
        )
        return run.id, wait.id, person.id


def _bearer(container: ServiceContainer, run_id: uuid.UUID) -> None:
    """The Session's bearer `TOKEN`, committed."""
    with scoped_session(container) as db:
        db.get_one(models.Session, run_id).token_hash = token_hash(TOKEN)


def _written_turn(container: ServiceContainer, run_id: uuid.UUID) -> int:
    """The Session `starting` with its first Turn written before its send,
    as a start writes its brief, committed; the Turn's id."""
    with scoped_session(container) as db:
        run = db.get_one(models.Session, run_id)
        run.state_code = SessionState.STARTING
        run.turns = 1
        written = Turn(
            session_id=run_id,
            seq=1,
            message="Check the wait",
            started_at=datetime.now(UTC),
            cause_code=TurnCause.BRIEF,
        )
        db.add(written)
        db.flush()
        return written.id


def _turn_sent(container: ServiceContainer, relays: RelayService, turn_id: int) -> None:
    with scoped_session(container) as db:
        assert relays.send_turn(db, turn_id).error is None


def _held_after_the_controllers_202(
    monkeypatch: pytest.MonkeyPatch,
) -> tuple[threading.Event, threading.Event]:
    """Each send held once the controller has its turn, before its
    transaction goes on: set the first event then, and wait for the second."""
    holding, release = threading.Event(), threading.Event()
    for method in ("_deliver_resuming", "_deliver_once"):
        delivered = getattr(RelayService, method)

        def held(self: RelayService, *args: Any, delivered: Any = delivered) -> None:
            delivered(self, *args)
            holding.set()
            assert release.wait(WAIT_SECONDS)

        monkeypatch.setattr(RelayService, method, held)
    return holding, release


def _close_wait(
    container: ServiceContainer, run_id: uuid.UUID, wait_id: uuid.UUID
) -> None:
    """The run's own `done` on its wait, through pilot-store."""
    with scoped_session(container) as db:
        run = db.get_one(models.Session, run_id)
        container.pilot_store_service().mark(
            Brain(run.id, run.project_id, run.kind_code),
            wait_id,
            "done",
            None,
            None,
            note="Read the release notes at noon; the deploy started.",
        )


def _closed_by(container: ServiceContainer, wait_id: uuid.UUID) -> tuple[Any, ...]:
    with scoped_session(container) as db:
        wait = db.get_one(Item, wait_id)
        return wait.done_cause_code, wait.consumed_session_id


class TestRelayLoop:
    @pytest.fixture
    def loop_log(self) -> Iterator[LogWaiter]:
        with listening(SUPERVISOR_LOGGER) as waiter:
            yield waiter

    @pytest.fixture
    def running(
        self,
        committed_app: Flask,
        committed_controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        supervise: Supervise,
    ) -> tuple[RelayService, str, uuid.UUID, uuid.UUID]:
        """The relays after STARTUP, its reconciles run, on a database of their
        own, and an idle Session: the service, the controller session's name,
        the Session's id and its person's. A reconcile run after the test
        commits a turn in flight starts a relay of its own for it."""
        container = committed_app.container
        relays, coordinator = _relay_service(container, supervise)
        name = _headless(fake_controller, committed_controller_client)
        run_id, person_id = _committed_session(container, name)
        coordinator.fire_startup()
        reconciled(relays._supervisor)
        return relays, name, run_id, person_id

    def test_a_send_that_re_created_its_gone_session_goes_out_once_its_token_commits(
        self,
        committed_app: Flask,
        supervise: Supervise,
        loop_log: LogWaiter,
    ) -> None:
        """R17: the new session's first tool call finds its token's hash (V17)."""
        container = committed_app.container
        fake = _SendWatched(keepalive_seconds=0.2)
        try:
            client = client_of(container, fake)
            relays, coordinator = _relay_service(container, supervise, MCP_URL)
            name = _headless(fake, client)
            run_id, person_id = _committed_session(container, name)
            before = _read(container, run_id).token_hash
            coordinator.fire_startup()
            client.sessions.end_session(ENV, name)
            hashes: list[str] = []
            fake.on_send = lambda to: hashes.append(_read(container, run_id).token_hash)

            _send_committed(container, relays, run_id, person_id)

            loop_log.wait_for(rf"Loop relay:{run_id} started")
            wait_until(lambda: bool(hashes), "the message sent anew")
            created = _read(container, run_id)
            _turn_of(fake, created.controller_session or "", raw_turn("turn_text"))
            _idle(container, run_id)
        finally:
            fake.close()

        # Nothing went to the gone session: its read found none.
        assert hashes == [created.token_hash]
        assert created.token_hash != before

    def test_a_work_items_run_that_ends_well_has_its_documents_read(
        self,
        committed_app: Flask,
        fake_controller: ServedFakeController,
        running: tuple[RelayService, str, uuid.UUID, uuid.UUID],
        loop_log: LogWaiter,
    ) -> None:
        container = committed_app.container
        relays, name, run_id, person_id = running
        fake_controller.put_file(ENV, NOTES, b"# Notes\n\nThe lake.\n")
        with scoped_session(container) as db:
            run = db.get_one(models.Session, run_id)
            project = db.get_one(Project, run.project_id)
            container.record_service().place_work(project, run, "Renaming the badge")
            item_id = container.document_service().register(project, run, NOTES).item.id
        _send_committed(container, relays, run_id, person_id)
        loop_log.wait_for(rf"Loop relay:{run_id} started")

        _turn_of(fake_controller, name, raw_turn("turn_text"))

        loop_log.wait_for(rf"Loop read:{run_id} ended")
        with scoped_session(container) as db:
            document = db.get_one(Document, item_id)
            assert document.published_text == "# Notes\n\nThe lake.\n"

    def test_a_workers_turn_end_takes_the_projects_row_before_the_sessions(
        self,
        committed_app: Flask,
        fake_controller: ServedFakeController,
        running: tuple[RelayService, str, uuid.UUID, uuid.UUID],
        loop_log: LogWaiter,
    ) -> None:
        # The start's lock order (P-45; slice 025's ruling on A1): the job
        # after its turn is placed under the project's row, taken first.
        container = committed_app.container
        relays, name, run_id, person_id = running
        with scoped_session(container) as db:
            run = db.get_one(models.Session, run_id)
            project_id = run.project_id
            container.record_service().place_work(
                db.get_one(Project, project_id), run, "Renaming the badge"
            )
        _send_committed(container, relays, run_id, person_id)
        loop_log.wait_for(rf"Loop relay:{run_id} started")
        with committed_app.app_context():
            engine = extensions.db.engine

        with engine.connect() as holder:
            holder.execute(
                sql("SELECT id FROM projects WHERE id = :id FOR KEY SHARE"),
                {"id": project_id},
            )
            _turn_of(fake_controller, name, raw_turn("turn_text"))
            wait_until(lambda: lock_waits(container) == 1, "the turn's end waits")
            with engine.connect() as other:
                other.execute(
                    sql("SELECT id FROM sessions WHERE id = :id FOR UPDATE NOWAIT"),
                    {"id": run_id},
                )
                other.rollback()
            assert _read(container, run_id).state_code is SessionState.RUNNING
            holder.rollback()

        def placed() -> list[str]:
            with scoped_session(container) as db:
                return _jobs_after(db, run_id)

        wait_until(lambda: placed() == [NEXT_TITLE], "the job placed")
        assert _read(container, run_id).state_code is SessionState.IDLE

    def test_an_unattended_drafts_chat_end_takes_the_projects_row_as_create_does(
        self,
        committed_app: Flask,
        fake_controller: ServedFakeController,
        running: tuple[RelayService, str, uuid.UUID, uuid.UUID],
        loop_log: LogWaiter,
    ) -> None:
        """Create takes the project's row for update: the turn's end takes it
        so from the start, before the Session's (the start's lock order),
        where any other chat's end takes it shared (DB 342)."""
        container = committed_app.container
        relays, name, run_id, person_id = running
        with scoped_session(container) as db:
            run = db.get_one(models.Session, run_id)
            project_id = run.project_id
            run.kind_code = "chat"
            db.flush()
            db.add(
                Chat(
                    id=run_id,
                    project_id=project_id,
                    session_kind_code="chat",
                    kind_code=ChatKind.DEFINITION,
                )
            )
            project = db.get_one(Project, project_id)
            project.unattended = True
            container.document_service().bear_draft(project, CREATABLE)
        _send_committed(container, relays, run_id, person_id)
        loop_log.wait_for(rf"Loop relay:{run_id} started")
        with committed_app.app_context():
            engine = extensions.db.engine

        with engine.connect() as holder:
            holder.execute(
                sql("SELECT id FROM projects WHERE id = :id FOR KEY SHARE"),
                {"id": project_id},
            )
            _turn_of(fake_controller, name, raw_turn("turn_text"))
            wait_until(lambda: lock_waits(container) == 1, "the turn's end waits")
            with engine.connect() as other:
                other.execute(
                    sql("SELECT id FROM sessions WHERE id = :id FOR UPDATE NOWAIT"),
                    {"id": run_id},
                )
                other.rollback()
            assert _read(container, run_id).state_code is SessionState.RUNNING
            holder.rollback()

        def opened() -> bool:
            with scoped_session(container) as db:
                state = db.get_one(Project, project_id).state_code
                return state is ProjectState.OPEN

        wait_until(opened, "the draft created")

    @pytest.mark.parametrize("met", ["its stop", "its lock let go"])
    def test_a_resume_takes_the_projects_row_before_the_sessions_and_its_create(
        self,
        committed_app: Flask,
        committed_controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        running: tuple[RelayService, str, uuid.UUID, uuid.UUID],
        met: str,
    ) -> None:
        """P-356: a resume of a gone controller session meeting a transaction
        that holds the project's row for update and then takes the Session's,
        as a take-over, Pilot's stop or Finish, or a worker's turn end does,
        waits on the row before it locks the Session or calls the controller.
        Both commit: a Session the other stopped is not resumed, and no
        controller session is created for it."""
        container = committed_app.container
        relays, name, run_id, _ = running
        _running_committed(container, run_id)
        committed_controller_client.sessions.end_session(ENV, name)
        with pytest.raises(ControllerProblem) as gone:
            committed_controller_client.sessions.send_message(ENV, name, "continue")
        with scoped_session(container) as db:
            opening = _opening(db, run_id)
            project_id = db.get_one(models.Session, run_id).project_id
        assert opening is not None
        created = _creates(fake_controller)

        holder = container.session_maker()()
        try:
            holder.execute(
                sql("SELECT id FROM projects WHERE id = :id FOR UPDATE"),
                {"id": project_id},
            )
            resuming = in_thread(lambda: relays._resume(opening, gone.value))
            wait_until(lambda: lock_waits(container) == 1, "the resume waiting")
            run = holder.get(models.Session, run_id, with_for_update={"nowait": True})
            assert run is not None
            assert _creates(fake_controller) == created
            if met == "its stop":
                run.state_code = SessionState.STOPPED
                run.stopped_at = datetime.now(UTC)
                holder.commit()
            else:
                holder.rollback()
        finally:
            holder.close()
        resuming.result()

        after = _read(container, run_id)
        turns = _committed_turns(container, run_id)
        if met == "its stop":
            assert after.state_code is SessionState.STOPPED
            assert after.controller_session == name
            assert len(turns) == 1
            assert _creates(fake_controller) == created
        else:
            assert after.state_code is SessionState.RUNNING
            assert turns[-1].cause_code is TurnCause.CARRY_ON
            assert _creates(fake_controller) == created + 1

    @pytest.fixture
    def wait_run(
        self,
        committed_app: Flask,
        committed_controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        supervise: Supervise,
    ) -> tuple[RelayService, str, uuid.UUID, uuid.UUID, uuid.UUID]:
        """The relays after STARTUP, its reconciles run, and an idle wait's
        run, which they read idle: the service, the controller session's
        name, the run's id, its wait's and its person's."""
        container = committed_app.container
        relays, coordinator = _relay_service(container, supervise)
        name = _headless(fake_controller, committed_controller_client)
        run_id, wait_id, person_id = _committed_wait_run(container, name)
        coordinator.fire_startup()
        reconciled(relays._supervisor)
        return relays, name, run_id, wait_id, person_id

    @pytest.mark.parametrize(
        "end", ["its result", "its stop", "its environment's stop"]
    )
    def test_a_wait_runs_turn_end_and_its_waits_close_both_commit(
        self,
        committed_app: Flask,
        fake_controller: ServedFakeController,
        wait_run: tuple[RelayService, str, uuid.UUID, uuid.UUID, uuid.UUID],
        monkeypatch: pytest.MonkeyPatch,
        end: str,
    ) -> None:
        """P-227: the run's `done` on its wait, late, as its turn ends. The
        turn's end takes the project's row before the run's Session, as the
        close does, so the close waits for it, and neither deadlocks."""
        container = committed_app.container
        relays, name, run_id, wait_id, person_id = wait_run
        holding, release = threading.Event(), threading.Event()
        ends: list[uuid.UUID] = []
        turn_ended = DocumentService.turn_ended

        def held_turn_ended(
            self: DocumentService, session: models.Session
        ) -> list[str]:
            ends.append(session.id)
            if not holding.is_set():
                holding.set()
                assert release.wait(WAIT_SECONDS)
            return turn_ended(self, session)

        def stopped() -> None:
            with scoped_session(container) as db:
                opening = _opening(db, run_id)
            assert opening is not None
            if end == "its stop":
                relays._end_stopped(opening, None)
            else:
                relays._stopped_elsewhere(
                    opening, StopCause.ENVIRONMENT_STOPPED, "Env-A stopped"
                )

        monkeypatch.setattr(DocumentService, "turn_ended", held_turn_ended)
        ending = None
        if end == "its result":
            _send_committed(container, relays, run_id, person_id)
            _turn_of(fake_controller, name, raw_turn("turn_text"))
        else:
            _running_committed(container, run_id)
            if end == "its stop":
                with scoped_session(container) as db:
                    run = db.get_one(models.Session, run_id)
                    run.state_code = SessionState.STOPPED
                    run.stopped_at = datetime.now(UTC)
            ending = in_thread(stopped)
        assert holding.wait(WAIT_SECONDS)
        closing = in_thread(lambda: _close_wait(container, run_id, wait_id))
        wait_until(lambda: lock_waits(container) == 1, "the close waiting")
        release.set()

        closing.result()
        if ending is None:
            _idle(container, run_id)
            with scoped_session(container) as db:
                assert db.get_one(Item, run_id).done_cause_code == TURN_ENDED
        else:
            ending.result()
        assert ends == [run_id]
        assert all(turn.ended_at for turn in _committed_turns(container, run_id))
        assert _closed_by(container, wait_id) == (MARKED, run_id)

    @pytest.mark.parametrize("send", ["a send", "a written turn's send"])
    def test_a_wait_runs_send_and_its_waits_close_both_commit(
        self,
        committed_app: Flask,
        wait_run: tuple[RelayService, str, uuid.UUID, uuid.UUID, uuid.UUID],
        monkeypatch: pytest.MonkeyPatch,
        send: str,
    ) -> None:
        """The turn's start: the send takes the project's row before the
        run's Session, as the close does, so a close made while the
        controller's `202` is written waits for it, and neither deadlocks
        (the deadlock a dev environment's suite met, 2026-11-12)."""
        container = committed_app.container
        relays, _, run_id, wait_id, person_id = wait_run
        holding, release = threading.Event(), threading.Event()
        accepted = RelayService._accepted

        def held_accepted(self: RelayService, db: DbSession, turn: Turn) -> None:
            holding.set()
            assert release.wait(WAIT_SECONDS)
            accepted(self, db, turn)

        def sent_turn(turn_id: int) -> None:
            with scoped_session(container) as db:
                assert relays.send_turn(db, turn_id).error is None

        monkeypatch.setattr(RelayService, "_accepted", held_accepted)
        if send == "a send":
            sending = in_thread(
                lambda: _send_committed(container, relays, run_id, person_id)
            )
        else:
            with scoped_session(container) as db:
                run = db.get_one(models.Session, run_id)
                run.state_code = SessionState.STARTING
                run.turns = 1
                written = Turn(
                    session_id=run_id,
                    seq=1,
                    message="Check the wait",
                    started_at=datetime.now(UTC),
                    cause_code=TurnCause.BRIEF,
                )
                db.add(written)
                db.flush()
                turn_id = written.id
            sending = in_thread(lambda: sent_turn(turn_id))
        assert holding.wait(WAIT_SECONDS)
        closing = in_thread(lambda: _close_wait(container, run_id, wait_id))
        wait_until(lambda: lock_waits(container) == 1, "the close waiting")
        release.set()

        sending.result()
        closing.result()
        assert _read(container, run_id).state_code is SessionState.RUNNING
        assert _closed_by(container, wait_id) == (MARKED, run_id)

    @pytest.mark.parametrize("send", ["a send", "a written turn's send"])
    def test_a_brains_call_before_its_sends_commit_is_admitted_once_it_lands(
        self,
        committed_app: Flask,
        wait_run: tuple[RelayService, str, uuid.UUID, uuid.UUID, uuid.UUID],
        monkeypatch: pytest.MonkeyPatch,
        send: str,
    ) -> None:
        """P-226: a pilot-store call the turn makes once the controller
        answered `202`, before the send's commit, waits at the gate for that
        commit and is admitted, never refused "has no turn running"."""
        container = committed_app.container
        relays, _, run_id, _, person_id = wait_run
        _bearer(container, run_id)
        holding, release = _held_after_the_controllers_202(monkeypatch)
        if send == "a send":
            sending = in_thread(
                lambda: _send_committed(container, relays, run_id, person_id)
            )
        else:
            turn_id = _written_turn(container, run_id)
            sending = in_thread(lambda: _turn_sent(container, relays, turn_id))
        assert holding.wait(WAIT_SECONDS)

        def admitted() -> Brain:
            with scoped_session(container):
                return container.pilot_store_service().admit(f"Bearer {TOKEN}")

        admitting = in_thread(admitted)
        wait_until(lambda: lock_waits(container) == 1, "the call waiting")
        release.set()

        sending.result()
        run = _read(container, run_id)
        assert admitting.result() == Brain(run_id, run.project_id, "job")
        assert run.state_code is SessionState.RUNNING

    def test_a_workers_call_before_its_briefs_send_commits_is_admitted_once_it_lands(
        self,
        committed_app: Flask,
        running: tuple[RelayService, str, uuid.UUID, uuid.UUID],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """P-226: as a brain's, a worker's first pilot-work call, made before
        the start loop's send commits."""
        container = committed_app.container
        relays, _, run_id, _ = running
        with scoped_session(container) as db:
            run = db.get_one(models.Session, run_id)
            container.record_service().place_work(
                db.get_one(Project, run.project_id), run, "Renaming the badge"
            )
        _bearer(container, run_id)
        turn_id = _written_turn(container, run_id)
        holding, release = _held_after_the_controllers_202(monkeypatch)
        sending = in_thread(lambda: _turn_sent(container, relays, turn_id))
        assert holding.wait(WAIT_SECONDS)

        def admitted() -> Worker:
            with scoped_session(container):
                return container.pilot_work_service().admit(f"Bearer {TOKEN}")

        admitting = in_thread(admitted)
        wait_until(lambda: lock_waits(container) == 1, "the call waiting")
        release.set()

        sending.result()
        run = _read(container, run_id)
        assert admitting.result() == Worker(run_id, run.project_id, ENV, run_id)
        assert run.state_code is SessionState.RUNNING

    def test_a_send_starts_the_relay_which_records_the_turn_as_it_comes(
        self,
        committed_app: Flask,
        fake_controller: ServedFakeController,
        running: tuple[RelayService, str, uuid.UUID, uuid.UUID],
        loop_log: LogWaiter,
    ) -> None:
        container = committed_app.container
        relays, name, run_id, person_id = running
        lines = raw_turn("turn_subagent")
        task = json.loads(lines[5])["message"]["content"][-1]

        _send_committed(container, relays, run_id, person_id)

        loop_log.wait_for(rf"Loop relay:{run_id} started")
        wait_until(lambda: metric_value(RELAYS_RUNNING) == 1, "relaying the turn")

        def state() -> str | None:
            line = _read(container, run_id).current_line
            return None if line is None else line["state"]

        # The init line … the sub-agent's call
        fake_controller.play(ENV, name, lines[:6])
        wait_until(lambda: state() == "waiting", "waiting on the sub-agent")
        line = _read(container, run_id).current_line
        assert line is not None
        assert line["step"] == {"tool": "Task", "input": task["input"]}
        assert line["agent"] == {
            "type": task["input"]["subagent_type"],
            "description": task["input"]["description"],
        }
        # … its result, the text block's start and its first delta
        fake_controller.play(ENV, name, lines[6:20])
        wait_until(lambda: state() == "writing", "writing")
        # … claude's own result line, which does not end the turn (D004)
        offsets = fake_controller.play(ENV, name, lines[20:])
        assert json.loads(lines[-1])["type"] == "result"
        wait_until(
            lambda: any(
                offset == offsets[-1]
                for offset, _ in _claude_committed(container, run_id)
            ),
            "claude's result line recorded",
        )
        run = _read(container, run_id)
        assert run.state_code == SessionState.RUNNING
        assert run.current_line is not None and run.current_line["state"] == "thinking"

        fake_controller.finish(ENV, name, "success", "Done.")

        wait_until(
            lambda: _read(container, run_id).state_code == SessionState.IDLE,
            "the turn ended",
        )
        assert _read(container, run_id).current_line is None
        loop_log.wait_for(rf"Loop relay:{run_id} ended")
        assert metric_value(RELAYS_RUNNING) == 0

    def test_a_dropped_stream_reopens_at_the_last_committed_offset(
        self,
        committed_app: Flask,
        fake_controller: ServedFakeController,
        running: tuple[RelayService, str, uuid.UUID, uuid.UUID],
        loop_log: LogWaiter,
    ) -> None:
        container = committed_app.container
        relays, name, run_id, person_id = running
        lines = raw_turn("turn_tool")
        _send_committed(container, relays, run_id, person_id)
        first = fake_controller.play(ENV, name, lines[:11])
        wait_until(
            lambda: (
                _claude_committed(container, run_id) == _recorded(lines[:11], first)
            ),
            "the first half recorded",
        )

        fake_controller.drop_streams()

        loop_log.wait_for(rf"Loop relay:{run_id} raised; restarting in .* s")
        rest = fake_controller.play(ENV, name, lines[11:])
        fake_controller.finish(ENV, name, "success", "Done.")
        wait_until(
            lambda: _read(container, run_id).state_code == SessionState.IDLE,
            "the turn ended",
        )
        assert _claude_committed(container, run_id) == _recorded(lines, first + rest)
        path = f"GET /environments/{ENV}/sessions/headless/{name}/response"
        assert [call for call in fake_controller.calls if call.startswith(path)] == [
            f"{path}?format=raw&offset=0",
            f"{path}?format=raw&offset={first[-1]}",
        ]

    def test_the_next_turn_is_relayed_from_the_last_turns_end(
        self,
        committed_app: Flask,
        fake_controller: ServedFakeController,
        running: tuple[RelayService, str, uuid.UUID, uuid.UUID],
    ) -> None:
        container = committed_app.container
        relays, name, run_id, person_id = running
        lines = raw_turn("turn_text")
        _send_committed(container, relays, run_id, person_id)
        first = _turn_of(fake_controller, name, lines)
        wait_until(
            lambda: _read(container, run_id).state_code == SessionState.IDLE,
            "the first turn ended",
        )

        _send_committed(container, relays, run_id, person_id)
        second = _turn_of(fake_controller, name, lines)

        wait_until(
            lambda: (
                _read(container, run_id).turn_ended_at is not None
                and _read(container, run_id).turns == 2
                and _read(container, run_id).state_code == SessionState.IDLE
            ),
            "the second turn ended",
        )
        with scoped_session(container) as db:
            records = _records(db, run_id)
        results = [s for s in records if s.record.kind_code == RecordKind.RESULT]
        assert [(s.turn, s.record.raw_offset) for s in results] == [
            (1, first[-1]),
            (2, second[-1]),
        ]
        assert _claude_committed(container, run_id) == _recorded(
            lines + lines, first + second
        )


def _creates(fake: ServedFakeController) -> int:
    """How many headless sessions the fake was asked to create."""
    path = f"POST /environments/{ENV}/sessions/headless"
    return sum(1 for call in fake.calls if call == path)
