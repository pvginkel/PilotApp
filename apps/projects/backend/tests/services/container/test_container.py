"""The jobs registered on the container's supervisor (design 2 §9, §13): the waits', the app pages', the session start's, the notifications' and the alarm's."""

import json
import uuid
from datetime import UTC, datetime, timedelta
from unittest.mock import patch

from flask import Flask
from sqlalchemy import select

from app.app_config import AppSettings
from app.database import scoped_session
from app.engine.bus import ProjectChanged
from app.models import (
    AppPage,
    Item,
    Project,
    ProjectMember,
    User,
    Wait,
    WaitFiring,
    Work,
)
from app.models import Session as AgentSession
from app.models.reference import (
    FiringCause,
    ProjectState,
    SessionState,
    UserKind,
    WorkTrigger,
)
from app.services.alarm_service import ALARM_DUE_TIMER, AlarmService
from app.services.app_page_service import EXPIRY_SECONDS, AppPageService
from app.services.container import ServiceContainer
from app.services.notification_reconcile_service import NotificationReconcileService
from app.services.pilot_server import token_hash
from app.services.push_subscription_service import PushSubscriptionService
from app.services.session_start_service import SessionStartService
from app.services.supervisor import TIMER_RUNS_TOTAL
from app.services.wait_batcher import WaitBatcher
from app.services.wait_service import ReportedTransition
from app.services.wait_timer import WaitTimer
from app.services.web_push import VapidKey
from tests.services.container.support import _state
from tests.support.environments import environment_rows, store_environment
from tests.support.fake_controller import ServedFakeController, client_of
from tests.support.fake_push_service import ServedFakePushService
from tests.support.fake_sidecar import STORE_ENVIRONMENT_ID
from tests.support.supervisor import metric_value, wait_until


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
        container.lease_starts()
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
        container.lease_starts()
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
                db.add_all(environment_rows("env-a", "A"))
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
