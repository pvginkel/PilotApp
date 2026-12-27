"""A work item's status, as its line and head show it: a stop, when and by whom, its cause, and the nudge it owes."""

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app import models
from app.exceptions import RecordNotFoundException
from app.models import Environment, Item, Turn, UsageReading, User, WindowShare
from app.models.reference import RecordKind, SessionState, TurnCause, UsageWindow
from app.schemas.timeline_work import (
    HeldReason,
    LimitWait,
    LimitWaitSchema,
    StopCause,
)
from app.services.container import ServiceContainer
from app.services.controller_outage import ControllerOutage
from app.services.nudge_clock import ClockWait, clock_wait
from app.services.relay_service import ENVIRONMENT_STOPPED
from app.services.session_record_service import SessionRecordService
from app.services.timeline_status import work_status
from app.services.working_on_reading import Reading
from tests.services.timeline.support import (
    HALTS,
    SLOTS,
    _halted_end,
    _hard_stopped,
    _job,
    _make,
    _pilot,
    _retried,
    _run,
    _turn,
    _work,
)
from tests.support.estimates import ESTIMATES
from tests.support.store_updates import hold, lift, stopped_job

ENVIRONMENT_CAUSES = [
    StopCause.ENVIRONMENT_STOPPED,
    StopCause.ENVIRONMENT_DELETING,
    StopCause.ENVIRONMENT_GONE,
    StopCause.ENVIRONMENT_ERROR,
]


"""The causes of a stop made elsewhere, which its `server` record holds."""


def _stop_record(
    container: ServiceContainer,
    session: DbSession,
    run: models.Session,
    cause: StopCause,
) -> None:
    """The `server` record that ended the Session's turn 1, its environment
    stopped under it for `cause`."""
    turn = _turn(session, run, 1)
    SessionRecordService(
        session, container.session_stream_service(), container.session_uses()
    ).append(
        run.id,
        RecordKind.SERVER,
        payload={"type": ENVIRONMENT_STOPPED, "cause": cause, "reason": "invented"},
        turn_id=turn.id,
    )
    session.flush()


def _usage(session: DbSession, *, week: float, five_hour: float) -> None:
    """A fresh Usage Reading recorded now with these shares."""
    now = datetime.now(UTC)
    reading = UsageReading(taken_at=now, received_at=now, stale=False)
    session.add(reading)
    session.flush()
    session.add_all(
        WindowShare(
            reading_id=reading.id,
            window_code=window,
            share=share,
            resets_at=now + timedelta(days=1),
        )
        for window, share in (
            (UsageWindow.SEVEN_DAY, week),
            (UsageWindow.FIVE_HOUR, five_hour),
        )
    )
    session.flush()


def _at_a_limit(reset: datetime | None) -> str:
    """The line the workflow's loop prints at a usage limit that resets at
    `reset`, or whose reset it could not read."""
    resets = "no reset time read" if reset is None else f"resets {reset.isoformat()}"
    return f"halted: P3 — the account's usage limit, {resets}: You've hit your limit"


