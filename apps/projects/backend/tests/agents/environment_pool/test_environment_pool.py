"""The pool: environments of Pilot's own created, taken, named, freed and
deleted, and the delete timer (design 2 §13.5; F143.1, F143.3; DB 239, 240,
242; slice 020's refinement D1).

The rules that protect the most: an environment not the pool's is never taken,
renamed or deleted, nor one that a lease is on, as one is for whatever runs there
or may go on there, a stopped or failed work item among them (`TestTake`,
`TestDeleteTimer`)."""

import logging
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from flask import Flask
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.agents.calls import GONE, LeaseStrength
from app.agents.environment_pool import EnvironmentPool
from app.agents.models import Lease
from app.database import scoped_session
from app.models import Project, User
from app.models.reference import SessionState
from app.services.container import ServiceContainer
from app.services.controller_problems import (
    ControllerProblem,
    ControllerProblemType,
    ControllerUnreachable,
)
from app.services.environment_store import STORE_NAME, STORE_REPOSITORY
from app.services.fake_controller_records import CLIENT_NAME
from tests.agents.environment_pool.support import (
    _READS,
    _before_the_next_lock,
    _env_ids_with_a_lease,
    _services,
    _take_first,
    _taken,
    _taken_behind_a_list,
)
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
    environment_row,
    idle_pool_environment,
    pool_environment,
    registered_document,
    reported_environment,
    store_environment,
)
from tests.support.fake_controller import ControllerClient, ServedFakeController
from tests.support.leases import leased, waiting_lease
from tests.support.supervisor import Supervise


class TestCreate:
    """An environment of Pilot's own (§13.5; F143.1)."""

    def test_it_is_managed_by_pilots_client_named_the_slug(
        self,
        pool: EnvironmentPool,
        fake_controller: ServedFakeController,
    ) -> None:
        created = pool.create(REPO, "camp", uuid.uuid4())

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

        created = pool.create(REPO, "camp", uuid.uuid4())

        assert created.name == "camp-3"
        assert fake_controller.calls == ["POST /environments"] * 3

    def test_with_no_slug_it_is_unnamed(
        self,
        pool: EnvironmentPool,
        fake_controller: ServedFakeController,
    ) -> None:
        fake_controller.add_environment("operators-env", name="camp")

        created = pool.create(REPO, None, uuid.uuid4())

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
            pool.create(repo, "camp", uuid.uuid4())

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

        created = pool.create(REPO, "camp", uuid.uuid4())

        assert created.name == "camp"
        assert fake_controller.environment("env-b").status == "stopped"
        assert fake_controller.calls.count("POST /environments") == 2


