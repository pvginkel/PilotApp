"""Environments on demand: the start and the reset (design 2 §13.2, §13.3, §13.5; F88.1, F73.1; DB 233, 239)."""

from datetime import UTC, datetime
from typing import Any

import pytest
from flask import Flask
from sqlalchemy.orm import Session

from app.agents.controller_shapes import EnvironmentStatus
from app.agents.environment_service import (
    ClaimedStart,
    EnvironmentService,
    EnvironmentStartFailed,
)
from app.core_exceptions import ExternalServiceException
from app.database import scoped_session
from app.models import Project
from app.models.reference import SessionState
from app.services.container import ServiceContainer
from app.services.controller_problems import ControllerProblem, ControllerProblemType
from app.services.fake_controller import FakeController
from tests.agents.environment_service.support import (
    OTHER,
    WAIT,
    _armed_around,
    _pod,
    _service,
)
from tests.support.environments import (
    ENV,
    NO_CLAIM,
    agent_session,
    claim_of,
    committed_column,
    environment_row,
    idle_pool_environment,
    pool_environment,
    reported_environment,
)
from tests.support.fake_controller import (
    ControllerClient,
    ServedFakeController,
    SlowStop,
    client_of,
)
from tests.support.locks import in_thread
from tests.support.supervisor import Supervise, wait_until


