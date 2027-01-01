"""How Agents takes a holder's list of its leases: the whole of it, in the order of the
lists' numbers, and nothing else takes a lease away. What follows from it: which
environment a lease of the pool's keeps, and when one is to be stopped."""

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from flask import Flask
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.calls import Agents, LeaseStrength, ListedLease
from app.agents.environment_service import lock_environment
from app.agents.lease_rules import free
from app.agents.models import Environment, Lease, LeaseHolder
from app.database import scoped_session
from app.services.container import ServiceContainer
from tests.support.environments import (
    REPO,
    STOP_AFTER,
    environment_rows,
    pool_environment,
)
from tests.support.fake_controller import ControllerClient, ServedFakeController
from tests.support.leases import KEPT_IDLE, KEPT_RUNNING, RESERVED, leases
from tests.support.locks import in_thread, lock_waits
from tests.support.supervisor import listening, wait_until

HOLDER = "garden"
"""One that has sent no list yet, as this app has by the revision that made its leases."""
SINCE = datetime(2026, 12, 9, 10, 0, tzinfo=UTC)


def _lease(env_id: str | None = "env-a", **others: Any) -> ListedLease:
    return ListedLease(
        **{
            "id": uuid.uuid4(),
            "held_for": "work/1",
            "reason": "Renaming the badge",
            "strength": KEPT_RUNNING,
            "since": SINCE,
            "environment_id": env_id,
        }
        | others
    )


def _held(session: Session) -> set[uuid.UUID]:
    return {lease.id for lease in leases(session)}


@pytest.fixture
def agents(session: Session, container: ServiceContainer) -> Agents:
    for env_id in ("env-a", "env-b"):
        pool_environment(session, env_id)
    calls: Agents = container.agents()
    return calls


class TestAList:
    def test_each_lease_is_kept_as_the_holder_has_it(
        self, session: Session, agents: Agents
    ) -> None:
        waiting = _lease(None, repo="example/Example", environment_name="garden")
        on_one = _lease(strength=KEPT_IDLE)

        answer = agents.take_leases(HOLDER, 1, [waiting, on_one])

        assert answer.taken
        assert answer.leases == {waiting.id: None, on_one.id: "env-a"}
        assert answer.left_out == frozenset()
        kept = {
            row.id: ListedLease(**{c: getattr(row, c) for c in ListedLease._fields})
            for row in leases(session)
        }
        assert kept == {waiting.id: waiting, on_one.id: on_one}
        assert {row.holder for row in leases(session)} == {HOLDER}

    def test_what_differs_is_written_over_what_is_new_added_and_what_is_missing_goes(
        self, session: Session, agents: Agents
    ) -> None:
        stays, goes, comes = _lease(), _lease(), _lease("env-b")
        agents.take_leases(HOLDER, 1, [stays, goes])
        changed = stays._replace(strength=RESERVED, environment_id="env-b")

        agents.take_leases(HOLDER, 2, [changed, comes])

        assert {
            row.id: (row.strength, row.environment_id) for row in leases(session)
        } == {stays.id: (RESERVED, "env-b"), comes.id: (KEPT_RUNNING, "env-b")}

    def test_the_same_list_again_does_nothing(
        self, session: Session, agents: Agents
    ) -> None:
        lease = _lease()
        first = agents.take_leases(HOLDER, 1, [lease])

        again = agents.take_leases(HOLDER, 1, [lease])

        assert not again.taken
        assert again.leases == first.leases
        assert _held(session) == {lease.id}

    def test_an_older_one_changes_nothing_and_is_told_so(
        self, session: Session, agents: Agents
    ) -> None:
        old, new = _lease(), _lease("env-b")
        agents.take_leases(HOLDER, 5, [new])

        answer = agents.take_leases(HOLDER, 4, [old])

        assert not answer.taken
        assert answer.leases == {new.id: "env-b"}
        assert _held(session) == {new.id}
        assert session.get_one(LeaseHolder, HOLDER).last_list == 5

    def test_an_empty_one_takes_all_and_the_holder_stays(
        self, session: Session, agents: Agents
    ) -> None:
        agents.take_leases(HOLDER, 1, [_lease(), _lease(None, repo="example/Example")])

        answer = agents.take_leases(HOLDER, 2, [])

        assert (answer.taken, answer.leases) == (True, {})
        assert leases(session) == []
        assert session.get_one(LeaseHolder, HOLDER).last_list == 2

    def test_it_is_of_its_holder_alone(self, session: Session, agents: Agents) -> None:
        """Each holder has its own leases, and its own numbers."""
        ours, theirs = _lease(), _lease()
        agents.take_leases(HOLDER, 7, [ours])

        assert agents.take_leases("code", 1, [theirs]).taken

        assert _held(session) == {ours.id, theirs.id}
        agents.take_leases("code", 2, [])
        assert _held(session) == {ours.id}

    def test_a_lease_on_an_environment_that_is_gone_stays(
        self, session: Session, agents: Agents
    ) -> None:
        lease = _lease()
        agents.take_leases(HOLDER, 1, [lease])
        session.get_one(Environment, "env-a").last_state = "gone"
        session.flush()

        assert agents.take_leases(HOLDER, 2, [lease]).leases == {lease.id: "env-a"}


