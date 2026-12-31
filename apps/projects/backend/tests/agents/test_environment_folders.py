"""An environment's folders, read for the picker's folder screen whatever its
status (F176.6, F176.9): KubeCoder's launch-folder read made absolute. What the
screen says where it failed is `EnvironmentPopup`'s."""

import pytest

from app.agents.controller_shapes import EnvironmentStatus
from app.agents.environment_folders import EnvironmentFolders
from app.services.container import ServiceContainer
from app.services.controller_problems import (
    ControllerProblem,
    ControllerProblemType,
    ControllerUnreachable,
)
from tests.support.fake_controller import ControllerClient, ServedFakeController

ENV = "env-a"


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

        assert folders.read(ENV) == [
            "/work/RecipeBox",
            "/work/RecipeBoxSpecs",
            "/work/KubeCoder/bot",
        ]

    def test_one_kubecoder_gives_absolute_is_kept_as_it_is(
        self, folders: EnvironmentFolders, fake_controller: ServedFakeController
    ) -> None:
        """`/work` itself among them, which the display form gives whole."""
        fake_controller.add_environment(ENV, repo="example/RecipeBox", status="running")
        fake_controller.set_folders(ENV, ["/work", "/srv/shared", "RecipeBox"], "/work")

        assert folders.read(ENV) == ["/work", "/srv/shared", "/work/RecipeBox"]

    def test_the_configured_folder_is_put_first_where_the_read_leaves_it_out(
        self, folders: EnvironmentFolders, fake_controller: ServedFakeController
    ) -> None:
        fake_controller.add_environment(ENV, repo="example/RecipeBox", status="running")
        fake_controller.set_folders(ENV, ["RecipeBoxSpecs"], "RecipeBox")

        assert folders.read(ENV) == ["/work/RecipeBox", "/work/RecipeBoxSpecs"]

    def test_a_read_finding_none_gives_the_configured_folder_alone(
        self, folders: EnvironmentFolders, fake_controller: ServedFakeController
    ) -> None:
        """The pick is then taken at once (F176.6)."""
        fake_controller.add_environment(ENV, repo="example/RecipeBox", status="running")
        fake_controller.set_folders(ENV, [], "RecipeBox")

        assert folders.read(ENV) == ["/work/RecipeBox"]

    def test_the_configured_folder_among_them_stays_where_kubecoder_puts_it(
        self, folders: EnvironmentFolders, fake_controller: ServedFakeController
    ) -> None:
        fake_controller.add_environment(ENV, repo="example/RecipeBox", status="running")
        fake_controller.set_folders(ENV, ["RecipeBoxSpecs", "RecipeBox"], "RecipeBox")

        assert folders.read(ENV) == ["/work/RecipeBoxSpecs", "/work/RecipeBox"]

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

        assert read == ["/work/RecipeBox", "/work/RecipeBoxSpecs"]
        assert fake_controller.environment(ENV).status == status
        assert not any(call.startswith("POST ") for call in fake_controller.calls)

    def test_one_whose_worker_does_not_answer_answers_its_folders(
        self, folders: EnvironmentFolders, fake_controller: ServedFakeController
    ) -> None:
        """The read calls no worker."""
        fake_controller.add_environment(ENV, repo="example/RecipeBox", status="running")
        fake_controller.unreachable(ENV)

        assert folders.read(ENV) == ["/work/RecipeBox"]

    @pytest.mark.parametrize("unreadable", [False, True])
    def test_one_the_controller_does_not_have_is_its_not_found(
        self,
        folders: EnvironmentFolders,
        fake_controller: ServedFakeController,
        unreadable: bool,
    ) -> None:
        """One whose record does not read as one that is not there."""
        if unreadable:
            fake_controller.add_environment(ENV, status="running")
            fake_controller.unreadable(ENV)

        with pytest.raises(ControllerProblem) as refused:
            folders.read(ENV)

        assert refused.value.problem_type is ControllerProblemType.NOT_FOUND
        assert refused.value.title == f"environment {ENV!r} not found"

    def test_while_the_controller_does_not_answer_there_is_no_answer(
        self, folders: EnvironmentFolders, fake_controller: ServedFakeController
    ) -> None:
        fake_controller.add_environment(ENV, status="running")
        fake_controller.outage()

        with pytest.raises(ControllerUnreachable):
            folders.read(ENV)
