"""The calls of Agents that the rest of the app makes, against the fake controller over
real HTTP: each on a file as KubeCoder's own route has it, in a stopped environment
too, and KubeCoder's refusals and its silence as they are."""

import hashlib
import uuid
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

import pytest
from flask import Flask
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.calls import (
    DELETED,
    GONE,
    UNANSWERED,
    Agents,
    EnvironmentAnswer,
    EnvironmentLease,
    FileContent,
    LeaseStrength,
    ListedLease,
    PersonStartFailed,
    StreamedEnvironment,
    StreamedSession,
    ToldEnvironment,
)
from app.agents.controller_shapes import ControllerEnvironment, ReportedSession
from app.agents.models import EVENTS, Environment
from app.database import scoped_session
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
from tests.support.locks import in_thread
from tests.support.supervisor import wait_until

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


def _lease(
    held_for: str,
    *,
    env_id: str | None = ENV,
    hour: int = 9,
    strength: LeaseStrength = LeaseStrength.KEPT_RUNNING,
    repo: str | None = None,
) -> ListedLease:
    return ListedLease(
        id=uuid.uuid4(),
        held_for=held_for,
        reason=f"The reason of {held_for}",
        strength=strength,
        since=datetime(2026, 12, 9, hour, tzinfo=UTC),
        environment_id=env_id,
        repo=repo,
    )


def _on_it(holder: str, lease: ListedLease) -> EnvironmentLease:
    """What an answer on the environment has of the lease."""
    return EnvironmentLease(
        holder, lease.held_for, lease.reason, lease.strength, lease.since
    )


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

    def test_its_answer_has_the_leases_on_it_whoever_holds_them(
        self, agents: Agents, session: Session
    ) -> None:
        """Each as its holder's last list has it, the one placed first first."""
        reported_environment(session, ENV)
        reported_environment(session, "env-b")
        assert agents.environment(ENV).leases == ()
        ours, elsewhere = _lease("work/1", hour=11), _lease("work/2", env_id="env-b")
        waits = _lease("work/3", env_id=None, repo="example/Example")
        agents.take_leases("garden", 1, [ours, elsewhere, waits])
        theirs = _lease("window/1", hour=10, strength=LeaseStrength.RESERVED)
        agents.take_leases("code", 1, [theirs])

        answer = agents.environment(ENV)

        assert answer.leases == (_on_it("code", theirs), _on_it("garden", ours))
        assert agents.known_environment(ENV) == answer
        agents.take_leases("garden", 2, [])
        assert agents.environment(ENV).leases == (_on_it("code", theirs),)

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

    def test_kubecoder_is_asked_afresh_for_one_that_agents_has(
        self, agents: Agents, session: Session, fake_controller: ServedFakeController
    ) -> None:
        """What a report of it says may be older than what the stream told of since, so
        the row is left as it is."""
        reported_environment(session, ENV, started=False)
        fake_controller.add_environment(ENV, name="Renamed", status="stopped")

        answer = agents.environment(ENV, afresh=True)

        assert (answer.environment.name, answer.environment.state) == (
            ENV.title(),
            "running",
        )
        assert fake_controller.calls == [f"GET /environments/{ENV}"]

    def test_one_that_kubecoder_has_not_is_its_refusal_afresh_whoever_has_it(
        self, agents: Agents, session: Session
    ) -> None:
        reported_environment(session, ENV)

        with pytest.raises(ControllerProblem) as refused:
            agents.environment(ENV, afresh=True)

        assert refused.value.problem_type is ControllerProblemType.NOT_FOUND


class TestAFirstReport:
    def test_one_whose_row_another_has_locked_is_answered(
        self,
        committed_app: Flask,
        committed_controller_client: ControllerClient,
        fake_controller: ServedFakeController,
    ) -> None:
        """A row that is there is left unlocked, so an ask waits for no start that is
        taking the environment."""
        container: ServiceContainer = committed_app.container
        with scoped_session(container) as db:
            reported_environment(db, ENV, started=False)
        fake_controller.add_environment(ENV, name="Renamed", status="stopped")

        with scoped_session(container) as db:
            db.scalars(select(Environment).with_for_update()).one()

            answer = in_thread(
                lambda: container.agents().environment(ENV, afresh=True)
            ).result()

        assert answer.environment.name == ENV.title()


