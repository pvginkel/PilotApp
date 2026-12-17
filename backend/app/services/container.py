"""Dependency injection container for services."""

from collections.abc import Callable
from typing import Any

from dependency_injector import containers, providers
from sqlalchemy.orm import sessionmaker

from app.app_config import AppSettings
from app.config import Settings
from app.dashboard.address import AddressService
from app.dashboard.assembly import CatalogueService
from app.dashboard.bounds import Bounds
from app.dashboard.counts import CountsService
from app.dashboard.digest import DigestService
from app.dashboard.items import ItemsService
from app.dashboard.lanes import LanesService
from app.dashboard.master_data import MasterDataService
from app.dashboard.reader import ReaderService
from app.dashboard.readings import ReadingsService
from app.dashboard.rows import RowsService
from app.dashboard.search import SearchService
from app.dashboard.series import SeriesService
from app.dashboard.strip import StripService
from app.dashboard.tasks import (
    AttributeCountsTask,
    CountsStarter,
    QuickFilterCountsTask,
)
from app.dashboard.words import WordsService
from app.engine.attachments import AttachmentStore, AttachService
from app.engine.bus import EngineBus
from app.engine.closed_chats import ClosedChats
from app.engine.documents import DocumentService
from app.engine.ingest import IngestService
from app.engine.plan import PlanService
from app.engine.record import RecordService
from app.engine.references import References
from app.engine.tree import TreeScope, TreeService
from app.engine.views import ViewService
from app.exceptions import ConfigurationError
from app.services.adoption_service import AdoptionService
from app.services.alarm_service import AlarmService
from app.services.app_page_service import AppPageService
from app.services.attachment_service import AttachmentService
from app.services.auth_service import AuthService
from app.services.brief_service import BriefService
from app.services.call_caches import CallCacheService
from app.services.caller_environment_service import CallerEnvironmentService
from app.services.chat_close_service import ChatCloseService
from app.services.chat_read_service import ChatReadService
from app.services.chat_service import ChatService
from app.services.clarification_service import ClarificationService
from app.services.condition_service import ConditionService
from app.services.controller_client import ControllerClient
from app.services.controller_outage import ControllerOutage
from app.services.conversation_read_service import ConversationReadService
from app.services.conversation_service import ConversationService
from app.services.conversation_use import ConversationUse
from app.services.dashboard_store_service import DashboardStoreService
from app.services.draft_service import DraftService
from app.services.effect_service import EffectService
from app.services.environment_acts import EnvironmentActs
from app.services.environment_claim_stop import ClaimStop
from app.services.environment_folders import EnvironmentFolders
from app.services.environment_idle_stop import IdleStop
from app.services.environment_person_start import PersonStart
from app.services.environment_pool import EnvironmentPool
from app.services.environment_room import EnvironmentRoom
from app.services.environment_service import EnvironmentService
from app.services.environment_stops import EnvironmentStops
from app.services.environment_store import EnvironmentStore
from app.services.environment_store_refresh import StoreRefresh
from app.services.environment_upkeep import EnvironmentUpkeep
from app.services.environment_warnings import EnvironmentWarnings
from app.services.fake_collector import FakeCollector
from app.services.fake_controller import FakeController
from app.services.fake_push_service import FakePushService
from app.services.fleet_consumer import FleetConsumer
from app.services.fleet_view import FleetView
from app.services.frontend_version_service import FrontendVersionService
from app.services.halt_file_service import HaltFileService
from app.services.health_service import HealthService
from app.services.item_service import ItemService
from app.services.job_service import JobService
from app.services.job_use import JobUse
from app.services.link_service import LinkService
from app.services.metrics_service import MetricsService
from app.services.notification_reconcile_service import (
    NotificationReconcileService,
)
from app.services.notification_settings_service import (
    NotificationSettingsService,
)
from app.services.oidc_client_service import OidcClientService
from app.services.people_service import PeopleService
from app.services.permalink_service import PermalinkService
from app.services.pilot_server import PilotServer
from app.services.pilot_store_service import PilotStoreService
from app.services.pilot_work_service import PilotWorkService
from app.services.price_service import PriceService
from app.services.project_chat_use import ProjectChatUse
from app.services.project_event_service import ProjectEventService
from app.services.project_service import ProjectService
from app.services.publication_service import PublicationService
from app.services.push_subscription_service import PushSubscriptionService
from app.services.quota_overrule_service import QuotaOverruleService
from app.services.quota_week_service import QuotaWeekService
from app.services.relay_service import RelayService
from app.services.relay_watchdog import RelayWatchdog
from app.services.repository_index_service import RepositoryIndexService
from app.services.repository_service import RepositoryService
from app.services.scenario_service import ScenarioService
from app.services.session_record_service import SessionRecordService
from app.services.session_start_service import SessionStartService
from app.services.session_stream_service import SessionStreamService
from app.services.session_use import SessionUses
from app.services.sse_connection_manager import SSEConnectionManager
from app.services.standalone_chat_read_service import StandaloneChatReadService
from app.services.standalone_chat_service import StandaloneChatService
from app.services.standalone_chat_stream import StandaloneChatStreams
from app.services.standalone_chat_title import StandaloneChatTitles
from app.services.standalone_chat_use import StandaloneChatUse
from app.services.standing_notification_service import (
    StandingNotificationService,
)
from app.services.start_gate import WorkSlots
from app.services.step_estimate import StepEstimates
from app.services.store_update_service import StoreUpdateService
from app.services.store_updater import StoreUpdater
from app.services.supervisor import Supervisor
from app.services.sync_service import SyncService
from app.services.sync_stream_service import SyncStreamService
from app.services.task_service import TaskService
from app.services.test_data_service import TestDataService
from app.services.testing_service import TestingService
from app.services.testing_sync_service import TestingSyncService
from app.services.timeline_service import TimelineService
from app.services.tracker_event_service import TrackerEventService
from app.services.tree_read_service import TreeReadService
from app.services.turn_end_read_service import TurnEndReadService
from app.services.usage_halts import UsageHalts, UsageWatcher
from app.services.usage_service import UsageService
from app.services.vocabulary_service import VocabularyService
from app.services.wait_batcher import WaitBatcher
from app.services.wait_service import WaitService
from app.services.wait_timer import WaitTimer
from app.services.walk_service import WalkService, register_collector_check
from app.services.web_push import WebPushService
from app.services.work_item_use import WorkItemUse
from app.services.write_back_service import WriteBackService
from app.utils.lifecycle_coordinator import LifecycleCoordinator
from app.utils.pool_guard import PoolGuard
from app.utils.read_hold import ReadHold
from app.utils.statement_cap import StatementCap
from app.utils.temp_file_manager import TempFileManager

