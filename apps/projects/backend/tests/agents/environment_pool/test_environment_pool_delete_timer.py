"""The pool: environments of Pilot's own named, freed and deleted, and the delete timer (design 2 §13.5; F143.1, F143.3; DB 239, 240, 242; slice 020's refinement D1). An environment not the pool's is never renamed or deleted, nor one that a lease is on (`TestDeleteTimer`)."""

from collections.abc import Callable
from datetime import UTC, datetime, timedelta

import pytest
from flask import Flask
from sqlalchemy import select
from sqlalchemy.orm import Session
from werkzeug.wrappers import Request, Response

from app.agents.calls import GONE, LeaseStrength
from app.agents.environment_pool import DELETE_TIMER, EnvironmentPool
from app.agents.models import Environment
from app.database import scoped_session
from app.models import Project, StandaloneChat, StandaloneChatRun
from app.models import Session as AgentSession
from app.models.reference import SessionState
from app.services.container import ServiceContainer
from app.services.controller_problems import (
    ControllerProblem,
    ControllerProblemType,
    ControllerUnreachable,
)
from app.services.environment_store import STORE_NAME
from app.services.fake_controller import FakeController
from tests.agents.environment_pool.support import (
    _READS,
    _before_the_next_lock,
    _env_ids_with_a_lease,
    _services,
    _take_first,
    _taken,
)
from tests.support.environments import (
    DELETE_AFTER,
    ENV,
    NO_CLAIM,
    STOP_AFTER,
    agent_session,
    chat_run,
    claim_of,
    claim_stop,
    committed_column,
    environment_row,
    past_due,
    pool_environment,
    registered_document,
    reported_environment,
    store_environment,
)
from tests.support.fake_controller import (
    ControllerClient,
    ServedFakeController,
    client_of,
)
from tests.support.fake_sidecar import STORE_ENVIRONMENT_ID
from tests.support.leases import RESERVED, leased, send_leases
from tests.support.locks import in_thread
from tests.support.supervisor import Supervise, listening


class TestName:
    """The name, the taking Project's slug at every take (§13.5; V17)."""

    def test_it_is_renamed_the_slug_and_its_row_named_so(
        self,
        pool: EnvironmentPool,
        fake_controller: ServedFakeController,
        session: Session,
    ) -> None:
        fake_controller.add_environment(ENV)
        pool_environment(session)
        session.commit()

        assert pool.name(ENV, "camp").environment.name == "camp"

        assert fake_controller.environment(ENV).name == "camp"
        row = environment_row(session)
        assert row is not None and row.name == "camp"
        assert fake_controller.calls == [f"POST /environments/{ENV}/rename"]

    def test_a_name_the_fleet_holds_takes_the_first_free_suffix(
        self,
        pool: EnvironmentPool,
        fake_controller: ServedFakeController,
        session: Session,
    ) -> None:
        fake_controller.add_environment(ENV, name="dune")
        fake_controller.add_environment("operators-env", name="camp")
        pool_environment(session)
        session.commit()

        assert pool.name(ENV, "camp").environment.name == "camp-2"

        assert fake_controller.environment(ENV).name == "camp-2"

    def test_the_name_it_has_is_its_own(
        self,
        pool: EnvironmentPool,
        fake_controller: ServedFakeController,
        session: Session,
    ) -> None:
        fake_controller.add_environment(ENV, name="camp")
        pool_environment(session)
        session.commit()

        assert pool.name(ENV, "camp").environment.name == "camp"

    def test_with_no_slug_its_name_is_cleared(
        self,
        pool: EnvironmentPool,
        fake_controller: ServedFakeController,
        session: Session,
    ) -> None:
        # A draft's take: it has no slug.
        fake_controller.add_environment(ENV, name="camp")
        pool_environment(session)
        session.commit()

        assert pool.name(ENV, None).environment.name == ENV

        assert fake_controller.environment(ENV).name is None

    @pytest.mark.parametrize(
        ("gone", "problem_type"),
        [
            (False, ControllerProblemType.CONFLICT),
            (True, ControllerProblemType.NOT_FOUND),
        ],
        ids=["deleting", "gone"],
    )
    def test_a_refusal_is_the_controllers_problem(
        self,
        pool: EnvironmentPool,
        fake_controller: ServedFakeController,
        session: Session,
        gone: bool,
        problem_type: ControllerProblemType,
    ) -> None:
        if not gone:
            fake_controller.add_environment(ENV, status="deleting")
        pool_environment(session)
        session.commit()

        with pytest.raises(ControllerProblem) as raised:
            pool.name(ENV, "camp")

        assert raised.value.problem_type is problem_type


