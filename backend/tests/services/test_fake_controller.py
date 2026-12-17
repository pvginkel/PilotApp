"""The fake controller's own surface: its verbs over HTTP, and what the client
never sends it (design 2 §12). Its controller routes are under test through
the real client, in `test_controller_client.py`."""

import json
import socket
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from pydantic import ValidationError
from werkzeug.test import Client, TestResponse

from app.services.controller_client import WAIT_HEADER
from app.services.controller_shapes import EnvironmentStatus
from app.services.fake_controller import FakeController
from app.services.fake_controller_records import (
    CLIENT_NAME,
    CLONE_HOST,
    ComposedImage,
    ExtraRepo,
    FakeControllerProblem,
)

TOKEN = "fake-token"
BEARER = {"Authorization": f"Bearer {TOKEN}"}

HOME_LOCAL: ComposedImage = {
    "kind": "image-volume",
    "name": "home-local",
    "image": "registry.example/home-local:latest",
}
DEV: ComposedImage = {
    "kind": "container",
    "name": "dev",
    "image": "registry.example/dev:latest",
}

NO_READING_YET = {
    "takenAt": None,
    "stale": True,
    "staleReason": "no-reading-yet",
    "windows": [],
}


@pytest.fixture
def fake() -> FakeController:
    return FakeController(TOKEN, keepalive_seconds=0.1)


@pytest.fixture
def http(fake: FakeController) -> Client:
    return Client(fake)


