"""What an app does with an environment that it runs itself (F170.3, F172.2): it is created
under a lease once and no second time, and closed for starts only to whoever asks for one
under a lease."""

import uuid
from datetime import UTC, datetime

import pytest
from sqlalchemy.orm import Session

from app.agents.calls import (
    GONE,
    Agents,
    EnvironmentAnswer,
    EnvironmentClosed,
    EnvironmentStartFailed,
    LeaseStrength,
    LeaseUnknown,
    ListedLease,
)
from app.agents.models import Environment, Lease
from app.services.container import ServiceContainer
from app.services.controller_problems import (
    ControllerProblem,
    ControllerProblemType,
    ControllerUnreachable,
)
from tests.support.environments import (
    ENV,
    REPO,
    add_agents_environment,
    claim_of,
    environment_row,
    reported_environment,
)
from tests.support.fake_controller import ControllerClient, ServedFakeController
from tests.support.leases import ANOTHER_APP, leased, leased_as, leases, waiting_lease

NAME = "garden-shed"
OTHER = "env-b"
WORDS = "The garden is being dug over"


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
    """A lease that an environment is to be created under."""
    return leased(session, None)


@pytest.fixture
def env(session: Session, fake_controller: ServedFakeController) -> Environment:
    """An environment with a lease on it by name, running since before Pilot knew it."""
    fake_controller.add_environment(ENV, repo=REPO, status="running")
    row = add_agents_environment(session, ENV, ENV, last_state="running")
    leased(session, ENV)
    return row


def _row(session: Session, env_id: str = ENV) -> Environment:
    row = environment_row(session, env_id)
    assert row is not None
    return row


def _creates(fake: ServedFakeController) -> int:
    return fake.calls.count("POST /environments")


def _listed(lease: Lease, env_id: str | None) -> ListedLease:
    """The lease as its holder's list has it."""
    return ListedLease(
        id=lease.id,
        held_for=lease.held_for,
        reason=lease.reason,
        strength=lease.strength,
        since=lease.since,
        environment_id=env_id,
    )


