"""What the environment picker and the Environments popup ask of an environment: the
popup's acts and Create's repositories (F177.6, F177.7, F177.10 to F177.12; F143.1 as
changed), each passed to the controller at a person's press, on any environment, and
answered as the controller answered it; an environment's folders; a start for a person;
and what each answer leaves in Pilot's copy of the environment."""

import logging
from collections.abc import Callable

import pytest
from sqlalchemy.orm import Session
from werkzeug.wrappers import Request, Response

from app.agents.calls import UNANSWERED
from app.schemas.environments import EnvironmentActSchema
from app.services.container import ServiceContainer
from app.services.environment_popup import EnvironmentPopup
from app.services.fake_controller_records import CLIENT_NAME, FakeControllerProblem
from tests.support.agents import no_answer, unanswered
from tests.support.environments import (
    add_agents_environment,
    environment_copy,
    environment_row,
)
from tests.support.fake_controller import (
    ControllerClient,
    ServedFakeController,
    client_of,
)

ENV = "env-a"
DONE = {"done": True, "reason": None, "detail": None}
CAP = "node example-node is at its environment limit"


@pytest.fixture
def popup(
    container: ServiceContainer, controller_client: ControllerClient
) -> EnvironmentPopup:
    popup: EnvironmentPopup = container.environment_popup()
    return popup


def _refused(reason: str | None, detail: str | None = None) -> dict[str, object]:
    return {"done": False, "reason": reason, "detail": detail}


class TestActs:
    @pytest.mark.parametrize("managed_by", [None, CLIENT_NAME, "someone-else"])
    def test_stop_stops_any_environment(
        self,
        popup: EnvironmentPopup,
        fake_controller: ServedFakeController,
        managed_by: str | None,
    ) -> None:
        """The operator's and every client's managed ones alike (F143.1 as
        changed)."""
        fake_controller.add_environment(ENV, status="running", managed_by=managed_by)

        answer = popup.stop(ENV)

        assert answer.model_dump() == DONE
        assert fake_controller.environment(ENV).status == "stopped"

    def test_kill_stops_one_coming_up(
        self, popup: EnvironmentPopup, fake_controller: ServedFakeController
    ) -> None:
        fake_controller.add_environment(ENV, status="starting")

        answer = popup.kill(ENV)

        assert answer.model_dump() == DONE
        assert fake_controller.environment(ENV).status == "stopped"
        assert f"POST /environments/{ENV}/kill" in fake_controller.calls

    def test_restart_waits_for_nothing(
        self, popup: EnvironmentPopup, fake_controller: ServedFakeController
    ) -> None:
        fake_controller.add_environment(ENV, status="running")
        fake_controller.settle_starts(ENV, None)

        answer = popup.restart(ENV)

        assert answer.model_dump() == DONE
        assert fake_controller.environment(ENV).status == "starting"

    def test_reset_runs_the_bring_up_again(
        self, popup: EnvironmentPopup, fake_controller: ServedFakeController
    ) -> None:
        fake_controller.add_environment(ENV, status="stopped")

        answer = popup.reset(ENV)

        assert answer.model_dump() == DONE
        assert fake_controller.environment(ENV).resets == 1

    def test_delete_deletes_it(
        self, popup: EnvironmentPopup, fake_controller: ServedFakeController
    ) -> None:
        fake_controller.add_environment(ENV, status="stopped")

        answer = popup.delete(ENV)

        assert answer.model_dump() == DONE
        with pytest.raises(FakeControllerProblem):
            fake_controller.environment(ENV)

    def test_a_delete_of_one_already_gone_is_done(
        self, popup: EnvironmentPopup, fake_controller: ServedFakeController
    ) -> None:
        """F177.8: done, with no toast."""
        assert popup.delete(ENV).model_dump() == DONE
        assert f"DELETE /environments/{ENV}" in fake_controller.calls

    def test_rename_sends_the_name_as_typed(
        self, popup: EnvironmentPopup, fake_controller: ServedFakeController
    ) -> None:
        """The rules are the controller's: it trims it."""
        fake_controller.add_environment(ENV, status="running")

        answer = popup.rename(ENV, "  RecipeBox-2 ")

        assert answer.model_dump() == DONE
        assert fake_controller.environment(ENV).name == "RecipeBox-2"

    def test_a_blank_rename_clears_the_name(
        self, popup: EnvironmentPopup, fake_controller: ServedFakeController
    ) -> None:
        fake_controller.add_environment(ENV, name="RecipeBox-2", status="stopped")

        assert popup.rename(ENV, "").model_dump() == DONE
        assert fake_controller.environment(ENV).name is None