@pytest.mark.usefixtures("person")
class TestWorkStatus:
    @pytest.mark.parametrize("by_a_person", [True, False])
    def test_a_stopped_one_says_when_and_by_whom(
        self,
        container: ServiceContainer,
        session: DbSession,
        environment: Environment,
        person: User,
        by_a_person: bool,
    ) -> None:
        project = _make(container)
        stopped = _work(session, project, environment, SessionState.STOPPED)
        run = session.get_one(models.Session, stopped.id)
        run.stopped_at = datetime(2026, 10, 24, 9, 5, tzinfo=UTC)
        run.stopped_by_user_id = person.id if by_a_person else None
        session.flush()

        work = work_status(
            session,
            [stopped.id],
            unreachable=False,
            halts=HALTS,
            slots=SLOTS,
            estimates=ESTIMATES,
            uses=container.session_uses(),
        )[stopped.id]

        assert work.stopped_at == datetime(2026, 10, 24, 9, 5, tzinfo=UTC)
        assert (work.stopped_by is not None and work.stopped_by.handle) == (
            "ada" if by_a_person else False
        )

    def test_one_no_longer_stopped_says_nothing_of_its_last_stop(
        self,
        container: ServiceContainer,
        session: DbSession,
        environment: Environment,
        person: User,
    ) -> None:
        """A Resume keeps the stop's facts on the Session (DB s-15)."""
        project = _make(container)
        held = _work(session, project, environment, SessionState.HELD)
        run = session.get_one(models.Session, held.id)
        run.stopped_at = datetime(2026, 10, 24, 9, 5, tzinfo=UTC)
        run.stopped_by_user_id = person.id
        session.flush()

        work = work_status(
            session,
            [held.id],
            unreachable=False,
            halts=HALTS,
            slots=SLOTS,
            estimates=ESTIMATES,
            uses=container.session_uses(),
        )[held.id]

        assert (work.stopped_at, work.stopped_by) == (None, None)

    @pytest.mark.parametrize("cause", ENVIRONMENT_CAUSES)
    def test_one_its_environment_stopped_names_the_cause(
        self,
        container: ServiceContainer,
        session: DbSession,
        environment: Environment,
        cause: StopCause,
    ) -> None:
        project = _make(container)
        stopped = _work(session, project, environment, SessionState.STOPPED)
        run = session.get_one(models.Session, stopped.id)
        run.stopped_at = datetime(2026, 10, 24, 9, 5, tzinfo=UTC)
        _stop_record(container, session, run, cause)

        work = work_status(
            session,
            [stopped.id],
            unreachable=False,
            halts=HALTS,
            slots=SLOTS,
            estimates=ESTIMATES,
            uses=container.session_uses(),
        )[stopped.id]

        assert (work.stopped_cause, work.stopped_by) == (cause, None)

    def test_one_a_person_stopped_first_names_no_cause(
        self,
        container: ServiceContainer,
        session: DbSession,
        environment: Environment,
        person: User,
    ) -> None:
        """Its environment then stopped under the turn its Stop let run out."""
        project = _make(container)
        stopped = _work(session, project, environment, SessionState.STOPPED)
        run = session.get_one(models.Session, stopped.id)
        run.stopped_by_user_id = person.id
        _stop_record(container, session, run, StopCause.ENVIRONMENT_STOPPED)

        work = work_status(
            session,
            [stopped.id],
            unreachable=False,
            halts=HALTS,
            slots=SLOTS,
            estimates=ESTIMATES,
            uses=container.session_uses(),
        )[stopped.id]

        assert work.stopped_cause is None

    def test_one_interrupted_elsewhere_names_no_cause(
        self,
        container: ServiceContainer,
        session: DbSession,
        environment: Environment,
    ) -> None:
        """Its last record is its turn's `result`, after an earlier stop's."""
        project = _make(container)
        stopped = _work(session, project, environment, SessionState.STOPPED)
        run = session.get_one(models.Session, stopped.id)
        _stop_record(container, session, run, StopCause.ENVIRONMENT_GONE)
        turn = _turn(session, run, 2)
        SessionRecordService(
            session, container.session_stream_service(), container.session_uses()
        ).append(
            run.id,
            RecordKind.RESULT,
            payload={"turn": 1, "interrupted": True},
            turn_id=turn.id,
            raw_offset=120,
            controller_session="claude-2",
        )

        work = work_status(
            session,
            [stopped.id],
            unreachable=False,
            halts=HALTS,
            slots=SLOTS,
            estimates=ESTIMATES,
            uses=container.session_uses(),
        )[stopped.id]

        assert work.stopped_cause is None

    def test_one_no_longer_stopped_names_no_cause(
        self,
        container: ServiceContainer,
        session: DbSession,
        environment: Environment,
    ) -> None:
        project = _make(container)
        held = _work(session, project, environment, SessionState.HELD)
        run = session.get_one(models.Session, held.id)
        _stop_record(container, session, run, StopCause.ENVIRONMENT_STOPPED)

        work = work_status(
            session,
            [held.id],
            unreachable=False,
            halts=HALTS,
            slots=SLOTS,
            estimates=ESTIMATES,
            uses=container.session_uses(),
        )[held.id]

        assert work.stopped_cause is None

    @pytest.mark.parametrize(
        ("week", "five_hour", "cause"),
        [
            (0.95, 0.1, StopCause.WEEK_HALT),
            (0.5, 0.8, StopCause.FIVE_HOUR_HALT),
            (0.95, 0.8, StopCause.WEEK_HALT),
            (0.5, 0.1, StopCause.USAGE_LIMIT),
        ],
    )
    def test_one_the_hard_stop_stopped_names_the_halt_that_holds_now(
        self,
        container: ServiceContainer,
        session: DbSession,
        environment: Environment,
        week: float,
        five_hour: float,
        cause: StopCause,
    ) -> None:
        """Decision 66 keeps no cause: the window is read at display, the
        week's first, as a held start's is; neither once both lifted."""
        project = _make(container)
        stopped = _hard_stopped(session, project, environment)
        _usage(session, week=week, five_hour=five_hour)

        work = work_status(
            session,
            [stopped.id],
            unreachable=False,
            halts=HALTS,
            slots=SLOTS,
            estimates=ESTIMATES,
            uses=container.session_uses(),
        )[stopped.id]

        assert work.stopped_cause == cause
        assert work.stopped_by is not None
        assert (work.stopped_by.kind, work.stopped_by.handle) == ("agent", "agent")
        assert work.stopped_at == datetime(2026, 10, 24, 9, 5, tzinfo=UTC)

    def test_one_pilot_stopped_through_its_tool_names_no_cause(
        self,
        container: ServiceContainer,
        session: DbSession,
        environment: Environment,
    ) -> None:
        """The brain's `stop_work`: by Pilot, no nudge owed."""
        project = _make(container)
        stopped = _hard_stopped(session, project, environment)
        session.get_one(models.Session, stopped.id).nudge_owed_at = None
        _usage(session, week=0.95, five_hour=0.1)

        work = work_status(
            session,
            [stopped.id],
            unreachable=False,
            halts=HALTS,
            slots=SLOTS,
            estimates=ESTIMATES,
            uses=container.session_uses(),
        )[stopped.id]

        assert work.stopped_cause is None
        assert work.stopped_by is not None and work.stopped_by.kind == "agent"

    @pytest.mark.parametrize(
        "reason", ["Replaced by the filing that takes the badge in", None]
    )
    def test_one_closed_for_good_carries_pilots_reason_as_its_note(
        self,
        container: ServiceContainer,
        session: DbSession,
        environment: Environment,
        person: User,
        reason: str | None,
    ) -> None:
        """DB 346: Pilot's close has its reason; a person's Close none. It
        waits on nobody: it leaves the badge."""
        project = _make(container)
        stopped = _hard_stopped(session, project, environment)
        session.get_one(models.Session, stopped.id).nudge_owed_at = None
        badges = container.timeline_service().badges
        assert badges(person, [project.id], Reading(session))[project.id].count == 1

        container.record_service().close_work(
            project,
            stopped.id,
            person if reason is None else _pilot(session),
            "close the run",
            note=reason,
        )
        session.flush()

        work = work_status(
            session,
            [stopped.id],
            unreachable=False,
            halts=HALTS,
            slots=SLOTS,
            estimates=ESTIMATES,
            uses=container.session_uses(),
        )[stopped.id]
        assert (work.state, work.note) == (SessionState.STOPPED, reason)
        assert project.id not in badges(person, [project.id], Reading(session))
        entry = next(
            entry
            for entry in container.timeline_service().timeline(project.id).items
            if entry.id == stopped.id
        )
        assert entry.done is not None and entry.work is not None
        assert (entry.done.cause, entry.done.undo, entry.work.note) == (
            "cancelled",
            False,
            reason,
        )

    @pytest.mark.parametrize("lifted", [False, True], ids=["standing", "lifted"])
    def test_a_job_the_stores_update_stopped_names_it(
        self,
        container: ServiceContainer,
        session: DbSession,
        environment: Environment,
        lifted: bool,
    ) -> None:
        """By Pilot within the update, derived from its stop (DB 280); once
        lifted, its retry beside it."""
        project = _make(container)
        update = hold(session)
        job = stopped_job(container, session, project, datetime.now(UTC))
        if lifted:
            retry = _job(session, project, environment, SessionState.HELD)
            _retried(session, session.get_one(Item, job.id), retry)
            lift(session, update)

        work = work_status(
            session,
            [job.id],
            unreachable=False,
            halts=HALTS,
            slots=SLOTS,
            estimates=ESTIMATES,
            uses=container.session_uses(),
        )[job.id]

        assert work.stopped_cause == StopCause.STORE_UPDATE
        assert work.stopped_at == job.stopped_at
        assert work.stopped_by is not None and work.stopped_by.kind == "agent"
        assert (work.retried is not None) is lifted

    def test_a_job_pilot_stopped_outside_an_update_or_at_a_finish_names_no_cause(
        self, container: ServiceContainer, session: DbSession
    ) -> None:
        project = _make(container)
        before = stopped_job(container, session, project, datetime.now(UTC))
        update = hold(session)
        finished = stopped_job(container, session, project, datetime.now(UTC))
        line = session.get_one(Item, finished.id)
        line.done_at, line.done_cause_code = finished.stopped_at, "finished"
        lift(session, update)
        after = stopped_job(container, session, project, datetime.now(UTC))

        found = work_status(
            session,
            [before.id, finished.id, after.id],
            unreachable=False,
            halts=HALTS,
            slots=SLOTS,
            estimates=ESTIMATES,
            uses=container.session_uses(),
        )

        assert [found[job.id].stopped_cause for job in (before, finished, after)] == [
            None,
            None,
            None,
        ]

    @pytest.mark.parametrize(
        ("week", "five_hour", "paused", "reason"),
        [
            (0.95, 0.1, False, HeldReason.WEEK_HALT),
            (0.5, 0.8, False, HeldReason.FIVE_HOUR_HALT),
            (0.95, 0.8, True, HeldReason.WEEK_HALT),
            (0.5, 0.1, True, HeldReason.PAUSED),
            (0.5, 0.1, False, None),
        ],
        ids=["the week's", "the five-hour", "a halt and the pause", "paused", "none"],
    )
    def test_one_ended_under_a_halt_or_the_pause_says_what_holds_its_nudge_now(
        self,
        container: ServiceContainer,
        session: DbSession,
        environment: Environment,
        week: float,
        five_hour: float,
        paused: bool,
        reason: HeldReason | None,
    ) -> None:
        """Decision 66 keeps no cause: read at display as a held start's
        halt and pause are, the halt first; neither the outage nor the slot
        holds a nudge, the gate's to hold once it is sent."""
        project = _make(container)
        project.paused = paused
        halted = _halted_end(session, project, environment)
        _usage(session, week=week, five_hour=five_hour)

        work = work_status(
            session,
            [halted.id],
            unreachable=True,
            halts=HALTS,
            slots=SLOTS,
            estimates=ESTIMATES,
            uses=container.session_uses(),
        )[halted.id]

        assert (work.state, work.nudge_owed) == (SessionState.IDLE, True)
        assert work.held_reason == reason
        assert work.held_running is None
        assert (work.stopped_at, work.stopped_cause) == (None, None)

    def _limit_wait(
        self, container: ServiceContainer, session: DbSession, halted: Item
    ) -> tuple[HeldReason | None, LimitWaitSchema | None]:
        """What holds its nudge, and what it waits for by the clock."""
        work = work_status(
            session,
            [halted.id],
            unreachable=False,
            halts=HALTS,
            slots=SLOTS,
            estimates=ESTIMATES,
            uses=container.session_uses(),
        )[halted.id]
        assert (work.state, work.nudge_owed) == (SessionState.IDLE, True)
        return work.held_reason, work.limit_wait

    def test_one_a_usage_limit_cut_off_says_the_reset_it_waits_for(
        self,
        container: ServiceContainer,
        session: DbSession,
        environment: Environment,
    ) -> None:
        project = _make(container)
        reset = datetime.now(UTC).replace(second=0, microsecond=0) + timedelta(hours=5)
        halted = _halted_end(session, project, environment, _at_a_limit(reset))

        assert self._limit_wait(container, session, halted) == (
            None,
            LimitWaitSchema(kind=LimitWait.RESET, at=reset),
        )

    def test_one_whose_limit_gave_no_reset_says_when_it_is_tried_again(
        self,
        container: ServiceContainer,
        session: DbSession,
        environment: Environment,
    ) -> None:
        project = _make(container)
        halted = _halted_end(session, project, environment, _at_a_limit(None))
        ended_at = session.get_one(models.Session, halted.id).nudge_owed_at
        assert ended_at is not None

        assert self._limit_wait(container, session, halted) == (
            None,
            LimitWaitSchema(kind=LimitWait.RETRY, at=ended_at + timedelta(hours=1)),
        )

    @pytest.mark.parametrize(
        ("paused", "week", "reason"),
        [
            (True, 0.5, HeldReason.PAUSED),
            (False, 0.95, HeldReason.WEEK_HALT),
        ],
        ids=["the pause", "a halt"],
    )
    def test_a_halt_or_a_pause_since_is_what_it_says_instead(
        self,
        container: ServiceContainer,
        session: DbSession,
        environment: Environment,
        paused: bool,
        week: float,
        reason: HeldReason,
    ) -> None:
        project = _make(container)
        halted = _halted_end(session, project, environment, _at_a_limit(None))
        project.paused = paused
        _usage(session, week=week, five_hour=0.1)

        assert self._limit_wait(container, session, halted) == (reason, None)

    def test_a_reset_that_has_passed_is_waited_for_no_more(
        self,
        container: ServiceContainer,
        session: DbSession,
        environment: Environment,
    ) -> None:
        """Its nudge is due."""
        project = _make(container)
        passed = datetime.now(UTC) - timedelta(minutes=5)
        halted = _halted_end(session, project, environment, _at_a_limit(passed))

        assert self._limit_wait(container, session, halted) == (None, None)

    def test_one_that_names_no_limit_and_waits_its_hour_says_none(
        self,
        container: ServiceContainer,
        session: DbSession,
        environment: Environment,
    ) -> None:
        """Its nudge's own turn ended on the line again (D381): it reads as
        one whose nudge is due."""
        project = _make(container)
        halted = _halted_end(session, project, environment)
        turn = session.scalars(select(Turn).where(Turn.session_id == halted.id)).one()
        turn.cause_code = TurnCause.NUDGE
        session.flush()

        assert clock_wait(
            session, session.get_one(models.Session, halted.id), HALTS
        ) == ClockWait(turn.ended_at + timedelta(hours=1), None)
        assert self._limit_wait(container, session, halted) == (None, None)

    def test_only_a_nudge_owed_marks_a_work_item(
        self,
        container: ServiceContainer,
        session: DbSession,
        environment: Environment,
    ) -> None:
        """A done run's idle Session and a stop no halt made owe none; the
        hard stop's does."""
        project = _make(container)
        project.paused = True
        done = _work(
            session,
            project,
            environment,
            SessionState.IDLE,
            done_at=datetime.now(UTC),
            done_cause_code="turn_ended",
        )
        hard_stopped = _hard_stopped(session, project, environment)
        _usage(session, week=0.95, five_hour=0.1)

        found = work_status(
            session,
            [done.id, hard_stopped.id],
            unreachable=False,
            halts=HALTS,
            slots=SLOTS,
            estimates=ESTIMATES,
            uses=container.session_uses(),
        )

        assert (found[done.id].nudge_owed, found[done.id].held_reason) == (
            False,
            None,
        )
        assert (
            found[hard_stopped.id].nudge_owed,
            found[hard_stopped.id].held_reason,
        ) == (True, None)

    @pytest.mark.parametrize("paused", [False, True], ids=["halted", "paused"])
    def test_one_finish_closed_while_its_nudge_was_owed_owes_none(
        self,
        container: ServiceContainer,
        session: DbSession,
        environment: Environment,
        paused: bool,
    ) -> None:
        """Its nudge never goes to a done item: its done line stands for it,
        as for any run done."""
        project = _make(container)
        project.paused = paused
        halted = _halted_end(session, project, environment)
        person = session.scalars(select(User).where(User.handle == "ada")).one()
        container.record_service().close_unanswered(project, person, datetime.now(UTC))
        _usage(session, week=0.95, five_hour=0.1)

        work = work_status(
            session,
            [halted.id],
            unreachable=False,
            halts=HALTS,
            slots=SLOTS,
            estimates=ESTIMATES,
            uses=container.session_uses(),
        )[halted.id]

        assert (work.state, work.nudge_owed, work.held_reason) == (
            SessionState.IDLE,
            False,
            None,
        )

    def test_the_service_reads_one_work_item(
        self,
        container: ServiceContainer,
        session: DbSession,
        environment: Environment,
        controller_outage: ControllerOutage,
    ) -> None:
        project = _make(container)
        held = _work(session, project, environment, SessionState.HELD)
        controller_outage.call_unanswered()

        work = container.timeline_service().work(held.id)

        assert (work.state, work.held_reason) == (
            SessionState.HELD,
            HeldReason.CONTROLLER_UNREACHABLE,
        )

    def test_the_service_finds_no_work_item_of_another_kind(
        self,
        container: ServiceContainer,
        session: DbSession,
        environment: Environment,
    ) -> None:
        project = _make(container)
        run = _run(session, project, environment, SessionState.RUNNING)

        with pytest.raises(RecordNotFoundException):
            container.timeline_service().work(run.id)

    def test_the_timeline_reads_the_outage_as_it_stands(
        self,
        container: ServiceContainer,
        session: DbSession,
        environment: Environment,
        controller_outage: ControllerOutage,
    ) -> None:
        project = _make(container)
        _work(session, project, environment, SessionState.HELD)
        controller_outage.call_unanswered()

        _opening, item = container.timeline_service().timeline(project.id).items

        assert item.work is not None
        assert item.work.held_reason == HeldReason.CONTROLLER_UNREACHABLE
