"""Environments on demand, the core every use of Pilot's own shares: the
managed create, the start, the settle, the reset, and the shutdown timer
(design 2 §13.2, §13.3, §13.5; F88.1, F73.1; DB 233, 239). The pool's rules
are `test_environment_pool.py`'s.

The rules that protect the most: an environment Pilot did not start is never
stopped, nor one running a pod other than the one Pilot's start brought up, nor
an exempt one, nor one where a Session runs or starts (`TestShutdownTimer`,
`test_..._is_never_stopped`); an environment Pilot did not create is never
reset but the store at its update (`TestResetCallers`)."""

import ast
import json
import uuid
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from flask import Flask
from sqlalchemy import select, update
from sqlalchemy.orm import Session
from werkzeug.wrappers import Request, Response

from app.core_exceptions import ExternalServiceException
from app.database import scoped_session
from app.models import Environment, Project
from app.models import Session as AgentSession
from app.models.reference import EnvironmentUse, SessionState
from app.services import environment_service
from app.services.container import ServiceContainer
from app.services.controller_client import (
    ControllerClient,
    ControllerProblem,
    ControllerProblemType,
    EnvironmentStatus,
)
from app.services.environment_service import (
    SHUTDOWN_TIMER,
    EnvironmentService,
    EnvironmentStartFailed,
)
from app.services.fake_controller import CLIENT_NAME, FakeController
from tests.support.environments import (
    ENV,
    NO_CLAIM,
    REPO,
    STOP_AFTER,
    agent_session,
    claim_of,
    committed_column,
    environment_row,
    invented_project,
    past_due,
    pool_environment,
    registered_document,
    reported_environment,
)
from tests.support.fake_controller import ServedFakeController, client_of
from tests.support.locks import Outcome, in_thread, lock_waits
from tests.support.publications import whole
from tests.support.supervisor import Supervise, listening, wait_until

WAIT = "?wait=settled&waitMs=3600000"


@pytest.fixture
def environments(
    container: ServiceContainer,
    controller_client: ControllerClient,
    supervise: Supervise,
) -> EnvironmentService:
    supervisor, _ = supervise(container)
    return EnvironmentService(
        container=container,
        supervisor=supervisor,
        stop_after_seconds=STOP_AFTER.total_seconds(),
    )


def _unreported(db: Session, **columns: Any) -> Environment:
    """An environment's row no report of the controller's has reached: named
    by its id and not exempt, as a transcript's publication writes one while
    the fleet stream gives none."""
    row = Environment(id=ENV, name=ENV, exempt=False, **columns)
    db.add(row)
    db.flush()
    return row


def _armed_around(row: Environment | None, before: datetime) -> bool:
    assert row is not None and row.stop_due_at is not None
    return before + STOP_AFTER <= row.stop_due_at <= datetime.now(UTC) + STOP_AFTER


def _stops(fake: FakeController, env_id: str = ENV) -> list[str]:
    return [call for call in fake.calls if call == f"POST /environments/{env_id}/stop"]


def _pod(fake: FakeController, env_id: str = ENV) -> datetime:
    """The `startedAt` of the environment's pod at the fake."""
    started_at = fake.environment(env_id).pod_started_at
    assert started_at is not None
    return started_at


class TestEnsureEnvironment:
    def test_the_first_touch_makes_the_row_from_the_controllers_report(
        self,
        environments: EnvironmentService,
        fake_controller: ServedFakeController,
        session: Session,
    ) -> None:
        fake_controller.add_environment(
            ENV, name="Alpha", status="running", exempt=True
        )
        before = datetime.now(UTC)

        environments.ensure_environment(session, ENV)

        row = environment_row(session)
        assert row is not None
        assert (row.name, row.last_state, row.exempt) == ("Alpha", "running", True)
        assert row.last_seen_at is not None and row.last_seen_at >= before
        assert row.server_started_at is None
        assert row.stop_due_at is None

    def test_an_unnamed_environment_is_named_by_its_id(
        self,
        environments: EnvironmentService,
        fake_controller: ServedFakeController,
        session: Session,
    ) -> None:
        fake_controller.add_environment(ENV)

        environments.ensure_environment(session, ENV)

        row = environment_row(session)
        assert row is not None and row.name == ENV

    def test_a_row_a_report_has_reached_is_left_as_it_is(
        self,
        environments: EnvironmentService,
        fake_controller: ServedFakeController,
        session: Session,
    ) -> None:
        reported_environment(session, started=False)
        fake_controller.add_environment(ENV, name="Renamed", status="stopped")

        environments.ensure_environment(session, ENV)

        row = environment_row(session)
        assert row is not None and (row.name, row.last_state) == ("Env-A", "running")
        assert fake_controller.calls == []

    def test_a_row_no_report_has_reached_takes_the_controllers_report(
        self,
        environments: EnvironmentService,
        fake_controller: ServedFakeController,
        session: Session,
    ) -> None:
        """The row as a publication or a Conversation's opening writes it
        with no report: its name and its exemption are the controller's from
        Pilot's first touch, and what Pilot set on it stays."""
        claimed = datetime.now(UTC) - timedelta(minutes=5)
        held = _unreported(session, server_started_at=claimed)
        fake_controller.add_environment(
            ENV, name="Alpha", status="running", exempt=True
        )
        before = datetime.now(UTC)

        environments.ensure_environment(session, ENV)

        assert (held.name, held.last_state, held.exempt) == ("Alpha", "running", True)
        assert held.last_seen_at is not None and held.last_seen_at >= before
        assert held.server_started_at == claimed
        assert fake_controller.calls == [f"GET /environments/{ENV}"]

    def test_an_exempt_one_no_report_had_reached_loses_its_deadline(
        self,
        environments: EnvironmentService,
        fake_controller: ServedFakeController,
        session: Session,
    ) -> None:
        _unreported(session, stop_due_at=datetime.now(UTC) + STOP_AFTER)
        fake_controller.add_environment(ENV, status="running", exempt=True)

        environments.ensure_environment(session, ENV)

        row = environment_row(session)
        assert row is not None and row.exempt and row.stop_due_at is None

    def test_one_not_exempt_keeps_its_deadline(
        self,
        environments: EnvironmentService,
        fake_controller: ServedFakeController,
        session: Session,
    ) -> None:
        due = datetime.now(UTC) + STOP_AFTER
        _unreported(session, stop_due_at=due)
        fake_controller.add_environment(ENV, status="running")

        environments.ensure_environment(session, ENV)

        row = environment_row(session)
        assert row is not None and row.stop_due_at == due

    def test_a_reported_row_is_not_asked_about_again(
        self,
        environments: EnvironmentService,
        fake_controller: ServedFakeController,
        session: Session,
    ) -> None:
        _unreported(session)
        fake_controller.add_environment(ENV, name="Alpha")
        environments.ensure_environment(session, ENV)
        fake_controller.set_exempt(ENV, True)

        environments.ensure_environment(session, ENV)

        row = environment_row(session)
        assert row is not None and (row.name, row.exempt) == ("Alpha", False)
        assert fake_controller.calls == [f"GET /environments/{ENV}"]

    def test_a_row_no_report_has_reached_of_one_the_controller_lacks_is_not_found(
        self, environments: EnvironmentService, session: Session
    ) -> None:
        _unreported(session)

        with pytest.raises(ControllerProblem) as raised:
            environments.ensure_environment(session, ENV)

        assert raised.value.problem_type is ControllerProblemType.NOT_FOUND
        row = environment_row(session)
        assert row is not None
        assert (row.name, row.exempt, row.last_seen_at) == (ENV, False, None)

    def test_the_row_a_publication_wrote_takes_the_controllers_report(
        self,
        environments: EnvironmentService,
        container: ServiceContainer,
        fake_controller: ServedFakeController,
        session: Session,
    ) -> None:
        """An environment a transcript names before Pilot touched it, the
        fleet stream down: Pilot's first touch names and exempts it."""
        container.publication_service().publish(whole(environment=ENV))
        written = environment_row(session)
        assert written is not None
        assert (written.name, written.exempt, written.last_seen_at) == (
            ENV,
            False,
            None,
        )
        fake_controller.add_environment(ENV, name="Alpha", exempt=True)

        environments.ensure_environment(session, ENV)

        row = environment_row(session)
        assert row is not None and (row.name, row.exempt) == ("Alpha", True)

    def test_the_row_is_the_callers_to_commit(
        self,
        environments: EnvironmentService,
        fake_controller: ServedFakeController,
        session: Session,
    ) -> None:
        fake_controller.add_environment(ENV)

        environments.ensure_environment(session, ENV)
        session.rollback()

        assert environment_row(session) is None

    def test_an_environment_the_controller_lacks_is_not_found(
        self, environments: EnvironmentService, session: Session
    ) -> None:
        with pytest.raises(ControllerProblem) as raised:
            environments.ensure_environment(session, ENV)

        assert raised.value.problem_type is ControllerProblemType.NOT_FOUND
        assert environment_row(session) is None


