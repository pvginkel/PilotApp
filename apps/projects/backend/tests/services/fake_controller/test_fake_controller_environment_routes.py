"""The fake controller's own surface over HTTP (design 2 §12): an environment's files, restart, image drift and announcements, the repositories and the timers."""

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime

import pytest
from werkzeug.test import Client

from app.agents.controller_shapes import EnvironmentStatus
from app.services import (
    fake_controller_environment_routes,
    fake_controller_session_routes,
)
from app.services.controller_transport import WAIT_HEADER
from app.services.fake_controller import FakeController
from app.services.fake_controller_records import ComposedImage, FakeControllerProblem
from tests.services.fake_controller.support import BEARER, _create, _state
from tests.support.supervisor import WAIT_SECONDS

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


@pytest.fixture
def lasting_hold(monkeypatch: pytest.MonkeyPatch) -> None:
    """The fake's hold outlasts a test's wait for a held read, so that only the
    release under test answers it."""
    for routes in (fake_controller_environment_routes, fake_controller_session_routes):
        monkeypatch.setattr(routes, "_HOLD_SECONDS", 2 * WAIT_SECONDS)


class TestFakeController:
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

    @pytest.mark.parametrize("status", ["stopped", "starting", "error", "deleting"])
    def test_the_folders_read_answers_in_every_status_and_off_no_worker(
        self, fake: FakeController, http: Client, status: EnvironmentStatus
    ) -> None:
        fake.add_environment("env-1", repo="example/Recipes", status=status)
        fake.unreachable("env-1")

        response = http.get("/environments/env-1/sessions/cwds", headers=BEARER)

        assert response.status_code == 200
        assert response.get_json() == {"cwds": ["Recipes"], "configuredCwd": "Recipes"}
        assert fake.environment("env-1").status == status

    def test_the_folders_read_of_one_whose_record_does_not_read_is_not_found(
        self, fake: FakeController, http: Client
    ) -> None:
        fake.add_environment("env-1", status="running")
        fake.unreadable("env-1")

        unreadable = http.get("/environments/env-1/sessions/cwds", headers=BEARER)
        absent = http.get("/environments/env-2/sessions/cwds", headers=BEARER)

        assert unreadable.status_code == absent.status_code == 404
        assert unreadable.get_json()["type"] == absent.get_json()["type"] == "not-found"
        assert absent.get_json()["title"] == "environment 'env-2' not found"

    @pytest.mark.usefixtures("lasting_hold")
    def test_a_held_folders_read_answers_once_released_and_no_other_waits_on_it(
        self, fake: FakeController
    ) -> None:
        fake.add_environment("env-1", repo="example/Recipes")
        fake.add_environment("env-2", repo="example/Camp")
        fake.hold_folders("env-1")

        with ThreadPoolExecutor(max_workers=1) as pool:
            held = pool.submit(
                lambda: (
                    Client(fake)
                    .get("/environments/env-1/sessions/cwds", headers=BEARER)
                    .get_json()
                )
            )
            other = (
                Client(fake)
                .get("/environments/env-2/sessions/cwds", headers=BEARER)
                .get_json()
            )
            waited = held.done()
            fake.hold_folders("env-1", on=False)
            answered = held.result(timeout=WAIT_SECONDS)

        assert other["cwds"] == ["Camp"]
        assert not waited
        assert answered["cwds"] == ["Recipes"]

    @pytest.mark.usefixtures("lasting_hold")
    def test_close_ends_a_held_folders_read(self, fake: FakeController) -> None:
        fake.add_environment("env-1")
        fake.hold_folders("env-1")

        with ThreadPoolExecutor(max_workers=1) as pool:
            held = pool.submit(
                lambda: (
                    Client(fake)
                    .get("/environments/env-1/sessions/cwds", headers=BEARER)
                    .status_code
                )
            )
            fake.close()
            status = held.result(timeout=WAIT_SECONDS)

        assert status == 200

    @pytest.mark.usefixtures("lasting_hold")
    def test_reset_releases_a_held_folders_read(self, fake: FakeController) -> None:
        """Its environment forgotten with it, the read answers `404`."""
        fake.add_environment("env-1")
        fake.hold_folders("env-1")

        with ThreadPoolExecutor(max_workers=1) as pool:
            held = pool.submit(
                lambda: (
                    Client(fake)
                    .get("/environments/env-1/sessions/cwds", headers=BEARER)
                    .status_code
                )
            )
            fake.reset()
            status = held.result(timeout=WAIT_SECONDS)

        assert status == 404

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

    @pytest.mark.usefixtures("lasting_hold")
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
            answered = held.result(timeout=WAIT_SECONDS)

        assert [item["repo"] for item in other["items"]] == ["example/Recipes"]
        assert not waited
        assert [item["repo"] for item in answered["items"]] == ["example/Pilot"]

    @pytest.mark.usefixtures("lasting_hold")
    def test_close_ends_a_held_search(self, fake: FakeController) -> None:
        fake.hold_search("pil")

        with ThreadPoolExecutor(max_workers=1) as pool:
            held = pool.submit(
                lambda: Client(fake).get("/repos?q=pil", headers=BEARER).status_code
            )
            fake.close()
            status = held.result(timeout=WAIT_SECONDS)

        assert status == 200

    @pytest.mark.usefixtures("lasting_hold")
    def test_reset_releases_a_held_search(self, fake: FakeController) -> None:
        fake.hold_search("pil")

        with ThreadPoolExecutor(max_workers=1) as pool:
            held = pool.submit(
                lambda: Client(fake).get("/repos?q=pil", headers=BEARER).status_code
            )
            fake.reset()
            status = held.result(timeout=WAIT_SECONDS)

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


def _second(at: datetime | None) -> str:
    """A pod's `startedAt` as the fake writes it."""
    assert at is not None
    return at.strftime("%Y-%m-%dT%H:%M:%SZ")
