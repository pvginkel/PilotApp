"""The pool: environments of Pilot's own created, taken, named, freed and
deleted, and the delete timer (design 2 §13.5; F143.1, F143.3; DB 239, 240,
242; slice 020's refinement D1).

The rules that protect the most: an environment not the pool's is never taken,
renamed or deleted, nor one a Session holds, a stopped or failed work item's
among them (`TestTake`, `TestDeleteTimer`)."""

import uuid
from collections.abc import Callable
from datetime import UTC, datetime, timedelta

import pytest
from flask import Flask
from sqlalchemy import select, text
from sqlalchemy.orm import Session
from werkzeug.wrappers import Request, Response

from app.database import scoped_session
from app.models import Environment, Project, StandaloneChat, StandaloneChatRun, User
from app.models import Session as AgentSession
from app.models.reference import EnvironmentUse, SessionState
from app.services import environment_pool
from app.services.container import ServiceContainer
from app.services.controller_client import ControllerClient
from app.services.controller_shapes import (
    ControllerProblem,
    ControllerProblemType,
    ControllerUnreachable,
)
from app.services.environment_pool import DELETE_TIMER, EnvironmentPool
from app.services.environment_service import GONE, EnvironmentService
from app.services.environment_store import STORE_NAME, STORE_REPOSITORY
from app.services.fake_controller import FakeController
from app.services.fake_controller_records import CLIENT_NAME
from tests.support.environments import (
    DELETE_AFTER,
    ENV,
    NO_CLAIM,
    REPO,
    STOP_AFTER,
    agent_session,
    chat_run,
    claim_of,
    claim_stop,
    committed_column,
    environment_row,
    idle_pool_environment,
    invented_project,
    past_due,
    pool_environment,
    registered_document,
    reported_environment,
    store_environment,
)
from tests.support.fake_controller import ServedFakeController, client_of
from tests.support.fake_sidecar import STORE_ENVIRONMENT_ID
from tests.support.locks import in_thread
from tests.support.supervisor import Supervise, listening


@pytest.fixture
def pool(
    container: ServiceContainer,
    controller_client: ControllerClient,
    supervise: Supervise,
) -> EnvironmentPool:
    return _services(container, supervise)[1]


def _services(
    container: ServiceContainer,
    supervise: Supervise,
    stop_after: timedelta = STOP_AFTER,
) -> tuple[EnvironmentService, EnvironmentPool]:
    """The core and the pool on a supervisor of their own."""
    supervisor = supervise(container)[0]
    environments = EnvironmentService(
        container=container,
        stop_after_seconds=stop_after.total_seconds(),
    )
    return environments, EnvironmentPool(
        container=container,
        supervisor=supervisor,
        environment_service=environments,
        delete_after_seconds=DELETE_AFTER.total_seconds(),
    )


class TestCreate:
    """An environment of Pilot's own (§13.5; F143.1)."""

    def test_it_is_managed_by_pilots_client_named_the_slug(
        self,
        pool: EnvironmentPool,
        fake_controller: ServedFakeController,
    ) -> None:
        created = pool.create(REPO, "camp")

        assert (created.status, created.name, created.repo, created.managed_by) == (
            "provisioning",
            "camp",
            REPO,
            CLIENT_NAME,
        )
        assert fake_controller.environment(created.env_id).managed_by == CLIENT_NAME
        assert fake_controller.calls == ["POST /environments"]

    def test_a_name_the_fleet_holds_takes_the_first_free_suffix(
        self,
        pool: EnvironmentPool,
        fake_controller: ServedFakeController,
    ) -> None:
        fake_controller.add_environment("operators-env", name="camp")
        fake_controller.add_environment("second-env", name="Camp-2")

        created = pool.create(REPO, "camp")

        assert created.name == "camp-3"
        assert fake_controller.calls == ["POST /environments"] * 3

    def test_with_no_slug_it_is_unnamed(
        self,
        pool: EnvironmentPool,
        fake_controller: ServedFakeController,
    ) -> None:
        fake_controller.add_environment("operators-env", name="camp")

        created = pool.create(REPO, None)

        assert created.name is None

    @pytest.mark.parametrize(
        ("refusal", "repo", "problem_type"),
        [
            (
                "not-whitelisted",
                REPO,
                ControllerProblemType.NAMESPACE_NOT_WHITELISTED,
            ),
            ("invalid", "no-owner", ControllerProblemType.VALIDATION_ERROR),
        ],
    )
    def test_a_refusal_is_the_controllers_problem_unretried(
        self,
        pool: EnvironmentPool,
        fake_controller: ServedFakeController,
        refusal: str,
        repo: str,
        problem_type: ControllerProblemType,
    ) -> None:
        if refusal == "not-whitelisted":
            fake_controller.not_whitelisted("example")

        with pytest.raises(ControllerProblem) as raised:
            pool.create(repo, "camp")

        assert raised.value.problem_type is problem_type
        assert fake_controller.calls == ["POST /environments"]

    def test_a_refusal_at_the_nodes_cap_is_made_again_once_room_is_made(
        self,
        pool: EnvironmentPool,
        fake_controller: ServedFakeController,
        session: Session,
    ) -> None:
        # Another repository's free environment makes room for the create
        # (P-429's second gap).
        idle_pool_environment(session, fake_controller, "env-b", repo="example/Other")
        fake_controller.capped()

        created = pool.create(REPO, "camp")

        assert created.name == "camp"
        assert fake_controller.environment("env-b").status == "stopped"
        assert fake_controller.calls.count("POST /environments") == 2