class TestEnsureReported:
    """The row of an environment a work item is placed in by name: the
    controller is asked whether Pilot has the row or not (DB 344)."""

    def test_the_first_touch_makes_the_row_from_the_controllers_report(
        self,
        environments: EnvironmentService,
        fake_controller: ServedFakeController,
        session: Session,
    ) -> None:
        fake_controller.add_environment(ENV, name="Alpha", status="running")

        environments.ensure_reported(session, ENV)

        row = environment_row(session)
        assert row is not None
        assert (row.name, row.last_state, row.exempt) == ("Alpha", "running", False)
        assert (row.server_created_at, row.server_started_at) == (None, None)

    def test_a_row_a_report_has_reached_is_left_as_it_is_the_controller_asked(
        self,
        environments: EnvironmentService,
        fake_controller: ServedFakeController,
        session: Session,
    ) -> None:
        reported_environment(session, started=False)
        fake_controller.add_environment(ENV, name="Renamed", status="stopped")

        environments.ensure_reported(session, ENV)

        row = environment_row(session)
        assert row is not None and (row.name, row.last_state) == ("Env-A", "running")
        assert fake_controller.calls == [f"GET /environments/{ENV}"]

    def test_a_row_no_report_has_reached_takes_the_report(
        self,
        environments: EnvironmentService,
        fake_controller: ServedFakeController,
        session: Session,
    ) -> None:
        held = _unreported(session)
        fake_controller.add_environment(
            ENV, name="Alpha", status="stopped", exempt=True
        )

        environments.ensure_reported(session, ENV)

        assert (held.name, held.last_state, held.exempt) == ("Alpha", "stopped", True)
        assert held.last_seen_at is not None

    def test_a_row_a_report_has_reached_is_left_unlocked(
        self,
        committed_app: Flask,
        committed_controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        supervise: Supervise,
    ) -> None:
        # A placement by name asks before the Project's lock, and reads the
        # controller after it: a lock held here would be held across both.
        container = committed_app.container
        service = _service(container, supervise)
        with scoped_session(container) as db:
            reported_environment(db, started=False)
        fake_controller.add_environment(ENV, name="Renamed", status="stopped")
        asking = container.session_maker()()
        try:
            service.ensure_reported(asking, ENV)

            with scoped_session(container) as db:
                locked = db.scalars(
                    select(Environment)
                    .where(Environment.id == ENV)
                    .with_for_update(nowait=True)
                ).one()
                assert locked.name == "Env-A"
        finally:
            asking.close()

    @pytest.mark.parametrize("known_to_pilot", [False, True])
    def test_one_the_controller_does_not_have_is_its_not_found(
        self,
        environments: EnvironmentService,
        fake_controller: ServedFakeController,
        session: Session,
        known_to_pilot: bool,
    ) -> None:
        if known_to_pilot:
            reported_environment(session, started=False)

        with pytest.raises(ControllerProblem) as refused:
            environments.ensure_reported(session, ENV)

        assert refused.value.problem_type is ControllerProblemType.NOT_FOUND


