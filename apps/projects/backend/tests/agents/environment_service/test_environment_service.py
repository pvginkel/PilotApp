"""Environments on demand, the core every use of Pilot's own shares: the
managed create, the start, the settle, the reset, the restart, and the
shutdown timer's deadline (design 2 §13.2, §13.3, §13.5; F88.1, F73.1; DB 233, 239). The pool's
rules are `environment_pool/`'s, the claim's stop
`test_environment_claim_stop.py`'s.

The rules that protect the most: an environment the claim's stop may not stop
is never armed (`test_it_never_arms_...`); an environment Pilot did not create
is never reset but the store at its update (`TestResetCallers`)."""

import ast
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from flask import Flask
from sqlalchemy import update
from sqlalchemy.orm import Session

from app.agents import environment_service
from app.agents.controller_environments import ControllerEnvironments
from app.agents.controller_shapes import EnvironmentStatus, RestartOutcome
from app.agents.environment_service import EnvironmentService, in_use_now
from app.agents.models import Environment
from app.core_exceptions import ExternalServiceException
from app.database import scoped_session
from app.models import Project
from app.models import Session as AgentSession
from app.models.reference import SessionState
from app.services.container import ServiceContainer
from app.services.controller_problems import ControllerProblem, ControllerProblemType
from tests.agents.environment_service.support import (
    OTHER,
    WAIT,
    _armed_around,
    _pod,
    _service,
    _unnamed,
)
from tests.support.environments import (
    ENV,
    NO_CLAIM,
    REPO,
    UnclaimedUse,
    UseFailed,
    agent_session,
    claim_of,
    committed_column,
    environment_row,
    idle_pool_environment,
    invented_project,
    names_the_store,
    pool_environment,
    reported_environment,
    store_environment,
)
from tests.support.fake_controller import (
    ControllerClient,
    ServedFakeController,
    SlowStop,
    client_of,
)
from tests.support.fake_sidecar import STORE_ENVIRONMENT_ID
from tests.support.locks import in_thread, lock_waits
from tests.support.supervisor import Supervise, wait_until