_REFUSALS: list[tuple[str, str, Callable[[EnvironmentPopup], EnvironmentActSchema]]] = [
    ("stop", "deleting", lambda popup: popup.stop(ENV)),
    ("kill", "deleting", lambda popup: popup.kill(ENV)),
    ("restart", "stopped", lambda popup: popup.restart(ENV)),
    ("reset", "running", lambda popup: popup.reset(ENV)),
    ("rename", "deleting", lambda popup: popup.rename(ENV, "RecipeBox-2")),
]


class TestRefusals:
    @pytest.mark.parametrize(
        ("verb", "status", "act"), _REFUSALS, ids=[r[0] for r in _REFUSALS]
    )
    def test_a_refusal_is_answered_with_the_controllers_title_and_logged_as_its_answer(
        self,
        popup: EnvironmentPopup,
        fake_controller: ServedFakeController,
        caplog: pytest.LogCaptureFixture,
        verb: str,
        status: str,
        act: Callable[[EnvironmentPopup], EnvironmentActSchema],
    ) -> None:
        """F177.12: the toast's cause, and Pilot's log's "the controller
        answered …"."""
        fake_controller.add_environment(ENV, status=status)
        before = fake_controller.environment(ENV).status

        with caplog.at_level(logging.INFO, logger="app.agents.environment_acts"):
            answer = act(popup)

        assert answer.done is False
        assert answer.reason is not None and ENV in answer.reason
        assert fake_controller.environment(ENV).status == before
        assert (
            f"Could not {verb} environment {ENV} for a person: "
            f"the controller answered 409 conflict: {answer.reason}"
        ) in caplog.messages

    def test_a_refusal_carries_the_controllers_detail(
        self, popup: EnvironmentPopup, fake_controller: ServedFakeController
    ) -> None:
        """The cause "<title> — <detail>" (F177.12)."""
        fake_controller.github_unreachable()

        answer = popup.repositories("recipe")

        assert answer.model_dump() == {
            "repositories": None,
            "reason": "GitHub could not be reached",
            "detail": "no whitelisted namespace could be enumerated",
        }

    def test_a_reset_at_the_nodes_cap_is_refused_with_no_room_made(
        self, popup: EnvironmentPopup, fake_controller: ServedFakeController
    ) -> None:
        """The act is the controller's alone: no environment is stopped for
        it."""
        fake_controller.add_environment("env-b", status="running")
        fake_controller.add_environment(ENV, status="stopped")
        fake_controller.capped()

        assert popup.reset(ENV).model_dump() == _refused(CAP)
        assert fake_controller.environment("env-b").status == "running"

    def test_a_name_another_environment_has_is_refused(
        self, popup: EnvironmentPopup, fake_controller: ServedFakeController
    ) -> None:
        """F177.11: "Could not rename <name> — display name is already in use
        by another environment"."""
        fake_controller.add_environment("env-b", name="RecipeBox-2")
        fake_controller.add_environment(ENV)

        assert popup.rename(ENV, "recipebox-2").model_dump() == _refused(
            "display name is already in use by another environment"
        )

    def test_one_the_controller_does_not_have_is_refused_with_its_title(
        self, popup: EnvironmentPopup, fake_controller: ServedFakeController
    ) -> None:
        assert popup.stop(ENV).model_dump() == _refused(f"no environment {ENV}")

    @pytest.mark.parametrize("verb", ["stop", "kill", "restart", "reset", "delete"])
    def test_while_the_controller_does_not_answer_an_act_says_so(
        self,
        popup: EnvironmentPopup,
        fake_controller: ServedFakeController,
        container: ServiceContainer,
        verb: str,
    ) -> None:
        fake_controller.add_environment(ENV, status="running")
        fake_controller.outage()

        answer: EnvironmentActSchema = getattr(popup, verb)(ENV)

        assert answer.model_dump() == _refused(UNANSWERED)
        assert container.controller_outage().holds


