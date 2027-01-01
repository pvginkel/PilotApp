"""Room made at the node's cap beside leases: one of the pool that a lease waits for or
keeps running is passed over, and a start that creates an environment keeps none from its
own room (F171.1, F171.5, F183.5)."""

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy.orm import Session

from app.agents.calls import LeaseStrength
from app.agents.controller_shapes import ControllerEnvironment
from app.agents.environment_person_start import ForPerson, StartUnderWay
from app.agents.environment_room import EnvironmentRoom
from app.agents.environment_service import ClaimedStart, StartUse
from app.agents.models import Lease
from app.services.container import ServiceContainer
from app.services.controller_problems import ControllerProblem, ControllerUnreachable
from app.services.fake_controller import FakeController
from tests.support.environments import REPO, idle_pool_environment, reported_environment
from tests.support.fake_controller import ControllerClient, ServedFakeController
from tests.support.leases import (
    KEPT_IDLE,
    KEPT_RUNNING,
    RESERVED,
    leased,
    waiting_lease,
)

SOONER = "pool-sooner"
LATER = "pool-later"
"""Two environments of Pilot's pool idle under the claim, due in that order."""
YOURS = "yours"


def _create(
    container: ServiceContainer,
    client: ControllerClient,
    use: StartUse | None = None,
) -> None:
    """A create of Pilot's for `use`, of its own work unless given, admitted
    through the room."""
    EnvironmentRoom(container).admitted(
        lambda: client.environments.create_environment(REPO), use or _use(container)
    )


def _stops(fake: FakeController) -> list[str]:
    return [call for call in fake.calls if call.endswith("/stop")]


def _use(container: ServiceContainer, for_person: bool = False) -> StartUse:
    """The use of Pilot's own work, or of a start for a person."""
    if for_person:
        return ForPerson(StartUnderWay("yours-asked"))
    return ClaimedStart(container.environment_service())


def _creating(container: ServiceContainer, lease: Lease) -> StartUse:
    """The use of the create that is made for the lease, as there was none to take."""
    return ClaimedStart(container.environment_service(), creating_for=lease.id)


class TestLeased:
    """What the room takes by the strongest lease there, for a start of Pilot's and for
    a person's (F171.1, F171.5, F183.5)."""

    @pytest.mark.parametrize(
        ("strength", "for_person", "makes_room"),
        [
            (KEPT_RUNNING, False, False),
            (KEPT_IDLE, False, True),
            (RESERVED, False, True),
            (None, False, True),
            (KEPT_RUNNING, True, False),
            (KEPT_IDLE, True, False),
            (RESERVED, True, True),
            (None, True, True),
        ],
    )
    def test_one_of_the_pool_makes_room_where_its_lease_allows_it(
        self,
        container: ServiceContainer,
        controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        session: Session,
        strength: LeaseStrength | None,
        for_person: bool,
        makes_room: bool,
    ) -> None:
        idle_pool_environment(
            session, fake_controller, SOONER, due_in=timedelta(minutes=10)
        )
        idle_pool_environment(session, fake_controller, LATER)
        if strength is not None:
            leased(session, SOONER, strength)
        fake_controller.capped()

        _create(container, controller_client, _use(container, for_person))

        stopped = SOONER if makes_room else LATER
        assert _stops(fake_controller) == [f"POST /environments/{stopped}/stop"]

    @pytest.mark.parametrize("for_person", [False, True])
    @pytest.mark.parametrize(
        ("strength", "makes_room"),
        [(KEPT_RUNNING, False), (KEPT_IDLE, False), (RESERVED, True), (None, True)],
    )
    def test_one_of_the_operators_makes_room_where_its_lease_allows_it(
        self,
        container: ServiceContainer,
        controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        session: Session,
        strength: LeaseStrength | None,
        makes_room: bool,
        for_person: bool,
    ) -> None:
        fake_controller.add_environment(YOURS, status="running")
        reported_environment(session, YOURS, started=False)
        if strength is not None:
            leased(session, YOURS, strength)
        fake_controller.capped()

        if makes_room:
            _create(container, controller_client, _use(container, for_person))
        else:
            with pytest.raises(ControllerProblem):
                _create(container, controller_client, _use(container, for_person))

        assert bool(_stops(fake_controller)) == makes_room


class TestAwaited:
    """One of the pool that a lease waits for makes no room (F171.1, F171.5)."""

    @pytest.mark.parametrize("for_person", [False, True])
    def test_a_free_one_that_a_lease_waits_for_is_passed_over(
        self,
        container: ServiceContainer,
        controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        session: Session,
        for_person: bool,
    ) -> None:
        """Whatever the room is made for, a person's start among them; one
        beyond the number that wait makes it."""
        now = datetime.now(UTC)
        idle_pool_environment(
            session, fake_controller, SOONER, due_in=timedelta(minutes=10)
        ).delete_due_at = now
        idle_pool_environment(session, fake_controller, LATER).delete_due_at = (
            now - timedelta(days=1)
        )
        waiting_lease(session)
        fake_controller.capped()

        _create(container, controller_client, _use(container, for_person))

        assert _stops(fake_controller) == [f"POST /environments/{LATER}/stop"]
        with pytest.raises(ControllerProblem):
            _create(container, controller_client, _use(container, for_person))
        assert fake_controller.environment(SOONER).status == "running"

    def test_a_start_keeps_none_from_the_room_its_own_create_asks_for(
        self,
        container: ServiceContainer,
        controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        session: Session,
    ) -> None:
        # Its take found none, and this one was freed since.
        idle_pool_environment(session, fake_controller, SOONER)
        lease = waiting_lease(session)
        fake_controller.capped()

        _create(container, controller_client, _creating(container, lease))

        assert _stops(fake_controller) == [f"POST /environments/{SOONER}/stop"]

    def test_two_starts_that_create_at_once_keep_none_from_each_other(
        self,
        container: ServiceContainer,
        controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        session: Session,
    ) -> None:
        idle_pool_environment(session, fake_controller, SOONER)
        first, second = waiting_lease(session), waiting_lease(session)
        fake_controller.capped()
        room = EnvironmentRoom(container)

        def while_the_first_creates() -> ControllerEnvironment:
            return room.admitted(
                lambda: controller_client.environments.create_environment(REPO),
                _creating(container, second),
            )

        room.admitted(while_the_first_creates, _creating(container, first))

        assert _stops(fake_controller) == [f"POST /environments/{SOONER}/stop"]

    def test_a_start_that_ended_its_create_is_kept_one_again(
        self,
        container: ServiceContainer,
        controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        session: Session,
    ) -> None:
        # Its create went unanswered, and it waits for the controller.
        idle_pool_environment(session, fake_controller, SOONER)
        lease = waiting_lease(session)
        room = EnvironmentRoom(container)

        def unanswered() -> None:
            raise ControllerUnreachable("create an environment", "no answer")

        with pytest.raises(ControllerUnreachable):
            room.admitted(unanswered, _creating(container, lease))
        fake_controller.capped()

        with pytest.raises(ControllerProblem):
            room.admitted(
                lambda: controller_client.environments.create_environment(REPO),
                ClaimedStart(container.environment_service()),
            )

        assert _stops(fake_controller) == []
