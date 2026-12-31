"""A person's acts on an environment, passed to the controller (F177.6, F177.7, F177.10
to F177.12): its refusal and its silence reach whoever asked as they are, and Pilot's log
has each act as the controller answered it. What the popup shows of each is
`EnvironmentPopup`'s."""

import logging
from collections.abc import Callable

import pytest

from app.agents.environment_acts import EnvironmentActs
from app.services.container import ServiceContainer
from app.services.controller_problems import (
    ControllerProblem,
    ControllerProblemType,
    ControllerUnreachable,
)
from tests.support.fake_controller import ControllerClient, ServedFakeController

ENV = "env-a"
LOGGER = "app.agents.environment_acts"

_ACTS: dict[str, tuple[str, Callable[[EnvironmentActs], object]]] = {
    "stop": ("running", lambda acts: acts.stop(ENV)),
    "kill": ("starting", lambda acts: acts.kill(ENV)),
    "restart": ("running", lambda acts: acts.restart(ENV)),
    "reset": ("stopped", lambda acts: acts.reset(ENV)),
    "rename": ("stopped", lambda acts: acts.rename(ENV, "RecipeBox-2")),
    "delete": ("stopped", lambda acts: acts.delete(ENV)),
}
"""Each act on an environment, with a status that the controller takes it in."""

each_act = pytest.mark.parametrize("verb", _ACTS)


@pytest.fixture
def acts(
    container: ServiceContainer, controller_client: ControllerClient
) -> EnvironmentActs:
    acts: EnvironmentActs = container.environment_acts()
    return acts


class TestActs:
    @each_act
    def test_one_taken_is_logged(
        self,
        acts: EnvironmentActs,
        fake_controller: ServedFakeController,
        caplog: pytest.LogCaptureFixture,
        verb: str,
    ) -> None:
        status, act = _ACTS[verb]
        fake_controller.add_environment(ENV, status=status)

        with caplog.at_level(logging.INFO, logger=LOGGER):
            act(acts)

        assert caplog.messages[-1] == (
            f"Asked the controller to {verb} environment {ENV} for a person"
        )

    @pytest.mark.parametrize("verb", [verb for verb in _ACTS if verb != "delete"])
    def test_one_refused_is_the_controllers_refusal(
        self,
        acts: EnvironmentActs,
        fake_controller: ServedFakeController,
        caplog: pytest.LogCaptureFixture,
        verb: str,
    ) -> None:
        with (
            caplog.at_level(logging.INFO, logger=LOGGER),
            pytest.raises(ControllerProblem) as refused,
        ):
            _ACTS[verb][1](acts)

        assert refused.value.problem_type is ControllerProblemType.NOT_FOUND
        assert caplog.messages[-1] == (
            f"Could not {verb} environment {ENV} for a person: "
            f"the controller answered 404 not-found: {refused.value.title}"
        )

    @each_act
    def test_one_with_no_answer_raises(
        self, acts: EnvironmentActs, fake_controller: ServedFakeController, verb: str
    ) -> None:
        fake_controller.outage()

        with pytest.raises(ControllerUnreachable):
            _ACTS[verb][1](acts)


class TestCreate:
    def test_it_is_logged_with_the_environment_it_made(
        self, acts: EnvironmentActs, caplog: pytest.LogCaptureFixture
    ) -> None:
        with caplog.at_level(logging.INFO, logger=LOGGER):
            created = acts.create("example/RecipeBox")

        assert caplog.messages[-1] == (
            f"Created environment {created.env_id} of example/RecipeBox for a person"
        )

    def test_one_refused_is_the_controllers_refusal(
        self,
        acts: EnvironmentActs,
        fake_controller: ServedFakeController,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        fake_controller.capped()

        with (
            caplog.at_level(logging.INFO, logger=LOGGER),
            pytest.raises(ControllerProblem) as refused,
        ):
            acts.create("example/RecipeBox")

        assert refused.value.problem_type is ControllerProblemType.ADMISSION_BLOCKED
        assert caplog.messages[-1].startswith(
            "Could not create an environment of example/RecipeBox for a person: "
        )
