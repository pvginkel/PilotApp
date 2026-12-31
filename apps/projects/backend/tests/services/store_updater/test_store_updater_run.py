"""The store's update, run by the server from its row (F144.3, F170.3 to
F170.5, F172.2; design 5 D2, D4, D6, D7, D9; DB Store Update, assertions 279
to 281, 647 and 648): the stops by Pilot, the act — the store's reset, the
create of `pilot-store` where the record names no store, with the switch of
the store's work to it, or the server's restart of the store, which stops
nothing — the wait for its sidecar's reconcile, the retries of the jobs it
stopped and the lift, each phase written once and in order, through two
processes at once, a cut and an outage.

`TestRun`, `TestLift`, `TestTimer` and `TestReconciled` call the loop's run,
the tick and the sync's note on the test's session, as their callers do.
`TestSequence` runs the job from the row's commit on a database of its own, as
the supervisor does, on the fake controller and the fake sidecar."""

from datetime import UTC, datetime

import pytest
from sqlalchemy.orm import Session as DbSession

from app import models
from app.agents.calls import GONE
from app.agents.environment_service import EnvironmentStartFailed
from app.agents.models import Environment as AgentsEnvironment
from app.core_exceptions import ExternalServiceException
from app.models import Chat, Conversation, Environment, Project, User
from app.models.reference import SessionState
from app.services.container import ServiceContainer
from app.services.controller_problems import ControllerUnreachable
from app.services.environment_store import NO_STORE
from app.services.session_start_held import RELEASE_KEY, START_JOB
from app.services.session_start_resume import NUDGE_KEY
from app.services.store_updater import STORE_UPDATE_JOB, StoreUpdater
from app.services.supervisor import LoopHandle
from tests.services.store_updater.support import (
    OTHER_ENV,
    _asked,
    _brain,
    _built,
    _pilot_id,
    _project,
    _run,
    _session,
    _tells,
    _update,
    _work_item,
)
from tests.support.environments import (
    ELSEWHERE,
    HAND_MADE_STORE,
    names_the_store,
    store_elsewhere,
)
from tests.support.fake_controller import ServedFakeController
from tests.support.fake_sidecar import STORE_ENVIRONMENT_ID
from tests.support.store_updates import hold
from tests.support.supervisor import RoundsHandle, Supervise

pytestmark = pytest.mark.usefixtures("store")


