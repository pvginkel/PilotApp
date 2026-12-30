"""How a work item stands now, as the record has it after each of the things
that bring it there: its start, a Stop, a halt, an end of its turn."""

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy.orm import Session as DbSession

from app import models
from app.models import Environment, Hold, Item, Project, User
from app.models.reference import SessionState, TransitionKind
from app.services.container import ServiceContainer
from app.services.relay_service import CONTINUE
from app.services.session_start_service import SessionStartService
from app.services.supervisor import LoopHandle
from app.services.work_now import Why, WorkNow, WorkState
from app.services.working_on_reading import Reading
from app.utils.after_commit import clear_after_commit_callbacks
from tests.services.session_start.support import (
    _job,
    _project_named,
    _read,
    _Recording,
    _release,
    _run,
    _start,
    _turns,
    _usage,
)
from tests.services.session_start.support_runs import (
    _failed_before_its_first_line,
    _halted_end,
    _hard_stop,
    _named,
    _nudge,
    _queued_job,
    _running,
    _stopped_item,
    _transition,
    _turn_ends,
    _walled_end,
)
from tests.services.timeline import support as rows
from tests.support.store_updates import hold as hold_the_store
from tests.support.store_updates import stopped_job

pytestmark = pytest.mark.usefixtures("store")

DONE = datetime(2026, 11, 2, 9, 0, tzinfo=UTC)

CREATED = DONE - timedelta(hours=2)


def _now(container: ServiceContainer, run: models.Session | Item) -> WorkNow:
    db = container.db_session()
    return container.work_now_service().of([run.id], Reading(db))[run.id]


def _said(now: WorkNow) -> tuple[WorkState, str | None, bool]:
    """Its state, its why's code, and whether Pilot carries it on by itself."""
    return now.state, None if now.why is None else now.why.code, now.carried_on


def _hold(db: DbSession, run: models.Session) -> Hold:
    """The Session's open Hold."""
    return db.query(Hold).filter_by(session_id=run.id, ended_at=None).one()


