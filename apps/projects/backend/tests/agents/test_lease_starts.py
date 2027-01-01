"""The start of what a lease is for, in its two calls: which environment the lease is given,
and whether its tree is made afresh as that is brought up (F143.1; DB 239 to 242).

The rule that protects the most: an environment that a lease is on by name is never renamed
or reset, and one that another lease is on is never given away."""

import uuid
from collections.abc import Callable
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.calls import (
    GONE,
    Agents,
    EnvironmentStartFailed,
    LeaseUnknown,
    ListedLease,
)
from app.agents.controller_shapes import ControllerEnvironment
from app.agents.environment_pool import EnvironmentPool
from app.agents.models import Environment, Lease
from app.services.container import ServiceContainer
from app.services.controller_problems import ControllerProblem
from tests.support.environments import (
    ENV,
    REPO,
    add_agents_environment,
    environment_row,
    pool_environment,
)
from tests.support.fake_controller import ControllerClient, ServedFakeController
from tests.support.leases import ANOTHER_APP, leased, waiting_lease

NAME = "camp"
TRY, NEXT_TRY = "41.0.0", "42.0.0"

SETTLES = f"GET /environments/{ENV}?wait=settled&waitMs=3600000"


@pytest.fixture
def agents(
    container: ServiceContainer,
    controller_client: ControllerClient,
    fake_controller: ServedFakeController,
) -> Agents:
    agents: Agents = container.agents()
    return agents


@pytest.fixture
def lease(session: Session) -> Lease:
    """A lease that waits for an environment, which is to be named."""
    lease = waiting_lease(session)
    lease.environment_name = NAME
    session.flush()
    return lease


@pytest.fixture
def free(session: Session, fake_controller: ServedFakeController) -> str:
    """A free environment, stopped."""
    fake_controller.add_environment(ENV, repo=REPO, status="stopped")
    pool_environment(session)
    return ENV


def _acts(fake: ServedFakeController, env_id: str = ENV) -> list[str]:
    """What KubeCoder was asked to do to the environment, and to wait for."""
    told = [call for call in fake.calls if f"/environments/{env_id}" in call]
    fake.calls.clear()
    return [
        call.rsplit("/", 1)[1] if call.startswith("POST") else call for call in told
    ]


def _brought_up(agents: Agents, lease: Lease, afresh_for: str) -> str:
    """The start of the lease's try, both calls; its environment."""
    given = agents.give_environment(lease.id, afresh_for=afresh_for)
    env_id = given.answer.environment.id
    agents.bring_up_environment(env_id, lease.id, afresh_for=afresh_for)
    return env_id