class TestRetake:
    """The environment a work item's fresh-start Resume runs in again (review
    B1, B3; V23)."""

    def test_its_claim_is_cleared_its_reset_still_to_make(
        self,
        pool: EnvironmentPool,
        fake_controller: ServedFakeController,
        session: Session,
    ) -> None:
        now = datetime.now(UTC)
        row = pool_environment(session, state="running", claimed=True)
        row.started_pod_at = now - timedelta(hours=1)
        row.stop_due_at = now + STOP_AFTER
        session.flush()

        assert pool.retake(session, ENV) is True

        assert claim_of(environment_row(session)) == NO_CLAIM
        assert fake_controller.calls == []

    @pytest.mark.parametrize("leaving", ["deleting", GONE])
    def test_one_leaving_is_let_go_as_it_is(
        self, pool: EnvironmentPool, session: Session, leaving: str
    ) -> None:
        pool_environment(session, state=leaving, claimed=True)

        assert pool.retake(session, ENV) is False

        row = environment_row(session)
        assert row is not None and row.server_started_at is not None


class TestReclaim:
    """An environment of Pilot's own whose start ended before its reset,
    handed to the shutdown timer (V19; refinement D1)."""

    def test_one_with_no_claim_is_claimed_with_no_pod(
        self, pool: EnvironmentPool, session: Session
    ) -> None:
        before = datetime.now(UTC)
        pool_environment(session, state="running")

        pool.reclaim(session, ENV)

        row = environment_row(session)
        assert row is not None and row.server_started_at is not None
        assert row.server_started_at >= before
        assert (row.started_pod_at, row.stop_due_at) == (None, None)

    def test_a_claim_it_has_stands(
        self, pool: EnvironmentPool, session: Session
    ) -> None:
        row = pool_environment(session, state="running", claimed=True)
        row.started_pod_at = datetime.now(UTC) - timedelta(hours=1)
        session.flush()
        claim = claim_of(row)

        pool.reclaim(session, ENV)

        assert claim_of(environment_row(session)) == claim

    def test_one_pilot_did_not_create_is_left_unclaimed(
        self, pool: EnvironmentPool, session: Session
    ) -> None:
        reported_environment(session, started=False)

        pool.reclaim(session, ENV)

        assert claim_of(environment_row(session)) == NO_CLAIM

    def test_the_timer_then_stops_it_once_nothing_waits_to_start_there(
        self,
        container: ServiceContainer,
        controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        supervise: Supervise,
        session: Session,
    ) -> None:
        service, pool = _services(container, supervise, stop_after=timedelta(0))
        pool_environment(session, state="running")
        fake_controller.add_environment(ENV, status="running")
        leased(session, strength=RESERVED)

        pool.reclaim(session, ENV)
        claims = claim_stop(container, service, supervise)
        claims.run(session)  # armed
        claims.run(session)

        assert fake_controller.environment(ENV).status == "stopped"
        assert claim_of(environment_row(session)) == NO_CLAIM


def _released_around(row: Environment | None, before: datetime) -> bool:
    assert row is not None and row.delete_due_at is not None
    return (
        before + DELETE_AFTER <= row.delete_due_at <= datetime.now(UTC) + DELETE_AFTER
    )


def _deletes(fake: FakeController, env_id: str = ENV) -> list[str]:
    return [call for call in fake.calls if call == f"DELETE /environments/{env_id}"]


