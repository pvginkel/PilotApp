"""Dependency injection container for services."""

from typing import Any

from dependency_injector import providers

from app.agents.repository_index_service import RepositoryIndexService
from app.dashboard.address import AddressService
from app.dashboard.assembly import CatalogueService
from app.dashboard.bounds import Bounds
from app.dashboard.counts import CountsService
from app.dashboard.digest import DigestService
from app.dashboard.items import ItemsService
from app.dashboard.lanes import LanesService
from app.dashboard.limits import Limits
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
from app.engine.documents import DocumentService
from app.engine.ingest import IngestService
from app.engine.plan import PlanService
from app.engine.record import RecordService
from app.engine.tree import TreeScope, TreeService
from app.engine.views import ViewService
from app.services.adoption_service import AdoptionService
from app.services.alarm_service import AlarmService
from app.services.app_page_service import AppPageService
from app.services.attachment_service import AttachmentService
from app.services.brief_service import BriefService
from app.services.call_caches import CallCacheService
from app.services.caller_environment_service import CallerEnvironmentService
from app.services.chat_read_service import ChatReadService
from app.services.chat_service import ChatService
from app.services.clarification_service import ClarificationService
from app.services.condition_service import ConditionService
from app.services.container_process import (
    ProcessLayer,
    _background_starters,
    register_for_background_startup,
)
from app.services.conversation_call_service import ConversationCallService
from app.services.conversation_read_service import ConversationReadService
from app.services.conversation_service import ConversationService
from app.services.core_badges import CoreBadges
from app.services.core_conditions import CoreConditions
from app.services.dashboard_store_service import DashboardStoreService
from app.services.draft_service import DraftService
from app.services.effect_service import EffectService
from app.services.item_service import ItemService
from app.services.job_service import JobService
from app.services.link_service import LinkService
from app.services.notification_reconcile_service import (
    NotificationReconcileService,
)
from app.services.people_service import PeopleService
from app.services.permalink_service import PermalinkService
from app.services.pilot_store_service import PilotStoreService
from app.services.pilot_work_service import PilotWorkService
from app.services.price_service import PriceService
from app.services.project_call_service import ProjectCallService
from app.services.project_event_service import ProjectEventService
from app.services.project_read_service import ProjectReadService
from app.services.project_service import ProjectService
from app.services.publication_service import PublicationService
from app.services.push_subscription_service import PushSubscriptionService
from app.services.quota_overrule_service import QuotaOverruleService
from app.services.repository_service import RepositoryService
from app.services.scenario_service import ScenarioService
from app.services.session_record_service import SessionRecordService
from app.services.standalone_chat_read_service import StandaloneChatReadService
from app.services.standalone_chat_service import StandaloneChatService
from app.services.standing_notification_service import (
    StandingNotificationService,
)
from app.services.store_update_service import StoreUpdateService
from app.services.sync_service import SyncService
from app.services.sync_stream_service import SyncStreamService
from app.services.test_data_service import TestDataService
from app.services.testing_sync_service import TestingSyncService
from app.services.timeline_service import TimelineService
from app.services.tracker_event_service import TrackerEventService
from app.services.tree_read_service import TreeReadService
from app.services.vocabulary_service import VocabularyService
from app.services.wait_batcher import WaitBatcher
from app.services.wait_service import WaitService
from app.services.wait_timer import WaitTimer
from app.services.walk_service import WalkService, register_collector_check
from app.services.week_usage_service import WeekUsageService
from app.services.work_item_service import WorkItemService
from app.services.work_now import WorkNowService
from app.services.write_back_service import WriteBackService
from app.utils.read_hold import ReadHold


