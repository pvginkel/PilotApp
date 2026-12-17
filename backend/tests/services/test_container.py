"""The container's start of the controller's client (design 2 §14; V12), its
supervisor (design 2 §7), and the jobs registered on it (design 2 §9, §13)."""

import json
import logging
import threading
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import patch

import pytest
from flask import Flask
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import create_app
from app.app_config import AppSettings, HaltSetting
from app.config import Settings, Stage
from app.database import scoped_session
from app.engine.bus import ProjectChanged
from app.exceptions import ConfigurationError
from app.models import (
    AppPage,
    Chat,
    Environment,
    Hold,
    Item,
    Project,
    ProjectMember,
    QuotaWeek,
    StoreUpdate,
    Turn,
    User,
    Wait,
    WaitFiring,
    Work,
)
from app.models import Session as AgentSession
from app.models.reference import (
    ChatKind,
    CloseCause,
    EnvironmentUse,
    FiringCause,
    HoldKind,
    ProjectState,
    SessionState,
    StoreUpdateAct,
    TurnCause,
    UserKind,
    WorkTrigger,
)
from app.services.alarm_service import ALARM_DUE_TIMER, AlarmService
from app.services.app_page_service import EXPIRY_SECONDS, AppPageService
from app.services.chat_close_service import ChatCloseService
from app.services.container import ServiceContainer
from app.services.container_process import (
    install_pool_guard,
    install_statement_cap,
    require_pilot_server,
    require_vapid_key,
    start_controller_client,
)
from app.services.controller_shapes import HeadlessCreateRequest
from app.services.environment_claim_stop import ClaimStop
from app.services.environment_idle_stop import IdleStop
from app.services.environment_pool import EnvironmentPool
from app.services.environment_service import GONE, EnvironmentService
from app.services.environment_store_refresh import StoreRefresh
from app.services.environment_upkeep import UPKEEP_TIMER
from app.services.fleet_consumer import FleetConsumer
from app.services.halt_file_service import HALT_FILE, HaltFileService
from app.services.notification_reconcile_service import (
    NotificationReconcileService,
)
from app.services.pilot_server import token_hash
from app.services.push_subscription_service import PushSubscriptionService
from app.services.quota_week_service import QuotaWeekService
from app.services.relay_service import RelayService
from app.services.relay_watchdog import WATCHDOG_TIMER, RelayWatchdog
from app.services.session_start_resume import NUDGE
from app.services.session_start_service import SessionStartService
from app.services.store_updater import StoreUpdater
from app.services.supervisor import TIMER_RUNS_TOTAL, Supervisor
from app.services.turn_end_read_service import TurnEndReadService
from app.services.usage_halts import TIMER as USAGE_TIMER
from app.services.usage_halts import UsageWatcher
from app.services.wait_batcher import WaitBatcher
from app.services.wait_service import ReportedTransition
from app.services.wait_timer import WaitTimer
from app.services.web_push import VapidKey
from tests.conftest_infrastructure import (
    _clear_prometheus_registry,
    _create_test_app,
    _dispose_app,
)
from tests.support.environments import store_environment
from tests.support.fake_controller import ServedFakeController, client_of, raw_turn
from tests.support.fake_push_service import ServedFakePushService
from tests.support.fake_sidecar import STORE_ENVIRONMENT_ID, FakeSidecar
from tests.support.supervisor import listening, metric_value, wait_until
from tests.support.tls import invent_ca


def _container(settings: Settings, app_settings: AppSettings) -> ServiceContainer:
    container = ServiceContainer()
    container.config.override(settings)
    container.app_config.override(app_settings)
    return container


def _checks(app: Flask, container: ServiceContainer) -> dict[str, object]:
    with app.app_context():
        body, _ = container.health_service().check_readyz()
    checks: dict[str, object] = body["checks"]
    return checks


class TestStartControllerClient:
    @pytest.mark.parametrize(
        "app_settings",
        [
            AppSettings(),
            AppSettings(controller_url="http://controller.example"),
            AppSettings(controller_token="a-token"),
        ],
        ids=["neither", "no-token", "no-url"],
    )
    def test_production_refuses_to_start_without_a_controller(
        self, test_settings: Settings, app_settings: AppSettings
    ) -> None:
        container = _container(
            test_settings.model_copy(update={"flask_env": "production"}), app_settings
        )

        with pytest.raises(
            ConfigurationError, match="CONTROLLER_URL and CONTROLLER_TOKEN"
        ):
            start_controller_client(container)

    def test_production_with_a_controller_builds_its_client_and_check(
        self, app: Flask, test_settings: Settings, fake_controller: ServedFakeController
    ) -> None:
        container = _container(
            test_settings.model_copy(update={"flask_env": "production"}),
            AppSettings(
                controller_url=fake_controller.url,
                controller_token="a-token",
            ),
        )

        start_controller_client(container)

        assert _checks(app, container)["controller"] == {
            "status": "ok",
            "critical": False,
        }

    def test_with_no_controller_the_app_runs_without_one(
        self, app: Flask, test_settings: Settings
    ) -> None:
        container = _container(test_settings, AppSettings())

        start_controller_client(container)

        assert "controller" not in _checks(app, container)

    def test_outside_production_a_url_is_enough(
        self, app: Flask, test_settings: Settings, fake_controller: ServedFakeController
    ) -> None:
        container = _container(
            test_settings,
            AppSettings(controller_url=fake_controller.url),
        )

        start_controller_client(container)

        assert "controller" in _checks(app, container)

    @pytest.mark.parametrize("flask_env", ["development", "production"])
    def test_a_controller_with_no_store_environment_starts(
        self,
        app: Flask,
        test_settings: Settings,
        fake_controller: ServedFakeController,
        flask_env: str,
    ) -> None:
        """A switched stage has no `STORE_ENVIRONMENT_ID`: the record names
        its store (F170.2)."""
        container = _container(
            test_settings.model_copy(update={"flask_env": flask_env}),
            AppSettings(controller_url=fake_controller.url, controller_token="t"),
        )

        start_controller_client(container)

        assert "controller" in _checks(app, container)

    def test_the_client_verifies_the_controller_against_its_ca_file(
        self, app: Flask, test_settings: Settings, tmp_path: Path
    ) -> None:
        authority = invent_ca(tmp_path)
        tls_controller = ServedFakeController(keepalive_seconds=0.2, tls=authority)
        try:
            container = _container(
                test_settings,
                AppSettings(
                    controller_url=tls_controller.url,
                    controller_ca_file=authority.ca_file,
                ),
            )

            start_controller_client(container)

            assert _checks(app, container)["controller"] == {
                "status": "ok",
                "critical": False,
            }
        finally:
            tls_controller.close()

    def test_a_production_server_without_a_controller_does_not_start(
        self, test_settings: Settings
    ) -> None:
        _clear_prometheus_registry()

        with pytest.raises(ConfigurationError):
            create_app(
                test_settings.model_copy(update={"flask_env": "production"}),
                app_settings=AppSettings(),
            )

    def test_the_cli_builds_a_production_app_without_a_controller(
        self, test_settings: Settings
    ) -> None:
        # The chart's migrate init container: the CLI's app, with none of the
        # controller's settings.
        production = _create_test_app(
            test_settings.model_copy(update={"flask_env": "production"}), AppSettings()
        )

        _dispose_app(production)


