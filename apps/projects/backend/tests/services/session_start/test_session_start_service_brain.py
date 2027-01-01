"""A brain session's start through the gate (§13.4; F141.4, F141.5; DB 229, 243;
V25) and in the store, boxed (design 3 §12; TD §4.2; F50, F81, F125; R16; V02,
V13, V16, V25); a use whose answers name no project is started by the start
loop as it asks it (design 7 decisions 1 and 7; F184.7)."""

import json
import uuid
from datetime import UTC, datetime
from typing import Any

import pytest
from sqlalchemy.orm import Session as DbSession

from app import models
from app.agents.calls import GONE
from app.engine.bus import EngineEvent, ProjectChanged, TreeHashMoved, WorkMoved
from app.exceptions import InvalidOperationException
from app.models import Environment, Project, Turn
from app.models.reference import SessionState, TurnCause
from app.services import session_start_loop
from app.services.container import ServiceContainer
from app.services.controller_outage import ControllerOutage
from app.services.environment_store import NO_STORE
from app.services.pilot_server import token_hash
from app.services.relay_send import STARTING
from app.services.session_start_held import START_FAILED
from app.services.session_start_service import SessionStartService
from app.services.supervisor import LoopHandle
from app.utils.after_commit import clear_after_commit_callbacks
from tests.services.session_start.support import (
    BRIEF,
    CREATING,
    MCP_URL,
    _assert_failed,
    _read,
    _Recording,
    _release,
    _row,
    _run,
    _server,
    _services,
    _turns,
)
from tests.services.session_start.support_runs import (
    CAMP_FOLDER,
    CHATTING,
    OTHER_STORE,
    STORE_REPO,
    _brain,
    _callbacks,
    _occupying,
    _store,
    _store_tree,
)
from tests.support.clock import clock_by_hand
from tests.support.environments import names_the_store
from tests.support.fake_sidecar import STORE_ENVIRONMENT_ID
from tests.support.leases import send_leases
from tests.support.statements import row_locks, sent
from tests.support.supervisor import RoundsHandle, Supervise, listening
from tests.support.uses import PROBE_KIND

pytestmark = pytest.mark.usefixtures("store")


LOOP_LOGGER = "app.services.session_start_loop"


def _env_entries(body: dict[str, Any]) -> dict[str, str]:
    return dict(entry.partition("=")[::2] for entry in body["env"])


