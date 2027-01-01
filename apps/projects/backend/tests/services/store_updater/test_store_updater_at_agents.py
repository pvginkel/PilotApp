"""What the store's update asks of Agents, and when (F170.3, F172.2; DB 279, 647, 648): the
store is closed for starts from its act to its lift and never longer, its create goes on
with the store that was made already, and any call that gets no answer is made again."""

import uuid
from collections.abc import Callable
from datetime import datetime

import pytest
from sqlalchemy.orm import Session as DbSession

from app.core_exceptions import ExternalServiceException
from app.models import Environment, Hold, Project
from app.models.reference import HoldKind, SessionState, StoreUpdateAct
from app.services.container import ServiceContainer
from app.services.controller_problems import ControllerUnreachable
from app.services.environment_store import recorded_store
from app.services.lease_registrations import STORES_REASON
from app.services.session_start_service import SessionStartService
from app.services.store_updater import CLOSED_FOR, StoreUpdater
from app.services.supervisor import LoopHandle
from app.utils.after_commit import clear_after_commit_callbacks
from tests.services.store_updater.support import (
    _brain,
    _built,
    _created,
    _hand_made,
    _run,
    _session,
    _update,
)
from tests.support.agents import behind, no_answer, unanswered
from tests.support.environments import environment_row, told
from tests.support.fake_controller import ServedFakeController
from tests.support.fake_sidecar import STORE_ENVIRONMENT_ID
from tests.support.leases import leases, registered
from tests.support.store_updates import hold, lift
from tests.support.supervisor import Supervise

ACTS = pytest.mark.parametrize("act", list(StoreUpdateAct))


def _closed(db: DbSession, env_id: str) -> str | None:
    """The words with which the environment is closed for starts, None while it is open."""
    row = environment_row(db, env_id)
    return None if row is None else row.closed_for_starts_words


def _reconciled(updater: StoreUpdater, db: DbSession, update_id: int) -> None:
    """The store's sidecar has posted its manifest, and the sequence goes on."""
    assert _update(db, update_id).acted_at is not None
    updater.reconciled(db, fresh=True)
    _run(updater)


@pytest.fixture
def stored(
    container: ServiceContainer, session: DbSession, store: Environment
) -> Callable[[StoreUpdateAct], str | None]:
    """What an update of an act finds: the store that the record names, which both sides
    have; or, for a create, the hand-made one alone. Its id, None where the act is to
    create the store."""

    def found(act: StoreUpdateAct) -> str | None:
        if act is StoreUpdateAct.CREATE:
            _hand_made(container, session, store)
            return None
        told(session, store)
        return store.id

    return found