class TestCreate:
    """The managed create every use of Pilot's own makes (§13.5)."""

    def test_it_is_managed_by_pilots_client_named_as_asked(
        self,
        environments: EnvironmentService,
        fake_controller: ServedFakeController,
    ) -> None:
        created = environments.create(REPO, "pilot-store")

        assert (created.status, created.name, created.repo, created.managed_by) == (
            "provisioning",
            "pilot-store",
            REPO,
            CLIENT_NAME,
        )
        assert fake_controller.environment(created.env_id).managed_by == CLIENT_NAME
        assert fake_controller.calls == ["POST /environments"]

    def test_with_no_name_it_is_unnamed(
        self,
        environments: EnvironmentService,
        fake_controller: ServedFakeController,
    ) -> None:
        created = environments.create(REPO, None)

        assert created.name is None
        assert fake_controller.calls == ["POST /environments"]

    @pytest.mark.parametrize(
        ("refusal", "repo", "problem_type"),
        [
            ("capped", REPO, ControllerProblemType.ADMISSION_BLOCKED),
            ("named", REPO, ControllerProblemType.NAME_CONFLICT),
            (
                "not-whitelisted",
                REPO,
                ControllerProblemType.NAMESPACE_NOT_WHITELISTED,
            ),
            ("invalid", "no-owner", ControllerProblemType.VALIDATION_ERROR),
        ],
    )
    def test_a_refusal_is_the_controllers_problem_unretried(
        self,
        environments: EnvironmentService,
        fake_controller: ServedFakeController,
        refusal: str,
        repo: str,
        problem_type: ControllerProblemType,
    ) -> None:
        """A name the fleet holds among them: the core takes no other."""
        if refusal == "capped":
            fake_controller.capped()
        elif refusal == "named":
            fake_controller.add_environment("operators-env", name="pilot-store")
        elif refusal == "not-whitelisted":
            fake_controller.not_whitelisted("example")

        with pytest.raises(ControllerProblem) as raised:
            environments.create(repo, "pilot-store")

        assert raised.value.problem_type is problem_type
        assert fake_controller.calls == ["POST /environments"]


class TestRecordCreated:
    @pytest.mark.parametrize("use", list(EnvironmentUse))
    def test_the_row_is_pilots_own_of_its_use_its_claim_the_creates(
        self,
        environments: EnvironmentService,
        fake_controller: ServedFakeController,
        session: Session,
        use: EnvironmentUse,
    ) -> None:
        created = environments.create(REPO, "camp")
        before = datetime.now(UTC)

        environments.record_created(session, created, REPO, use)

        row = environment_row(session, created.env_id)
        assert row is not None
        assert (row.use_code, row.name, row.repo, row.exempt, row.last_state) == (
            use,
            "camp",
            REPO,
            False,
            "provisioning",
        )
        assert row.server_created_at is not None and row.server_created_at >= before
        assert row.server_started_at == row.server_created_at
        assert (row.started_pod_at, row.stop_due_at, row.delete_due_at) == (
            None,
            None,
            None,
        )

    def test_the_row_is_the_callers_to_commit(
        self,
        environments: EnvironmentService,
        fake_controller: ServedFakeController,
        session: Session,
    ) -> None:
        created = environments.create(REPO, "camp")

        environments.record_created(session, created, REPO, EnvironmentUse.STORE)
        session.rollback()

        assert environment_row(session, created.env_id) is None


class TestSettle:
    def test_a_created_environment_settled_running_takes_its_pod_as_the_claims(
        self,
        environments: EnvironmentService,
        fake_controller: ServedFakeController,
        session: Session,
    ) -> None:
        created = environments.create(REPO, "camp")
        environments.record_created(session, created, REPO, EnvironmentUse.POOL)

        settled = environments.settle(created.env_id)

        assert settled.status == "running"
        row = environment_row(session, created.env_id)
        assert row is not None
        assert row.started_pod_at == _pod(fake_controller, created.env_id)
        # Nothing runs or starts there: the timer covers it.
        assert _armed_around(row, row.server_created_at or datetime.now(UTC))
        (wait,) = fake_controller.calls[1:]
        assert wait.startswith(f"GET /environments/{created.env_id}?wait=settled")

    @pytest.mark.parametrize("elsewhere", ["stopped-and-started", "recreated"])
    def test_one_of_pilots_own_settled_on_another_pod_keeps_its_claim_on_it(
        self,
        environments: EnvironmentService,
        fake_controller: ServedFakeController,
        session: Session,
        elsewhere: str,
    ) -> None:
        # Close-out B1: every pod of Pilot's own is Pilot's (§13.5), one
        # KubeCoder replaced among them.
        created = environments.create(REPO, "camp")
        environments.record_created(session, created, REPO, EnvironmentUse.POOL)
        environments.settle(created.env_id)
        started, old, _ = claim_of(environment_row(session, created.env_id))
        if elsewhere == "recreated":
            fake_controller.recreate_pod(created.env_id)
        else:
            fake_controller.set_status(created.env_id, "stopped")
        fake_controller.set_status(created.env_id, "running")

        environments.settle(created.env_id)

        pod = _pod(fake_controller, created.env_id)
        assert pod != old
        assert claim_of(environment_row(session, created.env_id))[:2] == (started, pod)

    @pytest.mark.parametrize("status", ["error", "stopped"])
    def test_a_bring_up_that_settles_other_than_running_is_the_starts_failure(
        self,
        environments: EnvironmentService,
        fake_controller: ServedFakeController,
        session: Session,
        status: str,
    ) -> None:
        fake_controller.settle_creates(status)
        created = environments.create(REPO, "camp")
        environments.record_created(session, created, REPO, EnvironmentUse.POOL)

        with pytest.raises(EnvironmentStartFailed, match=f"it settled {status}"):
            environments.settle(created.env_id)