class TestItsEnvironment:
    def test_a_free_one_is_its_own_named_and_still_to_be_reset(
        self,
        agents: Agents,
        fake_controller: ServedFakeController,
        session: Session,
        lease: Lease,
        free: str,
    ) -> None:
        given = agents.give_environment(lease.id, afresh_for=TRY)

        assert (given.answer.environment.id, given.answer.environment.name) == (
            free,
            NAME,
        )
        assert not given.is_fresh
        assert [each.held_for for each in given.answer.leases] == [lease.held_for]
        assert (lease.environment_id, lease.fresh_for) == (free, None)
        row = environment_row(session)
        # Claimed, so that the timer has it if the start ends here.
        assert row is not None and row.server_started_at is not None
        assert _acts(fake_controller) == ["rename"]

    def test_with_none_free_it_is_created_and_needs_no_reset(
        self,
        agents: Agents,
        fake_controller: ServedFakeController,
        session: Session,
        lease: Lease,
    ) -> None:
        given = agents.give_environment(lease.id, afresh_for=TRY)

        env_id = given.answer.environment.id
        assert given.is_fresh and given.answer.environment.name == NAME
        assert (lease.environment_id, lease.fresh_for) == (env_id, TRY)
        row = environment_row(session, env_id)
        assert row is not None and row.pooled
        assert fake_controller.calls == ["POST /environments"]

    def test_asked_again_it_is_the_same_one(
        self,
        agents: Agents,
        fake_controller: ServedFakeController,
        session: Session,
        lease: Lease,
    ) -> None:
        """Nothing of what was saved is done again, for the one created; and another that
        is free by now isn't given in its place."""
        first = agents.give_environment(lease.id, afresh_for=TRY)
        pool_environment(session, "env-free-by-now")
        fake_controller.calls.clear()

        again = agents.give_environment(lease.id, afresh_for=TRY)

        assert again == first
        assert fake_controller.calls == []

    def test_one_that_is_still_to_be_reset_is_named_again(
        self,
        agents: Agents,
        fake_controller: ServedFakeController,
        lease: Lease,
        free: str,
    ) -> None:
        """Its name may be what had no answer."""
        agents.give_environment(lease.id, afresh_for=TRY)

        again = agents.give_environment(lease.id, afresh_for=TRY)

        assert again.answer.environment.id == free and not again.is_fresh
        assert _acts(fake_controller) == ["rename", "rename"]

    def test_for_another_try_it_is_its_own_and_to_be_reset_again(
        self, agents: Agents, session: Session, lease: Lease
    ) -> None:
        env_id = _brought_up(agents, lease, TRY)
        row = environment_row(session, env_id)
        assert row is not None
        # The timer stopped it meanwhile, which ended its claim.
        row.server_started_at = row.started_pod_at = None
        session.flush()

        given = agents.give_environment(lease.id, afresh_for=NEXT_TRY)

        assert given.answer.environment.id == env_id and not given.is_fresh
        row = environment_row(session, env_id)
        assert row is not None and row.server_started_at is not None

    @pytest.mark.parametrize("leaving", ["deleting", GONE])
    def test_one_that_is_leaving_is_replaced(
        self,
        agents: Agents,
        fake_controller: ServedFakeController,
        session: Session,
        lease: Lease,
        leaving: str,
    ) -> None:
        """Also for the try that it was made for."""
        left = _brought_up(agents, lease, TRY)
        row = environment_row(session, left)
        assert row is not None
        row.last_state = leaving
        fake_controller.add_environment(ENV, repo=REPO, status="stopped")
        pool_environment(session)

        given = agents.give_environment(lease.id, afresh_for=TRY)

        assert (given.answer.environment.id, given.is_fresh) == (ENV, False)
        assert lease.environment_id == ENV

    def test_one_that_another_lease_is_on_is_not_given(
        self, agents: Agents, session: Session, lease: Lease, free: str
    ) -> None:
        leased(session, free)

        given = agents.give_environment(lease.id, afresh_for=TRY)

        assert given.answer.environment.id != free

    def test_a_lease_that_agents_has_none_of_gets_none(
        self, agents: Agents, fake_controller: ServedFakeController, free: str
    ) -> None:
        with pytest.raises(LeaseUnknown) as raised:
            agents.give_environment(uuid.uuid4(), afresh_for=TRY)

        assert raised.value.made is None
        assert fake_controller.calls == []

    def test_a_name_that_is_refused_is_the_controllers_problem(
        self,
        agents: Agents,
        fake_controller: ServedFakeController,
        lease: Lease,
        free: str,
    ) -> None:
        fake_controller.set_status(free, "deleting")

        with pytest.raises(ControllerProblem, match="409 conflict"):
            agents.give_environment(lease.id, afresh_for=TRY)


class TestWhileItIsCreated:
    """What another process does before the controller has answered."""

    @pytest.fixture
    def meanwhile(
        self, container: ServiceContainer, monkeypatch: pytest.MonkeyPatch
    ) -> Callable[[Callable[[], None]], None]:
        def once(act: Callable[[], None]) -> None:
            pool: EnvironmentPool = container.environment_pool()
            create = pool.create
            pending = [act]

            def created(
                repo: str, slug: str | None, lease_id: uuid.UUID
            ) -> ControllerEnvironment:
                if pending:
                    pending.pop()()
                return create(repo, slug, lease_id)

            monkeypatch.setattr(pool, "create", created)

        return once

    def test_a_lease_that_went_leaves_what_was_created_to_nobody(
        self,
        agents: Agents,
        fake_controller: ServedFakeController,
        session: Session,
        lease: Lease,
        meanwhile: Callable[[Callable[[], None]], None],
    ) -> None:
        def goes() -> None:
            session.delete(lease)
            session.flush()

        meanwhile(goes)

        with pytest.raises(LeaseUnknown) as raised:
            agents.give_environment(lease.id, afresh_for=TRY)

        made = raised.value.made
        assert made is not None
        row = environment_row(session, made)
        assert row is not None and row.pooled and row.server_started_at is not None
        assert fake_controller.environment(made).status == "running"

    def test_one_that_was_given_another_keeps_that_and_this_one_is_stopped(
        self,
        agents: Agents,
        fake_controller: ServedFakeController,
        session: Session,
        lease: Lease,
        meanwhile: Callable[[Callable[[], None]], None],
    ) -> None:
        first: list[str] = []
        meanwhile(
            lambda: first.append(
                agents.give_environment(lease.id, afresh_for=TRY).answer.environment.id
            )
        )

        given = agents.give_environment(lease.id, afresh_for=TRY)

        assert given.is_fresh and [given.answer.environment.id] == first
        assert lease.environment_id == first[0]
        [other] = session.scalars(
            select(Environment.id).where(Environment.id != first[0])
        )
        assert fake_controller.environment(other).status == "stopped"


