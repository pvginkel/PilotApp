"""The claim's stop of an environment a held start will take: left, still
overdue, until nothing waits for it, and stopped where a pause or a usage halt
is what holds the start (F88.1, F171.1)."""

from datetime import UTC, datetime

import pytest
from sqlalchemy.orm import Session

from app.models import Project
from app.models.reference import HoldKind, SessionState
from app.services import environment_claim_stop
from app.services.container import ServiceContainer
from app.services.controller_client import ControllerClient
from app.services.environment_claim_stop import ClaimStop
from tests.support.environments import (
    ENV,
    LETS_GO,
    NO_CLAIM,
    STOP_AFTER,
    WAITS,
    chat_run,
    claim_of,
    claim_stop,
    environment_row,
    held_for,
    held_start,
    idle_pool_environment,
    new_work,
    past_due,
    pool_environment,
    reported_environment,
)
from tests.support.fake_controller import ServedFakeController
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


class TestHeldStarts:
    """An environment a held start will take is left, still overdue, until
    nothing waits for it (F88.1, F171.1)."""

    @pytest.mark.parametrize("pilots_own", [True, False])
    @pytest.mark.parametrize("kind", WAITS)
    def test_one_where_a_start_waits_is_left_until_the_start_is_stopped(
        self,
        claims: ClaimStop,
        fake_controller: ServedFakeController,
        session: Session,
        project: Project,
        kind: HoldKind,
        pilots_own: bool,
    ) -> None:
        due = past_due()
        _overdue(session, fake_controller, due, pilots_own=pilots_own)
        run = held_start(session, project, kind)

        claims.run(session)

        assert fake_controller.calls == []
        row = environment_row(session)
        assert row is not None and row.stop_due_at == due

        held_for(session, run, None)
        claims.run(session)

        assert _stops(fake_controller) == [f"POST /environments/{ENV}/stop"]
        assert claim_of(environment_row(session)) == NO_CLAIM

    def test_one_where_a_chats_run_waits_for_the_controller_is_left(
        self,
        claims: ClaimStop,
        fake_controller: ServedFakeController,
        session: Session,
    ) -> None:
        _overdue(session, fake_controller, past_due(), pilots_own=False)
        held_for(session, chat_run(session, SessionState.HELD), HoldKind.OUTAGE)

        claims.run(session)

        assert fake_controller.calls == []

    @pytest.mark.parametrize("pilots_own", [True, False])
    @pytest.mark.parametrize("kind", LETS_GO)
    def test_one_where_a_start_is_held_by_a_pause_or_a_halt_is_stopped(
        self,
        claims: ClaimStop,
        fake_controller: ServedFakeController,
        session: Session,
        project: Project,
        kind: HoldKind,
        pilots_own: bool,
    ) -> None:
        _overdue(session, fake_controller, past_due(), pilots_own=pilots_own)
        run = held_start(session, project, HoldKind.SLOT)
        claims.run(session)
        assert fake_controller.calls == []

        # What holds it now is the pause or the halt.
        held_for(session, run, kind)
        claims.run(session)

        assert _stops(fake_controller) == [f"POST /environments/{ENV}/stop"]
        assert claim_of(environment_row(session)) == NO_CLAIM

    @pytest.mark.parametrize("kind", [HoldKind.PAUSE, HoldKind.SLOT])
    def test_a_claim_with_no_pod_not_pilots_own_is_kept_whatever_holds_the_start(
        self,
        claims: ClaimStop,
        fake_controller: ServedFakeController,
        session: Session,
        project: Project,
        kind: HoldKind,
    ) -> None:
        # Nothing tells whose bring-up runs there.
        fake_controller.add_environment(ENV, status="running")
        claim = claim_of(reported_environment(session, due=past_due()))
        held_start(session, project, kind)

        claims.run(session)

        assert fake_controller.calls == []
        assert claim_of(environment_row(session)) == claim

    @pytest.mark.parametrize(
        ("kind", "status"), [(HoldKind.PAUSE, "stopped"), (HoldKind.SLOT, "running")]
    )
    def test_a_claim_with_no_pod_on_one_of_pilots_own_goes_by_what_holds_the_start(
        self,
        claims: ClaimStop,
        fake_controller: ServedFakeController,
        session: Session,
        project: Project,
        kind: HoldKind,
        status: str,
    ) -> None:
        fake_controller.add_environment(ENV, status="running")
        row = pool_environment(session, state="running", claimed=True)
        row.stop_due_at = past_due()
        held_start(session, project, kind)

        claims.run(session)

        assert fake_controller.environment(ENV).status == status

    def test_a_free_one_is_left_for_each_work_item_that_waits_for_one(
        self,
        container: ServiceContainer,
        claims: ClaimStop,
        fake_controller: ServedFakeController,
        session: Session,
        project: Project,
    ) -> None:
        now = datetime.now(UTC)
        for env_id, freed in (("env-kept", now), ("env-beyond", now - STOP_AFTER)):
            row = idle_pool_environment(session, fake_controller, env_id)
            row.stop_due_at, row.delete_due_at = past_due(), freed
        run = new_work(session, container, project, HoldKind.SLOT)

        claims.run(session)

        assert _stops(fake_controller, "env-kept") == []
        assert fake_controller.environment("env-beyond").status == "stopped"

        # The gate lets it go, its take still to come.
        held_for(session, run, None)
        run.state_code = SessionState.STARTING
        session.flush()
        claims.run(session)
        assert _stops(fake_controller, "env-kept") == []

        # It took another: nothing waits for this one.
        run.environment_id = "env-beyond"
        session.flush()
        claims.run(session)
        assert fake_controller.environment("env-kept").status == "stopped"

    @pytest.mark.parametrize("kind", LETS_GO)
    def test_a_work_item_held_by_a_pause_or_a_halt_keeps_no_free_one(
        self,
        container: ServiceContainer,
        claims: ClaimStop,
        fake_controller: ServedFakeController,
        session: Session,
        project: Project,
        kind: HoldKind,
    ) -> None:
        idle_pool_environment(session, fake_controller).stop_due_at = past_due()
        new_work(session, container, project, kind)

        claims.run(session)

        assert fake_controller.environment(ENV).status == "stopped"

    def test_one_kept_is_locked_by_no_round(
        self,
        claims: ClaimStop,
        fake_controller: ServedFakeController,
        session: Session,
        project: Project,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        # A take passes over a locked row, and so over the one kept for it.
        _overdue(session, fake_controller, past_due(), pilots_own=True)
        held_start(session, project, HoldKind.SLOT)
        locked: list[str] = []
        monkeypatch.setattr(
            environment_claim_stop,
            "try_lock_environment",
            lambda _, env_id: locked.append(env_id),
        )

        claims.run(session)

        assert locked == []

    def test_one_where_a_start_waits_is_armed_all_the_same(
        self,
        claims: ClaimStop,
        fake_controller: ServedFakeController,
        session: Session,
        project: Project,
    ) -> None:
        # Its deadline passes meanwhile, and the stop alone waits.
        reported_environment(session)
        held_start(session, project, HoldKind.SLOT)

        claims.run(session)

        row = environment_row(session)
        assert row is not None and row.stop_due_at is not None