class TestEveryState:
    """No state that a Session can have is without its answer, its item open or
    done."""

    @pytest.mark.parametrize(
        ("state", "nudge_owed", "said", "carried_on"),
        [
            (SessionState.HELD, False, WorkState.QUEUED, False),
            (SessionState.STARTING, False, WorkState.RUNNING, False),
            (SessionState.RUNNING, False, WorkState.RUNNING, False),
            # Between two of its turns.
            (SessionState.IDLE, False, WorkState.RUNNING, False),
            (SessionState.IDLE, True, WorkState.HELD, True),
            (SessionState.STOPPED, False, WorkState.STOPPED, False),
            (SessionState.STOPPED, True, WorkState.STOPPED, True),
            (SessionState.FAILED, False, WorkState.FAILED, False),
            (SessionState.FAILED, True, WorkState.FAILED, True),
            (SessionState.ENDED, False, WorkState.DONE, False),
        ],
    )
    def test_its_item_open(
        self,
        container: ServiceContainer,
        session: DbSession,
        project: Project,
        environment: Environment,
        state: SessionState,
        nudge_owed: bool,
        said: WorkState,
        carried_on: bool,
    ) -> None:
        work = rows._work(session, project, environment, state)
        run = session.get_one(models.Session, work.id)
        rows._turn(session, run, 1, "It broke." if said is WorkState.FAILED else None)
        run.nudge_owed_at = DONE if nudge_owed else None
        session.flush()

        now = _now(container, work)

        assert (now.state, now.carried_on) == (said, carried_on)
        always = (WorkState.HELD, WorkState.STOPPED, WorkState.FAILED)
        assert (now.why is not None) == (said in always)

    @pytest.mark.parametrize("state", list(SessionState))
    @pytest.mark.parametrize("cause", ["turn_ended", "cancelled", "finished"])
    def test_its_item_done(
        self,
        container: ServiceContainer,
        session: DbSession,
        project: Project,
        environment: Environment,
        person: User,
        state: SessionState,
        cause: str,
    ) -> None:
        work = rows._work(
            session,
            project,
            environment,
            state,
            done_at=DONE,
            done_cause_code=cause,
            done_by_user_id=person.id,
        )
        run = session.get_one(models.Session, work.id)
        rows._turn(session, run, 1)
        run.nudge_owed_at = DONE
        session.flush()

        now = _now(container, work)

        assert (now.state, now.since, now.carried_on) == (WorkState.DONE, DONE, False)
        assert now.why == Why(cause, by="ada")

    @pytest.mark.parametrize(
        ("state", "moments", "since"),
        [
            (SessionState.HELD, {"turn_started_at": 5}, 5),
            (SessionState.STARTING, {"turn_started_at": 5}, 5),
            # Its session is up, and its turn is about to go out.
            (SessionState.STARTING, {"turn_started_at": 5, "started_at": 6}, 6),
            # The run before its Resume began then.
            (SessionState.STARTING, {"started_at": 1, "turn_started_at": 5}, 5),
            (SessionState.RUNNING, {"started_at": 1, "turn_started_at": 5}, 1),
            (SessionState.IDLE, {"started_at": 1, "turn_ended_at": 5}, 1),
            (SessionState.STOPPED, {"stopped_at": 5, "turn_ended_at": 6}, 5),
            (SessionState.FAILED, {"started_at": 1, "turn_ended_at": 5}, 5),
            (SessionState.ENDED, {"turn_ended_at": 5, "ended_at": 6}, 6),
        ],
    )
    def test_since_when(
        self,
        container: ServiceContainer,
        session: DbSession,
        project: Project,
        environment: Environment,
        state: SessionState,
        moments: dict[str, int],
        since: int,
    ) -> None:
        work = rows._work(session, project, environment, state)
        run = session.get_one(models.Session, work.id)
        run.created_at = CREATED
        for name, minutes in moments.items():
            setattr(run, name, CREATED + timedelta(minutes=minutes))
        session.flush()

        assert _now(container, work).since == CREATED + timedelta(minutes=since)

    @pytest.mark.parametrize("state", list(SessionState))
    def test_one_that_was_made_with_no_moment_of_its_own(
        self,
        container: ServiceContainer,
        session: DbSession,
        project: Project,
        environment: Environment,
        state: SessionState,
    ) -> None:
        """As a testing route makes one."""
        work = rows._work(session, project, environment, state)
        session.get_one(models.Session, work.id).created_at = CREATED
        session.flush()

        assert _now(container, work).since == CREATED


class TestManyAtOnce:
    def test_each_by_its_id_and_no_other_item(
        self,
        container: ServiceContainer,
        session: DbSession,
        project: Project,
        environment: Environment,
        person: User,
    ) -> None:
        other = _project_named(session, person, "harbour")
        runs = rows._work(session, project, environment, SessionState.RUNNING)
        done = rows._work(
            session,
            other,
            environment,
            SessionState.IDLE,
            done_at=DONE,
            done_cause_code="turn_ended",
        )
        wait = rows._wait(session, project, session.get_one(models.Session, runs.id))

        now = container.work_now_service().of(
            [done.id, wait.id, runs.id, uuid.uuid4()], Reading(session)
        )

        assert {each: (stands.state, stands.link) for each, stands in now.items()} == {
            runs.id: (
                WorkState.RUNNING,
                "http://localhost:3500/projects/camp/items/1-build-the-camp",
            ),
            done.id: (
                WorkState.DONE,
                "http://localhost:3500/projects/harbour/items/1-build-the-camp",
            ),
        }
        assert container.work_now_service().of([], Reading(session)) == {}