class TestClosedForStarts:
    @ACTS
    def test_the_store_is_closed_from_the_act_on_and_open_at_the_lift(
        self,
        container: ServiceContainer,
        supervise: Supervise,
        fake: ServedFakeController,
        session: DbSession,
        stored: Callable[[StoreUpdateAct], str | None],
        act: StoreUpdateAct,
    ) -> None:
        """Before the lift is saved, which releases the starts that it held."""
        stored(act)
        updater = _built(container, supervise)[0]
        update = hold(session, act)
        up = {
            StoreUpdateAct.RESET: "reset_for_holder",
            StoreUpdateAct.RESTART: "restart_for_holder",
            StoreUpdateAct.CREATE: "wait_until_up",
        }[act]
        as_it_acted: list[str | None] = []

        def look() -> None:
            as_it_acted.append(_closed(session, recorded_store(session) or ""))

        with behind(container, up, look):
            _run(updater)

        store = recorded_store(session)
        assert store is not None
        assert as_it_acted == [CLOSED_FOR]
        assert _closed(session, store) == CLOSED_FOR

        lifted_as_it_opened: list[datetime | None] = []
        with behind(
            container,
            "open_for_starts",
            lambda: lifted_as_it_opened.append(_update(session, update.id).lifted_at),
        ):
            _reconciled(updater, session, update.id)

        assert lifted_as_it_opened == [None]
        assert _update(session, update.id).lifted_at is not None
        assert _closed(session, store) is None

    def test_the_store_that_a_create_replaces_is_closed_before_its_stop_and_opened(
        self,
        container: ServiceContainer,
        supervise: Supervise,
        fake: ServedFakeController,
        session: DbSession,
        stored: Callable[[StoreUpdateAct], str | None],
    ) -> None:
        stored(StoreUpdateAct.CREATE)
        updater = _built(container, supervise)[0]
        update = hold(session, StoreUpdateAct.CREATE)
        closed: list[str | None] = []

        with behind(
            container,
            "stop_for_holder",
            lambda: closed.append(_closed(session, STORE_ENVIRONMENT_ID)),
        ):
            _run(updater)
        _reconciled(updater, session, update.id)

        assert closed == [CLOSED_FOR]
        assert _closed(session, STORE_ENVIRONMENT_ID) is None

    def test_a_lift_asked_as_it_acts_opens_it(
        self,
        container: ServiceContainer,
        updater: StoreUpdater,
        fake: ServedFakeController,
        session: DbSession,
        stored: Callable[[StoreUpdateAct], str | None],
    ) -> None:
        stored(StoreUpdateAct.RESET)
        update = hold(session)
        fake.settle_starts(STORE_ENVIRONMENT_ID, "error")
        with pytest.raises(ExternalServiceException):
            _run(updater)
        assert _closed(session, STORE_ENVIRONMENT_ID) == CLOSED_FOR

        container.store_update_service().request_lift()
        _run(updater)

        assert _update(session, update.id).lifted_at is not None
        assert _closed(session, STORE_ENVIRONMENT_ID) is None

    def test_a_restart_that_is_lifted_with_no_act_at_a_later_attempt_opens_it(
        self,
        container: ServiceContainer,
        updater: StoreUpdater,
        fake: ServedFakeController,
        session: DbSession,
        camp: Project,
        stored: Callable[[StoreUpdateAct], str | None],
    ) -> None:
        """The attempt before it closed the store, and failed. It opens before the lift is
        saved, which releases the starts that it held."""
        stored(StoreUpdateAct.RESTART)
        fake.set_status(STORE_ENVIRONMENT_ID, "stopped")
        update = hold(session, StoreUpdateAct.RESTART)
        with pytest.raises(ExternalServiceException):
            _run(updater)
        assert _closed(session, STORE_ENVIRONMENT_ID) == CLOSED_FOR
        _brain(container, session, camp, "chat", SessionState.RUNNING)
        lifted_as_it_opened: list[datetime | None] = []

        with behind(
            container,
            "open_for_starts",
            lambda: lifted_as_it_opened.append(_update(session, update.id).lifted_at),
        ):
            _run(updater)

        assert lifted_as_it_opened == [None]
        lifted = _update(session, update.id)
        assert (lifted.lifted_at is not None, lifted.acted_at) == (True, None)
        assert _closed(session, STORE_ENVIRONMENT_ID) is None

    def test_one_closed_as_another_process_lifted_the_update_is_opened(
        self,
        container: ServiceContainer,
        updater: StoreUpdater,
        fake: ServedFakeController,
        session: DbSession,
        stored: Callable[[StoreUpdateAct], str | None],
    ) -> None:
        stored(StoreUpdateAct.RESET)
        update = hold(session)

        with behind(
            container,
            "close_for_starts",
            lambda: lift(session, _update(session, update.id)),
        ):
            _run(updater)

        assert _update(session, update.id).acted_at is None
        assert _closed(session, STORE_ENVIRONMENT_ID) is None


