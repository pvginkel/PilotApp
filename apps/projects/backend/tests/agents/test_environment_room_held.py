"""Room made at the node's cap beside a held start: one of the pool it will
take is passed over, unless a pause or a usage halt is what holds the start,
and a start that creates an environment keeps none from its own room (F171.1,
F171.5)."""

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy.orm import Session

from app.agents.controller_shapes import ControllerEnvironment
from app.agents.environment_person_start import ForPerson, StartUnderWay
from app.agents.environment_room import EnvironmentRoom
from app.agents.environment_service import ClaimedStart, StartUse
from app.models import Session as AgentSession
from app.models.reference import HoldKind
from app.services.container import ServiceContainer
from app.services.controller_problems import ControllerProblem, ControllerUnreachable
from app.services.fake_controller import FakeController
from tests.support.environments import (
    LETS_GO,
    REPO,
    WAITS,
    held_start,
    idle_pool_environment,
    invented_project,
    new_work,
)
from tests.support.fake_controller import ControllerClient, ServedFakeController

SOONER = "pool-sooner"
LATER = "pool-later"
"""Two environments of Pilot's pool idle under the claim, due in that order."""


def _room(container: ServiceContainer) -> EnvironmentRoom:
    return EnvironmentRoom(
        container=container,
        environment_service=container.environment_service(),
        environment_store=container.environment_store(),
    )


def _create(
    container: ServiceContainer,
    client: ControllerClient,
    use: StartUse | None = None,
) -> None:
    """A create of Pilot's for `use`, of its own work unless given, admitted
    through the room."""
    _room(container).admitted(
        lambda: client.environments.create_environment(REPO), use or _use(container)
    )


def _stops(fake: FakeController) -> list[str]:
    return [call for call in fake.calls if call.endswith("/stop")]


def _use(container: ServiceContainer, for_person: bool = False) -> StartUse:
    """The use of Pilot's own work, or of a start for a person."""
    if for_person:
        return ForPerson(StartUnderWay("yours-asked"))
    return ClaimedStart(container.environment_service())


def _creating(container: ServiceContainer, run: AgentSession) -> StartUse:
    """The use of the create the start of `run` makes, its take having found
    none."""
    return ClaimedStart(container.environment_service(), creating_for=run.id)


class TestHeldStarts:
    """One of the pool a held start will take makes no room (F171.1,
    F171.5)."""

    @pytest.mark.parametrize("kind", WAITS)
    def test_one_where_a_start_waits_is_passed_over(
        self,
        container: ServiceContainer,
        controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        session: Session,
        kind: HoldKind,
    ) -> None:
        idle_pool_environment(
            session, fake_controller, SOONER, due_in=timedelta(minutes=10)
        )
        idle_pool_environment(session, fake_controller, LATER)
        held_start(session, invented_project(session), kind, SOONER)
        fake_controller.capped()

        _create(container, controller_client)

        assert _stops(fake_controller) == [f"POST /environments/{LATER}/stop"]

    @pytest.mark.parametrize("kind", LETS_GO)
    def test_one_where_a_start_is_held_by_a_pause_or_a_halt_makes_room(
        self,
        container: ServiceContainer,
        controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        session: Session,
        kind: HoldKind,
    ) -> None:
        idle_pool_environment(session, fake_controller, SOONER)
        held_start(session, invented_project(session), kind, SOONER)
        fake_controller.capped()

        _create(container, controller_client)

        assert _stops(fake_controller) == [f"POST /environments/{SOONER}/stop"]

    @pytest.mark.parametrize("for_person", [False, True])
    def test_a_free_one_a_new_work_item_waits_for_is_passed_over(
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
        new_work(session, container, invented_project(session), HoldKind.SLOT)
        fake_controller.capped()

        _create(container, controller_client, _use(container, for_person))

        assert _stops(fake_controller) == [f"POST /environments/{LATER}/stop"]
        with pytest.raises(ControllerProblem):
            _create(container, controller_client, _use(container, for_person))
        assert fake_controller.environment(SOONER).status == "running"

    @pytest.mark.parametrize("kind", LETS_GO)
    def test_a_new_work_item_held_by_a_pause_or_a_halt_keeps_none(
        self,
        container: ServiceContainer,
        controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        session: Session,
        kind: HoldKind,
    ) -> None:
        idle_pool_environment(session, fake_controller, SOONER)
        new_work(session, container, invented_project(session), kind)
        fake_controller.capped()

        _create(container, controller_client)

        assert _stops(fake_controller) == [f"POST /environments/{SOONER}/stop"]

    def test_a_start_keeps_none_from_the_room_its_own_create_asks_for(
        self,
        container: ServiceContainer,
        controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        session: Session,
    ) -> None:
        # Its take found none, and this one was freed since.
        idle_pool_environment(session, fake_controller, SOONER)
        run = new_work(session, container, invented_project(session), None)
        fake_controller.capped()

        _create(container, controller_client, _creating(container, run))

        assert _stops(fake_controller) == [f"POST /environments/{SOONER}/stop"]

    def test_two_starts_that_create_at_once_keep_none_from_each_other(
        self,
        container: ServiceContainer,
        controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        session: Session,
    ) -> None:
        idle_pool_environment(session, fake_controller, SOONER)
        project = invented_project(session)
        first = new_work(session, container, project, None)
        second = new_work(session, container, project, None)
        fake_controller.capped()
        room = _room(container)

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
        run = new_work(session, container, invented_project(session), None)
        room = _room(container)

        def unanswered() -> None:
            raise ControllerUnreachable("create an environment", "no answer")

        with pytest.raises(ControllerUnreachable):
            room.admitted(unanswered, _creating(container, run))
        fake_controller.capped()

        with pytest.raises(ControllerProblem):
            room.admitted(
                lambda: controller_client.environments.create_environment(REPO),
                ClaimedStart(container.environment_service()),
            )

        assert _stops(fake_controller) == []