class TestStart:
    def test_a_start_answered_202_marks_the_environment_pilots(
        self,
        environments: EnvironmentService,
        fake_controller: ServedFakeController,
        session: Session,
    ) -> None:
        fake_controller.add_environment(ENV, status="stopped")
        before = datetime.now(UTC)

        settled = environments.start(ENV)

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

        settled = environments.start(ENV)

        assert settled.status == "running"
        assert claim_of(environment_row(session)) == NO_CLAIM

    def test_a_200_over_a_claim_on_its_pod_keeps_it(
        self,
        environments: EnvironmentService,
        fake_controller: ServedFakeController,
        session: Session,
    ) -> None:
        fake_controller.add_environment(ENV, status="stopped")
        environments.start(ENV)
        claim = claim_of(environment_row(session))[:2]

        environments.start(ENV)  # answered 200: Pilot's bring-up runs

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
        environments.start(ENV)
        fake_controller.set_status(ENV, "stopped")
        fake_controller.set_status(ENV, "running")

        environments.start(ENV)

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

        environments.start(ENV)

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
        environments.start(ENV)
        old = claim_of(environment_row(session))
        fake_controller.set_status(ENV, "stopped")

        environments.start(ENV)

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

        environments.start(ENV)

        assert _armed_around(environment_row(session), before)

    def test_a_start_for_a_session_starting_there_arms_nothing(
        self,
        environments: EnvironmentService,
        fake_controller: ServedFakeController,
        session: Session,
        project: Project,
    ) -> None:
        fake_controller.add_environment(ENV, status="stopped")
        environments.ensure_environment(session, ENV)
        agent_session(session, project, SessionState.STARTING)

        environments.start(ENV)

        row = environment_row(session)
        assert row is not None and row.server_started_at is not None
        assert row.stop_due_at is None

    def test_admission_blocked_is_the_starts_failure(
        self,
        environments: EnvironmentService,
        fake_controller: ServedFakeController,
        session: Session,
    ) -> None:
        fake_controller.add_environment(ENV, status="stopped")
        fake_controller.capped(ENV)

        with pytest.raises(EnvironmentStartFailed, match="refused it") as raised:
            environments.start(ENV)

        assert raised.value.env_id == ENV
        assert isinstance(raised.value.__cause__, ControllerProblem)
        row = environment_row(session)
        assert row is not None and row.server_started_at is None
        assert fake_controller.calls[-1] == f"POST /environments/{ENV}/start"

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
            environments.start(ENV)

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
            environments.start(ENV)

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
            environments.start(ENV)

        assert claim_of(environment_row(session)) == NO_CLAIM

    def test_another_conflict_is_the_controllers_problem(
        self,
        environments: EnvironmentService,
        fake_controller: ServedFakeController,
    ) -> None:
        fake_controller.add_environment(ENV, status="deleting")

        with pytest.raises(ControllerProblem) as raised:
            environments.start(ENV)

        assert not isinstance(raised.value, EnvironmentStartFailed)
        assert raised.value.problem_type is ControllerProblemType.CONFLICT

    def test_the_mark_commits_before_the_wait(
        self,
        committed_app: Flask,
        committed_controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        supervise: Supervise,
    ) -> None:
        container = committed_app.container
        service = _service(container, supervise)
        fake_controller.add_environment(ENV, status="stopped")
        fake_controller.settle_starts(ENV, None)

        outcome = in_thread(lambda: service.start(ENV))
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
        supervise: Supervise,
    ) -> None:
        container = committed_app.container
        service = _service(container, supervise)
        fake_controller.add_environment(ENV, status="stopped")
        fake_controller.settle_starts(ENV, None)

        outcome = in_thread(lambda: service.start(ENV))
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

        settled = environments.reset(ENV)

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
        fake = _SlowStop()
        try:
            client_of(container, fake)
            service = _service(container, supervise)
            pool_environment(session, state=state)
            fake.add_environment(ENV, status=state)

            settled = service.reset(ENV)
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
        fake = _SlowStop(stop_settles_to=settles)
        try:
            client_of(container, fake)
            service = _service(container, supervise)
            pool_environment(session, state="running")
            fake.add_environment(ENV, status="running")

            with pytest.raises(
                EnvironmentStartFailed, match=f"it settled {settles} after its stop"
            ):
                service.reset(ENV)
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
        fake = _SlowStop(stop_settles_to="stopping")
        try:
            client_of(container, fake)
            service = _service(container, supervise)
            pool_environment(session, state="running")
            fake.add_environment(ENV, status="running")

            with pytest.raises(ExternalServiceException) as raised:
                service.reset(ENV)
        finally:
            fake.close()

        assert not isinstance(raised.value, EnvironmentStartFailed)
        assert "still stopping when the wait for its stop ran out" in str(raised.value)
        assert f"POST /environments/{ENV}/reset" not in fake.calls

    def test_admission_blocked_is_the_starts_failure(
        self,
        environments: EnvironmentService,
        fake_controller: ServedFakeController,
        session: Session,
    ) -> None:
        pool_environment(session)
        fake_controller.add_environment(ENV, status="stopped")
        fake_controller.capped(ENV)

        with pytest.raises(EnvironmentStartFailed, match="refused its reset") as raised:
            environments.reset(ENV)

        assert raised.value.env_id == ENV
        assert isinstance(raised.value.__cause__, ControllerProblem)
        assert fake_controller.environment(ENV).resets == 0
        assert claim_of(environment_row(session)) == NO_CLAIM
        assert fake_controller.calls[-1] == f"POST /environments/{ENV}/reset"

    def test_a_stop_refused_otherwise_is_the_controllers_problem(
        self,
        environments: EnvironmentService,
        fake_controller: ServedFakeController,
        session: Session,
    ) -> None:
        pool_environment(session, state="deleting")
        fake_controller.add_environment(ENV, status="deleting")

        with pytest.raises(ControllerProblem) as raised:
            environments.reset(ENV)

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
            environments.reset(ENV)

        assert fake_controller.environment(ENV).resets == 1

    def test_its_claim_commits_before_the_wait(
        self,
        committed_app: Flask,
        committed_controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        supervise: Supervise,
    ) -> None:
        # Review B3: a start cut in the wait reads the reset as made.
        container = committed_app.container
        service = _service(container, supervise)
        with scoped_session(container) as db:
            pool_environment(db)
        fake_controller.add_environment(ENV, status="stopped")
        fake_controller.settle_starts(ENV, None)

        outcome = in_thread(lambda: service.reset(ENV))
        wait_until(
            lambda: committed_column(container, "server_started_at") is not None,
            "claimed",
        )
        assert outcome.thread.is_alive()
        assert committed_column(container, "started_pod_at") is None
        fake_controller.set_status(ENV, "running")

        assert outcome.result().status == "running"
        assert committed_column(container, "started_pod_at") == _pod(fake_controller)