class TestAStartThatMeetsIt:
    def _starting(
        self, container: ServiceContainer, db: DbSession, project: Project
    ) -> uuid.UUID:
        """A chat's start that read the gate before the update's commit."""
        return _brain(
            container, db, project, "chat", SessionState.STARTING, briefed=True
        ).id

    def _started(self, starts: SessionStartService, run_id: uuid.UUID) -> None:
        starts.run(run_id, LoopHandle(f"start:{run_id}"))
        clear_after_commit_callbacks()

    def test_it_is_held_for_the_update_and_goes_on_behind_the_lift(
        self,
        container: ServiceContainer,
        supervise: Supervise,
        fake: ServedFakeController,
        session: DbSession,
        camp: Project,
        stored: Callable[[StoreUpdateAct], str | None],
    ) -> None:
        stored(StoreUpdateAct.RESTART)
        updater, starts, _ = _built(container, supervise)
        container.lease_sender().send()
        update = hold(session, StoreUpdateAct.RESTART)
        started: list[uuid.UUID] = []

        def starts_late() -> None:
            started.append(self._starting(container, session, camp))
            self._started(starts, started[0])

        with behind(container, "close_for_starts", starts_late):
            _run(updater)

        [run_id] = started
        assert _session(session, run_id).state_code == SessionState.HELD
        [held] = session.query(Hold).filter_by(session_id=run_id).all()
        assert (held.kind_code, held.ended_at) == (HoldKind.STORE_UPDATE, None)
        assert fake.sessions(STORE_ENVIRONMENT_ID) == []

        _reconciled(updater, session, update.id)
        fake.put_file(STORE_ENVIRONMENT_ID, "/work/Projects/camp/plan.json", b"{}")
        starts.release(LoopHandle("release"))
        clear_after_commit_callbacks()
        self._started(starts, run_id)

        assert _session(session, run_id).state_code == SessionState.RUNNING

    def test_with_no_update_it_fails_in_the_words_it_was_closed_with(
        self,
        container: ServiceContainer,
        supervise: Supervise,
        fake: ServedFakeController,
        session: DbSession,
        camp: Project,
        stored: Callable[[StoreUpdateAct], str | None],
    ) -> None:
        """It goes round for no reason that will pass by itself."""
        stored(StoreUpdateAct.RESET)
        _, starts, _ = _built(container, supervise)
        container.lease_sender().send()
        container.agents().close_for_starts(STORE_ENVIRONMENT_ID, CLOSED_FOR)
        run_id = self._starting(container, session, camp)

        self._started(starts, run_id)

        failed = _session(session, run_id)
        assert failed.state_code == SessionState.FAILED
        assert failed.error is not None and failed.error.endswith(CLOSED_FOR)


class TestTheCreatesLease:
    def test_the_store_has_from_its_create_on_the_lease_that_it_keeps(
        self,
        container: ServiceContainer,
        supervise: Supervise,
        fake: ServedFakeController,
        session: DbSession,
        camp: Project,
        stored: Callable[[StoreUpdateAct], str | None],
    ) -> None:
        """And a job of the store it replaced has its own there, by the move and by the
        list behind the switch."""
        stored(StoreUpdateAct.CREATE)
        updater = _built(container, supervise, turn_wait=0.1)[0]
        _brain(
            container,
            session,
            camp,
            "job",
            SessionState.STOPPED,
            controller_session="claude-job",
            briefed=False,
        )
        hold(session, StoreUpdateAct.CREATE)
        as_created: list[tuple[uuid.UUID, str | None]] = []
        as_moved: list[set[str | None]] = []

        def created() -> None:
            as_created.extend(
                (lease.id, lease.environment_id)
                for lease in leases(session)
                if lease.reason == STORES_REASON
                and lease.environment_id != STORE_ENVIRONMENT_ID
            )

        def moved() -> None:
            as_moved.append({lease.environment_id for lease in leases(session)})

        with (
            behind(container, "create_for_holder", created),
            behind(container, "move_everything", moved),
        ):
            _run(updater)

        store = _created(session).id
        [(lease_id, _)] = as_created
        assert as_created == [(lease_id, store)]
        assert as_moved == [{store}]
        container.lease_sender().send()
        its_own = [
            row
            for row in registered(session)
            if row.work_id is None and row.environment_id == store
        ]
        assert [row.id for row in its_own] == [lease_id]
        assert {
            lease.held_for.split("/")[0]: lease.environment_id
            for lease in leases(session)
            if lease.environment_id == store
        } == {"store": store, "work": store}

    def test_with_nothing_to_create_any_more_nothing_is_asked(
        self,
        container: ServiceContainer,
        supervise: Supervise,
        fake: ServedFakeController,
        session: DbSession,
        stored: Callable[[StoreUpdateAct], str | None],
    ) -> None:
        """Another process lifted the update as this one stopped the store it was to
        replace."""
        stored(StoreUpdateAct.CREATE)
        updater = _built(container, supervise)[0]
        update = hold(session, StoreUpdateAct.CREATE)
        turns_ended = updater._turns_ended

        def then_lifted(handle: LoopHandle, update_id: int) -> bool:
            ended = turns_ended(handle, update_id)
            lift(session, _update(session, update_id))
            return ended

        updater._turns_ended = then_lifted  # type: ignore[method-assign]

        _run(updater)

        assert "POST /environments" not in fake.calls
        assert _update(session, update.id).environment_id is None


