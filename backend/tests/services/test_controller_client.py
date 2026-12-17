"""The controller's client against the fake over real HTTP and SSE (design 2 §12, §14)."""

import hashlib
import json
import threading
import time
from collections.abc import Callable, Iterable, Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from flask import Flask
from werkzeug.serving import make_server

from app.core_exceptions import ExternalServiceException
from app.services import controller_client as controller_client_module
from app.services.container import ServiceContainer
from app.services.controller_client import (
    CONTENT_SHA256_HEADER,
    FILE_SIZE_CAP,
    LISTING_PAGE_CAP,
    WAIT_HEADER,
    ControllerClient,
)
from app.services.controller_outage import ControllerOutage
from app.services.controller_shapes import (
    ApplicationPort,
    ControllerEnvironment,
    ControllerProblem,
    ControllerProblemType,
    ControllerUnreachable,
    ControllerUsageReading,
    ControllerUsageWindow,
    DeclaredRepo,
    EnvironmentIssue,
    EnvironmentStatus,
    ExposedPort,
    FileContent,
    HeadlessCreateRequest,
    LaunchFolders,
    ReportedEnvironment,
    ReportedUsageWindow,
    ServicePorts,
    SessionView,
    SetupStatus,
    SetupStep,
)
from app.services.controller_stream import (
    GoneFrame,
    IncompleteFrame,
    RawFrame,
    ResultFrame,
    SessionsFrame,
    StateFrame,
    UsageFrame,
)
from app.services.fake_controller_records import CLIENT_NAME, CLONE_HOST, Issue
from app.services.fake_controller_state import FinishOutcome
from app.services.health_service import CheckStatus, HealthService
from tests.support.fake_controller import (
    FAKE_CONTROLLER_TOKEN,
    ServedFakeController,
    raw_turn,
)
from tests.support.tls import InventedCa, invent_ca

ENV = "example-env-1"

_ENVIRONMENT = {
    "envId": ENV,
    "repo": "example/Example",
    "repos": [
        {
            "url": "https://github.com/example/Example.git",
            "dir": "/work/Example",
            "shared": False,
            "ref": "main",
        }
    ],
    "profile": "default",
    "status": "stopped",
    "mode": "normal",
    "setupRunning": False,
    "capabilities": {"capacityExempt": {"enabled": False}},
    "lastEnvActivity": None,
}
"""An environment as the controller writes it, for a scripted answer."""

_OUTDATED: Issue = {
    "severity": "warning",
    "title": "The environment runs an outdated worker",
}
_CANNOT_START: Issue = {
    "severity": "error",
    "title": "The environment's pod cannot start",
    "detail": "image pull backoff",
    "time": datetime(2026, 12, 9, 14, 2, tzinfo=UTC),
}


@pytest.fixture
def health_service(container: ServiceContainer) -> HealthService:
    return HealthService(
        lifecycle_coordinator=container.lifecycle_coordinator(),
        settings=container.config(),
    )


@pytest.fixture
def running(fake_controller: ServedFakeController) -> ServedFakeController:
    """``fake_controller`` with ``ENV`` running."""
    fake_controller.add_environment(ENV, name="Example", status="running")
    return fake_controller


@pytest.fixture
def session_name(
    running: ServedFakeController, controller_client: ControllerClient
) -> str:
    """A headless session in ``ENV``, idle."""
    return controller_client.create_headless_session(ENV, HeadlessCreateRequest()).name


@contextmanager
def _scripted(
    status: str, headers: list[tuple[str, str]], body: Iterable[bytes]
) -> Iterator[str]:
    """A server answering every request with one canned response; its base URL."""

    def application(
        environ: Any, start_response: Callable[..., Any]
    ) -> Iterable[bytes]:
        start_response(status, headers)
        return body

    server = make_server("127.0.0.1", 0, application, threaded=True)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}"
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


def _problem(
    status: int, problem_type: str
) -> tuple[str, list[tuple[str, str]], list[bytes]]:
    body = json.dumps(
        {"type": problem_type, "title": "a scripted problem", "status": status}
    )
    return (
        f"{status} Scripted",
        [("Content-Type", "application/problem+json")],
        [body.encode()],
    )


def _offsets(lines: list[str]) -> list[int]:
    offsets, size = [], 0
    for line in lines:
        size += len(line.encode()) + 1
        offsets.append(size)
    return offsets


