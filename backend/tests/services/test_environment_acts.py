"""The Environments popup's acts and Create's repositories (F177.6, F177.7,
F177.10 to F177.12; F143.1 as changed): each passed to the controller at a
person's press, on any environment, and answered as the controller answered
it."""

import logging
from collections.abc import Callable

import pytest

from app.schemas.environments import EnvironmentActSchema
from app.services.container import ServiceContainer
from app.services.controller_client import ControllerClient
from app.services.environment_acts import EnvironmentActs
from app.services.environment_person_start import UNANSWERED
from app.services.fake_controller_records import CLIENT_NAME, FakeControllerProblem
from tests.support.fake_controller import ServedFakeController

ENV = "env-a"
DONE = {"done": True, "reason": None, "detail": None}
CAP = "node example-node is at its environment limit"


@pytest.fixture
def acts(
    container: ServiceContainer, controller_client: ControllerClient
) -> EnvironmentActs:
    return container.environment_acts()


def _refused(reason: str | None, detail: str | None = None) -> dict[str, object]:
    return {"done": False, "reason": reason, "detail": detail}


class TestActs:
    @pytest.mark.parametrize("managed_by", [None, CLIENT_NAME, "someone-else"])
    def test_stop_stops_any_environment(
        self,
        acts: EnvironmentActs,
        fake_controller: ServedFakeController,
        managed_by: str | None,
    ) -> None:
        """The operator's and every client's managed ones alike (F143.1 as
        changed)."""
        fake_controller.add_environment(ENV, status="running", managed_by=managed_by)

        answer = acts.stop(ENV)

        assert answer.model_dump() == DONE
        assert fake_controller.environment(ENV).status == "stopped"

    def test_kill_stops_one_coming_up(
        self, acts: EnvironmentActs, fake_controller: ServedFakeController
    ) -> None:
        fake_controller.add_environment(ENV, status="starting")

        answer = acts.kill(ENV)

        assert answer.model_dump() == DONE
        assert fake_controller.environment(ENV).status == "stopped"
        assert f"POST /environments/{ENV}/kill" in fake_controller.calls

    def test_restart_waits_for_nothing(
        self, acts: EnvironmentActs, fake_controller: ServedFakeController
    ) -> None:
        fake_controller.add_environment(ENV, status="running")
        fake_controller.settle_starts(ENV, None)

        answer = acts.restart(ENV)

        assert answer.model_dump() == DONE
        assert fake_controller.environment(ENV).status == "starting"

    def test_reset_runs_the_bring_up_again(
        self, acts: EnvironmentActs, fake_controller: ServedFakeController
    ) -> None:
        fake_controller.add_environment(ENV, status="stopped")

        answer = acts.reset(ENV)

        assert answer.model_dump() == DONE
        assert fake_controller.environment(ENV).resets == 1

    def test_delete_deletes_it(
        self, acts: EnvironmentActs, fake_controller: ServedFakeController
    ) -> None:
        fake_controller.add_environment(ENV, status="stopped")

        answer = acts.delete(ENV)

        assert answer.model_dump() == DONE
        with pytest.raises(FakeControllerProblem):
            fake_controller.environment(ENV)

    def test_a_delete_of_one_already_gone_is_done(
        self, acts: EnvironmentActs, fake_controller: ServedFakeController
    ) -> None:
        """F177.8: done, with no toast."""
        assert acts.delete(ENV).model_dump() == DONE
        assert f"DELETE /environments/{ENV}" in fake_controller.calls

    def test_rename_sends_the_name_as_typed(
        self, acts: EnvironmentActs, fake_controller: ServedFakeController
    ) -> None:
        """The rules are the controller's: it trims it."""
        fake_controller.add_environment(ENV, status="running")

        answer = acts.rename(ENV, "  RecipeBox-2 ")

        assert answer.model_dump() == DONE
        assert fake_controller.environment(ENV).name == "RecipeBox-2"

    def test_a_blank_rename_clears_the_name(
        self, acts: EnvironmentActs, fake_controller: ServedFakeController
    ) -> None:
        fake_controller.add_environment(ENV, name="RecipeBox-2", status="stopped")

        assert acts.rename(ENV, "").model_dump() == DONE
        assert fake_controller.environment(ENV).name is None