class TestInstallPoolGuard:
    def test_under_pool_guard_it_installs_the_guard(
        self, test_settings: Settings
    ) -> None:
        container = _container(test_settings, AppSettings(pool_guard=True))

        install_pool_guard(container)
        try:
            assert container.pool_guard().installed
        finally:
            container.pool_guard().uninstall()

    def test_unset_it_installs_none(self, test_settings: Settings) -> None:
        container = _container(test_settings, AppSettings())

        install_pool_guard(container)

        assert not container.pool_guard().installed

    @pytest.mark.parametrize(
        "update",
        [{"flask_env": "development"}, {"stage": Stage("prd")}],
        ids=["outside-testing-mode", "testing-on-prd"],
    )
    def test_outside_testing_mode_the_server_does_not_start(
        self, test_settings: Settings, update: dict[str, object]
    ) -> None:
        container = _container(
            test_settings.model_copy(update=update), AppSettings(pool_guard=True)
        )

        with pytest.raises(ConfigurationError, match="POOL_GUARD requires"):
            install_pool_guard(container)
        assert not container.pool_guard().installed


class TestInstallStatementCap:
    def test_under_statement_cap_it_installs_the_cap(
        self, test_settings: Settings
    ) -> None:
        container = _container(test_settings, AppSettings(statement_cap=True))

        install_statement_cap(container)
        try:
            assert container.statement_cap().installed
        finally:
            container.statement_cap().uninstall()

    def test_unset_it_installs_none(self, test_settings: Settings) -> None:
        container = _container(test_settings, AppSettings())

        install_statement_cap(container)

        assert not container.statement_cap().installed

    @pytest.mark.parametrize(
        "update",
        [{"flask_env": "development"}, {"stage": Stage("prd")}],
        ids=["outside-testing-mode", "testing-on-prd"],
    )
    def test_outside_testing_mode_the_server_does_not_start(
        self, test_settings: Settings, update: dict[str, object]
    ) -> None:
        container = _container(
            test_settings.model_copy(update=update), AppSettings(statement_cap=True)
        )

        with pytest.raises(ConfigurationError, match="STATEMENT_CAP requires"):
            install_statement_cap(container)
        assert not container.statement_cap().installed


class TestRequireVapidKey:
    def test_production_refuses_to_start_without_the_key(
        self, test_settings: Settings
    ) -> None:
        container = _container(
            test_settings.model_copy(update={"flask_env": "production"}),
            AppSettings(),
        )

        with pytest.raises(ConfigurationError, match="VAPID_PRIVATE_KEY must be set"):
            require_vapid_key(container)

    def test_production_with_the_key_starts_and_offers_its_public_key(
        self, test_settings: Settings, vapid_key: str
    ) -> None:
        container = _container(
            test_settings.model_copy(update={"flask_env": "production"}),
            AppSettings(vapid_private_key=vapid_key),
        )

        require_vapid_key(container)

        assert container.web_push_service().public_key == (
            VapidKey(vapid_key).public_key
        )

    def test_outside_production_the_app_runs_without_one_and_pushes_nothing(
        self, test_settings: Settings
    ) -> None:
        container = _container(test_settings, AppSettings())

        require_vapid_key(container)

        assert container.web_push_service().public_key is None


class TestRequirePilotServer:
    def test_production_refuses_to_start_without_the_mcp_servers_endpoint(
        self, test_settings: Settings
    ) -> None:
        container = _container(
            test_settings.model_copy(update={"flask_env": "production"}),
            AppSettings(
                controller_url="http://controller.example", controller_token="t"
            ),
        )

        with pytest.raises(ConfigurationError, match="MCP_SERVER_URL"):
            require_pilot_server(container)

    def test_production_with_the_endpoint_starts(self, test_settings: Settings) -> None:
        container = _container(
            test_settings.model_copy(update={"flask_env": "production"}),
            AppSettings(mcp_server_url="https://pilot-mcp.example.com/mcp"),
        )

        require_pilot_server(container)

    def test_outside_production_the_app_runs_without_one(
        self, test_settings: Settings
    ) -> None:
        require_pilot_server(_container(test_settings, AppSettings()))

    def test_a_production_server_with_a_controller_and_no_endpoint_does_not_start(
        self, test_settings: Settings, fake_controller: ServedFakeController
    ) -> None:
        _clear_prometheus_registry()

        with pytest.raises(ConfigurationError, match="MCP_SERVER_URL"):
            create_app(
                test_settings.model_copy(update={"flask_env": "production"}),
                app_settings=AppSettings(
                    controller_url=fake_controller.url,
                    controller_token="a-token",
                ),
            )


