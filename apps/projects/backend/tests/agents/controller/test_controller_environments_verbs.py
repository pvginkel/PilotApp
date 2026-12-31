"""The controller's client's calls on an environment, against the fake over real HTTP (design 2 §12, §14)."""

import json
from collections.abc import Callable
from typing import Any

import pytest

from app.agents.controller_shapes import EnvironmentStatus
from app.core_exceptions import ExternalServiceException
from app.services import controller_transport
from app.services.controller_outage import ControllerOutage
from app.services.controller_problems import ControllerProblem, ControllerProblemType
from app.services.controller_transport import WAIT_HEADER
from app.services.fake_controller_records import CLIENT_NAME
from app.services.health_service import HealthService
from tests.support.controller_answers import (
    CANNOT_START,
    ENV,
    ENVIRONMENT,
    OUTDATED,
    problem,
    scripted,
)
from tests.support.fake_controller import (
    ControllerClient,
    ServedFakeController,
    client_at,
)


class TestControllerEnvironments:
    def test_start_environment_of_a_stopped_one_is_started(
        self, fake_controller: ServedFakeController, controller_client: ControllerClient
    ) -> None:
        fake_controller.add_environment(ENV)

        outcome = controller_client.environments.start_environment(ENV)

        assert outcome.started is True
        assert outcome.environment.status == "starting"
        assert controller_client.environments.get_environment(ENV).status == "running"

    def test_start_environment_of_a_running_one_was_not_started_by_the_call(
        self, running: ServedFakeController, controller_client: ControllerClient
    ) -> None:
        outcome = controller_client.environments.start_environment(ENV)

        assert outcome.started is False
        assert outcome.environment.status == "running"

    def test_start_environment_on_a_capped_node_is_admission_blocked(
        self, fake_controller: ServedFakeController, controller_client: ControllerClient
    ) -> None:
        fake_controller.add_environment(ENV)
        fake_controller.capped(ENV)

        with pytest.raises(ControllerProblem) as caught:
            controller_client.environments.start_environment(ENV)

        assert caught.value.problem_type is ControllerProblemType.ADMISSION_BLOCKED
        assert fake_controller.environment(ENV).status == "stopped"

    def test_start_environment_of_an_exempt_one_is_never_capped(
        self, fake_controller: ServedFakeController, controller_client: ControllerClient
    ) -> None:
        fake_controller.add_environment(ENV, exempt=True)
        fake_controller.capped(ENV)

        assert controller_client.environments.start_environment(ENV).started is True

    def test_start_environment_of_a_deleting_one_is_a_conflict(
        self, fake_controller: ServedFakeController, controller_client: ControllerClient
    ) -> None:
        fake_controller.add_environment(ENV, status="deleting")

        with pytest.raises(ControllerProblem) as caught:
            controller_client.environments.start_environment(ENV)

        assert caught.value.problem_type is ControllerProblemType.CONFLICT

    def test_start_environment_of_an_unknown_one_is_not_found(
        self, controller_client: ControllerClient
    ) -> None:
        with pytest.raises(ControllerProblem) as caught:
            controller_client.environments.start_environment("no-such-env")

        assert caught.value.problem_type is ControllerProblemType.NOT_FOUND

    def test_a_stop_frees_its_slot_at_the_nodes_cap(
        self, fake_controller: ServedFakeController, controller_client: ControllerClient
    ) -> None:
        fake_controller.add_environment("env-a", status="running")
        fake_controller.add_environment(ENV)
        fake_controller.capped()

        with pytest.raises(ControllerProblem) as caught:
            controller_client.environments.start_environment(ENV)
        controller_client.environments.stop_environment("env-a")

        assert caught.value.problem_type is ControllerProblemType.ADMISSION_BLOCKED
        assert controller_client.environments.start_environment(ENV).started is True

    def test_stop_environment(
        self, running: ServedFakeController, controller_client: ControllerClient
    ) -> None:
        assert controller_client.environments.stop_environment(ENV).status == "stopping"
        assert controller_client.environments.get_environment(ENV).status == "stopped"
        assert controller_client.environments.stop_environment(ENV).status == "stopped"

    def test_stop_environment_of_a_deleting_one_is_a_conflict(
        self, fake_controller: ServedFakeController, controller_client: ControllerClient
    ) -> None:
        fake_controller.add_environment(ENV, status="deleting")

        with pytest.raises(ControllerProblem) as caught:
            controller_client.environments.stop_environment(ENV)

        assert caught.value.problem_type is ControllerProblemType.CONFLICT

    def test_stop_environment_of_an_unknown_one_is_not_found(
        self, controller_client: ControllerClient
    ) -> None:
        with pytest.raises(ControllerProblem) as caught:
            controller_client.environments.stop_environment("no-such-env")

        assert caught.value.problem_type is ControllerProblemType.NOT_FOUND

    @pytest.mark.parametrize(
        "status", ["provisioning", "starting", "running", "stopping", "error"]
    )
    def test_kill_environment_stops_it_from_any_status(
        self,
        fake_controller: ServedFakeController,
        controller_client: ControllerClient,
        status: EnvironmentStatus,
    ) -> None:
        fake_controller.add_environment(ENV, status=status)

        killed = controller_client.environments.kill_environment(ENV)

        assert killed.status == "stopping"
        assert controller_client.environments.get_environment(ENV).status == "stopped"
        assert fake_controller.calls[0] == f"POST /environments/{ENV}/kill"

    def test_kill_environment_of_a_stopped_one_answers_it_unchanged(
        self, fake_controller: ServedFakeController, controller_client: ControllerClient
    ) -> None:
        fake_controller.add_environment(ENV)

        assert controller_client.environments.kill_environment(ENV).status == "stopped"

    @pytest.mark.parametrize(
        ("arrange", "problem_type"),
        [
            (lambda fake: fake.add_environment(ENV, status="deleting"), "conflict"),
            (lambda fake: None, "not-found"),
        ],
    )
    def test_kill_environment_refuses_as_a_stop_does(
        self,
        fake_controller: ServedFakeController,
        controller_client: ControllerClient,
        arrange: Callable[[ServedFakeController], Any],
        problem_type: str,
    ) -> None:
        arrange(fake_controller)

        with pytest.raises(ControllerProblem) as caught:
            controller_client.environments.kill_environment(ENV)

        assert caught.value.problem_type == problem_type
        assert caught.value.operation == f"kill environment {ENV}"

    @pytest.mark.parametrize("halt", ["stop_environment", "kill_environment"])
    def test_a_stop_and_a_kill_drop_the_errors_and_keep_the_warnings(
        self,
        fake_controller: ServedFakeController,
        controller_client: ControllerClient,
        halt: str,
    ) -> None:
        fake_controller.add_environment(ENV, status="error")
        fake_controller.add_issue(ENV, OUTDATED)
        fake_controller.add_issue(ENV, CANNOT_START)

        halted = getattr(controller_client.environments, halt)(ENV)

        assert halted.status_reason is None
        assert [issue.title for issue in halted.issues] == [OUTDATED["title"]]

    def test_create_environment_is_managed_by_pilots_client(
        self, fake_controller: ServedFakeController, controller_client: ControllerClient
    ) -> None:
        created = controller_client.environments.create_environment("example/Example")

        assert created.status == "provisioning"
        assert created.env_id.startswith("example-example-")
        assert (created.name, created.repo) == (None, "example/Example")
        assert created.managed_by == CLIENT_NAME
        assert fake_controller.calls == ["POST /environments"]
        environment = controller_client.environments.get_environment(created.env_id)
        assert (environment.status, environment.managed_by) == ("running", CLIENT_NAME)

    def test_create_environment_gives_it_its_name(
        self, controller_client: ControllerClient
    ) -> None:
        created = controller_client.environments.create_environment(
            "example/Example", "example"
        )

        assert created.name == "example"

    def test_create_environment_managed_by_none_sends_no_managed(
        self,
        fake_controller: ServedFakeController,
        controller_client: ControllerClient,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        sent: list[Any] = []
        request = controller_transport.requests.request

        def recorded(*args: Any, **kwargs: Any) -> Any:
            sent.append(kwargs["json"])
            return request(*args, **kwargs)

        monkeypatch.setattr(controller_transport.requests, "request", recorded)

        created = controller_client.environments.create_environment(
            "example/Example", managed=False
        )

        assert sent == [{"repo": "example/Example"}]
        assert (created.status, created.name, created.managed_by) == (
            "provisioning",
            None,
            None,
        )
        assert (
            controller_client.environments.get_environment(created.env_id).managed_by
            is None
        )

    def test_an_environment_pilot_did_not_create_is_managed_by_none(
        self, running: ServedFakeController, controller_client: ControllerClient
    ) -> None:
        assert controller_client.environments.get_environment(ENV).managed_by is None

    @pytest.mark.parametrize(
        ("repo", "name"),
        [
            ("Example", None),
            ("/Example", None),
            ("example/", None),
            ("example/Example/more", None),
            ("example/Example", "x" * 65),
            ("example/Example", "two\nlines"),
        ],
    )
    def test_create_environment_refuses_what_does_not_validate(
        self,
        fake_controller: ServedFakeController,
        controller_client: ControllerClient,
        repo: str,
        name: str | None,
    ) -> None:
        with pytest.raises(ControllerProblem) as caught:
            controller_client.environments.create_environment(repo, name)

        assert caught.value.problem_type is ControllerProblemType.VALIDATION_ERROR
        assert caught.value.operation == f"create an environment of {repo}"
        assert controller_client.environments.list_environments().items == []

    def test_create_environment_of_an_owner_not_whitelisted_is_refused(
        self, fake_controller: ServedFakeController, controller_client: ControllerClient
    ) -> None:
        fake_controller.not_whitelisted("Elsewhere")

        with pytest.raises(ControllerProblem) as caught:
            controller_client.environments.create_environment("elsewhere/Example")

        assert (
            caught.value.problem_type is ControllerProblemType.NAMESPACE_NOT_WHITELISTED
        )
        assert caught.value.cause.startswith(
            "the controller answered 403 namespace-not-whitelisted"
        )
        assert controller_client.environments.list_environments().items == []

    @pytest.mark.parametrize("name", ["  EXAMPLE ", "example-env-2"])
    def test_create_environment_under_another_ones_label_is_a_name_conflict(
        self,
        running: ServedFakeController,
        controller_client: ControllerClient,
        name: str,
    ) -> None:
        running.add_environment("example-env-2")

        with pytest.raises(ControllerProblem) as caught:
            controller_client.environments.create_environment("example/Example", name)

        assert caught.value.problem_type is ControllerProblemType.NAME_CONFLICT
        assert len(controller_client.environments.list_environments().items) == 2

    def test_create_environment_on_a_capped_node_is_admission_blocked(
        self, fake_controller: ServedFakeController, controller_client: ControllerClient
    ) -> None:
        fake_controller.capped()

        with pytest.raises(ControllerProblem) as caught:
            controller_client.environments.create_environment("example/Example")

        assert caught.value.problem_type is ControllerProblemType.ADMISSION_BLOCKED
        assert controller_client.environments.list_environments().items == []

    def test_create_environment_at_the_cap_is_counted_whatever_its_exemption(
        self, fake_controller: ServedFakeController, controller_client: ControllerClient
    ) -> None:
        fake_controller.exempt_repository("example/Store")
        fake_controller.add_environment("env-a", status="running")
        fake_controller.capped()

        with pytest.raises(ControllerProblem) as caught:
            controller_client.environments.create_environment("example/Store")
        controller_client.environments.stop_environment("env-a")
        created = controller_client.environments.create_environment("example/Store")

        assert caught.value.problem_type is ControllerProblemType.ADMISSION_BLOCKED
        assert created.exempt is False
        assert (
            controller_client.environments.get_environment(created.env_id).exempt
            is True
        )

    def test_reset_environment_of_a_stopped_one_brings_it_up_cleared(
        self, fake_controller: ServedFakeController, controller_client: ControllerClient
    ) -> None:
        fake_controller.add_environment(ENV)

        reset = controller_client.environments.reset_environment(ENV)

        assert reset.status == "starting"
        assert fake_controller.calls == [f"POST /environments/{ENV}/reset"]
        assert fake_controller.environment(ENV).resets == 1
        environment = controller_client.environments.get_environment(ENV)
        assert environment.status == "running"
        assert environment.pod is not None and environment.pod.started_at is not None

    def test_reset_environment_clears_the_issues_as_a_start_does(
        self, fake_controller: ServedFakeController, controller_client: ControllerClient
    ) -> None:
        fake_controller.add_environment(ENV)
        fake_controller.add_issue(ENV, OUTDATED)
        fake_controller.add_issue(ENV, CANNOT_START)

        reset = controller_client.environments.reset_environment(ENV)
        settled = controller_client.environments.get_environment(ENV)

        assert (reset.status, reset.issues) == ("starting", [])
        assert (settled.status, settled.issues) == ("running", [])

    @pytest.mark.parametrize(
        "status",
        ["provisioning", "starting", "running", "stopping", "deleting", "error"],
    )
    def test_reset_environment_of_one_not_stopped_is_a_conflict(
        self,
        fake_controller: ServedFakeController,
        controller_client: ControllerClient,
        status: EnvironmentStatus,
    ) -> None:
        fake_controller.add_environment(ENV, status=status)

        with pytest.raises(ControllerProblem) as caught:
            controller_client.environments.reset_environment(ENV)

        assert caught.value.problem_type is ControllerProblemType.CONFLICT
        assert fake_controller.environment(ENV).resets == 0
        assert fake_controller.environment(ENV).status == status

    @pytest.mark.parametrize("node", [True, False])
    def test_reset_environment_on_a_capped_node_is_admission_blocked(
        self,
        fake_controller: ServedFakeController,
        controller_client: ControllerClient,
        node: bool,
    ) -> None:
        fake_controller.add_environment(ENV)
        fake_controller.capped(None if node else ENV)

        with pytest.raises(ControllerProblem) as caught:
            controller_client.environments.reset_environment(ENV)

        assert caught.value.problem_type is ControllerProblemType.ADMISSION_BLOCKED
        assert fake_controller.environment(ENV).resets == 0
        assert fake_controller.environment(ENV).status == "stopped"

    def test_reset_environment_of_an_exempt_one_is_never_capped(
        self, fake_controller: ServedFakeController, controller_client: ControllerClient
    ) -> None:
        fake_controller.add_environment(ENV, exempt=True)
        fake_controller.capped()

        assert (
            controller_client.environments.reset_environment(ENV).status == "starting"
        )

    def test_reset_environment_of_an_unknown_one_is_not_found(
        self, controller_client: ControllerClient
    ) -> None:
        with pytest.raises(ControllerProblem) as caught:
            controller_client.environments.reset_environment("no-such-env")

        assert caught.value.problem_type is ControllerProblemType.NOT_FOUND
        assert caught.value.operation == "reset environment no-such-env"

    def test_restart_environment_answers_its_new_pod_once_there(
        self, running: ServedFakeController, controller_client: ControllerClient
    ) -> None:
        old = running.environment(ENV).pod_started_at

        outcome = controller_client.environments.restart_environment(
            ENV, wait="settled", wait_ms=10_000
        )

        assert outcome.answered is True
        assert outcome.environment.status == "running"
        pod = outcome.environment.pod
        assert pod is not None and pod.started_at is not None and old is not None
        assert pod.started_at == running.environment(ENV).pod_started_at > old
        assert running.calls == [
            f"POST /environments/{ENV}/restart?wait=settled&waitMs=10000"
        ]

    def test_restart_environment_whose_wait_runs_out_is_not_answered(
        self, running: ServedFakeController, controller_client: ControllerClient
    ) -> None:
        running.settle_starts(ENV, None)

        outcome = controller_client.environments.restart_environment(
            ENV, wait="ready", wait_ms=100
        )

        assert outcome.answered is False
        assert outcome.environment.status == "starting"

    def test_restart_environment_of_one_not_running_is_a_conflict(
        self, fake_controller: ServedFakeController, controller_client: ControllerClient
    ) -> None:
        fake_controller.add_environment(ENV)

        with pytest.raises(ControllerProblem) as caught:
            controller_client.environments.restart_environment(ENV, wait="settled")

        assert caught.value.problem_type is ControllerProblemType.CONFLICT
        assert caught.value.operation == f"restart environment {ENV}"
        assert fake_controller.environment(ENV).status == "stopped"

    def test_restart_environment_at_the_cap_is_refused_before_its_stop(
        self, running: ServedFakeController, controller_client: ControllerClient
    ) -> None:
        pod = running.environment(ENV).pod_started_at
        running.capped(ENV)

        with pytest.raises(ControllerProblem) as caught:
            controller_client.environments.restart_environment(ENV, wait="settled")

        assert caught.value.problem_type is ControllerProblemType.ADMISSION_BLOCKED
        environment = running.environment(ENV)
        assert (environment.status, environment.pod_started_at) == ("running", pod)

    def test_restart_environment_of_an_unknown_one_is_not_found(
        self, controller_client: ControllerClient
    ) -> None:
        with pytest.raises(ControllerProblem) as caught:
            controller_client.environments.restart_environment(
                "no-such-env", wait="settled"
            )

        assert caught.value.problem_type is ControllerProblemType.NOT_FOUND

    def test_schedule_restart_answers_before_the_bring_up(
        self, running: ServedFakeController, controller_client: ControllerClient
    ) -> None:
        old = running.environment(ENV).pod_started_at
        running.settle_starts(ENV, None)

        answered = controller_client.environments.schedule_restart(ENV)

        assert answered.status == "running"
        assert answered.pod is not None and answered.pod.started_at == old
        environment = running.environment(ENV)
        assert environment.status == "starting"
        assert old is not None and environment.pod_started_at is not None
        assert environment.pod_started_at > old
        assert running.calls == [f"POST /environments/{ENV}/restart"]

    def test_schedule_restart_answers_with_the_issues_cleared_as_a_start_does(
        self, running: ServedFakeController, controller_client: ControllerClient
    ) -> None:
        """KubeCoder's restart answers its start's snapshot, taken after the
        start clears the issues, while the old pod still runs."""
        running.add_issue(ENV, OUTDATED)

        answered = controller_client.environments.schedule_restart(ENV)

        assert (answered.status, answered.issues) == ("running", [])
        assert controller_client.environments.get_environment(ENV).issues == []

    @pytest.mark.parametrize(
        ("arrange", "problem_type"),
        [
            (lambda fake: fake.add_environment(ENV), "conflict"),
            (
                lambda fake: (
                    fake.add_environment(ENV, status="running"),
                    fake.capped(ENV),
                ),
                "admission-blocked",
            ),
            (lambda fake: None, "not-found"),
        ],
    )
    def test_schedule_restart_refuses_as_a_held_restart_does(
        self,
        fake_controller: ServedFakeController,
        controller_client: ControllerClient,
        arrange: Callable[[ServedFakeController], Any],
        problem_type: str,
    ) -> None:
        arrange(fake_controller)

        with pytest.raises(ControllerProblem) as caught:
            controller_client.environments.schedule_restart(ENV)

        assert caught.value.problem_type == problem_type
        assert caught.value.operation == f"restart environment {ENV}"

    @pytest.mark.parametrize("header", [None, "maybe"])
    def test_a_restart_answer_without_its_wait_verdict_is_a_failing_upstream(
        self, health_service: HealthService, header: str | None
    ) -> None:
        environment = {**ENVIRONMENT, "status": "running"}
        headers = [("Content-Type", "application/json")]
        if header is not None:
            headers.append((WAIT_HEADER, header))
        body = [json.dumps(environment).encode()]
        with scripted("202 Accepted", headers, body) as url:
            client = client_at(url, "t", health_service, ControllerOutage())
            with pytest.raises(ExternalServiceException) as caught:
                client.environments.restart_environment(ENV, wait="settled")

        assert not isinstance(caught.value, ControllerProblem)
        assert caught.value.cause == (
            f"the answer's {WAIT_HEADER} is {header!r}, not answered or not-answered"
        )

    def test_image_drift_reads_the_stale_and_the_unchecked(
        self, running: ServedFakeController, controller_client: ControllerClient
    ) -> None:
        running.image_drift(
            ENV,
            stale=[
                {
                    "kind": "image-volume",
                    "name": "home-local",
                    "image": "registry.example/home-local:latest",
                }
            ],
            unchecked=[
                {"kind": "container", "name": "dev", "image": "registry.example/dev:1"}
            ],
        )

        drift = controller_client.environments.image_drift(ENV)

        assert [(i.kind, i.name, i.image) for i in drift.stale] == [
            ("image-volume", "home-local", "registry.example/home-local:latest")
        ]
        assert [(i.kind, i.name, i.image) for i in drift.unchecked] == [
            ("container", "dev", "registry.example/dev:1")
        ]
        assert running.calls == [f"GET /environments/{ENV}/image-drift"]

    def test_image_drift_of_one_with_no_pod_is_none(
        self, fake_controller: ServedFakeController, controller_client: ControllerClient
    ) -> None:
        fake_controller.add_environment(ENV)

        drift = controller_client.environments.image_drift(ENV)

        assert (drift.stale, drift.unchecked) == ([], [])

    def test_image_drift_of_an_unknown_one_is_not_found(
        self, controller_client: ControllerClient
    ) -> None:
        with pytest.raises(ControllerProblem) as caught:
            controller_client.environments.image_drift("no-such-env")

        assert caught.value.problem_type is ControllerProblemType.NOT_FOUND
        assert (
            caught.value.operation == "read the image drift of environment no-such-env"
        )

    def test_timer_run_environments_names_each_run_in_flight_where_it_runs(
        self, fake_controller: ServedFakeController, controller_client: ControllerClient
    ) -> None:
        assert controller_client.environments.timer_run_environments() == frozenset()
        fake_controller.timer_run("timer-1", "env-a")
        fake_controller.timer_run("timer-2")
        fake_controller.timer_run("timer-3", "env-c")
        fake_controller.timer_run("timer-3", on=False)
        fake_controller.timer_run("timer-4", "env-d", repo="example/Other")

        assert controller_client.environments.timer_run_environments() == {
            "env-a",
            "env-d",
        }
        assert fake_controller.calls[-1] == "GET /timers"

    def test_recent_repositories_are_the_last_created_for_the_latest_first(
        self, fake_controller: ServedFakeController, controller_client: ControllerClient
    ) -> None:
        assert controller_client.environments.recent_repositories() == []
        fake_controller.recent_repositories(["example/A", "example/B"])

        controller_client.environments.create_environment("example/B", managed=False)
        controller_client.environments.create_environment("example/C")

        assert controller_client.environments.recent_repositories() == [
            "example/C",
            "example/B",
            "example/A",
        ]
        assert fake_controller.calls[-1] == "GET /repos/recent"

    def test_recent_repositories_hold_ten(
        self, fake_controller: ServedFakeController, controller_client: ControllerClient
    ) -> None:
        fake_controller.recent_repositories([f"example/R{n}" for n in range(10)])

        controller_client.environments.create_environment("example/New", managed=False)

        recent = controller_client.environments.recent_repositories()
        assert recent == ["example/New", *(f"example/R{n}" for n in range(9))]

    @pytest.mark.parametrize(
        ("query", "found"),
        [
            ("pil", ["pvginkel/PilotApp", "pvginkel/PilotAppSpecs", "example/Pilot"]),
            ("PilotApp", ["pvginkel/PilotApp", "pvginkel/PilotAppSpecs"]),
            ("example pil", ["example/Pilot"]),
            ("pvg", ["pvginkel/PilotApp", "pvginkel/PilotAppSpecs"]),
            ("recipes x", []),
            ("  ", []),
        ],
    )
    def test_search_repositories_matches_every_word_on_the_owner_or_the_name(
        self,
        fake_controller: ServedFakeController,
        controller_client: ControllerClient,
        query: str,
        found: list[str],
    ) -> None:
        fake_controller.repositories(
            [
                "pvginkel/PilotApp",
                "pvginkel/PilotAppSpecs",
                "example/Pilot",
                "example/Recipes",
            ]
        )

        assert controller_client.environments.search_repositories(query) == found
        assert fake_controller.calls[-1].startswith("GET /repos?q=")

    def test_search_repositories_while_github_does_not_answer_is_a_problem(
        self,
        fake_controller: ServedFakeController,
        controller_client: ControllerClient,
        controller_outage: ControllerOutage,
    ) -> None:
        fake_controller.repositories(["example/Example"])
        fake_controller.github_unreachable()

        with pytest.raises(ControllerProblem) as caught:
            controller_client.environments.search_repositories("example")

        assert caught.value.problem_type is ControllerProblemType.GITHUB_UNREACHABLE
        assert (caught.value.title, caught.value.detail) == (
            "GitHub could not be reached",
            "no whitelisted namespace could be enumerated",
        )
        assert not controller_outage.holds

    @pytest.mark.parametrize(
        ("name", "stored"),
        [(" Example ", "Example"), ("", None), ("   ", None)],
    )
    def test_rename_environment_sets_its_name_or_clears_it_when_blank(
        self,
        running: ServedFakeController,
        controller_client: ControllerClient,
        name: str,
        stored: str | None,
    ) -> None:
        renamed = controller_client.environments.rename_environment(ENV, name)

        assert renamed.name == stored
        assert controller_client.environments.get_environment(ENV).name == stored
        assert running.calls[0] == f"POST /environments/{ENV}/rename"

    @pytest.mark.parametrize("name", ["OTHER", "example-env-3"])
    def test_rename_environment_to_another_ones_label_is_a_name_conflict(
        self,
        running: ServedFakeController,
        controller_client: ControllerClient,
        name: str,
    ) -> None:
        running.add_environment("example-env-2", name="other")
        running.add_environment("example-env-3")

        with pytest.raises(ControllerProblem) as caught:
            controller_client.environments.rename_environment(ENV, name)

        assert caught.value.problem_type is ControllerProblemType.NAME_CONFLICT
        assert running.environment(ENV).name == "Example"

    def test_rename_environment_to_its_own_label_is_no_conflict(
        self, fake_controller: ServedFakeController, controller_client: ControllerClient
    ) -> None:
        fake_controller.add_environment(ENV)

        assert controller_client.environments.rename_environment(
            ENV, ENV.upper()
        ).name == (ENV.upper())

    @pytest.mark.parametrize("name", ["x" * 65, "a\tb"])
    def test_rename_environment_to_a_name_that_does_not_validate_is_refused(
        self,
        running: ServedFakeController,
        controller_client: ControllerClient,
        name: str,
    ) -> None:
        with pytest.raises(ControllerProblem) as caught:
            controller_client.environments.rename_environment(ENV, name)

        assert caught.value.problem_type is ControllerProblemType.VALIDATION_ERROR

    def test_rename_environment_of_a_deleting_one_is_a_conflict(
        self, fake_controller: ServedFakeController, controller_client: ControllerClient
    ) -> None:
        fake_controller.add_environment(ENV, status="deleting")

        with pytest.raises(ControllerProblem) as caught:
            controller_client.environments.rename_environment(ENV, "")

        assert caught.value.problem_type is ControllerProblemType.CONFLICT

    def test_rename_environment_of_an_unknown_one_is_not_found(
        self, controller_client: ControllerClient
    ) -> None:
        with pytest.raises(ControllerProblem) as caught:
            controller_client.environments.rename_environment("no-such-env", "Example")

        assert caught.value.problem_type is ControllerProblemType.NOT_FOUND

    def test_delete_environment(
        self, running: ServedFakeController, controller_client: ControllerClient
    ) -> None:
        controller_client.environments.delete_environment(ENV)

        assert running.calls == [f"DELETE /environments/{ENV}"]
        assert controller_client.environments.list_environments().items == []

    def test_delete_environment_of_one_already_gone_is_done(
        self, fake_controller: ServedFakeController, controller_client: ControllerClient
    ) -> None:
        controller_client.environments.delete_environment("no-such-env")

        assert fake_controller.calls == ["DELETE /environments/no-such-env"]

    def test_delete_environment_refused_otherwise_raises(
        self, health_service: HealthService
    ) -> None:
        with scripted(*problem(409, "conflict")) as url:
            client = client_at(url, "t", health_service, ControllerOutage())
            with pytest.raises(ControllerProblem) as caught:
                client.environments.delete_environment(ENV)

        assert caught.value.problem_type is ControllerProblemType.CONFLICT
        assert caught.value.operation == f"delete environment {ENV}"
