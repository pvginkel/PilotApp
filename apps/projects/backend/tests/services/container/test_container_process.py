"""The container's start of the controller's client (design 2 §14; V12), its
supervisor (design 2 §7), and the jobs registered on it (design 2 §9, §13)."""

import logging
import threading
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from flask import Flask
from pilot_platform.events.following import STUCK_EVENT_SECONDS
from prometheus_client import REGISTRY
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import create_app
from app.agents.environment_claim_stop import ClaimStop
from app.agents.environment_idle_stop import IdleStop
from app.agents.environment_pool import EnvironmentPool
from app.agents.environment_service import GONE, EnvironmentService
from app.agents.environment_upkeep import UPKEEP_TIMER
from app.agents.fleet_consumer import FleetConsumer
from app.app_config import AppSettings
from app.config import Settings, Stage
from app.database import scoped_session
from app.exceptions import ConfigurationError
from app.models import FOLLOWED_APPS, Environment, StoreUpdate
from app.models.reference import EnvironmentUse, StoreUpdateAct
from app.services.container import ServiceContainer
from app.services.container_process import (
    install_line_guard,
    install_pool_guard,
    install_statement_cap,
    require_core,
    require_pilot_server,
    require_vapid_key,
    start_controller_transport,
)
from app.services.environment_store_refresh import StoreRefresh
from app.services.supervisor import JOB_UP, TIMER_RUNS_TOTAL, Supervisor
from app.services.web_push import VapidKey
from tests.conftest_infrastructure import (
    _clear_prometheus_registry,
    _create_test_app,
    _dispose_app,
    wait_for_the_sign_in_check,
)
from tests.support.core import RunningCore, as_the_app_of
from tests.support.environments import store_environment
from tests.support.fake_controller import ServedFakeController, client_of
from tests.support.fake_sidecar import STORE_ENVIRONMENT_ID
from tests.support.supervisor import (
    WAIT_SECONDS,
    listening,
    metric_value,
    wait_until,
)
from tests.support.tls import invent_ca
from tests.worker_database import WorkerDatabase


def _container(settings: Settings, app_settings: AppSettings) -> ServiceContainer:
    container = ServiceContainer()
    container.config.override(settings)
    container.app_config.override(app_settings)
    return container


def _follows_core(app: Flask) -> bool:
    with scoped_session(app.container) as session:
        return "core" in session.scalars(select(FOLLOWED_APPS.table.c.name)).all()


def _checks(app: Flask, container: ServiceContainer) -> dict[str, object]:
    with app.app_context():
        body, _ = container.health_service().check_readyz()
    checks: dict[str, object] = body["checks"]
    return checks


class TestStartControllerTransport:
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
            start_controller_transport(container)

    @pytest.mark.usefixtures("ample_checks")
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

        start_controller_transport(container)

        assert _checks(app, container)["controller"] == {
            "status": "ok",
            "critical": False,
        }

    def test_with_no_controller_the_app_runs_without_one(
        self, app: Flask, test_settings: Settings
    ) -> None:
        container = _container(test_settings, AppSettings())

        start_controller_transport(container)

        assert "controller" not in _checks(app, container)
        # A service that calls Agents is built all the same.
        container.agents()

    def test_outside_production_a_url_is_enough(
        self, app: Flask, test_settings: Settings, fake_controller: ServedFakeController
    ) -> None:
        container = _container(
            test_settings,
            AppSettings(controller_url=fake_controller.url),
        )

        start_controller_transport(container)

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

        start_controller_transport(container)

        assert "controller" in _checks(app, container)

    @pytest.mark.usefixtures("ample_checks")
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

            start_controller_transport(container)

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


class TestInstallLineGuard:
    def test_under_line_guard_it_installs_the_guard(
        self, test_settings: Settings
    ) -> None:
        container = _container(test_settings, AppSettings(line_guard=True))

        install_line_guard(container)
        try:
            assert container.line_guard().installed
        finally:
            container.line_guard().uninstall()

    def test_unset_it_installs_none(self, test_settings: Settings) -> None:
        container = _container(test_settings, AppSettings())

        install_line_guard(container)

        assert not container.line_guard().installed

    @pytest.mark.parametrize(
        "update",
        [{"flask_env": "development"}, {"stage": Stage("prd")}],
        ids=["outside-testing-mode", "testing-on-prd"],
    )
    def test_outside_testing_mode_the_server_does_not_start(
        self, test_settings: Settings, update: dict[str, object]
    ) -> None:
        container = _container(
            test_settings.model_copy(update=update), AppSettings(line_guard=True)
        )

        with pytest.raises(ConfigurationError, match="LINE_GUARD requires"):
            install_line_guard(container)
        assert not container.line_guard().installed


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


