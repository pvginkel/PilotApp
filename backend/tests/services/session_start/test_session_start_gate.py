"""The gate every start passes and the held start (§13.4, §8.2; F141.5; DB 229,
230; V16, V24): the usage halts at the gate, its first condition, a work
item's alone (F135, F135.1, F135.4; DB 266; V02, V12), and the slot, its
fourth, for a work item's start alone (§13.5; F143.4; DB 243; V04)."""

from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from flask import Flask
from sqlalchemy.orm import Session as DbSession

from app.engine.bus import EngineEvent, WorkMoved
from app.models import Environment, Item, Project, User
from app.models.reference import SessionState
from app.schemas.timeline_work import HeldReason
from app.services.container import ServiceContainer
from app.services.controller_outage import ControllerOutage
from app.services.session_start_held import RELEASE_KEY, START_JOB
from app.services.session_start_service import SessionStartService
from app.services.start_gate import Held
from app.services.timeline_status import work_status
from app.utils import after_commit as after_commit_module
from app.utils.after_commit import clear_after_commit_callbacks
from tests.services.session_start.support import (
    BRIEF,
    CWD,
    REPO,
    START_LOGGER,
    SUPERVISOR_LOGGER,
    _assert_failed,
    _chat,
    _committed,
    _committed_project,
    _committed_work,
    _held,
    _job,
    _moves,
    _project_named,
    _read,
    _Recording,
    _release,
    _run,
    _server,
    _services,
    _start,
    _start_work,
    _turns,
    _usage,
)
from tests.services.session_start.support_runs import (
    _brain,
    _held_for,
    _occupying,
    _running,
    _stopped_item,
    _turn_ends,
)
from tests.support.estimates import ESTIMATES
from tests.support.supervisor import LogWaiter, Supervise, listening

pytestmark = pytest.mark.usefixtures("store")


