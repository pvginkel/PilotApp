"""Pilot's start of an environment for a person: the picker's pick and the
Environments popup's Start and Retry (F183.1, F183.3 to F183.5, F183.7; DB
683).

The rules that protect the most: a start under way is joined, never made
twice, and one the fleet has coming up already is waited on
(`TestOneStartPerEnvironment`); every ask stamps its moment and none takes a
claim (`TestEveryPickCounts`); a failure says the controller's words alone
(`TestTheControllersWords`); and the room made for it never stops one a
person is in now or a Session of Pilot's holds (`TestTheRoom`)."""

from datetime import UTC, datetime, timedelta

import pytest
from flask import Flask
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.database import scoped_session
from app.models import Session as AgentSession
from app.models.reference import SessionState
from app.services.container import ServiceContainer
from app.services.controller_client import ControllerClient, EnvironmentStatus
from app.services.environment_person_start import (
    DELETED,
    FAILED,
    UNANSWERED,
    ForPerson,
    PersonStart,
    PersonStartFailed,
    StartUnderWay,
)
from app.services.environment_service import EnvironmentService
from app.services.fake_controller import FakeController, Issue
from tests.support.environments import (
    ENV,
    NO_CLAIM,
    STOP_AFTER,
    agent_session,
    claim_of,
    committed_column,
    environment_row,
    idle_pool_environment,
    invented_project,
    reported_environment,
)
from tests.support.fake_controller import ServedFakeController
from tests.support.locks import in_thread
from tests.support.supervisor import WAIT_SECONDS, listening, wait_until

START = f"POST /environments/{ENV}/start"
CAP = "node example-node is at its environment limit"
OTHER = "env-b"
OLDER = "yours-older"
NEWER = "yours-newer"
"""Two environments of the operator's, last used by KubeCoder in that order."""
ROOM_LOGGER = "app.services.environment_room"
ERROR = "The environment's pod cannot start"


def _person_start(container: ServiceContainer) -> PersonStart:
    return PersonStart(
        container=container,
        environment_service=container.environment_service(),
        outage=container.controller_outage(),
    )


def _starts(fake: FakeController) -> list[str]:
    return [call for call in fake.calls if call == START]


def _waiting(fake: FakeController) -> None:
    """Wait until the start waits on the environment's bring-up."""
    wait_until(
        lambda: any(
            call.startswith(f"GET /environments/{ENV}?wait=") for call in fake.calls
        ),
        "waiting on the bring-up",
    )


def _failure(start: StartUnderWay) -> PersonStartFailed:
    with pytest.raises(PersonStartFailed) as raised:
        start.ended(WAIT_SECONDS)
    return raised.value


def _hours_ago(hours: float) -> datetime:
    return datetime.now(UTC).replace(microsecond=0) - timedelta(hours=hours)


class TestTheStart:
    """Each caller's start: a pick learns its end, the popup's Start and
    Retry that KubeCoder accepted it."""

    def test_a_pick_of_one_stopped_learns_it_running(
        self,
        committed_app: Flask,
        committed_controller_client: ControllerClient,
        fake_controller: ServedFakeController,
    ) -> None:
        fake_controller.add_environment(ENV, status="stopped")

        ended = _person_start(committed_app.container).start(ENV).ended(WAIT_SECONDS)

        assert ended.status == "running"
        assert _starts(fake_controller) == [START]

    def test_a_pick_of_one_running_answers_at_once(
        self,
        committed_app: Flask,
        committed_controller_client: ControllerClient,
        fake_controller: ServedFakeController,
    ) -> None:
        fake_controller.add_environment(ENV, status="running")
        pod = fake_controller.environment(ENV).pod_started_at

        ended = _person_start(committed_app.container).start(ENV).ended(WAIT_SECONDS)

        assert ended.status == "running"
        assert ended.pod is not None and ended.pod.started_at == pod

    def test_the_popups_start_learns_only_that_kubecoder_accepted_it(
        self,
        committed_app: Flask,
        committed_controller_client: ControllerClient,
        fake_controller: ServedFakeController,
    ) -> None:
        fake_controller.add_environment(ENV, status="stopped")
        fake_controller.settle_starts(ENV, None)

        start = _person_start(committed_app.container).start(ENV)
        start.accepted(WAIT_SECONDS)

        with pytest.raises(TimeoutError):
            start.ended(0.2)
        fake_controller.set_status(ENV, "running")
        assert start.ended(WAIT_SECONDS).status == "running"

    def test_the_popups_retry_starts_one_in_error_again(
        self,
        committed_app: Flask,
        committed_controller_client: ControllerClient,
        fake_controller: ServedFakeController,
    ) -> None:
        fake_controller.add_environment(ENV, status="error")
        fake_controller.add_issue(ENV, {"severity": "error", "title": ERROR})

        start = _person_start(committed_app.container).start(ENV)
        start.accepted(WAIT_SECONDS)

        ended = start.ended(WAIT_SECONDS)
        assert (ended.status, ended.issues) == ("running", [])
        assert _starts(fake_controller) == [START]