class TestArmShutdownTimer:
    def test_it_arms_an_environment_pilot_started_with_nothing_running_there(
        self, environments: EnvironmentService, session: Session, project: Project
    ) -> None:
        reported_environment(session)
        agent_session(session, project, SessionState.IDLE)
        agent_session(session, project, SessionState.ENDED)
        before = datetime.now(UTC)

        environments.arm_shutdown_timer(session, ENV)

        assert _armed_around(environment_row(session), before)

    def test_a_turns_end_renews_the_deadline(
        self, environments: EnvironmentService, session: Session
    ) -> None:
        reported_environment(session, due=datetime.now(UTC) + timedelta(minutes=1))
        before = datetime.now(UTC)

        environments.arm_shutdown_timer(session, ENV)

        assert _armed_around(environment_row(session), before)

    @pytest.mark.parametrize(
        ("started", "exempt", "state"),
        [
            (False, False, None),
            (True, True, None),
            (True, False, SessionState.RUNNING),
            (True, False, SessionState.STARTING),
        ],
        ids=["not-pilots", "exempt", "a-session-running", "a-session-starting"],
    )
    def test_it_never_arms_what_is_not_the_servers_to_stop(
        self,
        environments: EnvironmentService,
        session: Session,
        project: Project,
        started: bool,
        exempt: bool,
        state: SessionState | None,
    ) -> None:
        reported_environment(session, started=started, exempt=exempt)
        if state is not None:
            agent_session(session, project, state)

        environments.arm_shutdown_timer(session, ENV)

        row = environment_row(session)
        assert row is not None and row.stop_due_at is None

    def test_two_sessions_ending_at_once_leave_it_armed(
        self, committed_app: Flask, supervise: Supervise
    ) -> None:
        container = committed_app.container
        service = _service(container, supervise)
        with scoped_session(container) as db:
            reported_environment(db)
            project = invented_project(db)
            first_id = agent_session(db, project, SessionState.RUNNING).id
            second_id = agent_session(db, project, SessionState.RUNNING).id
        maker = container.session_maker()
        first, second = maker(), maker()
        try:
            # Each Session's turn ends in a transaction of its own, which arms
            # the timer before it commits.
            _end_turn(first, first_id)
            service.arm_shutdown_timer(first, ENV)
            _end_turn(second, second_id)
            arming = in_thread(lambda: _arm_and_commit(service, second))
            wait_until(lambda: lock_waits(container) == 1, "waiting on the row")

            # The first saw the second Session still running.
            assert committed_column(container, "stop_due_at") is None
            first.commit()
            arming.result()
        finally:
            first.close()
            second.close()

        assert committed_column(container, "stop_due_at") is not None


class TestClearShutdownTimer:
    def test_a_session_starting_there_clears_the_deadline(
        self, environments: EnvironmentService, session: Session
    ) -> None:
        reported_environment(session, due=datetime.now(UTC) + timedelta(minutes=1))

        environments.clear_shutdown_timer(session, ENV)

        row = environment_row(session)
        assert row is not None
        assert row.stop_due_at is None
        assert row.server_started_at is not None