class TestStart:
    def test_a_start_answered_202_marks_the_environment_pilots(
        self,
        environments: EnvironmentService,
        fake_controller: ServedFakeController,
        session: Session,
    ) -> None:
        fake_controller.add_environment(ENV, status="stopped")
        before = datetime.now(UTC)

        settled = environments.start(ENV, ClaimedStart(environments))

        assert settled.status == "running"
        row = environment_row(session)
        assert row is not None and row.server_started_at is not None
        assert row.server_started_at >= before
        assert row.started_pod_at == _pod(fake_controller)
        assert settled.pod is not None
        assert settled.pod.started_at == row.started_pod_at
        assert fake_controller.calls == [
            f"GET /environments/{ENV}",
            f"POST /environments/{ENV}/start",
            f"GET /environments/{ENV}?wait=settled&waitMs=3600000",
        ]

    def test_a_start_answered_200_marks_nothing(
        self,
        environments: EnvironmentService,
        fake_controller: ServedFakeController,
        session: Session,
    ) -> None:
        fake_controller.add_environment(ENV, status="running")

        settled = environments.start(ENV, ClaimedStart(environments))

        assert settled.status == "running"
        assert claim_of(environment_row(session)) == NO_CLAIM

    def test_a_200_over_a_claim_on_its_pod_keeps_it(
        self,
        environments: EnvironmentService,
        fake_controller: ServedFakeController,
        session: Session,
    ) -> None:
        fake_controller.add_environment(ENV, status="stopped")
        environments.start(ENV, ClaimedStart(environments))
        claim = claim_of(environment_row(session))[:2]

        environments.start(
            ENV, ClaimedStart(environments)
        )  # answered 200: Pilot's bring-up runs

        assert claim_of(environment_row(session))[:2] == claim
        assert claim_of(environment_row(session))[1] is not None

    def test_a_200_over_a_claim_on_another_pod_ends_it(
        self,
        environments: EnvironmentService,
        fake_controller: ServedFakeController,
        session: Session,
    ) -> None:
        # 007's close-out D2: Pilot's 202, someone's stop and start, Pilot's 200.
        fake_controller.add_environment(ENV, status="stopped")
        environments.start(ENV, ClaimedStart(environments))
        fake_controller.set_status(ENV, "stopped")
        fake_controller.set_status(ENV, "running")

        environments.start(ENV, ClaimedStart(environments))

        assert claim_of(environment_row(session)) == NO_CLAIM

    def test_a_200_over_a_claim_with_no_pod_yet_takes_the_pod(
        self,
        environments: EnvironmentService,
        fake_controller: ServedFakeController,
        session: Session,
    ) -> None:
        # Review O1: the rows a start cut between its 202 and its settle leaves;
        # its bring-up went on meanwhile.
        fake_controller.add_environment(ENV, status="running")
        started = reported_environment(session).server_started_at
        before = datetime.now(UTC)

        environments.start(ENV, ClaimedStart(environments))

        row = environment_row(session)
        assert claim_of(row)[:2] == (started, _pod(fake_controller))
        assert _armed_around(row, before)

    def test_a_202_over_an_ended_bring_up_claims_the_new_pod(
        self,
        environments: EnvironmentService,
        fake_controller: ServedFakeController,
        session: Session,
    ) -> None:
        fake_controller.add_environment(ENV, status="stopped")
        environments.start(ENV, ClaimedStart(environments))
        old = claim_of(environment_row(session))
        fake_controller.set_status(ENV, "stopped")

        environments.start(ENV, ClaimedStart(environments))

        row = environment_row(session)
        assert row is not None and row.server_started_at is not None
        assert row.server_started_at > old[0]
        assert row.started_pod_at == _pod(fake_controller) != old[1]

    def test_a_start_that_settles_with_nothing_there_arms_the_timer(
        self,
        environments: EnvironmentService,
        fake_controller: ServedFakeController,
        session: Session,
    ) -> None:
        fake_controller.add_environment(ENV, status="stopped")
        before = datetime.now(UTC)

        environments.start(ENV, ClaimedStart(environments))

        assert _armed_around(environment_row(session), before)

    def test_a_start_for_a_session_starting_there_arms_nothing(
        self,
        environments: EnvironmentService,
        fake_controller: ServedFakeController,
        session: Session,
        container: ServiceContainer,
        project: Project,
    ) -> None:
        fake_controller.add_environment(ENV, status="stopped")
        container.environment_copies().touch_within(session, ENV)
        agent_session(session, project, SessionState.STARTING)

        environments.start(ENV, ClaimedStart(environments))

        row = environment_row(session)
        assert row is not None and row.server_started_at is not None
        assert row.stop_due_at is None

    def test_admission_blocked_with_nothing_to_stop_is_the_starts_failure(
        self,
        environments: EnvironmentService,
        fake_controller: ServedFakeController,
        session: Session,
    ) -> None:
        fake_controller.add_environment(ENV, status="stopped")
        fake_controller.capped(ENV)

        with pytest.raises(EnvironmentStartFailed, match="refused it") as raised:
            environments.start(ENV, ClaimedStart(environments))

        assert raised.value.env_id == ENV
        assert isinstance(raised.value.__cause__, ControllerProblem)
        row = environment_row(session)
        assert row is not None and row.server_started_at is None
        # The room made read the fleet and found nothing to stop.
        assert fake_controller.calls[-2:] == [
            f"POST /environments/{ENV}/start",
            "GET /environments",
        ]

    def test_admission_blocked_is_started_once_room_is_made(
        self,
        environments: EnvironmentService,
        fake_controller: ServedFakeController,
        session: Session,
    ) -> None:
        idle_pool_environment(session, fake_controller, OTHER)
        fake_controller.add_environment(ENV, status="stopped")
        fake_controller.capped()

        settled = environments.start(ENV, ClaimedStart(environments))

        assert settled.status == "running"
        assert fake_controller.environment(OTHER).status == "stopped"
        assert fake_controller.calls.count(f"POST /environments/{ENV}/start") == 2
        row = environment_row(session)
        assert row is not None and row.server_started_at is not None

    def test_admission_blocked_again_once_room_is_made_is_the_starts_failure(
        self,
        environments: EnvironmentService,
        fake_controller: ServedFakeController,
        session: Session,
    ) -> None:
        idle_pool_environment(session, fake_controller, OTHER)
        fake_controller.add_environment(ENV, status="stopped")
        fake_controller.capped(ENV)

        with pytest.raises(EnvironmentStartFailed, match="refused it"):
            environments.start(ENV, ClaimedStart(environments))

        assert fake_controller.environment(OTHER).status == "stopped"
        assert fake_controller.calls.count(f"POST /environments/{ENV}/start") == 2
        row = environment_row(session)
        assert row is not None and row.server_started_at is None

    @pytest.mark.parametrize("settles", ["error", "stopped"])
    def test_a_wait_that_ends_on_error_or_stopped_is_the_starts_failure(
        self,
        environments: EnvironmentService,
        fake_controller: ServedFakeController,
        session: Session,
        settles: Any,
    ) -> None:
        fake_controller.add_environment(ENV, status="stopped")
        fake_controller.settle_starts(ENV, settles)

        with pytest.raises(EnvironmentStartFailed, match=f"it settled {settles}"):
            environments.start(ENV, ClaimedStart(environments))

    def test_a_start_settled_error_keeps_its_claim_on_its_pod(
        self,
        environments: EnvironmentService,
        fake_controller: ServedFakeController,
        session: Session,
    ) -> None:
        fake_controller.add_environment(ENV, status="stopped")
        fake_controller.settle_starts(ENV, "error")
        before = datetime.now(UTC)

        with pytest.raises(EnvironmentStartFailed):
            environments.start(ENV, ClaimedStart(environments))

        # Pilot's bring-up is there: the timer is armed so that it is stopped.
        row = environment_row(session)
        assert claim_of(row)[1] == _pod(fake_controller)
        assert _armed_around(row, before)

    def test_a_start_settled_stopped_ends_its_claim(
        self,
        environments: EnvironmentService,
        fake_controller: ServedFakeController,
        session: Session,
    ) -> None:
        fake_controller.add_environment(ENV, status="stopped")
        fake_controller.settle_starts(ENV, "stopped")

        with pytest.raises(EnvironmentStartFailed):
            environments.start(ENV, ClaimedStart(environments))

        assert claim_of(environment_row(session)) == NO_CLAIM

    def test_another_conflict_is_the_controllers_problem(
        self,
        environments: EnvironmentService,
        fake_controller: ServedFakeController,
    ) -> None:
        fake_controller.add_environment(ENV, status="deleting")

        with pytest.raises(ControllerProblem) as raised:
            environments.start(ENV, ClaimedStart(environments))

        assert not isinstance(raised.value, EnvironmentStartFailed)
        assert raised.value.problem_type is ControllerProblemType.CONFLICT

    def test_the_mark_commits_before_the_wait(
        self,
        committed_app: Flask,
        committed_controller_client: ControllerClient,
        fake_controller: ServedFakeController,
    ) -> None:
        container = committed_app.container
        service = _service(container)
        fake_controller.add_environment(ENV, status="stopped")
        fake_controller.settle_starts(ENV, None)

        outcome = in_thread(lambda: service.start(ENV, ClaimedStart(service)))
        wait_until(
            lambda: committed_column(container, "server_started_at") is not None,
            "marked Pilot's",
        )
        assert outcome.thread.is_alive()
        fake_controller.set_status(ENV, "running")

        assert outcome.result().status == "running"

    def test_a_wait_that_runs_out_is_a_failure_of_the_controller(
        self,
        committed_app: Flask,
        committed_controller_client: ControllerClient,
        fake_controller: ServedFakeController,
    ) -> None:
        container = committed_app.container
        service = _service(container)
        fake_controller.add_environment(ENV, status="stopped")
        fake_controller.settle_starts(ENV, None)

        outcome = in_thread(lambda: service.start(ENV, ClaimedStart(service)))
        wait_until(
            lambda: any("wait=settled" in call for call in fake_controller.calls),
            "waiting",
        )
        # Ends the held wait with the environment still starting, as its time
        # running out does; the server keeps serving.
        FakeController.close(fake_controller)

        with pytest.raises(ExternalServiceException) as raised:
            outcome.result()
        assert not isinstance(raised.value, EnvironmentStartFailed)
        assert "still starting when the wait ran out" in str(raised.value)


