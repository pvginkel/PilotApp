"""The jobs registered on the container's supervisor (design 2 §9, §13): the relay's, the halts', the nudge's, the usage's, the chat close's and the store updater's."""

import uuid
from datetime import UTC, datetime, timedelta

from flask import Flask
from sqlalchemy import func, select

from app.agents.fleet_consumer import FleetConsumer
from app.app_config import AppSettings, HaltSetting
from app.database import scoped_session
from app.models import (
    Chat,
    Environment,
    Hold,
    Item,
    Project,
    QuotaWeek,
    StoreUpdate,
    Turn,
    User,
)
from app.models import Session as AgentSession
from app.models.reference import (
    ChatKind,
    CloseCause,
    EnvironmentUse,
    HoldKind,
    ProjectState,
    SessionState,
    TurnCause,
    UserKind,
)
from app.services.chat_close_service import ChatCloseService
from app.services.container import ServiceContainer
from app.services.controller_session_shapes import HeadlessCreateRequest
from app.services.halt_file_service import HALT_FILE, HaltFileService
from app.services.quota_week_service import QuotaWeekService
from app.services.relay_service import RelayService
from app.services.relay_watchdog import WATCHDOG_TIMER, RelayWatchdog
from app.services.session_start_resume import NUDGE
from app.services.session_start_service import SessionStartService
from app.services.store_updater import StoreUpdater
from app.services.supervisor import TIMER_RUNS_TOTAL
from app.services.turn_end_read_service import TurnEndReadService
from app.services.usage_halts import TIMER as USAGE_TIMER
from app.services.usage_halts import UsageWatcher
from tests.services.container.support import _state
from tests.support.environments import store_environment
from tests.support.fake_controller import ServedFakeController, client_of, raw_turn
from tests.support.fake_sidecar import STORE_ENVIRONMENT_ID, FakeSidecar
from tests.support.supervisor import listening, metric_value, wait_until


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
        name = client.sessions.create_headless_session(
            "env-a", HeadlessCreateRequest()
        ).name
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
        name = client.sessions.create_headless_session(
            "env-a", HeadlessCreateRequest()
        ).name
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
        name = client.sessions.create_headless_session(
            "env-a", HeadlessCreateRequest()
        ).name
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
        name = client.sessions.create_headless_session(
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
            fake_controller.finish(
                "env-a", name, result="halted: before the third badge"
            )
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


def _watchdog_ticks() -> float:
    return metric_value(TIMER_RUNS_TOTAL, timer=WATCHDOG_TIMER, outcome="ok")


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