class TestShutdownTimer:
    def test_it_is_a_timer_that_needs_the_controller(
        self, app: Flask, supervise: Supervise
    ) -> None:
        supervisor, coordinator = supervise(app.container, controller_configured=False)
        EnvironmentService(
            container=app.container,
            supervisor=supervisor,
            stop_after_seconds=60,
        )

        with listening("app.services.supervisor") as log:
            coordinator.fire_startup()

        assert log.matching(r"No controller configured.*") == [
            "No controller configured (CONTROLLER_URL unset): the jobs and timers "
            f"that need one do not start ({SHUTDOWN_TIMER})"
        ]

    def test_it_stops_an_overdue_environment_pilot_started(
        self,
        environments: EnvironmentService,
        fake_controller: ServedFakeController,
        session: Session,
    ) -> None:
        fake_controller.add_environment(ENV, status="running")
        reported_environment(session, pod=_pod(fake_controller), due=past_due())

        environments.run_shutdown_timer(session)

        assert fake_controller.environment(ENV).status == "stopped"
        assert fake_controller.calls == [
            f"GET /environments/{ENV}",
            f"POST /environments/{ENV}/stop",
        ]
        assert claim_of(environment_row(session)) == NO_CLAIM

    def test_one_bound_by_an_open_registered_document_is_stopped(
        self,
        environments: EnvironmentService,
        fake_controller: ServedFakeController,
        session: Session,
        container: ServiceContainer,
        project: Project,
    ) -> None:
        # F65.1: it waits stopped for its documents' answers.
        fake_controller.add_environment(ENV, status="running")
        reported_environment(session, pod=_pod(fake_controller), due=past_due())
        run = agent_session(session, project, SessionState.IDLE)
        registered_document(session, container, project, run, "published")

        environments.run_shutdown_timer(session)

        assert fake_controller.environment(ENV).status == "stopped"

    @pytest.mark.parametrize("pilots_200", [False, True])
    def test_a_bring_up_someone_stopped_and_started_again_is_never_stopped(
        self,
        container: ServiceContainer,
        controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        supervise: Supervise,
        session: Session,
        pilots_200: bool,
    ) -> None:
        # 007's close-out D2, as the reviewer witnessed it: Pilot's 202,
        # someone's stop and start, then Pilot's 200 or none, the tick. No time
        # to stand idle, so the tick is due at once.
        service = _service(container, supervise, stop_after=timedelta(0))
        fake_controller.add_environment(ENV, status="stopped")
        service.start(ENV)
        fake_controller.set_status(ENV, "stopped")
        fake_controller.set_status(ENV, "running")
        if pilots_200:
            service.start(ENV)

        service.run_shutdown_timer(session)
        service.run_shutdown_timer(session)

        assert _stops(fake_controller) == []
        assert fake_controller.environment(ENV).status == "running"
        assert claim_of(environment_row(session)) == NO_CLAIM

    def test_pilots_own_bring_up_left_idle_is_stopped(
        self,
        container: ServiceContainer,
        controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        supervise: Supervise,
        session: Session,
    ) -> None:
        service = _service(container, supervise, stop_after=timedelta(0))
        fake_controller.add_environment(ENV, status="stopped")
        service.start(ENV)
        service.start(ENV)  # answered 200: Pilot's own pod runs

        service.run_shutdown_timer(session)

        assert fake_controller.environment(ENV).status == "stopped"
        assert claim_of(environment_row(session)) == NO_CLAIM

    @pytest.mark.parametrize("settle", ["cut", "run-out"])
    def test_a_start_cut_before_its_settle_keeps_its_claim(
        self,
        container: ServiceContainer,
        controller_client: ControllerClient,
        supervise: Supervise,
        session: Session,
        settle: str,
    ) -> None:
        # Review O1: Pilot's 202, the settle cut or run out before a pod, the
        # resumed start's 200, and the environment stopped once idle past the
        # timer.
        fake = _SettleCut() if settle == "cut" else _SettleRunOut()
        try:
            client_of(container, fake)
            service = _service(container, supervise, stop_after=timedelta(0))
            fake.add_environment(ENV, status="stopped")
            with pytest.raises(ExternalServiceException):
                service.start(ENV)
            row = environment_row(session)
            assert row is not None and row.server_started_at is not None
            assert row.started_pod_at is None

            service.start(ENV)  # answered 200: the cut start's bring-up runs
            assert claim_of(environment_row(session))[1] == _pod(fake)
            service.run_shutdown_timer(session)
        finally:
            fake.close()

        assert fake.environment(ENV).status == "stopped"
        assert claim_of(environment_row(session)) == NO_CLAIM

    def test_a_bring_up_that_settled_stopped_claims_no_later_pod(
        self,
        container: ServiceContainer,
        controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        supervise: Supervise,
        session: Session,
    ) -> None:
        # Review r1, F1: Pilot's 202 settled stopped, someone's start, Pilot's
        # 200, the tick.
        service = _service(container, supervise, stop_after=timedelta(0))
        fake_controller.add_environment(ENV, status="stopped")
        fake_controller.settle_starts(ENV, "stopped")
        with pytest.raises(EnvironmentStartFailed):
            service.start(ENV)
        fake_controller.settle_starts(ENV, None)
        fake_controller.set_status(ENV, "running")

        service.start(ENV)
        service.run_shutdown_timer(session)

        assert _stops(fake_controller) == []
        assert fake_controller.environment(ENV).status == "running"
        assert claim_of(environment_row(session)) == NO_CLAIM

    @pytest.mark.parametrize(
        "elsewhere", ["stopped", "stopped-and-started", "recreated"]
    )
    def test_a_pod_not_the_claims_is_not_stopped(
        self,
        environments: EnvironmentService,
        fake_controller: ServedFakeController,
        session: Session,
        elsewhere: str,
    ) -> None:
        fake_controller.add_environment(ENV, status="running")
        reported_environment(session, pod=_pod(fake_controller), due=past_due())
        if elsewhere == "stopped":
            fake_controller.set_status(ENV, "stopped")
        elif elsewhere == "stopped-and-started":
            fake_controller.set_status(ENV, "stopped")
            fake_controller.set_status(ENV, "running")
        else:
            fake_controller.recreate_pod(ENV)
            fake_controller.set_status(ENV, "running")

        environments.run_shutdown_timer(session)

        assert fake_controller.calls == [f"GET /environments/{ENV}"]
        assert claim_of(environment_row(session)) == NO_CLAIM

    @pytest.mark.parametrize(
        "elsewhere", ["stopped", "stopped-and-started", "recreated"]
    )
    def test_pilots_own_is_stopped_whatever_pod_runs_there(
        self,
        environments: EnvironmentService,
        fake_controller: ServedFakeController,
        session: Session,
        project: Project,
        elsewhere: str,
    ) -> None:
        # Close-out B1: the pod replaced under a work item that has since
        # ended, every pod of Pilot's own being Pilot's (§13.5).
        fake_controller.add_environment(ENV, status="running")
        row = pool_environment(session, state="running", claimed=True)
        row.started_pod_at = _pod(fake_controller)
        row.stop_due_at = past_due()
        agent_session(session, project, SessionState.STOPPED)
        if elsewhere == "recreated":
            fake_controller.recreate_pod(ENV)
            fake_controller.set_status(ENV, "running")
        else:
            fake_controller.set_status(ENV, "stopped")
            if elsewhere == "stopped-and-started":
                fake_controller.set_status(ENV, "running")

        environments.run_shutdown_timer(session)

        assert fake_controller.calls == [f"POST /environments/{ENV}/stop"]
        assert fake_controller.environment(ENV).status == "stopped"
        assert claim_of(environment_row(session)) == NO_CLAIM

    def test_a_container_restart_leaves_the_pod_the_claims(
        self,
        environments: EnvironmentService,
        fake_controller: ServedFakeController,
        session: Session,
    ) -> None:
        fake_controller.add_environment(ENV, status="running")
        reported_environment(session, pod=_pod(fake_controller), due=past_due())
        fake_controller.restart(ENV)
        fake_controller.set_status(ENV, "running")

        environments.run_shutdown_timer(session)

        assert fake_controller.environment(ENV).status == "stopped"
        assert claim_of(environment_row(session)) == NO_CLAIM

    def test_a_pod_whose_start_is_unknown_is_not_stopped(
        self, container: ServiceContainer, supervise: Supervise, session: Session
    ) -> None:
        fake = _UnknownPodStart()
        try:
            client_of(container, fake)
            fake.add_environment(ENV, status="running")
            reported_environment(session, pod=_pod(fake), due=past_due())

            _service(container, supervise).run_shutdown_timer(session)
        finally:
            fake.close()

        assert _stops(fake) == []
        assert claim_of(environment_row(session)) == NO_CLAIM

    def test_a_claim_with_no_pod_ends_with_no_stop(
        self,
        environments: EnvironmentService,
        fake_controller: ServedFakeController,
        session: Session,
        project: Project,
    ) -> None:
        # As rows written before the claim had its pod hold it.
        fake_controller.add_environment(ENV, status="running")
        reported_environment(session, due=past_due())
        agent_session(session, project, SessionState.FAILED)

        environments.run_shutdown_timer(session)

        assert fake_controller.calls == []
        assert claim_of(environment_row(session)) == NO_CLAIM

    def test_a_claim_with_no_pod_lasts_while_a_start_waits_there(
        self,
        environments: EnvironmentService,
        fake_controller: ServedFakeController,
        session: Session,
        project: Project,
    ) -> None:
        fake_controller.add_environment(ENV, status="running")
        claim = claim_of(reported_environment(session, due=past_due()))
        agent_session(session, project, SessionState.HELD)

        environments.run_shutdown_timer(session)

        assert fake_controller.calls == []
        assert claim_of(environment_row(session)) == claim

    def test_it_leaves_one_not_yet_due(
        self,
        environments: EnvironmentService,
        fake_controller: ServedFakeController,
        session: Session,
    ) -> None:
        fake_controller.add_environment(ENV, status="running")
        due = datetime.now(UTC) + timedelta(minutes=1)
        reported_environment(session, due=due)

        environments.run_shutdown_timer(session)

        assert fake_controller.calls == []
        row = environment_row(session)
        assert row is not None and row.stop_due_at == due

    def test_an_environment_pilot_did_not_start_is_never_stopped(
        self,
        environments: EnvironmentService,
        fake_controller: ServedFakeController,
        session: Session,
    ) -> None:
        fake_controller.add_environment(ENV, status="running")
        environments.start(ENV)  # answered 200: running already
        row = environment_row(session)
        assert row is not None and row.stop_due_at is None
        # Even a deadline the timer never sets does not stop it.
        row.stop_due_at = past_due()
        session.flush()

        environments.run_shutdown_timer(session)

        assert _stops(fake_controller) == []
        assert fake_controller.environment(ENV).status == "running"

    def test_an_exempt_environment_is_never_stopped(
        self,
        environments: EnvironmentService,
        fake_controller: ServedFakeController,
        session: Session,
    ) -> None:
        fake_controller.add_environment(ENV, status="stopped", exempt=True)
        environments.start(ENV)  # answered 202: Pilot started it
        row = environment_row(session)
        assert row is not None and row.server_started_at is not None
        assert row.stop_due_at is None
        row.stop_due_at = past_due()
        session.flush()

        environments.run_shutdown_timer(session)

        assert _stops(fake_controller) == []
        assert fake_controller.environment(ENV).status == "running"

    @pytest.mark.parametrize("state", [SessionState.RUNNING, SessionState.STARTING])
    def test_an_environment_where_a_session_runs_is_never_stopped(
        self,
        environments: EnvironmentService,
        fake_controller: ServedFakeController,
        session: Session,
        project: Project,
        state: SessionState,
    ) -> None:
        fake_controller.add_environment(ENV, status="running")
        reported_environment(session, due=past_due())
        agent_session(session, project, state)

        environments.run_shutdown_timer(session)

        assert _stops(fake_controller) == []
        assert fake_controller.environment(ENV).status == "running"

    def test_it_arms_what_a_restart_left_unarmed(
        self,
        environments: EnvironmentService,
        fake_controller: ServedFakeController,
        session: Session,
        project: Project,
    ) -> None:
        # A restart between the last Session's end and its arm.
        reported_environment(session)
        agent_session(session, project, SessionState.IDLE)
        reported_environment(session, "env-busy")
        agent_session(session, project, SessionState.RUNNING, "env-busy")
        reported_environment(session, "env-exempt", exempt=True)
        reported_environment(session, "env-not-pilots", started=False)
        before = datetime.now(UTC)

        environments.run_shutdown_timer(session)

        assert _armed_around(environment_row(session), before)
        for env_id in ("env-busy", "env-exempt", "env-not-pilots"):
            row = environment_row(session, env_id)
            assert row is not None and row.stop_due_at is None, env_id
        assert fake_controller.calls == []

    def test_a_session_start_that_failed_leaves_its_environment_stopped(
        self,
        container: ServiceContainer,
        controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        supervise: Supervise,
        session: Session,
        project: Project,
    ) -> None:
        # Review r1, B2: the start Pilot made for a Session whose start then
        # fails (F125). No time to stand idle, so the next tick is overdue.
        service = EnvironmentService(
            container=container,
            supervisor=supervise(container)[0],
            stop_after_seconds=0,
        )
        fake_controller.add_environment(ENV, status="stopped")
        service.ensure_environment(session, ENV)
        starting = agent_session(session, project, SessionState.STARTING)
        service.start(ENV)
        row = environment_row(session)
        assert row is not None and row.stop_due_at is None

        starting.state_code = SessionState.FAILED
        session.flush()
        service.arm_shutdown_timer(session, ENV)
        row = environment_row(session)
        assert row is not None and row.stop_due_at is not None
        service.run_shutdown_timer(session)

        assert fake_controller.environment(ENV).status == "stopped"
        row = environment_row(session)
        assert row is not None
        assert (row.stop_due_at, row.server_started_at) == (None, None)

    def test_an_environment_the_controller_no_longer_has_is_cleared(
        self,
        environments: EnvironmentService,
        fake_controller: ServedFakeController,
        session: Session,
    ) -> None:
        reported_environment(session, pod=datetime.now(UTC), due=past_due())

        environments.run_shutdown_timer(session)

        assert fake_controller.calls == [f"GET /environments/{ENV}"]
        assert claim_of(environment_row(session)) == NO_CLAIM

    def test_an_environment_gone_before_its_stop_is_cleared(
        self, container: ServiceContainer, supervise: Supervise, session: Session
    ) -> None:
        fake = _StopHook()
        try:
            client_of(container, fake)
            fake.add_environment(ENV, status="running")
            reported_environment(session, pod=_pod(fake), due=past_due())
            fake.during_stop = lambda: fake.remove_environment(ENV)

            with listening("app.services.environment_service") as log:
                _service(container, supervise).run_shutdown_timer(session)
        finally:
            fake.close()

        assert _stops(fake) == [f"POST /environments/{ENV}/stop"]
        assert log.matching(rf"Environment {ENV} is gone: .*")
        assert claim_of(environment_row(session)) == NO_CLAIM

    def test_a_stop_the_controller_refuses_keeps_the_deadline(
        self,
        environments: EnvironmentService,
        fake_controller: ServedFakeController,
        session: Session,
    ) -> None:
        fake_controller.add_environment(ENV, status="deleting")
        due = past_due()
        reported_environment(session, pod=_pod(fake_controller), due=due)

        with pytest.raises(ControllerProblem) as raised:
            environments.run_shutdown_timer(session)

        assert raised.value.problem_type is ControllerProblemType.CONFLICT
        row = environment_row(session)
        assert row is not None and row.stop_due_at == due

    def test_two_ticks_at_once_stop_an_environment_once(
        self, committed_app: Flask, supervise: Supervise
    ) -> None:
        container = committed_app.container
        fake = _StopHook()
        try:
            client_of(container, fake)
            service = _service(container, supervise)
            fake.add_environment(ENV, status="running")
            with scoped_session(container) as db:
                reported_environment(db, pod=_pod(fake), due=past_due())
            other: list[Outcome] = []

            def other_tick() -> None:
                # Another process's tick, while this one holds the row.
                other.append(in_thread(lambda: _tick(container, service)))
                other[0].result()

            fake.during_stop = other_tick
            _tick(container, service)
        finally:
            fake.close()

        assert _stops(fake) == [f"POST /environments/{ENV}/stop"]
        assert committed_column(container, "server_started_at") is None
        assert committed_column(container, "started_pod_at") is None