class TestTheCallersUse:
    """The core brings the environment up, makes room by its caller's rule and
    settles it; the claim and the failure's words are the use's, here one
    that takes no claim (`UnclaimedUse`)."""

    def test_a_start_answered_202_is_the_uses_to_record_the_core_claims_nothing(
        self,
        environments: EnvironmentService,
        fake_controller: ServedFakeController,
        session: Session,
    ) -> None:
        fake_controller.add_environment(ENV, status="stopped")
        use = UnclaimedUse()

        settled = environments.start(ENV, use)

        assert settled.status == "running"
        assert use.scheduled_ids == [ENV]
        assert use.settled_as == [(ENV, "running")]
        assert claim_of(environment_row(session)) == NO_CLAIM

    def test_a_start_answered_200_is_recorded_as_settled_alone(
        self,
        environments: EnvironmentService,
        fake_controller: ServedFakeController,
    ) -> None:
        fake_controller.add_environment(ENV, status="running")
        use = UnclaimedUse()

        environments.start(ENV, use)

        assert use.scheduled_ids == []
        assert use.settled_as == [(ENV, "running")]

    def test_a_reset_is_the_uses_to_record_the_core_claims_nothing(
        self,
        environments: EnvironmentService,
        fake_controller: ServedFakeController,
        session: Session,
    ) -> None:
        pool_environment(session)
        fake_controller.add_environment(ENV, status="stopped")
        use = UnclaimedUse()

        environments.reset(ENV, use)

        assert use.scheduled_ids == [ENV]
        assert use.settled_as == [(ENV, "running")]
        assert claim_of(environment_row(session)) == NO_CLAIM

    @pytest.mark.parametrize("settles", ["error", "stopped"])
    def test_a_bring_up_that_settles_other_than_running_fails_in_its_words(
        self,
        environments: EnvironmentService,
        fake_controller: ServedFakeController,
        settles: EnvironmentStatus,
    ) -> None:
        fake_controller.add_environment(ENV, status="stopped")
        fake_controller.settle_starts(ENV, settles)
        use = UnclaimedUse()

        with pytest.raises(UseFailed, match=f"^{ENV} came to {settles}$"):
            environments.start(ENV, use)

        assert use.settled_as == [(ENV, settles)]

    def test_a_start_the_cap_refuses_fails_in_its_words(
        self,
        environments: EnvironmentService,
        fake_controller: ServedFakeController,
    ) -> None:
        fake_controller.add_environment(ENV, status="stopped")
        fake_controller.capped(ENV)
        use = UnclaimedUse()

        with pytest.raises(UseFailed, match=f"^{ENV}'s start refused: ") as raised:
            environments.start(ENV, use)

        assert isinstance(raised.value.__cause__, ControllerProblem)
        assert use.scheduled_ids == []

    def test_a_reset_the_cap_refuses_fails_in_its_words(
        self,
        environments: EnvironmentService,
        fake_controller: ServedFakeController,
        session: Session,
    ) -> None:
        pool_environment(session)
        fake_controller.add_environment(ENV, status="stopped")
        fake_controller.capped(ENV)

        with pytest.raises(UseFailed, match=f"^{ENV}'s reset refused: ") as raised:
            environments.reset(ENV, UnclaimedUse())

        assert isinstance(raised.value.__cause__, ControllerProblem)

    def test_a_reset_whose_stop_comes_to_rest_otherwise_fails_in_its_words(
        self,
        container: ServiceContainer,
        controller_client: ControllerClient,
        supervise: Supervise,
        session: Session,
    ) -> None:
        fake = SlowStop(stop_settles_to="error")
        try:
            client_of(container, fake)
            service = _service(container)
            pool_environment(session, state="running")
            fake.add_environment(ENV, status="running")

            with pytest.raises(UseFailed, match=f"^{ENV}'s stop came to error$"):
                service.reset(ENV, UnclaimedUse())
        finally:
            fake.close()

    def test_a_create_makes_room_by_the_uses_rule(
        self,
        environments: EnvironmentService,
        fake_controller: ServedFakeController,
        session: Session,
    ) -> None:
        """The one idle environment of the pool, which the claim's use's room
        stops, is one this use keeps: nothing is stopped."""
        idle_pool_environment(session, fake_controller, OTHER)
        fake_controller.capped()
        use = UnclaimedUse(kept=[OTHER])

        with pytest.raises(ControllerProblem) as raised:
            environments.create(REPO, "camp", use)

        assert raised.value.problem_type is ControllerProblemType.ADMISSION_BLOCKED
        assert use.asked == [(OTHER, "running")]
        assert fake_controller.environment(OTHER).status == "running"

    def test_a_start_makes_room_by_the_uses_rule(
        self,
        environments: EnvironmentService,
        fake_controller: ServedFakeController,
        session: Session,
    ) -> None:
        """As a create makes it."""
        idle_pool_environment(session, fake_controller, OTHER)
        fake_controller.add_environment(ENV, status="stopped")
        fake_controller.capped()
        use = UnclaimedUse(kept=[OTHER])

        with pytest.raises(UseFailed, match=f"^{ENV}'s start refused: "):
            environments.start(ENV, use)

        assert use.asked == [(OTHER, "running")]
        assert fake_controller.environment(OTHER).status == "running"