class TestSupervisorWiring:
    def test_the_supervisor_ticks_as_the_settings_say(
        self, committed_app: Flask
    ) -> None:
        container = committed_app.container
        container.app_config.override(AppSettings(scheduler_tick_seconds=0.05))
        supervisor = container.supervisor()
        ticks: list[int] = []
        ticked = threading.Event()

        def timer(db: Session) -> None:
            ticks.append(len(ticks) + 1)
            if len(ticks) == 3:
                ticked.set()

        supervisor.register_timer("probe", timer, needs_controller=False)
        container.lifecycle_coordinator().fire_startup()

        assert isinstance(supervisor, Supervisor)
        assert supervisor is container.supervisor()
        assert ticked.wait(5)

    @pytest.mark.parametrize(
        ("app_settings", "said"),
        [
            (AppSettings(), True),
            (AppSettings(controller_url="http://controller.example"), False),
        ],
        ids=["no-controller", "controller"],
    )
    def test_the_supervisor_knows_whether_a_controller_is_configured(
        self,
        test_settings: Settings,
        app_settings: AppSettings,
        said: bool,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        container = _container(test_settings, app_settings)
        container.supervisor().register_job("fleet", needs_controller=True)
        coordinator = container.lifecycle_coordinator()

        with caplog.at_level(logging.INFO, logger="app.services.supervisor"):
            coordinator.fire_startup()
        coordinator.shutdown()

        assert (
            "No controller configured (CONTROLLER_URL unset): the jobs and timers "
            "that need one do not start (fleet)" in caplog.messages
        ) is said


class TestEnvironmentWiring:
    def test_the_fleet_consumer_and_the_claims_stop_run_from_startup(
        self, committed_app: Flask, fake_controller: ServedFakeController
    ) -> None:
        container = committed_app.container
        container.app_config.override(
            AppSettings(
                controller_url=fake_controller.url,
                scheduler_tick_seconds=0.05,
                environment_stop_after_seconds=0.01,
            )
        )
        client_of(container, fake_controller)
        fake_controller.add_environment("env-pilots", status="running")
        fake_controller.add_environment("env-other", status="running")
        with scoped_session(container) as db:
            db.add_all(
                [
                    # Pilot started it, and nothing runs there: a restart lost
                    # its arm.
                    Environment(
                        id="env-pilots",
                        name="Pilot's",
                        exempt=False,
                        server_started_at=datetime.now(UTC),
                        started_pod_at=fake_controller.environment(
                            "env-pilots"
                        ).pod_started_at,
                    ),
                    Environment(id="env-other", name="Other", exempt=False),
                ]
            )
        assert isinstance(container.fleet_consumer(), FleetConsumer)
        assert isinstance(container.environment_service(), EnvironmentService)
        assert isinstance(container.environment_claim_stop(), ClaimStop)
        coordinator = container.lifecycle_coordinator()

        coordinator.fire_startup()
        try:
            wait_until(
                lambda: fake_controller.environment("env-pilots").status == "stopped",
                "stopped by the claim's stop",
            )
            wait_until(
                lambda: _last_state(container, "env-pilots") == "stopped",
                "its state frame applied",
            )
        finally:
            coordinator.shutdown()

        assert fake_controller.environment("env-other").status == "running"
        assert _last_state(container, "env-other") == "running"

    @pytest.mark.parametrize("threshold", [None, 3600.0])
    def test_the_idle_stop_runs_from_startup_with_its_threshold_set(
        self,
        committed_app: Flask,
        fake_controller: ServedFakeController,
        threshold: float | None,
    ) -> None:
        container = committed_app.container
        container.app_config.override(
            AppSettings(
                controller_url=fake_controller.url,
                scheduler_tick_seconds=0.05,
                environment_idle_stop_after_seconds=threshold,
            )
        )
        client_of(container, fake_controller)
        fake_controller.add_environment("env-idle", status="running")
        unused_since = datetime.now(UTC) - timedelta(hours=2)
        # Its pod started before that use: a start buys the threshold (D323).
        fake_controller.environment("env-idle").pod_started_at = unused_since
        fake_controller.last_use("env-idle", at=unused_since)
        assert isinstance(container.environment_idle_stop(), IdleStop)
        coordinator = container.lifecycle_coordinator()
        rounds = metric_value(TIMER_RUNS_TOTAL, timer=UPKEEP_TIMER, outcome="ok")

        coordinator.fire_startup()
        try:
            if threshold is None:
                wait_until(
                    lambda: (
                        metric_value(TIMER_RUNS_TOTAL, timer=UPKEEP_TIMER, outcome="ok")
                        >= rounds + 2
                    ),
                    "two rounds of the sweep",
                )
            else:
                wait_until(
                    lambda: fake_controller.environment("env-idle").status == "stopped",
                    "stopped by the idle stop",
                )
        finally:
            coordinator.shutdown()

        stopped = fake_controller.environment("env-idle").status == "stopped"
        assert stopped is (threshold is not None)

    def test_the_stores_refresh_restarts_the_drifted_store_from_startup(
        self, committed_app: Flask, fake_controller: ServedFakeController
    ) -> None:
        container = committed_app.container
        container.app_config.override(
            AppSettings(controller_url=fake_controller.url, scheduler_tick_seconds=0.05)
        )
        client_of(container, fake_controller)
        with scoped_session(container) as db:
            store_environment(db)
        fake_controller.add_environment(
            STORE_ENVIRONMENT_ID, status="running", exempt=True
        )
        fake_controller.image_drift(
            STORE_ENVIRONMENT_ID,
            stale=[
                {"kind": "container", "name": "pilot-sync", "image": "pilot-sync:main"}
            ],
        )
        assert isinstance(container.environment_store_refresh(), StoreRefresh)
        coordinator = container.lifecycle_coordinator()

        coordinator.fire_startup()
        try:
            wait_until(
                lambda: _restart_acted(container),
                "the store restarted by the update its drift made",
            )
        finally:
            coordinator.shutdown()

    def test_the_pools_delete_timer_runs_from_startup(
        self, committed_app: Flask, fake_controller: ServedFakeController
    ) -> None:
        container = committed_app.container
        container.app_config.override(
            AppSettings(controller_url=fake_controller.url, scheduler_tick_seconds=0.05)
        )
        client_of(container, fake_controller)
        fake_controller.add_environment("env-free", status="stopped")
        now = datetime.now(UTC)
        with scoped_session(container) as db:
            # Free since before a restart, its delete overdue.
            db.add(
                Environment(
                    id="env-free",
                    name="env-free",
                    exempt=False,
                    last_state="stopped",
                    use_code=EnvironmentUse.POOL,
                    server_created_at=now - timedelta(days=8),
                    repo="example/Example",
                    delete_due_at=now - timedelta(minutes=1),
                )
            )
        assert isinstance(container.environment_pool(), EnvironmentPool)
        coordinator = container.lifecycle_coordinator()

        coordinator.fire_startup()
        try:
            wait_until(
                lambda: _last_state(container, "env-free") == GONE,
                "deleted by the delete timer",
            )
        finally:
            coordinator.shutdown()

        assert "DELETE /environments/env-free" in fake_controller.calls


class TestRelayWiring:
    def test_a_send_after_startup_is_relayed_to_its_turns_end(
        self, committed_app: Flask, fake_controller: ServedFakeController
    ) -> None:
        container = committed_app.container
        container.app_config.override(
            AppSettings(controller_url=fake_controller.url, scheduler_tick_seconds=0.05)
        )
        client = client_of(container, fake_controller)
        fake_controller.add_environment("env-a", status="running")
        name = client.create_headless_session("env-a", HeadlessCreateRequest()).name
        with scoped_session(container) as db:
            person = User(
                kind_code=UserKind.PERSON,
                subject="subject-ada",
                handle="ada",
                name="Ada Example",
                avatar_slot=1,
            )
            db.add_all([person, Environment(id="env-a", name="A", exempt=False)])
            db.flush()
            project = Project(created_by_user_id=person.id)
            db.add(project)
            db.flush()
            run = AgentSession(
                project_id=project.id,
                environment_id="env-a",
                kind_code="work",
                cwd="/work/Example",
                controller_session=name,
                token_hash="1" * 64,
                state_code=SessionState.IDLE,
            )
            db.add(run)
            db.flush()
            run_id = run.id
        relays = container.relay_service()
        assert isinstance(relays, RelayService)
        coordinator = container.lifecycle_coordinator()

        coordinator.fire_startup()
        try:
            with scoped_session(container) as db:
                relays.send(db, run_id, "Rename the badge", TurnCause.BRIEF)
            fake_controller.play("env-a", name, raw_turn("turn_text"))
            fake_controller.finish("env-a", name)
            wait_until(lambda: _turns_ended(container, run_id) == 1, "the turn ended")
        finally:
            coordinator.shutdown()


class TestHaltFileWiring:
    def test_a_paused_projects_running_work_item_has_the_file_until_its_turn_ends(
        self, committed_app: Flask, fake_controller: ServedFakeController
    ) -> None:
        container = committed_app.container
        container.app_config.override(
            AppSettings(controller_url=fake_controller.url, scheduler_tick_seconds=0.05)
        )
        client = client_of(container, fake_controller)
        fake_controller.add_environment("env-a", status="running")
        name = client.create_headless_session("env-a", HeadlessCreateRequest()).name
        with scoped_session(container) as db:
            person = User(
                kind_code=UserKind.PERSON,
                subject="subject-ada",
                handle="ada",
                name="Ada Example",
                avatar_slot=1,
            )
            db.add_all([person, Environment(id="env-a", name="A", exempt=False)])
            db.flush()
            project = Project(
                created_by_user_id=person.id,
                state_code=ProjectState.OPEN,
                slug="camp",
                paused=True,
            )
            db.add(project)
            db.flush()
            run = AgentSession(
                project_id=project.id,
                environment_id="env-a",
                kind_code="work",
                cwd="/work/Example",
                controller_session=name,
                token_hash="1" * 64,
                state_code=SessionState.IDLE,
            )
            db.add(run)
            db.flush()
            run_id = run.id
        relays = container.relay_service()
        assert isinstance(container.halt_file_service(), HaltFileService)
        coordinator = container.lifecycle_coordinator()

        coordinator.fire_startup()
        try:
            with scoped_session(container) as db:
                relays.send(db, run_id, "Rename the badge", TurnCause.BRIEF)
            wait_until(
                lambda: fake_controller.file_text("env-a", HALT_FILE) == "",
                "the halt file written where the work item runs",
            )
            fake_controller.play("env-a", name, raw_turn("turn_text"))
            fake_controller.finish("env-a", name)
            wait_until(
                lambda: fake_controller.file_text("env-a", HALT_FILE) is None,
                "the halt file deleted at the turn's end",
            )
        finally:
            coordinator.shutdown()


class TestHardStopWiring:
    def test_a_reading_at_the_weeks_limit_stops_the_running_work_item_by_pilot(
        self, committed_app: Flask, fake_controller: ServedFakeController
    ) -> None:
        """The fleet stream's reading, the watcher's decision, the start
        service's loop: the work item stopped, its nudge owed (F135.6), and
        held by the week's halt from its stop (DB Usage, Hold)."""
        container = committed_app.container
        container.app_config.override(
            AppSettings(
                controller_url=fake_controller.url,
                scheduler_tick_seconds=0.05,
                week_halt=HaltSetting.HARD_STOP,
            )
        )
        client = client_of(container, fake_controller)
        fake_controller.add_environment("env-a", status="running")
        name = client.create_headless_session("env-a", HeadlessCreateRequest()).name
        with scoped_session(container) as db:
            person = User(
                kind_code=UserKind.PERSON,
                subject="subject-ada",
                handle="ada",
                name="Ada Example",
                avatar_slot=1,
            )
            db.add_all([person, Environment(id="env-a", name="A", exempt=False)])
            db.flush()
            project = Project(
                created_by_user_id=person.id, state_code=ProjectState.OPEN, slug="camp"
            )
            db.add(project)
            db.flush()
            run = AgentSession(
                project_id=project.id,
                environment_id="env-a",
                kind_code="work",
                cwd="/work/Example",
                controller_session=name,
                token_hash="1" * 64,
                state_code=SessionState.IDLE,
            )
            db.add(run)
            db.flush()
            container.record_service().place_work(project, run, "Renaming the badge")
            run_id = run.id
        relays = container.relay_service()
        assert isinstance(container.fleet_consumer(), FleetConsumer)
        assert isinstance(container.usage_watcher(), UsageWatcher)
        assert isinstance(container.session_start_service(), SessionStartService)
        coordinator = container.lifecycle_coordinator()

        coordinator.fire_startup()
        try:
            with scoped_session(container) as db:
                relays.send(db, run_id, "Rename the badge", TurnCause.BRIEF)
            fake_controller.usage(seven_day=0.95, five_hour=0.1)
            wait_until(
                lambda: _stopped_owed(container, run_id),
                "the work item stopped, its nudge owed",
            )
            with scoped_session(container) as db:
                (held,) = db.scalars(select(Hold).where(Hold.session_id == run_id))
                assert (held.kind_code, held.ended_at) == (HoldKind.WEEK_HALT, None)
                assert held.started_at == db.get_one(AgentSession, run_id).stopped_at
        finally:
            coordinator.shutdown()


class TestNudgeWiring:
    def test_a_reading_under_the_limit_nudges_the_run_its_halted_turn_left_open(
        self, committed_app: Flask, fake_controller: ServedFakeController
    ) -> None:
        """The relay's halted end, the fleet stream's reading, the watcher's
        lift, the start service's nudge: the run carried on, done at the
        nudge's end (F135.3, F135.8; DB 232)."""
        container = committed_app.container
        container.app_config.override(
            AppSettings(
                controller_url=fake_controller.url,
                scheduler_tick_seconds=0.05,
            )
        )
        client = client_of(container, fake_controller)
        fake_controller.add_environment("env-a", status="running")
        # Listed, or the fleet's listing marks the store gone.
        fake_controller.add_environment(
            STORE_ENVIRONMENT_ID, name="PilotProjects", status="running", exempt=True
        )
        name = client.create_headless_session(
            "env-a", HeadlessCreateRequest(resume="conv-1")
        ).name
        now = datetime.now(UTC)
        with scoped_session(container) as db:
            store_environment(db)
            person = User(
                kind_code=UserKind.PERSON,
                subject="subject-ada",
                handle="ada",
                name="Ada Example",
                avatar_slot=1,
            )
            db.add_all(
                [
                    person,
                    Environment(
                        id="env-a",
                        name="A",
                        exempt=False,
                        repo="example/Example",
                        use_code=EnvironmentUse.POOL,
                        server_created_at=now,
                        server_started_at=now,
                        started_pod_at=now,
                        last_state="running",
                    ),
                ]
            )
            db.flush()
            project = Project(
                created_by_user_id=person.id, state_code=ProjectState.OPEN, slug="camp"
            )
            db.add(project)
            db.flush()
            run = AgentSession(
                project_id=project.id,
                environment_id="env-a",
                kind_code="work",
                cwd="/work/Example",
                controller_session=name,
                conversation_id="conv-1",
                token_hash="1" * 64,
                state_code=SessionState.IDLE,
            )
            db.add(run)
            db.flush()
            container.record_service().place_work(project, run, "Renaming the badge")
            run_id = run.id
        relays = container.relay_service()
        assert isinstance(container.fleet_consumer(), FleetConsumer)
        assert isinstance(container.usage_watcher(), UsageWatcher)
        assert isinstance(container.halt_file_service(), HaltFileService)
        assert isinstance(container.session_start_service(), SessionStartService)
        assert isinstance(container.turn_end_read_service(), TurnEndReadService)
        coordinator = container.lifecycle_coordinator()

        coordinator.fire_startup()
        try:
            with scoped_session(container) as db:
                relays.send(db, run_id, "Rename the badge", TurnCause.BRIEF)
            fake_controller.usage(seven_day=0.95, five_hour=0.1)
            wait_until(lambda: _halted(container), "the week's halt holding")
            fake_controller.finish("env-a", name)
            wait_until(
                lambda: _owed(container, run_id),
                "the turn ended halted, its nudge owed",
            )

            fake_controller.usage(seven_day=0.5, five_hour=0.1)

            wait_until(
                lambda: _state(container, run_id) == SessionState.RUNNING,
                "the nudge sent",
            )
            assert not _owed(container, run_id)
            assert _last_message(container, run_id) == NUDGE
            fake_controller.finish("env-a", name)
            wait_until(lambda: _done(container, run_id), "the run done")
        finally:
            coordinator.shutdown()


class TestRelayWatchdogWiring:
    def test_the_watchdogs_timer_runs_from_startup(
        self, committed_app: Flask, fake_controller: ServedFakeController
    ) -> None:
        container = committed_app.container
        container.app_config.override(
            AppSettings(controller_url=fake_controller.url, scheduler_tick_seconds=0.05)
        )
        client_of(container, fake_controller)
        watchdog = container.relay_watchdog()
        assert isinstance(watchdog, RelayWatchdog)
        assert watchdog is container.relay_watchdog()
        ticks = _watchdog_ticks()
        coordinator = container.lifecycle_coordinator()

        coordinator.fire_startup()
        try:
            wait_until(lambda: _watchdog_ticks() >= ticks + 2, "two watchdog ticks")
        finally:
            coordinator.shutdown()


class TestUsageWatcherWiring:
    def test_the_fleet_streams_reading_reaches_the_watcher_and_its_timer_runs_from_startup(
        self, committed_app: Flask, fake_controller: ServedFakeController
    ) -> None:
        container = committed_app.container
        container.app_config.override(
            AppSettings(controller_url=fake_controller.url, scheduler_tick_seconds=0.05)
        )
        client_of(container, fake_controller)
        assert isinstance(container.fleet_consumer(), FleetConsumer)
        assert isinstance(container.usage_watcher(), UsageWatcher)
        ticks = metric_value(TIMER_RUNS_TOTAL, timer=USAGE_TIMER, outcome="ok")
        coordinator = container.lifecycle_coordinator()

        with listening("app.services.usage_halts") as halts:
            coordinator.fire_startup()
            try:
                fake_controller.usage(seven_day=0.95, five_hour=0.1)
                halts.wait_for("The week's halt holds: .*")
                wait_until(
                    lambda: (
                        metric_value(TIMER_RUNS_TOTAL, timer=USAGE_TIMER, outcome="ok")
                        >= ticks + 2
                    ),
                    "two ticks of the halts' timer",
                )
            finally:
                coordinator.shutdown()


class TestQuotaWeekWiring:
    def test_the_fleet_streams_reading_writes_the_week_its_reset_closes(
        self, committed_app: Flask, fake_controller: ServedFakeController
    ) -> None:
        container = committed_app.container
        container.app_config.override(AppSettings(controller_url=fake_controller.url))
        client_of(container, fake_controller)
        assert isinstance(container.fleet_consumer(), FleetConsumer)
        assert isinstance(container.quota_week_service(), QuotaWeekService)
        with scoped_session(container) as db:
            running = db.scalars(select(func.max(QuotaWeek.ends_at))).one()
        reset = running + timedelta(days=7)
        coordinator = container.lifecycle_coordinator()

        with listening("app.services.quota_week_service") as weeks:
            coordinator.fire_startup()
            try:
                fake_controller.usage(seven_day=0.2, seven_day_resets_at=reset)
                weeks.wait_for("Quota week written: .*")
            finally:
                coordinator.shutdown()

        with scoped_session(container) as db:
            latest = db.execute(
                select(QuotaWeek.starts_at, QuotaWeek.ends_at)
                .order_by(QuotaWeek.starts_at.desc())
                .limit(1)
            ).one()
        assert tuple(latest) == (running, reset)


class TestChatCloseWiring:
    def test_the_close_timer_runs_from_startup_and_closes_an_overdue_chat(
        self, committed_app: Flask, fake_controller: ServedFakeController
    ) -> None:
        container = committed_app.container
        container.app_config.override(
            AppSettings(
                controller_url=fake_controller.url,
                scheduler_tick_seconds=0.05,
                chat_close_timeout_seconds=60,
            )
        )
        client_of(container, fake_controller)
        ended = datetime.now(UTC) - timedelta(minutes=2)
        with scoped_session(container) as db:
            person = User(
                kind_code=UserKind.PERSON,
                subject="subject-ada",
                handle="ada",
                name="Ada Example",
                avatar_slot=1,
            )
            db.add(person)
            db.flush()
            project = Project(
                created_by_user_id=person.id,
                state_code=ProjectState.OPEN,
                slug="soup-club",
            )
            db.add(project)
            db.flush()
            run = AgentSession(
                project_id=project.id,
                kind_code="chat",
                cwd="/work/PilotProjects",
                token_hash="a" * 64,
                state_code=SessionState.FAILED,
                turns=1,
                turn_started_at=ended,
                turn_ended_at=ended,
            )
            db.add(run)
            db.flush()
            db.add(
                Chat(
                    id=run.id,
                    project_id=project.id,
                    session_kind_code="chat",
                    kind_code=ChatKind.PROJECT,
                )
            )
            db.add(
                Turn(
                    session_id=run.id,
                    seq=1,
                    message="/chat",
                    started_at=ended,
                    ended_at=ended,
                    cause_code=TurnCause.BRIEF,
                )
            )
            chat_id = run.id
        closes = container.chat_close_service()
        assert isinstance(closes, ChatCloseService)
        assert closes is container.chat_close_service()
        coordinator = container.lifecycle_coordinator()

        coordinator.fire_startup()
        try:
            wait_until(
                lambda: _close_cause(container, chat_id) is CloseCause.TIMEOUT,
                "the chat closed by its timer",
            )
        finally:
            coordinator.shutdown()


class TestWaitTimerWiring:
    def test_the_timer_runs_from_startup_with_no_controller_and_fires_what_is_due(
        self, committed_app: Flask
    ) -> None:
        container = committed_app.container
        container.app_config.override(AppSettings(scheduler_tick_seconds=0.05))
        with scoped_session(container) as db:
            person = User(
                kind_code=UserKind.PERSON,
                subject="subject-ada",
                handle="ada",
                name="Ada Example",
                avatar_slot=1,
            )
            db.add(person)
            db.flush()
            project = Project(
                created_by_user_id=person.id,
                state_code=ProjectState.OPEN,
                slug="soup-club",
            )
            db.add(project)
            db.flush()
            run = AgentSession(
                project_id=project.id,
                kind_code="work",
                cwd="/work/Example",
                token_hash="a" * 64,
                state_code=SessionState.RUNNING,
            )
            db.add(run)
            db.flush()
            added = container.wait_service().add_timed_wait(
                project,
                run,
                "ESO refreshes",
                datetime.now(UTC) + timedelta(hours=1),
                None,
            )
            db.get_one(Wait, added.id).due_at = datetime.now(UTC) - timedelta(hours=1)
            wait_id = added.id
        timer = container.wait_timer()
        assert isinstance(timer, WaitTimer)
        assert timer is container.wait_timer()
        coordinator = container.lifecycle_coordinator()

        coordinator.fire_startup()
        try:
            wait_until(
                lambda: _firing_causes(container, wait_id) == [FiringCause.DUE],
                "the wait fired due by its timer",
            )
        finally:
            coordinator.shutdown()


class TestAppPageExpiryWiring:
    def test_the_timer_runs_from_startup_with_no_controller_and_expires_an_old_page(
        self, committed_app: Flask
    ) -> None:
        container = committed_app.container
        container.app_config.override(AppSettings(scheduler_tick_seconds=0.05))
        beat_at = datetime.now(UTC) - timedelta(seconds=EXPIRY_SECONDS + 1)
        with scoped_session(container) as db:
            person = User(
                kind_code=UserKind.PERSON,
                subject="subject-ada",
                handle="ada",
                name="Ada Example",
                avatar_slot=1,
            )
            db.add(person)
            db.flush()
            db.add(AppPage(user_id=person.id, beat_at=beat_at))
        service = container.app_page_service()
        assert isinstance(service, AppPageService)
        assert service is container.app_page_service()
        coordinator = container.lifecycle_coordinator()

        coordinator.fire_startup()
        try:
            wait_until(
                lambda: _app_page_count(container) == 0,
                "the old page expired by its timer",
            )
        finally:
            coordinator.shutdown()


def _app_page_count(container: ServiceContainer) -> int:
    with scoped_session(container) as db:
        return len(db.scalars(select(AppPage.id)).all())


def _firing_causes(container: ServiceContainer, wait_id: uuid.UUID) -> list[str]:
    with scoped_session(container) as db:
        return list(
            db.scalars(
                select(WaitFiring.cause_code).where(WaitFiring.wait_id == wait_id)
            )
        )


class TestWaitBatcherWiring:
    def test_the_batcher_runs_from_startup_and_places_a_fired_waits_run(
        self,
        committed_app: Flask,
        fake_controller: ServedFakeController,
        test_app_settings: AppSettings,
    ) -> None:
        container = committed_app.container
        container.app_config.override(
            test_app_settings.model_copy(
                update={
                    "controller_url": fake_controller.url,
                    "scheduler_tick_seconds": 0.05,
                    "wait_quiet_window_seconds": 0.05,
                }
            )
        )
        client_of(container, fake_controller)
        fake_controller.add_environment(
            STORE_ENVIRONMENT_ID, name="PilotProjects", status="running", exempt=True
        )
        with scoped_session(container) as db:
            store_environment(db)
            person = User(
                kind_code=UserKind.PERSON,
                subject="subject-ada",
                handle="ada",
                name="Ada Example",
                avatar_slot=1,
            )
            db.add(person)
            db.flush()
            project = Project(
                created_by_user_id=person.id,
                state_code=ProjectState.OPEN,
                slug="soup-club",
            )
            db.add(project)
            db.flush()
            run = AgentSession(
                project_id=project.id,
                kind_code="work",
                cwd="/work/Example",
                token_hash="a" * 64,
                state_code=SessionState.RUNNING,
            )
            db.add(run)
            db.flush()
            waits = container.wait_service()
            added = waits.add_card_wait(
                project, run, "Slice 058 completes", ["ANS-312"], ["Done"], None
            )
            assert (
                waits.fire_transition(
                    ReportedTransition(
                        card="ANS-312",
                        from_state=None,
                        to_state="Done",
                        at=datetime.now(UTC),
                        by=None,
                    )
                )
                == 1
            )
            wait_id = added.id
        batcher = container.wait_batcher()
        assert isinstance(batcher, WaitBatcher)
        assert batcher is container.wait_batcher()
        # Built before STARTUP, as the app's background start builds it: its
        # jobs and timers register then.
        container.session_start_service()
        coordinator = container.lifecycle_coordinator()

        coordinator.fire_startup()
        try:
            wait_until(
                lambda: _runs_of(container, wait_id) == 1,
                "the wait's run placed by the batcher",
            )
        finally:
            coordinator.shutdown()


def _runs_of(container: ServiceContainer, wait_id: uuid.UUID) -> int:
    with scoped_session(container) as db:
        return len(
            db.scalars(
                select(Work.id).where(
                    Work.trigger_code == WorkTrigger.WAIT_FIRED,
                    Work.trigger_item_id == wait_id,
                )
            ).all()
        )


class TestStoreUpdaterWiring:
    def test_an_update_the_command_makes_runs_from_its_tick_to_its_lift(
        self,
        committed_app: Flask,
        fake_controller: ServedFakeController,
        test_app_settings: AppSettings,
    ) -> None:
        """Taken up within a tick, the store the record names reset, its
        sidecar's manifest through the sync's route, the lift (F144.3)."""
        container = committed_app.container
        container.app_config.override(
            test_app_settings.model_copy(
                update={
                    "controller_url": fake_controller.url,
                    "scheduler_tick_seconds": 0.05,
                }
            )
        )
        client_of(container, fake_controller)
        fake_controller.add_environment(
            STORE_ENVIRONMENT_ID, name="PilotProjects", status="running", exempt=True
        )
        with scoped_session(container) as db:
            store_environment(db)
        updater = container.store_updater()
        assert isinstance(updater, StoreUpdater)
        assert updater is container.store_updater()
        coordinator = container.lifecycle_coordinator()

        coordinator.fire_startup()
        try:
            with scoped_session(container):
                update_id = container.store_update_service().make().id
            wait_until(
                lambda: _store_update(container, update_id).acted_at is not None,
                "the store reset",
            )
            sidecar = FakeSidecar(committed_app.test_client())
            assert sidecar.post_manifest({}, {}).status_code == 200
            wait_until(
                lambda: _store_update(container, update_id).lifted_at is not None,
                "the hold lifted",
            )
        finally:
            coordinator.shutdown()
        assert fake_controller.environment(STORE_ENVIRONMENT_ID).resets == 1


def _store_update(container: ServiceContainer, update_id: int) -> StoreUpdate:
    with scoped_session(container) as db:
        update = db.get_one(StoreUpdate, update_id)
        db.expunge(update)
        return update


def _close_cause(container: ServiceContainer, chat_id: uuid.UUID) -> CloseCause | None:
    with scoped_session(container) as db:
        return db.get_one(Chat, chat_id).close_cause_code


class TestSessionStartWiring:
    def test_a_start_after_startup_runs_to_its_briefs_send(
        self, committed_app: Flask, fake_controller: ServedFakeController
    ) -> None:
        container = committed_app.container
        container.app_config.override(
            AppSettings(controller_url=fake_controller.url, scheduler_tick_seconds=0.05)
        )
        client_of(container, fake_controller)
        with scoped_session(container) as db:
            person = User(
                kind_code=UserKind.PERSON,
                subject="subject-ada",
                handle="ada",
                name="Ada Example",
                avatar_slot=1,
            )
            db.add(person)
            db.flush()
            project = Project(created_by_user_id=person.id)
            db.add(project)
            db.flush()
            project_id = project.id
        starts = container.session_start_service()
        assert isinstance(starts, SessionStartService)
        coordinator = container.lifecycle_coordinator()

        coordinator.fire_startup()
        try:
            with scoped_session(container) as db:
                run_id = starts.start_work(
                    db,
                    project_id,
                    "example/Example",
                    title="Renaming the badge",
                    cwd="/work/Example",
                    brief="Rename the badge.",
                    message="Rename the badge.",
                ).id
            wait_until(
                lambda: _state(container, run_id) == SessionState.RUNNING,
                "the brief sent",
            )
        finally:
            coordinator.shutdown()

    def test_a_start_hands_its_session_the_configured_mcp_server(
        self, committed_app: Flask, fake_controller: ServedFakeController
    ) -> None:
        container = committed_app.container
        container.app_config.override(
            AppSettings(
                controller_url=fake_controller.url,
                scheduler_tick_seconds=0.05,
                mcp_server_url="https://pilot-mcp.example.com/mcp",
            )
        )
        client_of(container, fake_controller)
        with scoped_session(container) as db:
            person = User(
                kind_code=UserKind.PERSON,
                subject="subject-ada",
                handle="ada",
                name="Ada Example",
                avatar_slot=1,
            )
            db.add(person)
            db.flush()
            project = Project(created_by_user_id=person.id)
            db.add(project)
            db.flush()
            project_id = project.id
        starts = container.session_start_service()
        coordinator = container.lifecycle_coordinator()

        coordinator.fire_startup()
        try:
            with scoped_session(container) as db:
                run_id = starts.start_work(
                    db,
                    project_id,
                    "example/Example",
                    title="Renaming the badge",
                    cwd="/work/Example",
                    brief="Rename the badge.",
                    message="Rename the badge.",
                ).id
            wait_until(
                lambda: _state(container, run_id) == SessionState.RUNNING,
                "the brief sent",
            )
        finally:
            coordinator.shutdown()
        with scoped_session(container) as db:
            run = db.get_one(AgentSession, run_id)
            assert run.environment_id is not None
            assert run.controller_session is not None
            body = fake_controller.session(
                run.environment_id, run.controller_session
            ).create_body
            (entry,) = body["mcpConfig"]
            assert json.loads(entry)["mcpServers"]["pilot"]["url"] == (
                "https://pilot-mcp.example.com/mcp"
            )
            token, url = body["env"]
            assert run.token_hash == token_hash(token.removeprefix("PILOT_TOKEN="))
            assert url == "PILOT_MCP_URL=https://pilot-mcp.example.com/mcp"


class TestNotificationReconcileWiring:
    def test_with_a_key_a_commit_pushes_a_members_browser_the_item(
        self,
        committed_app: Flask,
        fake_push_service: ServedFakePushService,
        vapid_key: str,
    ) -> None:
        container = committed_app.container
        container.app_config.override(AppSettings(vapid_private_key=vapid_key))
        browser = fake_push_service.browser(VapidKey(vapid_key).public_key)
        service = container.notification_reconcile_service()
        assert isinstance(service, NotificationReconcileService)
        assert service is container.notification_reconcile_service()
        coordinator = container.lifecycle_coordinator()

        coordinator.fire_startup()
        try:
            with scoped_session(container) as db:
                person = User(
                    kind_code=UserKind.PERSON,
                    subject="subject-ada",
                    handle="ada",
                    name="Ada Example",
                    avatar_slot=1,
                )
                db.add(person)
                db.flush()
                PushSubscriptionService(db).subscribe(
                    person, browser.endpoint, browser.keys.p256dh, browser.keys.auth
                )
                project = Project(
                    created_by_user_id=person.id,
                    state_code=ProjectState.OPEN,
                    slug="camp",
                )
                db.add(project)
                db.flush()
                db.add(
                    ProjectMember(
                        project_id=project.id,
                        user_id=person.id,
                        joined_at=datetime.now(UTC),
                    )
                )
                # A stopped work item waits on Ada.
                db.add(Environment(id="env-a", name="A", exempt=False))
                run = AgentSession(
                    project_id=project.id,
                    environment_id="env-a",
                    kind_code="work",
                    cwd="/work/Example",
                    token_hash="1" * 64,
                    state_code=SessionState.STOPPED,
                )
                db.add(run)
                db.flush()
                db.add(
                    Item(
                        id=run.id,
                        project_id=project.id,
                        seq=1,
                        kind_code="work",
                        title="Build the camp",
                        created_by_session_id=run.id,
                    )
                )
                db.flush()
                db.add(
                    Work(
                        id=run.id,
                        project_id=project.id,
                        session_kind_code="work",
                        autopilot=False,
                    )
                )
                container.engine_bus().emit(ProjectChanged(project.id))
                item_id = str(run.id)
            wait_until(
                lambda: (
                    [push.tag for push in fake_push_service.pushes(browser.endpoint)]
                    == [item_id]
                ),
                "the item's notification pushed",
            )
        finally:
            coordinator.shutdown()

    def test_with_no_key_it_registers_and_hears_nothing(
        self, committed_app: Flask
    ) -> None:
        container = committed_app.container
        container.app_config.override(AppSettings())
        supervisor = container.supervisor()
        bus = container.engine_bus()

        with (
            patch.object(supervisor, "register_job") as register_job,
            patch.object(bus, "subscribe") as hear_bus,
        ):
            container.notification_reconcile_service()

        register_job.assert_not_called()
        hear_bus.assert_not_called()


class TestAlarmWiring:
    def test_with_a_key_the_outage_alarms_a_persons_browser_online_or_not(
        self,
        committed_app: Flask,
        fake_push_service: ServedFakePushService,
        vapid_key: str,
    ) -> None:
        """After its time, under its own `tag`: Ada's going offline, her last
        page's away, writes nothing first, and a page of hers counts when the
        outage comes due."""
        container = committed_app.container
        container.app_config.override(
            AppSettings(
                vapid_private_key=vapid_key,
                scheduler_tick_seconds=0.05,
                outage_alarm_after_seconds=0.2,
            )
        )
        browser = fake_push_service.browser(VapidKey(vapid_key).public_key)
        with scoped_session(container) as db:
            person = User(
                kind_code=UserKind.PERSON,
                subject="subject-ada",
                handle="ada",
                name="Ada Example",
                avatar_slot=1,
            )
            db.add(person)
            db.flush()
            PushSubscriptionService(db).subscribe(
                person, browser.endpoint, browser.keys.p256dh, browser.keys.auth
            )
            person_id = person.id
        service = container.alarm_service()
        assert isinstance(service, AlarmService)
        assert service is container.alarm_service()
        pages = container.app_page_service()
        with scoped_session(container) as db:
            gone = pages.begin(db, db.get_one(User, person_id), None)
        with scoped_session(container) as db:
            pages.away(db, db.get_one(User, person_id), gone)
        with scoped_session(container) as db:
            assert db.get_one(User, person_id).alarm_seen_at is None
            pages.begin(db, db.get_one(User, person_id), None)
        outage = container.controller_outage()
        ticks = _alarm_ticks()
        coordinator = container.lifecycle_coordinator()

        coordinator.fire_startup()
        try:
            wait_until(lambda: _alarm_ticks() >= ticks + 2, "two due ticks")
            outage.call_unanswered()
            wait_until(
                lambda: (
                    [push.tag for push in fake_push_service.pushes(browser.endpoint)]
                    == ["outage"]
                ),
                "the outage's alarm pushed",
            )
        finally:
            coordinator.shutdown()

    def test_with_no_key_it_registers_and_hears_nothing(
        self, committed_app: Flask
    ) -> None:
        container = committed_app.container
        container.app_config.override(AppSettings())
        supervisor = container.supervisor()
        conditions = container.condition_service()

        with (
            patch.object(supervisor, "register_job") as register_job,
            patch.object(supervisor, "register_timer") as register_timer,
            patch.object(conditions, "subscribe") as hear_conditions,
        ):
            container.alarm_service()

        register_job.assert_not_called()
        register_timer.assert_not_called()
        hear_conditions.assert_not_called()


def _alarm_ticks() -> float:
    return metric_value(TIMER_RUNS_TOTAL, timer=ALARM_DUE_TIMER, outcome="ok")


def _watchdog_ticks() -> float:
    return metric_value(TIMER_RUNS_TOTAL, timer=WATCHDOG_TIMER, outcome="ok")


def _state(container: ServiceContainer, run_id: uuid.UUID) -> SessionState:
    with scoped_session(container) as db:
        return db.get_one(AgentSession, run_id).state_code


def _stopped_owed(container: ServiceContainer, run_id: uuid.UUID) -> bool:
    with scoped_session(container) as db:
        run = db.get_one(AgentSession, run_id)
        return run.state_code == SessionState.STOPPED and run.nudge_owed_at is not None


def _halted(container: ServiceContainer) -> bool:
    with scoped_session(container) as db:
        return container.usage_halts().halted(db) is not None


def _owed(container: ServiceContainer, run_id: uuid.UUID) -> bool:
    with scoped_session(container) as db:
        return db.get_one(AgentSession, run_id).nudge_owed_at is not None


def _last_message(container: ServiceContainer, run_id: uuid.UUID) -> str:
    with scoped_session(container) as db:
        return db.scalars(
            select(Turn.message)
            .where(Turn.session_id == run_id)
            .order_by(Turn.seq.desc())
            .limit(1)
        ).one()


def _done(container: ServiceContainer, run_id: uuid.UUID) -> bool:
    with scoped_session(container) as db:
        return db.get_one(Item, run_id).done_at is not None


def _turns_ended(container: ServiceContainer, run_id: uuid.UUID) -> int | None:
    with scoped_session(container) as db:
        run = db.get_one(AgentSession, run_id)
        return run.turns if run.state_code == SessionState.IDLE else None


def _restart_acted(container: ServiceContainer) -> bool:
    """Whether a Store Update of act `restart` has its `acted_at`."""
    with scoped_session(container) as db:
        return (
            db.scalar(
                select(StoreUpdate.id).where(
                    StoreUpdate.act_code == StoreUpdateAct.RESTART,
                    StoreUpdate.acted_at.is_not(None),
                )
            )
            is not None
        )


def _last_state(container: ServiceContainer, env_id: str) -> str | None:
    with scoped_session(container) as db:
        environment = db.get(Environment, env_id)
        assert environment is not None
        return environment.last_state
