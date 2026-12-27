"""The controller's client's calls on a session, against the fake over real HTTP (design 2 §12, §14)."""

import json
from collections.abc import Callable
from typing import Any

import pytest

from app.services.controller_client import ControllerClient
from app.services.controller_outage import ControllerOutage
from app.services.controller_shapes import (
    ControllerProblem,
    ControllerProblemType,
    HeadlessCreateRequest,
    LaunchFolders,
)
from app.services.controller_stream import ResultFrame
from app.services.health_service import HealthService
from tests.services.controller.support import ENV, _scripted
from tests.support.fake_controller import ServedFakeController


class TestControllerClient:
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

    def test_list_launch_folders_answers_the_environments_folders(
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

        assert controller_client.list_launch_folders(ENV) == LaunchFolders(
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
            controller_client.list_launch_folders(ENV)

        assert caught.value.problem_type is ControllerProblemType.NOT_FOUND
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
