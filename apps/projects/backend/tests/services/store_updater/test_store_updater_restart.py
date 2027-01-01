"""The store's update's act `restart`, the server's restart of the store, which stops nothing (F172.2; DB 279, 281, 648), and the runs of Chat's in the store that the update and the restart take (F181.6, F183.10, F183.11; DB 280, 647, 648, 675)."""

import json
import uuid
from datetime import UTC, datetime, timedelta
from queue import Empty
from typing import Any
from unittest.mock import ANY

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app import models
from app.agents.calls import GONE
from app.agents.models import Environment as AgentsEnvironment
from app.core_exceptions import ExternalServiceException
from app.database import scoped_session
from app.engine.bus import EngineEvent, ManifestChanged, ProjectChanged, TreeHashMoved
from app.models import (
    Environment,
    Project,
    StandaloneChat,
    StandaloneChatRun,
    Turn,
    User,
)
from app.models.reference import (
    ModelFamily,
    ReasoningEffort,
    RecordKind,
    SessionState,
    StandaloneChatKind,
    StoreUpdateAct,
    TurnCause,
)
from app.services.chat_close_service import CLOSED
from app.services.container import ServiceContainer
from app.services.controller_problems import ControllerProblem, ControllerProblemType
from app.services.session_record_service import read_records
from app.services.session_start_held import RELEASE_KEY, START_JOB
from app.services.sse_connection_manager import SSEConnection
from app.services.standalone_chat_service import StandaloneChatService
from app.services.standalone_chat_use import EVENT_NAME as CHAT_EVENT
from app.services.store_updater import STORE_UPDATE_JOB, StoreUpdater
from app.services.supervisor import LoopHandle
from app.utils.after_commit import clear_after_commit_callbacks
from tests.services.store_updater.support import (
    OTHER_ENV,
    STORE_REPO,
    TALKED,
    _asked,
    _brain,
    _built,
    _created,
    _hand_made,
    _jobs,
    _pilot_id,
    _pod,
    _restarts,
    _retry_of,
    _run,
    _session,
    _tells,
    _update,
    _work_item,
)
from tests.support.environments import environment_rows, names_the_store, told
from tests.support.fake_controller import ServedFakeController
from tests.support.fake_sidecar import STORE_ENVIRONMENT_ID
from tests.support.store_updates import hold, stopped_job
from tests.support.supervisor import Supervise

pytestmark = pytest.mark.usefixtures("store")