class TestStartBrain:
    """A brain session's start through the gate (§13.4; F141.4, F141.5; DB
    229, 243; V25)."""

    def test_it_is_starting_in_no_environment_its_loop_run_once_this_commits(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        run = _brain(starts, session, project)

        assert run.state_code == SessionState.STARTING
        assert (run.environment_id, run.controller_session) == (None, None)
        assert "_LoopStart" in _callbacks()
        assert _server(session, run.id) == []
        assert fake.calls == []

    def test_while_the_controller_is_unreachable_it_is_held(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        controller_outage: ControllerOutage,
    ) -> None:
        controller_outage.call_unanswered()

        run = _brain(starts, session, project)

        assert run.state_code == SessionState.HELD
        assert "_HeldWritten" in _callbacks()
        assert "_LoopStart" not in _callbacks()

    def test_in_a_paused_project_it_is_not_held(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        project.paused = True
        session.flush()

        assert _brain(starts, session, project).state_code == SessionState.STARTING

    def test_it_takes_no_slot(
        self,
        slotted: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        _occupying(session, project, 2)

        assert _brain(slotted, session, project).state_code == SessionState.STARTING
        assert slotted._slots.filled(session, [project.id]) == {project.id: 2}

    @pytest.mark.parametrize(
        ("configured", "state", "refusal"),
        [
            (False, "running", "no controller is configured"),
            (True, GONE, NO_STORE),
        ],
    )
    def test_without_a_controller_or_a_store_it_is_refused(
        self,
        container: ServiceContainer,
        supervise: Supervise,
        fake: _Recording,
        session: DbSession,
        project: Project,
        store: Environment,
        configured: bool,
        state: str,
        refusal: str,
    ) -> None:
        store.last_state = state
        session.flush()
        starts = _services(container, supervise, controller_configured=configured)[0]

        with pytest.raises(
            InvalidOperationException, match=f"Cannot {CHATTING} because {refusal}"
        ):
            _brain(starts, session, project)


class TestRunBrain:
    """A brain session's start in the store, boxed (design 3 §12; TD §4.2;
    F50, F81, F125; R16; V02, V13, V16, V25)."""

    def test_it_takes_the_store_starts_it_and_sends_the_brief_from_a_boxed_create(
        self,
        boxing: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        _store(fake, "stopped")
        _store_tree(fake)
        boxing._copies.touch(STORE_ENVIRONMENT_ID)
        send_leases(boxing._container)
        run = _brain(boxing, session, project)

        _run(boxing, run)

        run = _read(session, run.id)
        assert run.environment_id == STORE_ENVIRONMENT_ID
        assert run.state_code == SessionState.RUNNING
        assert f"POST /environments/{STORE_ENVIRONMENT_ID}/start" in fake.calls
        store = _row(session, STORE_ENVIRONMENT_ID)
        assert store.exempt and store.server_started_at is not None
        assert store.stop_due_at is None
        (body,) = fake.create_bodies
        env = _env_entries(body)
        assert body == {
            "cwd": STORE_REPO,
            "model": "opus",
            "reasoningEffort": "xhigh",
            "env": [
                f"PILOT_PROJECT={CAMP_FOLDER}",
                f"PILOT_SESSION={run.id}",
                f"PILOT_TOKEN={env['PILOT_TOKEN']}",
                f"PILOT_MCP_URL={MCP_URL}/store",
            ],
            "mcpConfig": body["mcpConfig"],
            "sandboxReadOnlyCwd": True,
            "sandboxWritableDirs": [CAMP_FOLDER],
        }
        (entry,) = body["mcpConfig"]
        assert json.loads(entry)["mcpServers"]["pilot"]["url"] == f"{MCP_URL}/store"
        assert run.token_hash == token_hash(env["PILOT_TOKEN"])
        assert fake.sent == [BRIEF]
        assert _server(session, run.id) == [
            (None, {"type": STARTING, "text": "Starting PilotProjects…"}),
            (None, CREATING),
        ]

    def test_the_record_names_the_store_whatever_the_setting(
        self,
        container: ServiceContainer,
        supervise: Supervise,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        names_the_store(container, OTHER_STORE)
        starts = _services(container, supervise)[0]
        _store(fake)
        _store_tree(fake)

        run = _brain(starts, session, project)
        _run(starts, run)

        assert _read(session, run.id).environment_id == STORE_ENVIRONMENT_ID
        assert f"GET /environments/{OTHER_STORE}" not in fake.calls

    def test_while_the_record_names_none_it_takes_the_settings_store(
        self,
        container: ServiceContainer,
        supervise: Supervise,
        fake: _Recording,
        session: DbSession,
        project: Project,
        store: Environment,
    ) -> None:
        """F170.2: the hand-made store, before the switch."""
        store.last_state = GONE
        session.flush()
        names_the_store(container, OTHER_STORE)
        starts = _services(container, supervise)[0]
        fake.add_environment(
            OTHER_STORE, name="PilotProjects", status="running", exempt=True
        )
        fake.put_file(OTHER_STORE, f"{STORE_REPO}/CLAUDE.md", b"# Pilot\n")
        fake.put_file(OTHER_STORE, f"{CAMP_FOLDER}/plan.json", b"{}")

        run = _brain(starts, session, project)
        _run(starts, run)

        run = _read(session, run.id)
        assert (run.environment_id, run.state_code) == (
            OTHER_STORE,
            SessionState.RUNNING,
        )
        row = _row(session, OTHER_STORE)
        assert (row.server_created_at, row.exempt) == (None, True)

    def test_a_start_that_finds_no_store_left_fails(
        self,
        boxing: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        store: Environment,
    ) -> None:
        _store(fake)
        _store_tree(fake)
        run = _brain(boxing, session, project)
        store.last_state = GONE
        session.flush()

        _run(boxing, run)

        failed = _assert_failed(
            session,
            run.id,
            f"Cannot start the store because external service failed: {NO_STORE}",
        )
        assert failed.environment_id is None
        assert fake.calls == []

    def test_a_store_running_already_is_not_claimed(
        self,
        boxing: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        _store(fake)
        _store_tree(fake)

        _run(boxing, _brain(boxing, session, project))

        assert _row(session, STORE_ENVIRONMENT_ID).server_started_at is None
        assert fake.sent == [BRIEF]

    def test_a_422_while_its_folder_is_not_on_disk_is_made_again_until_it_is(
        self,
        boxing: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        _store(fake)
        _store_tree(fake, folder=False)

        def folder_written() -> None:
            fake.put_file(STORE_ENVIRONMENT_ID, f"{CAMP_FOLDER}/plan.json", b"{}")

        def refused_once() -> None:
            fake.during_create = folder_written

        fake.during_create = refused_once
        run = _brain(boxing, session, project)

        with listening(LOOP_LOGGER) as log:
            _run(boxing, run)

        assert len(fake.create_bodies) == 2
        assert _read(session, run.id).state_code == SessionState.RUNNING
        assert fake.sent == [BRIEF]
        assert log.matching(rf"Session {run.id} waits for its folder: .*422.*")

    def test_a_422_past_the_wait_fails_the_start_with_the_controllers_title(
        self,
        boxing: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        _store(fake)
        _store_tree(fake, folder=False)
        run = _brain(boxing, session, project)

        with clock_by_hand(session_start_loop) as move_on:
            handle = RoundsHandle(
                f"start:{run.id}", lambda waits: move_on(0.4 * boxing._folder_wait)
            )
            boxing.run(run.id, handle)

        run = _assert_failed(session, run.id)
        assert run.error is not None
        assert "422 validation-error" in run.error
        assert f'sandboxWritableDirs entry "{CAMP_FOLDER}" does not exist' in run.error
        # The fourth create is the first refused past the wait.
        assert len(fake.create_bodies) == 4
        assert _server(session, run.id)[-1] == (
            None,
            {"type": START_FAILED, "reason": run.error},
        )
        assert fake.sent == []

    def test_capability_unavailable_fails_the_start_at_once(
        self,
        boxing: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        _store(fake)
        _store_tree(fake)
        fake.no_sandbox_profile(STORE_ENVIRONMENT_ID)
        run = _brain(boxing, session, project)

        _run(boxing, run)

        run = _assert_failed(session, run.id)
        assert run.error is not None and "409 capability-unavailable" in run.error
        assert len(fake.create_bodies) == 1

    def test_a_loop_told_to_stop_while_it_waits_for_the_folder_leaves_it_starting(
        self,
        boxing: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        _store(fake)
        _store_tree(fake, folder=False)
        run = _brain(boxing, session, project)
        handle = LoopHandle(f"start:{run.id}")
        fake.during_create = handle._request_stop

        boxing.run(run.id, handle)

        run = _read(session, run.id)
        assert (run.state_code, run.controller_session) == (SessionState.STARTING, None)
        assert len(fake.create_bodies) == 1

    def test_a_store_the_controller_does_not_have_fails_the_start(
        self,
        boxing: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        run = _brain(boxing, session, project)

        _run(boxing, run)

        run = _assert_failed(session, run.id)
        assert run.error is not None and "404 not-found" in run.error
        assert run.environment_id is None

    def test_a_start_cut_once_it_took_the_store_goes_on_from_its_rows(
        self,
        boxing: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        """As a restart's reconcile runs it again (§8.2)."""
        _store(fake)
        _store_tree(fake)
        run = _brain(boxing, session, project)
        cut = LoopHandle(f"start:{run.id}")
        cut._request_stop()
        boxing.run(run.id, cut)
        run = _read(session, run.id)
        assert (run.environment_id, run.controller_session) == (
            STORE_ENVIRONMENT_ID,
            None,
        )

        _run(boxing, run)

        run = _read(session, run.id)
        assert run.state_code == SessionState.RUNNING
        assert len(fake.create_bodies) == 1
        assert fake.sent == [BRIEF]

    def test_a_held_chat_starts_once_the_gate_opens(
        self,
        boxing: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        controller_outage: ControllerOutage,
    ) -> None:
        _store(fake)
        _store_tree(fake)
        controller_outage.call_unanswered()
        run = _brain(boxing, session, project)
        clear_after_commit_callbacks()
        controller_outage.probe_answered()

        _release(boxing)

        run = _read(session, run.id)
        assert run.state_code == SessionState.STARTING
        _run(boxing, run)
        assert _read(session, run.id).state_code == SessionState.RUNNING
        assert fake.sent == [BRIEF]


def _probe(starts: SessionStartService, db: DbSession) -> models.Session:
    """A Session of the tests' own use, on no project, its rows as its caller
    writes them, its first Turn the brief, and its start through the gate."""
    run = models.Session(
        kind_code=PROBE_KIND,
        cwd=STORE_REPO,
        model="opus",
        reasoning_effort="xhigh",
        token_hash=uuid.uuid4().hex,
        state_code=SessionState.STARTING,
        turns=1,
        turn_started_at=datetime.now(UTC),
    )
    db.add(run)
    db.flush()
    db.add(
        Turn(
            session_id=run.id,
            seq=1,
            message=BRIEF,
            started_at=datetime.now(UTC),
            cause_code=TurnCause.BRIEF,
        )
    )
    db.flush()
    starts.start_brain(db, run, CHATTING)
    return _read(db, run.id)


@pytest.mark.usefixtures("probe_use")
class TestStartOfAUseOnNoProject:
    """A use added as a module of its own, its answers naming no project, is
    started by the start loop as it asks it, with no change to the loop
    (design 7 decisions 1 and 7; F184.7)."""

    def test_it_takes_the_store_and_creates_with_its_columns_alone(
        self,
        boxing: SessionStartService,
        fake: _Recording,
        session: DbSession,
    ) -> None:
        _store(fake, "stopped")
        _store_tree(fake)
        run = _probe(boxing, session)

        _run(boxing, run)

        run = _read(session, run.id)
        assert (run.environment_id, run.state_code) == (
            STORE_ENVIRONMENT_ID,
            SessionState.RUNNING,
        )
        assert fake.create_bodies == [
            {"cwd": STORE_REPO, "model": "opus", "reasoningEffort": "xhigh"}
        ]
        assert fake.sent == [BRIEF]

    def test_held_in_a_paused_project_it_goes_on_unbriefed_at_the_release(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        controller_outage: ControllerOutage,
    ) -> None:
        project.paused = True
        session.flush()
        controller_outage.call_unanswered()
        run = _probe(starts, session)
        clear_after_commit_callbacks()
        assert run.state_code == SessionState.HELD
        controller_outage.probe_answered()

        _release(starts)

        assert _read(session, run.id).state_code == SessionState.STARTING
        assert [turn.message for turn in _turns(session, run.id)] == [BRIEF]

    def test_its_failed_start_hands_nothing_and_asks_for_nothing_after(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
    ) -> None:
        run = _probe(starts, session)
        clear_after_commit_callbacks()
        [brief] = _turns(session, run.id)

        starts._fail(session, run.id, brief.id, "refused", recorded=False)

        assert _read(session, run.id).state_code == SessionState.FAILED
        assert "_StartFailed" not in _callbacks()

    def test_its_start_tells_no_project(
        self,
        boxing: SessionStartService,
        fake: _Recording,
        session: DbSession,
        engine_events: list[EngineEvent],
    ) -> None:
        _store(fake, "stopped")
        _store_tree(fake)
        run = _probe(boxing, session)
        clear_after_commit_callbacks()

        _run(boxing, run)

        assert _read(session, run.id).state_code == SessionState.RUNNING
        assert [
            event
            for event in engine_events
            if isinstance(event, WorkMoved | ProjectChanged | TreeHashMoved)
        ] == []

    def test_its_failed_start_takes_no_projects_row(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
    ) -> None:
        run = _probe(starts, session)
        clear_after_commit_callbacks()
        [brief] = _turns(session, run.id)

        with sent(session) as statements:
            starts._fail(session, run.id, brief.id, "refused", recorded=False)

        assert row_locks(statements, "projects") == []
