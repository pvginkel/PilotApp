"""The idle stop, the upkeep sweep's rule for a running environment Pilot does
not hold (design 6 decisions 5 and 7; F171.1 to F171.3; DB 649's first case).

The rules that protect the most: what another client manages, what KubeCoder
exempts, the store, and what Pilot holds are never stopped
(`test_..._is_never_stopped`), nor one with a session working, nor one whose
sessions could not be read, nor one whose pod started within the threshold
(`TestIdleStop`; D323)."""

from datetime import UTC, datetime, timedelta

import pytest
from flask import Flask
from sqlalchemy.orm import Session
from werkzeug.wrappers import Request, Response

from app.database import scoped_session
from app.models import Project
from app.models.reference import SessionState
from app.services.container import ServiceContainer
from app.services.controller_client import (
    ControllerClient,
    ControllerProblem,
    ControllerProblemType,
    ControllerUnreachable,
    EnvironmentStatus,
    HeadlessCreateRequest,
)
from app.services.environment_idle_stop import IDLE_STOPS_TOTAL, IdleStop
from app.services.environment_service import lock_environment
from app.services.environment_upkeep import EnvironmentUpkeep
from app.services.fake_controller import CLIENT_NAME, FakeController
from tests.support.environments import (
    ENV,
    agent_session,
    environment_row,
    names_the_store,
    pool_environment,
    reported_environment,
    store_environment,
)
from tests.support.fake_controller import ServedFakeController, client_of
from tests.support.fake_sidecar import STORE_ENVIRONMENT_ID
from tests.support.supervisor import Supervise, listening, metric_value

IDLE_AFTER = timedelta(hours=2)
LISTED = "GET /environments"


def _idle_stop(
    container: ServiceContainer,
    supervise: Supervise,
    idle_after: timedelta | None = IDLE_AFTER,
) -> tuple[IdleStop, EnvironmentUpkeep]:
    upkeep = EnvironmentUpkeep(supervise(container)[0])
    rule = IdleStop(
        container=container,
        upkeep=upkeep,
        environment_store=container.environment_store(),
        idle_after_seconds=None if idle_after is None else idle_after.total_seconds(),
    )
    return rule, upkeep


@pytest.fixture
def idle(
    container: ServiceContainer,
    controller_client: ControllerClient,
    supervise: Supervise,
) -> IdleStop:
    return _idle_stop(container, supervise)[0]


def _unused_for(
    fake: FakeController,
    env_id: str = ENV,
    *,
    hours: float = 3,
    exempt: bool = False,
    managed_by: str | None = None,
) -> datetime:
    """A running environment of the fleet, last used `hours` ago, its pod
    started a day before that use; that use."""
    fake.add_environment(env_id, status="running", exempt=exempt, managed_by=managed_by)
    last_use = datetime.now(UTC).replace(microsecond=0) - timedelta(hours=hours)
    fake.environment(env_id).pod_started_at = last_use - timedelta(days=1)
    fake.last_use(env_id, at=last_use)
    return last_use


def _stops(fake: FakeController, env_id: str = ENV) -> list[str]:
    return [call for call in fake.calls if call == f"POST /environments/{env_id}/stop"]