class TestOneStartPerEnvironment:
    """A start asked while one is under way joins it, and it carries on with
    nobody waiting (F183.1)."""

    def test_a_start_asked_while_one_is_under_way_joins_it(
        self,
        committed_app: Flask,
        committed_controller_client: ControllerClient,
        fake_controller: ServedFakeController,
    ) -> None:
        fake_controller.add_environment(ENV, status="stopped")
        fake_controller.settle_starts(ENV, None)
        person_start = _person_start(committed_app.container)
        first = person_start.start(ENV)
        _waiting(fake_controller)

        second = person_start.start(ENV)
        fake_controller.set_status(ENV, "running")

        assert second is first
        assert second.ended(WAIT_SECONDS).status == "running"
        assert _starts(fake_controller) == [START]

    def test_every_ask_in_the_process_reaches_one_start(
        self,
        committed_app: Flask,
        committed_controller_client: ControllerClient,
        fake_controller: ServedFakeController,
    ) -> None:
        """The container's, which each request that asks reaches."""
        container = committed_app.container
        fake_controller.add_environment(ENV, status="stopped")
        fake_controller.settle_starts(ENV, None)
        first = container.environment_person_start().start(ENV)
        _waiting(fake_controller)

        second = container.environment_person_start().start(ENV)
        fake_controller.set_status(ENV, "running")

        assert second is first
        assert second.ended(WAIT_SECONDS).status == "running"

    def test_every_asker_learns_the_same_failure(
        self,
        committed_app: Flask,
        committed_controller_client: ControllerClient,
        fake_controller: ServedFakeController,
    ) -> None:
        fake_controller.add_environment(ENV, status="stopped")
        fake_controller.settle_starts(ENV, None)
        person_start = _person_start(committed_app.container)
        first = person_start.start(ENV)
        _waiting(fake_controller)
        second = person_start.start(ENV)

        fake_controller.add_issue(ENV, {"severity": "error", "title": ERROR})
        fake_controller.set_status(ENV, "error")

        assert _failure(first) is _failure(second)
        assert _failure(second).reason == ERROR

    def test_it_carries_on_once_its_asker_has_gone(
        self,
        committed_app: Flask,
        committed_controller_client: ControllerClient,
        fake_controller: ServedFakeController,
    ) -> None:
        """The asker's thread ends at once, as a request whose screen was
        left does; the start ends on its own."""
        fake_controller.add_environment(ENV, status="stopped")
        fake_controller.settle_starts(ENV, None)
        person_start = _person_start(committed_app.container)
        asker = in_thread(lambda: person_start.start(ENV))
        start = asker.result()
        _waiting(fake_controller)

        fake_controller.set_status(ENV, "running")

        assert start.ended(WAIT_SECONDS).status == "running"

    def test_one_coming_up_already_is_waited_on_and_not_started_again(
        self,
        committed_app: Flask,
        committed_controller_client: ControllerClient,
        fake_controller: ServedFakeController,
    ) -> None:
        """Started elsewhere, or by a start a restart of Pilot's cut short:
        the restarted server's start, under way nowhere, waits on the
        bring-up KubeCoder has under way."""
        fake_controller.add_environment(ENV, status="stopped")
        fake_controller.settle_starts(ENV, None)
        cut_short = _person_start(committed_app.container).start(ENV)
        _waiting(fake_controller)

        start = _person_start(committed_app.container).start(ENV)
        start.accepted(WAIT_SECONDS)
        fake_controller.set_status(ENV, "running")

        assert start is not cut_short
        assert start.ended(WAIT_SECONDS).status == "running"
        assert _starts(fake_controller) == [START]

    def test_an_ask_after_its_end_starts_it_anew(
        self,
        committed_app: Flask,
        committed_controller_client: ControllerClient,
        fake_controller: ServedFakeController,
    ) -> None:
        fake_controller.add_environment(ENV, status="stopped")
        fake_controller.settle_starts(ENV, "error")
        person_start = _person_start(committed_app.container)
        failed = person_start.start(ENV)
        _failure(failed)
        fake_controller.settle_starts(ENV, "running")

        again = person_start.start(ENV)

        assert again is not failed
        assert again.ended(WAIT_SECONDS).status == "running"
        assert _starts(fake_controller) == [START, START]