class TestRecordCreated:
    def test_the_row_is_the_pools_its_claim_the_creates(
        self,
        pool: EnvironmentPool,
        fake_controller: ServedFakeController,
        session: Session,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        created = pool.create(REPO, "camp", uuid.uuid4())
        before = datetime.now(UTC)

        with caplog.at_level(logging.INFO, logger="app.agents.environment_pool"):
            pool.record_created(session, created, REPO)

        assert (
            f"Created environment {created.env_id} from {REPO}, pool" in caplog.messages
        )
        row = environment_row(session, created.env_id)
        assert row is not None
        assert (row.pooled, row.name, row.repo, row.exempt, row.last_state) == (
            True,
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
        created = pool.create(REPO, "camp", uuid.uuid4())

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
        created = pool.create(REPO, "camp", uuid.uuid4())
        pool.record_created(session, created, REPO)

        pool.stop_untaken(created.env_id, uuid.uuid4())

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
        created = pool.create(REPO, "camp", uuid.uuid4())
        pool.record_created(session, created, REPO)
        session.commit()
        fake_controller.outage()
        with pytest.raises(ControllerUnreachable):
            pool.stop_untaken(created.env_id, uuid.uuid4())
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
    ) -> None:
        created = pool.create(REPO, "camp", uuid.uuid4())
        pool.record_created(session, created, REPO)
        leased(session, created.env_id)

        pool.stop_untaken(created.env_id, uuid.uuid4())

        assert fake_controller.environment(created.env_id).status == "running"
        assert fake_controller.calls == ["POST /environments"]
        row = environment_row(session, created.env_id)
        assert row is not None and row.server_started_at is not None

    def test_one_that_another_lease_waits_for_is_left_up_for_its_take(
        self,
        container: ServiceContainer,
        pool: EnvironmentPool,
        fake_controller: ServedFakeController,
        supervise: Supervise,
        session: Session,
    ) -> None:
        created = pool.create(REPO, "camp", uuid.uuid4())
        pool.record_created(session, created, REPO)
        waits = waiting_lease(session)

        pool.stop_untaken(created.env_id, uuid.uuid4())

        assert fake_controller.calls == ["POST /environments"]
        row = environment_row(session, created.env_id)
        assert row is not None and row.server_started_at is not None
        # Its claim stands for the shutdown timer, which arms it.
        claim_stop(container, container.environment_service(), supervise).run(session)
        row = environment_row(session, created.env_id)
        assert row is not None and row.stop_due_at is not None
        # Once it runs, it is that one's.
        row.last_state = "running"
        session.flush()
        assert pool.take(session, REPO, waits.id) is row

    def test_one_that_its_own_lease_alone_waits_for_is_stopped(
        self,
        pool: EnvironmentPool,
        fake_controller: ServedFakeController,
        session: Session,
    ) -> None:
        """The start has moved on, and the list without its lease is still to come."""
        its_own = waiting_lease(session)
        created = pool.create(REPO, "camp", its_own.id)
        pool.record_created(session, created, REPO)

        pool.stop_untaken(created.env_id, its_own.id)

        assert fake_controller.environment(created.env_id).status == "stopped"
        assert claim_of(environment_row(session, created.env_id)) == NO_CLAIM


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

    @pytest.mark.parametrize("strength", LeaseStrength)
    def test_one_that_a_lease_is_on_is_never_taken(
        self, pool: EnvironmentPool, session: Session, strength: LeaseStrength
    ) -> None:
        pool_environment(session)
        lease = leased(session, strength=strength)

        assert _taken(pool, session) is None

        session.delete(lease)
        session.flush()
        assert _taken(pool, session) == ENV

    def test_the_take_is_the_callers_to_commit(
        self, pool: EnvironmentPool, session: Session
    ) -> None:
        due = datetime.now(UTC) + DELETE_AFTER
        pool_environment(session, delete_due=due)
        session.commit()

        _taken(pool, session)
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

    def test_one_that_runs_is_taken_before_one_freed_later_that_does_not(
        self, pool: EnvironmentPool, session: Session
    ) -> None:
        # Its start reuses its place on the node (F171.1).
        now = datetime.now(UTC)
        for env_id, state, days in (
            ("env-just-stopped", "stopped", 6),
            ("env-running", "running", 2),
            ("env-running-longer-free", "running", 1),
        ):
            pool_environment(
                session,
                env_id,
                state=state,
                claimed=state == "running",
                delete_due=now + timedelta(days=days),
            )

        assert _taken(pool, session) == "env-running"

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

        assert _taken_behind_a_list(pool, session) is None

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
        assert _taken_behind_a_list(pool, session) is None

        container.record_service().close_unanswered(project, person, datetime.now(UTC))

        assert _taken_behind_a_list(pool, session) == ENV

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

        assert _taken_behind_a_list(pool, session) == ENV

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

        assert _taken_behind_a_list(pool, session) == ENV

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

        assert _taken_behind_a_list(pool, session) is None

    @pytest.mark.parametrize(
        "state", [SessionState.IDLE, SessionState.STOPPED, SessionState.FAILED]
    )
    def test_one_whose_chat_is_between_its_turns_is_taken(
        self, pool: EnvironmentPool, session: Session, state: SessionState
    ) -> None:
        """F183.8: an open chat holds nothing against a work item's take."""
        pool_environment(session)
        chat_run(session, state)

        assert _taken_behind_a_list(pool, session) == ENV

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

        assert _taken_behind_a_list(pool, session) == (ENV if closed else None)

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
        container.record_service().place_work(project, run, "Renaming the badge")
        registered_document(session, container, project, run, read)

        assert _taken_behind_a_list(pool, session) is None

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
        container.record_service().place_work(project, run, "Renaming the badge")
        item = registered_document(session, container, project, run, "failed")
        container.record_service().reviewed(item, person)

        assert _taken_behind_a_list(pool, session) == ENV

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
        container.record_service().place_work(project, run, "Renaming the badge")
        registered_document(session, container, project, run, "awaiting")
        registered_document(session, container, project, run, "published")
        container.record_service().close_unanswered(project, person, datetime.now(UTC))

        assert _taken_behind_a_list(pool, session) == ENV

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
        container.record_service().place_work(project, run, "Renaming the badge")
        item = registered_document(session, container, project, run, "published")
        assert _taken_behind_a_list(pool, session) is None

        container.record_service().cancel(project, [item.id], person, "cancel the run")

        assert _taken_behind_a_list(pool, session) == ENV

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
        container.record_service().place_work(project, run, "Renaming the badge")
        registered_document(session, container, project, run, "awaiting")

        assert _taken_behind_a_list(pool, session) == ENV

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

        assert _taken_behind_a_list(pool, session) is None
        assert fake_controller.calls == []

    def test_the_store_is_never_taken(
        self,
        pool: EnvironmentPool,
        fake_controller: ServedFakeController,
        session: Session,
    ) -> None:
        """Pilot's own, of the store's repository and with no lease yet, but not the
        pool's (F170.1)."""
        store_environment(session, name=STORE_NAME, exempt=False, state="stopped")
        lease = waiting_lease(session, STORE_REPOSITORY)

        assert pool.take(session, STORE_REPOSITORY, lease.id) is None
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
                text(
                    "SELECT 1 FROM agents.environments WHERE id = 'env-held' FOR UPDATE"
                )
            )
            with scoped_session(container) as db:
                assert _taken(pool, db) == "env-next"
        finally:
            holder.close()

    def test_one_that_a_list_not_committed_yet_puts_a_lease_on_is_skipped(
        self, committed_app: Flask, supervise: Supervise
    ) -> None:
        """A lease names the environment, whose row it holds until its commit: nobody
        else sees the lease yet, and the environment would read free."""
        container = committed_app.container
        _, pool = _services(container, supervise)
        with scoped_session(container) as db:
            pool_environment(db)
            lease_id = waiting_lease(db).id
        listing = container.session_maker()()
        try:
            listing.get_one(Lease, lease_id).environment_id = ENV
            listing.flush()
            with scoped_session(container) as db:
                assert _taken(pool, db) is None
            listing.commit()
        finally:
            listing.close()

        with scoped_session(container) as db:
            assert _taken(pool, db) is None

    def test_two_starts_never_take_one(
        self, committed_app: Flask, supervise: Supervise
    ) -> None:
        container = committed_app.container
        _, pool = _services(container, supervise)
        with scoped_session(container) as db:
            pool_environment(db)
            first_lease = waiting_lease(db).id
        first = container.session_maker()()
        try:
            # The first start's take, its lease there, not yet committed.
            taken = pool.take(first, REPO, first_lease)
            assert taken is not None and taken.id == ENV
            with scoped_session(container) as db:
                assert _taken(pool, db) is None
            first.commit()
            with scoped_session(container) as db:
                assert _taken(pool, db) is None
        finally:
            first.close()

        assert _env_ids_with_a_lease(container) == [ENV]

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
        _before_the_next_lock(monkeypatch, lambda: _take_first(container, pool))

        with scoped_session(container) as db:
            assert _taken(pool, db) is None

        assert _env_ids_with_a_lease(container) == [ENV]
