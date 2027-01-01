"""What the leases on an environment allow, and which free one a lease that waits will get
(F171.1, F171.5)."""

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.calls import LeaseStrength
from app.agents.environment_service import claim_stoppable, pilot_holds
from app.agents.lease_rules import awaited, free, kept_from_others, kept_running
from app.agents.models import Environment
from tests.support.environments import (
    ENV,
    REPO,
    environment_row,
    pool_environment,
    reported_environment,
)
from tests.support.leases import (
    KEPT_IDLE,
    KEPT_RUNNING,
    RESERVED,
    leased,
    waiting_lease,
)

OTHER = "env-b"


def _row(db: Session, env_id: str = ENV) -> Environment:
    row = environment_row(db, env_id)
    assert row is not None
    return row


def _freed(db: Session, env_id: str, state: str, days_ago: float) -> None:
    """A free environment of the pool in `state`, under Pilot's claim while it
    runs, freed `days_ago`."""
    pool_environment(
        db,
        env_id,
        state=state,
        claimed=state != "stopped",
        delete_due=datetime.now(UTC) + timedelta(days=7 - days_ago),
    )


def _awaited(db: Session, *env_ids: str) -> list[str]:
    return [env_id for env_id in env_ids if awaited(db, _row(db, env_id))]


class TestWhatAStrengthAllows:
    @pytest.mark.parametrize(
        ("strengths", "is_free", "stops_at_its_deadline", "stops_for_others"),
        [
            ((), True, True, True),
            ((RESERVED,), False, True, True),
            ((KEPT_IDLE,), False, True, False),
            ((KEPT_RUNNING,), False, False, False),
            # The strongest counts, whichever came first.
            ((RESERVED, RESERVED), False, True, True),
            ((KEPT_IDLE, RESERVED), False, True, False),
            ((RESERVED, KEPT_RUNNING, KEPT_IDLE), False, False, False),
        ],
    )
    def test_the_strongest_lease_says_what_may_be_done(
        self,
        session: Session,
        strengths: tuple[LeaseStrength, ...],
        is_free: bool,
        stops_at_its_deadline: bool,
        stops_for_others: bool,
    ) -> None:
        pool_environment(session, state="running", claimed=True)
        pool_environment(session, OTHER, state="running", claimed=True)
        leased(session, OTHER)
        for strength in strengths:
            leased(session, strength=strength)
        row = _row(session)

        assert free(session, row) == is_free
        assert claim_stoppable(session, row) == stops_at_its_deadline
        assert session.scalar(select(kept_running(ENV))) == (not stops_at_its_deadline)
        assert session.scalar(select(kept_from_others(ENV))) == (not stops_for_others)

        # Outside Pilot's claim, which holds it by itself.
        assert pilot_holds(session, ENV)
        row.server_started_at = None
        session.flush()
        assert pilot_holds(session, ENV) == (not stops_for_others)
        assert not claim_stoppable(session, row)

    @pytest.mark.parametrize("state", ["deleting", "gone"])
    def test_one_on_its_way_out_is_never_free(
        self, session: Session, state: str
    ) -> None:
        pool_environment(session, state=state)

        assert not free(session, _row(session))

    def test_one_not_the_pools_is_never_free(self, session: Session) -> None:
        reported_environment(session)

        assert not free(session, _row(session))


class TestAwaited:
    """A free environment of the repository for each lease with none yet, the ones that
    they would get in the order in which these are given."""

    def test_with_none_waiting_none_is_kept(self, session: Session) -> None:
        _freed(session, ENV, "running", 1)

        assert _awaited(session, ENV) == []

    def test_one_that_waits_keeps_one_until_it_has_its_own(
        self, session: Session
    ) -> None:
        _freed(session, ENV, "running", 1)
        _freed(session, OTHER, "running", 2)
        lease = waiting_lease(session)

        assert _awaited(session, ENV, OTHER) == [ENV]

        lease.environment_id = ENV
        session.flush()
        assert _awaited(session, ENV, OTHER) == []

    def test_as_many_are_kept_as_wait(self, session: Session) -> None:
        for days_ago, env_id in enumerate((ENV, OTHER, "env-c")):
            _freed(session, env_id, "running", days_ago)
        waiting_lease(session)
        second = waiting_lease(session)

        assert _awaited(session, ENV, OTHER, "env-c") == [ENV, OTHER]

        session.delete(second)
        session.flush()
        assert _awaited(session, ENV, OTHER, "env-c") == [ENV]

    def test_one_that_runs_is_kept_before_one_freed_later_that_does_not(
        self, session: Session
    ) -> None:
        _freed(session, ENV, "stopped", 0)
        _freed(session, OTHER, "running", 5)
        waiting_lease(session)

        assert _awaited(session, ENV, OTHER) == [OTHER]

    def test_one_that_waits_for_another_repository_keeps_none(
        self, session: Session
    ) -> None:
        _freed(session, ENV, "running", 1)
        waiting_lease(session, "example/Other")

        assert _awaited(session, ENV) == []

    def test_one_with_no_repository_keeps_none(self, session: Session) -> None:
        # As the store's is while its environment is being created.
        _freed(session, ENV, "running", 1)
        leased(session, None)

        assert _awaited(session, ENV) == []

    def test_one_that_an_environment_is_being_created_for_keeps_none(
        self, session: Session
    ) -> None:
        _freed(session, ENV, "running", 1)
        creating = waiting_lease(session)

        assert not awaited(session, _row(session), {creating.id})
        assert awaited(session, _row(session), {uuid.uuid4()})

    @pytest.mark.parametrize(
        ("state", "claimed", "kept"),
        [
            ("provisioning", True, True),
            ("starting", True, True),
            ("starting", False, False),
            ("running", False, False),
            ("error", True, False),
            ("deleting", True, False),
            ("gone", True, False),
        ],
    )
    def test_one_coming_up_counts_as_running_and_one_no_start_takes_does_not(
        self, session: Session, state: str, claimed: bool, kept: bool
    ) -> None:
        pool_environment(session, state=state, claimed=claimed)
        waiting_lease(session)

        assert _awaited(session, ENV) == ([ENV] if kept else [])

    def test_one_coming_up_takes_no_running_ones_place(self, session: Session) -> None:
        # Until it runs, the start would take the other.
        _freed(session, ENV, "running", 1)
        pool_environment(session, OTHER, state="starting", claimed=True)
        waiting_lease(session)

        assert _awaited(session, ENV, OTHER) == [ENV, OTHER]

        _row(session, OTHER).last_state = "running"
        session.flush()
        assert _awaited(session, ENV, OTHER) == [OTHER]

    def test_one_with_a_lease_is_not_free_to_keep(self, session: Session) -> None:
        _freed(session, ENV, "running", 0)
        _freed(session, OTHER, "running", 1)
        leased(session, strength=RESERVED)
        waiting_lease(session)

        assert _awaited(session, ENV, OTHER) == [OTHER]

    def test_one_not_the_pools_is_never_kept(self, session: Session) -> None:
        row = reported_environment(session)
        row.repo = REPO
        session.flush()
        waiting_lease(session)

        assert _awaited(session, ENV) == []