class TestCreate:
    def test_it_creates_one_no_client_manages_with_no_name(
        self, popup: EnvironmentPopup, fake_controller: ServedFakeController
    ) -> None:
        created = popup.create("example/RecipeBox")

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
        popup: EnvironmentPopup,
        fake_controller: ServedFakeController,
        controller_client: ControllerClient,
    ) -> None:
        fake_controller.not_whitelisted("elsewhere")

        created = popup.create("elsewhere/RecipeBox")

        assert created.model_dump() == {
            "env_id": None,
            "reason": "namespace 'elsewhere' is not whitelisted",
            "detail": None,
        }
        assert controller_client.environments.list_environments().items == []

    def test_one_at_the_nodes_cap_is_refused(
        self, popup: EnvironmentPopup, fake_controller: ServedFakeController
    ) -> None:
        fake_controller.capped()

        assert popup.create("example/RecipeBox").model_dump() == {
            "env_id": None,
            "reason": CAP,
            "detail": None,
        }

    def test_while_the_controller_does_not_answer_it_says_so(
        self, popup: EnvironmentPopup, fake_controller: ServedFakeController
    ) -> None:
        fake_controller.outage()

        assert popup.create("example/RecipeBox").reason == UNANSWERED


class TestRepositories:
    def test_with_no_text_it_reads_the_recent_ones_the_latest_first(
        self, popup: EnvironmentPopup, fake_controller: ServedFakeController
    ) -> None:
        fake_controller.recent_repositories(
            ["example/ShedMonitor", "example/RecipeBox"]
        )

        assert popup.repositories("").model_dump() == {
            "repositories": ["example/ShedMonitor", "example/RecipeBox"],
            "reason": None,
            "detail": None,
        }

    def test_a_create_puts_its_repository_first_among_the_recent_ones(
        self, popup: EnvironmentPopup, fake_controller: ServedFakeController
    ) -> None:
        fake_controller.recent_repositories(
            ["example/ShedMonitor", "example/RecipeBox"]
        )

        popup.create("example/RecipeBox")

        assert popup.repositories("").repositories == [
            "example/RecipeBox",
            "example/ShedMonitor",
        ]

    def test_with_text_it_reads_the_search(
        self, popup: EnvironmentPopup, fake_controller: ServedFakeController
    ) -> None:
        fake_controller.repositories(
            ["example/RecipeBox", "example/ShedMonitor", "other/Recipes"]
        )
        fake_controller.recent_repositories(["example/ShedMonitor"])

        assert popup.repositories("recipe").repositories == [
            "example/RecipeBox",
            "other/Recipes",
        ]

    def test_none_found_is_an_empty_list(
        self, popup: EnvironmentPopup, fake_controller: ServedFakeController
    ) -> None:
        """Create's "No repository has been used yet" and "No repository
        matches" (F177.10)."""
        fake_controller.repositories(["example/RecipeBox"])

        assert popup.repositories("").repositories == []
        assert popup.repositories("shed").repositories == []

    def test_while_the_controller_does_not_answer_the_read_says_so(
        self, popup: EnvironmentPopup, fake_controller: ServedFakeController
    ) -> None:
        fake_controller.outage()

        assert popup.repositories("").model_dump() == {
            "repositories": None,
            "reason": UNANSWERED,
            "detail": None,
        }


class _Failing(ServedFakeController):
    """The fake, whose launch-folder read answers `problem`."""

    def __init__(self, problem: FakeControllerProblem) -> None:
        super().__init__(keepalive_seconds=0.2)
        self.problem = problem

    def _launch_folders(self, request: Request, env_id: str) -> Response:
        raise self.problem


class TestFolders:
    """The read itself is `EnvironmentFolders`'."""

    def test_they_are_answered_as_agents_reads_them(
        self, popup: EnvironmentPopup, fake_controller: ServedFakeController
    ) -> None:
        fake_controller.add_environment(ENV, repo="example/RecipeBox")
        fake_controller.set_folders(ENV, ["RecipeBox", "RecipeBoxSpecs"])

        assert popup.folders(ENV).model_dump() == {
            "folders": ["/work/RecipeBox", "/work/RecipeBoxSpecs"],
            "reason": None,
            "detail": None,
        }

    def test_one_the_controller_does_not_have_fails_with_its_title(
        self, popup: EnvironmentPopup, fake_controller: ServedFakeController
    ) -> None:
        assert popup.folders(ENV).reason == f"environment {ENV!r} not found"

    @pytest.mark.parametrize(
        ("problem", "reason", "detail"),
        [
            pytest.param(
                FakeControllerProblem(
                    404, "not-found", "Environment not found", "its share is gone"
                ),
                "Environment not found",
                "its share is gone",
                id="a-refusal-with-its-detail",
            ),
            pytest.param(
                FakeControllerProblem(500, "internal", "Internal error"),
                None,
                None,
                id="no-reason-given",
            ),
        ],
    )
    def test_a_failure_says_what_the_controller_does(
        self,
        container: ServiceContainer,
        problem: FakeControllerProblem,
        reason: str | None,
        detail: str | None,
    ) -> None:
        """The failed line and its tooltip (F176.8); KubeCoder's `500 internal`, for any
        other failure of its read, is "Failed" alone, which the screen says."""
        failing = _Failing(problem)
        try:
            client_of(container, failing)
            failing.add_environment(ENV, status="running")

            read = container.environment_popup().folders(ENV)
        finally:
            failing.close()

        assert read.model_dump() == {
            "folders": None,
            "reason": reason,
            "detail": detail,
        }

    def test_while_the_controller_does_not_answer_the_read_says_so(
        self, popup: EnvironmentPopup, fake_controller: ServedFakeController
    ) -> None:
        fake_controller.add_environment(ENV, status="running")
        fake_controller.outage()

        assert popup.folders(ENV).reason == UNANSWERED