class TestEveryPickCounts:
    """Each ask stamps `started_for_person_at` with its moment, whether the
    environment was stopped or found running, and takes no claim (DB 683,
    233)."""

    @pytest.mark.parametrize("status", ["stopped", "running"])
    def test_each_ask_stamps_its_moment_and_takes_no_claim(
        self,
        committed_app: Flask,
        committed_controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        status: EnvironmentStatus,
    ) -> None:
        """Pilot never touched it before: the stamp writes its row."""
        container = committed_app.container
        fake_controller.add_environment(ENV, name="Alpha", status=status)
        before = datetime.now(UTC)

        _person_start(container).start(ENV).ended(WAIT_SECONDS)

        with scoped_session(container) as db:
            row = environment_row(db)
            assert row is not None and row.name == "Alpha"
            assert row.started_for_person_at is not None
            assert before <= row.started_for_person_at <= datetime.now(UTC)
            assert claim_of(row) == NO_CLAIM

    def test_a_claim_of_pilots_there_is_left_as_it_was(
        self,
        committed_app: Flask,
        committed_controller_client: ControllerClient,
        fake_controller: ServedFakeController,
    ) -> None:
        container = committed_app.container
        fake_controller.add_environment(ENV, status="running")
        pod = fake_controller.environment(ENV).pod_started_at
        due = datetime.now(UTC) + STOP_AFTER
        with scoped_session(container) as db:
            claim = claim_of(reported_environment(db, pod=pod, due=due))

        _person_start(container).start(ENV).ended(WAIT_SECONDS)

        with scoped_session(container) as db:
            assert claim_of(environment_row(db)) == claim

    def test_a_join_stamps_its_own_moment_committed_while_the_start_is_under_way(
        self,
        committed_app: Flask,
        committed_controller_client: ControllerClient,
        fake_controller: ServedFakeController,
    ) -> None:
        container = committed_app.container
        fake_controller.add_environment(ENV, status="stopped")
        fake_controller.settle_starts(ENV, None)
        person_start = _person_start(container)
        start = person_start.start(ENV)
        _waiting(fake_controller)
        first = committed_column(container, "started_for_person_at")

        person_start.start(ENV)

        joined = committed_column(container, "started_for_person_at")
        assert first is not None and joined > first
        fake_controller.set_status(ENV, "running")
        start.ended(WAIT_SECONDS)

    def test_it_makes_no_session_and_takes_no_slot(
        self,
        committed_app: Flask,
        committed_controller_client: ControllerClient,
        fake_controller: ServedFakeController,
    ) -> None:
        """Every slot is taken: the start waits behind none, and moves no
        count (F183.2)."""
        container = committed_app.container
        slots = container.app_config().work_parallelism_max
        with scoped_session(container) as db:
            project = invented_project(db)
            for index in range(slots):
                env_id = f"busy-{index}"
                reported_environment(db, env_id, started=False)
                agent_session(db, project, SessionState.RUNNING, env_id)
        told: list[None] = []
        container.work_slots().subscribe(lambda: told.append(None))
        fake_controller.add_environment(ENV, status="stopped")

        ended = _person_start(container).start(ENV).ended(WAIT_SECONDS)

        assert ended.status == "running"
        assert told == []
        with scoped_session(container) as db:
            assert db.scalar(select(func.count()).select_from(AgentSession)) == slots