_REFUSALS: list[tuple[str, str, Callable[[EnvironmentActs], EnvironmentActSchema]]] = [
    ("stop", "deleting", lambda acts: acts.stop(ENV)),
    ("kill", "deleting", lambda acts: acts.kill(ENV)),
    ("restart", "stopped", lambda acts: acts.restart(ENV)),
    ("reset", "running", lambda acts: acts.reset(ENV)),
    ("rename", "deleting", lambda acts: acts.rename(ENV, "RecipeBox-2")),
]


class TestRefusals:
    @pytest.mark.parametrize(
        ("verb", "status", "act"), _REFUSALS, ids=[r[0] for r in _REFUSALS]
    )
    def test_a_refusal_is_answered_with_the_controllers_title_and_logged_as_its_answer(
        self,
        acts: EnvironmentActs,
        fake_controller: ServedFakeController,
        caplog: pytest.LogCaptureFixture,
        verb: str,
        status: str,
        act: Callable[[EnvironmentActs], EnvironmentActSchema],
    ) -> None:
        """F177.12: the toast's cause, and Pilot's log's "the controller
        answered …"."""
        fake_controller.add_environment(ENV, status=status)
        before = fake_controller.environment(ENV).status

        with caplog.at_level(logging.INFO, logger="app.services.environment_acts"):
            answer = act(acts)

        assert answer.done is False
        assert answer.reason is not None and ENV in answer.reason
        assert fake_controller.environment(ENV).status == before
        assert (
            f"Could not {verb} environment {ENV} for a person: "
            f"the controller answered 409 conflict: {answer.reason}"
        ) in caplog.messages

    def test_a_refusal_carries_the_controllers_detail(
        self, acts: EnvironmentActs, fake_controller: ServedFakeController
    ) -> None:
        """The cause "<title> — <detail>" (F177.12)."""
        fake_controller.github_unreachable()

        answer = acts.repositories("recipe")

        assert answer.model_dump() == {
            "repositories": None,
            "reason": "GitHub could not be reached",
            "detail": "no whitelisted namespace could be enumerated",
        }

    def test_a_reset_at_the_nodes_cap_is_refused_with_no_room_made(
        self, acts: EnvironmentActs, fake_controller: ServedFakeController
    ) -> None:
        """The act is the controller's alone: no environment is stopped for
        it."""
        fake_controller.add_environment("env-b", status="running")
        fake_controller.add_environment(ENV, status="stopped")
        fake_controller.capped()

        assert acts.reset(ENV).model_dump() == _refused(CAP)
        assert fake_controller.environment("env-b").status == "running"

    def test_a_name_another_environment_has_is_refused(
        self, acts: EnvironmentActs, fake_controller: ServedFakeController
    ) -> None:
        """F177.11: "Could not rename <name> — display name is already in use
        by another environment"."""
        fake_controller.add_environment("env-b", name="RecipeBox-2")
        fake_controller.add_environment(ENV)

        assert acts.rename(ENV, "recipebox-2").model_dump() == _refused(
            "display name is already in use by another environment"
        )

    def test_one_the_controller_does_not_have_is_refused_with_its_title(
        self, acts: EnvironmentActs, fake_controller: ServedFakeController
    ) -> None:
        assert acts.stop(ENV).model_dump() == _refused(f"no environment {ENV}")

    @pytest.mark.parametrize("verb", ["stop", "kill", "restart", "reset", "delete"])
    def test_while_the_controller_does_not_answer_an_act_says_so(
        self,
        acts: EnvironmentActs,
        fake_controller: ServedFakeController,
        container: ServiceContainer,
        verb: str,
    ) -> None:
        fake_controller.add_environment(ENV, status="running")
        fake_controller.outage()

        answer: EnvironmentActSchema = getattr(acts, verb)(ENV)

        assert answer.model_dump() == _refused(UNANSWERED)
        assert container.controller_outage().holds