class TestRestart:
    """The act `restart`, the server's when the store's images drift (F172.2;
    DB 279, 281, 648): no stop, the store's work read again under the row's
    lock, the store restarted onto a new pod, and its sidecar's next manifest
    awaited."""

    def test_it_restarts_the_store_onto_a_new_pod_stopping_nothing_and_asks_for_a_manifest(
        self,
        container: ServiceContainer,
        updater: StoreUpdater,
        fake: ServedFakeController,
        session: DbSession,
        camp: Project,
        engine_events: list[EngineEvent],
    ) -> None:
        idle = _brain(container, session, camp, "chat", SessionState.IDLE)
        held = _brain(container, session, camp, "job", SessionState.HELD, briefed=False)
        work = _work_item(session, camp)
        old = _pod(fake)
        update = hold(session, StoreUpdateAct.RESTART)

        _run(updater)

        restarted = _update(session, update.id)
        assert restarted.acted_at is not None
        assert restarted.acted_at >= restarted.made_at
        assert (
            restarted.stopped_at,
            restarted.reconciled_at,
            restarted.lifted_at,
            restarted.error,
        ) == (None, None, None, None)
        assert _restarts(fake) == [
            f"POST /environments/{STORE_ENVIRONMENT_ID}/restart"
            "?wait=settled&waitMs=3600000"
        ]
        assert _pod(fake) > old
        assert fake.environment(STORE_ENVIRONMENT_ID).status == "running"
        assert fake.environment(STORE_ENVIRONMENT_ID).resets == 0
        assert _session(session, idle.id).state_code == SessionState.IDLE
        assert _session(session, held.id).state_code == SessionState.HELD
        assert _session(session, work.id).state_code == SessionState.RUNNING
        # Nothing in a manifest marks a restart: the sidecar is asked for one
        # after `acted_at`.
        assert ManifestChanged() in engine_events

    def test_while_the_record_names_none_it_restarts_the_settings_store(
        self,
        container: ServiceContainer,
        supervise: Supervise,
        fake: ServedFakeController,
        session: DbSession,
        store: Environment,
    ) -> None:
        """F170.2: the hand-made store, before the switch, with no row: its
        row made from the controller's report before the restart, whose
        claim check locks it."""
        store.last_state = GONE
        session.flush()
        names_the_store(container, OTHER_ENV)
        updater = _built(container, supervise)[0]
        update = hold(session, StoreUpdateAct.RESTART)

        _run(updater)

        restarted = _update(session, update.id)
        assert (restarted.acted_at is not None, restarted.error) == (True, None)
        row = session.get_one(AgentsEnvironment, OTHER_ENV)
        assert (row.server_created_at, row.name) == (None, "Example-2")
        assert restarted.environment_id == OTHER_ENV
        assert [call for call in fake.calls if "/restart" in call] == [
            f"POST /environments/{OTHER_ENV}/restart?wait=settled&waitMs=3600000"
        ]

    @pytest.mark.parametrize("kind", ["job", "chat", "conversation"])
    @pytest.mark.parametrize("state", [SessionState.RUNNING, SessionState.STARTING])
    def test_the_stores_work_under_way_at_its_read_lifts_it_with_no_restart(
        self,
        container: ServiceContainer,
        updater: StoreUpdater,
        fake: ServedFakeController,
        session: DbSession,
        camp: Project,
        monkeypatch: pytest.MonkeyPatch,
        kind: str,
        state: SessionState,
    ) -> None:
        """A start begun just before the update is `starting`, not `held`."""
        update = hold(session, StoreUpdateAct.RESTART)
        run = _brain(container, session, camp, kind, state)
        old = _pod(fake)
        loops = _asked(updater, monkeypatch)
        told = _tells(container)

        _run(updater)

        lifted = _update(session, update.id)
        assert lifted.lifted_at is not None
        assert (
            lifted.stopped_at,
            lifted.acted_at,
            lifted.reconciled_at,
            lifted.error,
        ) == (None, None, None, None)
        assert _restarts(fake) == []
        assert _pod(fake) == old
        assert _session(session, run.id).state_code == state
        assert f"{START_JOB}:{RELEASE_KEY}" in loops
        assert told == [None]

    def test_a_restart_refused_is_the_rows_error_raised_for_the_backoff_and_cleared_at_the_next(
        self,
        updater: StoreUpdater,
        fake: ServedFakeController,
        session: DbSession,
    ) -> None:
        fake.set_status(STORE_ENVIRONMENT_ID, "stopped")
        update = hold(session, StoreUpdateAct.RESTART)

        with pytest.raises(ControllerProblem) as raised:
            _run(updater)

        failed = _update(session, update.id)
        assert failed.error == str(raised.value)
        assert raised.value.problem_type is ControllerProblemType.CONFLICT
        assert failed.acted_at is None and failed.lifted_at is None
        fake.set_status(STORE_ENVIRONMENT_ID, "running")

        _run(updater)

        restarted = _update(session, update.id)
        assert restarted.acted_at is not None and restarted.error is None

    def test_a_new_pod_settled_other_than_running_is_the_rows_error(
        self,
        updater: StoreUpdater,
        fake: ServedFakeController,
        session: DbSession,
    ) -> None:
        fake.settle_starts(STORE_ENVIRONMENT_ID, "error")
        update = hold(session, StoreUpdateAct.RESTART)

        with pytest.raises(ExternalServiceException, match="its new pod settled error"):
            _run(updater)

        failed = _update(session, update.id)
        assert failed.error is not None and "its new pod settled error" in failed.error
        assert failed.acted_at is None

    def test_a_lift_asked_before_its_act_restarts_nothing(
        self,
        updater: StoreUpdater,
        fake: ServedFakeController,
        session: DbSession,
    ) -> None:
        update = hold(session, StoreUpdateAct.RESTART)
        update.lift_requested_at = datetime.now(UTC)
        session.flush()

        _run(updater)

        lifted = _update(session, update.id)
        assert lifted.lifted_at is not None and lifted.acted_at is None
        assert _restarts(fake) == []

    def test_its_lift_retries_no_job(
        self,
        container: ServiceContainer,
        updater: StoreUpdater,
        session: DbSession,
        camp: Project,
    ) -> None:
        """A job stopped by Pilot at an earlier update, left to a person's
        Retry, is not the restart's (DB 280, 281)."""
        earlier = datetime.now(UTC) - timedelta(minutes=5)
        job = stopped_job(container, session, camp, earlier)
        update = hold(session, StoreUpdateAct.RESTART)
        update.acted_at = update.reconciled_at = datetime.now(UTC)
        session.flush()
        jobs = _jobs(session)

        _run(updater)

        assert _update(session, update.id).lifted_at is not None
        assert _jobs(session) == jobs
        assert _retry_of(session, job) is None

    def test_the_timer_runs_it_until_it_waits_for_the_sync(
        self,
        updater: StoreUpdater,
        session: DbSession,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        loops = _asked(updater, monkeypatch)
        update = hold(session, StoreUpdateAct.RESTART)

        updater.run_timer(session)
        assert loops == [STORE_UPDATE_JOB]
        update.acted_at = datetime.now(UTC)
        session.flush()
        updater.run_timer(session)
        assert loops == [STORE_UPDATE_JOB]

    def test_one_the_server_made_tells_the_conditions_and_runs_once_it_commits(
        self,
        container: ServiceContainer,
        updater: StoreUpdater,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        loops = _asked(updater, monkeypatch)
        told = _tells(container)

        with scoped_session(container):
            made = container.store_update_service().make_restart()
            assert made is not None
            updater.made(made)
            assert (loops, told) == ([], [])

        assert STORE_UPDATE_JOB in loops
        assert f"{START_JOB}:{RELEASE_KEY}" in loops
        assert told == [None]


def _chat_run(
    db: DbSession,
    state: SessionState,
    *,
    pilot: bool = False,
    env_id: str | None = STORE_ENVIRONMENT_ID,
    controller_session: str | None = None,
    closed: bool = False,
) -> models.Session:
    """A run of one of Chat's chats, its Session `state` in `env_id`, with one
    Turn, in flight while it is `running` or `starting`: a Pilot chat's, bound
    to nothing, or a chat's bound to `env_id`, in its folder there; open
    unless `closed`. The chat's conversation is `TALKED`."""
    now = datetime.now(UTC)
    chat = StandaloneChat(
        kind_code=StandaloneChatKind.PILOT if pilot else StandaloneChatKind.ENVIRONMENT,
        environment_id=None if pilot else env_id,
        cwd=None if pilot else STORE_REPO,
        model_code=ModelFamily.OPUS,
        reasoning_effort_code=ReasoningEffort.XHIGH,
        conversation_id=TALKED,
        title="Which projects waited on me longest?",
        last_message_at=now,
    )
    db.add(chat)
    run = models.Session(
        kind_code="standalone",
        environment_id=env_id,
        cwd=STORE_REPO,
        conversation_id=TALKED,
        controller_session=controller_session,
        token_hash=uuid.uuid4().hex,
        state_code=state,
    )
    db.add(run)
    db.flush()
    db.add(
        StandaloneChatRun(
            id=run.id,
            session_kind_code="standalone",
            standalone_chat_id=chat.id,
            closed_at=now if closed else None,
        )
    )
    in_flight = state in (SessionState.RUNNING, SessionState.STARTING)
    db.add(
        Turn(
            session_id=run.id,
            seq=1,
            message="Which projects waited on me longest?",
            started_at=now,
            ended_at=None if in_flight else now,
            cause_code=TurnCause.BRIEF,
        )
    )
    run.turns, run.turn_started_at = 1, now
    run.turn_ended_at = None if in_flight else now
    db.flush()
    return run


def _run_closed_at(db: DbSession, run: models.Session) -> datetime | None:
    return db.get_one(StandaloneChatRun, run.id, populate_existing=True).closed_at


def _bound(db: DbSession, run: models.Session) -> str | None:
    """The environment the run's chat is bound to."""
    chat_id = db.get_one(StandaloneChatRun, run.id).standalone_chat_id
    return db.get_one(StandaloneChat, chat_id, populate_existing=True).environment_id


def _server_records(db: DbSession, run: models.Session) -> list[Any]:
    return [
        stored.record.payload
        for stored in read_records(db, run.id, kind=RecordKind.SERVER, limit=50)
    ]


def _chat_changes(connection: SSEConnection) -> list[str]:
    """The changes of Chat's events the connection holds."""
    changes = []
    while True:
        try:
            frame = connection.next_frame(timeout=0)
        except Empty:
            return changes
        assert frame is not None
        event = json.loads(frame.removeprefix("data: "))
        if event["type"] == CHAT_EVENT:
            changes.append(event["payload"]["change"])


class TestChatsInTheStore:
    """The store's update and its restart take every run of Chat's in the
    store, a Pilot chat's and that of a chat bound to the store's
    environment; chats in every other environment go on (F181.6, F183.10,
    F183.11; DB 280, 647, 648, 675)."""

    def test_its_stop_stops_them_by_pilot_and_closes_each_not_held_at_stopped_at(
        self,
        container: ServiceContainer,
        updater: StoreUpdater,
        session: DbSession,
    ) -> None:
        """A turn still ending then has its close's record at its end."""
        told(session, session.get_one(Environment, STORE_ENVIRONMENT_ID))
        running = _chat_run(
            session,
            SessionState.RUNNING,
            pilot=True,
            controller_session="claude-pilot",
        )
        idle = _chat_run(session, SessionState.IDLE, controller_session="claude-idle")
        held = _chat_run(session, SessionState.HELD, pilot=True, env_id=None)
        session.add_all(environment_rows(OTHER_ENV, "Example-2"))
        session.flush()
        elsewhere = _chat_run(
            session,
            SessionState.RUNNING,
            env_id=OTHER_ENV,
            controller_session="claude-elsewhere",
        )
        update = hold(session)

        _run(updater)

        update = _update(session, update.id)
        assert update.stopped_at is not None
        stopped = _session(session, running.id)
        assert (stopped.state_code, stopped.stopped_by_user_id) == (
            SessionState.STOPPED,
            _pilot_id(session),
        )
        assert _run_closed_at(session, running) == update.stopped_at
        assert _run_closed_at(session, idle) == update.stopped_at
        assert _server_records(session, idle)[-1] == {
            "type": CLOSED,
            "cause": "store_update",
        }
        assert CLOSED not in [
            record.get("type") for record in _server_records(session, running)
        ]
        assert _session(session, held.id).state_code == SessionState.HELD
        assert _run_closed_at(session, held) is None
        assert _session(session, elsewhere.id).state_code == SessionState.RUNNING
        assert _run_closed_at(session, elsewhere) is None

        turn = session.scalars(select(Turn).where(Turn.session_id == running.id)).one()
        turn.ended_at = stopped.turn_ended_at = datetime.now(UTC)
        session.flush()
        container.chat_close_service().turn_ended(session, stopped)

        assert _server_records(session, running)[-1] == {
            "type": CLOSED,
            "cause": "store_update",
        }

    @pytest.mark.parametrize("pilot", [False, True])
    @pytest.mark.parametrize("state", [SessionState.RUNNING, SessionState.STARTING])
    def test_a_restart_finding_one_under_way_lifts_with_no_restart(
        self,
        updater: StoreUpdater,
        fake: ServedFakeController,
        session: DbSession,
        pilot: bool,
        state: SessionState,
    ) -> None:
        """F172.2; DB 648: a Pilot chat's run still starting holds no
        Environment yet."""
        update = hold(session, StoreUpdateAct.RESTART)
        run = _chat_run(
            session,
            state,
            pilot=pilot,
            env_id=None
            if pilot and state is SessionState.STARTING
            else (STORE_ENVIRONMENT_ID),
        )
        old = _pod(fake)

        _run(updater)

        lifted = _update(session, update.id)
        assert (lifted.lifted_at is not None, lifted.acted_at) == (True, None)
        assert _restarts(fake) == []
        assert _pod(fake) == old
        assert _session(session, run.id).state_code == state

    def test_a_restart_goes_on_over_a_chat_running_elsewhere(
        self,
        updater: StoreUpdater,
        fake: ServedFakeController,
        session: DbSession,
    ) -> None:
        session.add_all(environment_rows(OTHER_ENV, "Example-2"))
        session.flush()
        run = _chat_run(session, SessionState.RUNNING, env_id=OTHER_ENV)
        update = hold(session, StoreUpdateAct.RESTART)

        _run(updater)

        assert _update(session, update.id).acted_at is not None
        assert len(_restarts(fake)) == 1
        assert _session(session, run.id).state_code == SessionState.RUNNING
        assert _run_closed_at(session, run) is None

    def test_its_switch_binds_the_stores_chats_and_tells_each_use_of_its_own(
        self,
        container: ServiceContainer,
        supervise: Supervise,
        fake: ServedFakeController,
        session: DbSession,
        camp: Project,
        store: Environment,
        engine_events: list[EngineEvent],
    ) -> None:
        """A run on no project moved beside a project's Sessions: each
        project told once, its timeline rendered once for its two jobs, and
        Chat's chats told as Chat's events."""
        _hand_made(container, session, store)
        updater = _built(container, supervise, turn_wait=0.1)[0]
        jobs = [
            _brain(
                container,
                session,
                camp,
                "job",
                SessionState.ENDED,
                controller_session=f"claude-job-{seq}",
            )
            for seq in (1, 2)
        ]
        talk = _brain(
            container,
            session,
            camp,
            "chat",
            SessionState.IDLE,
            controller_session="claude-chat",
        )
        held = _chat_run(session, SessionState.HELD)
        pilot = _chat_run(
            session,
            SessionState.ENDED,
            pilot=True,
            controller_session="claude-pilot",
            closed=True,
        )
        manager = container.sse_connection_manager()
        person = session.get_one(User, camp.created_by_user_id)
        assert person.subject is not None
        connection = manager.on_connect("ada-1", person.subject)
        update = hold(session, StoreUpdateAct.CREATE)
        update.stopped_at = datetime.now(UTC)
        session.flush()
        clear_after_commit_callbacks()

        try:
            _run(updater)
            changes = _chat_changes(connection)
        finally:
            manager.on_disconnect(connection)

        new = _created(session).id
        assert _update(session, update.id).acted_at is not None
        for moved in (*jobs, talk, held, pilot):
            assert _session(session, moved.id).environment_id == new
        assert _session(session, talk.id).controller_session is None
        assert _bound(session, held) == new
        assert _bound(session, pilot) is None
        assert changes == ["bound"]
        assert engine_events.count(ProjectChanged(camp.id)) == 1
        assert [
            event for event in engine_events if isinstance(event, TreeHashMoved)
        ] == [TreeHashMoved("camp/timeline.json", ANY)]

    def test_after_the_switch_a_chats_next_message_resumes_in_the_new_store(
        self,
        container: ServiceContainer,
        supervise: Supervise,
        fake: ServedFakeController,
        session: DbSession,
        camp: Project,
        store: Environment,
    ) -> None:
        """F183.11; DB 647: one bound to the store it replaced resumes its
        conversation in its own folder there, and a Pilot chat takes the new
        store at its next start (F181.4)."""
        _hand_made(container, session, store)
        updater, starts, _ = _built(container, supervise, turn_wait=0.1)
        bound = _chat_run(session, SessionState.ENDED, closed=True)
        pilot = _chat_run(session, SessionState.ENDED, pilot=True, closed=True)
        hold(session, StoreUpdateAct.CREATE)
        _run(updater)
        container.store_update_service().request_lift()
        _run(updater)
        new = _created(session).id
        fake.put_file(new, f"{STORE_REPO}/CLAUDE.md", b"# Pilot\n")
        person = session.get_one(User, camp.created_by_user_id)
        chats = StandaloneChatService(
            db=container.db_session(),
            container=container,
            relay_service=container.relay_service(),
            session_start_service=starts,
            session_record_service=container.session_record_service(),
            environment_copies=container.environment_copies(),
            lease_sender=container.lease_sender(),
            controller_configured=True,
            brain_model="opus",
            brain_reasoning_effort="xhigh",
        )
        bound_chat = session.get_one(StandaloneChatRun, bound.id).standalone_chat_id
        pilot_chat = session.get_one(StandaloneChatRun, pilot.id).standalone_chat_id

        resumed = [
            _session(session, chats.send(chat_id, person, "Again?").session_id)
            for chat_id in (bound_chat, pilot_chat)
        ]
        clear_after_commit_callbacks()
        for run in resumed:
            starts.run(run.id, LoopHandle(f"start:{run.id}"))
            clear_after_commit_callbacks()

        assert [
            (run.environment_id, run.cwd, run.conversation_id)
            for run in (_session(session, run.id) for run in resumed)
        ] == [(new, STORE_REPO, TALKED), (new, STORE_REPO, TALKED)]
        assert sorted(created.session_id for created in fake.sessions(new)) == [
            TALKED,
            TALKED,
        ]