class TestBringItUp:
    def test_one_given_afresh_is_stopped_and_reset_once(
        self,
        agents: Agents,
        fake_controller: ServedFakeController,
        session: Session,
        lease: Lease,
        free: str,
    ) -> None:
        agents.give_environment(lease.id, afresh_for=TRY)
        fake_controller.calls.clear()

        up = agents.bring_up_environment(free, lease.id, afresh_for=TRY)

        assert up.environment.id == free
        assert _acts(fake_controller) == ["stop", "reset", SETTLES]
        assert lease.fresh_for == TRY
        row = environment_row(session)
        assert row is not None
        assert row.started_pod_at == fake_controller.environment(free).pod_started_at

        agents.bring_up_environment(free, lease.id, afresh_for=TRY)

        assert fake_controller.environment(free).resets == 1

    def test_one_that_is_coming_up_for_it_is_waited_for_alone(
        self,
        agents: Agents,
        fake_controller: ServedFakeController,
        lease: Lease,
    ) -> None:
        given = agents.give_environment(lease.id, afresh_for=TRY)
        env_id = given.answer.environment.id
        fake_controller.calls.clear()

        agents.bring_up_environment(env_id, lease.id, afresh_for=TRY)

        assert fake_controller.calls == [SETTLES.replace(ENV, env_id)]

    def test_for_another_try_it_is_reset_again(
        self, agents: Agents, fake_controller: ServedFakeController, lease: Lease
    ) -> None:
        env_id = _brought_up(agents, lease, TRY)

        assert _brought_up(agents, lease, NEXT_TRY) == env_id

        assert fake_controller.environment(env_id).resets == 1
        assert lease.fresh_for == NEXT_TRY

    def test_a_reset_that_is_refused_is_still_to_be_made(
        self,
        agents: Agents,
        fake_controller: ServedFakeController,
        lease: Lease,
        free: str,
    ) -> None:
        fake_controller.capped(free)
        agents.give_environment(lease.id, afresh_for=TRY)

        with pytest.raises(EnvironmentStartFailed, match="refused its reset"):
            agents.bring_up_environment(free, lease.id, afresh_for=TRY)

        assert lease.fresh_for is None
        assert not agents.give_environment(lease.id, afresh_for=TRY).is_fresh

    @pytest.mark.parametrize("afresh_for", [None, TRY])
    def test_one_that_it_is_on_by_name_is_started_as_it_stands(
        self,
        agents: Agents,
        fake_controller: ServedFakeController,
        session: Session,
        afresh_for: str | None,
    ) -> None:
        """Never reset, though it were asked for afresh."""
        fake_controller.add_environment(ENV, status="stopped")
        add_agents_environment(session, ENV, "Camp", last_state="stopped")
        by_name = leased(session)

        agents.bring_up_environment(ENV, by_name.id, afresh_for=afresh_for)

        assert fake_controller.calls == [f"POST /environments/{ENV}/start", SETTLES]
        row = environment_row(session)
        assert row is not None and row.server_started_at is not None
        assert by_name.fresh_for is None

    def test_one_that_somebody_runs_is_not_claimed(
        self, agents: Agents, fake_controller: ServedFakeController, session: Session
    ) -> None:
        fake_controller.add_environment(ENV, status="running")
        add_agents_environment(session, ENV, "Camp", last_state="running")

        agents.bring_up_environment(ENV, leased(session).id)

        row = environment_row(session)
        assert row is not None and row.server_started_at is None

    def test_under_a_lease_that_is_not_there_nothing_is_asked(
        self, agents: Agents, fake_controller: ServedFakeController, session: Session
    ) -> None:
        fake_controller.add_environment(ENV, status="stopped")
        add_agents_environment(session, ENV, "Camp", last_state="stopped")
        add_agents_environment(session, "env-b", "Lake", last_state="stopped")
        elsewhere = leased(session, "env-b")

        for lease_id in (uuid.uuid4(), elsewhere.id):
            with pytest.raises(LeaseUnknown):
                agents.bring_up_environment(ENV, lease_id)

        assert fake_controller.calls == []

    def test_with_no_lease_for_it_it_is_started(
        self, agents: Agents, fake_controller: ServedFakeController, session: Session
    ) -> None:
        """A session's in what was the store once."""
        fake_controller.add_environment(ENV, status="stopped")
        add_agents_environment(session, ENV, "Camp", last_state="stopped")

        agents.bring_up_environment(ENV, None)

        assert fake_controller.environment(ENV).status == "running"