class TestWhatTakesNoneAway:
    def test_neither_its_age_nor_its_holders_silence_does(
        self,
        session: Session,
        container: ServiceContainer,
        agents: Agents,
        fake_controller: ServedFakeController,
        controller_client: ControllerClient,
    ) -> None:
        """Each of Agents' timers has its round, years behind the holder's only list."""
        for env_id in ("env-a", "env-b"):
            fake_controller.add_environment(env_id, repo="example/Example")
        old = _lease(since=SINCE - timedelta(days=2000), strength=RESERVED)
        waiting = _lease(
            None, since=SINCE - timedelta(days=2000), repo="example/Example"
        )
        agents.take_leases(HOLDER, 1, [old, waiting])

        container.environment_upkeep().run(session)
        container.environment_pool().run_delete_timer(session)

        assert _held(session) == {old.id, waiting.id}


class TestTheEnvironmentOfOneFromThePool:
    """It is Agents' own from the take on, whatever a list says of it."""

    @pytest.fixture
    def lease(
        self, session: Session, container: ServiceContainer, agents: Agents
    ) -> ListedLease:
        """One that has got `env-a`, which its holder has yet to say."""
        lease = _lease(None, repo=REPO, environment_name="garden")
        agents.take_leases(HOLDER, 1, [lease])
        row = container.environment_pool().take(session, REPO, lease.id)
        assert row is not None and row.id == "env-a"
        return lease

    @pytest.mark.parametrize("says", [None, "env-b", "example-nowhere"])
    def test_a_list_that_says_another_or_none_leaves_it(
        self, session: Session, agents: Agents, lease: ListedLease, says: str | None
    ) -> None:
        listed = lease._replace(environment_id=says, reason="Moving the badge")

        answer = agents.take_leases(HOLDER, 2, [listed])

        assert answer.leases == {lease.id: "env-a"}
        assert answer.left_out == frozenset()
        [row] = leases(session)
        assert (row.environment_id, row.reason) == ("env-a", "Moving the badge")

    @pytest.mark.parametrize("state", ["deleting", "gone"])
    @pytest.mark.parametrize("says", [None, "env-b"])
    def test_once_that_is_leaving_the_list_is_gone_by(
        self,
        session: Session,
        agents: Agents,
        lease: ListedLease,
        state: str,
        says: str,
    ) -> None:
        """Its start lets it go, and gets another."""
        session.get_one(Environment, "env-a").last_state = state
        session.flush()

        answer = agents.take_leases(HOLDER, 2, [lease._replace(environment_id=says)])

        assert answer.leases == {lease.id: says}

    def test_it_goes_with_its_lease(
        self, session: Session, agents: Agents, lease: ListedLease
    ) -> None:
        agents.take_leases(HOLDER, 2, [])

        assert free(session, session.get_one(Environment, "env-a"))

    def test_one_by_name_is_where_the_list_says(
        self, session: Session, agents: Agents
    ) -> None:
        by_name = _lease("env-a")
        agents.take_leases(HOLDER, 1, [by_name])

        moved = by_name._replace(environment_id="env-b")

        assert agents.take_leases(HOLDER, 2, [moved]).leases == {by_name.id: "env-b"}