class TestIdleStop:
    def test_it_stops_a_running_one_nobody_used_for_the_threshold(
        self, idle: IdleStop, fake_controller: ServedFakeController, session: Session
    ) -> None:
        last_use = _unused_for(fake_controller)
        stops = metric_value(IDLE_STOPS_TOTAL)

        with listening("app.services.environment_idle_stop") as log:
            idle.run(session)

        assert fake_controller.calls == [
            LISTED,
            f"GET /environments/{ENV}/sessions",
            f"POST /environments/{ENV}/stop",
        ]
        assert fake_controller.environment(ENV).status == "stopped"
        assert log.matching(r"Stopped idle environment .*") == [
            f"Stopped idle environment {ENV}, last used {last_use.isoformat()}"
        ]
        assert metric_value(IDLE_STOPS_TOTAL) == stops + 1
        # The stop is recorded nowhere (DB 649).
        assert environment_row(session) is None

    @pytest.mark.parametrize("hours", [1, 1.9])
    def test_one_used_more_recently_is_left(
        self,
        idle: IdleStop,
        fake_controller: ServedFakeController,
        session: Session,
        hours: float,
    ) -> None:
        _unused_for(fake_controller, hours=hours)

        idle.run(session)

        assert fake_controller.calls == [LISTED]
        assert fake_controller.environment(ENV).status == "running"

    def test_one_in_use_now_is_left(
        self, idle: IdleStop, fake_controller: ServedFakeController, session: Session
    ) -> None:
        _unused_for(fake_controller)
        fake_controller.last_use(ENV, in_use=True)

        idle.run(session)

        assert fake_controller.calls == [LISTED]

    @pytest.mark.parametrize("hours", [0, 1.9])
    def test_one_whose_pod_started_more_recently_is_left(
        self,
        idle: IdleStop,
        fake_controller: ServedFakeController,
        session: Session,
        hours: float,
    ) -> None:
        # Started outside Pilot, or onto a new pod: KubeCoder records no use
        # at a start, and the start buys the threshold (D323).
        _unused_for(fake_controller, hours=72)
        fake_controller.environment(ENV).pod_started_at = datetime.now(UTC).replace(
            microsecond=0
        ) - timedelta(hours=hours)

        idle.run(session)

        assert fake_controller.calls == [LISTED]
        assert fake_controller.environment(ENV).status == "running"

    def test_one_whose_pod_started_the_threshold_ago_is_stopped(
        self, idle: IdleStop, fake_controller: ServedFakeController, session: Session
    ) -> None:
        last_use = _unused_for(fake_controller, hours=72)
        fake_controller.environment(ENV).pod_started_at = datetime.now(UTC).replace(
            microsecond=0
        ) - timedelta(hours=2, minutes=1)

        with listening("app.services.environment_idle_stop") as log:
            idle.run(session)

        assert _stops(fake_controller) == [f"POST /environments/{ENV}/stop"]
        # Logged with its last use, KubeCoder's (F171.2).
        assert log.matching(r"Stopped idle environment .*") == [
            f"Stopped idle environment {ENV}, last used {last_use.isoformat()}"
        ]

    def test_one_whose_pod_start_the_list_does_not_give_goes_by_its_last_use(
        self, idle: IdleStop, fake_controller: ServedFakeController, session: Session
    ) -> None:
        _unused_for(fake_controller)
        fake_controller.environment(ENV).pod_started_at = None

        idle.run(session)

        assert _stops(fake_controller) == [f"POST /environments/{ENV}/stop"]

    def test_one_never_used_is_left(
        self, idle: IdleStop, fake_controller: ServedFakeController, session: Session
    ) -> None:
        fake_controller.add_environment(ENV, status="running")

        idle.run(session)

        assert fake_controller.calls == [LISTED]
        assert fake_controller.environment(ENV).status == "running"

    @pytest.mark.parametrize("status", ["stopped", "starting", "error"])
    def test_one_not_running_is_left(
        self,
        idle: IdleStop,
        fake_controller: ServedFakeController,
        session: Session,
        status: EnvironmentStatus,
    ) -> None:
        _unused_for(fake_controller)
        fake_controller.set_status(ENV, status)

        idle.run(session)

        assert fake_controller.calls == [LISTED]

    def test_one_another_client_manages_is_never_stopped(
        self, idle: IdleStop, fake_controller: ServedFakeController, session: Session
    ) -> None:
        _unused_for(fake_controller, managed_by="telegram")

        idle.run(session)

        assert fake_controller.calls == [LISTED]

    def test_one_another_client_manages_that_pilot_touched_is_never_stopped(
        self, idle: IdleStop, fake_controller: ServedFakeController, session: Session
    ) -> None:
        _unused_for(fake_controller, managed_by="telegram")
        reported_environment(session, started=False)

        idle.run(session)

        assert fake_controller.calls == [LISTED]

    def test_an_exempt_one_is_never_stopped(
        self, idle: IdleStop, fake_controller: ServedFakeController, session: Session
    ) -> None:
        _unused_for(fake_controller, exempt=True)

        idle.run(session)

        assert fake_controller.calls == [LISTED]

    def test_the_store_the_record_names_is_never_stopped(
        self, idle: IdleStop, fake_controller: ServedFakeController, session: Session
    ) -> None:
        # Not exempt until a fleet report reaches it, after its create.
        _unused_for(fake_controller, STORE_ENVIRONMENT_ID, managed_by=CLIENT_NAME)
        store_environment(session, exempt=False)

        idle.run(session)

        assert fake_controller.calls == [LISTED]

    @pytest.mark.parametrize("recorded", [False, True])
    def test_the_settings_store_is_never_stopped(
        self,
        container: ServiceContainer,
        controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        supervise: Supervise,
        session: Session,
        recorded: bool,
    ) -> None:
        # The store while the record names none, or the one a create replaced
        # once it names another (DB 647).
        names_the_store(container, ENV)
        if recorded:
            store_environment(session)
        _unused_for(fake_controller)

        _idle_stop(container, supervise)[0].run(session)

        assert fake_controller.calls == [LISTED]

    def test_one_under_pilots_claim_is_never_stopped(
        self, idle: IdleStop, fake_controller: ServedFakeController, session: Session
    ) -> None:
        # The claim's stop's (F88.1).
        _unused_for(fake_controller)
        reported_environment(session)

        idle.run(session)

        assert fake_controller.calls == [LISTED]

    @pytest.mark.parametrize(
        "state", [SessionState.RUNNING, SessionState.STARTING, SessionState.HELD]
    )
    def test_one_a_session_of_pilots_holds_is_never_stopped(
        self,
        idle: IdleStop,
        fake_controller: ServedFakeController,
        session: Session,
        project: Project,
        state: SessionState,
    ) -> None:
        _unused_for(fake_controller)
        reported_environment(session, started=False)
        agent_session(session, project, state)

        idle.run(session)

        assert fake_controller.calls == [LISTED]

    @pytest.mark.parametrize(
        "state", [SessionState.IDLE, SessionState.STOPPED, SessionState.FAILED]
    )
    def test_a_session_of_pilots_at_rest_holds_nothing(
        self,
        idle: IdleStop,
        fake_controller: ServedFakeController,
        session: Session,
        project: Project,
        state: SessionState,
    ) -> None:
        _unused_for(fake_controller)
        reported_environment(session, started=False)
        agent_session(session, project, state)

        idle.run(session)

        assert _stops(fake_controller) == [f"POST /environments/{ENV}/stop"]

    def test_pilots_own_another_client_started_again_is_stopped(
        self, idle: IdleStop, fake_controller: ServedFakeController, session: Session
    ) -> None:
        # P-429's third gap: its claim ended when another client started it
        # again, and nothing of Pilot's holds it.
        _unused_for(fake_controller, managed_by=CLIENT_NAME)
        pool_environment(session, state="running")

        idle.run(session)

        assert _stops(fake_controller) == [f"POST /environments/{ENV}/stop"]
        assert fake_controller.environment(ENV).status == "stopped"

    def test_one_with_a_session_working_is_left(
        self,
        idle: IdleStop,
        controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        session: Session,
    ) -> None:
        # A turn the list's last use does not show yet: the live read does.
        last_use = _unused_for(fake_controller)
        name = controller_client.create_headless_session(
            ENV, HeadlessCreateRequest()
        ).name
        fake_controller.busy(ENV, name)

        with listening("app.services.environment_idle_stop") as log:
            idle.run(session)

        assert _stops(fake_controller) == []
        assert log.matching(r"Environment .* is left running: .*") == [
            f"Environment {ENV} idle since {last_use.isoformat()} is left "
            f"running: {name} working"
        ]

    def test_one_whose_sessions_could_not_be_read_is_left(
        self, idle: IdleStop, fake_controller: ServedFakeController, session: Session
    ) -> None:
        _unused_for(fake_controller)
        fake_controller.unreachable(ENV)

        with listening("app.services.environment_idle_stop") as log:
            idle.run(session)

        assert _stops(fake_controller) == []
        assert log.matching(r"Environment .* sessions could not be read: .*")

    def test_each_one_idle_is_stopped_once(
        self, idle: IdleStop, fake_controller: ServedFakeController, session: Session
    ) -> None:
        _unused_for(fake_controller, "env-1")
        _unused_for(fake_controller, "env-2", hours=5)
        _unused_for(fake_controller, "env-3", hours=1)

        idle.run(session)

        stops = [call for call in fake_controller.calls if call.endswith("/stop")]
        assert stops == [
            "POST /environments/env-1/stop",
            "POST /environments/env-2/stop",
        ]

    def test_a_failed_list_stops_nothing(
        self, idle: IdleStop, fake_controller: ServedFakeController, session: Session
    ) -> None:
        _unused_for(fake_controller)
        fake_controller.outage()

        with pytest.raises(ControllerUnreachable):
            idle.run(session)

        fake_controller.outage(on=False)
        assert fake_controller.environment(ENV).status == "running"

    def test_one_gone_before_its_stop_is_passed_over(
        self, container: ServiceContainer, supervise: Supervise, session: Session
    ) -> None:
        fake = _GoneAtStop()
        try:
            client_of(container, fake)
            _unused_for(fake, "env-1")
            _unused_for(fake, "env-2")

            with listening("app.services.environment_idle_stop") as log:
                _idle_stop(container, supervise)[0].run(session)
        finally:
            fake.close()

        assert log.matching(r"Environment env-1 is gone before its idle stop")
        assert fake.environment("env-2").status == "stopped"

    def test_a_stop_the_controller_refuses_ends_the_round(
        self, container: ServiceContainer, supervise: Supervise, session: Session
    ) -> None:
        fake = _DeletingAtStop()
        try:
            client_of(container, fake)
            _unused_for(fake, "env-1")
            _unused_for(fake, "env-2")

            with pytest.raises(ControllerProblem) as raised:
                _idle_stop(container, supervise)[0].run(session)
        finally:
            fake.close()

        assert raised.value.problem_type is ControllerProblemType.CONFLICT
        assert fake.environment("env-2").status == "running"

    def test_a_row_another_transaction_holds_is_left_for_a_later_round(
        self,
        committed_app: Flask,
        committed_controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        supervise: Supervise,
    ) -> None:
        container = committed_app.container
        _unused_for(fake_controller)
        with scoped_session(container) as db:
            reported_environment(db, started=False)
        rule = _idle_stop(container, supervise)[0]
        holder = container.session_maker()()
        try:
            lock_environment(holder, ENV)
            with scoped_session(container) as db:
                rule.run(db)
            assert _stops(fake_controller) == []
        finally:
            holder.close()

        with scoped_session(container) as db:
            rule.run(db)

        assert _stops(fake_controller) == [f"POST /environments/{ENV}/stop"]


