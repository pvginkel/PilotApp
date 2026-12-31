"""The usage halts' watcher, which tells of a turn at a recorded reading and on its timer, asks for
the nudges owed at a turn (DB 232), and asks for the hard stop while one holds and a work item
runs (design 4 §6, *The halts*; F135.1, F135.4, F135.8; DB 266); and an overrule made ahead, which
takes hold in the halt's place with no turn (F135.11; DB 712)."""

import json
from collections.abc import Generator
from datetime import UTC, datetime, timedelta
from queue import Empty
from typing import Any

import pytest
from dependency_injector import providers
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.agents.controller_shapes import ControllerUsageReading
from app.models import Project, UsageReading, User
from app.models import Session as AgentSession
from app.models.reference import ProjectState, SessionState
from app.services.container import ServiceContainer
from app.services.sse_connection_manager import SSEConnection, SSEConnectionManager
from app.services.supervisor import Supervisor
from app.services.usage_halts import TIMER, UsageWatcher, overrule
from app.services.usage_service import UsageService
from tests.services.usage_halts.support import (
    FIVE_HOUR_RESETS_AT,
    HALTS,
    HARD,
    RECEIVED_AT,
    WEEK_RESETS_AT,
    _Clock,
    _halts,
    _overrule,
    _record,
)
from tests.support.environments import add_environment
from tests.support.supervisor import LogWaiter, Supervise, listening, wait_until


class _Gate:
    """The session start, as the watcher asks it again, for the hard stop
    and for the nudges owed."""

    def __init__(self) -> None:
        self.released = 0
        self.hard_stops = 0
        self.nudged = 0

    def release_held(self) -> None:
        self.released += 1

    def hard_stop(self) -> None:
        self.hard_stops += 1

    def send_nudges(self) -> None:
        self.nudged += 1


def _reading(
    week: float | None, five_hour: float | None = 0.1, *, minutes: int = 0
) -> ControllerUsageReading:
    """A fresh reading as the controller serves it, taken `minutes` after
    RECEIVED_AT."""
    windows = [
        {"window": window, "share": share, "resetsAt": resets_at.isoformat()}
        for window, share, resets_at in (
            ("five_hour", five_hour, FIVE_HOUR_RESETS_AT),
            ("seven_day", week, WEEK_RESETS_AT),
        )
        if share is not None
    ]
    return ControllerUsageReading.model_validate(
        {
            "takenAt": (RECEIVED_AT + timedelta(minutes=minutes)).isoformat(),
            "stale": False,
            "staleReason": None,
            "windows": windows,
        }
    )


def _frames(connection: SSEConnection) -> list[dict[str, Any]]:
    """The conditions told on the connection, the week's usage told beside them
    left out (`tests/services/test_week_usage_service.py`)."""
    queued = []
    while True:
        try:
            frame = connection.next_frame(timeout=0)
        except Empty:
            return [event for event in queued if event["type"] == "conditions_changed"]
        assert frame is not None
        queued.append(json.loads(frame.removeprefix("data: ")))


def _codes(frames: list[dict[str, Any]]) -> list[list[str]]:
    return [
        [condition["code"] for condition in frame["payload"]["conditions"]]
        for frame in frames
    ]


@pytest.fixture
def gate(container: ServiceContainer) -> _Gate:
    gate = _Gate()
    container.session_start_service.override(providers.Object(gate))
    return gate


class _HaltFiles:
    """The halt files, as the watcher asks for their sweep."""

    def __init__(self) -> None:
        self.requested = 0

    def request(self) -> None:
        self.requested += 1


@pytest.fixture
def halt_files(container: ServiceContainer) -> _HaltFiles:
    halt_files = _HaltFiles()
    container.halt_file_service.override(providers.Object(halt_files))
    return halt_files


@pytest.fixture
def usage(container: ServiceContainer) -> UsageService:
    return UsageService(container=container)


@pytest.fixture
def supervisor(container: ServiceContainer, supervise: Supervise) -> Supervisor:
    return supervise(container)[0]


@pytest.fixture
def watcher(
    container: ServiceContainer, supervisor: Supervisor, usage: UsageService
) -> UsageWatcher:
    """A watcher of its own, on its own usage service and supervisor."""
    return UsageWatcher(
        container=container,
        supervisor=supervisor,
        usage_service=usage,
        usage_halts=HALTS,
    )


@pytest.fixture
def hard_watcher(
    container: ServiceContainer, supervisor: Supervisor, usage: UsageService
) -> UsageWatcher:
    """A watcher of its own whose week's halt is the hard stop and whose
    five-hour halt the cooperative stop."""
    return UsageWatcher(
        container=container,
        supervisor=supervisor,
        usage_service=usage,
        usage_halts=_halts(week_halt=HARD),
    )