class TestTheControllersWords:
    """A failed start says the controller's reason alone, and waits on
    nobody; the environment's error stays KubeCoder's (F183.4)."""

    def test_one_that_settles_in_error_says_its_newest_error_issues_title(
        self,
        committed_app: Flask,
        committed_controller_client: ControllerClient,
        fake_controller: ServedFakeController,
    ) -> None:
        fake_controller.add_environment(ENV, status="stopped")
        fake_controller.settle_starts(ENV, None)
        start = _person_start(committed_app.container).start(ENV)
        _waiting(fake_controller)
        issues: list[Issue] = [
            {"severity": "error", "title": "An older error"},
            {"severity": "error", "title": ERROR},
            {"severity": "warning", "title": "A warning since"},
        ]
        for issue in issues:
            fake_controller.add_issue(ENV, issue)

        fake_controller.set_status(ENV, "error")

        failure = _failure(start)
        assert (failure.reason, failure.status) == (ERROR, "error")
        assert fake_controller.environment(ENV).status == "error"
        assert [call for call in fake_controller.calls if "/stop" in call] == []

    def test_one_that_settles_in_error_with_no_error_issue_says_failed(
        self,
        committed_app: Flask,
        committed_controller_client: ControllerClient,
        fake_controller: ServedFakeController,
    ) -> None:
        fake_controller.add_environment(ENV, status="stopped")
        fake_controller.settle_starts(ENV, "error")

        failure = _failure(_person_start(committed_app.container).start(ENV))

        assert (failure.reason, failure.status) == (FAILED, "error")

    def test_one_stopped_meanwhile_says_failed_with_its_status(
        self,
        committed_app: Flask,
        committed_controller_client: ControllerClient,
        fake_controller: ServedFakeController,
    ) -> None:
        fake_controller.add_environment(ENV, status="stopped")
        fake_controller.settle_starts(ENV, None)
        start = _person_start(committed_app.container).start(ENV)
        _waiting(fake_controller)

        fake_controller.set_status(ENV, "stopped")

        failure = _failure(start)
        assert (failure.reason, failure.status) == (FAILED, "stopped")

    def test_one_refused_at_the_cap_with_nothing_to_stop_says_the_refusals_title(
        self,
        committed_app: Flask,
        committed_controller_client: ControllerClient,
        fake_controller: ServedFakeController,
    ) -> None:
        fake_controller.add_environment(ENV, status="stopped")
        fake_controller.capped()

        start = _person_start(committed_app.container).start(ENV)

        with pytest.raises(PersonStartFailed) as raised:
            start.accepted(WAIT_SECONDS)
        failure = raised.value
        assert failure is _failure(start)
        assert failure.reason == CAP
        assert failure.problem is not None and failure.problem.title == CAP
        assert "GET /environments" in fake_controller.calls

    def test_one_refused_again_once_room_was_made_says_the_refusals_title(
        self,
        committed_app: Flask,
        committed_controller_client: ControllerClient,
        fake_controller: ServedFakeController,
    ) -> None:
        fake_controller.add_environment(OLDER, status="running")
        fake_controller.last_use(OLDER, at=_hours_ago(5))
        fake_controller.add_environment(ENV, status="stopped")
        fake_controller.capped(max_environments=0)

        with listening(ROOM_LOGGER) as log:
            failure = _failure(_person_start(committed_app.container).start(ENV))

        assert failure.reason == CAP
        assert _starts(fake_controller) == [START, START]
        assert fake_controller.environment(OLDER).status == "stopped"
        assert len(log.matching(r"Stopped environment yours-older .*")) == 1

    @pytest.mark.parametrize("recorded", [False, True])
    def test_one_gone_before_the_ask_says_it_was_deleted(
        self,
        committed_app: Flask,
        committed_controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        recorded: bool,
    ) -> None:
        """Where Pilot has no row, the stamp's read meets the `404`; where it
        has one, the start's."""
        container = committed_app.container
        if recorded:
            with scoped_session(container) as db:
                reported_environment(db, started=False)

        failure = _failure(_person_start(container).start(ENV))

        assert failure.reason == DELETED

    def test_one_deleting_at_the_ask_says_it_was_deleted(
        self,
        committed_app: Flask,
        committed_controller_client: ControllerClient,
        fake_controller: ServedFakeController,
    ) -> None:
        fake_controller.add_environment(ENV, status="stopped")
        fake_controller.set_status(ENV, "deleting")

        failure = _failure(_person_start(committed_app.container).start(ENV))

        assert failure.reason == DELETED
        assert _starts(fake_controller) == [START]

    def test_one_deleted_while_it_starts_says_it_was_deleted(
        self,
        committed_app: Flask,
        committed_controller_client: ControllerClient,
        fake_controller: ServedFakeController,
    ) -> None:
        fake_controller.add_environment(ENV, status="stopped")
        fake_controller.settle_starts(ENV, None)
        start = _person_start(committed_app.container).start(ENV)
        _waiting(fake_controller)

        fake_controller.set_status(ENV, "deleting")

        failure = _failure(start)
        assert (failure.reason, failure.status) == (DELETED, "deleting")

    def test_while_the_outage_holds_it_fails_at_once_with_nothing_asked(
        self,
        committed_app: Flask,
        committed_controller_client: ControllerClient,
        fake_controller: ServedFakeController,
    ) -> None:
        container = committed_app.container
        fake_controller.add_environment(ENV, status="stopped")
        container.controller_outage().call_unanswered()

        start = _person_start(container).start(ENV)

        with pytest.raises(PersonStartFailed, match=UNANSWERED):
            start.ended(0)
        assert fake_controller.calls == []
        assert committed_column(container, "started_for_person_at") is None

    @pytest.mark.parametrize("recorded", [False, True])
    def test_a_call_the_controller_does_not_answer_says_so(
        self,
        committed_app: Flask,
        committed_controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        recorded: bool,
    ) -> None:
        """Where Pilot has no row, the stamp's read gets no answer; where it
        has one, the start's."""
        container = committed_app.container
        fake_controller.add_environment(ENV, status="stopped")
        if recorded:
            with scoped_session(container) as db:
                reported_environment(db, started=False)
        fake_controller.outage()

        failure = _failure(_person_start(container).start(ENV))

        assert failure.reason == UNANSWERED

    def test_a_wait_that_runs_out_says_failed(
        self,
        committed_app: Flask,
        committed_controller_client: ControllerClient,
        fake_controller: ServedFakeController,
    ) -> None:
        fake_controller.add_environment(ENV, status="stopped")
        fake_controller.settle_starts(ENV, None)
        start = _person_start(committed_app.container).start(ENV)
        _waiting(fake_controller)

        # Ends the held wait with the environment still starting, as its time
        # running out does; the server keeps serving.
        FakeController.close(fake_controller)

        assert _failure(start).reason == FAILED