class TestRecordCreated:
    def test_the_row_is_the_pools_its_claim_the_creates(
        self,
        pool: EnvironmentPool,
        fake_controller: ServedFakeController,
        session: Session,
    ) -> None:
        created = pool.create(REPO, "camp")
        before = datetime.now(UTC)

        pool.record_created(session, created, REPO)

        row = environment_row(session, created.env_id)
        assert row is not None
        assert (row.use_code, row.name, row.repo, row.exempt, row.last_state) == (
            EnvironmentUse.POOL,
            "camp",
            REPO,
            False,
            "provisioning",
        )
        assert row.server_created_at is not None and row.server_created_at >= before
        assert row.server_started_at == row.server_created_at
        assert (row.started_pod_at, row.stop_due_at, row.delete_due_at) == (
            None,
            None,
            None,
        )

    def test_the_row_is_the_callers_to_commit(
        self,
        pool: EnvironmentPool,
        fake_controller: ServedFakeController,
        session: Session,
    ) -> None:
        created = pool.create(REPO, "camp")

        pool.record_created(session, created, REPO)
        session.rollback()

        assert environment_row(session, created.env_id) is None


class TestStopUntaken:
    def test_it_is_stopped_at_once_its_claim_ended(
        self,
        pool: EnvironmentPool,
        fake_controller: ServedFakeController,
        session: Session,
    ) -> None:
        created = pool.create(REPO, "camp")
        pool.record_created(session, created, REPO)

        pool.stop_untaken(created.env_id)

        assert fake_controller.environment(created.env_id).status == "stopped"
        row = environment_row(session, created.env_id)
        assert claim_of(row) == NO_CLAIM
        assert row is not None and row.server_created_at is not None

    def test_one_whose_stop_went_unanswered_the_timer_stops(
        self,
        container: ServiceContainer,
        controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        supervise: Supervise,
        session: Session,
    ) -> None:
        # Review r1, F1: its claim has no pod, and no start waits there.
        service, pool = _services(container, supervise, stop_after=timedelta(0))
        created = pool.create(REPO, "camp")
        pool.record_created(session, created, REPO)
        session.commit()
        fake_controller.outage()
        with pytest.raises(ControllerUnreachable):
            pool.stop_untaken(created.env_id)
        fake_controller.outage(on=False)

        claims = claim_stop(container, service, supervise)
        claims.run(session)  # armed
        claims.run(session)

        assert fake_controller.environment(created.env_id).status == "stopped"
        assert claim_of(environment_row(session, created.env_id)) == NO_CLAIM

    def test_one_another_start_took_first_is_left_to_it(
        self,
        pool: EnvironmentPool,
        fake_controller: ServedFakeController,
        session: Session,
        project: Project,
    ) -> None:
        created = pool.create(REPO, "camp")
        pool.record_created(session, created, REPO)
        agent_session(session, project, SessionState.STARTING, created.env_id)

        pool.stop_untaken(created.env_id)

        assert fake_controller.environment(created.env_id).status == "running"
        assert fake_controller.calls == ["POST /environments"]
        row = environment_row(session, created.env_id)
        assert row is not None and row.server_started_at is not None


