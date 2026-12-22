"""The fake controller's own surface over HTTP (design 2 §12): the environments' list, create, cap, reset, rename and delete, and their editors."""

import pytest
from werkzeug.test import Client

from app.services.fake_controller import FakeController
from app.services.fake_controller_records import CLIENT_NAME
from tests.services.fake_controller.support import BEARER, _create, _state

TOKEN_ROUTE = "/environments/env-1/editor/token"


class TestFakeController:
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

    # -- An environment's editor and its token ---------------------------------

    def test_a_running_environments_editor_is_what_a_test_sets(
        self, fake: FakeController, http: Client
    ) -> None:
        fake.add_environment("env-1", status="running")
        before = _editor(http)

        answered = http.post(
            "/fake/set-editor",
            json={
                "env_id": "env-1",
                "address": "127.0.0.1:40001",
                "opens": "/work/Example/Example.code-workspace",
                "token": "an-editor-token",
            },
        )

        assert before == _no_editor("env-1")
        assert answered.status_code == 204
        assert _editor(http) == {
            "state": "running",
            "address": "127.0.0.1:40001",
            "basePath": "/code/env-1",
            "opens": "/work/Example/Example.code-workspace",
        }
        token = http.get(TOKEN_ROUTE, headers=BEARER)
        assert (token.status_code, token.get_json()) == (
            200,
            {"token": "an-editor-token"},
        )

    def test_a_running_editor_given_nothing_has_an_address_a_folder_and_a_token(
        self, fake: FakeController, http: Client
    ) -> None:
        fake.add_environment("env-1", status="running")

        fake.set_editor("env-1")

        editor = _editor(http)
        assert (editor["state"], editor["opens"]) == ("running", "/work/Example")
        assert editor["address"]
        token = http.get(TOKEN_ROUTE, headers=BEARER).get_json()["token"]
        assert token and token == fake.environment("env-1").editor_token

    def test_a_change_of_the_editor_is_announced_without_its_token(
        self, fake: FakeController, http: Client
    ) -> None:
        fake.add_environment("env-1", status="running")
        stream = http.get("/stream", headers=BEARER, buffered=False)
        frames = iter(stream.response)
        assert next(frames) == b""
        assert next(frames).startswith(b"event: usage\n")
        next(frames)

        fake.set_editor("env-1", token="an-editor-token")
        published = next(frames)
        fake.close()
        stream.close()

        capabilities = _state(published)["capabilities"]
        assert isinstance(capabilities, dict)
        assert capabilities["editor"]["state"] == "running"
        assert b"an-editor-token" not in published
        read = http.get("/environments/env-1", headers=BEARER)
        assert b"an-editor-token" not in read.data

    @pytest.mark.parametrize("op", ["stop", "kill", "restart"])
    def test_an_op_that_ends_the_pod_takes_the_editor_down_and_keeps_its_token(
        self, fake: FakeController, http: Client, op: str
    ) -> None:
        fake.add_environment("env-1", status="running")
        fake.set_editor("env-1", token="an-editor-token")

        http.post(f"/environments/env-1/{op}", headers=BEARER)
        down = _editor(http)
        http.post("/environments/env-1/start", headers=BEARER)

        assert down == _no_editor("env-1")
        assert _editor(http) == _no_editor("env-1")
        token = http.get(TOKEN_ROUTE, headers=BEARER)
        assert token.get_json() == {"token": "an-editor-token"}

    def test_a_reset_gives_the_editor_a_new_token(
        self, fake: FakeController, http: Client
    ) -> None:
        fake.add_environment("env-1", status="running")
        fake.set_editor("env-1", token="an-editor-token")
        http.post("/environments/env-1/stop", headers=BEARER)

        http.post("/environments/env-1/reset", headers=BEARER)

        renewed = http.get(TOKEN_ROUTE, headers=BEARER).get_json()["token"]
        assert renewed and renewed != "an-editor-token"
        fake.set_editor("env-1")
        assert http.get(TOKEN_ROUTE, headers=BEARER).get_json() == {"token": renewed}

    def test_the_token_is_refused_in_the_controllers_order(
        self, fake: FakeController, http: Client
    ) -> None:
        unknown = http.get(TOKEN_ROUTE, headers=BEARER)
        fake.add_environment("env-1", status="running")
        fake.set_editor("env-1", "starting")
        no_token_yet = http.get(TOKEN_ROUTE, headers=BEARER)
        fake.unreachable("env-1")
        unreachable = http.get(TOKEN_ROUTE, headers=BEARER)
        fake.set_status("env-1", "stopped")
        stopped = http.get(TOKEN_ROUTE, headers=BEARER)
        no_bearer = http.get(TOKEN_ROUTE)

        assert [
            (refused.status_code, refused.get_json()["type"])
            for refused in (unknown, no_token_yet, unreachable, stopped, no_bearer)
        ] == [
            (404, "not-found"),
            (409, "capability-unavailable"),
            (502, "worker-unreachable"),
            (409, "conflict"),
            (401, "unauthenticated"),
        ]

    def test_an_environment_with_no_pod_takes_no_editor(
        self, fake: FakeController, http: Client
    ) -> None:
        fake.add_environment("env-1")

        refused = http.post("/fake/set-editor", json={"env_id": "env-1"})

        assert (refused.status_code, refused.get_json()["type"]) == (409, "conflict")
        assert _editor(http) == _no_editor("env-1")


def _no_editor(env_id: str) -> dict[str, object]:
    return {
        "state": "none",
        "address": None,
        "basePath": f"/code/{env_id}",
        "opens": None,
    }


def _editor(http: Client) -> dict[str, object]:
    """The editor of ``env-1``, as its read gives it."""
    environment = http.get("/environments/env-1", headers=BEARER).get_json()
    editor: dict[str, object] = environment["capabilities"]["editor"]
    return editor


def _listing(http: Client) -> list[dict[str, object]]:
    items: list[dict[str, object]] = http.get(
        "/environments", headers=BEARER
    ).get_json()["items"]
    return items