class TestTheDeadline:
    """Set as the last lease goes that keeps the environment running, and cleared as one
    comes."""

    @pytest.fixture
    def row(self, session: Session, agents: Agents) -> Environment:
        row = session.get_one(Environment, "env-a")
        row.last_state, row.server_started_at = "running", datetime.now(UTC)
        session.flush()
        return row

    @pytest.mark.parametrize("then", [None, RESERVED, KEPT_IDLE])
    def test_it_is_set_as_the_last_one_goes_that_keeps_it_running(
        self, agents: Agents, row: Environment, then: LeaseStrength | None
    ) -> None:
        first, second = _lease(), _lease()
        agents.take_leases(HOLDER, 1, [first, second])
        agents.take_leases(HOLDER, 2, [second])
        assert row.stop_due_at is None
        before = datetime.now(UTC)

        left = [] if then is None else [second._replace(strength=then)]
        agents.take_leases(HOLDER, 3, left)

        assert row.stop_due_at is not None
        assert before + STOP_AFTER <= row.stop_due_at <= datetime.now(UTC) + STOP_AFTER

    def test_another_holders_keeps_it_from_being_set(
        self, agents: Agents, row: Environment
    ) -> None:
        agents.take_leases("code", 1, [_lease()])
        agents.take_leases(HOLDER, 1, [_lease()])

        agents.take_leases(HOLDER, 2, [])
        assert row.stop_due_at is None

        agents.take_leases("code", 2, [])
        assert row.stop_due_at is not None

    def test_it_is_cleared_as_one_comes_that_keeps_it_running(
        self, session: Session, agents: Agents, row: Environment
    ) -> None:
        row.stop_due_at = datetime.now(UTC)
        session.flush()
        lease = _lease(strength=RESERVED)
        agents.take_leases(HOLDER, 1, [lease])
        assert row.stop_due_at is not None

        agents.take_leases(HOLDER, 2, [lease._replace(strength=KEPT_RUNNING)])

        assert row.stop_due_at is None

    def test_one_that_stands_stays_where_nothing_kept_it_running(
        self, session: Session, agents: Agents, row: Environment
    ) -> None:
        """As where a start that was stopped is made again in a paused project."""
        due = row.stop_due_at = datetime.now(UTC) - timedelta(minutes=1)
        session.flush()
        lease = _lease(strength=RESERVED)
        agents.take_leases(HOLDER, 1, [lease])

        agents.take_leases(HOLDER, 2, [lease._replace(strength=KEPT_IDLE)])
        agents.take_leases(HOLDER, 3, [])

        assert row.stop_due_at == due

    def test_one_that_pilot_did_not_start_has_none(
        self, session: Session, agents: Agents, row: Environment
    ) -> None:
        row.server_started_at = None
        session.flush()
        agents.take_leases(HOLDER, 1, [_lease()])

        agents.take_leases(HOLDER, 2, [])

        assert row.stop_due_at is None


class TestAnEnvironmentThatAgentsHasNoneOf:
    def test_its_lease_is_left_out_and_the_others_are_taken(
        self, session: Session, agents: Agents
    ) -> None:
        nowhere, there = _lease("example-hand-made", held_for="store"), _lease()

        with listening("app.agents.lease_rows") as log:
            answer = agents.take_leases(HOLDER, 1, [nowhere, there])

        assert answer.taken
        assert answer.left_out == {nowhere.id}
        assert answer.leases == {there.id: "env-a"}
        assert _held(session) == {there.id}
        assert log.matching(
            f"The lease {nowhere.id} of garden is left out: Agents has no"
            " environment example-hand-made"
        )

    def test_it_is_taken_with_the_next_list_once_agents_has_it(
        self, session: Session, agents: Agents
    ) -> None:
        lease = _lease("example-hand-made")
        agents.take_leases(HOLDER, 1, [lease])
        agents.put_environment("example-hand-made", "The store")

        assert agents.take_leases(HOLDER, 2, [lease]).leases == {
            lease.id: "example-hand-made"
        }

    def test_a_lease_that_moves_there_is_on_the_old_one_no_more(
        self, session: Session, agents: Agents
    ) -> None:
        lease = _lease()
        agents.take_leases(HOLDER, 1, [lease])

        moved = lease._replace(environment_id="example-hand-made")
        assert agents.take_leases(HOLDER, 2, [moved]).left_out == {lease.id}

        assert leases(session) == []