class TestIdleStopOff:
    def test_with_no_threshold_it_never_runs(
        self,
        container: ServiceContainer,
        controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        supervise: Supervise,
        session: Session,
    ) -> None:
        _unused_for(fake_controller, hours=100)
        _, upkeep = _idle_stop(container, supervise, idle_after=None)

        upkeep.run(session)

        assert fake_controller.calls == []

    def test_with_a_threshold_the_sweep_runs_it(
        self,
        container: ServiceContainer,
        controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        supervise: Supervise,
        session: Session,
    ) -> None:
        _unused_for(fake_controller)
        _, upkeep = _idle_stop(container, supervise)

        upkeep.run(session)

        assert fake_controller.environment(ENV).status == "stopped"


class _GoneAtStop(ServedFakeController):
    """The fake, the first environment it is asked to stop gone by then."""

    def __init__(self) -> None:
        super().__init__(keepalive_seconds=0.2)
        self._gone = False

    def _stop(self, request: Request, env_id: str) -> Response:
        if not self._gone:
            self._gone = True
            self.remove_environment(env_id)
        return super()._stop(request, env_id)


class _DeletingAtStop(ServedFakeController):
    """The fake, every environment it is asked to stop `deleting` by then."""

    def __init__(self) -> None:
        super().__init__(keepalive_seconds=0.2)

    def _stop(self, request: Request, env_id: str) -> Response:
        self.set_status(env_id, "deleting")
        return super()._stop(request, env_id)
