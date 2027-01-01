"""The claim's stop, the upkeep sweep's rule for an environment under Pilot's
claim (design 2 §13.3; design 6 decision 5; F88.1, F171.4; DB 233).

The rules that protect the most: an environment Pilot did not start is never
stopped, nor one running a pod other than the one Pilot's start brought up, nor
one that a lease keeps running, as the store's does
(`test_..._is_never_stopped`), nor one someone is in now
(`test_one_someone_is_in_now_is_left_for_a_later_round`)."""

import json
from collections.abc import Callable
from datetime import UTC, datetime, timedelta

import pytest
from flask import Flask
from sqlalchemy.orm import Session
from werkzeug.wrappers import Request, Response

from app.agents.calls import LeaseStrength
from app.agents.environment_claim_stop import CLAIM_RULE, ClaimStop
from app.agents.environment_service import (
    ClaimedStart,
    EnvironmentService,
    EnvironmentStartFailed,
)
from app.agents.environment_upkeep import UPKEEP_RULE_RUNS_TOTAL, EnvironmentUpkeep
from app.agents.models import Environment
from app.core_exceptions import ExternalServiceException
from app.database import scoped_session
from app.models import Project
from app.models.reference import SessionState
from app.services.container import ServiceContainer
from app.services.controller_problems import ControllerProblem, ControllerProblemType
from app.services.fake_controller import FakeController
from tests.support.environments import (
    ENV,
    NO_CLAIM,
    STOP_AFTER,
    agent_session,
    chat_run,
    claim_of,
    claim_stop,
    committed_column,
    environment_row,
    names_the_store,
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
from tests.support.leases import (
    KEPT_IDLE,
    KEPT_RUNNING,
    RESERVED,
    leased,
    send_leases,
)
from tests.support.locks import Outcome, in_thread
from tests.support.supervisor import Supervise, listening, metric_value, wait_until


@pytest.fixture
def environments(
    container: ServiceContainer, controller_client: ControllerClient
) -> EnvironmentService:
    return _service(container)


@pytest.fixture
def claims(
    container: ServiceContainer,
    environments: EnvironmentService,
    supervise: Supervise,
) -> ClaimStop:
    return claim_stop(container, environments, supervise)


def _service(
    container: ServiceContainer, stop_after: timedelta = STOP_AFTER
) -> EnvironmentService:
    return EnvironmentService(
        container=container, stop_after_seconds=stop_after.total_seconds()
    )


def _armed_around(row: Environment | None, before: datetime) -> bool:
    assert row is not None and row.stop_due_at is not None
    return before + STOP_AFTER <= row.stop_due_at <= datetime.now(UTC) + STOP_AFTER


def _stops(fake: FakeController, env_id: str = ENV) -> list[str]:
    return [call for call in fake.calls if call == f"POST /environments/{env_id}/stop"]


def _rule_runs(rule: str, outcome: str) -> float:
    return metric_value(UPKEEP_RULE_RUNS_TOTAL, rule=rule, outcome=outcome)


def _pod(fake: FakeController, env_id: str = ENV) -> datetime:
    """The `startedAt` of the environment's pod at the fake."""
    started_at = fake.environment(env_id).pod_started_at
    assert started_at is not None
    return started_at


class TestClaimStop:
    def test_it_stops_an_overdue_environment_pilot_started(
        self,
        claims: ClaimStop,
        fake_controller: ServedFakeController,
        session: Session,
    ) -> None:
        fake_controller.add_environment(ENV, status="running")
        reported_environment(session, pod=_pod(fake_controller), due=past_due())

        claims.run(session)

        assert fake_controller.environment(ENV).status == "stopped"
        assert fake_controller.calls == [
            f"GET /environments/{ENV}",
            f"POST /environments/{ENV}/stop",
        ]
        assert claim_of(environment_row(session)) == NO_CLAIM

    def test_one_bound_by_an_open_registered_document_is_stopped(
        self,
        claims: ClaimStop,
        fake_controller: ServedFakeController,
        session: Session,
        container: ServiceContainer,
        project: Project,
    ) -> None:
        # F65.1: it waits stopped for its documents' answers.
        fake_controller.add_environment(ENV, status="running")
        reported_environment(session, pod=_pod(fake_controller), due=past_due())
        run = agent_session(session, project, SessionState.IDLE)
        container.record_service().place_work(project, run, "Renaming the badge")
        registered_document(session, container, project, run, "published")
        send_leases(container)

        claims.run(session)

        assert fake_controller.environment(ENV).status == "stopped"

    @pytest.mark.parametrize("pilots_200", [False, True])
    def test_a_bring_up_someone_stopped_and_started_again_is_never_stopped(
        self,
        container: ServiceContainer,
        controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        supervise: Supervise,
        session: Session,
        pilots_200: bool,
    ) -> None:
        # 007's close-out D2, as the reviewer witnessed it: Pilot's 202,
        # someone's stop and start, then Pilot's 200 or none, the tick. No time
        # to stand idle, so the tick is due at once.
        service = _service(container, stop_after=timedelta(0))
        fake_controller.add_environment(ENV, status="stopped")
        service.start(ENV, ClaimedStart(service))
        fake_controller.set_status(ENV, "stopped")
        fake_controller.set_status(ENV, "running")
        if pilots_200:
            service.start(ENV, ClaimedStart(service))

        claims = claim_stop(container, service, supervise)
        claims.run(session)
        claims.run(session)

        assert _stops(fake_controller) == []
        assert fake_controller.environment(ENV).status == "running"
        assert claim_of(environment_row(session)) == NO_CLAIM

    def test_pilots_own_bring_up_left_idle_is_stopped(
        self,
        container: ServiceContainer,
        controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        supervise: Supervise,
        session: Session,
    ) -> None:
        service = _service(container, stop_after=timedelta(0))
        fake_controller.add_environment(ENV, status="stopped")
        service.start(ENV, ClaimedStart(service))
        service.start(ENV, ClaimedStart(service))  # answered 200: Pilot's own pod runs

        claim_stop(container, service, supervise).run(session)

        assert fake_controller.environment(ENV).status == "stopped"
        assert claim_of(environment_row(session)) == NO_CLAIM

    @pytest.mark.parametrize("settle", ["cut", "run-out"])
    def test_a_start_cut_before_its_settle_keeps_its_claim(
        self,
        container: ServiceContainer,
        controller_client: ControllerClient,
        supervise: Supervise,
        session: Session,
        settle: str,
    ) -> None:
        # Review O1: Pilot's 202, the settle cut or run out before a pod, the
        # resumed start's 200, and the environment stopped once idle past the
        # timer.
        fake = _SettleCut() if settle == "cut" else _SettleRunOut()
        try:
            client_of(container, fake)
            service = _service(container, stop_after=timedelta(0))
            fake.add_environment(ENV, status="stopped")
            with pytest.raises(ExternalServiceException):
                service.start(ENV, ClaimedStart(service))
            row = environment_row(session)
            assert row is not None and row.server_started_at is not None
            assert row.started_pod_at is None

            service.start(
                ENV, ClaimedStart(service)
            )  # answered 200: the cut start's bring-up runs
            assert claim_of(environment_row(session))[1] == _pod(fake)
            claim_stop(container, service, supervise).run(session)
        finally:
            fake.close()

        assert fake.environment(ENV).status == "stopped"
        assert claim_of(environment_row(session)) == NO_CLAIM

    def test_a_bring_up_that_settled_stopped_claims_no_later_pod(
        self,
        container: ServiceContainer,
        controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        supervise: Supervise,
        session: Session,
    ) -> None:
        # Review r1, F1: Pilot's 202 settled stopped, someone's start, Pilot's
        # 200, the tick.
        service = _service(container, stop_after=timedelta(0))
        fake_controller.add_environment(ENV, status="stopped")
        fake_controller.settle_starts(ENV, "stopped")
        with pytest.raises(EnvironmentStartFailed):
            service.start(ENV, ClaimedStart(service))
        fake_controller.settle_starts(ENV, None)
        fake_controller.set_status(ENV, "running")

        service.start(ENV, ClaimedStart(service))
        claim_stop(container, service, supervise).run(session)

        assert _stops(fake_controller) == []
        assert fake_controller.environment(ENV).status == "running"
        assert claim_of(environment_row(session)) == NO_CLAIM

    @pytest.mark.parametrize(
        "elsewhere", ["stopped", "stopped-and-started", "recreated"]
    )
    def test_a_pod_not_the_claims_is_not_stopped(
        self,
        claims: ClaimStop,
        fake_controller: ServedFakeController,
        session: Session,
        elsewhere: str,
    ) -> None:
        fake_controller.add_environment(ENV, status="running")
        reported_environment(session, pod=_pod(fake_controller), due=past_due())
        if elsewhere == "stopped":
            fake_controller.set_status(ENV, "stopped")
        elif elsewhere == "stopped-and-started":
            fake_controller.set_status(ENV, "stopped")
            fake_controller.set_status(ENV, "running")
        else:
            fake_controller.recreate_pod(ENV)
            fake_controller.set_status(ENV, "running")

        claims.run(session)

        assert fake_controller.calls == [f"GET /environments/{ENV}"]
        assert claim_of(environment_row(session)) == NO_CLAIM

    @pytest.mark.parametrize(
        "elsewhere", ["stopped", "stopped-and-started", "recreated"]
    )
    def test_pilots_own_is_stopped_whatever_pod_runs_there(
        self,
        claims: ClaimStop,
        fake_controller: ServedFakeController,
        session: Session,
        elsewhere: str,
    ) -> None:
        # Close-out B1: the pod replaced under a run that has since ended, every
        # pod of Pilot's own being Pilot's (§13.5).
        fake_controller.add_environment(ENV, status="running")
        row = pool_environment(session, state="running", claimed=True)
        row.started_pod_at = _pod(fake_controller)
        row.stop_due_at = past_due()
        leased(session, strength=RESERVED)
        if elsewhere == "recreated":
            fake_controller.recreate_pod(ENV)
            fake_controller.set_status(ENV, "running")
        else:
            fake_controller.set_status(ENV, "stopped")
            if elsewhere == "stopped-and-started":
                fake_controller.set_status(ENV, "running")

        claims.run(session)

        assert fake_controller.calls == [
            f"GET /environments/{ENV}",
            f"POST /environments/{ENV}/stop",
        ]
        assert fake_controller.environment(ENV).status == "stopped"
        assert claim_of(environment_row(session)) == NO_CLAIM

    def test_a_container_restart_leaves_the_pod_the_claims(
        self,
        claims: ClaimStop,
        fake_controller: ServedFakeController,
        session: Session,
    ) -> None:
        fake_controller.add_environment(ENV, status="running")
        reported_environment(session, pod=_pod(fake_controller), due=past_due())
        fake_controller.restart(ENV)
        fake_controller.set_status(ENV, "running")

        claims.run(session)

        assert fake_controller.environment(ENV).status == "stopped"
        assert claim_of(environment_row(session)) == NO_CLAIM

    def test_a_pod_whose_start_is_unknown_is_not_stopped(
        self, container: ServiceContainer, supervise: Supervise, session: Session
    ) -> None:
        fake = _UnknownPodStart()
        try:
            client_of(container, fake)
            fake.add_environment(ENV, status="running")
            reported_environment(session, pod=_pod(fake), due=past_due())

            claim_stop(container, _service(container), supervise).run(session)
        finally:
            fake.close()

        assert _stops(fake) == []
        assert claim_of(environment_row(session)) == NO_CLAIM

    def test_a_claim_with_no_pod_ends_with_no_stop(
        self,
        claims: ClaimStop,
        fake_controller: ServedFakeController,
        session: Session,
    ) -> None:
        # As rows written before the claim had its pod hold it.
        fake_controller.add_environment(ENV, status="running")
        reported_environment(session, due=past_due())
        leased(session, strength=RESERVED)

        claims.run(session)

        assert fake_controller.calls == []
        assert claim_of(environment_row(session)) == NO_CLAIM

    def test_a_claim_with_no_pod_lasts_while_a_start_is_held_there_for_days(
        self,
        claims: ClaimStop,
        fake_controller: ServedFakeController,
        session: Session,
    ) -> None:
        fake_controller.add_environment(ENV, status="running")
        claim = claim_of(reported_environment(session, due=past_due()))
        leased(session, strength=KEPT_IDLE)

        claims.run(session)

        assert fake_controller.calls == []
        assert claim_of(environment_row(session)) == claim

    def test_it_leaves_one_not_yet_due(
        self,
        claims: ClaimStop,
        fake_controller: ServedFakeController,
        session: Session,
    ) -> None:
        fake_controller.add_environment(ENV, status="running")
        due = datetime.now(UTC) + timedelta(minutes=1)
        reported_environment(session, due=due)

        claims.run(session)

        assert fake_controller.calls == []
        row = environment_row(session)
        assert row is not None and row.stop_due_at == due

    def test_an_environment_pilot_did_not_start_is_never_stopped(
        self,
        claims: ClaimStop,
        environments: EnvironmentService,
        fake_controller: ServedFakeController,
        session: Session,
    ) -> None:
        fake_controller.add_environment(ENV, status="running")
        environments.start(
            ENV, ClaimedStart(environments)
        )  # answered 200: running already
        row = environment_row(session)
        assert row is not None and row.stop_due_at is None
        # Even a deadline the timer never sets does not stop it.
        row.stop_due_at = past_due()
        session.flush()

        claims.run(session)

        assert _stops(fake_controller) == []
        assert fake_controller.environment(ENV).status == "running"

    def test_an_exempt_environment_pilot_started_is_stopped(
        self,
        claims: ClaimStop,
        environments: EnvironmentService,
        fake_controller: ServedFakeController,
        session: Session,
    ) -> None:
        fake_controller.add_environment(ENV, status="stopped", exempt=True)
        environments.start(
            ENV, ClaimedStart(environments)
        )  # answered 202: Pilot started it
        row = environment_row(session)
        assert row is not None and row.exempt
        # Armed at its settle, as any other (P-547; F88.1).
        assert row.stop_due_at is not None
        row.stop_due_at = past_due()
        session.flush()

        claims.run(session)

        assert _stops(fake_controller) == [f"POST /environments/{ENV}/stop"]
        assert claim_of(environment_row(session)) == NO_CLAIM

    @pytest.mark.parametrize("beside", [None, RESERVED, KEPT_IDLE])
    def test_an_environment_that_a_lease_keeps_running_is_never_stopped(
        self,
        claims: ClaimStop,
        fake_controller: ServedFakeController,
        session: Session,
        beside: LeaseStrength | None,
    ) -> None:
        fake_controller.add_environment(ENV, status="running")
        reported_environment(session, due=past_due(), pod=_pod(fake_controller))
        leased(session, strength=KEPT_RUNNING)
        if beside is not None:
            leased(session, strength=beside)

        claims.run(session)

        assert _stops(fake_controller) == []
        assert fake_controller.environment(ENV).status == "running"

    @pytest.mark.parametrize("state", [SessionState.RUNNING, SessionState.STARTING])
    def test_one_where_a_chats_turn_is_in_flight_is_never_stopped(
        self,
        container: ServiceContainer,
        claims: ClaimStop,
        fake_controller: ServedFakeController,
        session: Session,
        state: SessionState,
    ) -> None:
        """F183.6: a chat's run there holds it as any Session of Pilot's."""
        fake_controller.add_environment(ENV, status="running")
        row = reported_environment(session, pod=_pod(fake_controller))
        chat_run(session, state)
        send_leases(container)
        row.stop_due_at = past_due()
        session.flush()

        claims.run(session)

        assert _stops(fake_controller) == []
        assert fake_controller.environment(ENV).status == "running"

    def test_one_whose_chat_is_between_its_turns_is_stopped(
        self,
        container: ServiceContainer,
        claims: ClaimStop,
        fake_controller: ServedFakeController,
        session: Session,
    ) -> None:
        """F183.7: nothing holds it between a chat's turns."""
        fake_controller.add_environment(ENV, status="running")
        reported_environment(session, due=past_due(), pod=_pod(fake_controller))
        chat_run(session, SessionState.IDLE)
        send_leases(container)

        claims.run(session)

        assert _stops(fake_controller) == [f"POST /environments/{ENV}/stop"]

    def test_it_arms_what_no_list_armed(
        self,
        container: ServiceContainer,
        claims: ClaimStop,
        fake_controller: ServedFakeController,
        session: Session,
    ) -> None:
        # As one that no lease ever had.
        reported_environment(session)
        reported_environment(session, "env-busy")
        leased(session, "env-busy")
        reported_environment(session, "env-waits")
        leased(session, "env-waits", RESERVED)
        reported_environment(session, "env-exempt", exempt=True)
        reported_environment(session, "env-not-pilots", started=False)
        store_environment(session, exempt=False)
        send_leases(container)
        store = session.get_one(Environment, STORE_ENVIRONMENT_ID)
        store.server_started_at = datetime.now(UTC) - timedelta(hours=1)
        session.flush()
        before = datetime.now(UTC)

        claims.run(session)

        for env_id in (ENV, "env-waits", "env-exempt"):
            assert _armed_around(environment_row(session, env_id), before), env_id
        for env_id in ("env-busy", "env-not-pilots", store.id):
            row = environment_row(session, env_id)
            assert row is not None and row.stop_due_at is None, env_id
        assert fake_controller.calls == []

    def test_a_session_start_that_failed_leaves_its_environment_stopped(
        self,
        container: ServiceContainer,
        controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        supervise: Supervise,
        session: Session,
    ) -> None:
        # Review r1, B2: the start Pilot made for a Session whose start then
        # fails (F125). No time to stand idle, so the next tick is overdue.
        service = EnvironmentService(
            container=container,
            stop_after_seconds=0,
        )
        fake_controller.add_environment(ENV, status="stopped")
        container.environment_copies().touch(ENV)
        lease = leased(session)
        service.start(ENV, ClaimedStart(service))
        row = environment_row(session)
        assert row is not None and row.stop_due_at is None

        lease.strength = RESERVED
        session.flush()
        claims = claim_stop(container, service, supervise)
        claims.run(session)  # armed
        row = environment_row(session)
        assert row is not None and row.stop_due_at is not None
        claims.run(session)

        assert fake_controller.environment(ENV).status == "stopped"
        row = environment_row(session)
        assert row is not None
        assert (row.stop_due_at, row.server_started_at) == (None, None)

    def test_an_environment_the_controller_no_longer_has_is_cleared(
        self,
        claims: ClaimStop,
        fake_controller: ServedFakeController,
        session: Session,
    ) -> None:
        reported_environment(session, pod=datetime.now(UTC), due=past_due())

        claims.run(session)

        assert fake_controller.calls == [f"GET /environments/{ENV}"]
        assert claim_of(environment_row(session)) == NO_CLAIM

    def test_an_environment_gone_before_its_stop_is_cleared(
        self, container: ServiceContainer, supervise: Supervise, session: Session
    ) -> None:
        fake = _StopHook()
        try:
            client_of(container, fake)
            fake.add_environment(ENV, status="running")
            reported_environment(session, pod=_pod(fake), due=past_due())
            fake.during_stop = lambda: fake.remove_environment(ENV)

            with listening("app.agents.environment_claim_stop") as log:
                claim_stop(container, _service(container), supervise).run(session)
        finally:
            fake.close()

        assert _stops(fake) == [f"POST /environments/{ENV}/stop"]
        assert log.matching(rf"Environment {ENV} is gone: .*")
        assert claim_of(environment_row(session)) == NO_CLAIM

    def test_a_stop_the_controller_refuses_keeps_the_deadline(
        self,
        claims: ClaimStop,
        fake_controller: ServedFakeController,
        session: Session,
    ) -> None:
        fake_controller.add_environment(ENV, status="deleting")
        due = past_due()
        reported_environment(session, pod=_pod(fake_controller), due=due)

        with pytest.raises(ControllerProblem) as raised:
            claims.run(session)

        assert raised.value.problem_type is ControllerProblemType.CONFLICT
        row = environment_row(session)
        assert row is not None and row.stop_due_at == due

    @pytest.mark.parametrize("pilots_own", [True, False])
    def test_one_someone_is_in_now_is_left_for_a_later_round(
        self,
        claims: ClaimStop,
        fake_controller: ServedFakeController,
        session: Session,
        pilots_own: bool,
    ) -> None:
        # F171.4: a window, an SSH session or a Claude turn there.
        fake_controller.add_environment(ENV, status="running")
        due = past_due()
        if pilots_own:
            row = pool_environment(session, state="running", claimed=True)
            row.started_pod_at = _pod(fake_controller)
            row.stop_due_at = due
            session.flush()
        else:
            reported_environment(session, pod=_pod(fake_controller), due=due)
        fake_controller.last_use(ENV, in_use=True)

        claims.run(session)

        assert _stops(fake_controller) == []
        row = environment_row(session)
        assert row is not None and row.stop_due_at == due
        assert row.started_pod_at == _pod(fake_controller)

        # The 30 minutes stay Pilot's measure: a use since is no new deadline.
        fake_controller.last_use(ENV, at=datetime.now(UTC) - timedelta(minutes=5))
        claims.run(session)

        assert _stops(fake_controller) == [f"POST /environments/{ENV}/stop"]
        assert claim_of(environment_row(session)) == NO_CLAIM

    def test_the_store_is_never_stopped_whatever_its_claim_or_exempt(
        self,
        container: ServiceContainer,
        claims: ClaimStop,
        fake_controller: ServedFakeController,
        session: Session,
    ) -> None:
        # The store a create records holds a claim from its 202 and reads not
        # exempt until a fleet report reaches it.
        fake_controller.add_environment(STORE_ENVIRONMENT_ID, status="running")
        store_environment(session, exempt=False)
        send_leases(container)
        row = session.get_one(Environment, STORE_ENVIRONMENT_ID)
        row.server_started_at = datetime.now(UTC) - timedelta(hours=1)
        row.started_pod_at = _pod(fake_controller, STORE_ENVIRONMENT_ID)
        row.stop_due_at = past_due()
        session.flush()

        claims.run(session)

        assert fake_controller.calls == []
        assert fake_controller.environment(STORE_ENVIRONMENT_ID).status == "running"
        assert claim_of(environment_row(session, STORE_ENVIRONMENT_ID))[0] is not None

    @pytest.mark.parametrize("pod", ["unknown", "another"])
    def test_a_store_a_later_create_replaced_is_stopped_whatever_its_pod(
        self,
        container: ServiceContainer,
        claims: ClaimStop,
        fake_controller: ServedFakeController,
        session: Session,
        pod: str,
    ) -> None:
        # Pilot's own still, whose every pod is Pilot's (§13.5).
        fake_controller.add_environment(ENV, status="running")
        store_environment(session, ENV, exempt=False, ago=timedelta(days=2))
        send_leases(container)
        store_environment(session)
        send_leases(container)
        row = session.get_one(Environment, ENV)
        row.server_started_at = datetime.now(UTC) - timedelta(hours=1)
        row.started_pod_at = None if pod == "unknown" else row.server_started_at
        row.stop_due_at = past_due()
        session.flush()

        claims.run(session)

        assert _stops(fake_controller) == [f"POST /environments/{ENV}/stop"]
        assert claim_of(environment_row(session)) == NO_CLAIM

    @pytest.mark.parametrize("recorded", [False, True])
    def test_the_settings_store_is_never_stopped(
        self,
        container: ServiceContainer,
        claims: ClaimStop,
        fake_controller: ServedFakeController,
        session: Session,
        recorded: bool,
    ) -> None:
        # The store while the record names none, or the one a create replaced
        # once it names another (DB 647).
        names_the_store(container, ENV)
        if recorded:
            store_environment(session)
        fake_controller.add_environment(ENV, status="running")
        row = reported_environment(session, pod=_pod(fake_controller))
        send_leases(container)
        row.stop_due_at = past_due()
        session.flush()

        claims.run(session)

        assert fake_controller.calls == []
        assert fake_controller.environment(ENV).status == "running"

    def test_two_ticks_at_once_stop_an_environment_once(
        self, committed_app: Flask, supervise: Supervise
    ) -> None:
        container = committed_app.container
        fake = _StopHook()
        try:
            client_of(container, fake)
            claims = claim_stop(container, _service(container), supervise)
            fake.add_environment(ENV, status="running")
            with scoped_session(container) as db:
                reported_environment(db, pod=_pod(fake), due=past_due())
            other: list[Outcome] = []

            def other_tick() -> None:
                # Another process's round, while this one holds the row.
                other.append(in_thread(lambda: _tick(container, claims)))
                other[0].result()

            fake.during_stop = other_tick
            _tick(container, claims)
        finally:
            fake.close()

        assert _stops(fake) == [f"POST /environments/{ENV}/stop"]
        assert committed_column(container, "server_started_at") is None
        assert committed_column(container, "started_pod_at") is None

    def test_two_processes_sweeps_stop_an_environment_once(
        self,
        committed_app: Flask,
        committed_controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        supervise: Supervise,
    ) -> None:
        container = committed_app.container
        fake_controller.add_environment(ENV, status="running")
        with scoped_session(container) as db:
            reported_environment(db, pod=_pod(fake_controller), due=past_due())
        coordinators = []
        sweeps = ("sweep-1", "sweep-2")
        for sweep in sweeps:
            supervisor, coordinator = supervise(container)
            upkeep = EnvironmentUpkeep(supervisor)
            ClaimStop(
                container=container,
                upkeep=upkeep,
                environment_service=_service(container),
            )
            # Counts this sweep's rounds alone, each once its claim's stop ended.
            upkeep.register_rule(sweep, lambda db: None)
            coordinators.append(coordinator)

        def rounds() -> list[float]:
            return [_rule_runs(sweep, "ok") for sweep in sweeps]

        errors = _rule_runs(CLAIM_RULE, "error")
        with listening("app.agents.environment_claim_stop") as log:
            for coordinator in coordinators:
                coordinator.fire_startup()
            log.wait_for(rf"Stopped environment {ENV}, due .*")
            wait_until(
                lambda: committed_column(container, "server_started_at") is None,
                "the claim's end committed",
            )
            # The first round to end may have begun before that.
            before = rounds()
            wait_until(
                lambda: all(
                    ended >= count + 4
                    for ended, count in zip(rounds(), before, strict=True)
                ),
                "three rounds of each",
            )

        assert _rule_runs(CLAIM_RULE, "error") == errors
        assert fake_controller.calls.count(f"POST /environments/{ENV}/stop") == 1
        assert len(log.matching(r"Stopped environment .*")) == 1
        assert committed_column(container, "server_started_at") is None


class _StopHook(ServedFakeController):
    """The fake, running `during_stop` once while it answers a stop."""

    def __init__(self) -> None:
        super().__init__(keepalive_seconds=0.2)
        self.during_stop: Callable[[], None] | None = None

    def _stop(self, request: Request, env_id: str) -> Response:
        hook, self.during_stop = self.during_stop, None
        if hook is not None:
            hook()
        return super()._stop(request, env_id)


class _SettleCut(ServedFakeController):
    """The fake, answering the first settle's `GET` with an ingress's 503, as a
    start cut between its `202` and its settle leaves it."""

    def __init__(self) -> None:
        super().__init__(keepalive_seconds=0.2)
        self._cut = True

    def _get_environment(self, request: Request, env_id: str) -> Response:
        if self._cut and request.args.get("wait") == "settled":
            self._cut = False
            return Response("upstream unavailable", status=503)
        return super()._get_environment(request, env_id)


class _SettleRunOut(ServedFakeController):
    """The fake, answering the first settle's `GET` as a wait run out before
    the bring-up had a pod: `starting`, no pod."""

    def __init__(self) -> None:
        super().__init__(keepalive_seconds=0.2)
        self._run_out = True

    def _get_environment(self, request: Request, env_id: str) -> Response:
        response = super()._get_environment(request, env_id)
        if not (self._run_out and request.args.get("wait") == "settled"):
            return response
        self._run_out = False
        body = response.get_json()
        body["status"] = "starting"
        body["pod"] = None
        return Response(json.dumps(body), status=200, content_type="application/json")


class _UnknownPodStart(ServedFakeController):
    """The fake, reporting a pod with no `startedAt`."""

    def __init__(self) -> None:
        super().__init__(keepalive_seconds=0.2)

    def _get_environment(self, request: Request, env_id: str) -> Response:
        response = super()._get_environment(request, env_id)
        body = response.get_json()
        body["pod"]["startedAt"] = None
        return Response(
            json.dumps(body),
            status=response.status_code,
            content_type="application/json",
        )


def _tick(container: ServiceContainer, claims: ClaimStop) -> None:
    with scoped_session(container) as db:
        claims.run(db)