# Background service startup registry. Services register lambdas here
# (co-located with their provider definitions) that are invoked by
# start_background_services() during app startup.
_background_starters: list[Callable[[Any], None]] = []


def register_for_background_startup(fn: Callable[[Any], None]) -> None:
    """Register a callable to be invoked during background service startup."""
    _background_starters.append(fn)


def install_pool_guard(container: "ServiceContainer") -> None:
    """Install the pool guard under POOL_GUARD, which testing mode alone
    takes, on a stage other than prd, as the testing endpoints do. Its
    starter is the first, so that the guard holds every checkout of the
    services' threads."""
    if not container.app_config().pool_guard:
        return
    config = container.config()
    if not config.is_testing or config.stage == "prd":
        raise ConfigurationError(
            "POOL_GUARD requires FLASK_ENV=testing and a STAGE other than prd"
        )
    container.pool_guard().install()


def install_statement_cap(container: "ServiceContainer") -> None:
    """Install the statement cap under STATEMENT_CAP, which testing mode
    alone takes, on a stage other than prd, as POOL_GUARD does. Its starter
    is the second, after the pool guard's, so that the cap sees every
    statement of the services' threads."""
    if not container.app_config().statement_cap:
        return
    config = container.config()
    if not config.is_testing or config.stage == "prd":
        raise ConfigurationError(
            "STATEMENT_CAP requires FLASK_ENV=testing and a STAGE other than prd"
        )
    container.statement_cap().install()


def start_controller_client(container: "ServiceContainer") -> None:
    """Build the controller's client, which registers its readiness check, when
    a controller is configured.

    Production refuses to start without one. The CLI builds the app without
    its background services and never gets here, so a migration needs no
    controller's settings.
    """
    app_config = container.app_config()
    if container.config().is_production and (
        app_config.controller_url is None or not app_config.controller_token
    ):
        raise ConfigurationError(
            "CONTROLLER_URL and CONTROLLER_TOKEN must be set in production"
        )
    if app_config.controller_url is not None:
        container.controller_client()


def require_vapid_key(container: "ServiceContainer") -> None:
    """Production refuses to start without the stage's VAPID key, which signs
    every push (F94, F142). The CLI never gets here, as
    `start_controller_client` says."""
    if (
        container.config().is_production
        and container.app_config().vapid_private_key is None
    ):
        raise ConfigurationError("VAPID_PRIVATE_KEY must be set in production")


def require_pilot_server(container: "ServiceContainer") -> None:
    """Production refuses to start without Pilot's MCP server's endpoint,
    which every session it creates is handed (TD §4.5). The CLI never gets
    here, as `start_controller_client` says."""
    if (
        container.config().is_production
        and container.app_config().mcp_server_url is None
    ):
        raise ConfigurationError("MCP_SERVER_URL must be set in production")