_CHANGES: dict[str, Callable[[EnvironmentPopup], object]] = {
    "stop": lambda popup: popup.stop(ENV),
    "kill": lambda popup: popup.kill(ENV),
    "restart": lambda popup: popup.restart(ENV),
    "rename": lambda popup: popup.rename(ENV, "RecipeBox-3"),
    "delete": lambda popup: popup.delete(ENV),
}


class TestPilotsCopy:
    @pytest.mark.parametrize("act", _CHANGES.values(), ids=_CHANGES)
    def test_an_answer_brings_it_up_to_date(
        self,
        popup: EnvironmentPopup,
        session: Session,
        fake_controller: ServedFakeController,
        act: Callable[[EnvironmentPopup], object],
    ) -> None:
        """To what Agents had heard of the environment by then."""
        fake_controller.add_environment(ENV, status="running")
        add_agents_environment(session, ENV, "Before", last_state="running")
        row = environment_row(session, ENV)
        assert row is not None
        row.name = "RecipeBox-2"
        copy = environment_copy(session, ENV)
        assert copy is not None
        copy.as_of = -1
        session.flush()

        act(popup)

        copy = environment_copy(session, ENV)
        assert copy is not None
        assert copy.name == "RecipeBox-2"

    @pytest.mark.parametrize("act", _CHANGES.values(), ids=_CHANGES)
    def test_an_act_on_one_that_pilot_never_touched_makes_none(
        self,
        popup: EnvironmentPopup,
        session: Session,
        fake_controller: ServedFakeController,
        act: Callable[[EnvironmentPopup], object],
    ) -> None:
        """A text's names are read from every copy (`LinkService`)."""
        fake_controller.add_environment(ENV, status="running")

        act(popup)

        assert environment_copy(session, ENV) is None

    def test_a_create_makes_none(
        self, popup: EnvironmentPopup, session: Session
    ) -> None:
        created = popup.create("example/RecipeBox").env_id

        assert created is not None
        assert environment_copy(session, created) is None
        assert environment_row(session, created) is not None


class TestNoAnswer:
    """Agents' own silence is said as KubeCoder's is."""

    @no_answer
    @pytest.mark.parametrize(
        ("call", "ask"),
        [
            ("stop_environment", lambda popup: popup.stop(ENV)),
            ("kill_environment", lambda popup: popup.kill(ENV)),
            ("restart_environment", lambda popup: popup.restart(ENV)),
            ("reset_environment", lambda popup: popup.reset(ENV)),
            ("rename_environment", lambda popup: popup.rename(ENV, "RecipeBox-2")),
            ("delete_environment", lambda popup: popup.delete(ENV)),
            ("create_environment", lambda popup: popup.create("example/RecipeBox")),
            ("recent_repositories", lambda popup: popup.repositories("")),
            ("search_repositories", lambda popup: popup.repositories("recipe")),
            ("folders", lambda popup: popup.folders(ENV)),
        ],
    )
    def test_a_call_says_that_the_controller_does_not_answer(
        self,
        container: ServiceContainer,
        popup: EnvironmentPopup,
        fake_controller: ServedFakeController,
        call: str,
        ask: Callable[[EnvironmentPopup], EnvironmentActSchema],
        arrived: bool,
    ) -> None:
        fake_controller.add_environment(ENV, status="running")

        with unanswered(container, call, arrived=arrived) as asked:
            answer = ask(popup)

        assert (answer.reason, answer.detail) == (UNANSWERED, None)
        assert len(asked) == 1