class TestCreate:
    def test_it_creates_one_no_client_manages_with_no_name(
        self, acts: EnvironmentActs, fake_controller: ServedFakeController
    ) -> None:
        created = acts.create("example/RecipeBox")

        assert created.env_id is not None
        assert (created.reason, created.detail) == (None, None)
        environment = fake_controller.environment(created.env_id)
        assert (environment.repo, environment.managed_by, environment.name) == (
            "example/RecipeBox",
            None,
            None,
        )

    def test_a_repository_outside_kubecoders_namespaces_is_refused(
        self,
        acts: EnvironmentActs,
        fake_controller: ServedFakeController,
        controller_client: ControllerClient,
    ) -> None:
        fake_controller.not_whitelisted("elsewhere")

        created = acts.create("elsewhere/RecipeBox")

        assert created.model_dump() == {
            "env_id": None,
            "reason": "namespace 'elsewhere' is not whitelisted",
            "detail": None,
        }
        assert controller_client.list_environments().items == []

    def test_one_at_the_nodes_cap_is_refused(
        self, acts: EnvironmentActs, fake_controller: ServedFakeController
    ) -> None:
        fake_controller.capped()

        assert acts.create("example/RecipeBox").model_dump() == {
            "env_id": None,
            "reason": CAP,
            "detail": None,
        }

    def test_while_the_controller_does_not_answer_it_says_so(
        self, acts: EnvironmentActs, fake_controller: ServedFakeController
    ) -> None:
        fake_controller.outage()

        assert acts.create("example/RecipeBox").reason == UNANSWERED


class TestRepositories:
    def test_with_no_text_it_reads_the_recent_ones_the_latest_first(
        self, acts: EnvironmentActs, fake_controller: ServedFakeController
    ) -> None:
        fake_controller.recent_repositories(
            ["example/ShedMonitor", "example/RecipeBox"]
        )

        assert acts.repositories("").model_dump() == {
            "repositories": ["example/ShedMonitor", "example/RecipeBox"],
            "reason": None,
            "detail": None,
        }

    def test_a_create_puts_its_repository_first_among_the_recent_ones(
        self, acts: EnvironmentActs, fake_controller: ServedFakeController
    ) -> None:
        fake_controller.recent_repositories(
            ["example/ShedMonitor", "example/RecipeBox"]
        )

        acts.create("example/RecipeBox")

        assert acts.repositories("").repositories == [
            "example/RecipeBox",
            "example/ShedMonitor",
        ]

    def test_with_text_it_reads_the_search(
        self, acts: EnvironmentActs, fake_controller: ServedFakeController
    ) -> None:
        fake_controller.repositories(
            ["example/RecipeBox", "example/ShedMonitor", "other/Recipes"]
        )
        fake_controller.recent_repositories(["example/ShedMonitor"])

        assert acts.repositories("recipe").repositories == [
            "example/RecipeBox",
            "other/Recipes",
        ]

    def test_none_found_is_an_empty_list(
        self, acts: EnvironmentActs, fake_controller: ServedFakeController
    ) -> None:
        """Create's "No repository has been used yet" and "No repository
        matches" (F177.10)."""
        fake_controller.repositories(["example/RecipeBox"])

        assert acts.repositories("").repositories == []
        assert acts.repositories("shed").repositories == []

    def test_while_the_controller_does_not_answer_the_read_says_so(
        self, acts: EnvironmentActs, fake_controller: ServedFakeController
    ) -> None:
        fake_controller.outage()

        assert acts.repositories("").model_dump() == {
            "repositories": None,
            "reason": UNANSWERED,
            "detail": None,
        }