class ServiceContainer(containers.DeclarativeContainer):
    """Container for service dependency injection."""

    # The container itself, for a service that opens sessions of its own. An
    # inline providers.Self() argument resolves to None.
    __self__ = providers.Self()

    # Configuration providers
    config = providers.Dependency(instance_of=Settings)
    app_config = providers.Dependency(instance_of=AppSettings)
    session_maker = providers.Dependency(instance_of=sessionmaker)
    db_session = providers.ContextLocalSingleton(session_maker.provided.call())

    # The pool guard on every nesting of the process (app/utils/pool_guard.py),
    # its nestings taken under /api/testing/pool-guard in testing mode
    pool_guard = providers.Singleton(PoolGuard, watched=None)
    register_for_background_startup(lambda c: install_pool_guard(c))

    # The statement cap on every statement of the process
    # (app/utils/statement_cap.py), the statements over it taken under
    # /api/testing/statement-cap in testing mode
    statement_cap = providers.Singleton(StatementCap, watched=None)
    register_for_background_startup(lambda c: install_statement_cap(c))

    # Testing service - test sessions and content generation
    testing_service = providers.Factory(TestingService)

    # Lifecycle coordinator - manages startup and graceful shutdown
    lifecycle_coordinator = providers.Singleton(
        LifecycleCoordinator,
        graceful_shutdown_timeout=config.provided.graceful_shutdown_timeout,
    )

    # Health service - callback registry for health checks
    health_service = providers.Singleton(
        HealthService,
        lifecycle_coordinator=lifecycle_coordinator,
        settings=config,
    )

    # The controller unreachable, as this process last met it (design 2
    # §13.4): every call of the client's, and the fleet stream, turn it.
    controller_outage = providers.Singleton(ControllerOutage)

    # The reference rows the reads look up, kept for the process's life, as
    # app/engine/references.py keeps them
    references = providers.Singleton(References)

    # A closed chat's paragraphs in chat.md, kept for the process's life, as
    # app/engine/closed_chats.py keeps them
    closed_chats = providers.Singleton(ClosedChats)

    # Every Session's use, by its Session Kind (design 7 decision 5): the
    # shared steps ask it what is its own. A later use is one more here.
    session_uses = providers.Singleton(
        SessionUses,
        uses=providers.List(
            providers.Singleton(
                ProjectChatUse,
                container=__self__,
                create_refusals_max=app_config.provided.create_refusals_max,
            ),
            providers.Singleton(ConversationUse, container=__self__),
            providers.Singleton(JobUse, container=__self__),
            providers.Singleton(WorkItemUse, container=__self__),
            providers.Singleton(StandaloneChatUse, container=__self__),
        ),
    )

    # The slot, the gate's fourth condition (design 2 §13.5): the start raises
    # its event at a work item's start, the relay and the start at its end.
    work_slots = providers.Singleton(
        WorkSlots,
        work_max=app_config.provided.work_parallelism_max,
        project_max=app_config.provided.project_parallelism_max,
    )

    # The time a running work item still takes, under its settings (F156.10)
    step_estimates = providers.Singleton(
        StepEstimates,
        window=app_config.provided.estimate_window_steps,
        running=app_config.provided.estimate_running_steps,
        slow_factor=app_config.provided.estimate_run_slow_factor,
    )

    # The KubeCoder controller's client (design 2 §14). Its starter is
    # registered before any that starts a thread, so a refusal starts none.
    controller_client = providers.Singleton(
        ControllerClient,
        base_url=app_config.provided.controller_url,
        token=app_config.provided.controller_token,
        health_service=health_service,
        outage=controller_outage,
        ca_file=app_config.provided.controller_ca_file,
    )
    register_for_background_startup(lambda c: start_controller_client(c))

    # Pilot's MCP server, handed to every headless session the start and the
    # relay create (TD §4.5); its check, too, starts no thread.
    pilot_server = providers.Singleton(
        PilotServer, url=app_config.provided.mcp_server_url
    )
    register_for_background_startup(lambda c: require_pilot_server(c))

    # Web push to a person's browsers, under the stage's key (F94, F142); its
    # check, too, starts no thread.
    web_push_service = providers.Singleton(
        WebPushService,
        private_key=app_config.provided.vapid_private_key,
        contact=config.provided.baseurl,
    )
    register_for_background_startup(lambda c: require_vapid_key(c))

    # The controller's fake, served under /api/testing/controller in testing mode
    fake_controller = providers.Singleton(
        FakeController, token=app_config.provided.controller_token
    )

    # The fake push service, served under /api/testing/push-service in testing
    # mode
    fake_push_service = providers.Singleton(FakePushService)

    # The collector's fake, served under /api/testing/collector in testing mode
    fake_collector = providers.Singleton(
        FakeCollector, token=app_config.provided.collector_token
    )

    # The supervisor: the long-lived jobs' threads (design 2 §7). Built by its
    # starter so that it hears STARTUP; jobs register on it before then.
    supervisor = providers.Singleton(
        Supervisor,
        container=__self__,
        lifecycle_coordinator=lifecycle_coordinator,
        controller_configured=providers.Callable(
            lambda url: url is not None, app_config.provided.controller_url
        ),
        scheduler_tick_seconds=app_config.provided.scheduler_tick_seconds,
    )
    register_for_background_startup(lambda c: c.supervisor())

    # The fleet consumer keeps the Environment rows current; the environment
    # service starts environments and runs the shutdown and delete timers
    # (design 2 §13).
    # Each registers its job on the supervisor when built, before STARTUP.
    fleet_consumer = providers.Singleton(
        FleetConsumer,
        container=__self__,
        supervisor=supervisor,
        controller_outage=controller_outage,
    )
    register_for_background_startup(lambda c: c.fleet_consumer())
    # The subscription's usage, which the fleet consumer hands it (design 4
    # §6); built at startup so that its age gauge reads it from the first.
    usage_service = providers.Singleton(UsageService, container=__self__)
    register_for_background_startup(lambda c: c.usage_service())
    # The usage halts, the gate's first condition (design 4 §6), and their
    # watcher, which tells of their turns at each reading and on its timer,
    # registered on the supervisor when built, before STARTUP.
    usage_halts = providers.Singleton(
        UsageHalts,
        week_limit=app_config.provided.week_first_limit,
        week_allowance=app_config.provided.week_allowance,
        week_second_limit=app_config.provided.week_second_limit,
        five_hour_limit=app_config.provided.five_hour_limit,
        week_halt=app_config.provided.week_halt,
        five_hour_halt=app_config.provided.five_hour_halt,
    )
    usage_watcher = providers.Singleton(
        UsageWatcher,
        container=__self__,
        supervisor=supervisor,
        usage_service=usage_service,
        usage_halts=usage_halts,
    )
    register_for_background_startup(lambda c: c.usage_watcher())
    # The Quota Weeks, brought to the reset each reading recorded names (DB
    # Usage); built at startup so that it hears the first.
    quota_week_service = providers.Singleton(
        QuotaWeekService, container=__self__, usage_service=usage_service
    )
    register_for_background_startup(lambda c: c.quota_week_service())
    # The halt file where a work item runs under a cooperative halt or its
    # project's pause (design 2 §13.4); its job and timer register on the
    # supervisor when built, before STARTUP.
    halt_file_service = providers.Singleton(
        HaltFileService,
        container=__self__,
        supervisor=supervisor,
        usage_halts=usage_halts,
        work_slots=work_slots,
        week_halt=app_config.provided.week_halt,
        five_hour_halt=app_config.provided.five_hour_halt,
    )
    register_for_background_startup(lambda c: c.halt_file_service())
    environment_service = providers.Singleton(
        EnvironmentService,
        container=__self__,
        stop_after_seconds=app_config.provided.environment_stop_after_seconds,
    )
    # The upkeep sweep (design 6 decision 5); its timer registers on the
    # supervisor, and each rule on the sweep, when built, before STARTUP.
    environment_upkeep = providers.Singleton(EnvironmentUpkeep, supervisor=supervisor)
    environment_claim_stop = providers.Singleton(
        ClaimStop,
        container=__self__,
        upkeep=environment_upkeep,
        environment_service=environment_service,
    )
    register_for_background_startup(lambda c: c.environment_claim_stop())
    environment_pool = providers.Singleton(
        EnvironmentPool,
        container=__self__,
        supervisor=supervisor,
        environment_service=environment_service,
        delete_after_seconds=app_config.provided.environment_delete_after_seconds,
    )
    register_for_background_startup(lambda c: c.environment_pool())
    # The store, the record's or, while it names none, the setting's (F170.2).
    environment_store = providers.Singleton(
        EnvironmentStore,
        store_environment_id=app_config.provided.store_environment_id,
    )
    environment_idle_stop = providers.Singleton(
        IdleStop,
        container=__self__,
        upkeep=environment_upkeep,
        environment_store=environment_store,
        idle_after_seconds=app_config.provided.environment_idle_stop_after_seconds,
    )
    register_for_background_startup(lambda c: c.environment_idle_stop())
    # The room made at the node's cap (F171.5), which the core's create, start
    # and reset ask for at its refusal.
    environment_room = providers.Singleton(
        EnvironmentRoom,
        container=__self__,
        environment_service=environment_service,
        environment_store=environment_store,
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

    # Auth services - OIDC authentication
    auth_service = providers.Singleton(
        AuthService, config=config, read_role="editor", write_role="editor"
    )
    oidc_client_service = providers.Singleton(OidcClientService, config=config)

    # SSE connection manager (always included - TaskService depends on it)
    sse_connection_manager = providers.Singleton(
        SSEConnectionManager,
        lifecycle_coordinator=lifecycle_coordinator,
        queue_max_frames=config.provided.sse_queue_max_frames,
    )

    # Pilot's start of any environment for a person (F183.1), one under way
    # per environment, which an ask meanwhile joins; each start's end told to
    # every person's connections.
    environment_person_start = providers.Singleton(
        PersonStart,
        container=__self__,
        environment_service=environment_service,
        outage=controller_outage,
        sse_connection_manager=sse_connection_manager,
    )
    # The fleet as the browser reads it, live (F176.3, F177.12); built at
    # startup so that it hears the fleet consumer's first list.
    fleet_view = providers.Singleton(
        FleetView,
        container=__self__,
        fleet_consumer=fleet_consumer,
        sse_connection_manager=sse_connection_manager,
    )
    register_for_background_startup(lambda c: c.fleet_view())
    # An environment's folders, read for the picker's folder screen (F176.6)
    environment_folders = providers.Factory(
        EnvironmentFolders, controller_client=controller_client
    )
    # The Environments popup's acts and Create's repositories (F177.6, F177.7,
    # F177.10, F177.11), passed to the controller at a person's press
    environment_acts = providers.Factory(
        EnvironmentActs, controller_client=controller_client
    )
    # The facts of Pilot's warnings on the popup's acts (F177.9, F177.13)
    environment_warnings = providers.Factory(
        EnvironmentWarnings, db=db_session, environment_store=environment_store
    )

    # A Session's hubs, the live frames on the browsers' connections (design 2
    # §11)
    session_stream_service = providers.Singleton(
        SessionStreamService,
        container=__self__,
        sse_connection_manager=sse_connection_manager,
    )

    # The turn-end read of the documents a work item's run registered (TD
    # §4.4); its job registers on the supervisor when built, before STARTUP.
    turn_end_read_service = providers.Singleton(
        TurnEndReadService,
        container=__self__,
        supervisor=supervisor,
        session_streams=session_stream_service,
    )
    register_for_background_startup(lambda c: c.turn_end_read_service())

    # The project chats' close at Finish and Reopen and on the timer (F130);
    # its timer registers on the supervisor when built, before STARTUP.
    chat_close_service = providers.Singleton(
        ChatCloseService,
        container=__self__,
        supervisor=supervisor,
        session_streams=session_stream_service,
        close_after_seconds=app_config.provided.chat_close_timeout_seconds,
    )
    register_for_background_startup(lambda c: c.chat_close_service())

    # A chat's live frames on the browsers' connections, across its runs
    # (F182.10)
    standalone_chat_streams = providers.Singleton(
        StandaloneChatStreams,
        session_stream_service=session_stream_service,
        sse_connection_manager=sse_connection_manager,
    )
    # A chat's title read from KubeCoder at its turns' ends (DB 681); its job
    # registers on the supervisor when built, before STARTUP.
    standalone_chat_titles = providers.Singleton(
        StandaloneChatTitles, container=__self__, supervisor=supervisor
    )
    register_for_background_startup(lambda c: c.standalone_chat_titles())
    # The send and the relay (design 2 §9); the relay's job registers on the
    # supervisor when built, before STARTUP.
    relay_service = providers.Singleton(
        RelayService,
        container=__self__,
        supervisor=supervisor,
        session_streams=session_stream_service,
        environment_service=environment_service,
        work_slots=work_slots,
        pilot_server=pilot_server,
        chat_closes=chat_close_service,
    )
    register_for_background_startup(lambda c: c.relay_service())
    # The relays' watchdog, on the fleet stream (design 2 §9.3); its timer
    # registers on the supervisor when built, before STARTUP.
    relay_watchdog = providers.Singleton(
        RelayWatchdog, supervisor=supervisor, fleet_consumer=fleet_consumer
    )
    register_for_background_startup(lambda c: c.relay_watchdog())
    # An environment stopped or gone under a Session between its turns, on the
    # fleet stream (design 7 decision 2); its job registers on the supervisor
    # when built, before STARTUP.
    environment_stops = providers.Singleton(
        EnvironmentStops,
        container=__self__,
        supervisor=supervisor,
        fleet_consumer=fleet_consumer,
    )
    register_for_background_startup(lambda c: c.environment_stops())

    # The session start (design 2 §13.2); its job registers on the supervisor
    # when built, before STARTUP.
    session_start_service = providers.Singleton(
        SessionStartService,
        container=__self__,
        supervisor=supervisor,
        session_streams=session_stream_service,
        environment_service=environment_service,
        environment_pool=environment_pool,
        relay_service=relay_service,
        controller_outage=controller_outage,
        work_slots=work_slots,
        usage_halts=usage_halts,
        pilot_server=pilot_server,
        controller_configured=providers.Callable(
            lambda url: url is not None, app_config.provided.controller_url
        ),
        environment_store=environment_store,
    )
    register_for_background_startup(lambda c: c.session_start_service())

    # The store's update (F144.3; design 5 D2): its job and its timer register
    # on the supervisor when built, before STARTUP.
    store_updater = providers.Singleton(
        StoreUpdater,
        container=__self__,
        supervisor=supervisor,
        environment_service=environment_service,
        session_start_service=session_start_service,
        environment_store=environment_store,
    )
    register_for_background_startup(lambda c: c.store_updater())
    # The store's refresh (F172), the upkeep sweep's rule for the store.
    environment_store_refresh = providers.Singleton(
        StoreRefresh,
        container=__self__,
        upkeep=environment_upkeep,
        environment_store=environment_store,
        store_updater=store_updater,
    )
    register_for_background_startup(lambda c: c.environment_store_refresh())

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

    # Frontend version service - SSE version notifications
    frontend_version_service = providers.Singleton(
        FrontendVersionService,
        settings=config,
        lifecycle_coordinator=lifecycle_coordinator,
        sse_connection_manager=sse_connection_manager,
    )
    register_for_background_startup(lambda c: c.frontend_version_service())

    # The engine (design 1 §0): one bus per process, its services per session
    engine_bus = providers.Singleton(EngineBus)
    view_service = providers.Factory(
        ViewService, db=db_session, engine_bus=engine_bus, closed_chats=closed_chats
    )
    plan_service = providers.Factory(
        PlanService,
        db=db_session,
        ticket_id_pattern=app_config.provided.ticket_id_pattern,
    )
    attachment_store = providers.Factory(AttachmentStore, db=db_session)
    # The store's tree, the syncing projects' folders (design 1 §5.5)
    tree_service = providers.Factory(
        TreeService,
        db=db_session,
        view_service=view_service,
        plan_service=plan_service,
        attachment_store=attachment_store,
        scope=TreeScope.SYNCING,
    )
    # The file reads' tree, every project's folder (F150.5)
    every_tree_service = providers.Factory(
        TreeService,
        db=db_session,
        view_service=view_service,
        plan_service=plan_service,
        attachment_store=attachment_store,
        scope=TreeScope.EVERY,
    )
    # What a link of Pilot's names, read on the record as it stands (F185,
    # F186), its links handed out on the stage's public address
    permalink_service = providers.Factory(
        PermalinkService, db=db_session, base_url=config.provided.baseurl
    )
    # The hold a spec puts on the reads of links (app/utils/read_hold.py)
    permalink_read_hold = providers.Singleton(ReadHold)
    tree_read_service = providers.Factory(
        TreeReadService,
        tree_service=every_tree_service,
        view_service=view_service,
        permalink_service=permalink_service,
    )
    attach_service = providers.Factory(
        AttachService,
        db=db_session,
        attachment_store=attachment_store,
        engine_bus=engine_bus,
        view_service=view_service,
    )
    document_service = providers.Factory(
        DocumentService,
        db=db_session,
        engine_bus=engine_bus,
        tree_service=tree_service,
        view_service=view_service,
    )
    # The session start places a run's continuation once its documents are
    # closed (decision 44), built at the call, as a background service; the
    # job service the job after an item of Pilot's own is closed (decision
    # 45), built at the call, which itself takes a record service.
    record_service = providers.Factory(
        RecordService,
        db=db_session,
        engine_bus=engine_bus,
        document_service=document_service,
        view_service=view_service,
        continuations=session_start_service.provider,
        jobs=providers.Callable(lambda container: container.job_service, __self__),
        references=references,
    )
    ingest_service = providers.Factory(
        IngestService,
        db=db_session,
        engine_bus=engine_bus,
        tree_service=tree_service,
        view_service=view_service,
        document_service=document_service,
        plan_service=plan_service,
        record_service=record_service,
    )

    # The write-back of a closed registered document to its file (F65.1);
    # its job registers on the supervisor, and it hears the engine's bus,
    # when built, before STARTUP.
    write_back_service = providers.Singleton(
        WriteBackService,
        container=__self__,
        supervisor=supervisor,
        session_streams=session_stream_service,
        engine_bus=engine_bus,
    )
    register_for_background_startup(lambda c: c.write_back_service())

    # The store's sync: the gate and the wire side of the engine (design 1 §5)
    sync_service = providers.Factory(
        SyncService,
        db=db_session,
        app_settings=app_config,
        ingest_service=ingest_service,
        tree_service=tree_service,
        plan_service=plan_service,
        environment_service=environment_service,
        environment_store=environment_store,
        store_updater=store_updater,
    )
    sync_stream_service = providers.Singleton(
        SyncStreamService,
        engine_bus=engine_bus,
        lifecycle_coordinator=lifecycle_coordinator,
    )

    # The Prices' load from the price file (F152.12)
    price_service = providers.Factory(PriceService, db=db_session)
    call_cache_service = providers.Factory(CallCacheService, db=db_session)

    # The dashboard's catalogue, the process's one (F154.4)
    catalogue_service = providers.Singleton(
        CatalogueService,
        zone=app_config.provided.dashboard_zone,
        sitting_gap_seconds=app_config.provided.dashboard_sitting_gap_seconds,
    )
    # The bounds every statement of the dashboard's engine runs under, the
    # process's one (F154.5)
    dashboard_bounds = providers.Singleton(
        Bounds,
        timeout_seconds=app_config.provided.dashboard_statement_timeout_seconds,
        at_once=app_config.provided.dashboard_statements_at_once,
        pool=providers.Callable(
            lambda config: config.db_pool_size + config.db_pool_max_overflow, config
        ),
    )
    # A view's state checked and written back as its address (F159)
    address_service = providers.Factory(
        AddressService,
        db=db_session,
        catalogue_service=catalogue_service,
        bounds=dashboard_bounds,
    )
    # A view's rows, answered from the record at the query (F154.1)
    rows_service = providers.Factory(
        RowsService,
        db=db_session,
        address_service=address_service,
        bounds=dashboard_bounds,
    )
    # A view's series and its events strip (F163.3, F164.6)
    series_service = providers.Factory(
        SeriesService,
        db=db_session,
        address_service=address_service,
        bounds=dashboard_bounds,
    )
    strip_service = providers.Factory(
        StripService,
        db=db_session,
        address_service=address_service,
        bounds=dashboard_bounds,
    )
    # A view's lanes, its items and a conversation's calls (F164.6, F165)
    lanes_service = providers.Factory(
        LanesService,
        db=db_session,
        address_service=address_service,
        bounds=dashboard_bounds,
    )
    items_service = providers.Factory(
        ItemsService,
        db=db_session,
        address_service=address_service,
        bounds=dashboard_bounds,
    )
    # A conversation's reading, asked of the collector and kept on the pod's
    # scratch volume, the process's one (F154.7)
    readings_service = providers.Singleton(
        ReadingsService,
        url=app_config.provided.collector_url,
        token=app_config.provided.collector_token,
        directory=app_config.provided.dashboard_readings_dir,
        max_bytes=app_config.provided.dashboard_readings_max_bytes,
    )
    # A conversation in the reader, its blocks under the size rule (F154.7)
    reader_service = providers.Factory(
        ReaderService,
        db=db_session,
        address_service=address_service,
        bounds=dashboard_bounds,
        readings_service=readings_service,
    )
    # A view's two counts, each answered as a task, and an attribute's values
    # (F154.6)
    counts_service = providers.Factory(
        CountsService,
        db=db_session,
        address_service=address_service,
        bounds=dashboard_bounds,
    )
    # What a view shows, in words, for a data tool (F150.17, F150.20)
    words_service = providers.Factory(
        WordsService,
        db=db_session,
        address_service=address_service,
        rows_service=rows_service,
        series_service=series_service,
        lanes_service=lanes_service,
        counts_service=counts_service,
    )
    # The digest of a thing, for a data tool (F150.19)
    digest_service = providers.Factory(
        DigestService,
        db=db_session,
        address_service=address_service,
        rows_service=rows_service,
        step_estimates=step_estimates,
        bounds=dashboard_bounds,
    )
    attribute_counts_task = providers.Factory(AttributeCountsTask, container=__self__)
    quick_filter_counts_task = providers.Factory(
        QuickFilterCountsTask, container=__self__
    )
    # Each count task cancelled when the stream it was asked on ends (F154.11)
    counts_starter = providers.Singleton(
        CountsStarter,
        task_service=task_service,
        sse_connection_manager=sse_connection_manager,
    )
    # What the dashboard stores, Pilot's own system views among it (F155)
    dashboard_store_service = providers.Factory(
        DashboardStoreService,
        db=db_session,
        catalogue_service=catalogue_service,
        address_service=address_service,
    )
    # The master data a view's state is written from, for a data tool (F150.21)
    master_data_service = providers.Factory(
        MasterDataService,
        db=db_session,
        catalogue_service=catalogue_service,
        address_service=address_service,
        counts_service=counts_service,
        dashboard_store_service=dashboard_store_service,
    )

    # A collector's publication of a transcript (F152.3)
    adoption_service = providers.Factory(
        AdoptionService,
        db=db_session,
        document_service=document_service,
        engine_bus=engine_bus,
    )
    publication_service = providers.Factory(
        PublicationService,
        db=db_session,
        app_settings=app_config,
        adoption_service=adoption_service,
        fleet_consumer=fleet_consumer,
        catalogue_service=catalogue_service,
    )

    # The labeller's vocabularies, as a collector declares them (F152.6)
    vocabulary_service = providers.Factory(
        VocabularyService, db=db_session, catalogue_service=catalogue_service
    )

    # The Repositories a collector reads from the mirror, and the Files'
    # classes (F152.11, F158.5)
    repository_service = providers.Factory(RepositoryService, db=db_session)

    # A walk's end, its event and the collector's readiness check (F152.14)
    walk_service = providers.Factory(
        WalkService,
        db=db_session,
        container=__self__,
        sse_connection_manager=sse_connection_manager,
    )
    register_for_background_startup(lambda c: register_collector_check(c))

    # The invented scenario, loaded through /api/testing/ (F122.6)
    scenario_service = providers.Factory(
        ScenarioService,
        db=db_session,
        publication_service=publication_service,
        vocabulary_service=vocabulary_service,
        fake_collector=fake_collector,
        record_service=record_service,
    )

    testing_sync_service = providers.Factory(
        TestingSyncService,
        db=db_session,
        engine_bus=engine_bus,
        record_service=record_service,
        tree_service=tree_service,
    )

    # A Session's records, their one writer and the one read (design 2 §10,
    # §11.4); what a record moves, and who reads them, are its use's
    session_record_service = providers.Factory(
        SessionRecordService,
        db=db_session,
        session_streams=session_stream_service,
        session_uses=session_uses,
    )

    # A tool call's Effects, placed by a record of its Turn (F41)
    effect_service = providers.Factory(
        EffectService, db=db_session, session_record_service=session_record_service
    )

    # A worker session's tools, under its bearer (TD §4.5, F85); the client is
    # built at the call, so the service is built without a controller
    pilot_work_service = providers.Factory(
        PilotWorkService,
        db=db_session,
        controller_client=controller_client.provider,
        document_service=document_service,
        ingest_service=ingest_service,
        attach_service=attach_service,
        effect_service=effect_service,
        engine_bus=engine_bus,
        session_uses=session_uses,
    )

    # The signed-in person on the record (F137), and what links in text (F93)
    people_service = providers.Factory(PeopleService, db=db_session)
    # The environment a call to the projects surface came from, by its name
    # (F150.1); the client is built at the call, so the service is built
    # without a controller
    caller_environment_service = providers.Factory(
        CallerEnvironmentService,
        db=db_session,
        controller_client=controller_client.provider,
        controller_configured=providers.Callable(
            lambda url: url is not None, app_config.provided.controller_url
        ),
    )
    # Where each repository of the fleet sits (F173), read from the controller
    # at each call; the client is built at the call, so the service is built
    # without a controller
    repository_index_service = providers.Factory(
        RepositoryIndexService,
        controller_client=controller_client.provider,
        controller_configured=providers.Callable(
            lambda url: url is not None, app_config.provided.controller_url
        ),
    )
    # A browser's subscription, written and deleted by its person (F146)
    push_subscription_service = providers.Factory(
        PushSubscriptionService, db=db_session
    )
    # A person's pages of Pilot, their beats, aways and expiry, and whether
    # the person is online (F147); its timer registers on the supervisor, when
    # built, before STARTUP.
    app_page_service = providers.Singleton(AppPageService, supervisor=supervisor)
    register_for_background_startup(lambda c: c.app_page_service())
    # A person's overrule of the week's usage halt (F135.2)
    quota_overrule_service = providers.Factory(
        QuotaOverruleService,
        db=db_session,
        people_service=people_service,
        usage_halts=usage_halts,
        usage_watcher=usage_watcher,
    )
    # The operator's update of the store, made and lifted by `update-store` (F144.1)
    store_update_service = providers.Factory(
        StoreUpdateService,
        db=db_session,
        environment_store=environment_store,
        session_uses=session_uses,
    )
    link_service = providers.Factory(LinkService, db=db_session)

    # The brain's waits, fixed at add and closed by its `done` (F27), and a
    # person's request of one (F27.3); the job service, built at the call,
    # withdraws a closed wait's run held before its brief.
    wait_service = providers.Factory(
        WaitService,
        db=db_session,
        document_service=document_service,
        view_service=view_service,
        ticket_id_pattern=app_config.provided.ticket_id_pattern,
        cache_expiration_ttl_seconds=app_config.provided.cache_expiration_ttl_seconds,
        jobs=providers.Callable(lambda container: container.job_service, __self__),
    )
    # The projects as the signed-in person reads them (F1, F2, F3), and their
    # transitions and membership (F4.1, F5, F6, F127, F128)
    # A project's timeline as a screen draws it, and the badge (F8, F1.4)
    timeline_service = providers.Factory(
        TimelineService,
        db=db_session,
        record_service=record_service,
        controller_outage=controller_outage,
        work_slots=work_slots,
        usage_halts=usage_halts,
        wait_service=wait_service,
        references=references,
        step_estimates=step_estimates,
        session_uses=session_uses,
        base_url=config.provided.baseurl,
    )
    # The notifications each member of a project should see, one per item
    # that waits on them (F94.1, F94.2), their links on the stage's public
    # address, and what may stand on a person's devices (F94.3)
    standing_notification_service = providers.Factory(
        StandingNotificationService,
        db=db_session,
        base_url=config.provided.baseurl,
        usage_halts=usage_halts,
    )
    # Their pushes to a member, online or not, on what they were alerted of
    # (F94.3, F94.4); its job registers on the supervisor, and it hears the
    # engine's bus, when built, before STARTUP.
    notification_reconcile_service = providers.Singleton(
        NotificationReconcileService,
        container=__self__,
        supervisor=supervisor,
        engine_bus=engine_bus,
        web_push_service=web_push_service,
    )
    register_for_background_startup(lambda c: c.notification_reconcile_service())
    # An attachment's bytes, streamed (F28.5, F36)
    attachment_service = providers.Factory(
        AttachmentService, db=db_session, attachment_store=attachment_store
    )
    # What a person does to a draft's asks in place (F47.4)
    draft_service = providers.Factory(
        DraftService,
        db=db_session,
        people_service=people_service,
        record_service=record_service,
    )
    # A project's live event on the browsers' connections (F80.2)
    project_event_service = providers.Singleton(
        ProjectEventService,
        container=__self__,
        engine_bus=engine_bus,
        sse_connection_manager=sse_connection_manager,
    )
    register_for_background_startup(lambda c: c.project_event_service())
    # The conditions that hold all work, on the gold bar (UC), told to every
    # browser as they turn
    condition_service = providers.Singleton(
        ConditionService,
        container=__self__,
        supervisor=supervisor,
        controller_outage=controller_outage,
        usage_halts=usage_halts,
        sse_connection_manager=sse_connection_manager,
    )
    register_for_background_startup(lambda c: c.condition_service())
    # The alarms, a push to a person for each condition that alarms, begun
    # since they were last alerted of the conditions (F142); its jobs and
    # timer register on the supervisor, and it hears the conditions, when
    # built, before STARTUP.
    alarm_service = providers.Singleton(
        AlarmService,
        container=__self__,
        supervisor=supervisor,
        condition_service=condition_service,
        web_push_service=web_push_service,
        base_url=config.provided.baseurl,
        outage_after_seconds=app_config.provided.outage_alarm_after_seconds,
    )
    register_for_background_startup(lambda c: c.alarm_service())
    # A person's alarms switch, on their profile (F142.1)
    notification_settings_service = providers.Factory(NotificationSettingsService)
    brief_service = providers.Factory(
        BriefService,
        db=db_session,
        plan_service=plan_service,
        base_url=config.provided.baseurl,
    )
    # Pilot's own background jobs, started in the store (design 3 §5.1)
    job_service = providers.Factory(
        JobService,
        db=db_session,
        engine_bus=engine_bus,
        record_service=record_service,
        session_start_service=session_start_service,
        brain_model=app_config.provided.brain_model,
        brain_reasoning_effort=app_config.provided.brain_reasoning_effort,
    )
    # A pass's end: the debrief's notice of the run it followed (DB 609) and
    # the clarification run its questions place, with its reply (DB decision
    # 63), at the turn ends the relay records
    clarification_service = providers.Factory(
        ClarificationService,
        db=db_session,
        session_start_service=session_start_service,
        record_service=record_service,
        view_service=view_service,
    )
    project_service = providers.Factory(
        ProjectService,
        db=db_session,
        engine_bus=engine_bus,
        people_service=people_service,
        record_service=record_service,
        view_service=view_service,
        timeline_service=timeline_service,
        session_start_service=session_start_service,
        chat_close_service=chat_close_service,
        document_service=document_service,
        attach_service=attach_service,
        job_service=job_service,
        halt_file_service=halt_file_service,
        session_uses=session_uses,
        step_estimates=step_estimates,
        base_url=config.provided.baseurl,
    )
    # Things found by words, for a data tool (F150.18)
    search_service = providers.Factory(
        SearchService,
        db=db_session,
        catalogue_service=catalogue_service,
        project_service=project_service,
        bounds=dashboard_bounds,
    )
    # What a person does to an item: its answers and marks (F14, F32.4)
    item_service = providers.Factory(
        ItemService,
        db=db_session,
        people_service=people_service,
        record_service=record_service,
        project_service=project_service,
        wait_service=wait_service,
        session_start_service=session_start_service,
    )
    # The waits' timer and the batcher (design 2 §8.2); each registers on the
    # supervisor when built, before STARTUP.
    wait_timer = providers.Singleton(
        WaitTimer, container=__self__, supervisor=supervisor
    )
    register_for_background_startup(lambda c: c.wait_timer())
    wait_batcher = providers.Singleton(
        WaitBatcher,
        container=__self__,
        supervisor=supervisor,
        quiet_window_seconds=app_config.provided.wait_quiet_window_seconds,
    )
    register_for_background_startup(lambda c: c.wait_batcher())
    # A tracker's posts of a card's change of state (F136)
    tracker_event_service = providers.Factory(
        TrackerEventService, wait_service=wait_service, app_settings=app_config
    )
    # The brain's tools, under its session's bearer (TD §4.5, F86)
    pilot_store_service = providers.Factory(
        PilotStoreService,
        db=db_session,
        record_service=record_service,
        document_service=document_service,
        view_service=view_service,
        project_service=project_service,
        session_start_service=session_start_service,
        effect_service=effect_service,
        ingest_service=ingest_service,
        attach_service=attach_service,
        brief_service=brief_service,
        environment_service=environment_service,
        wait_service=wait_service,
        controller_client=controller_client.provider,
        session_uses=session_uses,
    )

    # A project's chats as a person reads them, and their place in them (F40.3,
    # F43)
    chat_read_service = providers.Factory(ChatReadService, db=db_session)
    # A person's message to a project's brain: its chat, started in the store
    # with its brief when none is open (design 3 §5.3, §12)
    chat_service = providers.Factory(
        ChatService,
        db=db_session,
        relay_service=relay_service,
        session_start_service=session_start_service,
        brief_service=brief_service,
        session_record_service=session_record_service,
        view_service=view_service,
        permalink_service=permalink_service,
        brain_model=app_config.provided.brain_model,
        brain_reasoning_effort=app_config.provided.brain_reasoning_effort,
    )
    # A person's message in Chat: a chat's first Send, which makes it, and
    # each later one (DB decision 93)
    standalone_chat_service = providers.Factory(
        StandaloneChatService,
        db=db_session,
        container=__self__,
        relay_service=relay_service,
        session_start_service=session_start_service,
        session_record_service=session_record_service,
        environment_service=environment_service,
        controller_configured=providers.Callable(
            lambda url: url is not None, app_config.provided.controller_url
        ),
        brain_model=app_config.provided.brain_model,
        brain_reasoning_effort=app_config.provided.brain_reasoning_effort,
    )
    # Chat's chats as a person reads them, and each person's read mark in
    # them (F178.1, F182.9)
    standalone_chat_read_service = providers.Factory(
        StandaloneChatReadService, db=db_session, container=__self__
    )
    # A calling session's conversation with a project's brain (F150.10)
    conversation_service = providers.Factory(
        ConversationService,
        db=db_session,
        relay_service=relay_service,
        session_start_service=session_start_service,
        brief_service=brief_service,
        session_record_service=session_record_service,
        caller_environment_service=caller_environment_service,
        chat_close_service=chat_close_service,
        brain_model=app_config.provided.brain_model,
        brain_reasoning_effort=app_config.provided.brain_reasoning_effort,
    )
    # A caller's conversations as it reads them, its own alone (F150.11), and
    # a project's as its people read them (F150.12)
    conversation_read_service = providers.Factory(
        ConversationReadService, db=db_session
    )

    # The invented record: the dev stack's seed, loaded by `cli
    # load-test-data`, and the states a spec makes through /api/testing/
    test_data_service = providers.Factory(
        TestDataService,
        db=db_session,
        document_service=document_service,
        record_service=record_service,
        plan_service=plan_service,
        people_service=people_service,
        ingest_service=ingest_service,
        tree_service=tree_service,
        attach_service=attach_service,
        pilot_work_service=pilot_work_service,
        pilot_store_service=pilot_store_service,
        session_start_service=session_start_service,
        session_uses=session_uses,
        view_service=view_service,
        wait_service=wait_service,
        job_service=job_service,
        scenario_service=scenario_service,
    )


def start_background_services(container: Any) -> None:
    """Eagerly instantiate and start all registered background services."""
    for starter in _background_starters:
        starter(container)