def _session(db: Session, person: User, kind: str, state: SessionState) -> None:
    """A Session of `kind` in `state`, in a project and an environment of its
    own."""
    project = Project(
        created_by_user_id=person.id, state_code=ProjectState.OPEN, slug=kind
    )
    environment = add_environment(db, f"env-{kind}-{state}", kind)
    db.add_all([project, environment])
    db.flush()
    db.add(
        AgentSession(
            project_id=project.id,
            environment_id=environment.id,
            kind_code=kind,
            cwd="/work/Example",
            token_hash=f"{kind}-{state}".ljust(64, "0"),
            state_code=state,
        )
    )
    db.flush()


@pytest.fixture
def connection(container: ServiceContainer, person: User) -> Generator[SSEConnection]:
    manager: SSEConnectionManager = container.sse_connection_manager()
    assert person.subject is not None
    opened = manager.on_connect("ada-1", person.subject)
    yield opened
    manager.on_disconnect(opened)


@pytest.fixture
def halts_log() -> Generator[LogWaiter]:
    with listening("app.services.usage_halts") as waiter:
        yield waiter


class TestUsageWatcher:
    def test_a_reading_that_turns_a_halt_on_tells_the_conditions_and_asks_the_gate(
        self,
        session: Session,
        usage: UsageService,
        watcher: UsageWatcher,
        gate: _Gate,
        connection: SSEConnection,
        halts_log: LogWaiter,
    ) -> None:
        usage.receive(_reading(0.95))

        [frame] = _frames(connection)
        [halt] = frame["payload"]["conditions"]
        reading = session.scalars(select(UsageReading)).one()
        assert halt == {
            "code": "week_halt",
            "since": reading.received_at.isoformat().replace("+00:00", "Z"),
            "share": 0.95,
            "taken_at": "2026-10-08T09:00:00Z",
            "stale": False,
            "offer": "allowance",
            "target": 0.98,
            "setting": "cooperative_stop",
        }
        assert gate.released == 1
        assert halts_log.matching("The week's halt holds: .*")

    def test_a_reading_under_the_limits_turns_nothing_and_tells_nothing(
        self,
        usage: UsageService,
        watcher: UsageWatcher,
        gate: _Gate,
        connection: SSEConnection,
    ) -> None:
        usage.receive(_reading(0.5))

        assert (_frames(connection), gate.released) == ([], 0)

    def test_a_reading_while_a_halt_holds_tells_its_figures_and_asks_the_gate_nothing(
        self,
        usage: UsageService,
        watcher: UsageWatcher,
        gate: _Gate,
        connection: SSEConnection,
    ) -> None:
        usage.receive(_reading(0.95))
        _frames(connection)

        usage.receive(_reading(0.96, minutes=10))

        [frame] = _frames(connection)
        assert [c["share"] for c in frame["payload"]["conditions"]] == [0.96]
        assert gate.released == 1

    def test_each_halts_turn_on_and_off_is_told(
        self,
        usage: UsageService,
        watcher: UsageWatcher,
        gate: _Gate,
        connection: SSEConnection,
        halts_log: LogWaiter,
    ) -> None:
        usage.receive(_reading(0.95))
        usage.receive(_reading(0.95, 0.8, minutes=10))
        usage.receive(_reading(0.95, 0.3, minutes=20))
        usage.receive(_reading(0.1, 0.3, minutes=30))

        assert _codes(_frames(connection)) == [
            ["week_halt"],
            ["week_halt", "five_hour_halt"],
            ["week_halt"],
            [],
        ]
        assert gate.released == 4
        assert halts_log.matching("The five-hour halt lifted: .*")
        assert halts_log.matching("The week's halt lifted: .*")

    def test_each_halts_turn_sweeps_the_halt_files(
        self,
        usage: UsageService,
        watcher: UsageWatcher,
        gate: _Gate,
        halt_files: _HaltFiles,
    ) -> None:
        usage.receive(_reading(0.95))
        turned_on = halt_files.requested
        usage.receive(_reading(0.96, minutes=10))
        held = halt_files.requested
        usage.receive(_reading(0.1, minutes=20))

        assert (turned_on, held, halt_files.requested) == (1, 1, 2)

    def test_each_halts_turn_asks_for_the_nudges_owed(
        self,
        usage: UsageService,
        watcher: UsageWatcher,
        gate: _Gate,
    ) -> None:
        """A halt lifted is the reading that lets an owed nudge go (F135.8;
        DB 232); the nudges' loop reads what holds each one."""
        usage.receive(_reading(0.95))
        turned_on = gate.nudged
        usage.receive(_reading(0.96, minutes=10))
        held = gate.nudged
        usage.receive(_reading(0.1, minutes=20))

        assert (turned_on, held, gate.nudged) == (1, 1, 2)

    def test_a_reading_while_a_wall_owes_its_nudge_asks_for_the_nudges(
        self,
        session: Session,
        person: User,
        usage: UsageService,
        watcher: UsageWatcher,
        gate: _Gate,
    ) -> None:
        """A reading may confirm a turn's quota wall, decide it missed or
        bring the quota back, whatever the halts do (the ruling on the wall;
        V11)."""
        usage.receive(_reading(0.5))
        _session(session, person, "work", SessionState.FAILED)
        usage.receive(_reading(0.6, minutes=10))
        assert gate.nudged == 0

        session.execute(update(AgentSession).values(nudge_owed_at=RECEIVED_AT))
        usage.receive(_reading(0.7, minutes=20))
        assert gate.nudged == 1

        # A halt's turn asks once.
        usage.receive(_reading(0.95, minutes=30))
        assert gate.nudged == 2

    def test_a_reading_not_recorded_turns_nothing(
        self,
        usage: UsageService,
        watcher: UsageWatcher,
        gate: _Gate,
        connection: SSEConnection,
    ) -> None:
        usage.receive(_reading(0.5, minutes=10))
        # Older than the latest recorded: ignored.
        usage.receive(_reading(0.95))

        assert (_frames(connection), gate.released) == ([], 0)

    def test_the_timer_lifts_a_stale_halt_a_minute_past_its_reset(
        self,
        session: Session,
        clock: type[_Clock],
        watcher: UsageWatcher,
        gate: _Gate,
        connection: SSEConnection,
    ) -> None:
        _record(session, week=0.95, stale=True)
        watcher.reevaluate()
        assert _codes(_frames(connection)) == [["week_halt"]]

        clock.at = WEEK_RESETS_AT + timedelta(seconds=59)
        watcher.run_timer(session)
        assert _frames(connection) == []

        clock.at = WEEK_RESETS_AT + timedelta(minutes=1)
        watcher.run_timer(session)

        assert _codes(_frames(connection)) == [[]]
        assert gate.released == 2
        # The stale fallback's lift lets the nudges owed go.
        assert gate.nudged == 2

    def test_an_overrule_made_lifts_the_halt_whatever_this_process_told(
        self,
        session: Session,
        person: User,
        watcher: UsageWatcher,
        gate: _Gate,
        connection: SSEConnection,
    ) -> None:
        _record(session, week=0.95)
        _overrule(session, person)

        watcher.overruled()

        assert _codes(_frames(connection)) == [[]]
        assert (gate.released, gate.nudged) == (1, 1)

    def test_a_reading_that_spends_the_overrule_ends_it_and_the_halt_holds_again(
        self,
        session: Session,
        person: User,
        usage: UsageService,
        watcher: UsageWatcher,
        gate: _Gate,
        connection: SSEConnection,
        halts_log: LogWaiter,
    ) -> None:
        usage.receive(_reading(0.95))
        made = _overrule(session, person, made_at=datetime.now(UTC))
        watcher.overruled()
        # Under its target, and not lower: nothing to tell.
        usage.receive(_reading(0.96, minutes=10))

        usage.receive(_reading(0.98, minutes=20))

        frames = _frames(connection)
        assert _codes(frames) == [["week_halt"], [], ["week_halt"]]
        session.refresh(made)
        assert made.ended_at is not None
        assert frames[-1]["payload"]["conditions"][0]["since"] == (
            made.ended_at.isoformat().replace("+00:00", "Z")
        )
        assert gate.released == 3
        assert halts_log.matching(r"Quota overrule \d+ \(allowance\) ended: .*")

    def test_an_overrules_end_with_no_turn_is_told(
        self,
        session: Session,
        person: User,
        usage: UsageService,
        watcher: UsageWatcher,
        gate: _Gate,
        connection: SSEConnection,
    ) -> None:
        usage.receive(_reading(0.95))
        _overrule(session, person, made_at=datetime.now(UTC))
        watcher.overruled()
        _frames(connection)

        # Lower, and under the first limit: the halt does not hold again.
        usage.receive(_reading(0.3, minutes=10))

        assert _codes(_frames(connection)) == [[]]
        assert gate.released == 2
        assert HALTS.offer(session) is None

    def test_the_timer_ends_the_overrule_a_minute_past_a_stale_weeks_reset(
        self,
        session: Session,
        clock: type[_Clock],
        person: User,
        watcher: UsageWatcher,
        gate: _Gate,
        connection: SSEConnection,
    ) -> None:
        _record(session, week=0.95, stale=True)
        made = _overrule(session, person)
        watcher.reevaluate()
        assert _frames(connection) == []

        clock.at = WEEK_RESETS_AT + timedelta(minutes=1)
        watcher.run_timer(session)

        assert _codes(_frames(connection)) == [[]]
        session.refresh(made)
        assert made.ended_at == clock.at
        assert gate.released == 0

    def test_a_hard_stop_halt_turned_on_while_a_work_item_runs_asks_for_the_hard_stop(
        self,
        session: Session,
        person: User,
        usage: UsageService,
        hard_watcher: UsageWatcher,
        gate: _Gate,
        halt_files: _HaltFiles,
    ) -> None:
        _session(session, person, "work", SessionState.RUNNING)

        usage.receive(_reading(0.95))

        assert (gate.hard_stops, gate.released, halt_files.requested) == (1, 1, 1)

    def test_while_it_holds_each_decision_asks_again_for_a_work_item_still_running(
        self,
        session: Session,
        person: User,
        usage: UsageService,
        hard_watcher: UsageWatcher,
        gate: _Gate,
        halt_files: _HaltFiles,
    ) -> None:
        """A work item the gate let through before the halt turned on is
        stopped at the next decision: the hard stop holds while the halt does,
        not at its turn alone."""
        usage.receive(_reading(0.95))
        assert gate.hard_stops == 0
        _session(session, person, "work", SessionState.RUNNING)

        hard_watcher.run_timer(session)
        usage.receive(_reading(0.96, minutes=10))

        assert (gate.hard_stops, gate.released) == (2, 1)

    @pytest.mark.parametrize(
        ("kind", "state"),
        [
            ("work", SessionState.STARTING),
            ("work", SessionState.HELD),
            ("work", SessionState.STOPPED),
            ("work", SessionState.IDLE),
            ("chat", SessionState.RUNNING),
            ("job", SessionState.RUNNING),
        ],
    )
    def test_with_no_work_item_running_none_is_asked(
        self,
        session: Session,
        person: User,
        usage: UsageService,
        hard_watcher: UsageWatcher,
        gate: _Gate,
        kind: str,
        state: SessionState,
    ) -> None:
        _session(session, person, kind, state)

        usage.receive(_reading(0.95))

        assert (gate.hard_stops, gate.released) == (0, 1)

    def test_a_halt_of_the_cooperative_stop_asks_for_none(
        self,
        session: Session,
        person: User,
        usage: UsageService,
        hard_watcher: UsageWatcher,
        gate: _Gate,
    ) -> None:
        _session(session, person, "work", SessionState.RUNNING)

        usage.receive(_reading(0.5, 0.8))

        assert (gate.hard_stops, gate.released) == (0, 1)

    def test_an_overrule_made_lifts_the_hard_stop(
        self,
        session: Session,
        person: User,
        usage: UsageService,
        hard_watcher: UsageWatcher,
        gate: _Gate,
    ) -> None:
        usage.receive(_reading(0.95))
        _overrule(session, person, made_at=datetime.now(UTC))
        _session(session, person, "work", SessionState.RUNNING)

        hard_watcher.overruled()

        assert (gate.hard_stops, gate.released) == (0, 2)

    def test_its_timer_runs_on_the_schedulers_tick_from_startup(
        self,
        container: ServiceContainer,
        supervise: Supervise,
        session: Session,
        clock: type[_Clock],
        gate: _Gate,
        connection: SSEConnection,
    ) -> None:
        supervisor, coordinator = supervise(container)
        UsageWatcher(
            container=container,
            supervisor=supervisor,
            usage_service=UsageService(container=container),
            usage_halts=HALTS,
        )
        _record(session, week=0.95)

        coordinator.fire_startup()
        try:
            wait_until(lambda: gate.released == 1, f"the {TIMER} timer's turn")
        finally:
            coordinator.shutdown()
        assert _codes(_frames(connection)) == [["week_halt"]]