class _StopHook(ServedFakeController):
    """The fake, running `during_stop` once while it answers a stop."""

    def __init__(self) -> None:
        super().__init__(keepalive_seconds=0.2)
        self.during_stop: Callable[[], None] | None = None

    def _stop(self, request: Request, env_id: str) -> Response:
        hook, self.during_stop = self.during_stop, None
        if hook is not None:
            hook()
        return super()._stop(request, env_id)


class _SlowStop(ServedFakeController):
    """The fake, whose stop leaves the environment `stopping` until a settled
    `GET` finds it `stop_settles_to`; `stopping` there answers as a wait run
    out does."""

    def __init__(self, stop_settles_to: EnvironmentStatus = "stopped") -> None:
        super().__init__(keepalive_seconds=0.2)
        self.stop_settles_to = stop_settles_to

    def _stop(self, request: Request, env_id: str) -> Response:
        response = super()._stop(request, env_id)
        if response.status_code == 202:
            self.set_status(env_id, "stopping")
        return response

    def _get_environment(self, request: Request, env_id: str) -> Response:
        stopping = self.environment(env_id).status == "stopping"
        if stopping and request.args.get("wait") == "settled":
            if self.stop_settles_to == "stopping":
                return Response(
                    json.dumps(self.environment(env_id).to_json()),
                    status=200,
                    content_type="application/json",
                )
            self.set_status(env_id, self.stop_settles_to)
        return super()._get_environment(request, env_id)