class TestStartThroughTheGate:
    def test_with_the_controller_unreachable_the_start_is_held_and_runs_nothing(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        controller_outage: ControllerOutage,
    ) -> None:
        controller_outage.call_unanswered()

        run = _start(starts, session, project)
        _run(starts, run)

        run = _read(session, run.id)
        assert run.state_code == SessionState.HELD
        assert (
            run.current_line,
            run.error,
            run.controller_session,
            run.environment_id,
        ) == (None, None, None, None)
        (brief,) = _turns(session, run.id)
        assert (brief.message, brief.ended_at, brief.error) == (BRIEF, None, None)
        assert _server(session, run.id) == []
        assert fake.calls == []

    def test_in_a_paused_project_the_start_is_held(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        project.paused = True
        session.flush()

        run = _start(starts, session, project)

        assert run.state_code == SessionState.HELD
        assert _server(session, run.id) == []

    @pytest.mark.parametrize(
        ("paused", "reason"),
        [(True, HeldReason.PAUSED), (False, HeldReason.CONTROLLER_UNREACHABLE)],
    )
    def test_a_held_work_item_is_placed_its_line_saying_why_with_no_environment(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        controller_outage: ControllerOutage,
        paused: bool,
        reason: HeldReason,
    ) -> None:
        project.paused = paused
        session.flush()
        if not paused:
            controller_outage.call_unanswered()

        work = _start_work(starts, session, project)

        assert session.get_one(Item, work.id).done_at is None
        status = work_status(
            session,
            [work.id],
            unreachable=controller_outage.holds,
            halts=starts._halts,
            slots=starts._slots,
            estimates=ESTIMATES,
            uses=starts._uses(),
        )[work.id]
        assert (status.state, status.held_reason) == (SessionState.HELD, reason)
        assert status.current_line is None
        # Held before its start provides one, it has none (DB 107).
        assert status.environment is None


class TestHeld:
    @pytest.mark.parametrize(
        ("paused", "reason"),
        [(True, HeldReason.PAUSED), (False, HeldReason.CONTROLLER_UNREACHABLE)],
    )
    def test_a_held_session_is_held_for_the_gates_reason(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        controller_outage: ControllerOutage,
        paused: bool,
        reason: HeldReason,
    ) -> None:
        project.paused = paused
        session.flush()
        if not paused:
            controller_outage.call_unanswered()

        run = _start(starts, session, project)

        assert starts.held(session, run) == Held(reason)

    def test_a_slot_held_session_is_held_for_the_slot_with_its_count(
        self,
        container: ServiceContainer,
        supervise: Supervise,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        starts = _services(container, supervise, project_max=1)[0]
        _start(starts, session, project)

        run = _start(starts, session, project)

        assert starts.held(session, run) == Held(HeldReason.SLOT, 1)

    def test_a_starting_session_and_one_the_gate_holds_no_longer_are_held_for_nothing(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        starting = _start(starts, session, project)
        project.paused = True
        session.flush()
        held = _start(starts, session, project)
        project.paused = False
        session.flush()

        assert starts.held(session, starting) is None
        assert starts.held(session, held) is None


class TestUsageHalt:
    """The usage halts at the gate, its first condition, a work item's alone
    (F135, F135.1, F135.4, F141.5; DB 266; V02, V12)."""

    @pytest.mark.parametrize(
        ("week", "five_hour", "reason"),
        [
            (0.9, 0.1, HeldReason.WEEK_HALT),
            (0.5, 0.75, HeldReason.FIVE_HOUR_HALT),
            (0.95, 0.8, HeldReason.WEEK_HALT),
        ],
    )
    def test_a_work_items_start_is_held_its_line_saying_which_halt(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        week: float,
        five_hour: float,
        reason: HeldReason,
    ) -> None:
        _usage(session, week=week, five_hour=five_hour)

        work = _held(starts, session, project)

        run = _read(session, work.id)
        assert starts.held(session, run) == Held(reason)
        status = work_status(
            session,
            [work.id],
            unreachable=False,
            halts=starts._halts,
            slots=starts._slots,
            estimates=ESTIMATES,
            uses=starts._uses(),
        )[work.id]
        assert status.held_reason == reason
        assert fake.calls == []

    def test_the_halt_comes_before_the_pause_and_the_outage(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        controller_outage: ControllerOutage,
    ) -> None:
        project.paused = True
        session.flush()
        controller_outage.call_unanswered()
        _usage(session, week=0.95, five_hour=0.1)

        run = _read(session, _held(starts, session, project).id)

        assert starts.held(session, run) == Held(HeldReason.WEEK_HALT)

    def test_a_work_items_resume_is_held(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
    ) -> None:
        stopped = _stopped_item(starts, fake, session, project, person)
        _usage(session, week=0.5, five_hour=0.8)

        run = starts.resume(session, stopped.id)

        assert run.state_code == SessionState.HELD
        assert starts.held(session, run) == Held(HeldReason.FIVE_HOUR_HALT)

    def test_a_chats_start_goes_on(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        _usage(session, week=1.2, five_hour=1.2)

        assert _brain(starts, session, project).state_code == SessionState.STARTING

    def test_a_held_jobs_and_chats_go_on_and_a_work_items_stays_held(
        self,
        container: ServiceContainer,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        environment: Environment,
        controller_outage: ControllerOutage,
    ) -> None:
        controller_outage.call_unanswered()
        work = _held(starts, session, project)
        job = _job(container, session, project, environment, SessionState.HELD)
        chat = _chat(session, project, environment, SessionState.HELD)
        controller_outage.probe_answered()
        _usage(session, week=0.95, five_hour=0.8)

        _release(starts)

        assert _read(session, work.id).state_code == SessionState.HELD
        assert _read(session, job.id).state_code == SessionState.STARTING
        assert _read(session, chat.id).state_code == SessionState.STARTING

    def test_a_halt_lifted_by_a_reading_lets_the_held_start_go_on(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        _usage(session, week=0.95, five_hour=0.1)
        work = _held(starts, session, project)
        _usage(session, week=0.04, five_hour=0.1)

        _release(starts)

        assert _read(session, work.id).state_code == SessionState.STARTING


class TestSlot:
    """The slot, the gate's fourth condition, for a work item's start alone
    (§13.4, §13.5; F143.4; DB 243; V04)."""

    def test_a_start_waits_for_a_slot_while_the_work_items_of_every_project_fill_it(
        self,
        slotted: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
    ) -> None:
        _occupying(session, _project_named(session, person, "site"), 1)
        _occupying(
            session, _project_named(session, person, "shop"), 1, SessionState.STARTING
        )

        work = _start_work(slotted, session, project)

        run = _read(session, work.id)
        assert (run.state_code, run.environment_id) == (SessionState.HELD, None)
        assert _server(session, run.id) == []
        assert fake.calls == []
        assert _held_for(slotted, session, work.id) == (HeldReason.SLOT, 2)

    def test_a_start_waits_for_a_slot_while_its_projects_work_items_fill_it(
        self,
        slotted: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
    ) -> None:
        _occupying(session, project, 1)

        held = _start_work(slotted, session, project)

        assert _read(session, held.id).state_code == SessionState.HELD
        assert _held_for(slotted, session, held.id) == (HeldReason.SLOT, 1)
        elsewhere = _start_work(
            slotted, session, _project_named(session, person, "site")
        )
        assert _read(session, elsewhere.id).state_code == SessionState.STARTING

    def test_a_chat_a_job_and_a_work_item_that_has_ended_take_no_slot(
        self,
        container: ServiceContainer,
        fake: _Recording,
        supervise: Supervise,
        session: DbSession,
        project: Project,
        environment: Environment,
    ) -> None:
        starts = _services(container, supervise, work_max=1, project_max=1)[0]
        _chat(session, project, environment, SessionState.RUNNING)
        _occupying(session, project, 1, kind_code="job")
        for state in (
            SessionState.HELD,
            SessionState.IDLE,
            SessionState.STOPPED,
            SessionState.FAILED,
        ):
            _occupying(session, project, 1, state)

        work = _start_work(starts, session, project)

        assert _read(session, work.id).state_code == SessionState.STARTING

    def test_the_pause_and_the_outage_come_before_the_slot(
        self,
        slotted: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        controller_outage: ControllerOutage,
    ) -> None:
        _occupying(session, project, 2)
        controller_outage.call_unanswered()

        work = _start_work(slotted, session, project)

        assert _read(session, work.id).state_code == SessionState.HELD
        status = work_status(
            session,
            [work.id],
            unreachable=True,
            halts=slotted._halts,
            slots=slotted._slots,
            estimates=ESTIMATES,
            uses=slotted._uses(),
        )[work.id]
        assert (status.held_reason, status.held_running) == (
            HeldReason.CONTROLLER_UNREACHABLE,
            None,
        )

    def test_a_resume_waits_for_a_slot(
        self,
        slotted: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
    ) -> None:
        stopped = _stopped_item(slotted, fake, session, project, person)
        _occupying(session, project, 1)

        run = slotted.resume(session, stopped.id)
        clear_after_commit_callbacks()

        assert run.state_code == SessionState.HELD
        assert _held_for(slotted, session, run.id) == (HeldReason.SLOT, 1)

    def test_the_release_starts_the_oldest_held_work_items_whose_projects_have_room(
        self,
        slotted: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
        controller_outage: ControllerOutage,
    ) -> None:
        site = _project_named(session, person, "site")
        _occupying(session, project, 1)
        controller_outage.call_unanswered()
        full, first, second = (
            _held(slotted, session, held_in) for held_in in (project, site, site)
        )
        asked = datetime.now(UTC)
        for offset, work in enumerate((full, first, second)):
            _read(session, work.id).created_at = asked + timedelta(seconds=offset)
        session.flush()
        controller_outage.probe_answered()

        _release(slotted)

        # Its project has no room: it is passed over for the next.
        assert _read(session, full.id).state_code == SessionState.HELD
        assert _read(session, first.id).state_code == SessionState.STARTING
        # Then the slots of every project are taken.
        assert _read(session, second.id).state_code == SessionState.HELD
        assert _held_for(slotted, session, full.id) == (HeldReason.SLOT, 2)
        assert _held_for(slotted, session, second.id) == (HeldReason.SLOT, 2)

    def test_a_held_start_goes_on_once_a_work_items_end_frees_its_slot(
        self,
        container: ServiceContainer,
        fake: _Recording,
        supervise: Supervise,
        session: DbSession,
        project: Project,
    ) -> None:
        starts = _services(container, supervise, work_max=1, project_max=1)[0]
        running = _running(starts, session, project)
        waiting = _held(starts, session, project)
        _release(starts)
        assert _read(session, waiting.id).state_code == SessionState.HELD

        _turn_ends(starts, fake, running, "success")
        _release(starts)

        assert _read(session, waiting.id).state_code == SessionState.STARTING


class _Opened:
    """A listener of the slot's open event, counting its calls."""

    def __init__(self) -> None:
        self.calls = 0

    def __call__(self) -> None:
        self.calls += 1


def _opened(starts: SessionStartService) -> _Opened:
    opened = _Opened()
    starts._slots.subscribe(opened)
    return opened


class TestSlotOpens:
    """A work item's end opens the gate: its Stop and its failed start here,
    its turn's `result` and a stop made elsewhere at the relay (§13.5;
    F143.4; V04)."""

    @pytest.mark.parametrize("state", [SessionState.RUNNING, SessionState.STARTING])
    def test_a_stop_opens_the_slot_once_it_commits(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
        state: SessionState,
    ) -> None:
        run = (
            _running(starts, session, project)
            if state == SessionState.RUNNING
            else _start(starts, session, project)
        )
        clear_after_commit_callbacks()
        opened = _opened(starts)

        starts.stop(session, run.id, person)

        assert opened in after_commit_module._callbacks.get()

    def test_a_held_starts_stop_opens_none(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
        controller_outage: ControllerOutage,
    ) -> None:
        controller_outage.call_unanswered()
        held = _held(starts, session, project)
        opened = _opened(starts)

        starts.stop(session, held.id, person)

        assert opened not in after_commit_module._callbacks.get()

    def test_a_failed_start_opens_the_slot_once_it_commits(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        fake.not_whitelisted("example")
        run = _start(starts, session, project)
        opened = _opened(starts)

        _run(starts, run)

        _assert_failed(session, run.id)
        assert opened.calls == 1

    def test_a_start_a_resume_and_a_release_taking_a_slot_tell_it_once_they_commit(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
        controller_outage: ControllerOutage,
    ) -> None:
        stopped = _stopped_item(starts, fake, session, project, person)
        controller_outage.call_unanswered()
        held = _held(starts, session, project)
        controller_outage.probe_answered()
        clear_after_commit_callbacks()
        opened = _opened(starts)

        starts.start_work(
            session,
            project.id,
            REPO,
            title="Renaming",
            brief=BRIEF,
            message=BRIEF,
            cwd=CWD,
        )
        assert opened in after_commit_module._callbacks.get()
        clear_after_commit_callbacks()
        starts.resume(session, stopped.id)
        assert opened in after_commit_module._callbacks.get()
        clear_after_commit_callbacks()
        _release(starts)

        assert _read(session, held.id).state_code == SessionState.STARTING
        assert opened.calls == 1


def _release_asked(
    starts: SessionStartService, monkeypatch: pytest.MonkeyPatch
) -> list[str]:
    """The release's loop each time its supervisor is asked for it from now
    on."""
    asked: list[str] = []
    supervisor = starts._supervisor
    start_loop = supervisor.start_loop

    def recording(
        job: str, run: Any, key: str | int | None = None, *, again: bool = False
    ) -> bool:
        if (job, key) == (START_JOB, RELEASE_KEY):
            asked.append(f"{job}:{key}")
        return start_loop(job, run, key, again=again)

    monkeypatch.setattr(supervisor, "start_loop", recording)
    return asked


class TestHeldLines:
    """A held work item's line is told again whenever its reason or its
    slot's count may have moved, which the browsers hear of from nothing
    else: the outage's every turn and a slot taken or left ask for the
    release, which tells every work item it leaves held (V04)."""

    def test_an_item_the_outage_held_that_the_slot_keeps_held_hears_its_reason_move(
        self,
        container: ServiceContainer,
        fake: _Recording,
        supervise: Supervise,
        session: DbSession,
        project: Project,
        person: User,
        controller_outage: ControllerOutage,
        engine_events: list[EngineEvent],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        starts = _services(container, supervise, work_max=1, project_max=1)[0]
        _occupying(session, _project_named(session, person, "site"), 1)
        controller_outage.call_unanswered()
        held = _held(starts, session, project)
        clear_after_commit_callbacks()
        asked = _release_asked(starts, monkeypatch)
        heard = len(engine_events)

        controller_outage.probe_answered()
        _release(starts)

        assert asked == ["start:held"]
        assert _read(session, held.id).state_code == SessionState.HELD
        assert _held_for(starts, session, held.id) == (HeldReason.SLOT, 1)
        assert _moves(engine_events[heard:]) == [WorkMoved(project.id, held.id)]

    def test_an_item_the_slot_held_hears_the_outage_take_its_place(
        self,
        container: ServiceContainer,
        fake: _Recording,
        supervise: Supervise,
        session: DbSession,
        project: Project,
        person: User,
        controller_outage: ControllerOutage,
        engine_events: list[EngineEvent],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        starts = _services(container, supervise, work_max=1, project_max=1)[0]
        _occupying(session, _project_named(session, person, "site"), 1)
        held = _held(starts, session, project)
        clear_after_commit_callbacks()
        asked = _release_asked(starts, monkeypatch)
        heard = len(engine_events)

        controller_outage.call_unanswered()
        _release(starts)

        assert asked == ["start:held"]
        assert _read(session, held.id).state_code == SessionState.HELD
        status = work_status(
            session,
            [held.id],
            unreachable=True,
            halts=starts._halts,
            slots=starts._slots,
            estimates=ESTIMATES,
            uses=container.session_uses(),
        )
        assert status[held.id].held_reason == HeldReason.CONTROLLER_UNREACHABLE
        assert _moves(engine_events[heard:]) == [WorkMoved(project.id, held.id)]

    def test_an_item_its_projects_slot_holds_hears_the_count_of_every_project_fill(
        self,
        slotted: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
        engine_events: list[EngineEvent],
    ) -> None:
        _occupying(session, project, 1)
        held = _held(slotted, session, project)
        assert _held_for(slotted, session, held.id) == (HeldReason.SLOT, 1)
        clear_after_commit_callbacks()
        opened = _opened(slotted)
        heard = len(engine_events)

        site = _project_named(session, person, "site")
        slotted.start_work(
            session,
            site.id,
            REPO,
            title="Renaming",
            brief=BRIEF,
            message=BRIEF,
            cwd=CWD,
        )
        assert opened in after_commit_module._callbacks.get()
        clear_after_commit_callbacks()
        _release(slotted)

        assert _held_for(slotted, session, held.id) == (HeldReason.SLOT, 2)
        assert WorkMoved(project.id, held.id) in _moves(engine_events[heard:])

    def test_an_item_the_slot_keeps_held_hears_its_count_once_a_work_item_ends(
        self,
        container: ServiceContainer,
        fake: _Recording,
        supervise: Supervise,
        session: DbSession,
        project: Project,
        person: User,
        engine_events: list[EngineEvent],
    ) -> None:
        starts = _services(container, supervise, work_max=2, project_max=1)[0]
        _occupying(session, project, 1)
        running = _running(starts, session, _project_named(session, person, "site"))
        held = _held(starts, session, project)
        assert _held_for(starts, session, held.id) == (HeldReason.SLOT, 2)
        clear_after_commit_callbacks()
        heard = len(engine_events)

        _turn_ends(starts, fake, running, "success")
        _release(starts)

        assert _read(session, held.id).state_code == SessionState.HELD
        assert _held_for(starts, session, held.id) == (HeldReason.SLOT, 1)
        assert WorkMoved(project.id, held.id) in _moves(engine_events[heard:])


class TestSlotLoop:
    @pytest.fixture
    def loop_log(self) -> Iterator[LogWaiter]:
        with listening(SUPERVISOR_LOGGER, START_LOGGER) as waiter:
            yield waiter

    def test_a_work_item_waiting_for_a_slot_starts_once_a_running_one_ends(
        self,
        committed_app: Flask,
        committed_fake: _Recording,
        supervise: Supervise,
        loop_log: LogWaiter,
    ) -> None:
        container = committed_app.container
        starts, _, _, coordinator = _services(
            container, supervise, work_max=1, project_max=1
        )
        project_id = _committed_project(container)
        coordinator.fire_startup()
        first_id = _committed_work(starts, container, project_id)
        loop_log.wait_for(rf"Loop relay:{first_id} started")

        waiting_id = _committed_work(starts, container, project_id)

        assert _committed(container, waiting_id).state_code == SessionState.HELD
        first = _committed(container, first_id)
        assert first.environment_id is not None
        assert first.controller_session is not None
        committed_fake.finish(
            first.environment_id, first.controller_session, "success", "Done."
        )
        loop_log.wait_for(rf"Session {waiting_id} goes on from held")
        loop_log.wait_for(rf"Loop relay:{waiting_id} started")
        assert _committed(container, first_id).state_code == SessionState.IDLE