class ServiceContainer(ProcessLayer):
    """Container for service dependency injection."""

    __self__ = ProcessLayer.__self__

    # The engine (design 1 §0): one bus per process, its services per session
    engine_bus = providers.Singleton(EngineBus)
    view_service = providers.Factory(
        ViewService,
        db=ProcessLayer.db_session,
        engine_bus=engine_bus,
        closed_chats=ProcessLayer.closed_chats,
    )
    plan_service = providers.Factory(
        PlanService,
        db=ProcessLayer.db_session,
        ticket_id_pattern=ProcessLayer.app_config.provided.ticket_id_pattern,
    )
    attachment_store = providers.Factory(AttachmentStore, db=ProcessLayer.db_session)
    # The store's tree, the syncing projects' folders (design 1 §5.5)
    tree_service = providers.Factory(
        TreeService,
        db=ProcessLayer.db_session,
        view_service=view_service,
        plan_service=plan_service,
        attachment_store=attachment_store,
        scope=TreeScope.SYNCING,
    )
    # The file reads' tree, every project's folder (F150.5)
    every_tree_service = providers.Factory(
        TreeService,
        db=ProcessLayer.db_session,
        view_service=view_service,
        plan_service=plan_service,
        attachment_store=attachment_store,
        scope=TreeScope.EVERY,
    )
    # What a link of Pilot's names, read on the record as it stands (F185,
    # F186), its links handed out on the stage's public address
    permalink_service = providers.Factory(
        PermalinkService,
        db=ProcessLayer.db_session,
        base_url=ProcessLayer.config.provided.baseurl,
    )
    # The hold a spec puts on the reads of links (app/utils/read_hold.py)
    permalink_read_hold = providers.Singleton(ReadHold)
    attach_service = providers.Factory(
        AttachService,
        db=ProcessLayer.db_session,
        attachment_store=attachment_store,
        engine_bus=engine_bus,
        view_service=view_service,
    )
    document_service = providers.Factory(
        DocumentService,
        db=ProcessLayer.db_session,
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
        db=ProcessLayer.db_session,
        engine_bus=engine_bus,
        document_service=document_service,
        view_service=view_service,
        continuations=ProcessLayer.session_start_service.provider,
        jobs=providers.Callable(lambda container: container.job_service, __self__),
        references=ProcessLayer.references,
    )
    ingest_service = providers.Factory(
        IngestService,
        db=ProcessLayer.db_session,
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
        supervisor=ProcessLayer.supervisor,
        session_streams=ProcessLayer.session_stream_service,
        engine_bus=engine_bus,
    )
    register_for_background_startup(lambda c: c.write_back_service())

    # The store's sync: the gate and the wire side of the engine (design 1 §5)
    sync_service = providers.Factory(
        SyncService,
        db=ProcessLayer.db_session,
        app_settings=ProcessLayer.app_config,
        ingest_service=ingest_service,
        tree_service=tree_service,
        plan_service=plan_service,
        environment_copies=ProcessLayer.environment_copies,
        environment_store=ProcessLayer.environment_store,
        store_updater=ProcessLayer.store_updater,
    )
    sync_stream_service = providers.Singleton(
        SyncStreamService,
        engine_bus=engine_bus,
        lifecycle_coordinator=ProcessLayer.lifecycle_coordinator,
    )

    # The Prices' load from the price file (F152.12)
    price_service = providers.Factory(PriceService, db=ProcessLayer.db_session)
    call_cache_service = providers.Factory(CallCacheService, db=ProcessLayer.db_session)

    # The dashboard's catalogue, the process's one (F154.4)
    catalogue_service = providers.Singleton(
        CatalogueService,
        zone=ProcessLayer.app_config.provided.dashboard_zone,
        sitting_gap_seconds=ProcessLayer.app_config.provided.dashboard_sitting_gap_seconds,
    )
    # The bounds every statement of the dashboard's engine runs under, the
    # process's one (F154.5)
    dashboard_bounds = providers.Singleton(
        Bounds,
        timeout_seconds=ProcessLayer.app_config.provided.dashboard_statement_timeout_seconds,
        at_once=ProcessLayer.app_config.provided.dashboard_statements_at_once,
        pool=providers.Callable(
            lambda config: config.db_pool_size + config.db_pool_max_overflow,
            ProcessLayer.config,
        ),
    )
    # How much an answer of the engine's carries at most, the process's one
    dashboard_limits = providers.Singleton(Limits)
    # A view's state checked and written back as its address (F159)
    address_service = providers.Factory(
        AddressService,
        db=ProcessLayer.db_session,
        catalogue_service=catalogue_service,
        bounds=dashboard_bounds,
    )
    # A view's rows, answered from the record at the query (F154.1)
    rows_service = providers.Factory(
        RowsService,
        db=ProcessLayer.db_session,
        address_service=address_service,
        bounds=dashboard_bounds,
    )
    # A view's series and its events strip (F163.3, F164.6)
    series_service = providers.Factory(
        SeriesService,
        db=ProcessLayer.db_session,
        address_service=address_service,
        bounds=dashboard_bounds,
        limits=dashboard_limits,
    )
    strip_service = providers.Factory(
        StripService,
        db=ProcessLayer.db_session,
        address_service=address_service,
        bounds=dashboard_bounds,
    )
    # A view's lanes, its items and a conversation's calls (F164.6, F165)
    lanes_service = providers.Factory(
        LanesService,
        db=ProcessLayer.db_session,
        address_service=address_service,
        bounds=dashboard_bounds,
    )
    items_service = providers.Factory(
        ItemsService,
        db=ProcessLayer.db_session,
        address_service=address_service,
        bounds=dashboard_bounds,
        limits=dashboard_limits,
    )
    # A conversation's reading, asked of the collector and kept on the pod's
    # scratch volume, the process's one (F154.7)
    readings_service = providers.Singleton(
        ReadingsService,
        url=ProcessLayer.app_config.provided.collector_url,
        token=ProcessLayer.app_config.provided.collector_token,
        directory=ProcessLayer.app_config.provided.dashboard_readings_dir,
        max_bytes=ProcessLayer.app_config.provided.dashboard_readings_max_bytes,
    )
    # A conversation in the reader, its blocks under the size rule (F154.7)
    reader_service = providers.Factory(
        ReaderService,
        db=ProcessLayer.db_session,
        address_service=address_service,
        bounds=dashboard_bounds,
        limits=dashboard_limits,
        readings_service=readings_service,
    )
    # A view's two counts, each answered as a task, and an attribute's values
    # (F154.6)
    counts_service = providers.Factory(
        CountsService,
        db=ProcessLayer.db_session,
        address_service=address_service,
        bounds=dashboard_bounds,
    )
    # What a view shows, in words, for a data tool (F150.17, F150.20)
    words_service = providers.Factory(
        WordsService,
        db=ProcessLayer.db_session,
        address_service=address_service,
        rows_service=rows_service,
        series_service=series_service,
        lanes_service=lanes_service,
        counts_service=counts_service,
    )
    # The digest of a thing, for a data tool (F150.19)
    digest_service = providers.Factory(
        DigestService,
        db=ProcessLayer.db_session,
        address_service=address_service,
        rows_service=rows_service,
        step_estimates=ProcessLayer.step_estimates,
        bounds=dashboard_bounds,
    )
    attribute_counts_task = providers.Factory(AttributeCountsTask, container=__self__)
    quick_filter_counts_task = providers.Factory(
        QuickFilterCountsTask, container=__self__
    )
    # Each count task cancelled when the stream it was asked on ends (F154.11)
    counts_starter = providers.Singleton(
        CountsStarter,
        task_service=ProcessLayer.task_service,
        sse_connection_manager=ProcessLayer.sse_connection_manager,
    )
    # What the dashboard stores, Pilot's own system views among it (F155)
    dashboard_store_service = providers.Factory(
        DashboardStoreService,
        db=ProcessLayer.db_session,
        catalogue_service=catalogue_service,
        address_service=address_service,
    )
    # The master data a view's state is written from, for a data tool (F150.21)
    master_data_service = providers.Factory(
        MasterDataService,
        db=ProcessLayer.db_session,
        catalogue_service=catalogue_service,
        address_service=address_service,
        counts_service=counts_service,
        dashboard_store_service=dashboard_store_service,
    )

    # A collector's publication of a transcript (F152.3)
    adoption_service = providers.Factory(
        AdoptionService,
        db=ProcessLayer.db_session,
        document_service=document_service,
        engine_bus=engine_bus,
    )
    publication_service = providers.Factory(
        PublicationService,
        db=ProcessLayer.db_session,
        app_settings=ProcessLayer.app_config,
        adoption_service=adoption_service,
        mention_environment=ProcessLayer.environment_copies.provided.mention,
        catalogue_service=catalogue_service,
    )

    # The labeller's vocabularies, as a collector declares them (F152.6)
    vocabulary_service = providers.Factory(
        VocabularyService,
        db=ProcessLayer.db_session,
        catalogue_service=catalogue_service,
    )

    # The Repositories a collector reads from the mirror, and the Files'
    # classes (F152.11, F158.5)
    repository_service = providers.Factory(
        RepositoryService, db=ProcessLayer.db_session
    )

    # A walk's end, its event and the collector's readiness check (F152.14)
    walk_service = providers.Factory(
        WalkService,
        db=ProcessLayer.db_session,
        container=__self__,
    )
    register_for_background_startup(lambda c: register_collector_check(c))

    # The invented scenario, loaded through /api/projects/testing/ (F122.6)
    scenario_service = providers.Factory(
        ScenarioService,
        db=ProcessLayer.db_session,
        publication_service=publication_service,
        vocabulary_service=vocabulary_service,
        fake_collector=ProcessLayer.fake_collector,
        record_service=record_service,
    )

    testing_sync_service = providers.Factory(
        TestingSyncService,
        db=ProcessLayer.db_session,
        engine_bus=engine_bus,
        record_service=record_service,
        tree_service=tree_service,
    )

    # A Session's records, their one writer and the one read (design 2 §10,
    # §11.4); what a record moves, and who reads them, are its use's
    session_record_service = providers.Factory(
        SessionRecordService,
        db=ProcessLayer.db_session,
        session_streams=ProcessLayer.session_stream_service,
        session_uses=ProcessLayer.session_uses,
    )

    # A tool call's Effects, placed by a record of its Turn (F41)
    effect_service = providers.Factory(
        EffectService,
        db=ProcessLayer.db_session,
        session_record_service=session_record_service,
    )

    # A worker session's tools, under its bearer (TD §4.5, F85)
    pilot_work_service = providers.Factory(
        PilotWorkService,
        db=ProcessLayer.db_session,
        agents=ProcessLayer.agents,
        document_service=document_service,
        ingest_service=ingest_service,
        attach_service=attach_service,
        effect_service=effect_service,
        engine_bus=engine_bus,
        session_uses=ProcessLayer.session_uses,
    )

    # Who calls, as a User on the record, and what links in text (F93)
    people_service = providers.Factory(
        PeopleService,
        db=ProcessLayer.db_session,
        core_service=ProcessLayer.core_service,
    )
    # The environment a call to the projects surface came from, by its name
    # (F150.1); the client is built at the call, so the service is built
    # without a controller
    caller_environment_service = providers.Factory(
        CallerEnvironmentService,
        db=ProcessLayer.db_session,
        controller_environments=ProcessLayer.controller_environments.provider,
        controller_configured=providers.Callable(
            lambda url: url is not None, ProcessLayer.app_config.provided.controller_url
        ),
        environment_copies=ProcessLayer.environment_copies,
        first_reported=ProcessLayer.environment_service.provided.first_reported,
    )
    # Where each repository of the fleet sits (F173), read from the controller
    # at each call; the client is built at the call, so the service is built
    # without a controller
    repository_index_service = providers.Factory(
        RepositoryIndexService,
        controller_environments=ProcessLayer.controller_environments.provider,
        controller_configured=providers.Callable(
            lambda url: url is not None, ProcessLayer.app_config.provided.controller_url
        ),
    )
    # A browser's subscription, written and deleted by its person (F146)
    push_subscription_service = providers.Factory(
        PushSubscriptionService, db=ProcessLayer.db_session
    )
    # A person's pages of Pilot, their beats, aways and expiry, and whether
    # the person is online (F147); its timer registers on the supervisor, when
    # built, before STARTUP.
    app_page_service = providers.Singleton(
        AppPageService, supervisor=ProcessLayer.supervisor
    )
    register_for_background_startup(lambda c: c.app_page_service())
    # A person's overrule of the week's usage halt (F135.2)
    quota_overrule_service = providers.Factory(
        QuotaOverruleService,
        db=ProcessLayer.db_session,
        people_service=people_service,
        usage_halts=ProcessLayer.usage_halts,
        usage_watcher=ProcessLayer.usage_watcher,
    )
    # The operator's update of the store, made and lifted by `update-store` (F144.1)
    store_update_service = providers.Factory(
        StoreUpdateService,
        db=ProcessLayer.db_session,
        environment_store=ProcessLayer.environment_store,
        session_uses=ProcessLayer.session_uses,
    )
    link_service = providers.Factory(LinkService, db=ProcessLayer.db_session)

    # The brain's waits, fixed at add and closed by its `done` (F27), and a
    # person's request of one (F27.3); the job service, built at the call,
    # withdraws a closed wait's run held before its brief.
    wait_service = providers.Factory(
        WaitService,
        db=ProcessLayer.db_session,
        document_service=document_service,
        view_service=view_service,
        ticket_id_pattern=ProcessLayer.app_config.provided.ticket_id_pattern,
        cache_expiration_ttl_seconds=ProcessLayer.app_config.provided.cache_expiration_ttl_seconds,
        jobs=providers.Callable(lambda container: container.job_service, __self__),
    )
    # The projects as the signed-in person reads them (F1, F2, F3), and their
    # transitions and membership (F4.1, F5, F6, F127, F128)
    # A project's timeline as a screen draws it, and the badge (F8, F1.4)
    timeline_service = providers.Factory(
        TimelineService,
        db=ProcessLayer.db_session,
        record_service=record_service,
        controller_outage=ProcessLayer.controller_outage,
        work_slots=ProcessLayer.work_slots,
        usage_halts=ProcessLayer.usage_halts,
        wait_service=wait_service,
        references=ProcessLayer.references,
        step_estimates=ProcessLayer.step_estimates,
        session_uses=ProcessLayer.session_uses,
        base_url=ProcessLayer.config.provided.baseurl,
    )
    tree_read_service = providers.Factory(
        TreeReadService,
        tree_service=every_tree_service,
        view_service=view_service,
        permalink_service=permalink_service,
        timeline_service=timeline_service,
    )
    # The notifications each member of a project should see, one per item
    # that waits on them (F94.1, F94.2), their links on the stage's public
    # address, and what may stand on a person's devices (F94.3)
    standing_notification_service = providers.Factory(
        StandingNotificationService,
        db=ProcessLayer.db_session,
        base_url=ProcessLayer.config.provided.baseurl,
        usage_halts=ProcessLayer.usage_halts,
    )
    # Their pushes to a member, online or not, on what they were alerted of
    # (F94.3, F94.4); its job registers on the supervisor, and it hears the
    # engine's bus, when built, before STARTUP.
    notification_reconcile_service = providers.Singleton(
        NotificationReconcileService,
        container=__self__,
        supervisor=ProcessLayer.supervisor,
        engine_bus=engine_bus,
        web_push_service=ProcessLayer.web_push_service,
    )
    register_for_background_startup(lambda c: c.notification_reconcile_service())
    # An attachment's bytes, streamed (F28.5, F36)
    attachment_service = providers.Factory(
        AttachmentService, db=ProcessLayer.db_session, attachment_store=attachment_store
    )
    # What a person does to a draft's asks in place (F47.4)
    draft_service = providers.Factory(
        DraftService,
        db=ProcessLayer.db_session,
        people_service=people_service,
        record_service=record_service,
    )
    # A project's live event on the browsers' connections (F80.2)
    project_event_service = providers.Singleton(
        ProjectEventService,
        container=__self__,
        engine_bus=engine_bus,
    )
    register_for_background_startup(lambda c: c.project_event_service())
    # The conditions that hold all work, on the gold bar (UC), told to every
    # browser as they turn
    condition_service = providers.Singleton(
        ConditionService,
        container=__self__,
        supervisor=ProcessLayer.supervisor,
        controller_outage=ProcessLayer.controller_outage,
        usage_halts=ProcessLayer.usage_halts,
    )
    register_for_background_startup(lambda c: c.condition_service())
    # The conditions as Core has them, for the gold bar of every page; it hears them
    # and STARTUP once it is built
    core_conditions = providers.Singleton(
        CoreConditions,
        core_service=ProcessLayer.core_service,
        condition_service=condition_service,
        lifecycle_coordinator=ProcessLayer.lifecycle_coordinator,
    )
    register_for_background_startup(lambda c: c.core_conditions())
    # The week's usage, on the usage ring (F196), told to every browser as the
    # usage watcher finds it moved
    week_usage_service = providers.Singleton(
        WeekUsageService,
        container=__self__,
        usage_halts=ProcessLayer.usage_halts,
    )
    register_for_background_startup(lambda c: c.week_usage_service())
    # The alarms, a push to a person for each condition that alarms, begun
    # since they were last alerted of the conditions (F142); its jobs and
    # timer register on the supervisor, and it hears the conditions, when
    # built, before STARTUP.
    alarm_service = providers.Singleton(
        AlarmService,
        container=__self__,
        supervisor=ProcessLayer.supervisor,
        condition_service=condition_service,
        web_push_service=ProcessLayer.web_push_service,
        base_url=ProcessLayer.config.provided.baseurl,
        outage_after_seconds=ProcessLayer.app_config.provided.outage_alarm_after_seconds,
    )
    register_for_background_startup(lambda c: c.alarm_service())
    brief_service = providers.Factory(
        BriefService,
        db=ProcessLayer.db_session,
        plan_service=plan_service,
        base_url=ProcessLayer.config.provided.baseurl,
    )
    # Pilot's own background jobs, started in the store (design 3 §5.1)
    job_service = providers.Factory(
        JobService,
        db=ProcessLayer.db_session,
        engine_bus=engine_bus,
        record_service=record_service,
        session_start_service=ProcessLayer.session_start_service,
        brain_model=ProcessLayer.app_config.provided.brain_model,
        brain_reasoning_effort=ProcessLayer.app_config.provided.brain_reasoning_effort,
    )
    # A pass's end: the debrief's notice of the run it followed (DB 609) and
    # the clarification run its questions place, with its reply (DB decision
    # 63), at the turn ends the relay records
    clarification_service = providers.Factory(
        ClarificationService,
        db=ProcessLayer.db_session,
        session_start_service=ProcessLayer.session_start_service,
        record_service=record_service,
        view_service=view_service,
    )
    project_service = providers.Factory(
        ProjectService,
        db=ProcessLayer.db_session,
        engine_bus=engine_bus,
        people_service=people_service,
        record_service=record_service,
        view_service=view_service,
        timeline_service=timeline_service,
        session_start_service=ProcessLayer.session_start_service,
        chat_close_service=ProcessLayer.chat_close_service,
        document_service=document_service,
        attach_service=attach_service,
        job_service=job_service,
        halt_file_service=ProcessLayer.halt_file_service,
        session_uses=ProcessLayer.session_uses,
        step_estimates=ProcessLayer.step_estimates,
        base_url=ProcessLayer.config.provided.baseurl,
    )
    # One work item as it stands now, and one project with its open work, for a
    # service (app/api/external/)
    work_now_service = providers.Factory(
        WorkNowService,
        db=ProcessLayer.db_session,
        timeline_service=timeline_service,
        base_url=ProcessLayer.config.provided.baseurl,
    )
    work_item_service = providers.Factory(
        WorkItemService,
        db=ProcessLayer.db_session,
        project_service=project_service,
        permalink_service=permalink_service,
        work_now_service=work_now_service,
        base_url=ProcessLayer.config.provided.baseurl,
    )
    project_read_service = providers.Factory(
        ProjectReadService,
        db=ProcessLayer.db_session,
        project_service=project_service,
        work_now_service=work_now_service,
    )
    # Things found by words, for a data tool (F150.18)
    search_service = providers.Factory(
        SearchService,
        db=ProcessLayer.db_session,
        catalogue_service=catalogue_service,
        project_service=project_service,
        bounds=dashboard_bounds,
    )
    # What a person does to an item: its answers and marks (F14, F32.4)
    item_service = providers.Factory(
        ItemService,
        db=ProcessLayer.db_session,
        people_service=people_service,
        record_service=record_service,
        project_service=project_service,
        wait_service=wait_service,
        session_start_service=ProcessLayer.session_start_service,
    )
    # The waits' timer and the batcher (design 2 §8.2); each registers on the
    # supervisor when built, before STARTUP.
    wait_timer = providers.Singleton(
        WaitTimer, container=__self__, supervisor=ProcessLayer.supervisor
    )
    register_for_background_startup(lambda c: c.wait_timer())
    wait_batcher = providers.Singleton(
        WaitBatcher,
        container=__self__,
        supervisor=ProcessLayer.supervisor,
        quiet_window_seconds=ProcessLayer.app_config.provided.wait_quiet_window_seconds,
    )
    register_for_background_startup(lambda c: c.wait_batcher())
    # A tracker's posts of a card's change of state (F136)
    tracker_event_service = providers.Factory(
        TrackerEventService,
        wait_service=wait_service,
        app_settings=ProcessLayer.app_config,
    )
    # The brain's tools, under its session's bearer (TD §4.5, F86)
    pilot_store_service = providers.Factory(
        PilotStoreService,
        db=ProcessLayer.db_session,
        record_service=record_service,
        document_service=document_service,
        view_service=view_service,
        project_service=project_service,
        session_start_service=ProcessLayer.session_start_service,
        effect_service=effect_service,
        ingest_service=ingest_service,
        attach_service=attach_service,
        brief_service=brief_service,
        environment_copies=ProcessLayer.environment_copies,
        wait_service=wait_service,
        agents=ProcessLayer.agents,
        session_uses=ProcessLayer.session_uses,
    )

    # A project's chats as a person reads them, and their place in them (F40.3,
    # F43)
    chat_read_service = providers.Factory(
        ChatReadService,
        db=ProcessLayer.db_session,
        brain_model=ProcessLayer.app_config.provided.brain_model,
        brain_reasoning_effort=ProcessLayer.app_config.provided.brain_reasoning_effort,
    )
    # A person's message to a project's brain: its chat, started in the store
    # with its brief when none is open (design 3 §5.3, §12)
    chat_service = providers.Factory(
        ChatService,
        db=ProcessLayer.db_session,
        relay_service=ProcessLayer.relay_service,
        session_start_service=ProcessLayer.session_start_service,
        brief_service=brief_service,
        session_record_service=session_record_service,
        view_service=view_service,
        permalink_service=permalink_service,
        brain_model=ProcessLayer.app_config.provided.brain_model,
        brain_reasoning_effort=ProcessLayer.app_config.provided.brain_reasoning_effort,
    )
    # A project that a call starts (F150.9)
    project_call_service = providers.Factory(
        ProjectCallService,
        project_service=project_service,
        chat_service=chat_service,
        caller_environment_service=caller_environment_service,
    )
    # A person's message in Chat: a chat's first Send, which makes it, and
    # each later one (DB decision 93)
    standalone_chat_service = providers.Factory(
        StandaloneChatService,
        db=ProcessLayer.db_session,
        container=__self__,
        relay_service=ProcessLayer.relay_service,
        session_start_service=ProcessLayer.session_start_service,
        session_record_service=session_record_service,
        environment_copies=ProcessLayer.environment_copies,
        controller_configured=providers.Callable(
            lambda url: url is not None, ProcessLayer.app_config.provided.controller_url
        ),
        brain_model=ProcessLayer.app_config.provided.brain_model,
        brain_reasoning_effort=ProcessLayer.app_config.provided.brain_reasoning_effort,
    )
    # Chat's chats as a person reads them, and each person's read mark in
    # them (F178.1, F182.9)
    standalone_chat_read_service = providers.Factory(
        StandaloneChatReadService, db=ProcessLayer.db_session, container=__self__
    )
    # Chat's dot as Core has it, for the navigation of every page; it hears STARTUP
    # once it is built, and each move of a chat's calls it
    core_badges = providers.Singleton(
        CoreBadges,
        container=__self__,
        core_service=ProcessLayer.core_service,
        lifecycle_coordinator=ProcessLayer.lifecycle_coordinator,
    )
    register_for_background_startup(lambda c: c.core_badges())
    # A calling session's conversation with a project's brain (F150.10)
    conversation_service = providers.Factory(
        ConversationService,
        db=ProcessLayer.db_session,
        relay_service=ProcessLayer.relay_service,
        session_start_service=ProcessLayer.session_start_service,
        brief_service=brief_service,
        session_record_service=session_record_service,
        caller_environment_service=caller_environment_service,
        chat_close_service=ProcessLayer.chat_close_service,
        brain_model=ProcessLayer.app_config.provided.brain_model,
        brain_reasoning_effort=ProcessLayer.app_config.provided.brain_reasoning_effort,
    )
    # A caller's conversations as it reads them, its own alone (F150.11), and
    # a project's as its people read them (F150.12)
    conversation_read_service = providers.Factory(
        ConversationReadService,
        db=ProcessLayer.db_session,
        base_url=ProcessLayer.config.provided.baseurl,
    )
    # What a caller asks about its conversations, at whichever of the API's
    # addresses
    conversation_call_service = providers.Factory(
        ConversationCallService,
        project_service=project_service,
        conversation_service=conversation_service,
        conversation_read_service=conversation_read_service,
    )

    # The invented record: the dev stack's seed, loaded by `cli
    # load-test-data`, and the states a spec makes through /api/projects/testing/
    test_data_service = providers.Factory(
        TestDataService,
        db=ProcessLayer.db_session,
        document_service=document_service,
        record_service=record_service,
        plan_service=plan_service,
        ingest_service=ingest_service,
        tree_service=tree_service,
        attach_service=attach_service,
        pilot_work_service=pilot_work_service,
        pilot_store_service=pilot_store_service,
        session_start_service=ProcessLayer.session_start_service,
        session_uses=ProcessLayer.session_uses,
        view_service=view_service,
        wait_service=wait_service,
        job_service=job_service,
        scenario_service=scenario_service,
        agents=ProcessLayer.agents,
        environment_copies=ProcessLayer.environment_copies,
    )


def start_background_services(container: Any) -> None:
    """Eagerly instantiate and start all registered background services."""
    for starter in _background_starters:
        starter(container)