class _SettleCut(ServedFakeController):
    """The fake, answering the first settle's `GET` with an ingress's 503, as a
    start cut between its `202` and its settle leaves it."""

    def __init__(self) -> None:
        super().__init__(keepalive_seconds=0.2)
        self._cut = True

    def _get_environment(self, request: Request, env_id: str) -> Response:
        if self._cut and request.args.get("wait") == "settled":
            self._cut = False
            return Response("upstream unavailable", status=503)
        return super()._get_environment(request, env_id)


class _SettleRunOut(ServedFakeController):
    """The fake, answering the first settle's `GET` as a wait run out before
    the bring-up had a pod: `starting`, no pod."""

    def __init__(self) -> None:
        super().__init__(keepalive_seconds=0.2)
        self._run_out = True

    def _get_environment(self, request: Request, env_id: str) -> Response:
        response = super()._get_environment(request, env_id)
        if not (self._run_out and request.args.get("wait") == "settled"):
            return response
        self._run_out = False
        body = response.get_json()
        body["status"] = "starting"
        body["pod"] = None
        return Response(json.dumps(body), status=200, content_type="application/json")


class _UnknownPodStart(ServedFakeController):
    """The fake, reporting a pod with no `startedAt`."""

    def __init__(self) -> None:
        super().__init__(keepalive_seconds=0.2)

    def _get_environment(self, request: Request, env_id: str) -> Response:
        response = super()._get_environment(request, env_id)
        body = response.get_json()
        body["pod"]["startedAt"] = None
        return Response(
            json.dumps(body),
            status=response.status_code,
            content_type="application/json",
        )


def _service(
    container: ServiceContainer,
    supervise: Supervise,
    stop_after: timedelta = STOP_AFTER,
) -> EnvironmentService:
    return EnvironmentService(
        container=container,
        supervisor=supervise(container)[0],
        stop_after_seconds=stop_after.total_seconds(),
    )


def _tick(container: ServiceContainer, service: EnvironmentService) -> None:
    with scoped_session(container) as db:
        service.run_shutdown_timer(db)


def _end_turn(db: Session, session_id: uuid.UUID) -> None:
    db.execute(
        update(AgentSession)
        .where(AgentSession.id == session_id)
        .values(state_code=SessionState.IDLE)
    )


def _arm_and_commit(service: EnvironmentService, db: Session) -> None:
    service.arm_shutdown_timer(db, ENV)
    db.commit()


def _callers(method: str) -> set[tuple[str, str]]:
    """Each module of the app and function in it that calls a method named
    `method`, a provider's `db_session.reset()` left out."""
    root = Path(environment_service.__file__).parents[1]
    found = set()
    for path in sorted(root.rglob("*.py")):
        for function in ast.walk(ast.parse(path.read_text())):
            if not isinstance(function, ast.FunctionDef):
                continue
            for node in ast.walk(function):
                if (
                    isinstance(node, ast.Call)
                    and isinstance(node.func, ast.Attribute)
                    and node.func.attr == method
                    and not (
                        isinstance(node.func.value, ast.Attribute)
                        and node.func.value.attr == "db_session"
                    )
                ):
                    found.add((path.relative_to(root).as_posix(), function.name))
    return found


class TestResetCallers:
    """Nothing but the store's update resets an environment Pilot did not
    create (design 5's Risks, D6; F144.3; DB 239)."""

    def test_the_controllers_reset_is_asked_by_the_services_reset_alone(self) -> None:
        assert _callers("reset_environment") == {
            ("services/environment_service.py", "reset")
        }

    def test_the_services_reset_is_a_start_in_pilots_own_and_the_stores_update(
        self,
    ) -> None:
        """A start resets an environment it took, Pilot's own (`_take`), or
        one it was placed in whose reset is still to make, which the start
        fails unless it is Pilot's own (NOT_PILOTS); the store's update
        resets the store, by its setting's id."""
        assert _callers("reset") == {
            ("services/session_start_service.py", "_bring_up"),
            ("services/store_updater.py", "_reset"),
        }
