"""Dependency injection container for services."""

from collections.abc import Callable
from typing import Any

from dependency_injector import containers, providers
from sqlalchemy import Engine
from sqlalchemy.orm import sessionmaker

from app.app_config import AppSettings
from app.config import Settings
from app.services.apps_service import AppsService
from app.services.auth_service import AuthService
from app.services.badges_service import BadgesService
from app.services.channels_service import ChannelsService
from app.services.conditions_service import ConditionsService
from app.services.core_telling import CoreTelling
from app.services.event_clean_up_service import EventCleanUpService
from app.services.event_stream_service import EventStreamService
from app.services.fake_keycloak import FakeKeycloak
from app.services.health_service import HealthService
from app.services.metrics_service import MetricsService
from app.services.oidc_client_service import OidcClientService
from app.services.people_service import PeopleService
from app.services.renewal_service import RenewalService
from app.services.sources_service import SourcesService
from app.services.sse_connection_manager import SSEConnectionManager
from app.services.task_service import TaskService
from app.services.test_data_service import TestDataService
from app.services.testing_service import TestingService
from app.utils.lifecycle_coordinator import LifecycleCoordinator
from app.utils.temp_file_manager import TempFileManager

# Background service startup registry. Services register lambdas here
# (co-located with their provider definitions) that are invoked by
# start_background_services() during app startup.
_background_starters: list[Callable[[Any], None]] = []


def register_for_background_startup(fn: Callable[[Any], None]) -> None:
    """Register a callable to be invoked during background service startup."""
    _background_starters.append(fn)


def require_every_apps_client(container: Any) -> None:
    """Production refuses to start without knowing which client each app signs in with.
    A command never gets here, since it starts no background service."""
    if container.config().is_production:
        container.app_config().require_every_client()


class ServiceContainer(containers.DeclarativeContainer):
    """Container for service dependency injection."""

    # The container itself, for a service that opens sessions of its own
    __self__ = providers.Self()

    # Configuration providers
    config = providers.Dependency(instance_of=Settings)
    app_config = providers.Dependency(instance_of=AppSettings)
    # For what reads beside any session, on a thread of its own
    engine = providers.Dependency(instance_of=Engine)
    session_maker = providers.Dependency(instance_of=sessionmaker)
    db_session = providers.ContextLocalSingleton(session_maker.provided.call())

    # Before any that starts a thread, so that a refusal starts none
    register_for_background_startup(require_every_apps_client)

    # Lifecycle coordinator - manages startup and graceful shutdown
    lifecycle_coordinator = providers.Singleton(
        LifecycleCoordinator,
        graceful_shutdown_timeout=config.provided.graceful_shutdown_timeout,
    )

    # Health service - services register their own readiness checks with it
    health_service = providers.Singleton(
        HealthService,
        lifecycle_coordinator=lifecycle_coordinator,
        settings=config,
    )

    # Temp file manager
    temp_file_manager = providers.Singleton(
        TempFileManager,
        lifecycle_coordinator=lifecycle_coordinator,
    )
    register_for_background_startup(
        lambda c: c.temp_file_manager().start_cleanup_thread()
    )

    # Metrics service - background thread for Prometheus metrics
    metrics_service = providers.Singleton(
        MetricsService,
        container=providers.Self(),
        lifecycle_coordinator=lifecycle_coordinator,
    )

    # Auth services - OIDC authentication. Who has the role `editor` is let in.
    oidc_client_service = providers.Singleton(
        OidcClientService, config=config, role="editor", health_service=health_service
    )
    auth_service = providers.Singleton(
        AuthService,
        config=config,
        oidc_client_service=oidc_client_service,
        lifecycle_coordinator=lifecycle_coordinator,
    )
    register_for_background_startup(lambda c: c.auth_service().startup())
    renewal_service = providers.Singleton(
        RenewalService,
        oidc_client_service=oidc_client_service,
        auth_service=auth_service,
    )

    # The Users, and Core's events, by which the other apps' copies of them follow
    people_service = providers.Factory(PeopleService, db=db_session)
    event_stream_service = providers.Singleton(
        EventStreamService, engine=engine, lifecycle_coordinator=lifecycle_coordinator
    )
    # From the start, so that it hears of the stop also before the first stream
    register_for_background_startup(lambda c: c.event_stream_service())

    # What each app last told of itself, Core among them, and the clean-up of Core's events
    # by it
    apps_service = providers.Factory(
        AppsService, db=db_session, clients=app_config.provided.app_clients
    )
    core_telling = providers.Singleton(
        CoreTelling,
        container=__self__,
        health_service=health_service,
        lifecycle_coordinator=lifecycle_coordinator,
    )
    register_for_background_startup(lambda c: c.core_telling().start())
    event_clean_up_service = providers.Singleton(
        EventCleanUpService,
        container=__self__,
        engine=engine,
        lifecycle_coordinator=lifecycle_coordinator,
    )
    register_for_background_startup(lambda c: c.event_clean_up_service().start())

    # The people of the dev seed, and those that the testing endpoints make
    test_data_service = providers.Factory(
        TestDataService, db=db_session, people_service=people_service
    )

    # The suites' own, behind the endpoints that testing mode alone has
    testing_service = providers.Singleton(TestingService)
    fake_keycloak = providers.ThreadSafeSingleton(
        FakeKeycloak,
        issuer=config.provided.oidc_issuer_url,
        audience=config.provided.oidc_audience,
        client_id=config.provided.oidc_client_id,
        client_secret=config.provided.oidc_client_secret,
    )

    # SSE connection manager (always included - TaskService depends on it)
    sse_connection_manager = providers.Singleton(
        SSEConnectionManager,
        lifecycle_coordinator=lifecycle_coordinator,
    )

    # The apps' events, to the pages' streams
    channels_service = providers.Singleton(
        ChannelsService,
        sse_connection_manager=sse_connection_manager,
        lifecycle_coordinator=lifecycle_coordinator,
    )
    # From the start, so that it hears of the stop also before the first web socket
    register_for_background_startup(lambda c: c.channels_service())

    # What stands now, by the whole lists of the apps' sources
    sources_service = providers.Factory(
        SourcesService, db=db_session, apps_service=apps_service
    )
    badges_service = providers.Factory(
        BadgesService,
        db=db_session,
        sources_service=sources_service,
        sse_connection_manager=sse_connection_manager,
    )
    conditions_service = providers.Factory(
        ConditionsService,
        db=db_session,
        sources_service=sources_service,
        sse_connection_manager=sse_connection_manager,
    )

    # Task service - in-memory task management
    task_service = providers.Singleton(
        TaskService,
        lifecycle_coordinator=lifecycle_coordinator,
        sse_connection_manager=sse_connection_manager,
        max_workers=config.provided.task_max_workers,
        task_timeout=config.provided.task_timeout_seconds,
        cleanup_interval=config.provided.task_cleanup_interval_seconds,
    )
    register_for_background_startup(lambda c: c.task_service().startup())


def start_background_services(container: Any) -> None:
    """Eagerly instantiate and start all registered background services."""
    for starter in _background_starters:
        starter(container)