class TestDeleteTimer:
    """The delete timer (§13.5; DB 242; F143.3; V03, V10)."""

    def test_it_is_a_timer_that_needs_the_controller(
        self, app: Flask, supervise: Supervise
    ) -> None:
        supervisor, coordinator = supervise(app.container, controller_configured=False)
        EnvironmentPool(
            container=app.container,
            supervisor=supervisor,
            environment_service=app.container.environment_service(),
            delete_after_seconds=60,
        )

        with listening("app.services.supervisor") as log:
            coordinator.fire_startup()

        assert log.matching(r"No controller configured.*") == [
            "No controller configured (CONTROLLER_URL unset): the jobs and timers "
            f"that need one do not start ({DELETE_TIMER})"
        ]

    def test_a_free_environment_loses_its_name_and_gets_its_deadline(
        self,
        pool: EnvironmentPool,
        fake_controller: ServedFakeController,
        session: Session,
        project: Project,
    ) -> None:
        # Its work item's turn ended: done, and no lease is there.
        fake_controller.add_environment(ENV, name="camp", status="running")
        row = pool_environment(session, state="running", claimed=True)
        row.name = "camp"
        agent_session(session, project, SessionState.IDLE)
        before = datetime.now(UTC)

        pool.run_delete_timer(session)

        assert fake_controller.environment(ENV).name is None
        assert fake_controller.calls == [f"POST /environments/{ENV}/rename"]
        row = environment_row(session)
        assert _released_around(row, before)
        assert row is not None and row.name == ENV
        # The shutdown timer's claim stands: the delete timer is beside it.
        assert row.server_started_at is not None

    def test_one_with_its_deadline_is_left_as_it_is(
        self,
        pool: EnvironmentPool,
        fake_controller: ServedFakeController,
        session: Session,
    ) -> None:
        due = datetime.now(UTC) + timedelta(days=1)
        pool_environment(session, delete_due=due)

        pool.run_delete_timer(session)

        row = environment_row(session)
        assert row is not None and row.delete_due_at == due
        assert fake_controller.calls == []

    @pytest.mark.parametrize(
        "state",
        [
            SessionState.RUNNING,
            SessionState.STARTING,
            SessionState.HELD,
            SessionState.STOPPED,
            SessionState.FAILED,
        ],
    )
    def test_one_a_session_holds_keeps_its_name_and_gets_no_deadline(
        self,
        pool: EnvironmentPool,
        fake_controller: ServedFakeController,
        session: Session,
        container: ServiceContainer,
        project: Project,
        state: SessionState,
    ) -> None:
        # A stopped or failed work item may resume there, with no expiry
        # (refinement D1).
        pool_environment(session)
        agent_session(session, project, SessionState.IDLE)
        run = agent_session(session, project, state)
        container.record_service().place_work(project, run, "Renaming the badge")
        send_leases(container)

        pool.run_delete_timer(session)

        row = environment_row(session)
        assert row is not None and row.delete_due_at is None
        assert fake_controller.calls == []

    @pytest.mark.parametrize("strength", LeaseStrength)
    @pytest.mark.parametrize("due", [False, True])
    def test_one_that_a_lease_is_on_is_neither_unnamed_nor_deleted(
        self,
        pool: EnvironmentPool,
        fake_controller: ServedFakeController,
        session: Session,
        strength: LeaseStrength,
        due: bool,
    ) -> None:
        pool_environment(session, delete_due=past_due() if due else None)
        leased(session, strength=strength)

        pool.run_delete_timer(session)

        row = environment_row(session)
        assert row is not None
        assert (row.last_state, row.delete_due_at) == ("stopped", None)
        assert fake_controller.calls == []

    @pytest.mark.parametrize("read", _READS)
    def test_one_where_a_registered_document_is_open_keeps_its_name_and_no_deadline(
        self,
        pool: EnvironmentPool,
        fake_controller: ServedFakeController,
        session: Session,
        container: ServiceContainer,
        project: Project,
        read: str,
    ) -> None:
        pool_environment(session)
        run = agent_session(session, project, SessionState.IDLE)
        container.record_service().place_work(project, run, "Renaming the badge")
        registered_document(session, container, project, run, read)
        send_leases(container)

        pool.run_delete_timer(session)

        row = environment_row(session)
        assert row is not None and row.delete_due_at is None
        assert fake_controller.calls == []

    def test_an_overdue_one_where_a_registered_document_is_open_is_never_deleted(
        self,
        pool: EnvironmentPool,
        fake_controller: ServedFakeController,
        session: Session,
        container: ServiceContainer,
        project: Project,
    ) -> None:
        fake_controller.add_environment(ENV, status="stopped")
        pool_environment(session, delete_due=past_due())
        run = agent_session(session, project, SessionState.IDLE)
        container.record_service().place_work(project, run, "Renaming the badge")
        registered_document(session, container, project, run, "published")
        send_leases(container)

        pool.run_delete_timer(session)

        assert _deletes(fake_controller) == []
        row = environment_row(session)
        assert row is not None and row.last_state == "stopped"

    def test_one_the_controller_no_longer_has_is_gone(
        self,
        pool: EnvironmentPool,
        fake_controller: ServedFakeController,
        session: Session,
    ) -> None:
        pool_environment(session)

        pool.run_delete_timer(session)

        row = environment_row(session)
        assert row is not None
        assert (row.last_state, row.delete_due_at) == (GONE, None)

    @pytest.mark.parametrize("state", ["stopped", "running", "error"])
    def test_an_overdue_free_environment_is_deleted_whatever_its_state_its_row_kept_gone(
        self,
        pool: EnvironmentPool,
        fake_controller: ServedFakeController,
        session: Session,
        project: Project,
        state: str,
    ) -> None:
        fake_controller.add_environment(ENV, status="running")
        if state != "running":
            fake_controller.set_status(ENV, state)
        row = pool_environment(
            session, state=state, claimed=True, delete_due=past_due()
        )
        row.stop_due_at = datetime.now(UTC) + STOP_AFTER
        run = agent_session(session, project, SessionState.IDLE)

        pool.run_delete_timer(session)

        assert _deletes(fake_controller) == [f"DELETE /environments/{ENV}"]
        assert fake_controller.calls == [f"DELETE /environments/{ENV}"]
        row = environment_row(session)
        assert row is not None
        assert (row.last_state, row.delete_due_at) == (GONE, None)
        assert claim_of(row) == NO_CLAIM
        # Its work item's env chip and links keep reading it (DB 242).
        assert session.get_one(AgentSession, run.id).environment_id == ENV

    def test_one_whose_chat_is_between_its_turns_is_deleted(
        self,
        container: ServiceContainer,
        pool: EnvironmentPool,
        fake_controller: ServedFakeController,
        session: Session,
    ) -> None:
        """F183.8: an open chat holds nothing against the delete timer; the
        chat stays bound to its environment gone (DB 670)."""
        fake_controller.add_environment(ENV, status="stopped")
        pool_environment(session, delete_due=past_due())
        run = chat_run(session, SessionState.IDLE)
        send_leases(container)

        pool.run_delete_timer(session)

        assert _deletes(fake_controller) == [f"DELETE /environments/{ENV}"]
        row = environment_row(session)
        assert row is not None and row.last_state == GONE
        chat = session.scalars(
            select(StandaloneChat)
            .join(StandaloneChatRun)
            .where(StandaloneChatRun.id == run.id)
        ).one()
        assert chat.environment_id == ENV

    def test_one_already_gone_at_the_controller_is_deleted(
        self,
        pool: EnvironmentPool,
        fake_controller: ServedFakeController,
        session: Session,
    ) -> None:
        pool_environment(session, delete_due=past_due())

        pool.run_delete_timer(session)

        assert _deletes(fake_controller) == [f"DELETE /environments/{ENV}"]
        row = environment_row(session)
        assert row is not None and row.last_state == GONE

    def test_it_leaves_one_not_yet_due(
        self,
        pool: EnvironmentPool,
        fake_controller: ServedFakeController,
        session: Session,
    ) -> None:
        fake_controller.add_environment(ENV)
        due = datetime.now(UTC) + timedelta(minutes=1)
        pool_environment(session, delete_due=due)

        pool.run_delete_timer(session)

        assert fake_controller.calls == []
        row = environment_row(session)
        assert row is not None and row.delete_due_at == due

    @pytest.mark.parametrize("state", ["deleting", GONE])
    def test_one_no_longer_free_loses_its_deadline_undeleted(
        self,
        pool: EnvironmentPool,
        fake_controller: ServedFakeController,
        session: Session,
        state: str,
    ) -> None:
        # Someone deleted it before its deadline.
        pool_environment(session, state=state, delete_due=past_due())

        pool.run_delete_timer(session)

        assert fake_controller.calls == []
        row = environment_row(session)
        assert row is not None
        assert (row.last_state, row.delete_due_at) == (state, None)

    def test_an_environment_pilot_did_not_create_is_never_renamed_or_deleted(
        self,
        pool: EnvironmentPool,
        fake_controller: ServedFakeController,
        session: Session,
        project: Project,
    ) -> None:
        # An operator's of the repository, the store, and one a work item placed
        # by id before slice 020 ran in, each with nothing holding it.
        for env_id, exempt in (
            ("env-operators", False),
            ("env-store", True),
            ("env-placed-by-id", False),
        ):
            fake_controller.add_environment(env_id, name=env_id.upper())
            reported_environment(session, env_id, started=False, exempt=exempt)
        agent_session(session, project, SessionState.IDLE, "env-placed-by-id")

        pool.run_delete_timer(session)

        assert fake_controller.calls == []
        for env_id in ("env-operators", "env-store", "env-placed-by-id"):
            assert fake_controller.environment(env_id).name == env_id.upper()
            row = environment_row(session, env_id)
            assert row is not None and row.delete_due_at is None

    def test_the_store_is_never_renamed_given_a_deadline_or_deleted(
        self,
        pool: EnvironmentPool,
        fake_controller: ServedFakeController,
        session: Session,
    ) -> None:
        """Pilot's own and with no lease yet, but not the pool's (F170.1,
        F143.3)."""
        fake_controller.add_environment(
            STORE_ENVIRONMENT_ID, name=STORE_NAME, status="running"
        )
        store_environment(session, name=STORE_NAME, exempt=False)

        pool.run_delete_timer(session)

        assert fake_controller.calls == []
        assert fake_controller.environment(STORE_ENVIRONMENT_ID).name == STORE_NAME
        row = environment_row(session, STORE_ENVIRONMENT_ID)
        assert row is not None
        assert (row.name, row.delete_due_at, row.last_state) == (
            STORE_NAME,
            None,
            "running",
        )

    def test_a_delete_the_controller_does_not_answer_keeps_the_deadline(
        self,
        pool: EnvironmentPool,
        fake_controller: ServedFakeController,
        session: Session,
    ) -> None:
        fake_controller.add_environment(ENV)
        due = past_due()
        pool_environment(session, delete_due=due)
        fake_controller.outage()

        with pytest.raises(ControllerUnreachable):
            pool.run_delete_timer(session)

        row = environment_row(session)
        assert row is not None and row.delete_due_at == due
        assert fake_controller.environment(ENV).status == "stopped"

    def test_two_ticks_at_once_delete_an_environment_once(
        self, committed_app: Flask, supervise: Supervise
    ) -> None:
        container = committed_app.container
        fake = _Hooked()
        try:
            client_of(container, fake)
            _, pool = _services(container, supervise)
            fake.add_environment(ENV)
            with scoped_session(container) as db:
                pool_environment(db, delete_due=past_due())

            def other_tick() -> None:
                # Another process's tick, while this one holds the row.
                in_thread(lambda: _delete_tick(container, pool)).result()

            fake.during["DELETE"] = other_tick
            _delete_tick(container, pool)
        finally:
            fake.close()

        assert _deletes(fake) == [f"DELETE /environments/{ENV}"]
        assert committed_column(container, "last_state") == GONE

    def test_a_take_while_the_tick_unnames_it_passes_it_over(
        self, committed_app: Flask, supervise: Supervise
    ) -> None:
        container = committed_app.container
        fake = _Hooked()
        try:
            client_of(container, fake)
            _, pool = _services(container, supervise)
            fake.add_environment(ENV, name="camp")
            with scoped_session(container) as db:
                pool_environment(db)
            taken: list[str | None] = []

            def take() -> None:
                def run() -> None:
                    with scoped_session(container) as db:
                        taken.append(_taken(pool, db))

                in_thread(run).result()

            fake.during["rename"] = take
            _delete_tick(container, pool)
        finally:
            fake.close()

        assert taken == [None]
        assert committed_column(container, "delete_due_at") is not None

    def test_a_take_committed_between_the_ticks_read_and_its_lock_keeps_its_name(
        self,
        committed_app: Flask,
        supervise: Supervise,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        # The tick read the environment free with no deadline; a start took it
        # before the tick locked its row.
        container = committed_app.container
        fake = ServedFakeController(keepalive_seconds=0.2)
        try:
            client_of(container, fake)
            _, pool = _services(container, supervise)
            fake.add_environment(ENV, name="camp")
            with scoped_session(container) as db:
                pool_environment(db).name = "camp"
            _before_the_next_lock(monkeypatch, lambda: _take_first(container, pool))
            _delete_tick(container, pool)
        finally:
            fake.close()

        assert _env_ids_with_a_lease(container) == [ENV]
        assert fake.calls == []
        assert fake.environment(ENV).name == "camp"
        assert committed_column(container, "name") == "camp"
        assert committed_column(container, "delete_due_at") is None


class _Hooked(ServedFakeController):
    """The fake, running `during[verb]` once while it answers a delete
    (`DELETE`) or a rename (`rename`)."""

    def __init__(self) -> None:
        super().__init__(keepalive_seconds=0.2)
        self.during: dict[str, Callable[[], None]] = {}

    def _delete_environment(self, request: Request, env_id: str) -> Response:
        self._run("DELETE")
        return super()._delete_environment(request, env_id)

    def _rename(self, request: Request, env_id: str) -> Response:
        self._run("rename")
        return super()._rename(request, env_id)

    def _run(self, verb: str) -> None:
        hook = self.during.pop(verb, None)
        if hook is not None:
            hook()


def _delete_tick(container: ServiceContainer, pool: EnvironmentPool) -> None:
    with scoped_session(container) as db:
        pool.run_delete_timer(db)