class TestAtOnce:
    @pytest.fixture
    def container(self, committed_app: Flask) -> ServiceContainer:
        container: ServiceContainer = committed_app.container
        with scoped_session(container) as db:
            db.add_all(environment_rows("env-a", "Example-1"))
        return container

    def test_two_first_lists_are_taken_one_behind_the_other(
        self, container: ServiceContainer
    ) -> None:
        old, new = _lease(), _lease()
        agents: Agents = container.agents()
        with container.session_maker()() as other:
            other.add(LeaseHolder(name=HOLDER, last_list=9))
            other.flush()
            other.add(Lease(holder=HOLDER, **new._asdict()))
            other.flush()
            late = in_thread(lambda: agents.take_leases(HOLDER, 8, [old]))
            wait_until(lambda: lock_waits(container) == 1, "the older one waiting")
            other.commit()

        assert not late.result().taken
        with scoped_session(container) as db:
            assert _held(db) == {new.id}

    def test_a_list_that_names_an_environment_waits_for_whoever_has_it(
        self, container: ServiceContainer
    ) -> None:
        """As a start takes it."""
        agents: Agents = container.agents()
        lease = _lease()
        with container.session_maker()() as start:
            lock_environment(start, "env-a")
            listed = in_thread(lambda: agents.take_leases(HOLDER, 1, [lease]))
            wait_until(lambda: lock_waits(container) == 1, "the list waiting")
            with scoped_session(container) as db:
                assert leases(db) == []

        assert listed.result().taken

    def test_a_list_has_no_lease_locked_while_it_waits_for_an_environment(
        self, container: ServiceContainer
    ) -> None:
        """Whoever has the environment goes on to the lease of the holder's that it gives
        it to. Were the two locked the other way about, both would wait for good."""
        agents: Agents = container.agents()
        waiting = _lease(None, repo="example/Example")
        agents.take_leases(HOLDER, 1, [waiting])
        with container.session_maker()() as start:
            lock_environment(start, "env-a")
            listed = in_thread(
                lambda: agents.take_leases(HOLDER, 2, [waiting, _lease()])
            )
            wait_until(lambda: lock_waits(container) == 1, "the list waiting")

            assert start.scalars(select(Lease).with_for_update(nowait=True)).one()

        assert listed.result().taken

    def test_a_list_with_nothing_new_waits_for_nobody(
        self, container: ServiceContainer
    ) -> None:
        agents: Agents = container.agents()
        lease = _lease()
        agents.take_leases(HOLDER, 1, [lease])

        with container.session_maker()() as start:
            lock_environment(start, "env-a")
            listed = in_thread(
                lambda: agents.take_leases(HOLDER, 2, [lease, _lease(None)])
            )
            assert listed.result().taken

    def test_a_list_that_changes_what_an_environment_is_kept_for_waits_for_it(
        self, container: ServiceContainer
    ) -> None:
        """Whoever has it decided by the lease as it was, and may be stopping it."""
        agents: Agents = container.agents()
        lease = _lease(strength=RESERVED)
        agents.take_leases(HOLDER, 1, [lease])

        with container.session_maker()() as stop:
            lock_environment(stop, "env-a")
            listed = in_thread(
                lambda: agents.take_leases(
                    HOLDER, 2, [lease._replace(strength=KEPT_RUNNING)]
                )
            )
            wait_until(lambda: lock_waits(container) == 1, "the list waiting")

        assert listed.result().taken

    def test_a_list_that_was_held_up_leaves_what_a_take_gave_meanwhile(
        self, container: ServiceContainer
    ) -> None:
        """It was read before the start took its environment, and comes in while that is
        not committed yet."""
        agents: Agents = container.agents()
        with scoped_session(container) as db:
            pool_environment(db, "env-pool")
        lease = _lease(None, repo=REPO)
        agents.take_leases(HOLDER, 1, [lease])
        with container.session_maker()() as start:
            taken = container.environment_pool().take(start, REPO, lease.id)
            assert taken is not None
            listed = in_thread(
                lambda: agents.take_leases(HOLDER, 2, [lease, _lease("env-a")])
            )
            wait_until(lambda: lock_waits(container) == 1, "the list waiting")
            start.commit()

        assert listed.result().leases[lease.id] == "env-pool"
        with scoped_session(container) as db:
            [kept] = [row for row in leases(db) if row.id == lease.id]
            assert kept.environment_id == "env-pool"
