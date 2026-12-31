"""The calls of Agents that the rest of the app makes, against the fake controller over
real HTTP: each on a file as KubeCoder's own route has it, in a stopped environment
too, and KubeCoder's refusals and its silence as they are."""

import hashlib
from collections.abc import Callable
from typing import Any

import pytest

from app.agents.calls import Agents, FileContent
from app.services.container import ServiceContainer
from app.services.controller_outage import ControllerOutage
from app.services.controller_problems import (
    ControllerProblem,
    ControllerProblemType,
    ControllerUnreachable,
)
from app.services.controller_transport import FILE_SIZE_CAP
from tests.support.controller_answers import ENV
from tests.support.fake_controller import ControllerClient, ServedFakeController

FOLDER = "/work/Example/docs"

PATH = f"{FOLDER}/plan.md"

TEXT = "# The plan, in wörds\n".encode()

SHA256 = hashlib.sha256(TEXT).hexdigest()

_CALLS: dict[str, Callable[[Agents, str, str], Any]] = {
    "read": lambda agents, env_id, path: agents.read_file(env_id, path),
    "write": lambda agents, env_id, path: agents.write_file(env_id, path, TEXT),
    "delete": lambda agents, env_id, path: agents.delete_file(env_id, path),
    "list": lambda agents, env_id, path: agents.list_folder_files(env_id, path),
    "check": lambda agents, env_id, path: agents.check_folder(env_id, path),
}
"""Every call on a file or a folder, by what it does."""

every_call = pytest.mark.parametrize("call", _CALLS.values(), ids=_CALLS.keys())


class TestAgentsFiles:
    @pytest.fixture
    def agents(
        self,
        container: ServiceContainer,
        controller_client: ControllerClient,
        fake_controller: ServedFakeController,
    ) -> Agents:
        """The container's, its KubeCoder ``fake_controller``, where ``ENV`` is
        stopped and holds `PATH`."""
        fake_controller.add_environment(ENV, status="stopped")
        fake_controller.put_file(ENV, PATH, TEXT)
        return container.agents()

    def test_a_file_is_read_whole(self, agents: Agents) -> None:
        assert agents.read_file(ENV, PATH) == FileContent(TEXT, SHA256)

    def test_a_file_is_written_whole_with_the_folders_it_needs(
        self, agents: Agents, fake_controller: ServedFakeController
    ) -> None:
        path = "/work/Example/new/folder/plan.md"

        assert agents.write_file(ENV, path, TEXT) == SHA256
        assert agents.write_file(ENV, PATH, b"") == hashlib.sha256(b"").hexdigest()

        assert fake_controller.file_text(ENV, path) == TEXT.decode()
        assert fake_controller.file_text(ENV, PATH) == ""

    def test_a_file_is_deleted_and_one_that_is_not_there_already_is(
        self, agents: Agents, fake_controller: ServedFakeController
    ) -> None:
        agents.delete_file(ENV, PATH)
        agents.delete_file(ENV, PATH)
        agents.delete_file("no-such-environment", PATH)

        assert fake_controller.file_text(ENV, PATH) is None

    def test_a_folders_files_are_listed_its_subfolders_too(
        self, agents: Agents, fake_controller: ServedFakeController
    ) -> None:
        fake_controller.put_file(ENV, f"{FOLDER}/survey/north.md", b"")
        fake_controller.put_file(ENV, "/work/Example/README.md", b"")

        assert agents.list_folder_files(ENV, FOLDER) == [
            PATH,
            f"{FOLDER}/survey/north.md",
        ]

    def test_a_folder_that_is_there_is_told_from_a_file_and_from_nothing(
        self, agents: Agents
    ) -> None:
        agents.check_folder(ENV, FOLDER)

        with pytest.raises(ControllerProblem) as file:
            agents.check_folder(ENV, PATH)
        with pytest.raises(ControllerProblem) as nothing:
            agents.check_folder(ENV, "/work/Elsewhere")

        assert file.value.problem_type is ControllerProblemType.NOT_A_DIRECTORY
        assert nothing.value.problem_type is ControllerProblemType.NOT_FOUND

    @every_call
    def test_a_path_outside_work_is_refused_in_kubecoders_words(
        self,
        agents: Agents,
        controller_client: ControllerClient,
        controller_outage: ControllerOutage,
        call: Callable[[Any, str, str], Any],
    ) -> None:
        with pytest.raises(ControllerProblem) as refused:
            call(agents, ENV, "/etc/passwd")
        with pytest.raises(ControllerProblem) as own:
            call(controller_client.environments, ENV, "/etc/passwd")

        assert refused.value.problem_type is ControllerProblemType.PATH_OUTSIDE_WORK
        assert refused.value.message == own.value.message
        assert not controller_outage.holds

    @pytest.mark.parametrize("call", ["write", "delete"])
    def test_a_file_of_an_environment_that_comes_up_is_refused_as_a_conflict(
        self, agents: Agents, fake_controller: ServedFakeController, call: str
    ) -> None:
        fake_controller.set_status(ENV, "starting")

        with pytest.raises(ControllerProblem) as refused:
            _CALLS[call](agents, ENV, PATH)

        assert refused.value.problem_type is ControllerProblemType.CONFLICT
        assert fake_controller.file_text(ENV, PATH) == TEXT.decode()

    def test_a_file_over_the_cap_is_refused_as_too_large(
        self, agents: Agents, fake_controller: ServedFakeController
    ) -> None:
        large = b"x" * (FILE_SIZE_CAP + 1)
        fake_controller.put_file(ENV, "/work/large.bin", large)

        with pytest.raises(ControllerProblem) as read:
            agents.read_file(ENV, "/work/large.bin")
        with pytest.raises(ControllerProblem) as written:
            agents.write_file(ENV, PATH, large)

        for refused in (read, written):
            assert refused.value.problem_type is ControllerProblemType.FILE_TOO_LARGE

    @every_call
    def test_kubecoders_silence_is_no_answer_with_the_outage_on(
        self,
        agents: Agents,
        fake_controller: ServedFakeController,
        controller_outage: ControllerOutage,
        call: Callable[[Agents, str, str], Any],
    ) -> None:
        fake_controller.outage()

        with pytest.raises(ControllerUnreachable):
            call(agents, ENV, PATH)

        assert controller_outage.holds