class TestTheRoom:
    """Room at the node's cap made as a work item's start makes it, never
    taking one a person is in now or a Session of Pilot's holds (F183.5)."""

    @pytest.fixture
    def environments(
        self, container: ServiceContainer, controller_client: ControllerClient
    ) -> EnvironmentService:
        """The container's core, its room built afresh for the test."""
        container.environment_room.reset()
        return container.environment_service()

    def _start(self, environments: EnvironmentService) -> PersonStartFailed:
        """A person's start of ENV, stopped, at the cap: its failure."""
        with pytest.raises(PersonStartFailed) as raised:
            environments.start(ENV, ForPerson(StartUnderWay(ENV)))
        return raised.value

    def test_one_of_yours_someone_is_in_now_is_never_stopped(
        self,
        environments: EnvironmentService,
        fake_controller: ServedFakeController,
    ) -> None:
        """A work item's start would stop it, the only one (the room's
        `test_one_with_a_window_connected_is_stopped_where_it_is_the_only_one`)."""
        fake_controller.add_environment(OLDER, status="running")
        fake_controller.last_use(OLDER, in_use=True)
        fake_controller.add_environment(ENV, status="stopped")
        fake_controller.capped()

        assert self._start(environments).reason == CAP
        assert fake_controller.environment(OLDER).status == "running"

    @pytest.mark.parametrize("branch", ["pool", "yours"])
    @pytest.mark.parametrize(
        "state", [SessionState.RUNNING, SessionState.STARTING, SessionState.HELD]
    )
    def test_one_a_session_of_pilots_holds_is_never_stopped(
        self,
        environments: EnvironmentService,
        fake_controller: ServedFakeController,
        session: Session,
        branch: str,
        state: SessionState,
    ) -> None:
        """A turn in flight or a held start, in either branch of the pick."""
        if branch == "pool":
            idle_pool_environment(session, fake_controller, OTHER)
        else:
            fake_controller.add_environment(OTHER, status="running")
            fake_controller.last_use(OTHER, at=_hours_ago(5))
            reported_environment(session, OTHER, started=False)
        agent_session(session, invented_project(session), state, OTHER)
        fake_controller.add_environment(ENV, status="stopped")
        fake_controller.capped()

        assert self._start(environments).reason == CAP
        assert fake_controller.environment(OTHER).status == "running"

    def test_one_of_the_pool_idle_under_the_claim_is_stopped_first(
        self,
        environments: EnvironmentService,
        fake_controller: ServedFakeController,
        session: Session,
    ) -> None:
        idle_pool_environment(session, fake_controller, OTHER)
        fake_controller.add_environment(OLDER, status="running")
        fake_controller.last_use(OLDER, at=_hours_ago(5))
        fake_controller.add_environment(ENV, status="stopped")
        fake_controller.capped()

        started = environments.start(ENV, ForPerson(StartUnderWay(ENV)))

        assert started.status == "running"
        assert fake_controller.environment(OTHER).status == "stopped"
        assert fake_controller.environment(OLDER).status == "running"

    def test_of_yours_the_one_used_longest_ago_is_stopped_by_its_last_use(
        self,
        environments: EnvironmentService,
        fake_controller: ServedFakeController,
        session: Session,
    ) -> None:
        """KubeCoder used the older last, but Pilot started it for a person
        since: the newer is the one used longest ago, and its stop is logged
        with that use."""
        fake_controller.add_environment(OLDER, status="running")
        fake_controller.last_use(OLDER, at=_hours_ago(5))
        reported_environment(session, OLDER, started=False, for_person=_hours_ago(0.5))
        newer_used = _hours_ago(1)
        fake_controller.add_environment(NEWER, status="running")
        fake_controller.last_use(NEWER, at=newer_used)
        fake_controller.add_environment(ENV, status="stopped")
        fake_controller.capped()

        with listening(ROOM_LOGGER) as log:
            started = environments.start(ENV, ForPerson(StartUnderWay(ENV)))

        assert started.status == "running"
        assert fake_controller.environment(NEWER).status == "stopped"
        assert fake_controller.environment(OLDER).status == "running"
        assert log.matching(r"Stopped environment .*") == [
            f"Stopped environment {NEWER} to make room at the node's cap, last "
            f"used {newer_used.isoformat()}"
        ]
