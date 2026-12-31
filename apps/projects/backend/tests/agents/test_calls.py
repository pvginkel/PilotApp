"""The calls of Agents that the rest of the app makes, against the fake controller over
real HTTP: each on a file as KubeCoder's own route has it, in a stopped environment
too, and KubeCoder's refusals and its silence as they are."""

import hashlib
from collections.abc import Callable
from typing import Any

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.calls import GONE, Agents, FileContent, ToldEnvironment
from app.agents.models import EVENTS
from app.services.container import ServiceContainer
from app.services.controller_outage import ControllerOutage
from app.services.controller_problems import (
    ControllerProblem,
    ControllerProblemType,
    ControllerUnreachable,
)
from app.services.controller_transport import FILE_SIZE_CAP
from tests.support.controller_answers import ENV
from tests.support.environments import environment_row, reported_environment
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


class TestAnEnvironment:
    """The calls on an environment as it is, each in transactions of its own."""

    @pytest.fixture
    def agents(
        self, container: ServiceContainer, controller_client: ControllerClient
    ) -> Agents:
        return container.agents()

    def test_one_that_agents_has_is_answered_without_kubecoder(
        self, agents: Agents, session: Session, fake_controller: ServedFakeController
    ) -> None:
        reported_environment(session, ENV)

        answer = agents.environment(ENV)

        assert answer.environment == ToldEnvironment(
            id=ENV, name=ENV.title(), repo=None, state="running"
        )
        assert agents.known_environment(ENV) == answer
        assert fake_controller.calls == []

    def test_one_that_it_has_not_is_asked_for_once_and_told_of(
        self, agents: Agents, session: Session, fake_controller: ServedFakeController
    ) -> None:
        """The answer's number is its first event's, so the event finds nothing to
        change."""
        fake_controller.add_environment(ENV, name="Alpha", status="starting")
        assert agents.known_environment(ENV) is None

        answer = agents.environment(ENV)

        assert answer.environment == ToldEnvironment(
            id=ENV, name="Alpha", repo="example/Example", state="starting"
        )
        [told] = session.execute(select(EVENTS.table.c.id, EVENTS.table.c.data)).all()
        assert (told.id, told.data) == (
            answer.as_of,
            answer.environment.model_dump(mode="json"),
        )
        assert agents.environment(ENV) == answer
        assert fake_controller.calls == [f"GET /environments/{ENV}"]

    @pytest.mark.parametrize("known", [False, True])
    def test_one_that_kubecoder_has_not_is_its_refusal(
        self, agents: Agents, session: Session, known: bool
    ) -> None:
        if known:
            reported_environment(session, ENV).last_state = GONE
            session.flush()

        with pytest.raises(ControllerProblem) as refused:
            agents.environment(ENV)

        assert refused.value.problem_type is ControllerProblemType.NOT_FOUND
        answer = agents.known_environment(ENV)
        assert (answer is not None and answer.environment.state == GONE) is known

    def test_kubecoders_silence_is_no_answer(
        self, agents: Agents, fake_controller: ServedFakeController
    ) -> None:
        fake_controller.outage()

        with pytest.raises(ControllerUnreachable):
            agents.environment(ENV)

        assert agents.known_environment(ENV) is None

    def test_one_is_put_there_that_kubecoder_was_never_asked_for(
        self, agents: Agents, session: Session, fake_controller: ServedFakeController
    ) -> None:
        """For the testing endpoints and the dev seed."""
        answer = agents.put_environment(ENV, "Alpha")

        assert answer.environment == ToldEnvironment(
            id=ENV, name="Alpha", repo=None, state=None
        )
        row = environment_row(session, ENV)
        assert row is not None
        assert (row.exempt, row.pooled, row.server_created_at) == (False, False, None)
        assert fake_controller.calls == []

    @pytest.mark.parametrize("reported", [False, True])
    def test_so_is_one_of_pilots_own_though_the_stream_told_of_it_first(
        self, agents: Agents, session: Session, reported: bool
    ) -> None:
        if reported:
            reported_environment(session, ENV, started=False)

        answer = agents.put_environment(ENV, "pilot-store", own_from="example/Store")

        assert (answer.environment.name, answer.environment.repo) == (
            "pilot-store",
            "example/Store",
        )
        row = environment_row(session, ENV)
        assert row is not None
        assert (row.exempt, row.pooled) == (True, False)
        assert row.server_created_at is not None
        assert row.last_state == ("running" if reported else None)