class TestAnOverruleMadeAhead:
    """The one that waits at the reading that would bring its halt: nothing of
    the halt is told or asked for (F135.11; DB 712)."""

    def test_at_its_halt_nothing_turns_and_the_bar_shows_nothing(
        self,
        session: Session,
        person: User,
        usage: UsageService,
        hard_watcher: UsageWatcher,
        gate: _Gate,
        halt_files: _HaltFiles,
        connection: SSEConnection,
        halts_log: LogWaiter,
    ) -> None:
        usage.receive(_reading(0.37))
        given = _overrule(
            session, person, target=0.95, made_at=datetime.now(UTC), ahead=True
        )
        _session(session, person, "work", SessionState.RUNNING)

        usage.receive(_reading(0.92, minutes=10))
        usage.receive(_reading(0.93, minutes=20))
        hard_watcher.run_timer(session)

        session.refresh(given)
        received_at = session.scalars(
            select(UsageReading.received_at).order_by(UsageReading.id)
        ).all()
        assert (given.took_hold_at, given.ended_at) == (received_at[1], None)
        # The conditions are told as it takes hold, and hold none.
        assert _codes(_frames(connection)) == [[]]
        assert (gate.released, gate.nudged, gate.hard_stops) == (0, 0, 0)
        assert halt_files.requested == 0
        assert halts_log.matching(
            r"Quota overrule \d+ \(allowance\), made ahead, took hold in the week's "
            r"halt's place"
        )
        assert not halts_log.matching("The week's halt holds: .*")

    def test_who_asks_between_the_readings_commit_and_the_decision_finds_no_halt(
        self,
        container: ServiceContainer,
        supervisor: Supervisor,
        session: Session,
        person: User,
        usage: UsageService,
        gate: _Gate,
    ) -> None:
        asked: list[tuple[object, object]] = []

        def ask() -> None:
            holding = overrule(session)
            asked.append(
                (HALTS.holding(session), holding and holding.took_hold_at is not None)
            )

        # The first listener is told before the watcher.
        usage.subscribe(ask)
        UsageWatcher(
            container=container,
            supervisor=supervisor,
            usage_service=usage,
            usage_halts=HALTS,
        )
        usage.subscribe(ask)
        usage.receive(_reading(0.37))
        _overrule(session, person, target=0.95, made_at=datetime.now(UTC), ahead=True)

        usage.receive(_reading(0.92, minutes=10))

        assert asked == [((), None), ((), None), ((), None), ((), True)]
        assert gate.released == 0

    def test_a_reading_at_its_target_already_turns_the_halt_on(
        self,
        session: Session,
        person: User,
        usage: UsageService,
        watcher: UsageWatcher,
        gate: _Gate,
        connection: SSEConnection,
        halts_log: LogWaiter,
    ) -> None:
        usage.receive(_reading(0.37))
        _overrule(session, person, target=0.95, made_at=datetime.now(UTC), ahead=True)

        usage.receive(_reading(0.95, minutes=10))

        assert _codes(_frames(connection)) == [["week_halt"]]
        assert gate.released == 1
        assert halts_log.matching(
            r"Quota overrule \d+ \(allowance\), made ahead, ended unused: .*"
        )
        assert halts_log.matching("The week's halt holds: .*")

    def test_one_given_or_taken_back_is_told_and_asks_the_gate_nothing(
        self,
        session: Session,
        person: User,
        watcher: UsageWatcher,
        gate: _Gate,
        halt_files: _HaltFiles,
        connection: SSEConnection,
    ) -> None:
        """A page closes the notification of a halt that ended by what the
        conditions tell (DB 642)."""
        _record(session, week=0.37)
        _overrule(session, person, target=0.95, ahead=True)

        watcher.preapproved()

        assert _codes(_frames(connection)) == [[]]
        assert (gate.released, gate.nudged, halt_files.requested) == (0, 0, 0)

    def test_the_timer_lapses_it_a_minute_past_a_stale_weeks_reset(
        self,
        session: Session,
        clock: type[_Clock],
        person: User,
        watcher: UsageWatcher,
        gate: _Gate,
        connection: SSEConnection,
        halts_log: LogWaiter,
    ) -> None:
        _record(session, week=0.37, stale=True)
        given = _overrule(session, person, target=0.95, ahead=True)
        clock.at = WEEK_RESETS_AT + timedelta(seconds=59)
        watcher.run_timer(session)
        assert _frames(connection) == []

        clock.at = WEEK_RESETS_AT + timedelta(minutes=1)
        watcher.run_timer(session)

        session.refresh(given)
        assert (given.took_hold_at, given.ended_at) == (None, clock.at)
        assert _codes(_frames(connection)) == [[]]
        assert gate.released == 0
        assert halts_log.matching(
            r"Quota overrule \d+ \(allowance\), made ahead, lapsed: .*"
        )