class TestLeftBehind:
    """An environment that was created for a start which moved on."""

    @pytest.fixture
    def made(
        self, agents: Agents, session: Session, fake_controller: ServedFakeController
    ) -> str:
        """Created for a lease that has gone since."""
        gone = waiting_lease(session)
        env_id = agents.give_environment(gone.id, afresh_for=TRY).answer.environment.id
        session.delete(gone)
        session.flush()
        fake_controller.calls.clear()
        return env_id

    def test_it_is_stopped_at_once(
        self, agents: Agents, fake_controller: ServedFakeController, made: str
    ) -> None:
        agents.leave_environment(made)
        agents.leave_environment(made)

        assert fake_controller.environment(made).status == "stopped"

    def test_the_next_lease_of_the_same_start_has_it_as_if_made_for_it(
        self,
        agents: Agents,
        fake_controller: ServedFakeController,
        lease: Lease,
        made: str,
    ) -> None:
        agents.leave_environment(made, lease.id, afresh_for=NEXT_TRY)

        given = agents.give_environment(lease.id, afresh_for=NEXT_TRY)
        assert (given.answer.environment.id, given.is_fresh) == (made, True)
        assert fake_controller.calls == []

    def test_the_lease_that_has_it_still_has_it_for_its_next_try(
        self, agents: Agents, fake_controller: ServedFakeController, lease: Lease
    ) -> None:
        """No list came between the Stop and the Resume."""
        made = agents.give_environment(lease.id, afresh_for=TRY).answer.environment.id

        agents.leave_environment(made, lease.id, afresh_for=NEXT_TRY)

        assert agents.give_environment(lease.id, afresh_for=NEXT_TRY).is_fresh
        assert fake_controller.calls == ["POST /environments"]

    def test_one_that_somebody_has_by_now_is_left_to_them(
        self,
        agents: Agents,
        fake_controller: ServedFakeController,
        session: Session,
        lease: Lease,
        made: str,
    ) -> None:
        other = leased(session, made)

        agents.leave_environment(made, lease.id, afresh_for=TRY)

        assert other.environment_id == made and lease.environment_id is None
        assert fake_controller.calls == []


class TestTheListsBeside:
    """What the holder's list has of a lease that Agents gave its environment."""

    def _listed(self, lease: Lease, env_id: str | None) -> ListedLease:
        return ListedLease(
            id=lease.id,
            held_for=lease.held_for,
            reason=lease.reason,
            strength=lease.strength,
            since=lease.since,
            environment_id=env_id,
            repo=lease.repo,
            environment_name=lease.environment_name,
        )

    def test_one_that_has_none_yet_takes_nothing_away(
        self, agents: Agents, session: Session, lease: Lease
    ) -> None:
        env_id = agents.give_environment(lease.id, afresh_for=TRY).answer.environment.id

        agents.take_leases(ANOTHER_APP, 2, [self._listed(lease, None)])

        session.refresh(lease)
        assert (lease.environment_id, lease.fresh_for) == (env_id, TRY)

    def test_an_environment_that_it_lets_go_takes_its_try_along(
        self, agents: Agents, session: Session, lease: Lease
    ) -> None:
        env_id = agents.give_environment(lease.id, afresh_for=TRY).answer.environment.id
        row = environment_row(session, env_id)
        assert row is not None
        row.last_state = GONE
        session.flush()

        agents.take_leases(ANOTHER_APP, 2, [self._listed(lease, None)])

        session.refresh(lease)
        assert (lease.environment_id, lease.fresh_for) == (None, None)

    def test_one_whose_reset_never_came_has_its_deadline_once_its_lease_goes(
        self, agents: Agents, session: Session, lease: Lease, free: str
    ) -> None:
        agents.give_environment(lease.id, afresh_for=TRY)
        row = environment_row(session)
        assert row is not None and row.stop_due_at is None

        agents.take_leases(ANOTHER_APP, 2, [])

        row = environment_row(session)
        assert row is not None and row.stop_due_at is not None
        assert row.stop_due_at > datetime.now(UTC) + timedelta(minutes=29)