_READS = ["awaiting", "published", "failed"]


def _taken(pool: EnvironmentPool, db: Session) -> str | None:
    taken = pool.take(db, REPO)
    return None if taken is None else taken.id


class TestTake:
    """A free environment of Pilot's own taken for a start (§13.5; DB 240;
    refinement D1; V18)."""

    def test_a_free_one_of_the_repository_is_taken_its_claim_and_deadline_cleared(
        self,
        pool: EnvironmentPool,
        fake_controller: ServedFakeController,
        session: Session,
    ) -> None:
        now = datetime.now(UTC)
        row = pool_environment(session, state="running", claimed=True, delete_due=now)
        row.started_pod_at = now - timedelta(hours=1)
        row.stop_due_at = now + STOP_AFTER
        session.flush()

        assert _taken(pool, session) == ENV

        row = environment_row(session)
        assert claim_of(row) == NO_CLAIM
        assert row is not None and row.delete_due_at is None
        assert fake_controller.calls == []

    def test_the_take_is_the_callers_to_commit(
        self, pool: EnvironmentPool, session: Session
    ) -> None:
        due = datetime.now(UTC) + DELETE_AFTER
        pool_environment(session, delete_due=due)
        session.commit()

        pool.take(session, REPO)
        session.rollback()

        row = environment_row(session)
        assert row is not None and row.delete_due_at == due

    def test_the_most_recently_freed_is_taken(
        self, pool: EnvironmentPool, session: Session
    ) -> None:
        now = datetime.now(UTC)
        pool_environment(session, "env-older", delete_due=now + timedelta(days=1))
        pool_environment(session, "env-recent", delete_due=now + timedelta(days=6))
        pool_environment(session, "env-oldest", delete_due=now)

        assert _taken(pool, session) == "env-recent"

    def test_one_freed_since_the_last_tick_is_the_most_recently_freed(
        self, pool: EnvironmentPool, session: Session
    ) -> None:
        pool_environment(
            session, "env-armed", delete_due=datetime.now(UTC) + DELETE_AFTER
        )
        pool_environment(session, "env-just-freed")

        assert _taken(pool, session) == "env-just-freed"

    @pytest.mark.parametrize(
        ("state", "claimed"),
        [("stopped", False), ("stopping", False), ("running", True)],
    )
    def test_one_stopped_stopping_or_running_under_pilots_claim_is_taken(
        self,
        pool: EnvironmentPool,
        session: Session,
        state: str,
        claimed: bool,
    ) -> None:
        pool_environment(session, state=state, claimed=claimed)

        assert _taken(pool, session) == ENV

    @pytest.mark.parametrize(
        ("state", "claimed"),
        [
            ("error", False),
            ("provisioning", True),
            ("starting", True),
            ("running", False),
            ("deleting", False),
            (GONE, False),
        ],
        ids=[
            "error",
            "provisioning",
            "starting",
            "running-outside-the-claim",
            "deleting",
            "gone",
        ],
    )
    def test_one_in_error_coming_up_running_outside_the_claim_or_leaving_is_passed_over(
        self,
        pool: EnvironmentPool,
        session: Session,
        state: str,
        claimed: bool,
    ) -> None:
        pool_environment(session, state=state, claimed=claimed)

        assert _taken(pool, session) is None

    @pytest.mark.parametrize("claimed", [False, True], ids=["unclaimed", "claimed"])
    def test_one_in_a_status_pilot_does_not_know_is_passed_over(
        self, pool: EnvironmentPool, session: Session, claimed: bool
    ) -> None:
        # The fleet stream keeps the controller's word for a status Pilot
        # does not know in the row (slice 046's V05).
        pool_environment(session, state="hibernating", claimed=claimed)

        assert _taken(pool, session) is None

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
    def test_one_a_session_holds_is_never_taken(
        self,
        pool: EnvironmentPool,
        session: Session,
        container: ServiceContainer,
        project: Project,
        state: SessionState,
    ) -> None:
        # A stopped or failed work item may resume there (refinement D1).
        pool_environment(session)
        run = agent_session(session, project, state)
        container.record_service().place_work(project, run, "Renaming the badge")

        assert _taken(pool, session) is None

    @pytest.mark.parametrize("state", [SessionState.STOPPED, SessionState.FAILED])
    def test_one_whose_stopped_or_failed_work_item_is_done_is_free(
        self,
        pool: EnvironmentPool,
        session: Session,
        container: ServiceContainer,
        project: Project,
        person: User,
        state: SessionState,
    ) -> None:
        """DB 347: a done work item takes no Resume, so its Session holds its
        environment no more, one Finish closed among them."""
        pool_environment(session)
        run = agent_session(session, project, state)
        container.record_service().place_work(project, run, "Renaming the badge")
        assert _taken(pool, session) is None

        container.record_service().close_unanswered(project, person, datetime.now(UTC))

        assert _taken(pool, session) == ENV

    def test_one_whose_stopped_work_item_was_closed_for_good_is_free(
        self,
        pool: EnvironmentPool,
        session: Session,
        container: ServiceContainer,
        project: Project,
        person: User,
    ) -> None:
        pool_environment(session)
        run = agent_session(session, project, SessionState.STOPPED)
        container.record_service().place_work(project, run, "Renaming the badge")

        container.record_service().close_work(
            project, run.id, person, "close Renaming the badge"
        )

        assert _taken(pool, session) == ENV

    @pytest.mark.parametrize("state", [SessionState.IDLE, SessionState.ENDED])
    def test_one_whose_sessions_are_done_is_free(
        self,
        pool: EnvironmentPool,
        session: Session,
        project: Project,
        state: SessionState,
    ) -> None:
        pool_environment(session)
        agent_session(session, project, state)

        assert _taken(pool, session) == ENV

    @pytest.mark.parametrize(
        "state", [SessionState.RUNNING, SessionState.STARTING, SessionState.HELD]
    )
    def test_one_where_a_chats_turn_is_in_flight_is_never_taken(
        self, pool: EnvironmentPool, session: Session, state: SessionState
    ) -> None:
        """F183.8: a turn in flight there is a Session under way, which the
        take skips for the turn's length."""
        pool_environment(session)
        chat_run(session, state)

        assert _taken(pool, session) is None

    @pytest.mark.parametrize(
        "state", [SessionState.IDLE, SessionState.STOPPED, SessionState.FAILED]
    )
    def test_one_whose_chat_is_between_its_turns_is_taken(
        self, pool: EnvironmentPool, session: Session, state: SessionState
    ) -> None:
        """F183.8: an open chat holds nothing against a work item's take."""
        pool_environment(session)
        chat_run(session, state)

        assert _taken(pool, session) == ENV

    @pytest.mark.parametrize("closed", [False, True], ids=["open", "closed"])
    def test_one_where_an_open_work_items_nudge_is_owed_is_never_taken(
        self,
        pool: EnvironmentPool,
        session: Session,
        container: ServiceContainer,
        project: Project,
        person: User,
        closed: bool,
    ) -> None:
        """DB 232: a run whose turn ended under a halt or a pause goes on
        there once nothing holds it; a Finish closes it, its nudge never
        going."""
        pool_environment(session)
        run = agent_session(session, project, SessionState.IDLE)
        run.nudge_owed_at = datetime.now(UTC)
        container.record_service().place_work(project, run, "Renaming the badge")
        if closed:
            container.record_service().close_unanswered(
                project, person, datetime.now(UTC)
            )

        assert _taken(pool, session) == (ENV if closed else None)

    @pytest.mark.parametrize("read", _READS)
    def test_one_where_a_document_a_run_registered_is_open_is_never_taken(
        self,
        pool: EnvironmentPool,
        session: Session,
        container: ServiceContainer,
        project: Project,
        read: str,
    ) -> None:
        # Its conversation goes on there once each is closed (DB 240, §13.5).
        pool_environment(session)
        run = agent_session(session, project, SessionState.IDLE)
        registered_document(session, container, project, run, read)

        assert _taken(pool, session) is None

    def test_one_whose_registered_documents_are_closed_is_free(
        self,
        pool: EnvironmentPool,
        session: Session,
        container: ServiceContainer,
        project: Project,
        person: User,
    ) -> None:
        pool_environment(session)
        run = agent_session(session, project, SessionState.IDLE)
        item = registered_document(session, container, project, run, "failed")
        container.record_service().reviewed(item, person)

        assert _taken(pool, session) == ENV

    def test_finishs_close_of_the_open_documents_frees_it(
        self,
        pool: EnvironmentPool,
        session: Session,
        container: ServiceContainer,
        project: Project,
        person: User,
    ) -> None:
        # Review 4: no document of the run open and no resume to come.
        pool_environment(session)
        run = agent_session(session, project, SessionState.IDLE)
        registered_document(session, container, project, run, "awaiting")
        registered_document(session, container, project, run, "published")
        container.record_service().close_unanswered(project, person, datetime.now(UTC))

        assert _taken(pool, session) == ENV

    def test_a_cancel_of_the_runs_documents_frees_it(
        self,
        pool: EnvironmentPool,
        session: Session,
        container: ServiceContainer,
        project: Project,
        person: User,
    ) -> None:
        # DB 299: a cancelled run continues nothing, as after Finish's close.
        pool_environment(session)
        run = agent_session(session, project, SessionState.IDLE)
        item = registered_document(session, container, project, run, "published")
        assert _taken(pool, session) is None

        container.record_service().cancel(project, [item.id], person, "cancel the run")

        assert _taken(pool, session) == ENV

    def test_a_document_registered_elsewhere_binds_it_not(
        self,
        pool: EnvironmentPool,
        session: Session,
        container: ServiceContainer,
        project: Project,
    ) -> None:
        pool_environment(session)
        pool_environment(session, "env-b", repo="example/Other")
        run = agent_session(session, project, SessionState.IDLE, "env-b")
        registered_document(session, container, project, run, "awaiting")

        assert _taken(pool, session) == ENV

    def test_another_repositorys_is_never_taken(
        self, pool: EnvironmentPool, session: Session
    ) -> None:
        pool_environment(session, repo="example/Other")

        assert _taken(pool, session) is None

    def test_an_environment_pilot_did_not_create_is_never_taken(
        self,
        pool: EnvironmentPool,
        fake_controller: ServedFakeController,
        session: Session,
        project: Project,
    ) -> None:
        # An operator's of the repository, the store, and one a work item placed
        # by id before slice 020 ran in, its turn ended: each holds the
        # repository the controller reports for it (DB 644).
        for env_id, exempt in (
            ("env-operators", False),
            ("env-store", True),
            ("env-placed-by-id", False),
        ):
            row = reported_environment(session, env_id, started=False, exempt=exempt)
            row.last_state = "stopped"
            row.repo = REPO
        agent_session(session, project, SessionState.IDLE, "env-placed-by-id")
        session.flush()

        assert _taken(pool, session) is None
        assert fake_controller.calls == []

    def test_the_store_is_never_taken(
        self,
        pool: EnvironmentPool,
        fake_controller: ServedFakeController,
        session: Session,
    ) -> None:
        """Pilot's own, of the store's repository and held by nothing, but
        the store (F170.1)."""
        store_environment(session, name=STORE_NAME, exempt=False, state="stopped")

        assert pool.take(session, STORE_REPOSITORY) is None
        assert fake_controller.calls == []

    def test_a_row_another_transaction_holds_is_skipped(
        self, committed_app: Flask, supervise: Supervise
    ) -> None:
        container = committed_app.container
        _, pool = _services(container, supervise)
        with scoped_session(container) as db:
            pool_environment(
                db, "env-held", delete_due=datetime.now(UTC) + DELETE_AFTER
            )
            pool_environment(db, "env-next", delete_due=datetime.now(UTC))
        holder = container.session_maker()()
        try:
            holder.execute(
                text("SELECT 1 FROM environments WHERE id = 'env-held' FOR UPDATE")
            )
            with scoped_session(container) as db:
                assert _taken(pool, db) == "env-next"
        finally:
            holder.close()

    def test_two_starts_never_take_one(
        self, committed_app: Flask, supervise: Supervise
    ) -> None:
        container = committed_app.container
        _, pool = _services(container, supervise)
        with scoped_session(container) as db:
            pool_environment(db)
            project_id = invented_project(db).id
        first = container.session_maker()()
        try:
            # The first start's take, its Session there, not yet committed.
            assert _taken(pool, first) == ENV
            run = agent_session(
                first, first.get_one(Project, project_id), SessionState.STARTING
            )
            with scoped_session(container) as db:
                assert _taken(pool, db) is None
            first.commit()
            with scoped_session(container) as db:
                assert _taken(pool, db) is None
                assert db.get_one(AgentSession, run.id).environment_id == ENV
        finally:
            first.close()

    def test_a_take_committed_between_the_read_and_the_lock_is_seen(
        self,
        committed_app: Flask,
        supervise: Supervise,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        # The later start read its candidates before the earlier's take
        # committed, and locks the row once it has: unlocked by then.
        container = committed_app.container
        _, pool = _services(container, supervise)
        with scoped_session(container) as db:
            pool_environment(db)
            project_id = invented_project(db).id
        earlier: list[uuid.UUID] = []
        _before_the_next_lock(
            monkeypatch,
            lambda: earlier.append(_take_and_start(container, pool, project_id)),
        )

        with scoped_session(container) as db:
            assert _taken(pool, db) is None

        assert len(earlier) == 1
        with scoped_session(container) as db:
            assert db.get_one(AgentSession, earlier[0]).environment_id == ENV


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

        assert pool.name(ENV, "camp") == "camp"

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

        assert pool.name(ENV, "camp") == "camp-2"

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

        assert pool.name(ENV, "camp") == "camp"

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

        assert pool.name(ENV, None) == ENV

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
        project: Project,
    ) -> None:
        service, pool = _services(container, supervise, stop_after=timedelta(0))
        pool_environment(session, state="running")
        fake_controller.add_environment(ENV, status="running")
        agent_session(session, project, SessionState.STOPPED)

        pool.reclaim(session, ENV)
        service.arm_shutdown_timer(session, ENV)
        claim_stop(container, service, supervise).run(session)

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
        # Its work item's turn ended: done.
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

        pool.run_delete_timer(session)

        row = environment_row(session)
        assert row is not None and row.delete_due_at is None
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
        registered_document(session, container, project, run, read)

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
        registered_document(session, container, project, run, "published")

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
        pool: EnvironmentPool,
        fake_controller: ServedFakeController,
        session: Session,
    ) -> None:
        """F183.8: an open chat holds nothing against the delete timer; the
        chat stays bound to its environment gone (DB 670)."""
        fake_controller.add_environment(ENV, status="stopped")
        pool_environment(session, delete_due=past_due())
        run = chat_run(session, SessionState.IDLE)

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
        """Pilot's own with nothing holding it, but the store (F170.1,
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
                project_id = invented_project(db).id
            earlier: list[uuid.UUID] = []
            _before_the_next_lock(
                monkeypatch,
                lambda: earlier.append(_take_and_start(container, pool, project_id)),
            )
            _delete_tick(container, pool)
        finally:
            fake.close()

        assert len(earlier) == 1
        assert fake.calls == []
        assert fake.environment(ENV).name == "camp"
        assert committed_column(container, "name") == "camp"
        assert committed_column(container, "delete_due_at") is None


def _before_the_next_lock(
    monkeypatch: pytest.MonkeyPatch, run: Callable[[], None]
) -> None:
    """Run `run` once just before the next Environment row lock that skips a
    locked row, after the caller read the row it is about to lock. `run` shares
    the caller's Session, `container.db_session` being context-local, and a
    `scoped_session` in it commits that Session on its exit: the lock and its
    re-read then run in a new transaction, which sees what `run` wrote."""
    try_lock = environment_pool.try_lock_environment
    pending = [run]

    def hooked(db: Session, env_id: str) -> Environment | None:
        if pending:
            pending.pop()()
        return try_lock(db, env_id)

    monkeypatch.setattr(environment_pool, "try_lock_environment", hooked)


def _take_and_start(
    container: ServiceContainer, pool: EnvironmentPool, project_id: uuid.UUID
) -> uuid.UUID:
    """A start's take of ENV, its Session `starting` there, committed."""
    with scoped_session(container) as db:
        assert _taken(pool, db) == ENV
        return agent_session(
            db, db.get_one(Project, project_id), SessionState.STARTING
        ).id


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