class TestRequireCore:
    def test_production_refuses_to_start_without_cores_address(
        self, test_settings: Settings
    ) -> None:
        container = _container(
            test_settings.model_copy(update={"flask_env": "production"}), AppSettings()
        )

        with pytest.raises(ConfigurationError, match="CORE_URL must be set"):
            require_core(container)

    @pytest.mark.parametrize(
        ("lacks", "refusal"),
        [
            ({"core_client_id": ""}, "CORE_CLIENT_ID and CORE_CLIENT_SECRET must be"),
            ({"core_client_secret": ""}, "CORE_CLIENT_ID and CORE_CLIENT_SECRET must"),
            ({"sign_in_enabled": False}, "SIGN_IN_ENABLED must be true"),
        ],
    )
    def test_nor_does_it_without_its_own_client_or_with_sign_in_off(
        self, test_settings: Settings, lacks: dict[str, object], refusal: str
    ) -> None:
        container = _container(
            test_settings.model_copy(update={"flask_env": "production"}),
            AppSettings(**{**as_the_app_of("http://core.example"), **lacks}),
        )

        with pytest.raises(ConfigurationError, match=refusal):
            require_core(container)

    def test_production_starts_with_the_address_of_a_core_that_is_not_there(
        self, test_settings: Settings
    ) -> None:
        container = _container(
            test_settings.model_copy(update={"flask_env": "production"}),
            AppSettings(**as_the_app_of("http://core.example")),
        )

        require_core(container)

        assert container.auth_service().enabled

    def test_outside_production_the_app_runs_without_one(
        self, test_settings: Settings
    ) -> None:
        container = _container(test_settings, AppSettings())

        require_core(container)

        assert not container.auth_service().enabled
        assert not container.core_service().there_is_one

    def test_an_app_that_serves_has_all_that_leads_to_core_and_back_by_itself(
        self,
        core: RunningCore,
        worker_database: WorkerDatabase,
        test_settings: Settings,
    ) -> None:
        with worker_database.lend() as url:
            _clear_prometheus_registry()
            # A metric of a module's own, which the line above took out for the process.
            REGISTRY.register(STUCK_EVENT_SECONDS)
            with listening("pilot_core_client.channel_sender") as log:
                app = create_app(
                    test_settings.model_copy(update={"database_url": url}),
                    app_settings=AppSettings(**as_the_app_of(core.url)),
                )
                try:
                    wait_for_the_sign_in_check(app.container.auth_service())
                    wait_until(lambda: _follows_core(app), "Core's Users taken")
                    wait_until(
                        lambda: metric_value(JOB_UP, job="core-telling") == 1,
                        "the job that tells Core how the app is",
                    )
                    log.wait_for("The web socket to Core is open")
                    assert {"list-of-projects/holding", "list-of-projects/chats"} <= {
                        thread.name for thread in threading.enumerate()
                    }
                    metrics = app.test_client().get("/metrics").get_data(as_text=True)
                finally:
                    _dispose_app(app)
        assert 'pilot_stuck_event_seconds{follows="core"} 0.0' in metrics

    @pytest.fixture
    def production(self, app: Flask, test_settings: Settings) -> Settings:
        return test_settings.model_copy(
            update={
                "database_url": app.config["SQLALCHEMY_DATABASE_URI"],
                "flask_env": "production",
            }
        )

    def test_a_production_server_with_all_but_core_does_not_start(
        self,
        production: Settings,
        fake_controller: ServedFakeController,
        vapid_key: str,
    ) -> None:
        _clear_prometheus_registry()

        with pytest.raises(ConfigurationError, match="CORE_URL must be set"):
            create_app(
                production,
                app_settings=AppSettings(
                    controller_url=fake_controller.url,
                    controller_token="a-token",
                    mcp_server_url="https://pilot-mcp.example.com/mcp",
                    vapid_private_key=vapid_key,
                ),
            )

    def test_a_command_runs_without_core(self, production: Settings) -> None:
        _dispose_app(_create_test_app(production, AppSettings()))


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
        assert ticked.wait(WAIT_SECONDS)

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