class TestRestart:
    """A running environment restarted onto a new pod, its images read afresh,
    for the store's refresh (F172.2; design 6's risk "A restart answered
    `running` before it happened")."""

    def test_one_of_pilots_own_is_restarted_with_wait_its_claim_taking_the_new_pod(
        self,
        environments: EnvironmentService,
        fake_controller: ServedFakeController,
        session: Session,
    ) -> None:
        pool_environment(session, state="running", claimed=True)
        fake_controller.add_environment(ENV, status="running")
        old = _pod(fake_controller)
        row = environment_row(session)
        assert row is not None
        row.started_pod_at = old
        session.flush()
        started = row.server_started_at

        settled = environments.restart(ENV)

        assert settled.status == "running"
        pod = _pod(fake_controller)
        assert pod > old
        assert settled.pod is not None and settled.pod.started_at == pod
        assert fake_controller.calls == [f"POST /environments/{ENV}/restart{WAIT}"]
        assert fake_controller.environment(ENV).resets == 0
        assert claim_of(environment_row(session))[:2] == (started, pod)

    def test_a_claim_on_the_old_pod_of_one_not_pilots_own_ends(
        self,
        environments: EnvironmentService,
        fake_controller: ServedFakeController,
        session: Session,
    ) -> None:
        fake_controller.add_environment(ENV, status="running")
        _unnamed(
            session,
            server_started_at=datetime.now(UTC),
            started_pod_at=_pod(fake_controller),
        )

        environments.restart(ENV)

        assert claim_of(environment_row(session)) == NO_CLAIM

    def test_one_with_no_claim_takes_none(
        self,
        environments: EnvironmentService,
        fake_controller: ServedFakeController,
        session: Session,
    ) -> None:
        fake_controller.add_environment(ENV, status="running")
        _unnamed(session)

        environments.restart(ENV)

        assert claim_of(environment_row(session)) == NO_CLAIM

    def test_a_new_pod_that_settles_other_than_running_fails_it(
        self,
        environments: EnvironmentService,
        fake_controller: ServedFakeController,
        session: Session,
    ) -> None:
        fake_controller.add_environment(ENV, status="running")
        fake_controller.settle_starts(ENV, "error")
        _unnamed(session)

        with pytest.raises(
            ExternalServiceException,
            match=f"restart environment {ENV} because .*: its new pod settled error",
        ):
            environments.restart(ENV)

    def test_one_not_running_is_refused(
        self,
        environments: EnvironmentService,
        fake_controller: ServedFakeController,
        session: Session,
    ) -> None:
        fake_controller.add_environment(ENV, status="stopped")
        _unnamed(session)

        with pytest.raises(ControllerProblem) as refused:
            environments.restart(ENV)

        assert refused.value.problem_type is ControllerProblemType.CONFLICT

    def test_a_wait_run_out_fails_it_with_the_claim_unchecked(
        self,
        environments: EnvironmentService,
        fake_controller: ServedFakeController,
        session: Session,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """The answer may be the old pod's, still `running`: never settled on."""
        fake_controller.add_environment(ENV, status="running")
        old = _pod(fake_controller)
        _unnamed(session, server_started_at=datetime.now(UTC), started_pod_at=old)
        snapshot = ControllerEnvironments.get_environment
        monkeypatch.setattr(
            ControllerEnvironments,
            "restart_environment",
            lambda client, env_id, wait, wait_ms=0: RestartOutcome(
                snapshot(client, env_id), answered=False
            ),
        )

        with pytest.raises(
            ExternalServiceException, match="the wait for its new pod ran out"
        ):
            environments.restart(ENV)

        assert claim_of(environment_row(session))[1] == old


class TestArmShutdownTimer:
    def test_it_arms_an_environment_pilot_started_with_nothing_running_there(
        self, environments: EnvironmentService, session: Session, project: Project
    ) -> None:
        reported_environment(session)
        agent_session(session, project, SessionState.IDLE)
        agent_session(session, project, SessionState.ENDED)
        before = datetime.now(UTC)

        environments.arm_shutdown_timer(session, ENV)

        assert _armed_around(environment_row(session), before)

    def test_it_arms_one_kubecoder_exempts_that_pilot_started(
        self, environments: EnvironmentService, session: Session
    ) -> None:
        # P-547; F88.1: Pilot stops what it started, whatever the flag.
        reported_environment(session, exempt=True)
        before = datetime.now(UTC)

        environments.arm_shutdown_timer(session, ENV)

        assert _armed_around(environment_row(session), before)

    def test_a_turns_end_renews_the_deadline(
        self, environments: EnvironmentService, session: Session
    ) -> None:
        reported_environment(session, due=datetime.now(UTC) + timedelta(minutes=1))
        before = datetime.now(UTC)

        environments.arm_shutdown_timer(session, ENV)

        assert _armed_around(environment_row(session), before)

    @pytest.mark.parametrize(
        ("started", "state"),
        [
            (False, None),
            (True, SessionState.RUNNING),
            (True, SessionState.STARTING),
        ],
        ids=["not-pilots", "a-session-running", "a-session-starting"],
    )
    def test_it_never_arms_what_is_not_the_servers_to_stop(
        self,
        environments: EnvironmentService,
        session: Session,
        project: Project,
        started: bool,
        state: SessionState | None,
    ) -> None:
        reported_environment(session, started=started)
        if state is not None:
            agent_session(session, project, state)

        environments.arm_shutdown_timer(session, ENV)

        row = environment_row(session)
        assert row is not None and row.stop_due_at is None

    def test_it_never_arms_the_store_whatever_its_claim_or_exempt(
        self, environments: EnvironmentService, session: Session
    ) -> None:
        # The store a create records holds a claim from its 202 and reads not
        # exempt until a fleet report reaches it.
        store_environment(session, exempt=False)
        store = session.get_one(Environment, STORE_ENVIRONMENT_ID)
        store.server_started_at = datetime.now(UTC)
        session.flush()

        environments.arm_shutdown_timer(session, store.id)

        row = environment_row(session, store.id)
        assert row is not None and row.stop_due_at is None

    @pytest.mark.parametrize("recorded", [False, True])
    def test_it_never_arms_the_settings_store(
        self,
        container: ServiceContainer,
        environments: EnvironmentService,
        session: Session,
        recorded: bool,
    ) -> None:
        # The store while the record names none, or the one a create replaced
        # once it names another (DB 647).
        names_the_store(container, ENV)
        if recorded:
            store_environment(session)
        reported_environment(session)

        environments.arm_shutdown_timer(session, ENV)

        row = environment_row(session)
        assert row is not None and row.stop_due_at is None

    def test_two_sessions_ending_at_once_leave_it_armed(
        self, committed_app: Flask
    ) -> None:
        container = committed_app.container
        service = _service(container)
        with scoped_session(container) as db:
            reported_environment(db)
            project = invented_project(db)
            first_id = agent_session(db, project, SessionState.RUNNING).id
            second_id = agent_session(db, project, SessionState.RUNNING).id
        maker = container.session_maker()
        first, second = maker(), maker()
        try:
            # Each Session's turn ends in a transaction of its own, which arms
            # the timer before it commits.
            _end_turn(first, first_id)
            service.arm_shutdown_timer(first, ENV)
            _end_turn(second, second_id)
            arming = in_thread(lambda: _arm_and_commit(service, second))
            wait_until(lambda: lock_waits(container) == 1, "waiting on the row")

            # The first saw the second Session still running.
            assert committed_column(container, "stop_due_at") is None
            first.commit()
            arming.result()
        finally:
            first.close()
            second.close()

        assert committed_column(container, "stop_due_at") is not None


class TestArmUnarmed:
    """The arm at the end of a start that waited in the environment (F171.1)."""

    def test_one_with_no_deadline_is_armed(
        self, environments: EnvironmentService, session: Session
    ) -> None:
        reported_environment(session)
        before = datetime.now(UTC)

        environments.arm_unarmed(session, ENV)

        assert _armed_around(environment_row(session), before)

    def test_a_deadline_it_has_stands(
        self, environments: EnvironmentService, session: Session
    ) -> None:
        due = datetime.now(UTC) - timedelta(minutes=1)
        reported_environment(session, due=due)

        environments.arm_unarmed(session, ENV)

        row = environment_row(session)
        assert row is not None and row.stop_due_at == due

    def test_one_where_a_session_runs_is_left_unarmed(
        self, environments: EnvironmentService, session: Session, project: Project
    ) -> None:
        reported_environment(session)
        agent_session(session, project, SessionState.RUNNING)

        environments.arm_unarmed(session, ENV)

        row = environment_row(session)
        assert row is not None and row.stop_due_at is None


class TestInUseNow:
    """A read of an environment someone is in answers its own instant
    (F171.4)."""

    @pytest.mark.parametrize(
        ("behind", "in_use"),
        [
            (timedelta(0), True),
            (timedelta(seconds=59), True),
            (timedelta(seconds=61), False),
            (timedelta(hours=2), False),
        ],
        ids=["the-reads-instant", "within-the-margin", "past-it", "long-past"],
    )
    def test_a_last_use_reads_now_within_the_margin(
        self,
        controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        behind: timedelta,
        in_use: bool,
    ) -> None:
        read_at = datetime.now(UTC)
        fake_controller.add_environment(ENV, status="running")
        fake_controller.last_use(ENV, at=read_at - behind)

        environment = controller_client.environments.get_environment(ENV)

        assert in_use_now(environment, read_at) is in_use

    def test_an_environment_in_use_reads_now(
        self,
        controller_client: ControllerClient,
        fake_controller: ServedFakeController,
    ) -> None:
        fake_controller.add_environment(ENV, status="running")
        fake_controller.last_use(
            ENV, at=datetime.now(UTC) - timedelta(days=1), in_use=True
        )
        read_at = datetime.now(UTC)

        environment = controller_client.environments.get_environment(ENV)

        assert in_use_now(environment, read_at)

    def test_one_never_used_is_not_in_use(
        self,
        controller_client: ControllerClient,
        fake_controller: ServedFakeController,
    ) -> None:
        fake_controller.add_environment(ENV, status="running")

        environment = controller_client.environments.get_environment(ENV)

        assert environment.last_env_activity is None
        assert not in_use_now(environment, datetime.now(UTC))


class TestClearShutdownTimer:
    def test_a_session_starting_there_clears_the_deadline(
        self, environments: EnvironmentService, session: Session
    ) -> None:
        reported_environment(session, due=datetime.now(UTC) + timedelta(minutes=1))

        environments.clear_shutdown_timer(session, ENV)

        row = environment_row(session)
        assert row is not None
        assert row.stop_due_at is None
        assert row.server_started_at is not None


def _end_turn(db: Session, session_id: uuid.UUID) -> None:
    db.execute(
        update(AgentSession)
        .where(AgentSession.id == session_id)
        .values(state_code=SessionState.IDLE)
    )


def _arm_and_commit(service: EnvironmentService, db: Session) -> None:
    service.arm_shutdown_timer(db, ENV)
    db.commit()


def _callers(method: str, *, referenced: bool = False) -> set[tuple[str, str]]:
    """Each module of the app and function in it that calls a method named
    `method`, a provider's `db_session.reset()` left out; or, `referenced`,
    that names it at all, a call or a method handed on as a value."""
    root = Path(environment_service.__file__).parents[1]
    found = set()
    for path in sorted(root.rglob("*.py")):
        for function in ast.walk(ast.parse(path.read_text())):
            if not isinstance(function, ast.FunctionDef):
                continue
            for node in ast.walk(function):
                if referenced:
                    named = node if isinstance(node, ast.Attribute) else None
                elif isinstance(node, ast.Call) and isinstance(
                    node.func, ast.Attribute
                ):
                    named = node.func
                else:
                    named = None
                if (
                    named is not None
                    and named.attr == method
                    and not (
                        isinstance(named.value, ast.Attribute)
                        and named.value.attr == "db_session"
                    )
                ):
                    found.add((path.relative_to(root).as_posix(), function.name))
    return found


class TestResetCallers:
    """Of Pilot's own work, nothing but the store's update resets an
    environment Pilot did not create (design 5's Risks, D6; F144.3; DB 239);
    a person's press of the popup's Reset resets any (F143.1 as changed)."""

    def test_the_controllers_reset_is_named_by_the_services_and_the_acts_reset_alone(
        self,
    ) -> None:
        """Any reference counts, not only a call: the acts hand the client's
        reset on as a value (F143.1 as changed, F177.7). The popup's is Agents'
        call of the same name, a person's act."""
        assert _callers("reset_environment", referenced=True) == {
            ("agents/environment_acts.py", "reset"),
            ("agents/environment_service.py", "reset"),
            ("services/environment_popup.py", "reset"),
        }

    def test_the_services_reset_is_a_start_in_pilots_own_and_the_stores_update(
        self,
    ) -> None:
        """A start resets an environment it took, Pilot's own (`_take`), or
        one it was placed in whose reset is still to make, which the start
        fails unless it is Pilot's own (NOT_PILOTS); the store's update
        resets the store, by its setting's id; a person's press of the
        popup's Reset passes through the popup's and the acts' own `reset`, on
        any environment (F143.1 as changed, F177.7)."""
        assert _callers("reset") == {
            ("agents/calls.py", "reset_environment"),
            ("api/environments.py", "reset_environment"),
            ("services/session_start_loop.py", "_bring_up"),
            ("services/store_updater.py", "_reset"),
        }