class TestReset:
    """An environment brought up in a tree made anew, for a start on a new
    conversation in one Pilot took (§13.5; review B1, B3; V02, V05, V19)."""

    def test_a_stopped_one_is_reset_its_202_taking_the_claim(
        self,
        environments: EnvironmentService,
        fake_controller: ServedFakeController,
        session: Session,
    ) -> None:
        pool_environment(session)
        fake_controller.add_environment(ENV, status="stopped")
        before = datetime.now(UTC)

        settled = environments.reset(ENV, ClaimedStart(environments))

        assert settled.status == "running"
        assert fake_controller.environment(ENV).resets == 1
        # Its stop answers that it is stopped, so no wait follows; and a reset
        # ends in a running pod, so no start does.
        assert fake_controller.calls == [
            f"POST /environments/{ENV}/stop",
            f"POST /environments/{ENV}/reset",
            f"GET /environments/{ENV}{WAIT}",
        ]
        row = environment_row(session)
        assert row is not None and row.server_started_at is not None
        assert row.server_started_at >= before
        assert row.started_pod_at == _pod(fake_controller)
        # Nothing runs or starts there: the timer covers it.
        assert _armed_around(row, before)

    @pytest.mark.parametrize("state", ["running", "error", "provisioning"])
    def test_one_not_stopped_is_stopped_and_its_settled_stop_awaited_first(
        self,
        container: ServiceContainer,
        controller_client: ControllerClient,
        supervise: Supervise,
        session: Session,
        state: EnvironmentStatus,
    ) -> None:
        # The fake's stop leaves it `stopping` until the wait, and its reset
        # refuses one not `stopped`, as KubeCoder's does.
        fake = SlowStop()
        try:
            client_of(container, fake)
            service = _service(container)
            pool_environment(session, state=state)
            fake.add_environment(ENV, status=state)

            settled = service.reset(ENV, ClaimedStart(service))
        finally:
            fake.close()

        assert settled.status == "running"
        assert fake.environment(ENV).resets == 1
        assert fake.calls == [
            f"POST /environments/{ENV}/stop",
            f"GET /environments/{ENV}{WAIT}",
            f"POST /environments/{ENV}/reset",
            f"GET /environments/{ENV}{WAIT}",
        ]

    @pytest.mark.parametrize("settles", ["running", "error"])
    def test_a_stop_that_settles_other_than_stopped_is_the_starts_failure(
        self,
        container: ServiceContainer,
        controller_client: ControllerClient,
        supervise: Supervise,
        session: Session,
        settles: EnvironmentStatus,
    ) -> None:
        fake = SlowStop(stop_settles_to=settles)
        try:
            client_of(container, fake)
            service = _service(container)
            pool_environment(session, state="running")
            fake.add_environment(ENV, status="running")

            with pytest.raises(
                EnvironmentStartFailed, match=f"it settled {settles} after its stop"
            ):
                service.reset(ENV, ClaimedStart(service))
        finally:
            fake.close()

        assert fake.environment(ENV).resets == 0
        assert f"POST /environments/{ENV}/reset" not in fake.calls
        assert claim_of(environment_row(session)) == NO_CLAIM

    def test_a_wait_for_its_stop_that_runs_out_is_a_failure_of_the_controller(
        self,
        container: ServiceContainer,
        controller_client: ControllerClient,
        supervise: Supervise,
        session: Session,
    ) -> None:
        fake = SlowStop(stop_settles_to="stopping")
        try:
            client_of(container, fake)
            service = _service(container)
            pool_environment(session, state="running")
            fake.add_environment(ENV, status="running")

            with pytest.raises(ExternalServiceException) as raised:
                service.reset(ENV, ClaimedStart(service))
        finally:
            fake.close()

        assert not isinstance(raised.value, EnvironmentStartFailed)
        assert "still stopping when the wait for its stop ran out" in str(raised.value)
        assert f"POST /environments/{ENV}/reset" not in fake.calls

    def test_admission_blocked_with_nothing_to_stop_is_the_starts_failure(
        self,
        environments: EnvironmentService,
        fake_controller: ServedFakeController,
        session: Session,
    ) -> None:
        pool_environment(session)
        fake_controller.add_environment(ENV, status="stopped")
        fake_controller.capped(ENV)

        with pytest.raises(EnvironmentStartFailed, match="refused its reset") as raised:
            environments.reset(ENV, ClaimedStart(environments))

        assert raised.value.env_id == ENV
        assert isinstance(raised.value.__cause__, ControllerProblem)
        assert fake_controller.environment(ENV).resets == 0
        assert claim_of(environment_row(session)) == NO_CLAIM
        # The room made read the fleet and found nothing to stop.
        assert fake_controller.calls[-2:] == [
            f"POST /environments/{ENV}/reset",
            "GET /environments",
        ]

    def test_admission_blocked_is_reset_once_room_is_made(
        self,
        environments: EnvironmentService,
        fake_controller: ServedFakeController,
        session: Session,
    ) -> None:
        pool_environment(session)
        fake_controller.add_environment(ENV, status="stopped")
        idle_pool_environment(session, fake_controller, OTHER)
        fake_controller.capped()

        settled = environments.reset(ENV, ClaimedStart(environments))

        assert settled.status == "running"
        assert fake_controller.environment(ENV).resets == 1
        assert fake_controller.environment(OTHER).status == "stopped"
        assert fake_controller.calls.count(f"POST /environments/{ENV}/reset") == 2

    def test_a_stop_refused_otherwise_is_the_controllers_problem(
        self,
        environments: EnvironmentService,
        fake_controller: ServedFakeController,
        session: Session,
    ) -> None:
        pool_environment(session, state="deleting")
        fake_controller.add_environment(ENV, status="deleting")

        with pytest.raises(ControllerProblem) as raised:
            environments.reset(ENV, ClaimedStart(environments))

        assert not isinstance(raised.value, EnvironmentStartFailed)
        assert raised.value.problem_type is ControllerProblemType.CONFLICT
        assert fake_controller.calls == [f"POST /environments/{ENV}/stop"]

    @pytest.mark.parametrize("settles", ["error", "stopped"])
    def test_a_reset_that_settles_other_than_running_is_the_starts_failure(
        self,
        environments: EnvironmentService,
        fake_controller: ServedFakeController,
        session: Session,
        settles: EnvironmentStatus,
    ) -> None:
        pool_environment(session)
        fake_controller.add_environment(ENV, status="stopped")
        fake_controller.settle_starts(ENV, settles)

        with pytest.raises(EnvironmentStartFailed, match=f"it settled {settles}"):
            environments.reset(ENV, ClaimedStart(environments))

        assert fake_controller.environment(ENV).resets == 1

    def test_its_claim_commits_before_the_wait(
        self,
        committed_app: Flask,
        committed_controller_client: ControllerClient,
        fake_controller: ServedFakeController,
    ) -> None:
        # Review B3: a start cut in the wait reads the reset as made.
        container = committed_app.container
        service = _service(container)
        with scoped_session(container) as db:
            pool_environment(db)
        fake_controller.add_environment(ENV, status="stopped")
        fake_controller.settle_starts(ENV, None)

        outcome = in_thread(lambda: service.reset(ENV, ClaimedStart(service)))
        wait_until(
            lambda: committed_column(container, "server_started_at") is not None,
            "claimed",
        )
        assert outcome.thread.is_alive()
        assert committed_column(container, "started_pod_at") is None
        fake_controller.set_status(ENV, "running")

        assert outcome.result().status == "running"
        assert committed_column(container, "started_pod_at") == _pod(fake_controller)
