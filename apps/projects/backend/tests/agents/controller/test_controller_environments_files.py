"""The controller's client's file calls, against the fake over real HTTP (design 2 §12, §14)."""

import hashlib
import json
from collections.abc import Callable
from typing import Any

import pytest

from app.agents.controller_shapes import EnvironmentStatus, FileContent
from app.core_exceptions import ExternalServiceException
from app.services.controller_outage import ControllerOutage
from app.services.controller_problems import (
    ControllerProblem,
    ControllerProblemType,
    ControllerUnreachable,
)
from app.services.controller_transport import (
    CONTENT_SHA256_HEADER,
    FILE_SIZE_CAP,
    LISTING_PAGE_CAP,
)
from app.services.health_service import HealthService
from tests.support.controller_answers import ENV, scripted
from tests.support.fake_controller import (
    ControllerClient,
    ServedFakeController,
    client_at,
)


class TestControllerEnvironments:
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

        content = controller_client.environments.read_file(
            ENV, "/work/Example/docs/example.md"
        )

        assert content == FileContent(data, hashlib.sha256(data).hexdigest())

    def test_read_file_of_a_file_at_the_cap_is_read_whole(
        self, running: ServedFakeController, controller_client: ControllerClient
    ) -> None:
        data = b"x" * FILE_SIZE_CAP
        running.put_file(ENV, "/work/large.bin", data)

        assert (
            controller_client.environments.read_file(ENV, "/work/large.bin").data
            == data
        )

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
            controller_client.environments.read_file(ENV, path)

        assert caught.value.problem_type is problem_type
        assert caught.value.operation == f"read {path} in environment {ENV}"
        assert not controller_outage.holds

    def test_read_file_of_an_unknown_environment_is_not_found(
        self, fake_controller: ServedFakeController, controller_client: ControllerClient
    ) -> None:
        with pytest.raises(ControllerProblem) as caught:
            controller_client.environments.read_file(ENV, "/work/a.md")

        assert caught.value.problem_type is ControllerProblemType.NOT_FOUND

    def test_a_refusal_carries_the_controllers_detail(
        self, running: ServedFakeController, controller_client: ControllerClient
    ) -> None:
        running.put_file(ENV, "/work/large.bin", b"x" * (FILE_SIZE_CAP + 1))

        with pytest.raises(ControllerProblem) as caught:
            controller_client.environments.read_file(ENV, "/work/large.bin")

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

        written = controller_client.environments.write_file(
            ENV, "/work/Example/new/a.md", data
        )

        assert written == hashlib.sha256(data).hexdigest()
        assert fake_controller.environment(ENV).files == {
            "/work/Example/new/a.md": data
        }

    def test_write_file_overwrites_in_place_with_no_expected_hash(
        self, running: ServedFakeController, controller_client: ControllerClient
    ) -> None:
        running.put_file(ENV, "/work/Example/a.md", b"# Asked\n")

        controller_client.environments.write_file(
            ENV, "/work/Example/a.md", b"# Answered\n"
        )

        assert running.file_text(ENV, "/work/Example/a.md") == "# Answered\n"
        # The fake refuses an expectedSha256, so the write sent none.
        assert running.calls == [
            f"PUT /environments/{ENV}/file?path=%2Fwork%2FExample%2Fa.md"
        ]

    def test_write_file_of_a_file_at_the_cap_is_written_whole(
        self, running: ServedFakeController, controller_client: ControllerClient
    ) -> None:
        data = b"x" * FILE_SIZE_CAP

        controller_client.environments.write_file(ENV, "/work/large.bin", data)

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
            controller_client.environments.write_file(ENV, path, b"x" * size)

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
            controller_client.environments.write_file(ENV, "/work/a.md", b"b")

        assert caught.value.problem_type is ControllerProblemType.CONFLICT
        assert fake_controller.environment(ENV).files == {"/work/a.md": b"a"}
        # Reads are unaffected.
        assert controller_client.environments.read_file(ENV, "/work/a.md").data == b"a"

    def test_write_file_once_the_bring_up_has_settled_is_written(
        self, fake_controller: ServedFakeController, controller_client: ControllerClient
    ) -> None:
        fake_controller.add_environment(ENV)
        fake_controller.settle_starts(ENV, None)
        controller_client.environments.start_environment(ENV)
        with pytest.raises(ControllerProblem):
            controller_client.environments.write_file(ENV, "/work/a.md", b"a")

        fake_controller.set_status(ENV, "running")
        controller_client.environments.write_file(ENV, "/work/a.md", b"a")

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

        controller_client.environments.delete_file(ENV, "/work/.halt")

        assert fake_controller.environment(ENV).files == {"/work/a.md": b"a"}
        assert fake_controller.calls == [
            f"DELETE /environments/{ENV}/file?path=%2Fwork%2F.halt"
        ]

    def test_delete_file_of_nothing_at_the_path_or_of_an_environment_gone_is_deleted(
        self, running: ServedFakeController, controller_client: ControllerClient
    ) -> None:
        controller_client.environments.delete_file(ENV, "/work/.halt")
        controller_client.environments.delete_file("gone-env", "/work/.halt")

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
            controller_client.environments.delete_file(ENV, path)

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
            controller_client.environments.delete_file(ENV, "/work/.halt")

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

        files = controller_client.environments.list_folder_files(ENV, folder)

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

        files = controller_client.environments.list_folder_files(ENV, "/work/many")

        assert files == [f"/work/many/{name}" for name in names]
        assert running.calls == [
            f"GET /environments/{ENV}/files?path=%2Fwork%2Fmany&offset=0&limit=1000",
            f"GET /environments/{ENV}/files?path=%2Fwork%2Fmany&offset=1000&limit=1000",
        ]

    def test_list_folder_files_of_an_empty_tree_is_empty(
        self, running: ServedFakeController, controller_client: ControllerClient
    ) -> None:
        assert controller_client.environments.list_folder_files(ENV, "/work") == []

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
            controller_client.environments.list_folder_files(ENV, path)

        assert caught.value.problem_type is problem_type
        assert caught.value.operation == f"list {path} in environment {ENV}"

    @pytest.mark.parametrize("status", ["running", "stopped"])
    def test_check_folder_reads_one_entry_of_a_folder_in_any_status(
        self,
        fake_controller: ServedFakeController,
        controller_client: ControllerClient,
        status: EnvironmentStatus,
    ) -> None:
        fake_controller.add_environment(ENV, status=status)
        fake_controller.put_file(ENV, "/work/Example/a.md", b"a")
        fake_controller.put_file(ENV, "/work/Example/b.md", b"b")

        controller_client.environments.check_folder(ENV, "/work/Example")

        assert fake_controller.calls[-1] == (
            f"GET /environments/{ENV}/files?path=%2Fwork%2FExample&offset=0&limit=1"
        )

    @pytest.mark.parametrize(
        ("path", "problem_type"),
        [
            ("/work/a.md", ControllerProblemType.NOT_A_DIRECTORY),
            ("/work/missing", ControllerProblemType.NOT_FOUND),
            ("/srv", ControllerProblemType.PATH_OUTSIDE_WORK),
        ],
    )
    def test_check_folder_refusals_are_problems_to_switch_on(
        self,
        running: ServedFakeController,
        controller_client: ControllerClient,
        path: str,
        problem_type: ControllerProblemType,
    ) -> None:
        running.put_file(ENV, "/work/a.md", b"a")

        with pytest.raises(ControllerProblem) as caught:
            controller_client.environments.check_folder(ENV, path)

        assert caught.value.problem_type is problem_type
        assert caught.value.operation == f"list {path} in environment {ENV}"

    @pytest.mark.parametrize(
        ("status", "call"),
        [
            ("200 OK", lambda client: client.environments.read_file(ENV, "/work/a.md")),
            (
                "204 No Content",
                lambda client: client.environments.write_file(ENV, "/a", b"a"),
            ),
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
        with scripted(status, headers, [b""]) as url:
            client = client_at(url, "t", health_service, ControllerOutage())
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
        with scripted(
            "200 OK", [("Content-Type", "application/json")], [body.encode()]
        ) as url:
            client = client_at(url, "t", health_service, ControllerOutage())
            files = client.environments.list_folder_files(ENV, "/work/Example/docs")

        assert files == ["/work/Example/docs/a.md", "/work/Example/docs/b.md"]

    @pytest.mark.parametrize(
        "call",
        [
            lambda client: client.environments.read_file(ENV, "/work/a.md"),
            lambda client: client.environments.write_file(ENV, "/work/a.md", b"a"),
            lambda client: client.environments.delete_file(ENV, "/work/a.md"),
            lambda client: client.environments.list_folder_files(ENV, "/work"),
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
            lambda client: client.environments.read_file(ENV, "/work/a.md"),
            lambda client: client.environments.write_file(ENV, "/work/a.md", b"a"),
            lambda client: client.environments.delete_file(ENV, "/work/a.md"),
            lambda client: client.environments.list_folder_files(ENV, "/work"),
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