class TestSettling:
    """The wait for an environment that comes up again, or goes, under a turn."""

    @pytest.fixture
    def agents(
        self, container: ServiceContainer, controller_client: ControllerClient
    ) -> Agents:
        return container.agents()

    def test_at_once_it_is_as_kubecoder_has_it_which_agents_need_not_know_yet(
        self, agents: Agents, session: Session, fake_controller: ServedFakeController
    ) -> None:
        reported_environment(session, ENV)
        fake_controller.add_environment(ENV, name="Alpha", status="starting")
        known = agents.known_environment(ENV)

        answer = agents.settling_environment(ENV, 0)

        assert answer.environment == ToldEnvironment(
            id=ENV, name="Alpha", repo="example/Example", state="starting"
        )
        # The event that tells Agents' followers of it is still to come.
        assert known is not None and answer.as_of == known.as_of
        assert agents.known_environment(ENV) == known
        assert fake_controller.calls == [f"GET /environments/{ENV}"]

    def test_an_event_that_comes_during_the_wait_is_newer_than_the_answer(
        self,
        agents: Agents,
        session: Session,
        container: ServiceContainer,
        fake_controller: ServedFakeController,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """A copy that has taken the answer takes that event too."""
        fake_controller.add_environment(ENV, name="Alpha", status="starting")
        client = container.controller_environments()
        read = client.get_environment

        def told_meanwhile(env_id: str, **wait: Any) -> ControllerEnvironment:
            report: ControllerEnvironment = read(env_id, **wait)
            agents.put_environment(env_id, "Renamed since")
            return report

        monkeypatch.setattr(client, "get_environment", told_meanwhile)

        answer = agents.settling_environment(ENV, 1)

        [told] = session.scalars(select(EVENTS.table.c.id)).all()
        assert told > answer.as_of

    def test_it_has_the_leases_as_they_are_at_the_waits_end(
        self,
        agents: Agents,
        session: Session,
        container: ServiceContainer,
        fake_controller: ServedFakeController,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        reported_environment(session, ENV)
        fake_controller.add_environment(ENV, status="starting")
        client = container.controller_environments()
        read = client.get_environment
        lease = _lease("work/1")

        def leased_meanwhile(env_id: str, **wait: Any) -> ControllerEnvironment:
            report: ControllerEnvironment = read(env_id, **wait)
            agents.take_leases("garden", 1, [lease])
            return report

        monkeypatch.setattr(client, "get_environment", leased_meanwhile)

        answer = agents.settling_environment(ENV, 1)

        assert answer.leases == (_on_it("garden", lease),)

    def test_with_a_time_it_waits_until_it_has_come_to_rest(
        self, agents: Agents, fake_controller: ServedFakeController
    ) -> None:
        fake_controller.add_environment(ENV, status="starting")
        fake_controller.settle_starts(ENV, None)
        waiting = in_thread(lambda: agents.settling_environment(ENV, 30_000))
        wait_until(lambda: len(fake_controller.calls) == 1, "the wait")

        fake_controller.set_status(ENV, "running")

        assert waiting.result().environment.state == "running"
        [call] = fake_controller.calls
        assert "wait=settled" in call and "waitMs=30000" in call

    def test_one_that_kubecoder_has_not_is_its_refusal(self, agents: Agents) -> None:
        with pytest.raises(ControllerProblem) as refused:
            agents.settling_environment(ENV, 0)

        assert refused.value.problem_type is ControllerProblemType.NOT_FOUND


class TestLastSaid:
    """What the fleet's stream last said, for the relay's watchdog."""

    def test_it_has_the_status_the_restarts_and_the_sessions(
        self,
        container: ServiceContainer,
        controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        fake_controller.add_environment(ENV, status="running")
        environment = controller_client.environments.get_environment(ENV)
        fleet = container.fleet_consumer()
        monkeypatch.setitem(fleet._environments, ENV, environment)
        monkeypatch.setitem(
            fleet._sessions,
            ENV,
            (
                ReportedSession(
                    name="claude-1", title="", state="running", mode="", working=True
                ),
            ),
        )

        said = container.agents().last_said(ENV)

        assert said == StreamedEnvironment(
            "running", 0, (StreamedSession("claude-1", True),)
        )

    def test_it_has_nothing_of_one_that_the_stream_never_gave(
        self, container: ServiceContainer
    ) -> None:
        """Nor of any while it is down."""
        assert container.agents().last_said("env-x") == StreamedEnvironment()


_ACTS: dict[str, Callable[[Agents], EnvironmentAnswer | None]] = {
    "stop": lambda agents: agents.stop_environment(ENV),
    "kill": lambda agents: agents.kill_environment(ENV),
    "rename": lambda agents: agents.rename_environment(ENV, "Beta"),
    "restart": lambda agents: agents.restart_environment(ENV),
}


class TestActs:
    """A person's acts, each answered with the environment as Agents has it."""

    @pytest.fixture
    def agents(
        self, container: ServiceContainer, controller_client: ControllerClient
    ) -> Agents:
        return container.agents()

    @pytest.mark.parametrize("act", _ACTS.values(), ids=_ACTS)
    def test_one_made_again_answers_alike_and_makes_no_second_row(
        self,
        agents: Agents,
        session: Session,
        fake_controller: ServedFakeController,
        act: Callable[[Agents], EnvironmentAnswer | None],
    ) -> None:
        """The answer to the first got lost, say. The row is the first report's."""
        fake_controller.add_environment(ENV, name="Alpha", status="running")
        fake_controller.settle_starts(ENV, "running")

        first = act(agents)
        second = act(agents)

        assert first is not None and first.environment.id == ENV
        assert second == first
        assert len(session.scalars(select(EVENTS.table.c.id)).all()) == 1

    def test_a_delete_is_done_however_often_it_is_asked(
        self, agents: Agents, session: Session, fake_controller: ServedFakeController
    ) -> None:
        fake_controller.add_environment(ENV, status="stopped")
        assert agents.delete_environment(ENV) is None

        reported_environment(session, ENV)
        answer = agents.delete_environment(ENV)

        assert answer == agents.known_environment(ENV)

    def test_a_create_is_answered_with_what_it_made(
        self, agents: Agents, session: Session
    ) -> None:
        answer = agents.create_environment("example/RecipeBox")

        assert (answer.environment.repo, answer.environment.state) == (
            "example/RecipeBox",
            "provisioning",
        )
        row = environment_row(session, answer.environment.id)
        assert row is not None
        assert (row.pooled, row.server_created_at) == (False, None)


class TestAStartForAPerson:
    """The start itself is `PersonStart`'s."""

    @pytest.fixture
    def agents(
        self, committed_app: Flask, committed_controller_client: ControllerClient
    ) -> Agents:
        return committed_app.container.agents()

    def test_it_is_answered_with_the_environment(
        self, agents: Agents, fake_controller: ServedFakeController
    ) -> None:
        fake_controller.add_environment(ENV, name="Alpha", status="running")

        answer = agents.start_for_person(ENV)

        assert (answer.start.env_id, answer.start.state) == (ENV, "running")
        assert answer.environment == agents.known_environment(ENV)

    def test_one_of_an_environment_that_kubecoder_has_not_has_none(
        self, agents: Agents
    ) -> None:
        answer = agents.start_for_person(ENV)

        assert (answer.start.state, answer.start.reason) == ("failed", DELETED)
        assert answer.environment is None

    def test_one_that_is_waited_for_ends_with_the_environment_up(
        self, agents: Agents, fake_controller: ServedFakeController
    ) -> None:
        fake_controller.add_environment(ENV, status="stopped")

        agents.bring_up_for_person(ENV)
        answer = agents.bring_up_for_person(ENV)

        assert answer == agents.known_environment(ENV)
        assert fake_controller.environment(ENV).status == "running"

    def test_one_that_fails_says_so_in_the_controllers_words(
        self, agents: Agents, fake_controller: ServedFakeController
    ) -> None:
        fake_controller.add_environment(ENV, status="stopped")
        fake_controller.capped()

        with pytest.raises(PersonStartFailed, match="at its environment limit"):
            agents.bring_up_for_person(ENV)

    def test_kubecoders_silence_is_no_answer_to_whoever_waits(
        self, agents: Agents, fake_controller: ServedFakeController
    ) -> None:
        fake_controller.outage()

        with pytest.raises(ControllerUnreachable):
            agents.bring_up_for_person(ENV)
        assert agents.start_for_person(ENV).start.reason == UNANSWERED
