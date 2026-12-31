"""The store's update's act `create`: the create of `pilot-store` where the record names no store, with the switch of the store's work to it (F170.3 to F170.5; DB 647)."""

import json
import logging
from datetime import UTC, datetime

import pytest
from flask import Flask
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app.agents.calls import GONE
from app.agents.environment_service import EnvironmentStartFailed
from app.agents.models import Environment as AgentsEnvironment
from app.database import scoped_session
from app.models import Chat, Environment, Project, SaveError, User
from app.models.reference import (
    CloseCause,
    ErrorKind,
    SessionState,
    StoreUpdateAct,
)
from app.services.container import ServiceContainer
from app.services.controller_problems import ControllerProblem, ControllerProblemType
from app.services.environment_store import STORE_NAME, STORE_REPOSITORY, recorded_store
from app.services.fake_controller_records import CLIENT_NAME
from app.services.store_updater import STORE_UPDATE_JOB, StoreUpdater
from app.services.supervisor import LoopHandle
from app.utils.after_commit import clear_after_commit_callbacks
from tests.services.store_updater.support import (
    OTHER_ENV,
    STORE_REPO,
    TALKED,
    _brain,
    _built,
    _created,
    _hand_made,
    _person,
    _project,
    _run,
    _session,
    _update,
    _work_item,
)
from tests.support.environments import store_environment
from tests.support.fake_controller import ServedFakeController
from tests.support.fake_sidecar import STORE_ENVIRONMENT_ID, SYNC_TOKEN
from tests.support.locks import in_thread, lock_waits
from tests.support.store_updates import hold, lift
from tests.support.supervisor import RoundsHandle, Supervise, wait_until

pytestmark = pytest.mark.usefixtures("store")


CAMP_FOLDER = "/work/Projects/camp"


MISSPELT_PLAN = b'{"tickets": "MD-9"}\n'


"""A plan the store's sidecar puts, its Save Error held."""


def _save_error(db: DbSession, env_id: str) -> SaveError:
    error = SaveError(
        environment_id=env_id,
        path="camp/plan.json",
        kind_code=ErrorKind.PARSE,
        line=3,
        message="the task's id is not unique",
    )
    db.add(error)
    db.flush()
    return error