class TestControllerClient:
    # -- Environments -----------------------------------------------------

    def test_list_environments_is_empty_on_an_empty_fleet(
        self, controller_client: ControllerClient
    ) -> None:
        listing = controller_client.list_environments()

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

        a, b = controller_client.list_environments().items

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

        a, b, c = controller_client.list_environments().items

        assert (a.mode, a.last_env_activity) == ("normal", used)
        assert (b.mode, b.last_env_activity) == ("recovery", None)
        assert c.last_env_activity is not None and c.last_env_activity >= before

    def test_every_read_carries_the_controllers_reason_and_issues(
        self, fake_controller: ServedFakeController, controller_client: ControllerClient
    ) -> None:
        fake_controller.add_environment(ENV, status="error")
        with controller_client.open_fleet_stream() as stream:
            frames = iter(stream)
            assert isinstance(next(frames), UsageFrame)
            assert isinstance(next(frames), SessionsFrame)
            fake_controller.add_issue(ENV, _OUTDATED)
            fake_controller.add_issue(ENV, _CANNOT_START)
            next(frames)
            framed = next(frames)
        (listed,) = controller_client.list_environments().items
        read = controller_client.get_environment(ENV)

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

        started = controller_client.start_environment(ENV).environment
        fake_controller.set_reason(ENV, "Starting pod")
        starting = controller_client.get_environment(ENV)
        fake_controller.set_status(ENV, "running")
        running = controller_client.get_environment(ENV)

        assert (started.status, started.status_reason) == ("starting", None)
        assert (starting.status, starting.status_reason) == ("starting", "Starting pod")
        assert (running.status, running.status_reason) == ("running", None)

    def test_an_error_with_no_detail_gives_no_reason(
        self, fake_controller: ServedFakeController, controller_client: ControllerClient
    ) -> None:
        fake_controller.add_environment(ENV)
        fake_controller.settle_starts(ENV, None)
        controller_client.start_environment(ENV)
        fake_controller.set_reason(ENV, "Starting pod")
        fake_controller.add_issue(
            ENV, {"severity": "error", "title": "Bring-up failed", "detail": None}
        )

        environment = controller_client.get_environment(ENV)

        assert environment.status_reason is None
        assert [issue.title for issue in environment.issues] == ["Bring-up failed"]

    def test_a_bring_up_clears_the_issues_and_one_that_fails_records_its_own(
        self, fake_controller: ServedFakeController, controller_client: ControllerClient
    ) -> None:
        fake_controller.add_environment(ENV, status="error")
        fake_controller.add_issue(ENV, _OUTDATED)
        fake_controller.add_issue(ENV, _CANNOT_START)
        fake_controller.settle_starts(
            ENV, "error", {"severity": "error", "title": "Bring-up failed"}
        )

        started = controller_client.start_environment(ENV).environment
        settled = controller_client.get_environment(ENV)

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
        with controller_client.open_fleet_stream() as stream:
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
        (listed,) = controller_client.list_environments().items
        read = controller_client.get_environment(ENV)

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

    def test_a_new_pod_has_reported_no_setup_and_a_stopped_one_none(
        self, running: ServedFakeController, controller_client: ControllerClient
    ) -> None:
        running.setup_steps(ENV, [{"command": "uv sync", "status": "failed"}])
        controller_client.stop_environment(ENV)
        stopped = controller_client.get_environment(ENV)
        controller_client.start_environment(ENV)
        started = controller_client.get_environment(ENV)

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

        environment = controller_client.get_environment(ENV)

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

        a, b = controller_client.list_environments().items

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
        environment = {**_ENVIRONMENT, "repos": []}
        body = [json.dumps({"items": [environment], "unprojectable": []}).encode()]
        headers = [("Content-Type", "application/json")]
        with _scripted("200 OK", headers, body) as url:
            client = ControllerClient(url, "t", health_service, ControllerOutage())
            with pytest.raises(ExternalServiceException) as caught:
                client.list_environments()

        assert caught.value.cause.startswith("the controller's answer does not parse")

    def test_list_environments_gives_one_in_a_status_pilot_does_not_know_as_reported(
        self, fake_controller: ServedFakeController, controller_client: ControllerClient
    ) -> None:
        fake_controller.add_environment("env-a", status="running")
        fake_controller.add_environment("env-b", status="running")
        fake_controller.serve_status("env-b", "hibernating")

        a, b = controller_client.list_environments().items

        assert isinstance(a, ControllerEnvironment) and a.status == "running"
        assert not isinstance(b, ControllerEnvironment)
        assert isinstance(b, ReportedEnvironment)
        assert (b.env_id, b.status, b.exempt) == ("env-b", "hibernating", False)

    def test_a_wrong_credential_is_a_failure_no_caller_switches_on(
        self, fake_controller: ServedFakeController, health_service: HealthService
    ) -> None:
        client = ControllerClient(
            fake_controller.url, "not-the-token", health_service, ControllerOutage()
        )

        with pytest.raises(ExternalServiceException) as caught:
            client.list_environments()

        assert not isinstance(caught.value, ControllerProblem)
        assert caught.value.cause.startswith(
            "the controller answered 401 unauthenticated"
        )

    def test_the_credential_is_sent_as_a_bearer(
        self, fake_controller: ServedFakeController, controller_client: ControllerClient
    ) -> None:
        controller_client.list_environments()

        assert fake_controller.calls == ["GET /environments"]

    def test_get_environment(
        self, running: ServedFakeController, controller_client: ControllerClient
    ) -> None:
        environment = controller_client.get_environment(ENV)

        assert (environment.env_id, environment.status) == (ENV, "running")
        assert environment.setup_running is False

    def test_get_environment_of_an_unknown_one_is_not_found(
        self, controller_client: ControllerClient
    ) -> None:
        with pytest.raises(ControllerProblem) as caught:
            controller_client.get_environment("no-such-env")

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

        environment = controller_client.get_environment(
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
        environment = controller_client.get_environment(
            ENV, wait="ready", wait_ms=10_000
        )

        assert environment.status == "error"
        assert time.perf_counter() - started < 5

    def test_get_environment_answers_the_snapshot_when_the_wait_runs_out(
        self, fake_controller: ServedFakeController, controller_client: ControllerClient
    ) -> None:
        fake_controller.add_environment(ENV, status="starting")

        environment = controller_client.get_environment(ENV, wait="ready", wait_ms=100)

        assert environment.status == "starting"

    def test_start_environment_of_a_stopped_one_is_started(
        self, fake_controller: ServedFakeController, controller_client: ControllerClient
    ) -> None:
        fake_controller.add_environment(ENV)

        outcome = controller_client.start_environment(ENV)

        assert outcome.started is True
        assert outcome.environment.status == "starting"
        assert controller_client.get_environment(ENV).status == "running"

    def test_start_environment_of_a_running_one_was_not_started_by_the_call(
        self, running: ServedFakeController, controller_client: ControllerClient
    ) -> None:
        outcome = controller_client.start_environment(ENV)

        assert outcome.started is False
        assert outcome.environment.status == "running"

    def test_start_environment_on_a_capped_node_is_admission_blocked(
        self, fake_controller: ServedFakeController, controller_client: ControllerClient
    ) -> None:
        fake_controller.add_environment(ENV)
        fake_controller.capped(ENV)

        with pytest.raises(ControllerProblem) as caught:
            controller_client.start_environment(ENV)

        assert caught.value.problem_type is ControllerProblemType.ADMISSION_BLOCKED
        assert fake_controller.environment(ENV).status == "stopped"

    def test_start_environment_of_an_exempt_one_is_never_capped(
        self, fake_controller: ServedFakeController, controller_client: ControllerClient
    ) -> None:
        fake_controller.add_environment(ENV, exempt=True)
        fake_controller.capped(ENV)

        assert controller_client.start_environment(ENV).started is True

    def test_start_environment_of_a_deleting_one_is_a_conflict(
        self, fake_controller: ServedFakeController, controller_client: ControllerClient
    ) -> None:
        fake_controller.add_environment(ENV, status="deleting")

        with pytest.raises(ControllerProblem) as caught:
            controller_client.start_environment(ENV)

        assert caught.value.problem_type is ControllerProblemType.CONFLICT

    def test_start_environment_of_an_unknown_one_is_not_found(
        self, controller_client: ControllerClient
    ) -> None:
        with pytest.raises(ControllerProblem) as caught:
            controller_client.start_environment("no-such-env")

        assert caught.value.problem_type is ControllerProblemType.NOT_FOUND

    def test_a_stop_frees_its_slot_at_the_nodes_cap(
        self, fake_controller: ServedFakeController, controller_client: ControllerClient
    ) -> None:
        fake_controller.add_environment("env-a", status="running")
        fake_controller.add_environment(ENV)
        fake_controller.capped()

        with pytest.raises(ControllerProblem) as caught:
            controller_client.start_environment(ENV)
        controller_client.stop_environment("env-a")

        assert caught.value.problem_type is ControllerProblemType.ADMISSION_BLOCKED
        assert controller_client.start_environment(ENV).started is True

    def test_stop_environment(
        self, running: ServedFakeController, controller_client: ControllerClient
    ) -> None:
        assert controller_client.stop_environment(ENV).status == "stopping"
        assert controller_client.get_environment(ENV).status == "stopped"
        assert controller_client.stop_environment(ENV).status == "stopped"

    def test_stop_environment_of_a_deleting_one_is_a_conflict(
        self, fake_controller: ServedFakeController, controller_client: ControllerClient
    ) -> None:
        fake_controller.add_environment(ENV, status="deleting")

        with pytest.raises(ControllerProblem) as caught:
            controller_client.stop_environment(ENV)

        assert caught.value.problem_type is ControllerProblemType.CONFLICT

    def test_stop_environment_of_an_unknown_one_is_not_found(
        self, controller_client: ControllerClient
    ) -> None:
        with pytest.raises(ControllerProblem) as caught:
            controller_client.stop_environment("no-such-env")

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

        killed = controller_client.kill_environment(ENV)

        assert killed.status == "stopping"
        assert controller_client.get_environment(ENV).status == "stopped"
        assert fake_controller.calls[0] == f"POST /environments/{ENV}/kill"

    def test_kill_environment_of_a_stopped_one_answers_it_unchanged(
        self, fake_controller: ServedFakeController, controller_client: ControllerClient
    ) -> None:
        fake_controller.add_environment(ENV)

        assert controller_client.kill_environment(ENV).status == "stopped"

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
            controller_client.kill_environment(ENV)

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
        fake_controller.add_issue(ENV, _OUTDATED)
        fake_controller.add_issue(ENV, _CANNOT_START)

        halted = getattr(controller_client, halt)(ENV)

        assert halted.status_reason is None
        assert [issue.title for issue in halted.issues] == [_OUTDATED["title"]]

    def test_create_environment_is_managed_by_pilots_client(
        self, fake_controller: ServedFakeController, controller_client: ControllerClient
    ) -> None:
        created = controller_client.create_environment("example/Example")

        assert created.status == "provisioning"
        assert created.env_id.startswith("example-example-")
        assert (created.name, created.repo) == (None, "example/Example")
        assert created.managed_by == CLIENT_NAME
        assert fake_controller.calls == ["POST /environments"]
        environment = controller_client.get_environment(created.env_id)
        assert (environment.status, environment.managed_by) == ("running", CLIENT_NAME)

    def test_create_environment_gives_it_its_name(
        self, controller_client: ControllerClient
    ) -> None:
        created = controller_client.create_environment("example/Example", "example")

        assert created.name == "example"

    def test_create_environment_managed_by_none_sends_no_managed(
        self,
        fake_controller: ServedFakeController,
        controller_client: ControllerClient,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        sent: list[Any] = []
        request = controller_client_module.requests.request

        def recorded(*args: Any, **kwargs: Any) -> Any:
            sent.append(kwargs["json"])
            return request(*args, **kwargs)

        monkeypatch.setattr(controller_client_module.requests, "request", recorded)

        created = controller_client.create_environment("example/Example", managed=False)

        assert sent == [{"repo": "example/Example"}]
        assert (created.status, created.name, created.managed_by) == (
            "provisioning",
            None,
            None,
        )
        assert controller_client.get_environment(created.env_id).managed_by is None

    def test_an_environment_pilot_did_not_create_is_managed_by_none(
        self, running: ServedFakeController, controller_client: ControllerClient
    ) -> None:
        assert controller_client.get_environment(ENV).managed_by is None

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
            controller_client.create_environment(repo, name)

        assert caught.value.problem_type is ControllerProblemType.VALIDATION_ERROR
        assert caught.value.operation == f"create an environment of {repo}"
        assert controller_client.list_environments().items == []

    def test_create_environment_of_an_owner_not_whitelisted_is_refused(
        self, fake_controller: ServedFakeController, controller_client: ControllerClient
    ) -> None:
        fake_controller.not_whitelisted("Elsewhere")

        with pytest.raises(ControllerProblem) as caught:
            controller_client.create_environment("elsewhere/Example")

        assert (
            caught.value.problem_type is ControllerProblemType.NAMESPACE_NOT_WHITELISTED
        )
        assert caught.value.cause.startswith(
            "the controller answered 403 namespace-not-whitelisted"
        )
        assert controller_client.list_environments().items == []

    @pytest.mark.parametrize("name", ["  EXAMPLE ", "example-env-2"])
    def test_create_environment_under_another_ones_label_is_a_name_conflict(
        self,
        running: ServedFakeController,
        controller_client: ControllerClient,
        name: str,
    ) -> None:
        running.add_environment("example-env-2")

        with pytest.raises(ControllerProblem) as caught:
            controller_client.create_environment("example/Example", name)

        assert caught.value.problem_type is ControllerProblemType.NAME_CONFLICT
        assert len(controller_client.list_environments().items) == 2

    def test_create_environment_on_a_capped_node_is_admission_blocked(
        self, fake_controller: ServedFakeController, controller_client: ControllerClient
    ) -> None:
        fake_controller.capped()

        with pytest.raises(ControllerProblem) as caught:
            controller_client.create_environment("example/Example")

        assert caught.value.problem_type is ControllerProblemType.ADMISSION_BLOCKED
        assert controller_client.list_environments().items == []

    def test_create_environment_at_the_cap_is_counted_whatever_its_exemption(
        self, fake_controller: ServedFakeController, controller_client: ControllerClient
    ) -> None:
        fake_controller.exempt_repository("example/Store")
        fake_controller.add_environment("env-a", status="running")
        fake_controller.capped()

        with pytest.raises(ControllerProblem) as caught:
            controller_client.create_environment("example/Store")
        controller_client.stop_environment("env-a")
        created = controller_client.create_environment("example/Store")

        assert caught.value.problem_type is ControllerProblemType.ADMISSION_BLOCKED
        assert created.exempt is False
        assert controller_client.get_environment(created.env_id).exempt is True

    def test_reset_environment_of_a_stopped_one_brings_it_up_cleared(
        self, fake_controller: ServedFakeController, controller_client: ControllerClient
    ) -> None:
        fake_controller.add_environment(ENV)

        reset = controller_client.reset_environment(ENV)

        assert reset.status == "starting"
        assert fake_controller.calls == [f"POST /environments/{ENV}/reset"]
        assert fake_controller.environment(ENV).resets == 1
        environment = controller_client.get_environment(ENV)
        assert environment.status == "running"
        assert environment.pod is not None and environment.pod.started_at is not None

    def test_reset_environment_clears_the_issues_as_a_start_does(
        self, fake_controller: ServedFakeController, controller_client: ControllerClient
    ) -> None:
        fake_controller.add_environment(ENV)
        fake_controller.add_issue(ENV, _OUTDATED)
        fake_controller.add_issue(ENV, _CANNOT_START)

        reset = controller_client.reset_environment(ENV)
        settled = controller_client.get_environment(ENV)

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
            controller_client.reset_environment(ENV)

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
            controller_client.reset_environment(ENV)

        assert caught.value.problem_type is ControllerProblemType.ADMISSION_BLOCKED
        assert fake_controller.environment(ENV).resets == 0
        assert fake_controller.environment(ENV).status == "stopped"

    def test_reset_environment_of_an_exempt_one_is_never_capped(
        self, fake_controller: ServedFakeController, controller_client: ControllerClient
    ) -> None:
        fake_controller.add_environment(ENV, exempt=True)
        fake_controller.capped()

        assert controller_client.reset_environment(ENV).status == "starting"

    def test_reset_environment_of_an_unknown_one_is_not_found(
        self, controller_client: ControllerClient
    ) -> None:
        with pytest.raises(ControllerProblem) as caught:
            controller_client.reset_environment("no-such-env")

        assert caught.value.problem_type is ControllerProblemType.NOT_FOUND
        assert caught.value.operation == "reset environment no-such-env"

    def test_restart_environment_answers_its_new_pod_once_there(
        self, running: ServedFakeController, controller_client: ControllerClient
    ) -> None:
        old = running.environment(ENV).pod_started_at

        outcome = controller_client.restart_environment(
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

        outcome = controller_client.restart_environment(ENV, wait="ready", wait_ms=100)

        assert outcome.answered is False
        assert outcome.environment.status == "starting"

    def test_restart_environment_of_one_not_running_is_a_conflict(
        self, fake_controller: ServedFakeController, controller_client: ControllerClient
    ) -> None:
        fake_controller.add_environment(ENV)

        with pytest.raises(ControllerProblem) as caught:
            controller_client.restart_environment(ENV, wait="settled")

        assert caught.value.problem_type is ControllerProblemType.CONFLICT
        assert caught.value.operation == f"restart environment {ENV}"
        assert fake_controller.environment(ENV).status == "stopped"

    def test_restart_environment_at_the_cap_is_refused_before_its_stop(
        self, running: ServedFakeController, controller_client: ControllerClient
    ) -> None:
        pod = running.environment(ENV).pod_started_at
        running.capped(ENV)

        with pytest.raises(ControllerProblem) as caught:
            controller_client.restart_environment(ENV, wait="settled")

        assert caught.value.problem_type is ControllerProblemType.ADMISSION_BLOCKED
        environment = running.environment(ENV)
        assert (environment.status, environment.pod_started_at) == ("running", pod)

    def test_restart_environment_of_an_unknown_one_is_not_found(
        self, controller_client: ControllerClient
    ) -> None:
        with pytest.raises(ControllerProblem) as caught:
            controller_client.restart_environment("no-such-env", wait="settled")

        assert caught.value.problem_type is ControllerProblemType.NOT_FOUND

    def test_schedule_restart_answers_before_the_bring_up(
        self, running: ServedFakeController, controller_client: ControllerClient
    ) -> None:
        old = running.environment(ENV).pod_started_at
        running.settle_starts(ENV, None)

        answered = controller_client.schedule_restart(ENV)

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
        running.add_issue(ENV, _OUTDATED)

        answered = controller_client.schedule_restart(ENV)

        assert (answered.status, answered.issues) == ("running", [])
        assert controller_client.get_environment(ENV).issues == []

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
            controller_client.schedule_restart(ENV)

        assert caught.value.problem_type == problem_type
        assert caught.value.operation == f"restart environment {ENV}"

    @pytest.mark.parametrize("header", [None, "maybe"])
    def test_a_restart_answer_without_its_wait_verdict_is_a_failing_upstream(
        self, health_service: HealthService, header: str | None
    ) -> None:
        environment = {**_ENVIRONMENT, "status": "running"}
        headers = [("Content-Type", "application/json")]
        if header is not None:
            headers.append((WAIT_HEADER, header))
        body = [json.dumps(environment).encode()]
        with _scripted("202 Accepted", headers, body) as url:
            client = ControllerClient(url, "t", health_service, ControllerOutage())
            with pytest.raises(ExternalServiceException) as caught:
                client.restart_environment(ENV, wait="settled")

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

        drift = controller_client.image_drift(ENV)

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

        drift = controller_client.image_drift(ENV)

        assert (drift.stale, drift.unchecked) == ([], [])

    def test_image_drift_of_an_unknown_one_is_not_found(
        self, controller_client: ControllerClient
    ) -> None:
        with pytest.raises(ControllerProblem) as caught:
            controller_client.image_drift("no-such-env")

        assert caught.value.problem_type is ControllerProblemType.NOT_FOUND
        assert (
            caught.value.operation == "read the image drift of environment no-such-env"
        )

    def test_timer_run_environments_names_each_run_in_flight_where_it_runs(
        self, fake_controller: ServedFakeController, controller_client: ControllerClient
    ) -> None:
        assert controller_client.timer_run_environments() == frozenset()
        fake_controller.timer_run("timer-1", "env-a")
        fake_controller.timer_run("timer-2")
        fake_controller.timer_run("timer-3", "env-c")
        fake_controller.timer_run("timer-3", on=False)
        fake_controller.timer_run("timer-4", "env-d", repo="example/Other")

        assert controller_client.timer_run_environments() == {"env-a", "env-d"}
        assert fake_controller.calls[-1] == "GET /timers"

    def test_recent_repositories_are_the_last_created_for_the_latest_first(
        self, fake_controller: ServedFakeController, controller_client: ControllerClient
    ) -> None:
        assert controller_client.recent_repositories() == []
        fake_controller.recent_repositories(["example/A", "example/B"])

        controller_client.create_environment("example/B", managed=False)
        controller_client.create_environment("example/C")

        assert controller_client.recent_repositories() == [
            "example/C",
            "example/B",
            "example/A",
        ]
        assert fake_controller.calls[-1] == "GET /repos/recent"

    def test_recent_repositories_hold_ten(
        self, fake_controller: ServedFakeController, controller_client: ControllerClient
    ) -> None:
        fake_controller.recent_repositories([f"example/R{n}" for n in range(10)])

        controller_client.create_environment("example/New", managed=False)

        recent = controller_client.recent_repositories()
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

        assert controller_client.search_repositories(query) == found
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
            controller_client.search_repositories("example")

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
        renamed = controller_client.rename_environment(ENV, name)

        assert renamed.name == stored
        assert controller_client.get_environment(ENV).name == stored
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
            controller_client.rename_environment(ENV, name)

        assert caught.value.problem_type is ControllerProblemType.NAME_CONFLICT
        assert running.environment(ENV).name == "Example"

    def test_rename_environment_to_its_own_label_is_no_conflict(
        self, fake_controller: ServedFakeController, controller_client: ControllerClient
    ) -> None:
        fake_controller.add_environment(ENV)

        assert controller_client.rename_environment(ENV, ENV.upper()).name == (
            ENV.upper()
        )

    @pytest.mark.parametrize("name", ["x" * 65, "a\tb"])
    def test_rename_environment_to_a_name_that_does_not_validate_is_refused(
        self,
        running: ServedFakeController,
        controller_client: ControllerClient,
        name: str,
    ) -> None:
        with pytest.raises(ControllerProblem) as caught:
            controller_client.rename_environment(ENV, name)

        assert caught.value.problem_type is ControllerProblemType.VALIDATION_ERROR

    def test_rename_environment_of_a_deleting_one_is_a_conflict(
        self, fake_controller: ServedFakeController, controller_client: ControllerClient
    ) -> None:
        fake_controller.add_environment(ENV, status="deleting")

        with pytest.raises(ControllerProblem) as caught:
            controller_client.rename_environment(ENV, "")

        assert caught.value.problem_type is ControllerProblemType.CONFLICT

    def test_rename_environment_of_an_unknown_one_is_not_found(
        self, controller_client: ControllerClient
    ) -> None:
        with pytest.raises(ControllerProblem) as caught:
            controller_client.rename_environment("no-such-env", "Example")

        assert caught.value.problem_type is ControllerProblemType.NOT_FOUND

    def test_delete_environment(
        self, running: ServedFakeController, controller_client: ControllerClient
    ) -> None:
        controller_client.delete_environment(ENV)

        assert running.calls == [f"DELETE /environments/{ENV}"]
        assert controller_client.list_environments().items == []

    def test_delete_environment_of_one_already_gone_is_done(
        self, fake_controller: ServedFakeController, controller_client: ControllerClient
    ) -> None:
        controller_client.delete_environment("no-such-env")

        assert fake_controller.calls == ["DELETE /environments/no-such-env"]

    def test_delete_environment_refused_otherwise_raises(
        self, health_service: HealthService
    ) -> None:
        with _scripted(*_problem(409, "conflict")) as url:
            client = ControllerClient(url, "t", health_service, ControllerOutage())
            with pytest.raises(ControllerProblem) as caught:
                client.delete_environment(ENV)

        assert caught.value.problem_type is ControllerProblemType.CONFLICT
        assert caught.value.operation == f"delete environment {ENV}"

    # -- Headless sessions --------------------------------------------------

    def test_create_headless_session(
        self, running: ServedFakeController, controller_client: ControllerClient
    ) -> None:
        snapshot = controller_client.create_headless_session(
            ENV, HeadlessCreateRequest()
        )

        assert (snapshot.name, snapshot.mode, snapshot.status) == (
            "claude-1",
            "headless",
            "idle",
        )
        assert snapshot.session_id == ""
        assert snapshot.turn == 0

    def test_create_headless_session_resumes_a_conversation(
        self, running: ServedFakeController, controller_client: ControllerClient
    ) -> None:
        snapshot = controller_client.create_headless_session(
            ENV, HeadlessCreateRequest(cwd="Example/docs", resume="conversation-1")
        )

        assert snapshot.session_id == "conversation-1"
        assert running.session(ENV, snapshot.name).cwd == "/work/Example/docs"

    def test_create_headless_session_sends_every_field_under_its_wire_name(
        self, running: ServedFakeController, controller_client: ControllerClient
    ) -> None:
        request = HeadlessCreateRequest(
            cwd="Example",
            resume="conversation-1",
            agent="claude",
            model="example-model",
            reasoning_effort="high",
            env=["TZ=UTC"],
            mcp_config=[".mcp.json"],
            strict_mcp_config=True,
            disable_slash_commands=True,
            enable_cross_session_messaging=False,
            sandbox=True,
            sandbox_read_only_cwd=True,
            sandbox_writable_dirs=["/work/Example/out"],
        )
        running.put_file(ENV, "/work/Example/out/notes.md", b"Notes.")

        # The fake refuses a field the controller does not know.
        name = controller_client.create_headless_session(ENV, request).name

        assert running.session(ENV, name).create_body == {
            "cwd": "Example",
            "resume": "conversation-1",
            "agent": "claude",
            "model": "example-model",
            "reasoningEffort": "high",
            "env": ["TZ=UTC"],
            "mcpConfig": [".mcp.json"],
            "strictMcpConfig": True,
            "disableSlashCommands": True,
            "enableCrossSessionMessaging": False,
            "sandbox": True,
            "sandboxReadOnlyCwd": True,
            "sandboxWritableDirs": ["/work/Example/out"],
        }

    @pytest.mark.parametrize(
        ("arrange", "problem_type"),
        [
            (lambda fake: fake.add_environment(ENV, status="starting"), "conflict"),
            (
                lambda fake: (
                    fake.add_environment(ENV, status="running"),
                    fake.unreachable(ENV),
                ),
                "worker-unreachable",
            ),
            (lambda fake: None, "not-found"),
        ],
    )
    def test_create_headless_session_behind_the_gate(
        self,
        fake_controller: ServedFakeController,
        controller_client: ControllerClient,
        arrange: Callable[[ServedFakeController], Any],
        problem_type: str,
    ) -> None:
        arrange(fake_controller)

        with pytest.raises(ControllerProblem) as caught:
            controller_client.create_headless_session(ENV, HeadlessCreateRequest())

        assert caught.value.problem_type == problem_type

    # -- A boxed headless session ---------------------------------------------

    @pytest.mark.parametrize(
        ("request_", "title"),
        [
            (
                HeadlessCreateRequest(sandbox_writable_dirs=["/work/Projects/gone"]),
                'invalid sandbox scope: sandboxWritableDirs entry "/work/Projects/gone" '
                "does not exist",
            ),
            (
                HeadlessCreateRequest(sandbox_writable_dirs=["Projects/acme"]),
                'invalid sandbox scope: sandboxWritableDirs entry "Projects/acme" '
                "is not an absolute path",
            ),
            (
                HeadlessCreateRequest(sandbox_writable_dirs=["/work/Projects/a.md"]),
                'invalid sandbox scope: sandboxWritableDirs entry "/work/Projects/a.md" '
                "is not a directory",
            ),
            (
                HeadlessCreateRequest(cwd="Missing", sandbox=True),
                'invalid sandbox scope: the cwd "/work/Missing" does not exist',
            ),
            (
                HeadlessCreateRequest(
                    cwd="/work/Projects/acme",
                    sandbox_read_only_cwd=True,
                    sandbox_writable_dirs=["/work/Projects/acme/"],
                ),
                "invalid sandbox scope: the read-only cwd /work/Projects/acme is also "
                'a writable root, the sandboxWritableDirs entry "/work/Projects/acme/"',
            ),
        ],
        ids=["gone", "relative", "a-file", "cwd-gone", "read-only-cwd-writable"],
    )
    def test_a_boxed_create_out_of_scope_is_a_validation_error(
        self,
        running: ServedFakeController,
        controller_client: ControllerClient,
        request_: HeadlessCreateRequest,
        title: str,
    ) -> None:
        running.put_file(ENV, "/work/Example/notes.md", b"Notes.")
        running.put_file(ENV, "/work/Projects/acme/notes.md", b"Notes.")
        running.put_file(ENV, "/work/Projects/a.md", b"A file.")

        with pytest.raises(ControllerProblem) as caught:
            controller_client.create_headless_session(ENV, request_)

        assert caught.value.problem_type is ControllerProblemType.VALIDATION_ERROR
        # Whole, as the worker wrote it: a failed start shows it (F125).
        assert caught.value.title == title
        assert running.sessions(ENV) == []

    @pytest.mark.parametrize(
        "request_",
        [
            HeadlessCreateRequest(sandbox=True),
            HeadlessCreateRequest(sandbox_read_only_cwd=True),
            HeadlessCreateRequest(sandbox_writable_dirs=["/work/Example"]),
        ],
        ids=["sandbox", "read-only-cwd", "writable-dirs"],
    )
    def test_a_boxed_create_on_a_pod_without_the_sandbox_profile_is_refused(
        self,
        running: ServedFakeController,
        controller_client: ControllerClient,
        request_: HeadlessCreateRequest,
    ) -> None:
        running.put_file(ENV, "/work/Example/notes.md", b"Notes.")
        running.no_sandbox_profile(ENV)

        with pytest.raises(ControllerProblem) as caught:
            controller_client.create_headless_session(ENV, request_)

        assert caught.value.problem_type is ControllerProblemType.CAPABILITY_UNAVAILABLE
        assert caught.value.title == (
            "sandboxing is not enabled for this environment: its pod was composed "
            "without controllerConfig.sandboxAppArmorProfile; restart the "
            "environment once that key is set"
        )
        assert caught.value.cause.startswith(
            "the controller answered 409 capability-unavailable: sandboxing is"
        )
        assert running.sessions(ENV) == []

    def test_a_boxed_create_without_the_sandbox_profile_is_refused_before_its_folders(
        self, running: ServedFakeController, controller_client: ControllerClient
    ) -> None:
        # The worker's order (sandbox.go): the profile first, so a pod without
        # it answers 409 even where no folder of the box is on the tree.
        running.no_sandbox_profile(ENV)
        request = HeadlessCreateRequest(
            cwd="Missing", sandbox=True, sandbox_writable_dirs=["/work/Gone"]
        )

        with pytest.raises(ControllerProblem) as caught:
            controller_client.create_headless_session(ENV, request)

        assert caught.value.problem_type is ControllerProblemType.CAPABILITY_UNAVAILABLE
        assert running.sessions(ENV) == []

    def test_a_boxed_create_names_its_missing_cwd_before_a_missing_listed_folder(
        self, running: ServedFakeController, controller_client: ControllerClient
    ) -> None:
        # The worker's order (sandbox.go): the cwd, then each listed folder.
        request = HeadlessCreateRequest(
            cwd="Missing", sandbox=True, sandbox_writable_dirs=["/work/Gone"]
        )

        with pytest.raises(ControllerProblem) as caught:
            controller_client.create_headless_session(ENV, request)

        assert caught.value.problem_type is ControllerProblemType.VALIDATION_ERROR
        assert caught.value.title == (
            'invalid sandbox scope: the cwd "/work/Missing" does not exist'
        )
        assert running.sessions(ENV) == []

    def test_a_create_with_no_box_needs_no_folder_and_no_sandbox_profile(
        self, running: ServedFakeController, controller_client: ControllerClient
    ) -> None:
        running.no_sandbox_profile(ENV)
        request = HeadlessCreateRequest(
            cwd="Missing",
            sandbox=False,
            sandbox_read_only_cwd=False,
            sandbox_writable_dirs=[],
        )

        snapshot = controller_client.create_headless_session(ENV, request)

        assert running.session(ENV, snapshot.name).box is None

    @pytest.fixture
    def boxed_name(
        self, running: ServedFakeController, controller_client: ControllerClient
    ) -> str:
        """A boxed session in ``ENV``, idle: ``/work/Example`` its read-only
        cwd and ``/work/Projects/acme`` its one writable folder."""
        running.put_file(ENV, "/work/Example/notes.md", b"Notes.")
        running.put_file(ENV, "/work/Projects/acme/notes.md", b"Notes.")
        request = HeadlessCreateRequest(
            cwd="Example",
            sandbox_read_only_cwd=True,
            sandbox_writable_dirs=["/work/Projects/acme"],
        )
        return controller_client.create_headless_session(ENV, request).name

    def test_a_boxed_session_runs_a_turn_while_its_folders_are_there(
        self, controller_client: ControllerClient, boxed_name: str
    ) -> None:
        controller_client.send_message(ENV, boxed_name, "Check the badge.")

        assert controller_client.get_session(ENV, boxed_name).status == "busy"

    @pytest.mark.parametrize(
        ("removed", "put", "result"),
        [
            (
                "/work/Projects/acme/notes.md",
                None,
                "spawn failed: sandbox: scope root /work/Projects/acme: "
                "lstat /work/Projects/acme: no such file or directory",
            ),
            (
                "/work/Example/notes.md",
                None,
                "spawn failed: sandbox: scope root /work/Example: "
                "lstat /work/Example: no such file or directory",
            ),
            (
                "/work/Projects/acme/notes.md",
                "/work/Projects/acme",
                "spawn failed: sandbox: scope root /work/Projects/acme "
                "is not a directory",
            ),
        ],
        ids=["writable-gone", "read-only-cwd-gone", "now-a-file"],
    )
    def test_a_turn_fails_at_its_spawn_once_a_folder_of_its_box_is_gone(
        self,
        running: ServedFakeController,
        controller_client: ControllerClient,
        boxed_name: str,
        removed: str,
        put: str | None,
        result: str,
    ) -> None:
        running.remove_file(ENV, removed)
        if put is not None:
            running.put_file(ENV, put, b"A file.")

        controller_client.send_message(ENV, boxed_name, "Check the badge.")

        with controller_client.open_response_stream(ENV, boxed_name, 0) as stream:
            (frame,) = list(stream)
        assert isinstance(frame, ResultFrame)
        assert (frame.is_error, frame.result) == (True, result)
        snapshot = controller_client.get_session(ENV, boxed_name)
        # It never ran unboxed: no conversation began.
        assert (snapshot.status, snapshot.session_id) == ("error", "")

    def test_a_boxed_sessions_box_is_rebuilt_at_every_turn(
        self,
        running: ServedFakeController,
        controller_client: ControllerClient,
        boxed_name: str,
    ) -> None:
        running.remove_file(ENV, "/work/Projects/acme/notes.md")
        controller_client.send_message(ENV, boxed_name, "Check the badge.")
        running.put_file(ENV, "/work/Projects/acme/notes.md", b"Notes.")

        controller_client.send_message(ENV, boxed_name, "Check the badge again.")

        snapshot = controller_client.get_session(ENV, boxed_name)
        assert (snapshot.status, snapshot.turn) == ("busy", 1)

    def test_send_message_makes_the_session_busy(
        self,
        running: ServedFakeController,
        controller_client: ControllerClient,
        session_name: str,
    ) -> None:
        controller_client.send_message(ENV, session_name, "Check the badge.")

        snapshot = controller_client.get_session(ENV, session_name)
        assert snapshot.status == "busy"

    def test_a_sessions_snapshot_carries_its_title(
        self,
        running: ServedFakeController,
        controller_client: ControllerClient,
        session_name: str,
    ) -> None:
        """The worker's: its name where nothing resolves, then the last
        prompt, whole."""
        untitled = controller_client.get_session(ENV, session_name).title

        controller_client.send_message(ENV, session_name, "Check\nthe badge.")

        assert untitled == session_name
        assert controller_client.get_session(ENV, session_name).title == (
            "Check\nthe badge."
        )

    def test_send_message_during_a_turn_is_session_busy(
        self,
        running: ServedFakeController,
        controller_client: ControllerClient,
        session_name: str,
    ) -> None:
        running.busy(ENV, session_name)

        with pytest.raises(ControllerProblem) as caught:
            controller_client.send_message(ENV, session_name, "Check the badge.")

        assert caught.value.problem_type is ControllerProblemType.SESSION_BUSY
        assert caught.value.cause.startswith("the controller answered 409 session-busy")

    def test_send_message_to_an_unknown_session_is_not_found(
        self, running: ServedFakeController, controller_client: ControllerClient
    ) -> None:
        with pytest.raises(ControllerProblem) as caught:
            controller_client.send_message(ENV, "claude-9", "Check the badge.")

        assert caught.value.problem_type is ControllerProblemType.NOT_FOUND

    def test_send_message_to_an_environment_that_restarted_is_a_conflict(
        self,
        running: ServedFakeController,
        controller_client: ControllerClient,
        session_name: str,
    ) -> None:
        running.restart(ENV)

        with pytest.raises(ControllerProblem) as caught:
            controller_client.send_message(ENV, session_name, "Check the badge.")

        assert caught.value.problem_type is ControllerProblemType.CONFLICT

    def test_interrupt_ends_the_turn_in_flight_as_interrupted(
        self,
        running: ServedFakeController,
        controller_client: ControllerClient,
        session_name: str,
    ) -> None:
        controller_client.send_message(ENV, session_name, "Check the badge.")

        controller_client.interrupt(ENV, session_name)

        assert controller_client.get_session(ENV, session_name).status == "idle"
        assert running.session(ENV, session_name).result == {
            "turn": 1,
            "result": "",
            "isError": False,
            "interrupted": True,
        }

    def test_interrupt_of_an_idle_session_does_nothing(
        self,
        running: ServedFakeController,
        controller_client: ControllerClient,
        session_name: str,
    ) -> None:
        controller_client.interrupt(ENV, session_name)

        assert controller_client.get_session(ENV, session_name).turn == 0

    def test_interrupt_of_an_unknown_session_is_not_found(
        self, running: ServedFakeController, controller_client: ControllerClient
    ) -> None:
        with pytest.raises(ControllerProblem) as caught:
            controller_client.interrupt(ENV, "claude-9")

        assert caught.value.problem_type is ControllerProblemType.NOT_FOUND

    def test_end_session_is_idempotent(
        self,
        running: ServedFakeController,
        controller_client: ControllerClient,
        session_name: str,
    ) -> None:
        controller_client.end_session(ENV, session_name)
        controller_client.end_session(ENV, session_name)

        assert controller_client.list_sessions(ENV) == []

    def test_end_session_in_an_environment_not_running_is_a_conflict(
        self,
        running: ServedFakeController,
        controller_client: ControllerClient,
        session_name: str,
    ) -> None:
        running.set_status(ENV, "stopped")

        with pytest.raises(ControllerProblem) as caught:
            controller_client.end_session(ENV, session_name)

        assert caught.value.problem_type is ControllerProblemType.CONFLICT

    def test_get_session_of_an_unknown_one_is_not_found(
        self, running: ServedFakeController, controller_client: ControllerClient
    ) -> None:
        with pytest.raises(ControllerProblem) as caught:
            controller_client.get_session(ENV, "claude-9")

        assert caught.value.problem_type is ControllerProblemType.NOT_FOUND

    def test_get_session_holding_answers_the_session_of_the_conversation(
        self, running: ServedFakeController, controller_client: ControllerClient
    ) -> None:
        name = controller_client.create_headless_session(
            ENV, HeadlessCreateRequest(resume="conversation-1")
        ).name

        snapshot = controller_client.get_session_holding(ENV, name, "conversation-1")

        assert (snapshot.name, snapshot.session_id) == (name, "conversation-1")
        assert running.calls[-1] == f"GET /environments/{ENV}/sessions/{name}"

    def test_get_session_holding_takes_any_headless_session_for_no_conversation(
        self,
        running: ServedFakeController,
        controller_client: ControllerClient,
        session_name: str,
    ) -> None:
        """A Session whose first turn has named no conversation yet: its
        session holds none, or the one that turn minted."""
        assert controller_client.get_session_holding(ENV, session_name, None).name == (
            session_name
        )
        controller_client.send_message(ENV, session_name, "Check the badge.")
        running.play(ENV, session_name, [json.dumps({"session_id": "minted-1"})])

        snapshot = controller_client.get_session_holding(ENV, session_name, None)

        assert snapshot.session_id == "minted-1"

    @pytest.mark.parametrize(
        ("resume", "held"),
        [("conversation-2", "conversation-2"), (None, "none")],
    )
    def test_get_session_holding_a_name_another_conversation_holds_is_not_found(
        self,
        running: ServedFakeController,
        controller_client: ControllerClient,
        resume: str | None,
        held: str,
    ) -> None:
        """KubeCoder gave the freed name to another create: the Session's
        controller session is gone, as a `404` says (F59.2)."""
        name = controller_client.create_headless_session(
            ENV, HeadlessCreateRequest(resume=resume)
        ).name

        with pytest.raises(ControllerProblem) as caught:
            controller_client.get_session_holding(ENV, name, "conversation-1")

        assert caught.value.problem_type is ControllerProblemType.NOT_FOUND
        assert caught.value.operation == f"read session {name} in environment {ENV}"
        assert caught.value.cause == (
            f"session {name} holds conversation {held}, not conversation-1"
        )

    def test_get_session_holding_an_interactive_session_is_not_found(
        self, health_service: HealthService
    ) -> None:
        snapshot = {
            "name": "claude-1",
            "title": "claude-1",
            "mode": "interactive",
            "sessionId": None,
        }
        answer = ("200 OK", [("Content-Type", "application/json")])
        with _scripted(*answer, [json.dumps(snapshot).encode()]) as url:
            client = ControllerClient(url, "t", health_service, ControllerOutage())
            with pytest.raises(ControllerProblem) as caught:
                client.get_session_holding(ENV, "claude-1", None)

        assert caught.value.problem_type is ControllerProblemType.NOT_FOUND
        assert caught.value.cause == "session claude-1 is an interactive session"

    def test_get_session_holding_of_an_unknown_one_is_not_found(
        self, running: ServedFakeController, controller_client: ControllerClient
    ) -> None:
        with pytest.raises(ControllerProblem) as caught:
            controller_client.get_session_holding(ENV, "claude-9", "conversation-1")

        assert caught.value.problem_type is ControllerProblemType.NOT_FOUND
        assert "404 not-found" in caught.value.cause

    def test_list_sessions(
        self,
        running: ServedFakeController,
        controller_client: ControllerClient,
        session_name: str,
    ) -> None:
        assert controller_client.list_sessions(ENV)[0].working is False

        controller_client.send_message(ENV, session_name, "Check the badge.")

        (view,) = controller_client.list_sessions(ENV)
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
            controller_client.list_sessions(ENV)

        assert caught.value.problem_type is ControllerProblemType.WORKER_UNREACHABLE
        assert caught.value.cause.startswith(
            "the controller answered 502 worker-unreachable"
        )

    def test_list_launch_folders_answers_the_workers_folders(
        self, running: ServedFakeController, controller_client: ControllerClient
    ) -> None:
        default = controller_client.list_launch_folders(ENV)
        running.set_folders(
            ENV, ["Example/docs", "Example", "/opt/tools"], configured_cwd="Example"
        )

        assert default == LaunchFolders(cwds=["Example"], configured_cwd="Example")
        assert controller_client.list_launch_folders(ENV) == LaunchFolders(
            cwds=["Example/docs", "Example", "/opt/tools"], configured_cwd="Example"
        )
        assert running.calls[-1] == f"GET /environments/{ENV}/sessions/cwds"

    @pytest.mark.parametrize(
        ("arrange", "problem_type"),
        [
            (lambda fake: fake.add_environment(ENV), "conflict"),
            (lambda fake: fake.add_environment(ENV, status="starting"), "conflict"),
            (
                lambda fake: (
                    fake.add_environment(ENV, status="running"),
                    fake.unreachable(ENV),
                ),
                "worker-unreachable",
            ),
            (lambda fake: None, "not-found"),
        ],
    )
    def test_list_launch_folders_only_while_it_runs(
        self,
        fake_controller: ServedFakeController,
        controller_client: ControllerClient,
        arrange: Callable[[ServedFakeController], Any],
        problem_type: str,
    ) -> None:
        arrange(fake_controller)

        with pytest.raises(ControllerProblem) as caught:
            controller_client.list_launch_folders(ENV)

        assert caught.value.problem_type == problem_type
        assert caught.value.operation == f"list the launch folders of environment {ENV}"

    def test_read_log(
        self,
        running: ServedFakeController,
        controller_client: ControllerClient,
        session_name: str,
    ) -> None:
        running.write_log(
            ENV, session_name, ["[init]", "[text] hello", "[result] done"]
        )

        assert controller_client.read_log(ENV, session_name) == [
            "[init]",
            "[text] hello",
            "[result] done",
        ]
        assert controller_client.read_log(ENV, session_name, head=1) == ["[init]"]
        assert controller_client.read_log(ENV, session_name, tail=2) == [
            "[text] hello",
            "[result] done",
        ]

    def test_read_log_of_an_unknown_session_is_not_found(
        self, running: ServedFakeController, controller_client: ControllerClient
    ) -> None:
        with pytest.raises(ControllerProblem) as caught:
            controller_client.read_log(ENV, "claude-9")

        assert caught.value.problem_type is ControllerProblemType.NOT_FOUND

    # -- The response stream ------------------------------------------------

    @pytest.mark.parametrize("turn", ["turn_text", "turn_tool", "turn_subagent"])
    def test_a_turn_comes_back_line_for_line_then_its_result(
        self,
        running: ServedFakeController,
        controller_client: ControllerClient,
        session_name: str,
        turn: str,
    ) -> None:
        lines = raw_turn(turn)
        controller_client.send_message(ENV, session_name, "Check the badge.")
        running.play(ENV, session_name, lines)
        running.finish(ENV, session_name, result="The badge reads green.")

        with controller_client.open_response_stream(ENV, session_name, 0) as stream:
            frames = list(stream)

        assert frames[:-1] == [
            RawFrame(offset, line)
            for offset, line in zip(_offsets(lines), lines, strict=True)
        ]
        assert frames[-1] == ResultFrame(
            turn=1,
            result="The badge reads green.",
            is_error=False,
            interrupted=False,
            payload={
                "turn": 1,
                "result": "The badge reads green.",
                "isError": False,
                "interrupted": False,
            },
        )
        assert running.calls[-1] == (
            f"GET /environments/{ENV}/sessions/headless/{session_name}/response"
            "?format=raw&offset=0"
        )

    def test_frames_come_as_the_lines_are_printed(
        self,
        running: ServedFakeController,
        controller_client: ControllerClient,
        session_name: str,
    ) -> None:
        first, second = raw_turn("turn_text")[:2]
        controller_client.send_message(ENV, session_name, "Check the badge.")
        running.play(ENV, session_name, [first])

        with controller_client.open_response_stream(ENV, session_name, 0) as stream:
            frames = iter(stream)
            assert next(frames).line == first
            # Keepalives pass while the stream is open and quiet.
            time.sleep(0.5)
            running.play(ENV, session_name, [second])
            assert next(frames).line == second
            running.finish(ENV, session_name)
            assert isinstance(next(frames), ResultFrame)

    def test_a_stream_resumes_after_the_offset_it_is_opened_at(
        self,
        running: ServedFakeController,
        controller_client: ControllerClient,
        session_name: str,
    ) -> None:
        lines = raw_turn("turn_text")
        controller_client.send_message(ENV, session_name, "Check the badge.")
        offsets = running.play(ENV, session_name, lines)
        running.finish(ENV, session_name)

        with controller_client.open_response_stream(
            ENV, session_name, offsets[4]
        ) as stream:
            frames = list(stream)

        assert [f.line for f in frames if isinstance(f, RawFrame)] == lines[5:]
        assert isinstance(frames[-1], ResultFrame)

    def test_the_result_stays_until_the_next_send(
        self,
        running: ServedFakeController,
        controller_client: ControllerClient,
        session_name: str,
    ) -> None:
        controller_client.send_message(ENV, session_name, "Check the badge.")
        offsets = running.play(ENV, session_name, raw_turn("turn_text"))
        running.finish(ENV, session_name)

        with controller_client.open_response_stream(
            ENV, session_name, offsets[-1]
        ) as stream:
            assert [type(f) for f in stream] == [ResultFrame]

        controller_client.send_message(ENV, session_name, "And the layout?")
        with controller_client.open_response_stream(
            ENV, session_name, offsets[-1]
        ) as stream:
            frames = iter(stream)
            running.play(ENV, session_name, ["second turn"])
            assert next(frames) == RawFrame(
                offsets[-1] + len("second turn") + 1, "second turn"
            )
            running.finish(ENV, session_name)
            result = next(frames)
        assert isinstance(result, ResultFrame) and result.turn == 2

    @pytest.mark.parametrize(
        ("outcome", "is_error", "interrupted", "status"),
        [
            ("success", False, False, "idle"),
            ("error", True, False, "idle"),
            ("interrupted", False, True, "idle"),
            ("spawn-failure", True, False, "error"),
            ("ended", True, False, "ended"),
        ],
    )
    def test_each_outcome_reaches_the_result_frame(
        self,
        running: ServedFakeController,
        controller_client: ControllerClient,
        session_name: str,
        outcome: FinishOutcome,
        is_error: bool,
        interrupted: bool,
        status: str,
    ) -> None:
        controller_client.send_message(ENV, session_name, "Check the badge.")
        running.finish(ENV, session_name, outcome=outcome, result="text")

        with controller_client.open_response_stream(ENV, session_name, 0) as stream:
            (frame,) = list(stream)

        assert isinstance(frame, ResultFrame)
        assert (frame.is_error, frame.interrupted, frame.result) == (
            is_error,
            interrupted,
            "text",
        )
        assert controller_client.get_session(ENV, session_name).status == status

    def test_lines_pass_verbatim_and_offsets_count_bytes(
        self,
        running: ServedFakeController,
        controller_client: ControllerClient,
        session_name: str,
    ) -> None:
        lines = ["", "not json at all", '{"type":"assistant","text":"grün ✓"}', "a\rb"]
        controller_client.send_message(ENV, session_name, "Check the badge.")
        running.play(ENV, session_name, lines)
        running.finish(ENV, session_name)

        with controller_client.open_response_stream(ENV, session_name, 0) as stream:
            frames = list(stream)[:-1]

        assert frames == [
            RawFrame(o, line) for o, line in zip(_offsets(lines), lines, strict=True)
        ]
        assert (
            frames[2].offset
            == 1 + 16 + len('{"type":"assistant","text":"grün ✓"}'.encode()) + 1
        )

    def test_a_bounded_stream_ends_incomplete(
        self,
        running: ServedFakeController,
        controller_client: ControllerClient,
        session_name: str,
    ) -> None:
        controller_client.send_message(ENV, session_name, "Check the badge.")

        with controller_client.open_response_stream(
            ENV, session_name, 0, wait_ms=300
        ) as stream:
            frames = list(stream)

        assert frames == [IncompleteFrame("busy")]

    @pytest.mark.parametrize(
        ("arrange", "problem_type"),
        [
            (lambda fake, name: fake.set_status(ENV, "stopping"), "conflict"),
            (lambda fake, name: fake.unreachable(ENV), "worker-unreachable"),
            (lambda fake, name: fake.restart(ENV), "conflict"),
        ],
    )
    def test_open_response_stream_behind_the_gate(
        self,
        running: ServedFakeController,
        controller_client: ControllerClient,
        session_name: str,
        arrange: Callable[[ServedFakeController, str], Any],
        problem_type: str,
    ) -> None:
        arrange(running, session_name)

        with pytest.raises(ControllerProblem) as caught:
            controller_client.open_response_stream(ENV, session_name, 0)

        assert caught.value.problem_type == problem_type

    def test_open_response_stream_of_a_reaped_session_is_not_found(
        self,
        running: ServedFakeController,
        controller_client: ControllerClient,
        session_name: str,
    ) -> None:
        running.restart(ENV)
        running.set_status(ENV, "running")

        with pytest.raises(ControllerProblem) as caught:
            controller_client.open_response_stream(ENV, session_name, 0)

        assert caught.value.problem_type is ControllerProblemType.NOT_FOUND

    @pytest.mark.parametrize(
        "cut",
        [
            lambda fake: fake.drop_streams(),
            lambda fake: fake.restart(ENV),
        ],
    )
    def test_a_stream_cut_before_the_result_raises(
        self,
        running: ServedFakeController,
        controller_client: ControllerClient,
        session_name: str,
        cut: Callable[[ServedFakeController], None],
    ) -> None:
        controller_client.send_message(ENV, session_name, "Check the badge.")
        running.play(ENV, session_name, ["one line"])

        with controller_client.open_response_stream(ENV, session_name, 0) as stream:
            frames = iter(stream)
            assert next(frames).line == "one line"
            cut(running)
            with pytest.raises(ExternalServiceException) as caught:
                next(frames)

        assert caught.value.cause == "the stream ended before the turn's result"

    def test_a_silent_stream_drops_at_the_read_timeout(
        self,
        container: ServiceContainer,
        health_service: HealthService,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        fake = ServedFakeController(keepalive_seconds=30)
        try:
            fake.add_environment(ENV, status="running")
            client = ControllerClient(
                fake.url, FAKE_CONTROLLER_TOKEN, health_service, ControllerOutage()
            )
            name = client.create_headless_session(ENV, HeadlessCreateRequest()).name
            client.send_message(ENV, name, "Check the badge.")
            monkeypatch.setattr(
                controller_client_module, "STREAM_READ_TIMEOUT_SECONDS", 0.3
            )

            with client.open_response_stream(ENV, name, 0) as stream:
                with pytest.raises(ExternalServiceException) as caught:
                    list(stream)

            assert caught.value.cause.startswith("the stream dropped:")
        finally:
            fake.close()

    def test_close_wakes_a_blocked_read_and_ends_the_stream_quietly(
        self, container: ServiceContainer, health_service: HealthService
    ) -> None:
        fake = ServedFakeController(keepalive_seconds=30)
        try:
            fake.add_environment(ENV, status="running")
            client = ControllerClient(
                fake.url, FAKE_CONTROLLER_TOKEN, health_service, ControllerOutage()
            )
            name = client.create_headless_session(ENV, HeadlessCreateRequest()).name
            client.send_message(ENV, name, "Check the badge.")
            fake.play(ENV, name, ["one line"])
            stream = client.open_response_stream(ENV, name, 0)
            first = threading.Event()
            outcome: list[object] = []

            def read() -> None:
                try:
                    for frame in stream:
                        outcome.append(frame)
                        first.set()
                    outcome.append("ended")
                except Exception as error:
                    outcome.append(error)

            reader = threading.Thread(target=read)
            reader.start()
            assert first.wait(5)

            stream.close()
            reader.join(5)

            assert not reader.is_alive()
            assert outcome == [RawFrame(9, "one line"), "ended"]
        finally:
            fake.close()

    # -- The fleet stream ---------------------------------------------------

    def test_the_fleet_stream_seeds_each_environments_sessions(
        self,
        running: ServedFakeController,
        controller_client: ControllerClient,
        session_name: str,
    ) -> None:
        running.add_environment("env-2")

        with controller_client.open_fleet_stream() as stream:
            frames = iter(stream)
            usage = next(frames)
            seeded = [next(frames), next(frames)]

        assert isinstance(usage, UsageFrame)
        assert [(f.env_id, [s.name for s in f.sessions]) for f in seeded] == [  # type: ignore[union-attr]
            (ENV, [session_name]),
            ("env-2", []),
        ]

    def test_the_fleet_stream_carries_state_sessions_and_gone(
        self, fake_controller: ServedFakeController, controller_client: ControllerClient
    ) -> None:
        with controller_client.open_fleet_stream() as stream:
            frames = iter(stream)
            assert isinstance(next(frames), UsageFrame)
            fake_controller.add_environment(ENV, exempt=True)
            added = next(frames)
            controller_client.start_environment(ENV)
            starting, running = next(frames), next(frames)
            controller_client.create_headless_session(ENV, HeadlessCreateRequest())
            sessions = next(frames)
            fake_controller.remove_environment(ENV)
            swept, gone = next(frames), next(frames)

        assert isinstance(added, StateFrame) and added.environment.exempt is True
        assert added.environment.mode == "normal"
        assert added.environment.last_env_activity is None
        assert [starting.environment.status, running.environment.status] == [  # type: ignore[union-attr]
            "starting",
            "running",
        ]
        assert isinstance(sessions, SessionsFrame)
        assert [s.name for s in sessions.sessions] == ["claude-1"]
        assert swept == SessionsFrame(ENV, ())
        assert gone == GoneFrame(ENV)

    def test_the_fleet_stream_gives_a_status_pilot_does_not_know_as_reported(
        self, running: ServedFakeController, controller_client: ControllerClient
    ) -> None:
        with controller_client.open_fleet_stream() as stream:
            frames = iter(stream)
            assert isinstance(next(frames), UsageFrame)
            assert isinstance(next(frames), SessionsFrame)
            running.serve_status(ENV, "hibernating")
            unknown = next(frames)
            running.serve_status(ENV, None)
            known = next(frames)

        assert isinstance(unknown, StateFrame) and isinstance(known, StateFrame)
        assert not isinstance(unknown.environment, ControllerEnvironment)
        assert (unknown.environment.env_id, unknown.environment.status) == (
            ENV,
            "hibernating",
        )
        assert isinstance(known.environment, ControllerEnvironment)
        assert known.environment.status == "running"

    def test_the_fleet_stream_gives_a_session_pilot_does_not_know_as_reported(
        self,
        running: ServedFakeController,
        controller_client: ControllerClient,
        session_name: str,
    ) -> None:
        with controller_client.open_fleet_stream() as stream:
            frames = iter(stream)
            assert isinstance(next(frames), UsageFrame)
            assert isinstance(next(frames), SessionsFrame)
            running.serve_session(ENV, session_name, state="parked")
            parked = next(frames)
            running.serve_session(ENV, session_name, mode="scheduled")
            scheduled = next(frames)

        assert isinstance(parked, SessionsFrame) and isinstance(
            scheduled, SessionsFrame
        )
        [parked_view], [scheduled_view] = parked.sessions, scheduled.sessions
        assert not isinstance(parked_view, SessionView)
        assert not isinstance(scheduled_view, SessionView)
        assert (parked_view.name, parked_view.state, parked_view.mode) == (
            session_name,
            "parked",
            "headless",
        )
        assert (scheduled_view.state, scheduled_view.mode) == ("running", "scheduled")

    @pytest.mark.parametrize("status", ["running", "hibernating"])
    def test_a_state_frame_of_another_shape_fails_the_stream(
        self, health_service: HealthService, status: str
    ) -> None:
        body = [
            b"event: state\ndata: "
            + json.dumps({"envId": ENV, "status": status}).encode()
            + b"\n\n"
        ]
        with _scripted("200 OK", [("Content-Type", "text/event-stream")], body) as url:
            client = ControllerClient(url, "t", health_service, ControllerOutage())
            with client.open_fleet_stream() as stream:
                with pytest.raises(ExternalServiceException) as caught:
                    next(iter(stream))

        assert caught.value.cause.startswith("the controller's answer does not parse")

    def test_the_fleet_stream_carries_a_create_rename_reset_and_delete(
        self, fake_controller: ServedFakeController, controller_client: ControllerClient
    ) -> None:
        with controller_client.open_fleet_stream() as stream:
            frames = iter(stream)
            assert isinstance(next(frames), UsageFrame)
            env_id = controller_client.create_environment("example/Example").env_id
            created = [next(frames), next(frames)]
            controller_client.rename_environment(env_id, "example")
            renamed = next(frames)
            controller_client.stop_environment(env_id)
            stopped = [next(frames), next(frames)]
            controller_client.reset_environment(env_id)
            reset = [next(frames), next(frames)]
            controller_client.delete_environment(env_id)
            deleting, gone = next(frames), next(frames)

        states = [*created, *stopped, *reset, deleting]
        assert [f.environment.status for f in states] == [  # type: ignore[union-attr]
            "provisioning",
            "running",
            "stopping",
            "stopped",
            "starting",
            "running",
            "deleting",
        ]
        assert isinstance(renamed, StateFrame) and renamed.environment.name == "example"
        assert gone == GoneFrame(env_id)

    def test_the_fleet_stream_skips_the_channels_pilot_does_not_read(
        self, health_service: HealthService
    ) -> None:
        environment = _ENVIRONMENT
        body = [
            b": keepalive\n\n",
            b'event: notification\nid: 7\ndata: {"envId":"x","message":"hi"}\n\n',
            b'event: enrollment\ndata: {"requestId":"secret"}\n\n',
            b'event: timer-gone\ndata: {"timerId":"t"}\n\n',
            b"event: state\ndata: " + json.dumps(environment).encode() + b"\n\n",
        ]
        with _scripted("200 OK", [("Content-Type", "text/event-stream")], body) as url:
            client = ControllerClient(url, "t", health_service, ControllerOutage())
            with client.open_fleet_stream() as stream:
                frames = iter(stream)
                frame = next(frames)
                with pytest.raises(ExternalServiceException) as caught:
                    next(frames)

        assert isinstance(frame, StateFrame) and frame.environment.env_id == ENV
        assert caught.value.cause == "the controller ended the stream"

    def test_the_fleet_streams_first_frame_is_the_usage_reading(
        self, fake_controller: ServedFakeController, controller_client: ControllerClient
    ) -> None:
        fake_controller.add_environment(ENV)
        fake_controller.usage(
            five_hour=0.08,
            seven_day=1.02,
            five_hour_resets_at=datetime(2026, 10, 26, 21, tzinfo=UTC),
            seven_day_resets_at=datetime(2026, 10, 29, 10, tzinfo=UTC),
            taken_at=datetime(2026, 10, 26, 19, 51, 20, tzinfo=UTC),
        )

        with controller_client.open_fleet_stream() as stream:
            frames = iter(stream)
            usage, sessions = next(frames), next(frames)

        assert usage == UsageFrame(
            ControllerUsageReading(
                taken_at=datetime(2026, 10, 26, 19, 51, 20, tzinfo=UTC),
                stale=False,
                stale_reason=None,
                windows=[
                    ControllerUsageWindow(
                        window="five_hour",
                        share=0.08,
                        resets_at=datetime(2026, 10, 26, 21, tzinfo=UTC),
                    ),
                    ControllerUsageWindow(
                        window="seven_day",
                        share=1.02,
                        resets_at=datetime(2026, 10, 29, 10, tzinfo=UTC),
                    ),
                ],
            )
        )
        assert sessions == SessionsFrame(ENV, ())
        assert "GET /usage" not in fake_controller.calls

    def test_the_fleet_stream_carries_each_change_of_the_usage_reading(
        self, fake_controller: ServedFakeController, controller_client: ControllerClient
    ) -> None:
        with controller_client.open_fleet_stream() as stream:
            frames = iter(stream)
            seed = next(frames)
            fake_controller.usage(seven_day=0.4)
            fresh = next(frames)
            fake_controller.usage_stale("rate-limited")
            stale = next(frames)

        assert seed == UsageFrame(
            ControllerUsageReading(
                taken_at=None, stale=True, stale_reason="no-reading-yet", windows=[]
            )
        )
        assert isinstance(fresh, UsageFrame) and isinstance(stale, UsageFrame)
        assert [w.window for w in fresh.reading.windows] == ["seven_day"]
        assert (stale.reading.stale, stale.reading.stale_reason) == (
            True,
            "rate-limited",
        )
        assert stale.reading.taken_at == fresh.reading.taken_at
        assert stale.reading.windows == fresh.reading.windows

    def test_a_usage_frame_reads_a_stale_reason_and_a_window_pilot_does_not_know(
        self, fake_controller: ServedFakeController, controller_client: ControllerClient
    ) -> None:
        resets_at = datetime(2026, 10, 29, 10, tzinfo=UTC)
        fake_controller.usage(
            seven_day=0.4,
            seven_day_resets_at=resets_at,
            other_windows={"seven_day_opus": 0.2},
            taken_at=datetime(2026, 10, 26, 19, tzinfo=UTC),
        )
        fake_controller.usage_stale("quota-endpoint-moved")

        with controller_client.open_fleet_stream() as stream:
            usage = next(iter(stream))

        assert isinstance(usage, UsageFrame)
        assert usage.reading.stale_reason == "quota-endpoint-moved"
        week, opus = usage.reading.windows
        assert week == ControllerUsageWindow(
            window="seven_day", share=0.4, resets_at=resets_at
        )
        assert not isinstance(opus, ControllerUsageWindow)
        assert isinstance(opus, ReportedUsageWindow)
        assert (opus.window, opus.share) == ("seven_day_opus", 0.2)

    @pytest.mark.parametrize("window", ["seven_day", "seven_day_opus"])
    def test_a_usage_window_of_another_shape_fails_the_stream(
        self, health_service: HealthService, window: str
    ) -> None:
        reading = {
            "takenAt": "2026-10-26T19:00:00Z",
            "stale": False,
            "staleReason": None,
            "windows": [{"window": window, "share": 0.4}],
        }
        body = [b"event: usage\ndata: " + json.dumps(reading).encode() + b"\n\n"]
        with _scripted("200 OK", [("Content-Type", "text/event-stream")], body) as url:
            client = ControllerClient(url, "t", health_service, ControllerOutage())
            with client.open_fleet_stream() as stream:
                with pytest.raises(ExternalServiceException) as caught:
                    next(iter(stream))

        assert caught.value.cause.startswith("the controller's answer does not parse")

    def test_a_usage_frame_of_another_shape_fails_the_stream(
        self, health_service: HealthService
    ) -> None:
        body = [b'event: usage\ndata: {"takenAt":null,"stale":"often"}\n\n']
        with _scripted("200 OK", [("Content-Type", "text/event-stream")], body) as url:
            client = ControllerClient(url, "t", health_service, ControllerOutage())
            with client.open_fleet_stream() as stream:
                with pytest.raises(ExternalServiceException) as caught:
                    next(iter(stream))

        assert caught.value.cause.startswith("the controller's answer does not parse")

    def test_close_ends_the_fleet_stream_quietly(
        self, fake_controller: ServedFakeController, controller_client: ControllerClient
    ) -> None:
        stream = controller_client.open_fleet_stream()
        threading.Timer(0.3, stream.close).start()

        assert [type(frame) for frame in stream] == [UsageFrame]

    # -- Files ----------------------------------------------------------------

    @pytest.mark.parametrize("status", ["running", "stopped", "starting", "error"])
    def test_read_file_answers_its_bytes_and_their_sha256_in_any_status(
        self,
        fake_controller: ServedFakeController,
        controller_client: ControllerClient,
        status: EnvironmentStatus,
    ) -> None:
        fake_controller.add_environment(ENV, status=status)
        data = "# Example\n\nä line\n".encode()
        fake_controller.put_file(ENV, "/work/Example/docs/example.md", data)

        content = controller_client.read_file(ENV, "/work/Example/docs/example.md")

        assert content == FileContent(data, hashlib.sha256(data).hexdigest())

    def test_read_file_of_a_file_at_the_cap_is_read_whole(
        self, running: ServedFakeController, controller_client: ControllerClient
    ) -> None:
        data = b"x" * FILE_SIZE_CAP
        running.put_file(ENV, "/work/large.bin", data)

        assert controller_client.read_file(ENV, "/work/large.bin").data == data

    @pytest.mark.parametrize(
        ("path", "problem_type"),
        [
            ("/work/missing.md", ControllerProblemType.NOT_FOUND),
            ("/work/Example", ControllerProblemType.NOT_A_FILE),
            ("/work", ControllerProblemType.NOT_A_FILE),
            ("/work/large.bin", ControllerProblemType.FILE_TOO_LARGE),
            ("/etc/passwd", ControllerProblemType.PATH_OUTSIDE_WORK),
            ("/work/../etc/passwd", ControllerProblemType.PATH_OUTSIDE_WORK),
            ("work/Example/a.md", ControllerProblemType.PATH_OUTSIDE_WORK),
        ],
    )
    def test_read_file_refusals_are_problems_to_switch_on(
        self,
        running: ServedFakeController,
        controller_client: ControllerClient,
        controller_outage: ControllerOutage,
        path: str,
        problem_type: ControllerProblemType,
    ) -> None:
        running.put_file(ENV, "/work/Example/a.md", b"a")
        running.put_file(ENV, "/work/large.bin", b"x" * (FILE_SIZE_CAP + 1))

        with pytest.raises(ControllerProblem) as caught:
            controller_client.read_file(ENV, path)

        assert caught.value.problem_type is problem_type
        assert caught.value.operation == f"read {path} in environment {ENV}"
        assert not controller_outage.holds

    def test_read_file_of_an_unknown_environment_is_not_found(
        self, fake_controller: ServedFakeController, controller_client: ControllerClient
    ) -> None:
        with pytest.raises(ControllerProblem) as caught:
            controller_client.read_file(ENV, "/work/a.md")

        assert caught.value.problem_type is ControllerProblemType.NOT_FOUND

    def test_a_refusal_carries_the_controllers_detail(
        self, running: ServedFakeController, controller_client: ControllerClient
    ) -> None:
        running.put_file(ENV, "/work/large.bin", b"x" * (FILE_SIZE_CAP + 1))

        with pytest.raises(ControllerProblem) as caught:
            controller_client.read_file(ENV, "/work/large.bin")

        detail = (
            f"the file surface reads and writes files of at most {FILE_SIZE_CAP} bytes"
        )
        assert caught.value.title == "'/work/large.bin' is too large"
        assert caught.value.detail == detail
        assert caught.value.cause == (
            "the controller answered 413 file-too-large: "
            f"'/work/large.bin' is too large; {detail}"
        )

    @pytest.mark.parametrize("status", ["running", "stopped", "error"])
    def test_write_file_creates_the_file_and_its_folders_in_any_settled_status(
        self,
        fake_controller: ServedFakeController,
        controller_client: ControllerClient,
        status: EnvironmentStatus,
    ) -> None:
        fake_controller.add_environment(ENV, status=status)
        data = b"# Answered\n"

        written = controller_client.write_file(ENV, "/work/Example/new/a.md", data)

        assert written == hashlib.sha256(data).hexdigest()
        assert fake_controller.environment(ENV).files == {
            "/work/Example/new/a.md": data
        }

    def test_write_file_overwrites_in_place_with_no_expected_hash(
        self, running: ServedFakeController, controller_client: ControllerClient
    ) -> None:
        running.put_file(ENV, "/work/Example/a.md", b"# Asked\n")

        controller_client.write_file(ENV, "/work/Example/a.md", b"# Answered\n")

        assert running.file_text(ENV, "/work/Example/a.md") == "# Answered\n"
        # The fake refuses an expectedSha256, so the write sent none.
        assert running.calls == [
            f"PUT /environments/{ENV}/file?path=%2Fwork%2FExample%2Fa.md"
        ]

    def test_write_file_of_a_file_at_the_cap_is_written_whole(
        self, running: ServedFakeController, controller_client: ControllerClient
    ) -> None:
        data = b"x" * FILE_SIZE_CAP

        controller_client.write_file(ENV, "/work/large.bin", data)

        assert running.environment(ENV).files["/work/large.bin"] == data

    @pytest.mark.parametrize(
        ("path", "size", "problem_type"),
        [
            ("/work/Example", 1, ControllerProblemType.NOT_A_FILE),
            ("/work/Example/a.md/b.md", 1, ControllerProblemType.NOT_A_DIRECTORY),
            ("/work/b.md", FILE_SIZE_CAP + 1, ControllerProblemType.FILE_TOO_LARGE),
            ("/home/example/b.md", 1, ControllerProblemType.PATH_OUTSIDE_WORK),
        ],
    )
    def test_write_file_refusals_are_problems_to_switch_on(
        self,
        running: ServedFakeController,
        controller_client: ControllerClient,
        path: str,
        size: int,
        problem_type: ControllerProblemType,
    ) -> None:
        running.put_file(ENV, "/work/Example/a.md", b"a")

        with pytest.raises(ControllerProblem) as caught:
            controller_client.write_file(ENV, path, b"x" * size)

        assert caught.value.problem_type is problem_type
        assert caught.value.operation == f"write {path} in environment {ENV}"
        assert running.environment(ENV).files == {"/work/Example/a.md": b"a"}

    @pytest.mark.parametrize("status", ["provisioning", "starting", "deleting"])
    def test_write_file_during_the_controllers_own_work_on_the_tree_is_a_conflict(
        self,
        fake_controller: ServedFakeController,
        controller_client: ControllerClient,
        status: EnvironmentStatus,
    ) -> None:
        fake_controller.add_environment(ENV, status=status)
        fake_controller.put_file(ENV, "/work/a.md", b"a")

        with pytest.raises(ControllerProblem) as caught:
            controller_client.write_file(ENV, "/work/a.md", b"b")

        assert caught.value.problem_type is ControllerProblemType.CONFLICT
        assert fake_controller.environment(ENV).files == {"/work/a.md": b"a"}
        # Reads are unaffected.
        assert controller_client.read_file(ENV, "/work/a.md").data == b"a"

    def test_write_file_once_the_bring_up_has_settled_is_written(
        self, fake_controller: ServedFakeController, controller_client: ControllerClient
    ) -> None:
        fake_controller.add_environment(ENV)
        fake_controller.settle_starts(ENV, None)
        controller_client.start_environment(ENV)
        with pytest.raises(ControllerProblem):
            controller_client.write_file(ENV, "/work/a.md", b"a")

        fake_controller.set_status(ENV, "running")
        controller_client.write_file(ENV, "/work/a.md", b"a")

        assert fake_controller.file_text(ENV, "/work/a.md") == "a"

    @pytest.mark.parametrize("status", ["running", "stopped", "error"])
    def test_delete_file_deletes_the_file_in_any_settled_status(
        self,
        fake_controller: ServedFakeController,
        controller_client: ControllerClient,
        status: EnvironmentStatus,
    ) -> None:
        fake_controller.add_environment(ENV, status=status)
        fake_controller.put_file(ENV, "/work/.halt", b"")
        fake_controller.put_file(ENV, "/work/a.md", b"a")

        controller_client.delete_file(ENV, "/work/.halt")

        assert fake_controller.environment(ENV).files == {"/work/a.md": b"a"}
        assert fake_controller.calls == [
            f"DELETE /environments/{ENV}/file?path=%2Fwork%2F.halt"
        ]

    def test_delete_file_of_nothing_at_the_path_or_of_an_environment_gone_is_deleted(
        self, running: ServedFakeController, controller_client: ControllerClient
    ) -> None:
        controller_client.delete_file(ENV, "/work/.halt")
        controller_client.delete_file("gone-env", "/work/.halt")

        assert running.calls == [
            f"DELETE /environments/{ENV}/file?path=%2Fwork%2F.halt",
            "DELETE /environments/gone-env/file?path=%2Fwork%2F.halt",
        ]

    @pytest.mark.parametrize(
        ("path", "problem_type"),
        [
            ("/work/Example", ControllerProblemType.NOT_A_FILE),
            ("/home/example/a.md", ControllerProblemType.PATH_OUTSIDE_WORK),
        ],
    )
    def test_delete_file_refusals_are_problems_to_switch_on(
        self,
        running: ServedFakeController,
        controller_client: ControllerClient,
        path: str,
        problem_type: ControllerProblemType,
    ) -> None:
        running.put_file(ENV, "/work/Example/a.md", b"a")

        with pytest.raises(ControllerProblem) as caught:
            controller_client.delete_file(ENV, path)

        assert caught.value.problem_type is problem_type
        assert caught.value.operation == f"delete {path} in environment {ENV}"
        assert running.environment(ENV).files == {"/work/Example/a.md": b"a"}

    @pytest.mark.parametrize("status", ["provisioning", "starting", "deleting"])
    def test_delete_file_during_the_controllers_own_work_on_the_tree_is_a_conflict(
        self,
        fake_controller: ServedFakeController,
        controller_client: ControllerClient,
        status: EnvironmentStatus,
    ) -> None:
        fake_controller.add_environment(ENV, status=status)
        fake_controller.put_file(ENV, "/work/.halt", b"")

        with pytest.raises(ControllerProblem) as caught:
            controller_client.delete_file(ENV, "/work/.halt")

        assert caught.value.problem_type is ControllerProblemType.CONFLICT
        assert fake_controller.environment(ENV).files == {"/work/.halt": b""}

    @pytest.mark.parametrize("folder", ["/work/Example/docs", "/work/Example/docs/"])
    def test_list_folder_files_names_every_file_under_it_through_the_folder(
        self,
        fake_controller: ServedFakeController,
        controller_client: ControllerClient,
        folder: str,
    ) -> None:
        fake_controller.add_environment(ENV)
        for path in (
            "/work/Example/docs/b.md",
            "/work/Example/docs/A.md",
            "/work/Example/docs/img/logo.png",
            "/work/Example/docs/img/deep/er/x.txt",
            "/work/Example/other.md",
        ):
            fake_controller.put_file(ENV, path, b"x")

        files = controller_client.list_folder_files(ENV, folder)

        assert files == [
            "/work/Example/docs/A.md",
            "/work/Example/docs/b.md",
            "/work/Example/docs/img/deep/er/x.txt",
            "/work/Example/docs/img/logo.png",
        ]

    def test_list_folder_files_reads_every_page_of_a_folder(
        self, running: ServedFakeController, controller_client: ControllerClient
    ) -> None:
        names = [f"{index:04}.md" for index in range(LISTING_PAGE_CAP + 1)]
        for name in names:
            running.put_file(ENV, f"/work/many/{name}", b"x")

        files = controller_client.list_folder_files(ENV, "/work/many")

        assert files == [f"/work/many/{name}" for name in names]
        assert running.calls == [
            f"GET /environments/{ENV}/files?path=%2Fwork%2Fmany&offset=0&limit=1000",
            f"GET /environments/{ENV}/files?path=%2Fwork%2Fmany&offset=1000&limit=1000",
        ]

    def test_list_folder_files_of_an_empty_tree_is_empty(
        self, running: ServedFakeController, controller_client: ControllerClient
    ) -> None:
        assert controller_client.list_folder_files(ENV, "/work") == []

    @pytest.mark.parametrize(
        ("path", "problem_type"),
        [
            ("/work/a.md", ControllerProblemType.NOT_A_DIRECTORY),
            ("/work/missing", ControllerProblemType.NOT_FOUND),
            ("/srv", ControllerProblemType.PATH_OUTSIDE_WORK),
        ],
    )
    def test_list_folder_files_refusals_are_problems_to_switch_on(
        self,
        running: ServedFakeController,
        controller_client: ControllerClient,
        path: str,
        problem_type: ControllerProblemType,
    ) -> None:
        running.put_file(ENV, "/work/a.md", b"a")

        with pytest.raises(ControllerProblem) as caught:
            controller_client.list_folder_files(ENV, path)

        assert caught.value.problem_type is problem_type
        assert caught.value.operation == f"list {path} in environment {ENV}"

    @pytest.mark.parametrize(
        "call",
        [
            lambda client: client.read_file(ENV, "/work/a.md"),
            lambda client: client.write_file(ENV, "/work/a.md", b"a"),
            lambda client: client.delete_file(ENV, "/work/a.md"),
            lambda client: client.list_folder_files(ENV, "/work"),
        ],
        ids=["read", "write", "delete", "list"],
    )
    def test_a_file_route_of_an_unreadable_environment_turns_no_outage_on(
        self,
        running: ServedFakeController,
        controller_client: ControllerClient,
        controller_outage: ControllerOutage,
        call: Callable[[ControllerClient], Any],
    ) -> None:
        running.unreadable(ENV)

        with pytest.raises(ControllerProblem) as caught:
            call(controller_client)

        assert caught.value.problem_type is ControllerProblemType.ENVIRONMENT_UNREADABLE
        assert not controller_outage.holds

    @pytest.mark.parametrize(
        "call",
        [
            lambda client: client.read_file(ENV, "/work/a.md"),
            lambda client: client.write_file(ENV, "/work/a.md", b"a"),
            lambda client: client.delete_file(ENV, "/work/a.md"),
            lambda client: client.list_folder_files(ENV, "/work"),
        ],
        ids=["read", "write", "delete", "list"],
    )
    def test_a_file_route_of_a_controller_out_is_unreachable(
        self,
        running: ServedFakeController,
        controller_client: ControllerClient,
        controller_outage: ControllerOutage,
        call: Callable[[ControllerClient], Any],
    ) -> None:
        running.outage()

        with pytest.raises(ControllerUnreachable):
            call(controller_client)

        assert controller_outage.holds

    # -- What the controller answers that no fake does ------------------------

    def test_a_problem_no_caller_switches_on_is_a_failing_upstream(
        self, health_service: HealthService
    ) -> None:
        outage = ControllerOutage()
        with _scripted(*_problem(500, "internal")) as url:
            client = ControllerClient(url, "t", health_service, outage)
            with pytest.raises(ExternalServiceException) as caught:
                client.list_environments()

        assert not isinstance(caught.value, ControllerProblem | ControllerUnreachable)
        assert (
            caught.value.cause
            == "the controller answered 500 internal: a scripted problem"
        )
        # The controller answered, about the call (review O2).
        assert not outage.holds

    @pytest.mark.parametrize(
        ("status", "problem_type"),
        [(502, "worker-unreachable"), (503, "environment-unreadable")],
    )
    def test_a_5xx_carrying_the_controllers_own_problem_turns_no_outage_on(
        self, health_service: HealthService, status: int, problem_type: str
    ) -> None:
        outage = ControllerOutage()
        with _scripted(*_problem(status, problem_type)) as url:
            client = ControllerClient(url, "t", health_service, outage)
            with pytest.raises(ExternalServiceException) as caught:
                client.list_sessions(ENV)

        assert not isinstance(caught.value, ControllerUnreachable)
        assert not outage.holds

    @pytest.mark.parametrize(
        ("status", "content_type"),
        [
            ("502 Bad Gateway", "text/html"),
            ("503 Service Unavailable", "text/html"),
            ("504 Gateway Timeout", "text/plain"),
        ],
    )
    def test_an_ingress_5xx_is_the_controller_not_answering(
        self, health_service: HealthService, status: str, content_type: str
    ) -> None:
        outage = ControllerOutage()
        body = [b"<html><body><h1>Bad Gateway</h1></body></html>"]
        with _scripted(status, [("Content-Type", content_type)], body) as url:
            client = ControllerClient(url, "t", health_service, outage)
            with pytest.raises(ControllerUnreachable) as caught:
                client.start_environment(ENV)

        assert caught.value.cause == (
            f"the controller did not answer: {status}, not the controller's own"
        )
        assert outage.holds

    def test_a_problem_type_under_another_status_is_not_switched_on(
        self, health_service: HealthService
    ) -> None:
        with _scripted(*_problem(500, "not-found")) as url:
            client = ControllerClient(url, "t", health_service, ControllerOutage())
            with pytest.raises(ExternalServiceException) as caught:
                client.get_environment(ENV)

        assert not isinstance(caught.value, ControllerProblem)

    def test_a_routers_404_is_not_an_unknown_environment(
        self, health_service: HealthService
    ) -> None:
        body = [b'{"detail":"Not Found"}']
        with _scripted(
            "404 Not Found", [("Content-Type", "application/json")], body
        ) as url:
            client = ControllerClient(url, "t", health_service, ControllerOutage())
            with pytest.raises(ExternalServiceException) as caught:
                client.get_environment(ENV)

        assert not isinstance(caught.value, ControllerProblem)
        assert caught.value.cause == "the controller answered 404: Not Found"

    def test_an_unexpected_success_status_is_a_failing_upstream(
        self, health_service: HealthService
    ) -> None:
        with _scripted(
            "200 OK", [("Content-Type", "application/json")], [b"{}"]
        ) as url:
            client = ControllerClient(url, "t", health_service, ControllerOutage())
            with pytest.raises(ExternalServiceException) as caught:
                client.send_message(ENV, "claude-1", "Check the badge.")

        assert caught.value.cause.startswith("the controller answered 200")

    def test_a_problem_no_caller_switches_on_carries_its_detail(
        self, health_service: HealthService
    ) -> None:
        body = json.dumps(
            {"type": "internal", "title": "a fault", "detail": "the log holds it"}
        )
        with _scripted(
            "500 Internal Server Error",
            [("Content-Type", "application/problem+json")],
            [body.encode()],
        ) as url:
            client = ControllerClient(url, "t", health_service, ControllerOutage())
            with pytest.raises(ExternalServiceException) as caught:
                client.read_file(ENV, "/work/a.md")

        assert caught.value.cause == (
            "the controller answered 500 internal: a fault; the log holds it"
        )

    @pytest.mark.parametrize(
        ("status", "call"),
        [
            ("200 OK", lambda client: client.read_file(ENV, "/work/a.md")),
            ("204 No Content", lambda client: client.write_file(ENV, "/a", b"a")),
        ],
        ids=["read", "write"],
    )
    def test_a_file_answer_without_its_sha256_is_a_failing_upstream(
        self,
        health_service: HealthService,
        status: str,
        call: Callable[[ControllerClient], Any],
    ) -> None:
        headers = [("Content-Type", "application/octet-stream")]
        with _scripted(status, headers, [b""]) as url:
            client = ControllerClient(url, "t", health_service, ControllerOutage())
            with pytest.raises(ExternalServiceException) as caught:
                call(client)

        assert caught.value.cause == (
            f"the answer came without its {CONTENT_SHA256_HEADER}"
        )

    def test_list_folder_files_names_a_linked_folders_files_through_the_folder(
        self, health_service: HealthService
    ) -> None:
        # The controller lists a folder under its resolved path: the folder
        # here is a link to /work/Example/real.
        body = json.dumps(
            {
                "files": [
                    {"path": "/work/Example/real/b.md", "isDirectory": False},
                    {"path": "/work/Example/real/a.md", "isDirectory": False},
                ],
                "limitHit": False,
            }
        )
        with _scripted(
            "200 OK", [("Content-Type", "application/json")], [body.encode()]
        ) as url:
            client = ControllerClient(url, "t", health_service, ControllerOutage())
            files = client.list_folder_files(ENV, "/work/Example/docs")

        assert files == ["/work/Example/docs/a.md", "/work/Example/docs/b.md"]

    def test_an_answer_that_does_not_parse_is_a_failing_upstream(
        self, health_service: HealthService
    ) -> None:
        body = [b'{"items": [{"envId": "x"}], "unprojectable": []}']
        with _scripted("200 OK", [("Content-Type", "application/json")], body) as url:
            client = ControllerClient(url, "t", health_service, ControllerOutage())
            with pytest.raises(ExternalServiceException) as caught:
                client.list_environments()

        assert caught.value.cause.startswith("the controller's answer does not parse")

    def test_a_controller_that_does_not_answer_is_unreachable(
        self, health_service: HealthService
    ) -> None:
        outage = ControllerOutage()
        client = ControllerClient("http://127.0.0.1:9", "t", health_service, outage)

        with pytest.raises(ControllerUnreachable) as caught:
            client.list_environments()

        assert caught.value.cause.startswith("the controller did not answer")
        assert outage.holds

    def test_a_call_that_times_out_is_the_controller_not_answering(
        self, health_service: HealthService
    ) -> None:
        def silent(environ: Any, start_response: Callable[..., Any]) -> Iterable[bytes]:
            time.sleep(3)
            start_response("200 OK", [("Content-Type", "application/json")])
            return [b"{}"]

        outage = ControllerOutage()
        server = make_server("127.0.0.1", 0, silent, threaded=True)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            client = ControllerClient(
                f"http://127.0.0.1:{server.server_port}", "t", health_service, outage
            )
            # The probe waits 2 s for its answer.
            with pytest.raises(ControllerUnreachable) as caught:
                client.probe()
        finally:
            server.shutdown()
            server.server_close()
            thread.join()

        assert "timed out" in caught.value.cause
        assert outage.holds

    @pytest.mark.parametrize("answer", ["none", "ingress"])
    def test_a_controller_out_as_a_whole_is_unreachable(
        self,
        fake_controller: ServedFakeController,
        controller_client: ControllerClient,
        controller_outage: ControllerOutage,
        answer: str,
    ) -> None:
        fake_controller.outage(answer=answer)

        with pytest.raises(ControllerUnreachable) as caught:
            controller_client.list_environments()

        assert caught.value.cause.startswith("the controller did not answer")
        assert controller_outage.holds

    def test_a_response_stream_that_drops_once_answered_turns_no_outage_on(
        self,
        running: ServedFakeController,
        controller_client: ControllerClient,
        controller_outage: ControllerOutage,
        session_name: str,
    ) -> None:
        controller_client.send_message(ENV, session_name, "Check the badge.")
        stream = controller_client.open_response_stream(ENV, session_name, 0)
        threading.Timer(0.3, running.drop_streams).start()

        with stream, pytest.raises(ExternalServiceException) as caught:
            list(stream)

        assert not isinstance(caught.value, ControllerUnreachable)
        assert not controller_outage.holds

    def test_the_probe_returns_once_the_controller_answers(
        self,
        fake_controller: ServedFakeController,
        controller_client: ControllerClient,
        controller_outage: ControllerOutage,
    ) -> None:
        controller_client.probe()

        assert not controller_outage.holds

    def test_the_probe_of_a_controller_out_is_unreachable(
        self,
        fake_controller: ServedFakeController,
        controller_client: ControllerClient,
        controller_outage: ControllerOutage,
    ) -> None:
        fake_controller.outage(answer="ingress")

        with pytest.raises(ControllerUnreachable):
            controller_client.probe()

        assert controller_outage.holds

    @pytest.mark.parametrize(
        ("body", "cause"),
        [
            (b"event: raw\ndata: a line\n\n", "a raw frame came without its id"),
            (
                b'event: message\ndata: {"text":"hi"}\n\n',
                "the stream sent a 'message' frame, not one of format=raw's",
            ),
        ],
    )
    def test_a_response_frame_outside_the_contract_raises(
        self, health_service: HealthService, body: bytes, cause: str
    ) -> None:
        with _scripted(
            "200 OK", [("Content-Type", "text/event-stream")], [body]
        ) as url:
            client = ControllerClient(url, "t", health_service, ControllerOutage())
            with client.open_response_stream(ENV, "claude-1", 0) as stream:
                with pytest.raises(ExternalServiceException) as caught:
                    list(stream)

        assert caught.value.cause == cause

    def test_frames_split_across_reads_and_joined_in_one_parse_alike(
        self, health_service: HealthService
    ) -> None:
        body = [
            b"event: ra",
            b"w\nid: 4\ndata: abc\n",
            b"\nevent: raw\nid: 9\ndata: defg\n\nevent: result\ndata: ",
            b'{"turn":1}\n\n',
        ]
        with _scripted("200 OK", [("Content-Type", "text/event-stream")], body) as url:
            client = ControllerClient(url, "t", health_service, ControllerOutage())
            with client.open_response_stream(ENV, "claude-1", 0) as stream:
                frames = list(stream)

        assert frames == [
            RawFrame(4, "abc"),
            RawFrame(9, "defg"),
            ResultFrame(1, None, False, False, {"turn": 1}),
        ]

    # -- Readiness ----------------------------------------------------------

    def test_its_readiness_check_reports_the_controller(
        self,
        app: Flask,
        fake_controller: ServedFakeController,
        health_service: HealthService,
    ) -> None:
        ControllerClient(
            fake_controller.url,
            FAKE_CONTROLLER_TOKEN,
            health_service,
            ControllerOutage(),
        )

        with app.app_context():
            body, status = health_service.check_readyz()

        assert status == 200
        assert body["checks"]["controller"]["status"] == "ok"

    def test_a_controller_down_degrades_readiness_without_failing_it(
        self, app: Flask, health_service: HealthService
    ) -> None:
        ControllerClient("http://127.0.0.1:9", "t", health_service, ControllerOutage())

        with app.app_context():
            body, status = health_service.check_readyz()

        assert status == 200
        assert body["status"] == "degraded"
        assert body["checks"]["controller"]["status"] == "error"

    def test_check_readiness_reads_the_controllers_own_readyz(
        self, health_service: HealthService
    ) -> None:
        body = [b'{"status":"not-ready","checks":{}}']
        with _scripted(
            "503 Unavailable", [("Content-Type", "application/json")], body
        ) as url:
            result = ControllerClient(
                url, "t", health_service, ControllerOutage()
            ).check_readiness()

        assert result.status is CheckStatus.ERROR
        assert result.detail == "the controller answered 503"


class TestControllerTls:
    """The controller's certificate is verified against `ca_file`: the homelab's
    authority signs `kubecoder.home`'s, and no public root does."""

    @pytest.fixture
    def authority(self, tmp_path: Path) -> InventedCa:
        return invent_ca(tmp_path)

    @pytest.fixture
    def tls_controller(self, authority: InventedCa) -> Iterator[ServedFakeController]:
        fake = ServedFakeController(keepalive_seconds=0.2, tls=authority)
        try:
            yield fake
        finally:
            fake.close()

    def test_a_controller_its_ca_file_vouches_for_is_reached(
        self,
        app: Flask,
        authority: InventedCa,
        tls_controller: ServedFakeController,
        health_service: HealthService,
    ) -> None:
        tls_controller.add_environment(ENV, name="Example", status="running")
        client = ControllerClient(
            tls_controller.url,
            FAKE_CONTROLLER_TOKEN,
            health_service,
            ControllerOutage(),
            ca_file=authority.ca_file,
        )

        environments = client.list_environments().items
        with client.open_fleet_stream() as stream:
            frames = iter(stream)
            next(frames)
            seed = next(frames)
        with app.app_context():
            body, _ = health_service.check_readyz()

        assert [environment.env_id for environment in environments] == [ENV]
        assert seed == SessionsFrame(env_id=ENV, sessions=())
        assert body["checks"]["controller"]["status"] == "ok"

    @pytest.mark.parametrize(
        "ca_file", ["none", "another-authority"], ids=["default-trust", "another-ca"]
    )
    def test_a_certificate_its_ca_file_does_not_vouch_for_is_refused(
        self,
        tmp_path: Path,
        tls_controller: ServedFakeController,
        health_service: HealthService,
        ca_file: str,
    ) -> None:
        other = None
        if ca_file == "another-authority":
            directory = tmp_path / "other"
            directory.mkdir()
            other = invent_ca(directory).ca_file
        client = ControllerClient(
            tls_controller.url,
            FAKE_CONTROLLER_TOKEN,
            health_service,
            ControllerOutage(),
            ca_file=other,
        )

        with pytest.raises(ExternalServiceException) as caught:
            client.list_environments()

        assert "CERTIFICATE_VERIFY_FAILED" in caught.value.cause