UNANSWERED = pytest.mark.parametrize(
    ("act", "call"),
    [
        (StoreUpdateAct.RESET, "close_for_starts"),
        (StoreUpdateAct.RESET, "reset_for_holder"),
        (StoreUpdateAct.RESTART, "restart_for_holder"),
        (StoreUpdateAct.CREATE, "stop_for_holder"),
        (StoreUpdateAct.CREATE, "take_leases"),
        (StoreUpdateAct.CREATE, "create_for_holder"),
        (StoreUpdateAct.CREATE, "move_everything"),
        (StoreUpdateAct.CREATE, "wait_until_up"),
    ],
)


class TestWithoutAnAnswer:
    @no_answer
    @UNANSWERED
    def test_the_act_is_made_again_and_the_update_goes_on(
        self,
        container: ServiceContainer,
        supervise: Supervise,
        fake: ServedFakeController,
        session: DbSession,
        stored: Callable[[StoreUpdateAct], str | None],
        act: StoreUpdateAct,
        call: str,
        arrived: bool,
    ) -> None:
        """It writes no error, as at KubeCoder's silence, and creates one store alone."""
        stored(act)
        updater = _built(container, supervise)[0]
        update = hold(session, act)

        with (
            unanswered(container, call, arrived=arrived) as lost,
            pytest.raises(ControllerUnreachable),
        ):
            _run(updater)

        assert len(lost) == 1
        waiting = _update(session, update.id)
        assert (waiting.acted_at, waiting.error) == (None, None)

        _run(updater)

        acted = _update(session, update.id)
        store = recorded_store(session)
        assert acted.acted_at is not None and acted.environment_id == store
        assert store is not None
        assert fake.environment(store).status == "running"
        created = act is StoreUpdateAct.CREATE
        assert fake.calls.count("POST /environments") == (1 if created else 0)

    @no_answer
    def test_the_store_is_opened_and_the_update_lifted_at_the_next_attempt(
        self,
        container: ServiceContainer,
        updater: StoreUpdater,
        fake: ServedFakeController,
        session: DbSession,
        stored: Callable[[StoreUpdateAct], str | None],
        arrived: bool,
    ) -> None:
        stored(StoreUpdateAct.RESET)
        update = hold(session)
        _run(updater)
        updater.reconciled(session, fresh=True)

        with (
            unanswered(container, "open_for_starts", arrived=arrived),
            pytest.raises(ControllerUnreachable),
        ):
            _run(updater)
        assert _update(session, update.id).lifted_at is None

        _run(updater)

        assert _update(session, update.id).lifted_at is not None
        assert _closed(session, STORE_ENVIRONMENT_ID) is None
