"""An environment's folders, read for the picker's folder screen whatever its
status (F176.6, F176.8, F176.9): KubeCoder's launch-folder read made absolute,
or its failure in the controller's words."""

import pytest
from werkzeug.wrappers import Request, Response

from app.services.container import ServiceContainer
from app.services.controller_client import ControllerClient
from app.services.controller_shapes import EnvironmentStatus
from app.services.environment_folders import EnvironmentFolders
from app.services.environment_person_start import UNANSWERED
from app.services.fake_controller_records import FakeControllerProblem
from tests.support.fake_controller import ServedFakeController, client_of

ENV = "env-a"


class _Failing(ServedFakeController):
    """The fake, whose launch-folder read answers `problem`."""

    def __init__(self, problem: FakeControllerProblem) -> None:
        super().__init__(keepalive_seconds=0.2)
        self.problem = problem

    def _launch_folders(self, request: Request, env_id: str) -> Response:
        raise self.problem


@pytest.fixture
def folders(
    container: ServiceContainer, controller_client: ControllerClient
) -> EnvironmentFolders:
    return container.environment_folders()


class TestEnvironmentFolders:
    def test_each_folder_is_made_absolute_in_kubecoders_order(
        self, folders: EnvironmentFolders, fake_controller: ServedFakeController
    ) -> None:
        fake_controller.add_environment(ENV, repo="example/RecipeBox", status="running")
        fake_controller.set_folders(
            ENV, ["RecipeBox", "RecipeBoxSpecs", "KubeCoder/bot"], "RecipeBox"
        )

        read = folders.read(ENV)

        assert read.model_dump(mode="json") == {
            "folders": [
                "/work/RecipeBox",
                "/work/RecipeBoxSpecs",
                "/work/KubeCoder/bot",
            ],
            "reason": None,
            "detail": None,
        }

    def test_one_kubecoder_gives_absolute_is_kept_as_it_is(
        self, folders: EnvironmentFolders, fake_controller: ServedFakeController
    ) -> None:
        """`/work` itself among them, which the display form gives whole."""
        fake_controller.add_environment(ENV, repo="example/RecipeBox", status="running")
        fake_controller.set_folders(ENV, ["/work", "/srv/shared", "RecipeBox"], "/work")

        assert folders.read(ENV).folders == ["/work", "/srv/shared", "/work/RecipeBox"]

    def test_the_configured_folder_is_put_first_where_the_read_leaves_it_out(
        self, folders: EnvironmentFolders, fake_controller: ServedFakeController
    ) -> None:
        fake_controller.add_environment(ENV, repo="example/RecipeBox", status="running")
        fake_controller.set_folders(ENV, ["RecipeBoxSpecs"], "RecipeBox")

        assert folders.read(ENV).folders == ["/work/RecipeBox", "/work/RecipeBoxSpecs"]

    def test_a_read_finding_none_gives_the_configured_folder_alone(
        self, folders: EnvironmentFolders, fake_controller: ServedFakeController
    ) -> None:
        """The pick is then taken at once (F176.6)."""
        fake_controller.add_environment(ENV, repo="example/RecipeBox", status="running")
        fake_controller.set_folders(ENV, [], "RecipeBox")

        assert folders.read(ENV).folders == ["/work/RecipeBox"]

    def test_the_configured_folder_among_them_stays_where_kubecoder_puts_it(
        self, folders: EnvironmentFolders, fake_controller: ServedFakeController
    ) -> None:
        fake_controller.add_environment(ENV, repo="example/RecipeBox", status="running")
        fake_controller.set_folders(ENV, ["RecipeBoxSpecs", "RecipeBox"], "RecipeBox")

        assert folders.read(ENV).folders == ["/work/RecipeBoxSpecs", "/work/RecipeBox"]

    @pytest.mark.parametrize("status", ["stopped", "starting", "error"])
    def test_one_not_running_answers_its_folders_and_stays_as_it_is(
        self,
        folders: EnvironmentFolders,
        fake_controller: ServedFakeController,
        status: EnvironmentStatus,
    ) -> None:
        """The controller reads them itself, in every status, and the read
        starts nothing (F176.6)."""
        fake_controller.add_environment(ENV, repo="example/RecipeBox", status=status)
        fake_controller.set_folders(ENV, ["RecipeBox", "RecipeBoxSpecs"])

        read = folders.read(ENV)

        assert read.folders == ["/work/RecipeBox", "/work/RecipeBoxSpecs"]
        assert fake_controller.environment(ENV).status == status
        assert not any(call.startswith("POST ") for call in fake_controller.calls)

    def test_one_whose_worker_does_not_answer_answers_its_folders(
        self, folders: EnvironmentFolders, fake_controller: ServedFakeController
    ) -> None:
        """The read calls no worker."""
        fake_controller.add_environment(ENV, repo="example/RecipeBox", status="running")
        fake_controller.unreachable(ENV)

        assert folders.read(ENV).folders == ["/work/RecipeBox"]

    def test_one_the_controller_does_not_have_fails_with_its_title(
        self, folders: EnvironmentFolders, fake_controller: ServedFakeController
    ) -> None:
        assert folders.read(ENV).reason == f"environment {ENV!r} not found"

    def test_one_whose_record_does_not_read_fails_as_one_it_does_not_have(
        self, folders: EnvironmentFolders, fake_controller: ServedFakeController
    ) -> None:
        fake_controller.add_environment(ENV, status="running")
        fake_controller.unreadable(ENV)

        assert folders.read(ENV).reason == f"environment {ENV!r} not found"

    def test_a_failure_carries_the_controllers_detail(
        self, container: ServiceContainer
    ) -> None:
        """The failed line's tooltip (F176.8)."""
        failing = _Failing(
            FakeControllerProblem(
                404, "not-found", "Environment not found", "its share folder is gone"
            )
        )
        try:
            client_of(container, failing)
            failing.add_environment(ENV, status="running")

            read = container.environment_folders().read(ENV)
        finally:
            failing.close()

        assert read.model_dump(mode="json") == {
            "folders": None,
            "reason": "Environment not found",
            "detail": "its share folder is gone",
        }

    def test_a_failure_the_controller_gives_no_reason_for_has_none(
        self, container: ServiceContainer
    ) -> None:
        """KubeCoder's `500 internal` for any other failure of its read:
        "Failed" alone, which the screen says."""
        failing = _Failing(FakeControllerProblem(500, "internal", "Internal error"))
        try:
            client_of(container, failing)
            failing.add_environment(ENV, status="running")

            read = container.environment_folders().read(ENV)
        finally:
            failing.close()

        assert (read.folders, read.reason, read.detail) == (None, None, None)

    def test_while_the_controller_does_not_answer_it_says_so(
        self, folders: EnvironmentFolders, fake_controller: ServedFakeController
    ) -> None:
        fake_controller.add_environment(ENV, status="running")
        fake_controller.outage()

        assert folders.read(ENV).reason == UNANSWERED