class TestAStart:
    def test_one_that_waits_for_a_slot_says_how_many_run(
        self,
        container: ServiceContainer,
        starts: SessionStartService,
        session: DbSession,
        project: Project,
    ) -> None:
        for _ in range(3):
            _start(starts, session, project)

        run = _start(starts, session, project)

        now = _now(container, run)
        assert (now.state, now.why) == (WorkState.QUEUED, Why("slot", running=3))
        assert now.since == _hold(session, run).started_at

    def test_one_that_waits_behind_another_job(
        self,
        container: ServiceContainer,
        starts: SessionStartService,
        session: DbSession,
        project: Project,
        store: Environment,
    ) -> None:
        _job(container, session, project, store, SessionState.RUNNING)

        run = _queued_job(container, session, project)
        starts.start_brain(session, run, "place the job")

        now = _now(container, run)
        assert _said(now) == (WorkState.QUEUED, "queue", False)
        assert now.since == _hold(session, run).started_at

    def test_one_that_waits_for_another_run_on_its_conversation(
        self,
        container: ServiceContainer,
        session: DbSession,
        project: Project,
        environment: Environment,
    ) -> None:
        for state in (SessionState.RUNNING, SessionState.HELD):
            work = rows._work(session, project, environment, state)
            session.get_one(models.Session, work.id).conversation_id = "conv-1"
        session.flush()

        assert _said(_now(container, work)) == (WorkState.QUEUED, "conversation", False)

    @pytest.mark.parametrize(
        ("week", "five_hour", "why"),
        [(0.95, 0.1, "week_halt"), (0.5, 0.8, "five_hour_halt")],
    )
    def test_one_that_a_usage_halt_holds_names_it(
        self,
        container: ServiceContainer,
        starts: SessionStartService,
        session: DbSession,
        project: Project,
        week: float,
        five_hour: float,
        why: str,
    ) -> None:
        _usage(session, week=week, five_hour=five_hour)

        run = _start(starts, session, project)

        now = _now(container, run)
        assert (now.state, now.why) == (WorkState.HELD, Why(why))
        assert now.status.limit_wait is None

    def test_one_that_a_pause_holds(
        self,
        container: ServiceContainer,
        starts: SessionStartService,
        session: DbSession,
        project: Project,
        person: User,
    ) -> None:
        _transition(session, project, person, TransitionKind.PAUSED)

        run = _start(starts, session, project)

        now = _now(container, run)
        assert _said(now) == (WorkState.HELD, "paused", False)
        assert now.since == _hold(session, run).started_at

    def test_one_that_an_outage_holds_and_once_it_is_let_go_before_it_begins(
        self,
        container: ServiceContainer,
        starts: SessionStartService,
        session: DbSession,
        project: Project,
    ) -> None:
        container.controller_outage().call_unanswered()
        run = _start(starts, session, project)
        assert _said(_now(container, run)) == (
            WorkState.HELD,
            "controller_unreachable",
            False,
        )

        container.controller_outage().probe_answered()

        now = _now(container, run)
        assert _said(now) == (WorkState.QUEUED, None, False)
        assert now.since == _hold(session, run).started_at

        _release(starts)

        assert _said(_now(container, _read(session, run.id))) == (
            WorkState.RUNNING,
            None,
            False,
        )

    def test_a_job_that_the_stores_update_holds(
        self,
        container: ServiceContainer,
        starts: SessionStartService,
        session: DbSession,
        project: Project,
    ) -> None:
        hold_the_store(session)

        run = _queued_job(container, session, project)
        starts.start_brain(session, run, "place the job")

        assert _said(_now(container, run)) == (WorkState.HELD, "store_update", False)


