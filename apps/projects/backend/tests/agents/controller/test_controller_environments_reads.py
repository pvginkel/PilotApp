"""The reads of the controller's client on environments, against the fake over real HTTP (design 2 §12, §14)."""

import json
import threading
import time
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

import pytest

from app.agents.controller_fleet_stream import SessionsFrame, StateFrame, UsageFrame
from app.agents.controller_shapes import (
    ApplicationPort,
    ControllerEnvironment,
    DeclaredRepo,
    EnvironmentEditor,
    EnvironmentIssue,
    ExposedPort,
    LaunchFolders,
    ReportedEnvironment,
    ServicePorts,
    SetupStatus,
    SetupStep,
)
from app.core_exceptions import ExternalServiceException
from app.services.controller_outage import ControllerOutage
from app.services.controller_problems import ControllerProblem, ControllerProblemType
from app.services.fake_controller_records import CLONE_HOST
from app.services.health_service import HealthService
from tests.support.controller_answers import (
    CANNOT_START,
    ENV,
    ENVIRONMENT,
    OUTDATED,
    scripted,
)
from tests.support.fake_controller import (
    ControllerClient,
    ServedFakeController,
    client_at,
)


class TestControllerEnvironments:
    def test_list_environments_is_empty_on_an_empty_fleet(
        self, controller_client: ControllerClient
    ) -> None:
        listing = controller_client.environments.list_environments()

        assert listing.items == []
        assert listing.unprojectable == []

    def test_list_environments_reads_what_pilot_keeps(
        self, fake_controller: ServedFakeController, controller_client: ControllerClient
    ) -> None:
        fake_controller.add_environment(
            "env-a", name="A", status="running", exempt=True
        )
        fake_controller.add_environment("env-b", repo="example/Other")
        fake_controller.restart("env-a")
        fake_controller.set_status("env-a", "running")

        a, b = controller_client.environments.list_environments().items

        assert (a.env_id, a.name, a.status, a.exempt) == ("env-a", "A", "running", True)
        assert a.pod is not None and a.pod.restart_count == 1
        assert a.pod.restart_reason == "Error"
        assert a.pod.started_at == fake_controller.environment("env-a").pod_started_at
        assert a.pod.started_at is not None and a.pod.started_at.tzinfo is not None
        assert (b.env_id, b.name, b.repo, b.status) == (
            "env-b",
            None,
            "example/Other",
            "stopped",
        )
        assert b.exempt is False
        assert b.pod is None

    def test_list_environments_reads_the_mode_and_the_last_use(
        self, fake_controller: ServedFakeController, controller_client: ControllerClient
    ) -> None:
        used = datetime(2026, 3, 1, 9, 30, tzinfo=UTC)
        fake_controller.add_environment("env-a", status="running")
        fake_controller.add_environment("env-b")
        fake_controller.add_environment("env-c", status="running")
        fake_controller.last_use("env-a", at=used)
        fake_controller.set_mode("env-b", "recovery")
        fake_controller.last_use("env-c", in_use=True)
        before = datetime.now(UTC).replace(microsecond=0)

        a, b, c = controller_client.environments.list_environments().items

        assert (a.mode, a.last_env_activity) == ("normal", used)
        assert (b.mode, b.last_env_activity) == ("recovery", None)
        assert c.last_env_activity is not None and c.last_env_activity >= before

    def test_every_read_carries_the_controllers_reason_and_issues(
        self, fake_controller: ServedFakeController, controller_client: ControllerClient
    ) -> None:
        fake_controller.add_environment(ENV, status="error")
        with controller_client.environments.open_fleet_stream() as stream:
            frames = iter(stream)
            assert isinstance(next(frames), UsageFrame)
            assert isinstance(next(frames), SessionsFrame)
            fake_controller.add_issue(ENV, OUTDATED)
            fake_controller.add_issue(ENV, CANNOT_START)
            next(frames)
            framed = next(frames)
        (listed,) = controller_client.environments.list_environments().items
        read = controller_client.environments.get_environment(ENV)

        assert isinstance(framed, StateFrame)
        for environment in (framed.environment, listed, read):
            assert environment.status_reason == "image pull backoff"
            assert environment.issues == [
                EnvironmentIssue(
                    severity="warning", title="The environment runs an outdated worker"
                ),
                EnvironmentIssue(
                    severity="error",
                    title="The environment's pod cannot start",
                    detail="image pull backoff",
                    time=datetime(2026, 12, 9, 14, 2, tzinfo=UTC),
                ),
            ]

    def test_the_reason_while_it_comes_up_is_the_controllers_phrase(
        self, fake_controller: ServedFakeController, controller_client: ControllerClient
    ) -> None:
        fake_controller.add_environment(ENV)
        fake_controller.settle_starts(ENV, None)

        started = controller_client.environments.start_environment(ENV).environment
        fake_controller.set_reason(ENV, "Starting pod")
        starting = controller_client.environments.get_environment(ENV)
        fake_controller.set_status(ENV, "running")
        running = controller_client.environments.get_environment(ENV)

        assert (started.status, started.status_reason) == ("starting", None)
        assert (starting.status, starting.status_reason) == ("starting", "Starting pod")
        assert (running.status, running.status_reason) == ("running", None)

    def test_an_error_with_no_detail_gives_no_reason(
        self, fake_controller: ServedFakeController, controller_client: ControllerClient
    ) -> None:
        fake_controller.add_environment(ENV)
        fake_controller.settle_starts(ENV, None)
        controller_client.environments.start_environment(ENV)
        fake_controller.set_reason(ENV, "Starting pod")
        fake_controller.add_issue(
            ENV, {"severity": "error", "title": "Bring-up failed", "detail": None}
        )

        environment = controller_client.environments.get_environment(ENV)

        assert environment.status_reason is None
        assert [issue.title for issue in environment.issues] == ["Bring-up failed"]

    def test_a_bring_up_clears_the_issues_and_one_that_fails_records_its_own(
        self, fake_controller: ServedFakeController, controller_client: ControllerClient
    ) -> None:
        fake_controller.add_environment(ENV, status="error")
        fake_controller.add_issue(ENV, OUTDATED)
        fake_controller.add_issue(ENV, CANNOT_START)
        fake_controller.settle_starts(
            ENV, "error", {"severity": "error", "title": "Bring-up failed"}
        )

        started = controller_client.environments.start_environment(ENV).environment
        settled = controller_client.environments.get_environment(ENV)

        assert (started.status, started.issues) == ("starting", [])
        assert settled.status == "error"
        assert settled.issues == [
            EnvironmentIssue(severity="error", title="Bring-up failed")
        ]

    def test_every_read_carries_what_the_rows_tooltip_shows(
        self, fake_controller: ServedFakeController, controller_client: ControllerClient
    ) -> None:
        fake_controller.add_environment(ENV, status="running")
        fake_controller.setup_steps(
            ENV,
            [
                {"command": "uv sync", "status": "succeeded"},
                {
                    "command": "pnpm install",
                    "status": "failed",
                    "output_tail": "ERR_PNPM_FETCH_404",
                },
                {"command": "make", "status": "running"},
            ],
        )
        with controller_client.environments.open_fleet_stream() as stream:
            frames = iter(stream)
            assert isinstance(next(frames), UsageFrame)
            assert isinstance(next(frames), SessionsFrame)
            fake_controller.set_ports(
                ENV,
                ports=[{"name": "web", "port": 5000, "url": "http://env.home:5000"}],
                services=[
                    {
                        "name": "minio",
                        "exposed_ports": [
                            {"port": 9000, "url": "http://env.home:9000"},
                            {"port": 9001},
                        ],
                    }
                ],
            )
            framed = next(frames)
        (listed,) = controller_client.environments.list_environments().items
        read = controller_client.environments.get_environment(ENV)

        assert isinstance(framed, StateFrame)
        for environment in (framed.environment, listed, read):
            assert (environment.ref, environment.profile) == ("main", "default")
            assert environment.setup == SetupStatus(
                overall="failed",
                steps=[
                    SetupStep(command="uv sync", status="succeeded"),
                    SetupStep(
                        command="pnpm install",
                        status="failed",
                        output_tail="ERR_PNPM_FETCH_404",
                    ),
                    SetupStep(command="make", status="running"),
                ],
            )
            assert environment.ports == [
                ApplicationPort(name="web", port=5000, url="http://env.home:5000")
            ]
            assert environment.services == [
                ServicePorts(
                    name="minio",
                    exposed_ports=[
                        ExposedPort(port=9000, url="http://env.home:9000"),
                        ExposedPort(port=9001),
                    ],
                )
            ]

    def test_every_read_carries_the_environments_editor(
        self, running: ServedFakeController, controller_client: ControllerClient
    ) -> None:
        with controller_client.environments.open_fleet_stream() as stream:
            frames = iter(stream)
            assert isinstance(next(frames), UsageFrame)
            assert isinstance(next(frames), SessionsFrame)
            running.set_editor(
                ENV,
                address="10.42.3.17:44558",
                opens="/work/Example/Example.code-workspace",
            )
            framed = next(frames)
        (listed,) = controller_client.environments.list_environments().items
        read = controller_client.environments.get_environment(ENV)
        started = controller_client.environments.start_environment(ENV).environment

        assert isinstance(framed, StateFrame)
        for environment in (framed.environment, listed, read, started):
            assert environment.editor == EnvironmentEditor(
                state="running",
                address="10.42.3.17:44558",
                base_path=f"/code/{ENV}",
                opens="/work/Example/Example.code-workspace",
            )

    @pytest.mark.parametrize("state", ["none", "starting", "failed"])
    def test_an_editor_not_running_has_its_base_path_alone(
        self,
        running: ServedFakeController,
        controller_client: ControllerClient,
        state: str,
    ) -> None:
        running.set_editor(ENV, state)

        environment = controller_client.environments.get_environment(ENV)

        assert environment.editor == EnvironmentEditor(
            state=state, address=None, base_path=f"/code/{ENV}", opens=None
        )

    def test_an_editor_state_pilot_does_not_know_fails_no_read(
        self, running: ServedFakeController, controller_client: ControllerClient
    ) -> None:
        running.set_editor(ENV, "updating")

        (listed,) = controller_client.environments.list_environments().items
        read = controller_client.environments.get_environment(ENV)

        assert isinstance(listed, ControllerEnvironment)
        assert (listed.status, listed.editor.state) == ("running", "updating")
        assert read.editor == listed.editor

    def test_a_new_pod_has_reported_no_setup_and_a_stopped_one_none(
        self, running: ServedFakeController, controller_client: ControllerClient
    ) -> None:
        running.setup_steps(ENV, [{"command": "uv sync", "status": "failed"}])
        controller_client.environments.stop_environment(ENV)
        stopped = controller_client.environments.get_environment(ENV)
        controller_client.environments.start_environment(ENV)
        started = controller_client.environments.get_environment(ENV)

        assert stopped.setup is None
        assert started.setup == SetupStatus(overall="succeeded", steps=[])

    def test_one_in_recovery_has_no_ref_no_ports_and_no_services(
        self, running: ServedFakeController, controller_client: ControllerClient
    ) -> None:
        running.set_ports(
            ENV,
            ports=[{"name": "web", "port": 5000}],
            services=[{"name": "postgres", "exposed_ports": []}],
        )
        running.set_mode(ENV, "recovery")

        environment = controller_client.environments.get_environment(ENV)

        assert (environment.ref, environment.ports, environment.services) == (
            None,
            [],
            [],
        )
        assert environment.repos[0].dir == "/work/Example"

    def test_list_environments_reads_each_ones_declared_repos(
        self, fake_controller: ServedFakeController, controller_client: ControllerClient
    ) -> None:
        fake_controller.add_environment(
            "env-a",
            repo="example/RecipeBox",
            extras=[
                {
                    "url": "git@github.com:example/RecipeBoxSpecs.git",
                    "dir": "/work/specs",
                    "shared": True,
                }
            ],
        )
        fake_controller.add_environment("env-b", repo="example/Other")

        a, b = controller_client.environments.list_environments().items

        assert a.repos == [
            DeclaredRepo(
                url=f"{CLONE_HOST}/example/RecipeBox.git",
                dir="/work/RecipeBox",
                shared=False,
            ),
            DeclaredRepo(
                url="git@github.com:example/RecipeBoxSpecs.git",
                dir="/work/specs",
                shared=True,
            ),
        ]
        assert [repo.dir for repo in b.repos] == ["/work/Other"]

    def test_an_environment_declaring_no_repo_does_not_parse(
        self, health_service: HealthService
    ) -> None:
        environment = {**ENVIRONMENT, "repos": []}
        body = [json.dumps({"items": [environment], "unprojectable": []}).encode()]
        headers = [("Content-Type", "application/json")]
        with scripted("200 OK", headers, body) as url:
            client = client_at(url, "t", health_service, ControllerOutage())
            with pytest.raises(ExternalServiceException) as caught:
                client.environments.list_environments()

        assert caught.value.cause.startswith("the controller's answer does not parse")

    def test_list_environments_gives_one_in_a_status_pilot_does_not_know_as_reported(
        self, fake_controller: ServedFakeController, controller_client: ControllerClient
    ) -> None:
        fake_controller.add_environment("env-a", status="running")
        fake_controller.add_environment("env-b", status="running")
        fake_controller.serve_status("env-b", "hibernating")

        a, b = controller_client.environments.list_environments().items

        assert isinstance(a, ControllerEnvironment) and a.status == "running"
        assert not isinstance(b, ControllerEnvironment)
        assert isinstance(b, ReportedEnvironment)
        assert (b.env_id, b.status, b.exempt) == ("env-b", "hibernating", False)

    def test_a_wrong_credential_is_a_failure_no_caller_switches_on(
        self, fake_controller: ServedFakeController, health_service: HealthService
    ) -> None:
        client = client_at(
            fake_controller.url, "not-the-token", health_service, ControllerOutage()
        )

        with pytest.raises(ExternalServiceException) as caught:
            client.environments.list_environments()

        assert not isinstance(caught.value, ControllerProblem)
        assert caught.value.cause.startswith(
            "the controller answered 401 unauthenticated"
        )

    def test_the_credential_is_sent_as_a_bearer(
        self, fake_controller: ServedFakeController, controller_client: ControllerClient
    ) -> None:
        controller_client.environments.list_environments()

        assert fake_controller.calls == ["GET /environments"]

    def test_get_environment(
        self, running: ServedFakeController, controller_client: ControllerClient
    ) -> None:
        environment = controller_client.environments.get_environment(ENV)

        assert (environment.env_id, environment.status) == (ENV, "running")
        assert environment.setup_running is False

    def test_get_environment_of_an_unknown_one_is_not_found(
        self, controller_client: ControllerClient
    ) -> None:
        with pytest.raises(ControllerProblem) as caught:
            controller_client.environments.get_environment("no-such-env")

        assert caught.value.problem_type is ControllerProblemType.NOT_FOUND
        assert caught.value.operation == "read environment no-such-env"
        assert caught.value.cause == (
            "the controller answered 404 not-found: no environment no-such-env"
        )

    def test_get_environment_waits_until_it_is_there(
        self, fake_controller: ServedFakeController, controller_client: ControllerClient
    ) -> None:
        fake_controller.add_environment(ENV, status="starting")
        threading.Timer(0.2, fake_controller.set_status, (ENV, "running")).start()

        environment = controller_client.environments.get_environment(
            ENV, wait="settled", wait_ms=10_000
        )

        assert environment.status == "running"
        assert fake_controller.calls == [
            f"GET /environments/{ENV}?wait=settled&waitMs=10000"
        ]

    def test_get_environment_wait_ends_early_on_an_error(
        self, fake_controller: ServedFakeController, controller_client: ControllerClient
    ) -> None:
        fake_controller.add_environment(ENV, status="starting")
        threading.Timer(0.2, fake_controller.set_status, (ENV, "error")).start()

        started = time.perf_counter()
        environment = controller_client.environments.get_environment(
            ENV, wait="ready", wait_ms=10_000
        )

        assert environment.status == "error"
        assert time.perf_counter() - started < 5

    def test_get_environment_answers_the_snapshot_when_the_wait_runs_out(
        self, fake_controller: ServedFakeController, controller_client: ControllerClient
    ) -> None:
        fake_controller.add_environment(ENV, status="starting")

        environment = controller_client.environments.get_environment(
            ENV, wait="ready", wait_ms=100
        )

        assert environment.status == "starting"

    def test_list_sessions(
        self,
        running: ServedFakeController,
        controller_client: ControllerClient,
        session_name: str,
    ) -> None:
        assert controller_client.environments.list_sessions(ENV)[0].working is False

        controller_client.sessions.send_message(ENV, session_name, "Check the badge.")

        (view,) = controller_client.environments.list_sessions(ENV)
        assert (view.name, view.mode, view.state, view.working) == (
            session_name,
            "headless",
            "running",
            True,
        )
        assert view.title

    def test_list_sessions_of_an_unreachable_worker(
        self, running: ServedFakeController, controller_client: ControllerClient
    ) -> None:
        running.unreachable(ENV)

        with pytest.raises(ControllerProblem) as caught:
            controller_client.environments.list_sessions(ENV)

        assert caught.value.problem_type is ControllerProblemType.WORKER_UNREACHABLE
        assert caught.value.cause.startswith(
            "the controller answered 502 worker-unreachable"
        )

    def test_list_launch_folders_answers_the_environments_folders(
        self, running: ServedFakeController, controller_client: ControllerClient
    ) -> None:
        default = controller_client.environments.list_launch_folders(ENV)
        running.set_folders(
            ENV, ["Example/docs", "Example", "/opt/tools"], configured_cwd="Example"
        )

        assert default == LaunchFolders(cwds=["Example"], configured_cwd="Example")
        assert controller_client.environments.list_launch_folders(ENV) == LaunchFolders(
            cwds=["Example/docs", "Example", "/opt/tools"], configured_cwd="Example"
        )
        assert running.calls[-1] == f"GET /environments/{ENV}/sessions/cwds"

    @pytest.mark.parametrize(
        "arrange",
        [
            lambda fake: fake.add_environment(ENV, status="stopped"),
            lambda fake: fake.add_environment(ENV, status="starting"),
            lambda fake: fake.add_environment(ENV, status="error"),
            lambda fake: (
                fake.add_environment(ENV, status="running"),
                fake.unreachable(ENV),
            ),
        ],
        ids=["stopped", "starting", "error", "worker-unreachable"],
    )
    def test_list_launch_folders_in_every_status_and_off_no_worker(
        self,
        fake_controller: ServedFakeController,
        controller_client: ControllerClient,
        arrange: Callable[[ServedFakeController], Any],
    ) -> None:
        arrange(fake_controller)

        assert controller_client.environments.list_launch_folders(ENV) == LaunchFolders(
            cwds=["Example"], configured_cwd="Example"
        )

    @pytest.mark.parametrize(
        "arrange",
        [
            lambda fake: None,
            lambda fake: (
                fake.add_environment(ENV, status="running"),
                fake.unreadable(ENV),
            ),
        ],
        ids=["absent", "unreadable"],
    )
    def test_list_launch_folders_of_one_it_does_not_have_is_not_found(
        self,
        fake_controller: ServedFakeController,
        controller_client: ControllerClient,
        arrange: Callable[[ServedFakeController], Any],
    ) -> None:
        arrange(fake_controller)

        with pytest.raises(ControllerProblem) as caught:
            controller_client.environments.list_launch_folders(ENV)

        assert caught.value.problem_type is ControllerProblemType.NOT_FOUND
        assert caught.value.operation == f"list the launch folders of environment {ENV}"