class TestCreate:
    """The act `create`, where the record names no store (F170.3 to F170.5;
    DB 647)."""

    def test_it_creates_pilot_store_moves_the_stores_work_to_it_and_stops_the_one_it_replaces(
        self,
        container: ServiceContainer,
        supervise: Supervise,
        fake: ServedFakeController,
        session: DbSession,
        camp: Project,
        store: Environment,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        _hand_made(container, session, store)
        replaced_row = session.get_one(AgentsEnvironment, store.id)
        replaced_row.server_started_at = datetime.now(UTC)
        updater = _built(container, supervise, turn_wait=0.1)[0]
        job = _brain(
            container, session, camp, "job", SessionState.RUNNING, briefed=False
        )
        job.environment_id, job.controller_session = STORE_ENVIRONMENT_ID, "claude-job"
        ended = _brain(
            container,
            session,
            camp,
            "chat",
            SessionState.ENDED,
            controller_session="claude-ended",
        )
        # Its chat closed: one chat of a project is open at a time.
        closed = session.get_one(Chat, ended.id)
        closed.closed_at, closed.close_cause_code = (
            datetime.now(UTC),
            CloseCause.FINISHED,
        )
        session.flush()
        chat = _brain(
            container,
            session,
            camp,
            "chat",
            SessionState.IDLE,
            controller_session="claude-chat",
        )
        talk = _brain(
            container,
            session,
            camp,
            "conversation",
            SessionState.STOPPED,
            controller_session="claude-talk",
        )
        work = _work_item(session, camp)
        _save_error(session, STORE_ENVIRONMENT_ID)
        kept = _save_error(session, OTHER_ENV)
        update = hold(session, StoreUpdateAct.CREATE)

        with caplog.at_level(logging.INFO, logger="app.services.store_updater"):
            _run(updater)

        created = _created(session)
        assert (created.pooled, created.repo, created.name) == (
            False,
            STORE_REPOSITORY,
            STORE_NAME,
        )
        assert created.server_created_at is not None
        assert (
            f"Created environment {created.id} from {STORE_REPOSITORY}, store"
            in caplog.messages
        )
        made = fake.environment(created.id)
        assert (made.repo, made.name, made.managed_by, made.status) == (
            STORE_REPOSITORY,
            STORE_NAME,
            CLIENT_NAME,
            "running",
        )
        for run_id in (job.id, chat.id, talk.id):
            moved = _session(session, run_id)
            assert (moved.environment_id, moved.controller_session) == (
                created.id,
                None,
            )
        assert (
            _session(session, ended.id).environment_id,
            ended.controller_session,
        ) == (
            created.id,
            "claude-ended",
        )
        assert _session(session, job.id).state_code == SessionState.STOPPED
        assert _session(session, work.id).environment_id == OTHER_ENV
        assert session.scalars(select(SaveError)).all() == [kept]
        replaced = fake.environment(STORE_ENVIRONMENT_ID)
        assert (replaced.status, replaced.resets) == ("stopped", 0)
        session.refresh(replaced_row)
        assert replaced_row.server_started_at is None
        update = _update(session, update.id)
        assert update.environment_id == created.id
        assert update.stopped_at is not None and update.acted_at is not None
        assert update.stopped_at < update.acted_at
        assert (update.reconciled_at, update.error) == (None, None)
        assert fake.calls.count("POST /environments") == 1
        assert fake.calls.index(
            f"POST /environments/{STORE_ENVIRONMENT_ID}/stop"
        ) < fake.calls.index("POST /environments")

    def test_a_stages_first_create_replaces_none(
        self,
        updater: StoreUpdater,
        fake: ServedFakeController,
        session: DbSession,
        store: Environment,
    ) -> None:
        """The record's store gone and no setting: a new stage's first store
        (DB 645)."""
        store.last_state = GONE
        session.flush()
        update = hold(session, StoreUpdateAct.CREATE)

        _run(updater)

        made = _update(session, update.id)
        assert (made.acted_at is not None, made.environment_id) == (
            True,
            _created(session).id,
        )
        assert fake.environment(STORE_ENVIRONMENT_ID).status == "running"
        assert [call for call in fake.calls if call.endswith("/stop")] == []

    def test_it_waits_for_the_turns_the_stop_of_the_one_it_replaces_ends(
        self,
        container: ServiceContainer,
        supervise: Supervise,
        fake: ServedFakeController,
        session: DbSession,
        camp: Project,
        store: Environment,
    ) -> None:
        """A turn its stop by Pilot interrupted, still in flight past the
        wait: its relay ends it at the store's stop, before the switch moves
        its Session, whose relay could end it no more."""
        _hand_made(container, session, store)
        updater = _built(container, supervise, turn_wait=0.1)[0]
        chat = _brain(
            container,
            session,
            camp,
            "chat",
            SessionState.RUNNING,
            controller_session="claude-chat",
        )
        hold(session, StoreUpdateAct.CREATE)
        created_while_in_flight: list[bool] = []

        def relayed(waits: int) -> None:
            if fake.environment(STORE_ENVIRONMENT_ID).status != "stopped":
                return
            run = _session(session, chat.id)
            created_while_in_flight.append(recorded_store(session) is not None)
            if run.turn_ended_at is None:
                run.turn_ended_at = datetime.now(UTC)
                session.flush()

        handle = RoundsHandle(STORE_UPDATE_JOB, relayed)

        _run(updater, handle)

        assert created_while_in_flight[:1] == [False]
        assert _session(session, chat.id).environment_id == _created(session).id

    def test_resumed_after_its_202_it_creates_and_stops_nothing_more(
        self,
        container: ServiceContainer,
        supervise: Supervise,
        fake: ServedFakeController,
        session: DbSession,
        store: Environment,
    ) -> None:
        """Cut after the transaction that took its `202`: it waits on the
        store that `202` recorded (DB 647)."""
        _hand_made(container, session, store)
        updater = _built(container, supervise)[0]
        fake.add_environment(
            "pvginkel-pilotprojects-7d40c1",
            name=STORE_NAME,
            repo=STORE_REPOSITORY,
            status="running",
        )
        update = hold(session, StoreUpdateAct.CREATE)
        update.stopped_at = datetime.now(UTC)
        store_environment(
            session,
            "pvginkel-pilotprojects-7d40c1",
            name=STORE_NAME,
            state="provisioning",
            by=update,
        )

        _run(updater)

        assert _update(session, update.id).acted_at is not None
        assert "POST /environments" not in fake.calls
        assert [call for call in fake.calls if call.endswith("/stop")] == []
        assert fake.environment(STORE_ENVIRONMENT_ID).status == "running"

    def test_a_name_the_fleet_holds_is_the_rows_error_and_never_a_second_name(
        self,
        container: ServiceContainer,
        supervise: Supervise,
        fake: ServedFakeController,
        session: DbSession,
        store: Environment,
    ) -> None:
        _hand_made(container, session, store)
        updater = _built(container, supervise)[0]
        fake.add_environment("pvginkel-other-1", name=STORE_NAME)
        update = hold(session, StoreUpdateAct.CREATE)

        with pytest.raises(ControllerProblem) as raised:
            _run(updater)

        assert raised.value.problem_type is ControllerProblemType.NAME_CONFLICT
        failed = _update(session, update.id)
        assert failed.error == str(raised.value)
        assert failed.acted_at is None
        assert recorded_store(session) is None
        assert fake.calls.count("POST /environments") == 1

    def test_a_create_refused_at_the_nodes_cap_is_made_once_room_is_made(
        self,
        container: ServiceContainer,
        supervise: Supervise,
        fake: ServedFakeController,
        session: DbSession,
        store: Environment,
    ) -> None:
        """KubeCoder counts a create before it reads the new store's
        exemption (F170.3): the room made stops the operator's idle one."""
        _hand_made(container, session, store)
        updater = _built(container, supervise)[0]
        fake.capped()
        update = hold(session, StoreUpdateAct.CREATE)

        _run(updater)

        assert _update(session, update.id).acted_at is not None
        assert _created(session).name == STORE_NAME
        assert fake.environment(OTHER_ENV).status == "stopped"
        assert fake.calls.count("POST /environments") == 2

    @pytest.mark.parametrize("room", ["nothing to stop", "refused again"])
    def test_a_create_refused_at_the_nodes_cap_room_does_not_lift_is_the_rows_error(
        self,
        container: ServiceContainer,
        supervise: Supervise,
        fake: ServedFakeController,
        session: DbSession,
        store: Environment,
        room: str,
    ) -> None:
        _hand_made(container, session, store)
        updater = _built(container, supervise)[0]
        if room == "nothing to stop":
            fake.set_status(OTHER_ENV, "stopped")
            fake.capped()
        else:
            fake.capped(max_environments=0)
        update = hold(session, StoreUpdateAct.CREATE)

        with pytest.raises(ControllerProblem) as raised:
            _run(updater)

        assert raised.value.problem_type is ControllerProblemType.ADMISSION_BLOCKED
        assert _update(session, update.id).error == str(raised.value)
        assert recorded_store(session) is None

    def test_a_create_settled_other_than_running_is_the_rows_error_and_is_made_once(
        self,
        updater: StoreUpdater,
        fake: ServedFakeController,
        session: DbSession,
        store: Environment,
    ) -> None:
        store.last_state = GONE
        session.flush()
        fake.settle_creates("error")
        update = hold(session, StoreUpdateAct.CREATE)

        with pytest.raises(EnvironmentStartFailed):
            _run(updater)

        failed = _update(session, update.id)
        assert failed.error is not None and failed.error.endswith("it settled error")
        assert failed.acted_at is None
        created = _created(session).id

        with pytest.raises(EnvironmentStartFailed):
            _run(updater)

        assert _created(session).id == created
        assert fake.calls.count("POST /environments") == 1

    def test_a_create_whose_store_is_lost_before_it_came_up_makes_another_and_names_it(
        self,
        updater: StoreUpdater,
        fake: ServedFakeController,
        session: DbSession,
        store: Environment,
    ) -> None:
        store.last_state = GONE
        session.flush()
        fake.settle_creates("error")
        update = hold(session, StoreUpdateAct.CREATE)
        with pytest.raises(EnvironmentStartFailed):
            _run(updater)
        lost = _created(session)
        fake.remove_environment(lost.id)
        copy = session.get_one(Environment, lost.id)
        lost.last_state = copy.last_state = GONE
        session.flush()
        fake.settle_creates("running")

        _run(updater)

        created = _created(session)
        assert created.id != lost.id
        made = _update(session, update.id)
        assert (made.acted_at is not None, made.environment_id) == (True, created.id)

    def test_a_later_reset_resets_the_new_store_never_the_one_it_replaced(
        self,
        container: ServiceContainer,
        supervise: Supervise,
        fake: ServedFakeController,
        session: DbSession,
        store: Environment,
    ) -> None:
        """The store it replaced is never started, reset or stopped again
        (F170.5; DB 647)."""
        _hand_made(container, session, store)
        updater = _built(container, supervise)[0]
        created = hold(session, StoreUpdateAct.CREATE)
        _run(updater)
        lift(session, _update(session, created.id))
        calls = len(fake.calls)
        reset = hold(session)

        _run(updater)

        new = _created(session).id
        made = _update(session, reset.id)
        assert (made.acted_at is not None, made.environment_id) == (True, new)
        assert fake.environment(new).resets == 1
        assert all(STORE_ENVIRONMENT_ID not in call for call in fake.calls[calls:])

    def test_a_chat_opened_before_the_switch_goes_on_with_its_conversation_in_the_new_store(
        self,
        container: ServiceContainer,
        supervise: Supervise,
        fake: ServedFakeController,
        session: DbSession,
        camp: Project,
        store: Environment,
    ) -> None:
        """Its next message re-creates its session in the new store, resuming
        the conversation it held in the one replaced (F170.4)."""
        _hand_made(container, session, store)
        updater, starts, _ = _built(container, supervise, turn_wait=0.1)
        person = session.get_one(User, camp.created_by_user_id)
        fake.put_file(STORE_ENVIRONMENT_ID, f"{CAMP_FOLDER}/plan.json", b"{}")
        chats = container.chat_service()
        first = chats.send(camp.id, person, "One")
        clear_after_commit_callbacks()
        starts.run(first.session_id, LoopHandle(f"start:{first.session_id}"))
        clear_after_commit_callbacks()
        run = _session(session, first.session_id)
        assert run.controller_session is not None
        fake.play(
            STORE_ENVIRONMENT_ID,
            run.controller_session,
            [json.dumps({"type": "system", "subtype": "init", "session_id": TALKED})],
        )
        fake.finish(STORE_ENVIRONMENT_ID, run.controller_session, "success", "Done.")
        container.relay_service().relay(run.id, LoopHandle(f"relay:{run.id}"))
        clear_after_commit_callbacks()
        assert _session(session, run.id).conversation_id == TALKED
        update = hold(session, StoreUpdateAct.CREATE)
        _run(updater)
        lift(session, _update(session, update.id))
        new = _created(session).id
        fake.put_file(new, f"{STORE_REPO}/CLAUDE.md", b"# Pilot\n")
        fake.put_file(new, f"{CAMP_FOLDER}/plan.json", b"{}")

        second = chats.send(camp.id, person, "Two")

        assert (second.session_id, second.seq, second.error) == (run.id, 2, None)
        [resumed] = fake.sessions(new)
        assert resumed.session_id == TALKED
        run = _session(session, run.id)
        assert (run.environment_id, run.controller_session) == (new, resumed.name)

    def test_its_switch_waits_for_a_sync_call_of_the_one_it_replaces_and_deletes_its_save_errors(
        self,
        committed_app: Flask,
        committed_fake: ServedFakeController,
        supervise: Supervise,
    ) -> None:
        """A put of the store it replaces, let through before the switch, keys
        its Save Error under that store, which the switch deletes, never under
        the new one (DB 647)."""
        container = committed_app.container
        with scoped_session(container) as db:
            _project(db, _person(db), "camp")
            _hand_made(container, db, store_environment(db))
            hold(db, StoreUpdateAct.CREATE)
        updater = _built(container, supervise)[0]

        with scoped_session(container):
            sync = container.sync_service()
            sync.admit(f"Bearer {SYNC_TOKEN}", STORE_ENVIRONMENT_ID, "2")
            creating = in_thread(lambda: _run(updater))
            wait_until(
                lambda: lock_waits(container) == 1, "the switch waiting for the call"
            )
            assert "POST /environments" in committed_fake.calls
            assert sync.put("camp/plan.json", MISSPELT_PLAN, None, None).held

        creating.result()
        with scoped_session(container) as db:
            assert recorded_store(db) not in (None, STORE_ENVIRONMENT_ID)
            assert db.scalars(select(SaveError)).all() == []