class TestAfterAStop:
    def test_a_persons_names_them(
        self,
        container: ServiceContainer,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
    ) -> None:
        run = _stopped_item(starts, fake, session, project, person)

        now = _now(container, run)

        assert (now.state, now.why, now.carried_on) == (
            WorkState.STOPPED,
            Why("stopped_by_person", by="ada"),
            False,
        )
        assert now.since == run.stopped_at

    def test_pilots_by_its_tool(
        self,
        container: ServiceContainer,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        run = _stopped_item(starts, fake, session, project, rows._pilot(session))

        assert _now(container, run).why == Why("stopped_by_pilot", by="agent")

    def test_an_interrupt_made_outside_pilot_is_said_to_be_that(
        self,
        container: ServiceContainer,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        run = _running(starts, session, project)

        _turn_ends(starts, fake, run, "interrupted")

        now = _now(container, _read(session, run.id))
        assert (now.state, now.why, now.carried_on) == (
            WorkState.STOPPED,
            Why("interrupted_outside_pilot"),
            False,
        )
        assert now.since == _turns(session, run.id)[-1].ended_at

    def test_its_environment_gone_under_it_is_the_cause(
        self,
        container: ServiceContainer,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        run = _running(starts, session, project)
        assert run.environment_id is not None
        fake.remove_environment(run.environment_id)

        starts._relays.relay(run.id, LoopHandle(f"relay:{run.id}"))

        now = _now(container, _read(session, run.id))
        assert (now.state, now.why, now.carried_on) == (
            WorkState.STOPPED,
            Why("environment_gone"),
            False,
        )

    def test_a_halts_hard_stop_is_carried_on_and_names_the_halt_while_it_holds(
        self,
        container: ServiceContainer,
        hard_starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        run = _running(hard_starts, session, project)
        _usage(session, week=0.95, five_hour=0.1)

        _hard_stop(hard_starts)

        now = _now(container, _read(session, run.id))
        assert (now.state, now.why, now.carried_on) == (
            WorkState.STOPPED,
            Why("week_halt", by="agent"),
            True,
        )
        assert now.status.limit_wait is None

        _usage(session, week=0.1, five_hour=0.1)

        assert _said(_now(container, run)) == (WorkState.STOPPED, "usage_limit", True)

    def test_a_job_that_the_stores_update_stopped_is_not_carried_on(
        self,
        container: ServiceContainer,
        session: DbSession,
        project: Project,
    ) -> None:
        """The update's lift retries it as another job."""
        update = hold_the_store(session)
        run = stopped_job(container, session, project, update.made_at)

        now = _now(container, run)

        assert (now.state, now.why, now.carried_on) == (
            WorkState.STOPPED,
            Why("store_update", by="agent"),
            False,
        )


class TestAfterAFailure:
    def test_a_start_that_failed_has_the_starts_error(
        self,
        container: ServiceContainer,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        run = _failed_before_its_first_line(starts, fake, session, project)

        now = _now(container, run)

        assert (now.state, now.carried_on) == (WorkState.FAILED, False)
        assert now.why == Why("error", error=run.error)
        assert run.error is not None
        assert now.since == _turns(session, run.id)[-1].ended_at

    def test_a_turn_that_failed_has_the_turns_error(
        self,
        container: ServiceContainer,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        run = _running(starts, session, project)

        _turn_ends(starts, fake, run, "error", "The tests failed.")

        now = _now(container, _read(session, run.id))
        assert (now.state, now.why) == (
            WorkState.FAILED,
            Why("error", error="The tests failed."),
        )

    def test_one_at_the_quota_wall_failed_and_is_carried_on(
        self,
        container: ServiceContainer,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        run = _walled_end(starts, fake, session, project, week=0.95)

        now = _now(container, run)

        assert _said(now) == (WorkState.FAILED, "error", True)
        assert now.why is not None and now.why.error
        assert now.since == run.nudge_owed_at


class TestWhatStoppedHalfway:
    """Work whose turn ended on a `halted:` line: held until Pilot carries it
    on, and never said to run."""

    def _cut_off(
        self,
        starts: SessionStartService,
        fake: _Recording,
        db: DbSession,
        project: Project,
        line: str,
    ) -> models.Session:
        return self._halts(starts, fake, db, _running(starts, db, project), line)

    def _halts(
        self,
        starts: SessionStartService,
        fake: _Recording,
        db: DbSession,
        run: models.Session,
        line: str,
    ) -> models.Session:
        """The turn of `run`, which runs, ends on the line."""
        _named(fake, run)
        _turn_ends(starts, fake, run, "success", f"Two are done.\n\nhalted: {line}")
        clear_after_commit_callbacks()
        return _read(db, run.id)

    def test_at_a_limit_whose_reset_it_named_it_says_until_when(
        self,
        container: ServiceContainer,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        reset = (datetime.now(UTC) + timedelta(hours=2)).replace(microsecond=0)

        run = self._cut_off(
            starts,
            fake,
            session,
            project,
            f"P3 — the account's usage limit, resets {reset.isoformat()}: You've hit it",
        )

        now = _now(container, run)
        assert _said(now) == (WorkState.HELD, "usage_limit", True)
        assert now.since == run.turn_ended_at
        limit = now.status.limit_wait
        assert limit is not None and (limit.kind, limit.at) == ("reset", reset)

    def test_at_a_limit_with_no_reset_it_waits_for_pilots_next_try(
        self,
        container: ServiceContainer,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        run = self._cut_off(
            starts,
            fake,
            session,
            project,
            "P3 — the account's usage limit, no reset time read: You've hit it",
        )

        now = _now(container, run)
        assert run.turn_ended_at is not None
        assert _said(now) == (WorkState.HELD, "usage_limit", True)
        limit = now.status.limit_wait
        assert limit is not None and (limit.kind, limit.at) == (
            "retry",
            run.turn_ended_at + timedelta(hours=1),
        )

    def test_what_held_its_start_before_it_ran_is_not_since_when_it_is_held(
        self,
        container: ServiceContainer,
        slotted: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        first = _running(slotted, session, project)
        run = _start(slotted, session, project)
        slot = _hold(session, run)
        _turn_ends(slotted, fake, first, "success")
        _release(slotted)
        _run(slotted, run)

        run = self._halts(
            slotted,
            fake,
            session,
            _read(session, run.id),
            "P3 — the account's usage limit, no reset time read: You've hit it",
        )

        now = _now(container, run)
        assert _said(now) == (WorkState.HELD, "usage_limit", True)
        assert slot.ended_at is not None and slot.started_at < slot.ended_at
        assert now.since == run.turn_ended_at

    def test_under_a_halt_of_pilots_it_names_the_halt_and_no_time(
        self,
        container: ServiceContainer,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        run = _halted_end(starts, fake, session, project)

        now = _now(container, run)

        assert _said(now) == (WorkState.HELD, "week_halt", True)
        assert now.status.limit_wait is None
        assert now.since == _hold(session, run).started_at

    def test_at_a_pause(
        self,
        container: ServiceContainer,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
    ) -> None:
        run = _running(starts, session, project)
        _named(fake, run)
        _transition(session, project, person, TransitionKind.PAUSED)
        _turn_ends(starts, fake, run, "success", "halted: the project is paused")

        now = _now(container, _read(session, run.id))

        assert _said(now) == (WorkState.HELD, "paused", True)

    def test_with_nothing_that_keeps_it_any_more_it_waits_for_pilot_alone(
        self,
        container: ServiceContainer,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        run = self._cut_off(starts, fake, session, project, "before the third badge")

        now = _now(container, run)

        assert _said(now) == (WorkState.HELD, "waiting_for_pilot", True)
        assert now.status.limit_wait is None
        assert now.since == run.turn_ended_at

    def test_once_it_is_carried_on_it_runs_again_since_then(
        self,
        container: ServiceContainer,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        run = self._cut_off(starts, fake, session, project, "before the third badge")

        _nudge(starts)
        clear_after_commit_callbacks()

        now = _now(container, _read(session, run.id))
        assert _said(now) == (WorkState.RUNNING, None, False)
        nudge = _turns(session, run.id)[-1]
        assert (nudge.seq, now.since) == (2, nudge.started_at)


class TestAfterAResume:
    def test_it_runs_since_its_resume(
        self,
        container: ServiceContainer,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
    ) -> None:
        run = _stopped_item(starts, fake, session, project, person)
        starts.resume(session, run.id)
        clear_after_commit_callbacks()

        starting = _now(container, _read(session, run.id))
        _run(starts, run)
        running = _now(container, _read(session, run.id))

        resume = _turns(session, run.id)[-1]
        assert resume.message == CONTINUE
        assert (starting.state, running.state) == (WorkState.RUNNING,) * 2
        assert starting.since <= running.since == resume.started_at
        assert run.stopped_at is not None and starting.since > run.stopped_at