class TestCreate:
    def test_it_is_the_leases_from_its_create_on_and_pilots_own(
        self,
        agents: Agents,
        fake_controller: ServedFakeController,
        session: Session,
        lease: Lease,
    ) -> None:
        created = agents.create_for_holder(lease.id, REPO, NAME)

        assert (created.environment.name, created.environment.repo) == (NAME, REPO)
        assert [each.held_for for each in created.leases] == [lease.held_for]
        row = _row(session, created.environment.id)
        assert (row.pooled, row.repo) == (False, REPO)
        assert row.server_created_at is not None and row.server_started_at is not None
        # Nothing waited for its bring-up.
        assert fake_controller.calls == ["POST /environments"]

    def test_asked_again_it_is_the_same_one(
        self,
        agents: Agents,
        fake_controller: ServedFakeController,
        lease: Lease,
    ) -> None:
        first = agents.create_for_holder(lease.id, REPO, NAME)

        again = agents.create_for_holder(lease.id, REPO, NAME)

        assert again.environment.id == first.environment.id
        assert _creates(fake_controller) == 1

    @pytest.mark.parametrize("leaving", ["deleting", GONE])
    def test_one_that_is_leaving_is_replaced(
        self,
        agents: Agents,
        fake_controller: ServedFakeController,
        session: Session,
        lease: Lease,
        leaving: str,
    ) -> None:
        lost = agents.create_for_holder(lease.id, REPO, NAME).environment.id
        fake_controller.remove_environment(lost)
        _row(session, lost).last_state = leaving
        session.flush()

        created = agents.create_for_holder(lease.id, REPO, NAME).environment.id

        assert created != lost
        assert leased_as(session, created) == [LeaseStrength.KEPT_RUNNING]

    def test_under_a_lease_that_is_not_there_nothing_is_created(
        self, agents: Agents, fake_controller: ServedFakeController
    ) -> None:
        with pytest.raises(LeaseUnknown):
            agents.create_for_holder(uuid.uuid4(), REPO, NAME)

        assert fake_controller.calls == []

    def test_a_name_that_the_fleet_holds_is_the_controllers_refusal(
        self,
        agents: Agents,
        fake_controller: ServedFakeController,
        session: Session,
        lease: Lease,
    ) -> None:
        """Never a second name: it is not one of the pool."""
        fake_controller.add_environment(OTHER, name=NAME)

        with pytest.raises(ControllerProblem) as raised:
            agents.create_for_holder(lease.id, REPO, NAME)

        assert raised.value.problem_type is ControllerProblemType.NAME_CONFLICT
        assert _creates(fake_controller) == 1
        session.refresh(lease)
        assert lease.environment_id is None

    def test_a_lease_that_went_meanwhile_leaves_it_to_its_caller(
        self,
        agents: Agents,
        container: ServiceContainer,
        fake_controller: ServedFakeController,
        session: Session,
        lease: Lease,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        client = container.controller_environments()
        create = client.create_environment

        def created(*args: str) -> object:
            made = create(*args)
            agents.take_leases(ANOTHER_APP, 2, [])
            return made

        monkeypatch.setattr(client, "create_environment", created)

        answer = agents.create_for_holder(lease.id, REPO, NAME)

        assert answer.leases == ()
        assert _row(session, answer.environment.id).server_created_at is not None

    def test_a_list_that_has_none_for_it_yet_leaves_it_there(
        self, agents: Agents, session: Session, lease: Lease
    ) -> None:
        """One that was under way as it was created."""
        created = agents.create_for_holder(lease.id, REPO, NAME).environment.id
        listed = _listed(lease, None)

        answer = agents.take_leases(ANOTHER_APP, 2, [listed])

        assert answer.leases == {lease.id: created}
        # Once that is gone, the list is gone by.
        _row(session, created).last_state = GONE
        session.flush()
        assert agents.take_leases(ANOTHER_APP, 3, [listed]).leases == {lease.id: None}

    def test_its_bring_up_is_waited_for_and_the_claim_has_its_pod(
        self,
        agents: Agents,
        fake_controller: ServedFakeController,
        session: Session,
        lease: Lease,
    ) -> None:
        env_id = agents.create_for_holder(lease.id, REPO, NAME).environment.id
        fake_controller.calls.clear()

        agents.wait_until_up(env_id)

        assert fake_controller.calls == [
            f"GET /environments/{env_id}?wait=settled&waitMs=3600000"
        ]
        pod = fake_controller.environment(env_id).pod_started_at
        row = _row(session, env_id)
        # Its lease keeps it running, so that no deadline is set.
        assert (row.started_pod_at, row.stop_due_at) == (pod, None)

    def test_one_that_came_to_rest_otherwise_is_its_failure(
        self, agents: Agents, fake_controller: ServedFakeController, lease: Lease
    ) -> None:
        fake_controller.settle_creates("error")
        env_id = agents.create_for_holder(lease.id, REPO, NAME).environment.id

        with pytest.raises(EnvironmentStartFailed, match="it settled error"):
            agents.wait_until_up(env_id)


@pytest.mark.usefixtures("env")
class TestResetRestartAndStop:
    def test_a_reset_stops_it_first_and_ends_with_it_up(
        self, agents: Agents, fake_controller: ServedFakeController, session: Session
    ) -> None:
        answer = agents.reset_for_holder(ENV)

        assert answer.environment.id == ENV and len(answer.leases) == 1
        made = fake_controller.environment(ENV)
        assert (made.status, made.resets) == ("running", 1)
        row = _row(session)
        assert row.server_started_at is not None
        assert row.started_pod_at == made.pod_started_at

    def test_a_restart_ends_with_a_new_pod(
        self, agents: Agents, fake_controller: ServedFakeController
    ) -> None:
        old = fake_controller.environment(ENV).pod_started_at

        assert agents.restart_for_holder(ENV).environment.id == ENV

        made = fake_controller.environment(ENV)
        assert made.status == "running" and made.resets == 0
        assert old is not None and made.pod_started_at is not None
        assert made.pod_started_at > old

    def test_a_restart_of_one_that_does_not_run_is_the_controllers_refusal(
        self, agents: Agents, fake_controller: ServedFakeController
    ) -> None:
        fake_controller.set_status(ENV, "stopped")

        with pytest.raises(ControllerProblem) as raised:
            agents.restart_for_holder(ENV)

        assert raised.value.problem_type is ControllerProblemType.CONFLICT

    def test_a_stop_ends_pilots_claim(
        self, agents: Agents, fake_controller: ServedFakeController, session: Session
    ) -> None:
        _row(session).server_started_at = datetime.now(UTC)
        session.flush()

        answer = agents.stop_for_holder(ENV)

        assert answer is not None and answer.environment.id == ENV
        assert fake_controller.environment(ENV).status == "stopped"
        assert claim_of(_row(session)) == (None, None, None)

    def test_a_stop_of_one_that_the_controller_has_none_of_ends_the_claim_too(
        self, agents: Agents, fake_controller: ServedFakeController, session: Session
    ) -> None:
        _row(session).server_started_at = datetime.now(UTC)
        session.flush()
        fake_controller.remove_environment(ENV)

        assert agents.stop_for_holder(ENV) is None

        assert claim_of(_row(session)) == (None, None, None)

    def test_kubecoders_silence_at_a_stop_leaves_the_claim(
        self, agents: Agents, fake_controller: ServedFakeController, session: Session
    ) -> None:
        _row(session).server_started_at = datetime.now(UTC)
        session.flush()
        fake_controller.outage()

        with pytest.raises(ControllerUnreachable):
            agents.stop_for_holder(ENV)

        assert _row(session).server_started_at is not None


class TestClosedForStarts:
    @pytest.fixture
    def on_it(self, session: Session, env: Environment) -> Lease:
        [lease] = leases(session)
        return lease

    def test_a_start_under_a_lease_is_refused_in_the_words_it_was_closed_with(
        self, agents: Agents, fake_controller: ServedFakeController, on_it: Lease
    ) -> None:
        agents.close_for_starts(ENV, WORDS)

        with pytest.raises(EnvironmentClosed) as refused:
            agents.bring_up_environment(ENV, on_it.id)

        assert refused.value.words == WORDS
        assert fake_controller.calls == []

    def test_so_is_one_from_the_pool_that_is_still_to_be_reset(
        self,
        agents: Agents,
        fake_controller: ServedFakeController,
        session: Session,
    ) -> None:
        lease = waiting_lease(session)
        given = agents.give_environment(lease.id, afresh_for="1.0.0")
        env_id = given.answer.environment.id
        agents.close_for_starts(env_id, WORDS)
        fake_controller.calls.clear()

        with pytest.raises(EnvironmentClosed):
            agents.bring_up_environment(env_id, lease.id, afresh_for="2.0.0")

        assert fake_controller.calls == []

    @pytest.mark.usefixtures("env")
    def test_who_closed_it_goes_on_and_so_does_a_start_with_no_lease_and_a_persons(
        self, agents: Agents, fake_controller: ServedFakeController
    ) -> None:
        agents.close_for_starts(ENV, WORDS)

        agents.reset_for_holder(ENV)
        agents.restart_for_holder(ENV)
        fake_controller.set_status(ENV, "stopped")
        agents.bring_up_environment(ENV, None)
        fake_controller.set_status(ENV, "stopped")
        agents.bring_up_for_person(ENV)

        assert fake_controller.environment(ENV).status == "running"

    def test_once_it_is_open_again_it_is_started(
        self, agents: Agents, fake_controller: ServedFakeController, on_it: Lease
    ) -> None:
        agents.close_for_starts(ENV, WORDS)
        agents.open_for_starts(ENV)
        fake_controller.set_status(ENV, "stopped")

        agents.bring_up_environment(ENV, on_it.id)

        assert fake_controller.environment(ENV).status == "running"

    @pytest.mark.usefixtures("env")
    def test_closed_or_opened_again_it_stays_as_it_is(
        self, agents: Agents, session: Session
    ) -> None:
        def stands() -> tuple[datetime | None, str | None]:
            row = _row(session)
            return row.closed_for_starts_at, row.closed_for_starts_words

        agents.close_for_starts(ENV, WORDS)
        closed = stands()
        answer = agents.close_for_starts(ENV, WORDS)
        assert answer is not None and answer.environment.id == ENV
        assert stands() == closed
        assert closed[0] is not None and closed[1] == WORDS

        agents.open_for_starts(ENV)
        agents.open_for_starts(ENV)
        assert stands() == (None, None)

    def test_one_that_agents_has_none_of_is_neither(self, agents: Agents) -> None:
        answers: list[EnvironmentAnswer | None] = [
            agents.close_for_starts("env-unknown", WORDS),
            agents.open_for_starts("env-unknown"),
        ]

        assert answers == [None, None]


class TestMoveEverything:
    def test_every_lease_goes_whoever_holds_it_and_the_other_ones_stay(
        self, agents: Agents, session: Session
    ) -> None:
        for env_id in (ENV, OTHER, "env-c"):
            add_agents_environment(session, env_id, env_id)
        kept, reserved = LeaseStrength.KEPT_RUNNING, LeaseStrength.RESERVED
        leased(session, ENV, kept)
        leased(session, ENV, reserved)
        elsewhere = leased(session, "env-c", reserved)

        moved = agents.move_everything(ENV, OTHER)

        assert moved.environment.id == OTHER
        assert [lease.strength for lease in moved.leases] == [kept, reserved]
        assert leased_as(session, ENV) == []
        session.refresh(elsewhere)
        assert elsewhere.environment_id == "env-c"
        # Made again it moves nothing more.
        assert agents.move_everything(ENV, OTHER).leases == moved.leases

    def test_a_deadline_is_set_where_the_last_went_and_cleared_where_it_came(
        self, agents: Agents, session: Session
    ) -> None:
        left, taken = (reported_environment(session, env_id) for env_id in (ENV, OTHER))
        taken.stop_due_at = datetime.now(UTC)
        leased(session, ENV)

        agents.move_everything(ENV, OTHER)

        for row in (left, taken):
            session.refresh(row)
        assert left.stop_due_at is not None
        assert taken.stop_due_at is None

    def test_the_try_that_a_tree_was_made_for_stays_behind(
        self, agents: Agents, session: Session
    ) -> None:
        for env_id in (ENV, OTHER):
            add_agents_environment(session, env_id, env_id)
        lease = leased(session, ENV, repo=REPO)
        lease.fresh_for = "1.0.0"
        session.flush()

        agents.move_everything(ENV, OTHER)

        session.refresh(lease)
        assert (lease.environment_id, lease.fresh_for) == (OTHER, None)


class TestStaleImages:
    def test_it_names_what_carries_each_and_none_that_was_not_checked(
        self, agents: Agents, fake_controller: ServedFakeController
    ) -> None:
        fake_controller.add_environment(ENV, status="running")
        fake_controller.image_drift(
            ENV,
            stale=[
                {"kind": "container", "name": "dev", "image": "registry.example/dev:1"}
            ],
            unchecked=[
                {"kind": "container", "name": "sync", "image": "registry.example/s:1"}
            ],
        )

        assert agents.stale_images(ENV) == ("dev",)

    def test_of_one_that_the_controller_has_none_of_it_is_its_refusal(
        self, agents: Agents
    ) -> None:
        with pytest.raises(ControllerProblem) as raised:
            agents.stale_images("env-unknown")

        assert raised.value.problem_type is ControllerProblemType.NOT_FOUND
