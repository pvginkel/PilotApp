"""Environments on demand, the core every use of Pilot's own shares: the managed create and the settle (design 2 §13.2, §13.3, §13.5; F88.1, F73.1; DB 233, 239)."""

from datetime import UTC, datetime, timedelta

import pytest
from flask import Flask
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import scoped_session
from app.models import Environment
from app.models.reference import EnvironmentUse
from app.services.container import ServiceContainer
from app.services.controller_client import ControllerClient
from app.services.controller_shapes import ControllerProblem, ControllerProblemType
from app.services.environment_service import (
    ClaimedStart,
    EnvironmentService,
    EnvironmentStartFailed,
)
from app.services.fake_controller import FakeController
from app.services.fake_controller_records import CLIENT_NAME
from tests.services.environment_service.support import (
    OTHER,
    _armed_around,
    _pod,
    _service,
    _unreported,
)
from tests.support.environments import (
    ENV,
    REPO,
    STOP_AFTER,
    claim_of,
    environment_row,
    idle_pool_environment,
    reported_environment,
)
from tests.support.fake_controller import ServedFakeController
from tests.support.publications import whole


def _stops(fake: FakeController, env_id: str = ENV) -> list[str]:
    return [call for call in fake.calls if call == f"POST /environments/{env_id}/stop"]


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
        fake_controller.add_environment(
            ENV, name="Alpha", repo="example/Downloads", status="running"
        )

        environments.ensure_reported(session, ENV)

        row = environment_row(session)
        assert row is not None
        assert (row.name, row.last_state, row.exempt) == ("Alpha", "running", False)
        assert (row.use_code, row.repo) == (None, "example/Downloads")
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
    ) -> None:
        # A placement by name asks before the Project's lock, and reads the
        # controller after it: a lock held here would be held across both.
        container = committed_app.container
        service = _service(container)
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
        created = environments.create(REPO, "pilot-store", ClaimedStart(environments))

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
        created = environments.create(REPO, None, ClaimedStart(environments))

        assert created.name is None
        assert fake_controller.calls == ["POST /environments"]

    @pytest.mark.parametrize(
        ("refusal", "repo", "problem_type"),
        [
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
        if refusal == "named":
            fake_controller.add_environment("operators-env", name="pilot-store")
        elif refusal == "not-whitelisted":
            fake_controller.not_whitelisted("example")

        with pytest.raises(ControllerProblem) as raised:
            environments.create(repo, "pilot-store", ClaimedStart(environments))

        assert raised.value.problem_type is problem_type
        assert fake_controller.calls == ["POST /environments"]

    def test_a_refusal_at_the_nodes_cap_is_made_again_once_room_is_made(
        self,
        environments: EnvironmentService,
        fake_controller: ServedFakeController,
        session: Session,
    ) -> None:
        idle_pool_environment(session, fake_controller, OTHER)
        fake_controller.capped()

        created = environments.create(REPO, "pilot-store", ClaimedStart(environments))

        assert created.name == "pilot-store"
        assert fake_controller.environment(OTHER).status == "stopped"
        assert fake_controller.calls.count("POST /environments") == 2

    @pytest.mark.parametrize(("room", "creates"), [(False, 1), (True, 2)])
    def test_a_refusal_at_the_nodes_cap_room_does_not_lift_is_the_controllers_problem(
        self,
        environments: EnvironmentService,
        fake_controller: ServedFakeController,
        session: Session,
        room: bool,
        creates: int,
    ) -> None:
        """Nothing to stop, or a second refusal once one is stopped."""
        if room:
            idle_pool_environment(session, fake_controller, OTHER)
        fake_controller.capped(max_environments=0)

        with pytest.raises(ControllerProblem) as raised:
            environments.create(REPO, "pilot-store", ClaimedStart(environments))

        assert raised.value.problem_type is ControllerProblemType.ADMISSION_BLOCKED
        assert fake_controller.calls.count("POST /environments") == creates


class TestRecordCreated:
    @pytest.mark.parametrize("use", list(EnvironmentUse))
    def test_the_row_is_pilots_own_of_its_use_its_claim_the_creates(
        self,
        environments: EnvironmentService,
        fake_controller: ServedFakeController,
        session: Session,
        use: EnvironmentUse,
    ) -> None:
        created = environments.create(REPO, "camp", ClaimedStart(environments))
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
        created = environments.create(REPO, "camp", ClaimedStart(environments))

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
        created = environments.create(REPO, "camp", ClaimedStart(environments))
        environments.record_created(session, created, REPO, EnvironmentUse.POOL)

        settled = environments.settle(created.env_id, ClaimedStart(environments))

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
        created = environments.create(REPO, "camp", ClaimedStart(environments))
        environments.record_created(session, created, REPO, EnvironmentUse.POOL)
        environments.settle(created.env_id, ClaimedStart(environments))
        started, old, _ = claim_of(environment_row(session, created.env_id))
        if elsewhere == "recreated":
            fake_controller.recreate_pod(created.env_id)
        else:
            fake_controller.set_status(created.env_id, "stopped")
        fake_controller.set_status(created.env_id, "running")

        environments.settle(created.env_id, ClaimedStart(environments))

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
        created = environments.create(REPO, "camp", ClaimedStart(environments))
        environments.record_created(session, created, REPO, EnvironmentUse.POOL)

        with pytest.raises(EnvironmentStartFailed, match=f"it settled {status}"):
            environments.settle(created.env_id, ClaimedStart(environments))