class TestRun:
    def test_it_stops_the_stores_jobs_and_chats_by_pilot_resets_the_store_alone_and_waits_for_the_sync(
        self,
        container: ServiceContainer,
        updater: StoreUpdater,
        fake: ServedFakeController,
        session: DbSession,
        camp: Project,
    ) -> None:
        chat = _brain(container, session, camp, "chat", SessionState.RUNNING)
        starting = _brain(container, session, camp, "job", SessionState.STARTING)
        held = _brain(container, session, camp, "job", SessionState.HELD, briefed=False)
        work = _work_item(session, camp)
        update = hold(session)

        _run(updater)

        update = _update(session, update.id)
        pilot = _pilot_id(session)
        for stopped in (_session(session, chat.id), _session(session, starting.id)):
            assert (stopped.state_code, stopped.stopped_by_user_id) == (
                SessionState.STOPPED,
                pilot,
            )
            assert stopped.stopped_at is not None
            assert update.made_at <= stopped.stopped_at
            assert update.stopped_at is not None
            assert stopped.stopped_at <= update.stopped_at
        # The chat's turn is its relay's to end; none runs here, so the wait
        # ran to its bound.
        assert _session(session, chat.id).turn_ended_at is None
        assert session.get_one(Chat, chat.id).closed_at is None
        assert _session(session, held.id).state_code == SessionState.HELD
        assert _session(session, work.id).state_code == SessionState.RUNNING
        assert update.acted_at is not None and update.stopped_at < update.acted_at
        assert (update.reconciled_at, update.lifted_at, update.error) == (
            None,
            None,
            None,
        )
        assert fake.environment(STORE_ENVIRONMENT_ID).resets == 1
        assert fake.environment(STORE_ENVIRONMENT_ID).status == "running"
        assert fake.environment(OTHER_ENV).resets == 0

    def test_it_stops_a_running_conversation_by_pilot_and_waits_for_its_turn(
        self,
        container: ServiceContainer,
        updater: StoreUpdater,
        fake: ServedFakeController,
        session: DbSession,
        camp: Project,
    ) -> None:
        """DB 279, 335: stopped as a Chat is, and left open."""
        talk = _brain(container, session, camp, "conversation", SessionState.RUNNING)
        update = hold(session)
        handle = RoundsHandle(STORE_UPDATE_JOB, lambda waits: None)

        _run(updater, handle)

        update = _update(session, update.id)
        stopped = _session(session, talk.id)
        assert (stopped.state_code, stopped.stopped_by_user_id) == (
            SessionState.STOPPED,
            _pilot_id(session),
        )
        assert update.stopped_at is not None and update.acted_at is not None
        # Its turn is its relay's to end; none runs here, so the wait ran.
        assert stopped.turn_ended_at is None
        assert handle.waits > 0
        assert session.get_one(Conversation, talk.id).closed_at is None

    @pytest.mark.parametrize("where", ELSEWHERE)
    @pytest.mark.parametrize("kind", ["job", "chat", "conversation"])
    def test_it_stops_and_waits_for_the_sessions_of_a_store_the_record_does_not_name(
        self,
        container: ServiceContainer,
        supervise: Supervise,
        fake: ServedFakeController,
        session: DbSession,
        camp: Project,
        where: str,
        kind: str,
    ) -> None:
        """The store is every Environment that is or was it (DB decision
        96): the hand-made one, and one the record named and lost, whose
        Sessions a create leaves where they are (P-558); a work item, in an
        environment of its own, is not."""
        env_id = store_elsewhere(container, session, where)
        fake.add_environment(
            HAND_MADE_STORE, name="PilotProjects-hand-made", status="running"
        )
        updater = _built(container, supervise, turn_wait=0.1)[0]
        run = _brain(container, session, camp, kind, SessionState.RUNNING)
        run.environment_id, run.controller_session = env_id, "claude-chat"
        work = _work_item(session, camp)
        update = hold(session)
        handle = RoundsHandle(STORE_UPDATE_JOB, lambda waits: None)

        _run(updater, handle)

        stopped = _session(session, run.id)
        assert (stopped.state_code, stopped.stopped_by_user_id) == (
            SessionState.STOPPED,
            _pilot_id(session),
        )
        # Its turn is its relay's to end; none runs here, so the wait ran.
        assert stopped.turn_ended_at is None
        assert handle.waits > 0
        assert _update(session, update.id).stopped_at is not None
        assert _session(session, work.id).state_code == SessionState.RUNNING

    def test_it_waits_for_no_turn_of_a_work_item_stopped_in_an_environment_of_its_own(
        self,
        updater: StoreUpdater,
        session: DbSession,
        camp: Project,
    ) -> None:
        """A work item stopped by a person during the update, its turn still
        in flight, is no Session of the store's (DB decision 96)."""
        work = _work_item(session, camp)
        update = hold(session)
        now = datetime.now(UTC)
        work.state_code, work.stopped_at = SessionState.STOPPED, now
        work.stopped_by_user_id = camp.created_by_user_id
        work.turns, work.turn_started_at = 1, now
        session.flush()
        handle = RoundsHandle(STORE_UPDATE_JOB, lambda waits: None)

        _run(updater, handle)

        assert handle.waits == 0
        assert _session(session, work.id).turn_ended_at is None
        assert _update(session, update.id).stopped_at is not None

    def test_a_store_no_report_has_reached_takes_the_controllers_first(
        self,
        updater: StoreUpdater,
        fake: ServedFakeController,
        session: DbSession,
        store: Environment,
    ) -> None:
        """No brain session has started there and its sidecar never synced:
        the reset locks the row the report has reached (DB 279)."""
        update = hold(session)

        _run(updater)

        reset = _update(session, update.id)
        assert (reset.acted_at is not None, reset.environment_id) == (True, store.id)
        session.refresh(store)
        assert store.name == "PilotProjects"
        assert fake.environment(STORE_ENVIRONMENT_ID).resets == 1

    def test_while_the_record_names_none_it_resets_the_settings_store(
        self,
        container: ServiceContainer,
        supervise: Supervise,
        fake: ServedFakeController,
        session: DbSession,
        store: Environment,
    ) -> None:
        """F170.2: the hand-made store, before the switch, its row made from
        the controller's report on Pilot's first touch."""
        store.last_state = GONE
        session.flush()
        names_the_store(container, OTHER_ENV)
        updater = _built(container, supervise)[0]
        update = hold(session)

        _run(updater)

        reset = _update(session, update.id)
        assert (reset.acted_at is not None, reset.environment_id) == (True, OTHER_ENV)
        row = session.get_one(AgentsEnvironment, OTHER_ENV)
        assert (row.server_created_at, row.name) == (None, "Example-2")
        assert fake.environment(OTHER_ENV).resets == 1
        assert fake.environment(STORE_ENVIRONMENT_ID).resets == 0

    def test_with_no_store_the_reset_is_the_updates_error(
        self,
        updater: StoreUpdater,
        fake: ServedFakeController,
        session: DbSession,
        store: Environment,
    ) -> None:
        store.last_state = GONE
        session.flush()
        update = hold(session)

        with pytest.raises(ExternalServiceException):
            _run(updater)

        update = _update(session, update.id)
        assert update.acted_at is None
        assert update.error == (
            f"Cannot reset the store because external service failed: {NO_STORE}"
        )
        assert fake.environment(STORE_ENVIRONMENT_ID).resets == 0

    def test_a_session_gone_running_since_the_stops_is_stopped_before_stopped_at(
        self,
        container: ServiceContainer,
        updater: StoreUpdater,
        fake: ServedFakeController,
        session: DbSession,
        camp: Project,
    ) -> None:
        """A start whose gate read came before the update's commit commits
        `starting` after it."""
        _brain(container, session, camp, "chat", SessionState.RUNNING)
        update = hold(session)
        late: list[models.Session] = []

        def started_late(waits: int) -> None:
            if waits == 1:
                late.append(
                    _brain(
                        container,
                        session,
                        _project(
                            session,
                            session.get_one(User, camp.created_by_user_id),
                            "soup",
                        ),
                        "chat",
                        SessionState.STARTING,
                    )
                )

        _run(updater, RoundsHandle(STORE_UPDATE_JOB, started_late))

        (started,) = late
        stopped = _session(session, started.id)
        update = _update(session, update.id)
        assert stopped.state_code == SessionState.STOPPED
        assert stopped.stopped_at is not None and update.stopped_at is not None
        assert stopped.stopped_at <= update.stopped_at

    def test_a_lift_asked_during_the_wait_writes_no_later_phase(
        self,
        container: ServiceContainer,
        updater: StoreUpdater,
        fake: ServedFakeController,
        session: DbSession,
        camp: Project,
    ) -> None:
        _brain(container, session, camp, "chat", SessionState.RUNNING)
        update = hold(session)

        def lift_asked(waits: int) -> None:
            container.store_update_service().request_lift()

        _run(updater, RoundsHandle(STORE_UPDATE_JOB, lift_asked))

        update = _update(session, update.id)
        assert (update.stopped_at, update.acted_at, update.reconciled_at) == (
            None,
            None,
            None,
        )
        assert update.lifted_at is not None
        assert fake.environment(STORE_ENVIRONMENT_ID).resets == 0

    def test_a_lift_asked_before_the_stop_stops_nothing(
        self,
        container: ServiceContainer,
        updater: StoreUpdater,
        fake: ServedFakeController,
        session: DbSession,
        camp: Project,
    ) -> None:
        chat = _brain(container, session, camp, "chat", SessionState.RUNNING)
        update = hold(session)
        container.store_update_service().request_lift()

        _run(updater)

        assert _session(session, chat.id).state_code == SessionState.RUNNING
        update = _update(session, update.id)
        assert (update.stopped_at, update.acted_at) == (None, None)
        assert update.lifted_at is not None

    def test_a_reset_refused_is_the_rows_error_raised_for_the_backoff_and_cleared_at_the_next(
        self,
        updater: StoreUpdater,
        fake: ServedFakeController,
        session: DbSession,
    ) -> None:
        """A store that lost its exemption meets the node's cap (design 5's
        Risks): the controller's reason whole on the row, tried again."""
        fake.set_exempt(STORE_ENVIRONMENT_ID, False)
        fake.capped(STORE_ENVIRONMENT_ID)
        update = hold(session)

        with pytest.raises(EnvironmentStartFailed) as raised:
            _run(updater)

        failed = _update(session, update.id)
        assert failed.error == str(raised.value)
        assert "the controller refused its reset" in failed.error
        assert failed.stopped_at is not None and failed.acted_at is None
        fake.capped(STORE_ENVIRONMENT_ID, on=False)

        _run(updater)

        reset = _update(session, update.id)
        assert reset.acted_at is not None and reset.error is None

    def test_a_reset_settled_other_than_running_is_the_rows_error(
        self,
        updater: StoreUpdater,
        fake: ServedFakeController,
        session: DbSession,
    ) -> None:
        fake.settle_starts(STORE_ENVIRONMENT_ID, "error")
        update = hold(session)

        with pytest.raises(EnvironmentStartFailed):
            _run(updater)

        failed = _update(session, update.id)
        assert failed.error is not None and failed.error.endswith("it settled error")
        assert failed.acted_at is None

    def test_a_controller_that_does_not_answer_writes_no_error(
        self,
        updater: StoreUpdater,
        fake: ServedFakeController,
        session: DbSession,
    ) -> None:
        update = hold(session)
        update.error = "the store's reset settled error"
        session.flush()
        fake.outage()

        with pytest.raises(ControllerUnreachable):
            _run(updater)

        waiting = _update(session, update.id)
        # The last failure was cleared at this attempt, and the outage
        # writes none.
        assert (waiting.acted_at, waiting.error) == (None, None)
        assert waiting.stopped_at is not None

    def test_it_waits_for_the_sync_writing_nothing(
        self,
        updater: StoreUpdater,
        fake: ServedFakeController,
        session: DbSession,
    ) -> None:
        update = hold(session)
        update.stopped_at = update.acted_at = datetime.now(UTC)
        session.flush()

        _run(updater)

        waiting = _update(session, update.id)
        assert (waiting.reconciled_at, waiting.lifted_at) == (None, None)
        assert fake.environment(STORE_ENVIRONMENT_ID).resets == 0

    @pytest.mark.parametrize("asked", [False, True], ids=["reconciled", "lift asked"])
    def test_the_lift_releases_the_held_starts_sends_the_nudges_and_tells_the_conditions(
        self,
        container: ServiceContainer,
        updater: StoreUpdater,
        session: DbSession,
        monkeypatch: pytest.MonkeyPatch,
        asked: bool,
    ) -> None:
        update = hold(session)
        update.stopped_at = update.acted_at = datetime.now(UTC)
        if asked:
            update.lift_requested_at = datetime.now(UTC)
        else:
            update.reconciled_at = datetime.now(UTC)
        session.flush()
        loops = _asked(updater, monkeypatch)
        told = _tells(container)

        updater.run(LoopHandle(STORE_UPDATE_JOB))

        lifted = _update(session, update.id)
        assert lifted.lifted_at is not None
        assert lifted.lifted_at >= (lifted.reconciled_at or lifted.lift_requested_at)
        assert f"{START_JOB}:{RELEASE_KEY}" in loops
        assert f"{START_JOB}:{NUDGE_KEY}" in loops
        assert told == [None]
