"""The claim's stop of an environment that a lease waits for or keeps running: left, still
overdue, until nothing waits for it, and stopped where the lease allows it (F88.1,
F171.1)."""

from datetime import UTC, datetime

import pytest
from sqlalchemy.orm import Session

from app.agents import environment_claim_stop
from app.agents.calls import LeaseStrength
from app.agents.environment_claim_stop import ClaimStop
from app.services.container import ServiceContainer
from tests.support.environments import (
    ENV,
    NO_CLAIM,
    STOP_AFTER,
    claim_of,
    claim_stop,
    environment_row,
    idle_pool_environment,
    past_due,
    pool_environment,
    reported_environment,
)
from tests.support.fake_controller import ControllerClient, ServedFakeController
from tests.support.leases import (
    KEPT_IDLE,
    KEPT_RUNNING,
    RESERVED,
    leased,
    waiting_lease,
)
from tests.support.supervisor import Supervise


@pytest.fixture
def claims(
    container: ServiceContainer,
    controller_client: ControllerClient,
    supervise: Supervise,
) -> ClaimStop:
    return claim_stop(container, container.environment_service(), supervise)


def _stops(fake: ServedFakeController, env_id: str = ENV) -> list[str]:
    return [call for call in fake.calls if call == f"POST /environments/{env_id}/stop"]


def _overdue(
    db: Session, fake: ServedFakeController, due: datetime, *, pilots_own: bool
) -> None:
    """An environment running under Pilot's claim on its pod, due at `due`: of
    the pool, or the operator's that Pilot started."""
    if pilots_own:
        idle_pool_environment(db, fake).stop_due_at = due
        db.flush()
        return
    fake.add_environment(ENV, status="running")
    pod = fake.environment(ENV).pod_started_at
    reported_environment(db, pod=pod, due=due)


class TestLeased:
    @pytest.mark.parametrize("pilots_own", [True, False])
    @pytest.mark.parametrize("then", [None, RESERVED, KEPT_IDLE])
    def test_one_is_left_while_a_lease_keeps_it_running_and_stopped_behind_it(
        self,
        claims: ClaimStop,
        fake_controller: ServedFakeController,
        session: Session,
        then: LeaseStrength | None,
        pilots_own: bool,
    ) -> None:
        """Behind it is no lease, the one of work that waits for an answer, or that of a
        start that a pause or a halt holds."""
        due = past_due()
        _overdue(session, fake_controller, due, pilots_own=pilots_own)
        lease = leased(session, strength=KEPT_RUNNING)

        claims.run(session)

        assert fake_controller.calls == []
        row = environment_row(session)
        assert row is not None and row.stop_due_at == due

        if then is None:
            session.delete(lease)
        else:
            lease.strength = then
        session.flush()
        claims.run(session)

        assert _stops(fake_controller) == [f"POST /environments/{ENV}/stop"]
        assert claim_of(environment_row(session)) == NO_CLAIM

    @pytest.mark.parametrize("strength", [KEPT_IDLE, KEPT_RUNNING])
    def test_a_claim_with_no_pod_not_pilots_own_is_kept_whatever_holds_the_start(
        self,
        claims: ClaimStop,
        fake_controller: ServedFakeController,
        session: Session,
        strength: LeaseStrength,
    ) -> None:
        # Nothing tells whose bring-up runs there.
        fake_controller.add_environment(ENV, status="running")
        claim = claim_of(reported_environment(session, due=past_due()))
        leased(session, strength=strength)

        claims.run(session)

        assert fake_controller.calls == []
        assert claim_of(environment_row(session)) == claim

    @pytest.mark.parametrize(
        ("strength", "status"), [(KEPT_IDLE, "stopped"), (KEPT_RUNNING, "running")]
    )
    def test_a_claim_with_no_pod_on_one_of_pilots_own_goes_by_the_lease(
        self,
        claims: ClaimStop,
        fake_controller: ServedFakeController,
        session: Session,
        strength: LeaseStrength,
        status: str,
    ) -> None:
        fake_controller.add_environment(ENV, status="running")
        row = pool_environment(session, state="running", claimed=True)
        row.stop_due_at = past_due()
        leased(session, strength=strength)

        claims.run(session)

        assert fake_controller.environment(ENV).status == status


class TestAwaited:
    def test_a_free_one_is_left_for_each_lease_that_waits_for_one(
        self,
        claims: ClaimStop,
        fake_controller: ServedFakeController,
        session: Session,
    ) -> None:
        now = datetime.now(UTC)
        for env_id, freed in (("env-kept", now), ("env-beyond", now - STOP_AFTER)):
            row = idle_pool_environment(session, fake_controller, env_id)
            row.stop_due_at, row.delete_due_at = past_due(), freed
        lease = waiting_lease(session)

        claims.run(session)

        assert _stops(fake_controller, "env-kept") == []
        assert fake_controller.environment("env-beyond").status == "stopped"

        # It got another: nothing waits for this one.
        lease.environment_id = "env-beyond"
        session.flush()
        claims.run(session)
        assert fake_controller.environment("env-kept").status == "stopped"

    def test_one_kept_is_locked_by_no_round(
        self,
        claims: ClaimStop,
        fake_controller: ServedFakeController,
        session: Session,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        # A take passes over a locked row, and so over the one kept for it.
        _overdue(session, fake_controller, past_due(), pilots_own=True)
        waiting_lease(session)
        locked: list[str] = []
        monkeypatch.setattr(
            environment_claim_stop,
            "try_lock_environment",
            lambda _, env_id: locked.append(env_id),
        )

        claims.run(session)

        assert locked == []

    def test_one_that_a_lease_waits_for_is_armed_all_the_same(
        self,
        claims: ClaimStop,
        fake_controller: ServedFakeController,
        session: Session,
    ) -> None:
        # Its deadline passes meanwhile, and the stop alone waits.
        pool_environment(session, state="running", claimed=True)
        waiting_lease(session)

        claims.run(session)

        row = environment_row(session)
        assert row is not None and row.stop_due_at is not None