class TestFakeController:
    def test_a_verb_is_served_with_its_keyword_arguments_as_the_body(
        self, fake: FakeController, http: Client
    ) -> None:
        response = http.post(
            "/fake/add-environment",
            json={"env_id": "env-1", "status": "running", "exempt": True},
        )

        assert response.status_code == 204
        assert fake.environment("env-1").exempt is True

    def test_a_verb_with_an_answer_answers_it(
        self, fake: FakeController, http: Client
    ) -> None:
        fake.add_environment("env-1", status="running")
        created = http.post("/environments/env-1/sessions/headless", headers=BEARER)
        name = created.get_json()["name"]

        response = http.post(
            "/fake/play", json={"env_id": "env-1", "name": name, "lines": ["ab", "c"]}
        )

        assert response.status_code == 200
        assert response.get_json() == [3, 5]

    @pytest.mark.parametrize(
        "verb",
        [
            "add-environment",
            "set-extras",
            "remove-environment",
            "set-status",
            "set-exempt",
            "set-mode",
            "setup-running",
            "setup-steps",
            "set-reason",
            "add-issue",
            "set-ports",
            "set-folders",
            "repositories",
            "recent-repositories",
            "github-unreachable",
            "last-use",
            "image-drift",
            "exempt-repository",
            "timer-run",
            "settle-starts",
            "settle-creates",
            "restart",
            "recreate-pod",
            "unreachable",
            "outage",
            "capped",
            "no-limit",
            "not-whitelisted",
            "unprojectable",
            "unreadable",
            "serve-status",
            "serve-session",
            "no-sandbox-profile",
            "put-file",
            "file-text",
            "remove-file",
            "session-env",
            "busy",
            "title-session",
            "play",
            "finish",
            "write-log",
            "publish-state",
            "publish-sessions",
            "drop-streams",
            "usage",
            "usage-stale",
            "controller-restarted",
            "reset",
        ],
    )
    def test_every_verb_is_served(self, http: Client, verb: str) -> None:
        # No argument at all: a verb that takes one refuses with 422, one that
        # takes none answers 204; neither is unknown.
        response = http.post(f"/fake/{verb}", json={})

        assert response.status_code in (204, 422)

    def test_an_unknown_verb_is_not_found(self, http: Client) -> None:
        response = http.post("/fake/explode", json={})

        assert response.status_code == 404
        assert response.get_json()["type"] == "not-found"

    @pytest.mark.parametrize(
        "body", [{"env_id": 1}, {"env_id": "env-1", "status": "sleeping"}, ["env-1"]]
    )
    def test_a_verb_refuses_arguments_it_does_not_take(
        self, http: Client, body: object
    ) -> None:
        response = http.post("/fake/add-environment", json=body)

        assert response.status_code == 422
        assert response.headers["Content-Type"] == "application/problem+json"
        assert response.get_json()["type"] == "validation-error"

    def test_an_unprojectable_environment_is_listed_as_such(
        self, fake: FakeController, http: Client
    ) -> None:
        fake.add_environment("env-1")
        fake.add_environment("env-2")

        http.post("/fake/unprojectable", json={"env_id": "env-1"})

        listing = http.get("/environments", headers=BEARER).get_json()
        assert [item["envId"] for item in listing["items"]] == ["env-2"]
        assert listing["unprojectable"] == ["env-1"]

    def test_an_environment_lists_its_own_repository_alone_on_the_clone_host(
        self, fake: FakeController, http: Client
    ) -> None:
        fake.add_environment("env-1", repo="example/RecipeBox")

        (item,) = http.get("/environments", headers=BEARER).get_json()["items"]

        assert item["repos"] == [
            {
                "url": f"{CLONE_HOST}/example/RecipeBox.git",
                "dir": "/work/RecipeBox",
                "shared": False,
                "ref": "main",
            }
        ]

    def test_an_environments_extras_follow_its_own_and_an_edit_replaces_them(
        self, fake: FakeController, http: Client
    ) -> None:
        specs: ExtraRepo = {
            "url": "https://github.com/example/RecipeBoxSpecs",
            "dir": "/work/RecipeBoxSpecs",
            "shared": True,
        }
        fake.add_environment("env-1", repo="example/RecipeBox", extras=[specs])

        def extras() -> list[dict[str, object]]:
            (item,) = http.get("/environments", headers=BEARER).get_json()["items"]
            return item["repos"][1:]

        assert extras() == [{**specs, "ref": None}]

        edited = {"url": "git@github.com:example/Ledger.git", "dir": "/work/l"}
        response = http.post(
            "/fake/set-extras",
            json={"env_id": "env-1", "extras": [{**edited, "shared": False}]},
        )

        assert response.status_code == 204
        assert extras() == [{**edited, "shared": False, "ref": None}]
        assert http.get("/environments/env-1", headers=BEARER).get_json()["repos"][
            1:
        ] == [{**edited, "shared": False, "ref": None}]

    def test_an_environment_in_recovery_lists_its_own_repository_alone(
        self, fake: FakeController, http: Client
    ) -> None:
        fake.add_environment(
            "env-1",
            repo="example/RecipeBox",
            extras=[
                {
                    "url": "https://github.com/example/A",
                    "dir": "/work/A",
                    "shared": False,
                }
            ],
        )
        fake.set_mode("env-1", "recovery")

        (item,) = http.get("/environments", headers=BEARER).get_json()["items"]

        assert [repo["dir"] for repo in item["repos"]] == ["/work/RecipeBox"]

    def test_an_environment_is_served_in_the_status_given_until_none(
        self, fake: FakeController, http: Client
    ) -> None:
        fake.add_environment("env-1", status="running")
        response = http.get("/stream", headers=BEARER, buffered=False)
        frames = iter(response.response)
        assert next(frames) == b""
        next(frames)
        next(frames)

        http.post(
            "/fake/serve-status", json={"env_id": "env-1", "status": "hibernating"}
        )
        served = next(frames)
        listing = http.get("/environments", headers=BEARER).get_json()
        read = http.get("/environments/env-1", headers=BEARER).get_json()
        fake.serve_status("env-1", None)
        own = next(frames)
        fake.close()
        response.close()

        assert served.startswith(b"event: state\n")
        assert b'"status":"hibernating"' in served
        assert [item["status"] for item in listing["items"]] == ["hibernating"]
        assert read["status"] == "hibernating"
        assert b'"status":"running"' in own

    def test_a_session_is_served_in_the_state_and_mode_given(
        self, fake: FakeController, http: Client
    ) -> None:
        fake.add_environment("env-1", status="running")
        http.post("/environments/env-1/sessions/headless", headers=BEARER)

        http.post(
            "/fake/serve-session",
            json={
                "env_id": "env-1",
                "name": "claude-1",
                "state": "parked",
                "mode": "scheduled",
            },
        )

        [view] = http.get("/environments/env-1/sessions", headers=BEARER).get_json()[
            "sessions"
        ]
        assert (view["name"], view["state"], view["mode"]) == (
            "claude-1",
            "parked",
            "scheduled",
        )

    def test_a_verb_on_an_unknown_environment_is_not_found(self, http: Client) -> None:
        response = http.post("/fake/restart", json={"env_id": "env-9"})

        assert response.status_code == 404

    def test_a_verb_called_in_process_validates_its_arguments(
        self, fake: FakeController
    ) -> None:
        with pytest.raises(ValidationError):
            fake.add_environment("env-1", status="sleeping")  # type: ignore[arg-type]

    def test_a_raw_line_holds_no_newline(self, fake: FakeController) -> None:
        fake.add_environment("env-1", status="running")
        Client(fake).post("/environments/env-1/sessions/headless", headers=BEARER)

        with pytest.raises(FakeControllerProblem) as caught:
            fake.play("env-1", "claude-1", ["two\nlines"])

        assert caught.value.status == 422

    def test_finish_needs_a_turn_in_flight(self, fake: FakeController) -> None:
        fake.add_environment("env-1", status="running")
        Client(fake).post("/environments/env-1/sessions/headless", headers=BEARER)

        with pytest.raises(FakeControllerProblem) as caught:
            fake.finish("env-1", "claude-1")

        assert (caught.value.status, caught.value.problem_type) == (409, "conflict")

    def test_a_controller_route_needs_the_bearer(self, http: Client) -> None:
        response = http.get("/environments")

        assert response.status_code == 401
        assert response.get_json() == {
            "type": "unauthenticated",
            "title": "the bearer is not a client's credential",
            "status": 401,
        }

    def test_readyz_needs_no_bearer(self, http: Client) -> None:
        response = http.get("/readyz")

        assert response.status_code == 200
        assert response.get_json() == {"status": "ok", "checks": {}}

    def test_a_path_with_no_route_is_the_routers_answer(self, http: Client) -> None:
        response = http.get("/no/such/route", headers=BEARER)

        assert response.status_code == 404
        assert response.headers["Content-Type"] == "application/json"
        assert response.get_json() == {"detail": "Not Found"}

    def test_calls_are_recorded_with_their_query(
        self, fake: FakeController, http: Client
    ) -> None:
        fake.add_environment("env-1")
        http.get("/environments", headers=BEARER)
        http.get("/environments/env-1?wait=none", headers=BEARER)
        http.post("/fake/capped", json={"env_id": "env-1"})
        http.get("/readyz")

        assert fake.calls == ["GET /environments", "GET /environments/env-1?wait=none"]

    def test_get_environment_refuses_an_unknown_wait(
        self, fake: FakeController, http: Client
    ) -> None:
        fake.add_environment("env-1")

        response = http.get("/environments/env-1?wait=forever", headers=BEARER)

        assert response.status_code == 422

    def test_the_response_stream_serves_format_raw_alone(
        self, fake: FakeController, http: Client
    ) -> None:
        fake.add_environment("env-1", status="running")
        http.post("/environments/env-1/sessions/headless", headers=BEARER)

        response = http.get(
            "/environments/env-1/sessions/headless/claude-1/response", headers=BEARER
        )

        assert response.status_code == 422

    def test_create_refuses_a_field_the_controller_does_not_know(
        self, fake: FakeController, http: Client
    ) -> None:
        fake.add_environment("env-1", status="running")

        response = http.post(
            "/environments/env-1/sessions/headless",
            json={"prompt": "hi"},
            headers=BEARER,
        )

        assert response.status_code == 422
        assert fake.sessions("env-1") == []

    def test_a_session_keeps_its_creates_body_as_it_came(
        self, fake: FakeController, http: Client
    ) -> None:
        fake.add_environment("env-1", status="running")
        body = {
            "cwd": "/work/Example",
            "env": ["EXAMPLE_TOKEN=an-example", "OTHER=1"],
            "mcpConfig": ['{"mcpServers": {}}'],
        }

        http.post("/environments/env-1/sessions/headless", json=body, headers=BEARER)

        assert fake.session("env-1", "claude-1").create_body == body

    def test_a_sessions_env_is_handed_by_name_as_its_create_gave_it(
        self, fake: FakeController, http: Client
    ) -> None:
        """A value keeps every `=` after the name's; a create with no `env`
        hands none."""
        fake.add_environment("env-1", status="running")
        http.post(
            "/environments/env-1/sessions/headless",
            json={"env": ["PILOT_TOKEN=a=b", "PILOT_MCP_URL=http://mcp.test/x"]},
            headers=BEARER,
        )
        http.post("/environments/env-1/sessions/headless", json={}, headers=BEARER)

        given = http.post(
            "/fake/session-env", json={"env_id": "env-1", "name": "claude-1"}
        )
        none = http.post(
            "/fake/session-env", json={"env_id": "env-1", "name": "claude-2"}
        )
        unknown = http.post(
            "/fake/session-env", json={"env_id": "env-1", "name": "claude-3"}
        )

        assert (given.status_code, given.get_json()) == (
            200,
            {"PILOT_TOKEN": "a=b", "PILOT_MCP_URL": "http://mcp.test/x"},
        )
        assert (none.status_code, none.get_json()) == (200, {})
        assert unknown.status_code == 404
        assert unknown.get_json()["type"] == "not-found"

    def test_create_refuses_an_env_name_of_the_environments_own(
        self, fake: FakeController, http: Client
    ) -> None:
        # The worker's 400, which the controller answers as 422.
        fake.add_environment("env-1", status="running")

        response = http.post(
            "/environments/env-1/sessions/headless",
            json={"env": ["EXAMPLE=1", "KUBECODER_EXAMPLE=2"]},
            headers=BEARER,
        )

        assert response.status_code == 422
        assert response.get_json()["type"] == "validation-error"
        assert "KUBECODER_EXAMPLE=2" in response.get_json()["title"]
        assert fake.sessions("env-1") == []

    @pytest.mark.parametrize(
        "body",
        [
            {"sandbox": "yes"},
            {"sandboxReadOnlyCwd": 1},
            {"sandboxWritableDirs": "/work/Example"},
            {"sandboxWritableDirs": [1]},
        ],
    )
    def test_create_refuses_a_box_field_of_another_type(
        self, fake: FakeController, http: Client, body: dict[str, object]
    ) -> None:
        fake.add_environment("env-1", status="running")
        fake.put_file("env-1", "/work/Example/notes.md", b"Notes.")

        response = http.post(
            "/environments/env-1/sessions/headless", json=body, headers=BEARER
        )

        assert response.status_code == 422
        assert response.get_json()["type"] == "validation-error"
        assert fake.sessions("env-1") == []

    def test_the_sandbox_profile_given_back_lets_a_boxed_create_through(
        self, fake: FakeController, http: Client
    ) -> None:
        fake.add_environment("env-1", status="running")
        fake.put_file("env-1", "/work/Example/notes.md", b"Notes.")
        http.post("/fake/no-sandbox-profile", json={"env_id": "env-1"})
        http.post("/fake/no-sandbox-profile", json={"env_id": "env-1", "on": False})

        response = http.post(
            "/environments/env-1/sessions/headless",
            json={"sandbox": True},
            headers=BEARER,
        )

        assert response.status_code == 200
        assert fake.session("env-1", "claude-1").box == ("/work/Example",)

    def test_create_takes_a_name_that_holds_the_reserved_prefix_further_in(
        self, fake: FakeController, http: Client
    ) -> None:
        fake.add_environment("env-1", status="running")

        response = http.post(
            "/environments/env-1/sessions/headless",
            json={"env": ["MY_KUBECODER_EXAMPLE=1", "EXAMPLE=KUBECODER_2"]},
            headers=BEARER,
        )

        assert response.status_code == 200

    def test_send_needs_a_message(self, fake: FakeController, http: Client) -> None:
        fake.add_environment("env-1", status="running")
        http.post("/environments/env-1/sessions/headless", headers=BEARER)

        response = http.post(
            "/environments/env-1/sessions/headless/claude-1/messages",
            json={},
            headers=BEARER,
        )

        assert response.status_code == 422
        assert fake.session("env-1", "claude-1").status == "idle"

    def test_a_session_takes_the_lowest_free_name(
        self, fake: FakeController, http: Client
    ) -> None:
        """As KubeCoder's do: a name an end frees is the next create's."""
        fake.add_environment("env-1", status="running")

        def create() -> str:
            response = http.post(
                "/environments/env-1/sessions/headless", headers=BEARER
            )
            name: str = response.get_json()["name"]
            return name

        assert [create(), create(), create()] == ["claude-1", "claude-2", "claude-3"]
        http.delete("/environments/env-1/sessions/claude-2", headers=BEARER)
        assert create() == "claude-2"
        assert create() == "claude-4"

    @pytest.mark.parametrize("how", ["restart", "recreate_pod"])
    def test_an_environments_restart_frees_every_name(
        self, fake: FakeController, http: Client, how: str
    ) -> None:
        fake.add_environment("env-1", status="running")
        fake.add_environment("env-2", status="running")
        http.post("/environments/env-1/sessions/headless", headers=BEARER)
        http.post("/environments/env-1/sessions/headless", headers=BEARER)
        http.post("/environments/env-2/sessions/headless", headers=BEARER)

        getattr(fake, how)("env-1")
        fake.set_status("env-1", "running")
        response = http.post("/environments/env-1/sessions/headless", headers=BEARER)

        assert response.get_json()["name"] == "claude-1"
        assert [s.name for s in fake.sessions("env-2")] == ["claude-1"]

    def test_a_session_holds_the_conversation_its_create_resumed(
        self, fake: FakeController, http: Client
    ) -> None:
        fake.add_environment("env-1", status="running")
        http.post(
            "/environments/env-1/sessions/headless",
            json={"resume": "conversation-1"},
            headers=BEARER,
        )

        fake.play("env-1", "claude-1", [json.dumps({"session_id": "conversation-2"})])

        assert fake.session("env-1", "claude-1").session_id == "conversation-1"

    def test_a_fresh_session_holds_the_first_conversation_its_lines_name(
        self, fake: FakeController, http: Client
    ) -> None:
        fake.add_environment("env-1", status="running")
        http.post("/environments/env-1/sessions/headless", headers=BEARER)
        http.post(
            "/environments/env-1/sessions/headless/claude-1/messages",
            json={"message": "Check the badge."},
            headers=BEARER,
        )
        assert fake.session("env-1", "claude-1").session_id == ""

        fake.play(
            "env-1",
            "claude-1",
            [
                "not json",
                json.dumps({"type": "system"}),
                json.dumps({"session_id": "conversation-1"}),
                json.dumps({"session_id": "conversation-2"}),
            ],
        )

        assert fake.session("env-1", "claude-1").session_id == "conversation-1"

    def test_a_sessions_title_is_its_name_until_it_is_sent_a_prompt(
        self, fake: FakeController, http: Client
    ) -> None:
        """The worker's fallback where nothing resolves."""
        fake.add_environment("env-1", status="running")
        http.post("/environments/env-1/sessions/headless", headers=BEARER)

        snapshot = http.get(
            "/environments/env-1/sessions/claude-1", headers=BEARER
        ).get_json()

        assert snapshot["title"] == "claude-1"

    def test_a_sessions_title_is_its_last_prompt_whole(
        self, fake: FakeController, http: Client
    ) -> None:
        fake.add_environment("env-1", status="running")
        http.post("/environments/env-1/sessions/headless", headers=BEARER)
        for message in ("Check the badge.", "And then\nthe header."):
            http.post(
                "/environments/env-1/sessions/headless/claude-1/messages",
                json={"message": message},
                headers=BEARER,
            )
            fake.finish("env-1", "claude-1")

        snapshot = http.get(
            "/environments/env-1/sessions/claude-1", headers=BEARER
        ).get_json()
        [view] = http.get("/environments/env-1/sessions", headers=BEARER).get_json()[
            "sessions"
        ]

        assert snapshot["title"] == view["title"] == "And then\nthe header."

    @pytest.mark.parametrize(
        ("message", "title"),
        [
            ("/chat\n\nThe brief\n\nThe words.", "/chat The brief  The words."),
            (
                "/chat\n\n" + "a" * 190 + "\n\nbcdef",
                "/chat " + "a" * 190 + "  bc…",
            ),
            ("/chat", "/chat"),
        ],
        ids=["joined", "cut", "alone"],
    )
    def test_a_slash_commands_title_is_the_command_a_space_and_the_rest_titled(
        self, fake: FakeController, http: Client, message: str, title: str
    ) -> None:
        """As Claude Code records a slash command's last prompt: its lines
        joined and cut at 200 UTF-16 units with "…"."""
        fake.add_environment("env-1", status="running")
        http.post("/environments/env-1/sessions/headless", headers=BEARER)
        http.post(
            "/environments/env-1/sessions/headless/claude-1/messages",
            json={"message": message},
            headers=BEARER,
        )
        fake.finish("env-1", "claude-1")

        snapshot = http.get(
            "/environments/env-1/sessions/claude-1", headers=BEARER
        ).get_json()

        assert snapshot["title"] == title

    def test_a_title_set_comes_before_the_prompts_until_it_is_cleared(
        self, fake: FakeController, http: Client
    ) -> None:
        fake.add_environment("env-1", status="running")
        http.post("/environments/env-1/sessions/headless", headers=BEARER)
        http.post(
            "/environments/env-1/sessions/headless/claude-1/messages",
            json={"message": "Check the badge."},
            headers=BEARER,
        )

        fake.title_session("env-1", "claude-1", "Badge renders twice")
        titled = fake.session("env-1", "claude-1").snapshot()["title"]
        fake.title_session("env-1", "claude-1", None)

        assert titled == "Badge renders twice"
        assert fake.session("env-1", "claude-1").title == "Check the badge."

    def test_a_stopped_environment_holds_no_session(self, fake: FakeController) -> None:
        fake.add_environment("env-1", status="running")
        Client(fake).post("/environments/env-1/sessions/headless", headers=BEARER)

        fake.set_status("env-1", "stopped")

        assert fake.sessions("env-1") == []

    def test_a_held_start_stays_starting(
        self, fake: FakeController, http: Client
    ) -> None:
        fake.add_environment("env-1")
        fake.settle_starts("env-1", None)

        response = http.post("/environments/env-1/start", headers=BEARER)

        assert response.status_code == 202
        assert fake.environment("env-1").status == "starting"

    def test_a_start_can_settle_in_error(
        self, fake: FakeController, http: Client
    ) -> None:
        fake.add_environment("env-1")
        fake.settle_starts("env-1", "error")

        http.post("/environments/env-1/start", headers=BEARER)

        assert fake.environment("env-1").status == "error"

    def test_each_new_pod_reports_a_later_start(
        self, fake: FakeController, http: Client
    ) -> None:
        def started_at() -> str | None:
            pod = http.get("/environments/env-1", headers=BEARER).get_json()["pod"]
            return None if pod is None else pod["startedAt"]

        fake.add_environment("env-1")
        assert started_at() is None

        http.post("/environments/env-1/start", headers=BEARER)
        brought_up = started_at()
        fake.restart("env-1")
        fake.set_status("env-1", "running")
        assert started_at() == brought_up

        fake.set_status("env-1", "stopped")
        assert started_at() is None
        fake.set_status("env-1", "running")
        started_again = started_at()
        fake.recreate_pod("env-1")
        fake.set_status("env-1", "running")
        recreated = started_at()

        assert brought_up is not None and started_again is not None
        assert recreated is not None
        assert brought_up < started_again < recreated
        assert recreated.endswith("Z")

    def test_a_recreated_pod_holds_no_session(self, fake: FakeController) -> None:
        fake.add_environment("env-1", status="running")
        Client(fake).post("/environments/env-1/sessions/headless", headers=BEARER)

        fake.recreate_pod("env-1")

        assert fake.sessions("env-1") == []
        assert fake.environment("env-1").status == "starting"

    def test_an_outage_answers_every_call_as_an_ingress_and_still_takes_verbs(
        self, fake: FakeController, http: Client
    ) -> None:
        fake.outage(answer="ingress")

        listing = http.get("/environments", headers=BEARER)
        ready = http.get("/readyz")
        added = http.post("/fake/add-environment", json={"env_id": "env-1"})

        for response in (listing, ready):
            assert response.status_code == 502
            assert response.headers["Content-Type"].startswith("text/html")
            assert "502 Bad Gateway" in response.get_data(as_text=True)
        assert added.status_code == 204
        assert fake.calls == []

    def test_an_outage_with_no_answer_shuts_the_calls_connection(
        self, fake: FakeController, http: Client
    ) -> None:
        class _Connection:
            shut: int | None = None

            def shutdown(self, how: int) -> None:
                self.shut = how

        connection = _Connection()
        fake.outage()

        http.get(
            "/environments",
            headers=BEARER,
            environ_overrides={"werkzeug.socket": connection},
        )

        assert connection.shut == socket.SHUT_RDWR
        assert fake.calls == []

    def test_an_outage_ends_every_open_stream(
        self, fake: FakeController, http: Client
    ) -> None:
        fake.add_environment("env-1")
        response = http.get("/stream", headers=BEARER, buffered=False)
        frames = iter(response.response)
        assert next(frames) == b""
        next(frames)
        next(frames)

        fake.outage(answer="ingress")

        assert list(frames) == []
        response.close()

    def test_answering_again_ends_the_outage(
        self, fake: FakeController, http: Client
    ) -> None:
        fake.outage(answer="ingress")

        fake.outage(on=False)

        assert http.get("/environments", headers=BEARER).status_code == 200

    def test_reset_forgets_everything(self, fake: FakeController, http: Client) -> None:
        fake.add_environment("env-1")
        http.get("/environments", headers=BEARER)
        fake.outage(answer="ingress")
        fake.capped()
        fake.no_limit()
        fake.not_whitelisted("example")
        fake.settle_creates(None)
        fake.exempt_repository("example/Example")
        fake.timer_run("timer-1", "env-1")
        fake.usage(seven_day=0.5)
        fake.repositories(["example/Example"])
        fake.recent_repositories(["example/Example"])
        fake.github_unreachable()

        fake.reset()

        assert fake.calls == []
        assert http.get("/usage", headers=BEARER).get_json() == NO_READING_YET
        recent = http.get("/repos/recent", headers=BEARER)
        assert recent.get_json() == {"items": []}
        search = http.get("/repos?q=example", headers=BEARER)
        assert (search.status_code, search.get_json()) == (200, {"items": []})
        listing = http.get("/environments", headers=BEARER).get_json()
        assert listing == {"items": [], "unprojectable": []}
        assert http.get("/timers", headers=BEARER).get_json() == {"items": []}
        created = _create(http, {"repo": "example/Example"})
        assert created.status_code == 202
        environment = fake.environment(created.get_json()["envId"])
        assert (environment.status, environment.exempt) == ("running", False)

    def test_the_fleet_stream_carries_the_frames_published_on_demand(
        self, fake: FakeController, http: Client
    ) -> None:
        fake.add_environment("env-1")
        response = http.get("/stream", headers=BEARER, buffered=False)
        frames = iter(response.response)
        assert next(frames) == b""
        assert next(frames).startswith(b"event: usage\n")
        seed = next(frames)

        fake.publish_state("env-1")
        fake.set_exempt("env-1", True)
        fake.publish_sessions("env-1")
        published = [next(frames), next(frames), next(frames)]
        fake.close()
        response.close()

        assert seed == b'event: sessions\ndata: {"envId":"env-1","sessions":[]}\n\n'
        state, exempt, sessions = (frame.decode() for frame in published)
        assert state.startswith("event: state\ndata: ")
        environment = json.loads(exempt.removeprefix("event: state\ndata: "))
        assert environment["capabilities"] == {"capacityExempt": {"enabled": True}}
        assert sessions == seed.decode()

    # -- The subscription's usage ---------------------------------------------

    def test_the_usage_route_answers_no_reading_yet_at_the_start(
        self, http: Client
    ) -> None:
        response = http.get("/usage", headers=BEARER)

        assert response.status_code == 200
        assert response.get_json() == NO_READING_YET

    def test_the_usage_route_needs_the_bearer(self, http: Client) -> None:
        assert http.get("/usage").status_code == 401

    def test_a_reading_with_figures_is_served_as_the_controller_writes_it(
        self, fake: FakeController, http: Client
    ) -> None:
        fake.usage(
            five_hour=0.08,
            seven_day=0.77,
            five_hour_resets_at=datetime(2026, 10, 26, 21, tzinfo=UTC),
            seven_day_resets_at=datetime(2026, 10, 29, 10, tzinfo=UTC),
            taken_at=datetime(2026, 10, 26, 19, 51, 20, 500, tzinfo=UTC),
        )

        assert http.get("/usage", headers=BEARER).data == (
            b'{"takenAt":"2026-10-26T19:51:20Z","stale":false,"staleReason":null,'
            b'"windows":[{"window":"five_hour","share":0.08,'
            b'"resetsAt":"2026-10-26T21:00:00Z"},{"window":"seven_day",'
            b'"share":0.77,"resetsAt":"2026-10-29T10:00:00Z"}]}'
        )

    def test_a_window_given_no_share_is_left_out(
        self, fake: FakeController, http: Client
    ) -> None:
        fake.usage(five_hour=0.3, seven_day=0.5)

        fake.usage(seven_day=0.6)

        windows = http.get("/usage", headers=BEARER).get_json()["windows"]
        assert [(w["window"], w["share"]) for w in windows] == [("seven_day", 0.6)]

    def test_a_windows_reset_is_its_length_past_the_answer_until_it_moves(
        self, fake: FakeController, http: Client
    ) -> None:
        taken = datetime(2026, 10, 26, 19, 51, 20, tzinfo=UTC)
        fake.usage(five_hour=0.1, seven_day=0.5, taken_at=taken)
        first = _resets(http)

        fake.usage(five_hour=0.2, seven_day=0.6, taken_at=taken + timedelta(hours=1))
        kept = _resets(http)
        fake.usage(
            five_hour=0.0,
            seven_day=0.6,
            five_hour_resets_at=datetime(2026, 10, 27, 2, tzinfo=UTC),
        )

        assert first == {
            "five_hour": "2026-10-27T00:51:20Z",
            "seven_day": "2026-11-02T19:51:20Z",
        }
        assert kept == first
        assert _resets(http) == {**first, "five_hour": "2026-10-27T02:00:00Z"}

    def test_a_windows_reset_outlives_a_controller_restart(
        self, fake: FakeController, http: Client
    ) -> None:
        taken = datetime(2026, 10, 26, 19, tzinfo=UTC)
        fake.usage(five_hour=0.1, seven_day=0.5, taken_at=taken)
        served = _resets(http)

        fake.controller_restarted()
        fake.usage(five_hour=0.2, seven_day=0.6, taken_at=taken + timedelta(hours=1))

        assert _resets(http) == served

    def test_a_window_left_out_resets_anew_when_it_is_back(
        self, fake: FakeController, http: Client
    ) -> None:
        taken = datetime(2026, 10, 26, 19, tzinfo=UTC)
        fake.usage(five_hour=0.3, seven_day=0.5, taken_at=taken)
        fake.usage(seven_day=0.5, taken_at=taken + timedelta(hours=6))

        fake.usage(five_hour=0.1, seven_day=0.5, taken_at=taken + timedelta(hours=7))

        assert _resets(http) == {
            "five_hour": "2026-10-27T07:00:00Z",
            "seven_day": "2026-11-02T19:00:00Z",
        }

    def test_a_stale_reading_keeps_the_last_answers_figures(
        self, fake: FakeController, http: Client
    ) -> None:
        fake.usage(seven_day=0.5, taken_at=datetime(2026, 10, 26, 19, tzinfo=UTC))
        answered = http.get("/usage", headers=BEARER).get_json()

        fake.usage_stale("token-rejected")

        assert http.get("/usage", headers=BEARER).get_json() == {
            **answered,
            "stale": True,
            "staleReason": "token-rejected",
        }

    def test_a_poll_failing_before_the_first_answer_has_no_figures(
        self, fake: FakeController, http: Client
    ) -> None:
        fake.usage_stale("no-credential")

        assert http.get("/usage", headers=BEARER).get_json() == {
            **NO_READING_YET,
            "staleReason": "no-credential",
        }

    def test_usage_stale_takes_no_reason_but_a_failed_polls(
        self, fake: FakeController
    ) -> None:
        with pytest.raises(ValidationError):
            fake.usage_stale("no-reading-yet")

    def test_usage_stale_takes_a_reason_pilot_does_not_know(
        self, fake: FakeController, http: Client
    ) -> None:
        fake.usage_stale("quota-endpoint-moved")

        assert http.get("/usage", headers=BEARER).get_json() == {
            **NO_READING_YET,
            "staleReason": "quota-endpoint-moved",
        }

    def test_other_windows_are_served_after_the_known_ones(
        self, fake: FakeController, http: Client
    ) -> None:
        taken = datetime(2026, 10, 26, 19, tzinfo=UTC)

        fake.usage(seven_day=0.5, other_windows={"seven_day_opus": 0.2}, taken_at=taken)

        windows = http.get("/usage", headers=BEARER).get_json()["windows"]
        assert windows == [
            {"window": "seven_day", "share": 0.5, "resetsAt": "2026-11-02T19:00:00Z"},
            {
                "window": "seven_day_opus",
                "share": 0.2,
                "resetsAt": "2026-11-02T19:00:00Z",
            },
        ]

    def test_a_verb_takes_a_reset_in_utc_alone(self, http: Client) -> None:
        naive = http.post(
            "/fake/usage",
            json={"seven_day": 0.5, "seven_day_resets_at": "2026-10-29T10:00:00"},
        )
        aware = http.post(
            "/fake/usage",
            json={"seven_day": 0.5, "seven_day_resets_at": "2026-10-29T11:00:00+01:00"},
        )

        assert naive.status_code == 422
        assert aware.status_code == 204
        assert _resets(http) == {"seven_day": "2026-10-29T10:00:00Z"}

    def test_the_usage_seed_is_the_fleet_streams_first_frame(
        self, fake: FakeController, http: Client
    ) -> None:
        fake.add_environment("env-1")
        fake.usage(seven_day=0.5, taken_at=datetime(2026, 10, 26, 19, tzinfo=UTC))
        reading = http.get("/usage", headers=BEARER).data
        response = http.get("/stream", headers=BEARER, buffered=False)
        frames = iter(response.response)

        seeded = [next(frames), next(frames), next(frames)]
        fake.close()
        response.close()

        assert seeded[0] == b""
        assert seeded[1] == b"event: usage\ndata: " + reading + b"\n\n"
        assert seeded[2].startswith(b"event: sessions\n")

    def test_a_change_but_taken_ats_is_pushed(
        self, fake: FakeController, http: Client
    ) -> None:
        taken = datetime(2026, 10, 26, 19, tzinfo=UTC)
        response = http.get("/stream", headers=BEARER, buffered=False)
        frames = iter(response.response)
        assert next(frames) == b""
        next(frames)

        fake.usage(seven_day=0.5, taken_at=taken)
        fresh = next(frames)
        fake.usage(seven_day=0.5, taken_at=taken + timedelta(minutes=10))
        unchanged = next(frames)
        fake.usage_stale()
        stale = next(frames)
        fake.usage(seven_day=0.5, taken_at=taken + timedelta(minutes=20))
        fresh_again = next(frames)
        fake.close()
        response.close()

        assert _usage(fresh)["windows"][0]["share"] == 0.5
        assert unchanged == b": keepalive\n\n"
        assert (_usage(stale)["stale"], _usage(stale)["takenAt"]) == (
            True,
            "2026-10-26T19:10:00Z",
        )
        assert _usage(fresh_again)["takenAt"] == "2026-10-26T19:20:00Z"

    def test_the_usage_frame_is_latest_wins_and_goes_first(
        self, fake: FakeController, http: Client
    ) -> None:
        fake.add_environment("env-1")
        response = http.get("/stream", headers=BEARER, buffered=False)
        frames = iter(response.response)
        assert next(frames) == b""
        next(frames)
        next(frames)

        fake.publish_state("env-1")
        fake.usage(seven_day=0.5)
        fake.usage(seven_day=0.6)
        drained = [next(frames), next(frames), next(frames)]
        fake.close()
        response.close()

        assert _usage(drained[0])["windows"][0]["share"] == 0.6
        assert drained[1].startswith(b"event: state\n")
        assert drained[2] == b": keepalive\n\n"

    def test_a_controller_restart_ends_every_stream_and_seeds_no_reading_yet(
        self, fake: FakeController, http: Client
    ) -> None:
        fake.usage(seven_day=0.5)
        response = http.get("/stream", headers=BEARER, buffered=False)
        frames = iter(response.response)
        assert next(frames) == b""
        next(frames)

        fake.controller_restarted()

        assert list(frames) == []
        response.close()
        assert http.get("/usage", headers=BEARER).get_json() == NO_READING_YET
        again = http.get("/stream", headers=BEARER, buffered=False)
        reconnected = iter(again.response)
        assert next(reconnected) == b""
        assert _usage(next(reconnected)) == NO_READING_YET
        fake.close()
        again.close()

    # -- Pilot's own environments: the create, reset, rename and delete --------

    def test_every_environment_carries_its_manager(
        self, fake: FakeController, http: Client
    ) -> None:
        fake.add_environment("env-1")
        fake.add_environment("env-2", managed_by="telegram")
        managed = _create(http, {"repo": "example/Example", "managed": True})
        unmanaged = _create(http, {"repo": "example/Example"})

        listing = http.get("/environments", headers=BEARER).get_json()

        managers = {item["envId"]: item["managedBy"] for item in listing["items"]}
        assert managers == {
            "env-1": None,
            "env-2": "telegram",
            managed.get_json()["envId"]: CLIENT_NAME,
            unmanaged.get_json()["envId"]: None,
        }

    def test_the_list_filters_by_manager_repo_and_status(
        self, fake: FakeController, http: Client
    ) -> None:
        fake.add_environment("env-1")
        fake.add_environment("env-2", repo="example/Other", status="running")
        fake.add_environment("env-3", repo="example/Other")
        fake.unprojectable("env-3")
        managed = _create(http, {"repo": "example/Other", "managed": True})
        env_id = managed.get_json()["envId"]

        def listed(query: str) -> tuple[list[str], list[str]]:
            listing = http.get(f"/environments?{query}", headers=BEARER).get_json()
            return [item["envId"] for item in listing["items"]], listing[
                "unprojectable"
            ]

        assert listed("managedBy=pilot") == ([env_id], ["env-3"])
        assert listed("managedBy=%20Pilot%20") == ([env_id], ["env-3"])
        assert listed("managedBy=other") == ([], ["env-3"])
        assert listed("repo=example/Other") == (["env-2", env_id], ["env-3"])
        assert listed("repo=example/other") == ([], ["env-3"])
        assert listed("status=stopped") == (["env-1"], ["env-3"])
        assert listed("repo=example/Other&status=running&managedBy=pilot") == (
            [env_id],
            ["env-3"],
        )

    def test_the_list_refuses_an_unknown_status(self, http: Client) -> None:
        response = http.get("/environments?status=sleeping", headers=BEARER)

        assert response.status_code == 422

    def test_create_answers_provisioning_with_its_location(
        self, fake: FakeController, http: Client
    ) -> None:
        response = _create(http, {"repo": "example/Example", "name": " Example "})

        body = response.get_json()
        assert response.status_code == 202
        assert response.headers["Location"] == f"/environments/{body['envId']}"
        assert (body["status"], body["name"], body["pod"]) == (
            "provisioning",
            "Example",
            None,
        )
        environment = fake.environment(body["envId"])
        assert (environment.status, environment.resets) == ("running", 0)
        assert environment.pod_started_at is not None

    def test_settle_creates_holds_a_create_and_its_starts(
        self, fake: FakeController, http: Client
    ) -> None:
        fake.settle_creates(None)
        held = _create(http, {"repo": "example/Example"}).get_json()["envId"]
        fake.settle_creates("error")
        failed = _create(http, {"repo": "example/Example"}).get_json()["envId"]
        fake.set_status(held, "stopped")
        http.post(f"/environments/{held}/start", headers=BEARER)

        assert fake.environment(held).status == "starting"
        assert fake.environment(failed).status == "error"

    @pytest.mark.parametrize(
        "body",
        [
            ["example/Example"],
            {},
            {"repo": 1},
            {"repo": "example/Example", "managed": "yes"},
            {"repo": "example/Example", "name": 5},
            {"repo": "example/Example", "profile": "claude-dev"},
        ],
    )
    def test_create_refuses_a_body_of_another_shape(
        self, fake: FakeController, http: Client, body: object
    ) -> None:
        response = _create(http, body)

        assert response.status_code == 422
        assert response.get_json()["type"] == "validation-error"
        assert http.get("/environments", headers=BEARER).get_json()["items"] == []

    def test_create_refuses_in_the_controllers_order(
        self, fake: FakeController, http: Client
    ) -> None:
        fake.add_environment("env-1", name="Taken")
        fake.not_whitelisted("elsewhere")
        fake.capped()

        def refused(body: dict[str, object]) -> tuple[int, str]:
            answer = _create(http, body).get_json()
            return answer["status"], answer["type"]

        assert refused({"repo": "Elsewhere", "name": "taken"}) == (
            422,
            "validation-error",
        )
        assert refused({"repo": "elsewhere/Example", "name": "x" * 65}) == (
            422,
            "validation-error",
        )
        assert refused({"repo": "Elsewhere/Example", "name": "taken"}) == (
            403,
            "namespace-not-whitelisted",
        )
        assert refused({"repo": "example/Example", "name": "TAKEN"}) == (
            409,
            "name-conflict",
        )
        assert refused({"repo": "example/Example"}) == (409, "admission-blocked")
        assert [item["envId"] for item in _listing(http)] == ["env-1"]

    def test_lifting_a_refusal_lets_the_create_through(
        self, fake: FakeController, http: Client
    ) -> None:
        fake.not_whitelisted("example")
        fake.capped()

        fake.not_whitelisted("example", on=False)
        fake.capped(on=False)

        assert _create(http, {"repo": "example/Example"}).status_code == 202

    def test_a_node_at_its_cap_refuses_every_non_exempt_start(
        self, fake: FakeController, http: Client
    ) -> None:
        fake.add_environment("env-1")
        fake.add_environment("env-2", exempt=True)
        fake.capped()

        blocked = http.post("/environments/env-1/start", headers=BEARER)
        started = http.post("/environments/env-2/start", headers=BEARER)

        assert (blocked.status_code, blocked.get_json()["type"]) == (
            409,
            "admission-blocked",
        )
        assert started.status_code == 202

    def test_the_caps_count_is_the_slots_held_and_a_stop_frees_one(
        self, fake: FakeController, http: Client
    ) -> None:
        fake.add_environment("env-1", status="running")
        fake.add_environment("env-2")
        fake.add_environment("env-3", status="running", exempt=True)
        fake.capped()

        refused = http.post("/environments/env-2/start", headers=BEARER)
        http.post("/environments/env-1/stop", headers=BEARER)
        started = http.post("/environments/env-2/start", headers=BEARER)
        taken = http.post("/environments/env-1/start", headers=BEARER)

        assert (refused.status_code, refused.get_json()["type"]) == (
            409,
            "admission-blocked",
        )
        assert started.status_code == 202
        assert (taken.status_code, taken.get_json()["type"]) == (
            409,
            "admission-blocked",
        )
        assert fake.environment("env-1").status == "stopped"

    def test_a_stopping_environment_holds_its_slot_until_its_pod_is_gone(
        self, fake: FakeController, http: Client
    ) -> None:
        fake.add_environment("env-1", status="running")
        fake.add_environment("env-2")
        fake.capped()
        fake.set_status("env-1", "stopping")

        refused = http.post("/environments/env-2/start", headers=BEARER)
        fake.set_status("env-1", "stopped")
        started = http.post("/environments/env-2/start", headers=BEARER)

        assert refused.status_code == 409
        assert started.status_code == 202

    def test_a_start_leaves_its_own_slot_out_of_the_count(
        self, fake: FakeController, http: Client
    ) -> None:
        fake.add_environment("env-1", status="error")
        fake.capped()

        assert http.post("/environments/env-1/start", headers=BEARER).status_code == 202

    def test_a_held_create_holds_its_slot(
        self, fake: FakeController, http: Client
    ) -> None:
        fake.settle_creates(None)
        _create(http, {"repo": "example/Example"})
        fake.capped()

        refused = _create(http, {"repo": "example/Example"})

        assert refused.get_json()["type"] == "admission-blocked"

    def test_a_create_is_counted_before_its_repositorys_exemption_is_read(
        self, fake: FakeController, http: Client
    ) -> None:
        fake.exempt_repository("example/Store")
        fake.add_environment("env-1", status="running")
        fake.capped()

        refused = _create(http, {"repo": "example/Store"})
        http.post("/environments/env-1/stop", headers=BEARER)
        created = _create(http, {"repo": "example/Store"})
        other = _create(http, {"repo": "example/Example"})
        over = _create(http, {"repo": "example/Example"})

        assert refused.get_json()["type"] == "admission-blocked"
        assert created.status_code == 202
        assert created.get_json()["capabilities"]["capacityExempt"]["enabled"] is False
        assert fake.environment(created.get_json()["envId"]).exempt is True
        assert other.status_code == 202
        assert over.get_json()["type"] == "admission-blocked"

    def test_lifting_the_cap_lets_every_bring_up_through(
        self, fake: FakeController, http: Client
    ) -> None:
        fake.add_environment("env-1")
        fake.capped()

        fake.capped(on=False)

        assert http.post("/environments/env-1/start", headers=BEARER).status_code == 202
        assert _create(http, {"repo": "example/Example"}).status_code == 202

    def test_one_environments_refusal_stands_whatever_the_count(
        self, fake: FakeController, http: Client
    ) -> None:
        fake.add_environment("env-1")
        fake.capped("env-1")

        refused = http.post("/environments/env-1/start", headers=BEARER)

        assert refused.get_json()["type"] == "admission-blocked"
        assert _create(http, {"repo": "example/Example"}).status_code == 202

    def test_a_count_of_none_refuses_whatever_a_stop_frees(
        self, fake: FakeController, http: Client
    ) -> None:
        fake.add_environment("env-1", status="running")
        fake.add_environment("env-2")
        fake.add_environment("env-3", exempt=True)
        fake.capped(max_environments=0)

        http.post("/environments/env-1/stop", headers=BEARER)
        refused = http.post("/environments/env-2/start", headers=BEARER)
        exempt = http.post("/environments/env-3/start", headers=BEARER)

        assert refused.get_json()["type"] == "admission-blocked"
        assert _create(http, {"repo": "example/Example"}).status_code == 409
        assert exempt.status_code == 202

    def test_a_node_with_no_limit_refuses_every_bring_up_in_its_own_words(
        self, fake: FakeController, http: Client
    ) -> None:
        fake.add_environment("env-1")
        fake.add_environment("env-2", exempt=True)
        fake.add_environment("env-3", status="running")
        fake.no_limit()

        refusals = [
            http.post("/environments/env-1/start", headers=BEARER),
            http.post("/environments/env-2/start", headers=BEARER),
            http.post("/environments/env-1/reset", headers=BEARER),
            http.post("/environments/env-3/restart", headers=BEARER),
            _create(http, {"repo": "example/Example"}),
        ]

        for refused in refusals:
            answer = refused.get_json()
            assert (refused.status_code, answer["type"]) == (409, "admission-blocked")
            assert answer["title"] == (
                "node example-node has no environment limit configured"
            )
            assert answer["detail"].startswith(
                "The controller config's nodes map carries no maxEnvironments entry "
                "for example-node"
            )
        assert fake.environment("env-3").status == "running"

        fake.no_limit(on=False)

        assert http.post("/environments/env-1/start", headers=BEARER).status_code == 202

    def test_a_count_given_is_the_caps(
        self, fake: FakeController, http: Client
    ) -> None:
        fake.add_environment("env-1", status="running")
        fake.capped(max_environments=2)

        created = _create(http, {"repo": "example/Example"})
        over = _create(http, {"repo": "example/Example"})

        assert created.status_code == 202
        assert over.get_json()["type"] == "admission-blocked"

    def test_a_reset_ends_in_a_running_pod_through_starting(
        self, fake: FakeController, http: Client
    ) -> None:
        fake.add_environment("env-1")
        stream = http.get("/stream", headers=BEARER, buffered=False)
        frames = iter(stream.response)
        assert next(frames) == b""
        assert next(frames).startswith(b"event: usage\n")
        next(frames)

        response = http.post("/environments/env-1/reset", headers=BEARER)
        published = [next(frames), next(frames)]
        fake.close()
        stream.close()

        assert response.status_code == 202
        assert response.get_json()["status"] == "starting"
        assert [_state(frame)["status"] for frame in published] == [
            "starting",
            "running",
        ]
        assert fake.environment("env-1").resets == 1

    def test_a_held_reset_stays_starting(
        self, fake: FakeController, http: Client
    ) -> None:
        fake.add_environment("env-1")
        fake.settle_starts("env-1", None)

        http.post("/environments/env-1/reset", headers=BEARER)

        assert fake.environment("env-1").status == "starting"
        assert fake.environment("env-1").resets == 1

    def test_reset_refuses_in_the_controllers_order(
        self, fake: FakeController, http: Client
    ) -> None:
        fake.add_environment("env-1", status="running")
        fake.capped()

        response = http.post("/environments/env-1/reset", headers=BEARER)

        assert (response.status_code, response.get_json()["type"]) == (
            409,
            "conflict",
        )
        assert fake.environment("env-1").resets == 0

    @pytest.mark.parametrize("body", [{}, {"name": None}, {"name": 5}, ["x"]])
    def test_rename_refuses_a_body_of_another_shape(
        self, fake: FakeController, http: Client, body: object
    ) -> None:
        fake.add_environment("env-1", name="Example")

        response = http.post("/environments/env-1/rename", json=body, headers=BEARER)

        assert response.status_code == 422
        assert fake.environment("env-1").name == "Example"

    def test_rename_refuses_in_the_controllers_order(
        self, fake: FakeController, http: Client
    ) -> None:
        fake.add_environment("env-1", name="Example", status="deleting")
        fake.add_environment("env-2", name="Taken")

        response = http.post(
            "/environments/env-1/rename", json={"name": "taken"}, headers=BEARER
        )

        assert (response.status_code, response.get_json()["type"]) == (
            409,
            "conflict",
        )
        assert fake.environment("env-1").name == "Example"

    def test_a_rename_is_announced(self, fake: FakeController, http: Client) -> None:
        fake.add_environment("env-1", name="Example")
        stream = http.get("/stream", headers=BEARER, buffered=False)
        frames = iter(stream.response)
        assert next(frames) == b""
        assert next(frames).startswith(b"event: usage\n")
        next(frames)

        http.post("/environments/env-1/rename", json={"name": ""}, headers=BEARER)
        published = next(frames)
        fake.close()
        stream.close()

        assert _state(published)["name"] is None

    def test_a_delete_answers_deleting_then_the_environment_is_gone(
        self, fake: FakeController, http: Client
    ) -> None:
        fake.add_environment("env-1", status="running")
        http.post("/environments/env-1/sessions/headless", headers=BEARER)
        stream = http.get("/stream", headers=BEARER, buffered=False)
        frames = iter(stream.response)
        assert next(frames) == b""
        assert next(frames).startswith(b"event: usage\n")
        next(frames)

        response = http.delete("/environments/env-1", headers=BEARER)
        sessions, deleting, gone = next(frames), next(frames), next(frames)
        again = http.delete("/environments/env-1", headers=BEARER)
        listing = _listing(http)
        fake.close()
        stream.close()

        assert response.status_code == 202
        assert response.get_json()["status"] == "deleting"
        assert sessions == b'event: sessions\ndata: {"envId":"env-1","sessions":[]}\n\n'
        assert _state(deleting)["status"] == "deleting"
        assert gone == b'event: gone\ndata: {"envId":"env-1"}\n\n'
        assert (again.status_code, again.get_json()["type"]) == (404, "not-found")
        assert listing == []

    # -- An environment's files ------------------------------------------------

    def test_a_file_is_put_and_read_back_over_http(
        self, fake: FakeController, http: Client
    ) -> None:
        fake.add_environment("env-1")

        put = http.post(
            "/fake/put-file",
            json={"env_id": "env-1", "path": "/work/a/b.md", "content": "ä\n"},
        )
        text = http.post(
            "/fake/file-text", json={"env_id": "env-1", "path": "/work/a/b.md"}
        )
        none = http.post("/fake/file-text", json={"env_id": "env-1", "path": "/work/c"})

        assert put.status_code == 204
        assert fake.environment("env-1").files == {"/work/a/b.md": "ä\n".encode()}
        assert text.get_json() == "ä\n"
        assert none.get_json() is None

    def test_file_text_of_bytes_that_are_not_utf8_is_refused(
        self, fake: FakeController
    ) -> None:
        fake.add_environment("env-1")
        fake.put_file("env-1", "/work/logo.png", b"\x89PNG\xff")

        with pytest.raises(FakeControllerProblem) as caught:
            fake.file_text("env-1", "/work/logo.png")

        assert caught.value.status == 422

    def test_a_removed_file_is_gone_and_its_empty_folder_with_it(
        self, fake: FakeController, http: Client
    ) -> None:
        fake.add_environment("env-1")
        fake.put_file("env-1", "/work/a/b.md", b"b")

        fake.remove_file("env-1", "/work/a/b.md")

        assert fake.file_text("env-1", "/work/a/b.md") is None
        listing = http.get("/environments/env-1/files?path=/work/a", headers=BEARER)
        assert listing.status_code == 404
        with pytest.raises(FakeControllerProblem) as caught:
            fake.remove_file("env-1", "/work/a/b.md")
        assert caught.value.status == 404

    @pytest.mark.parametrize(
        ("path", "status", "problem_type"),
        [
            ("/etc/a.md", 403, "path-outside-work"),
            ("/work/../a.md", 403, "path-outside-work"),
            ("a.md", 403, "path-outside-work"),
            ("/work", 409, "not-a-file"),
            ("/work/a", 409, "not-a-file"),
            ("/work/a/b.md/c.md", 409, "not-a-directory"),
        ],
    )
    def test_put_file_keeps_the_tree_one_a_pod_could_hold(
        self, fake: FakeController, path: str, status: int, problem_type: str
    ) -> None:
        fake.add_environment("env-1")
        fake.put_file("env-1", "/work/a/b.md", b"b")

        with pytest.raises(FakeControllerProblem) as caught:
            fake.put_file("env-1", path, b"x")

        assert (caught.value.status, caught.value.problem_type) == (
            status,
            problem_type,
        )
        assert fake.environment("env-1").files == {"/work/a/b.md": b"b"}

    def test_a_path_is_normalised(self, fake: FakeController, http: Client) -> None:
        fake.add_environment("env-1")
        fake.put_file("env-1", "/work/a/./c/../b.md", b"b")

        response = http.get(
            "/environments/env-1/file?path=/work//a/b.md", headers=BEARER
        )

        assert fake.environment("env-1").files == {"/work/a/b.md": b"b"}
        assert response.get_data() == b"b"

    def test_a_listing_names_folders_first_each_in_case_insensitive_order(
        self, fake: FakeController, http: Client
    ) -> None:
        fake.add_environment("env-1")
        for path in ("/work/b.md", "/work/A.md", "/work/z/x.md", "/work/C/d/e.md"):
            fake.put_file("env-1", path, b"x")

        first = http.get("/environments/env-1/files?limit=3", headers=BEARER)
        rest = http.get("/environments/env-1/files?offset=3&limit=3", headers=BEARER)

        assert first.get_json() == {
            "files": [
                {"path": "/work/C/", "isDirectory": True},
                {"path": "/work/z/", "isDirectory": True},
                {"path": "/work/A.md", "isDirectory": False},
            ],
            "totalCount": 4,
            "limitHit": True,
        }
        assert rest.get_json() == {
            "files": [{"path": "/work/b.md", "isDirectory": False}],
            "totalCount": 4,
            "limitHit": False,
        }

    @pytest.mark.parametrize(
        "query", ["offset=-1", "limit=0", "limit=1001"], ids=["offset", "low", "high"]
    )
    def test_a_listing_refuses_a_page_out_of_range(
        self, fake: FakeController, http: Client, query: str
    ) -> None:
        fake.add_environment("env-1")

        response = http.get(f"/environments/env-1/files?{query}", headers=BEARER)

        assert response.status_code == 422

    @pytest.mark.parametrize("method", ["GET", "PUT", "DELETE"])
    def test_a_file_route_needs_a_path(
        self, fake: FakeController, http: Client, method: str
    ) -> None:
        fake.add_environment("env-1")

        response = http.open("/environments/env-1/file", method=method, headers=BEARER)

        assert response.status_code == 422
        assert fake.environment("env-1").files == {}

    def test_a_write_answers_the_sha256_of_what_it_wrote(
        self, fake: FakeController, http: Client
    ) -> None:
        fake.add_environment("env-1")

        response = http.put(
            "/environments/env-1/file?path=/work/a.md", data=b"a", headers=BEARER
        )

        assert response.status_code == 204
        assert response.headers["KubeCoder-Content-Sha256"] == (
            "ca978112ca1bbdcafac231b39a23dc4da786eff8147c4e72b9807785afee48bb"
        )
        assert fake.environment("env-1").files == {"/work/a.md": b"a"}

    def test_a_write_takes_no_expected_hash(
        self, fake: FakeController, http: Client
    ) -> None:
        fake.add_environment("env-1")

        response = http.put(
            f"/environments/env-1/file?path=/work/a.md&expectedSha256={'0' * 64}",
            data=b"a",
            headers=BEARER,
        )

        assert response.status_code == 422
        assert fake.environment("env-1").files == {}

    def test_a_delete_of_nothing_at_the_path_or_in_no_environment_is_not_found(
        self, fake: FakeController, http: Client
    ) -> None:
        # The client reads either as the file gone.
        fake.add_environment("env-1")
        fake.put_file("env-1", "/work/a.md", b"a")

        deleted = http.delete(
            "/environments/env-1/file?path=/work/a.md", headers=BEARER
        )
        again = http.delete("/environments/env-1/file?path=/work/a.md", headers=BEARER)
        unknown = http.delete(
            "/environments/env-2/file?path=/work/a.md", headers=BEARER
        )

        assert deleted.status_code == 204
        assert [(r.status_code, r.get_json()["type"]) for r in (again, unknown)] == [
            (404, "not-found"),
            (404, "not-found"),
        ]

    def test_a_reset_clears_the_tree_and_a_stop_keeps_it(
        self, fake: FakeController, http: Client
    ) -> None:
        fake.add_environment("env-1", status="running")
        fake.add_environment("env-2", status="running")
        fake.put_file("env-1", "/work/a.md", b"a")
        fake.put_file("env-2", "/work/a.md", b"a")

        http.post("/environments/env-1/stop", headers=BEARER)
        http.post("/environments/env-2/stop", headers=BEARER)
        http.post("/environments/env-2/reset", headers=BEARER)

        assert fake.environment("env-1").files == {"/work/a.md": b"a"}
        assert fake.environment("env-2").files == {}

    def test_an_unreadable_environment_is_unreadable_to_its_read_too(
        self, fake: FakeController, http: Client
    ) -> None:
        fake.add_environment("env-1")
        fake.unreadable("env-1")

        refused = http.get("/environments/env-1", headers=BEARER)
        fake.unreadable("env-1", on=False)
        read = http.get("/environments/env-1", headers=BEARER)

        assert (refused.status_code, refused.get_json()["type"]) == (
            503,
            "environment-unreadable",
        )
        assert read.status_code == 200

    # -- Restart, drift, last use, mode and timers ----------------------------

    def test_a_restart_answers_the_old_pods_snapshot_and_brings_up_a_new_one(
        self, fake: FakeController, http: Client
    ) -> None:
        fake.add_environment("env-1", status="running")
        old_pod = fake.environment("env-1").pod_started_at
        http.post("/environments/env-1/sessions/headless", headers=BEARER)

        response = http.post("/environments/env-1/restart", headers=BEARER)

        assert response.status_code == 202
        assert WAIT_HEADER not in response.headers
        assert response.get_json()["status"] == "running"
        assert response.get_json()["pod"]["startedAt"] == _second(old_pod)
        environment = fake.environment("env-1")
        assert environment.status == "running"
        assert environment.pod_started_at is not None and old_pod is not None
        assert environment.pod_started_at > old_pod
        assert fake.sessions("env-1") == []

    def test_a_held_restart_answers_its_bring_up_once_there(
        self, fake: FakeController, http: Client
    ) -> None:
        fake.add_environment("env-1", status="running")

        response = http.post(
            "/environments/env-1/restart?wait=settled&waitMs=10000", headers=BEARER
        )

        assert response.status_code == 202
        assert response.headers[WAIT_HEADER] == "answered"
        assert response.get_json()["pod"]["startedAt"] == _second(
            fake.environment("env-1").pod_started_at
        )

    def test_a_held_restart_whose_wait_runs_out_is_not_answered(
        self, fake: FakeController, http: Client
    ) -> None:
        fake.add_environment("env-1", status="running")
        fake.settle_starts("env-1", None)

        response = http.post(
            "/environments/env-1/restart?wait=ready&waitMs=50", headers=BEARER
        )

        assert response.headers[WAIT_HEADER] == "not-answered"
        assert response.get_json()["status"] == "starting"

    @pytest.mark.parametrize(
        "status", ["provisioning", "starting", "stopping", "stopped", "error"]
    )
    def test_a_restart_of_one_not_running_is_a_conflict(
        self, fake: FakeController, http: Client, status: EnvironmentStatus
    ) -> None:
        fake.add_environment("env-1", status=status)

        response = http.post("/environments/env-1/restart", headers=BEARER)

        assert (response.status_code, response.get_json()["type"]) == (
            409,
            "conflict",
        )
        assert fake.environment("env-1").status == status

    def test_a_restart_at_the_cap_is_refused_before_its_stop(
        self, fake: FakeController, http: Client
    ) -> None:
        fake.add_environment("env-1", status="running")
        fake.add_environment("env-2")
        fake.capped()
        fake.set_status("env-2", "running")
        pod = fake.environment("env-1").pod_started_at

        refused = http.post("/environments/env-1/restart", headers=BEARER)
        http.post("/environments/env-2/stop", headers=BEARER)
        restarted = http.post("/environments/env-1/restart", headers=BEARER)

        assert refused.get_json()["type"] == "admission-blocked"
        assert restarted.status_code == 202
        assert fake.environment("env-1").pod_started_at != pod

    def test_a_restart_refuses_an_unknown_wait(
        self, fake: FakeController, http: Client
    ) -> None:
        fake.add_environment("env-1", status="running")

        response = http.post("/environments/env-1/restart?wait=soon", headers=BEARER)

        assert response.status_code == 422

    def test_the_drift_is_the_pods_and_goes_with_it(
        self, fake: FakeController, http: Client
    ) -> None:
        fake.add_environment("env-1", status="running")
        fake.add_environment("env-2", status="running")
        fake.add_environment("env-3", status="running")
        for env_id in ("env-1", "env-2", "env-3"):
            fake.image_drift(env_id, stale=[HOME_LOCAL], unchecked=[DEV])
        drifted = http.get("/environments/env-1/image-drift", headers=BEARER)

        http.post("/environments/env-1/restart", headers=BEARER)
        http.post("/environments/env-2/stop", headers=BEARER)
        fake.recreate_pod("env-3")

        assert drifted.get_json() == {"stale": [HOME_LOCAL], "unchecked": [DEV]}
        for env_id in ("env-1", "env-2", "env-3"):
            assert http.get(
                f"/environments/{env_id}/image-drift", headers=BEARER
            ).get_json() == {"stale": [], "unchecked": []}

    def test_a_drift_given_while_stopped_is_none(
        self, fake: FakeController, http: Client
    ) -> None:
        fake.add_environment("env-1")
        fake.image_drift("env-1", stale=[HOME_LOCAL])

        response = http.get("/environments/env-1/image-drift", headers=BEARER)

        assert response.get_json() == {"stale": [], "unchecked": []}

    def test_the_drift_of_an_unknown_or_unreadable_environment_is_refused(
        self, fake: FakeController, http: Client
    ) -> None:
        fake.add_environment("env-1", status="running")
        fake.unreadable("env-1")

        unknown = http.get("/environments/env-2/image-drift", headers=BEARER)
        unreadable = http.get("/environments/env-1/image-drift", headers=BEARER)

        assert unknown.status_code == 404
        assert unreadable.status_code == 503

    def test_a_drift_row_of_another_kind_is_refused(self, http: Client) -> None:
        http.post("/fake/add-environment", json={"env_id": "env-1"})

        response = http.post(
            "/fake/image-drift",
            json={"env_id": "env-1", "stale": [{**HOME_LOCAL, "kind": "volume"}]},
        )

        assert response.status_code == 422

    def test_the_last_use_is_the_one_set_and_now_while_in_use(
        self, fake: FakeController, http: Client
    ) -> None:
        fake.add_environment("env-1", status="running")
        unused = http.get("/environments/env-1", headers=BEARER).get_json()
        used = datetime(2026, 3, 1, 9, 30, 15, 400000, tzinfo=UTC)
        fake.last_use("env-1", at=used)
        recorded = http.get("/environments/env-1", headers=BEARER).get_json()
        fake.last_use("env-1", at=used, in_use=True)
        before = datetime.now(UTC).replace(microsecond=0)
        now = http.get("/environments/env-1", headers=BEARER).get_json()

        assert unused["lastEnvActivity"] is None
        assert recorded["lastEnvActivity"] == "2026-03-01T09:30:15Z"
        assert datetime.fromisoformat(now["lastEnvActivity"]) >= before

    def test_a_last_use_and_a_mode_are_announced(
        self, fake: FakeController, http: Client
    ) -> None:
        fake.add_environment("env-1", status="running")
        stream = http.get("/stream", headers=BEARER, buffered=False)
        frames = iter(stream.response)
        assert next(frames) == b""
        assert next(frames).startswith(b"event: usage\n")
        next(frames)

        fake.last_use("env-1", at=datetime(2026, 3, 1, 9, 30, tzinfo=UTC))
        fake.set_mode("env-1", "recovery")
        published = [_state(next(frames)), _state(next(frames))]
        fake.close()
        stream.close()

        assert [(state["lastEnvActivity"], state["mode"]) for state in published] == [
            ("2026-03-01T09:30:00Z", "normal"),
            ("2026-03-01T09:30:00Z", "recovery"),
        ]

    def test_a_setup_under_way_is_reported_and_announced(
        self, fake: FakeController, http: Client
    ) -> None:
        fake.add_environment("env-1", status="running")
        stream = http.get("/stream", headers=BEARER, buffered=False)
        frames = iter(stream.response)
        assert next(frames) == b""
        assert next(frames).startswith(b"event: usage\n")
        next(frames)

        fake.setup_running("env-1")
        published = _state(next(frames))
        read = http.get("/environments/env-1", headers=BEARER).get_json()
        fake.setup_running("env-1", on=False)
        done = http.get("/environments/env-1", headers=BEARER).get_json()
        fake.close()
        stream.close()

        assert published["setupRunning"] is True
        assert read["setupRunning"] is True
        assert done["setupRunning"] is False

    def test_a_reason_an_issue_the_setups_steps_and_the_ports_are_announced(
        self, fake: FakeController, http: Client
    ) -> None:
        fake.add_environment("env-1", status="running")
        stream = http.get("/stream", headers=BEARER, buffered=False)
        frames = iter(stream.response)
        assert next(frames) == b""
        assert next(frames).startswith(b"event: usage\n")
        next(frames)

        fake.set_reason("env-1", "Starting pod")
        fake.add_issue(
            "env-1",
            {
                "severity": "error",
                "title": "Bring-up failed",
                "detail": "image pull backoff",
                "time": datetime(2026, 12, 9, 14, 2, 30, 500000, tzinfo=UTC),
            },
        )
        fake.setup_steps("env-1", [{"command": "uv sync", "status": "running"}])
        fake.set_ports(
            "env-1",
            ports=[{"name": "web", "port": 5000, "url": "http://env-1.home:5000"}],
            services=[{"name": "postgres", "exposed_ports": [{"port": 5432}]}],
        )
        reason, issue, setup, ports = (_state(next(frames)) for _ in range(4))
        fake.close()
        stream.close()

        assert reason["statusReason"] is None
        assert issue["statusReason"] == "image pull backoff"
        assert issue["issues"] == [
            {
                "severity": "error",
                "title": "Bring-up failed",
                "detail": "image pull backoff",
                "time": "2026-12-09T14:02:30Z",
            }
        ]
        assert setup["setup"] == {
            "overall": "running",
            "steps": [
                {
                    "name": "setup-1",
                    "command": "uv sync",
                    "status": "running",
                    "outputTail": "",
                }
            ],
        }
        assert ports["ports"] == [
            {
                "name": "web",
                "port": 5000,
                "type": "http",
                "url": "http://env-1.home:5000",
            }
        ]
        assert ports["services"] == [
            {
                "name": "postgres",
                "state": "ready",
                "exposedPorts": [{"port": 5432, "type": "tcp", "url": None}],
                "lastTermination": None,
            }
        ]

    def test_the_reason_while_it_comes_up_goes_once_it_leaves_that(
        self, fake: FakeController, http: Client
    ) -> None:
        fake.add_environment("env-1")
        fake.settle_starts("env-1", None)
        http.post("/environments/env-1/start", headers=BEARER)
        fake.set_reason("env-1", "Downloading registry.example/dev:latest")
        downloading = http.get("/environments/env-1", headers=BEARER).get_json()
        fake.set_status("env-1", "error")
        failed = http.get("/environments/env-1", headers=BEARER).get_json()
        fake.set_status("env-1", "starting")
        again = http.get("/environments/env-1", headers=BEARER).get_json()

        assert downloading["statusReason"] == "Downloading registry.example/dev:latest"
        assert failed["statusReason"] is None
        assert again["statusReason"] is None

    def test_the_folders_read_answers_its_own_repositorys_folder_by_default(
        self, fake: FakeController, http: Client
    ) -> None:
        fake.add_environment("env-1", repo="example/Recipes", status="running")
        default = http.get("/environments/env-1/sessions/cwds", headers=BEARER)
        fake.set_folders("env-1", ["Recipes/docs"])
        given = http.get("/environments/env-1/sessions/cwds", headers=BEARER)

        assert default.get_json() == {"cwds": ["Recipes"], "configuredCwd": "Recipes"}
        assert given.get_json() == {
            "cwds": ["Recipes/docs"],
            "configuredCwd": "Recipes",
        }

    def test_the_search_is_served_alone(self, http: Client) -> None:
        response = http.get("/repos", headers=BEARER)

        assert response.status_code == 422
        assert response.get_json()["type"] == "validation-error"

    def test_the_search_answers_the_controllers_shape_and_leaves_out_unlisted_owners(
        self, fake: FakeController, http: Client
    ) -> None:
        fake.repositories(["example/Pilot", "other/Pilot"])
        fake.not_whitelisted("other")

        items = http.get("/repos?q=pil", headers=BEARER).get_json()["items"]

        assert items == [
            {
                "repo": "example/Pilot",
                "namespace": "example",
                "name": "Pilot",
                "description": None,
                "lastActivityAt": None,
                "distance": 0,
            }
        ]

    def test_a_held_search_answers_once_released_and_no_other_waits_on_it(
        self, fake: FakeController
    ) -> None:
        fake.repositories(["example/Pilot", "example/Recipes"])
        fake.hold_search("pil")

        with ThreadPoolExecutor(max_workers=1) as pool:
            held = pool.submit(
                lambda: Client(fake).get("/repos?q=pil", headers=BEARER).get_json()
            )
            other = Client(fake).get("/repos?q=rec", headers=BEARER).get_json()
            waited = held.done()
            fake.hold_search("pil", on=False)
            answered = held.result(timeout=5)

        assert [item["repo"] for item in other["items"]] == ["example/Recipes"]
        assert not waited
        assert [item["repo"] for item in answered["items"]] == ["example/Pilot"]

    def test_close_ends_a_held_search(self, fake: FakeController) -> None:
        fake.hold_search("pil")

        with ThreadPoolExecutor(max_workers=1) as pool:
            held = pool.submit(
                lambda: Client(fake).get("/repos?q=pil", headers=BEARER).status_code
            )
            fake.close()
            status = held.result(timeout=5)

        assert status == 200

    def test_reset_releases_a_held_search(self, fake: FakeController) -> None:
        fake.hold_search("pil")

        with ThreadPoolExecutor(max_workers=1) as pool:
            held = pool.submit(
                lambda: Client(fake).get("/repos?q=pil", headers=BEARER).status_code
            )
            fake.reset()
            status = held.result(timeout=5)

        assert status == 200

    def test_a_create_refused_leaves_the_recent_repositories_as_they_are(
        self, fake: FakeController, http: Client
    ) -> None:
        fake.recent_repositories(["example/A"])
        fake.not_whitelisted("other")

        refused = _create(http, {"repo": "other/B"})

        assert refused.status_code == 403
        recent = http.get("/repos/recent", headers=BEARER).get_json()["items"]
        assert [item["repo"] for item in recent] == ["example/A"]

    def test_the_timers_list_names_each_runs_environment(
        self, fake: FakeController, http: Client
    ) -> None:
        fake.timer_run("timer-1", "env-1")
        fake.timer_run("timer-2", repo="example/Other")
        fake.timer_run("timer-3", "env-3")
        fake.timer_run("timer-3", on=False)

        items = http.get("/timers", headers=BEARER).get_json()["items"]

        assert [
            (
                item["timerId"],
                item["repo"],
                item["running"] and item["running"]["envId"],
            )
            for item in items
        ] == [
            ("timer-1", "example/Example", "env-1"),
            ("timer-2", "example/Other", None),
            ("timer-3", "example/Example", None),
        ]
        assert items[2]["running"] is None


def _create(http: Client, body: object) -> TestResponse:
    return http.post("/environments", json=body, headers=BEARER)


def _listing(http: Client) -> list[dict[str, object]]:
    items: list[dict[str, object]] = http.get(
        "/environments", headers=BEARER
    ).get_json()["items"]
    return items


def _second(at: datetime | None) -> str:
    """A pod's `startedAt` as the fake writes it."""
    assert at is not None
    return at.strftime("%Y-%m-%dT%H:%M:%SZ")


def _state(frame: bytes) -> dict[str, object]:
    text = frame.decode()
    assert text.startswith("event: state\ndata: ")
    state: dict[str, object] = json.loads(text.removeprefix("event: state\ndata: "))
    return state


def _resets(http: Client) -> dict[str, str]:
    """Each window's `resetsAt` in the reading the route answers."""
    reading = http.get("/usage", headers=BEARER).get_json()
    return {window["window"]: window["resetsAt"] for window in reading["windows"]}


def _usage(frame: bytes) -> Any:
    """The reading a `usage` frame carries."""
    event, _, data = frame.decode().partition("\ndata: ")
    assert event == "event: usage"
    return json.loads(data)
