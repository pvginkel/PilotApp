"""The fake controller's own surface: its verbs over HTTP, and what the client
never sends it (design 2 §12). Its controller routes are under test through
the real client, in `controller/`."""

import json

import pytest
from pydantic import ValidationError
from werkzeug.test import Client

from app.services.fake_controller import FakeController
from app.services.fake_controller_records import (
    CLONE_HOST,
    ExtraRepo,
    FakeControllerProblem,
)
from tests.services.fake_controller.support import BEARER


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
            "set-editor",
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
            "session-prompts",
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
            "usage-unreadable",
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

    def test_a_sessions_prompts_are_handed_in_the_order_it_was_sent_them(
        self, fake: FakeController, http: Client
    ) -> None:
        fake.add_environment("env-1", status="running")
        http.post("/environments/env-1/sessions/headless", headers=BEARER)
        http.post("/environments/env-1/sessions/headless", headers=BEARER)
        for message in ("Check the badge.", "And then\nthe header."):
            http.post(
                "/environments/env-1/sessions/headless/claude-1/messages",
                json={"message": message},
                headers=BEARER,
            )
            fake.finish("env-1", "claude-1")

        sent = http.post(
            "/fake/session-prompts", json={"env_id": "env-1", "name": "claude-1"}
        )
        none = http.post(
            "/fake/session-prompts", json={"env_id": "env-1", "name": "claude-2"}
        )
        unknown = http.post(
            "/fake/session-prompts", json={"env_id": "env-1", "name": "claude-3"}
        )

        assert (sent.status_code, sent.get_json()) == (
            200,
            ["Check the badge.", "And then\nthe header."],
        )
        assert (none.status_code, none.get_json()) == (200, [])
        assert unknown.status_code == 404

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
