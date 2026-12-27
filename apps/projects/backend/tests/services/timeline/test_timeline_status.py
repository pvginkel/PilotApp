"""A work item's status, as its line and head show it, and the time it still takes (F156.8), as the server computes it at the read (F156.12)."""

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy.orm import Session as DbSession

from app import models
from app.models import Environment, Item, User, Work
from app.models.reference import ProgressState, SessionState, WorkTrigger
from app.schemas.pilot_work import ProgressStepRequestSchema, ProgressStepSchema
from app.schemas.timeline_work import (
    EstimateSchema,
    HeldReason,
    LongerThanUsual,
    RetriedSchema,
)
from app.services.container import ServiceContainer
from app.services.pilot_work_service import Worker
from app.services.start_gate import WorkSlots
from app.services.step_estimate import StepEstimates, WorkEstimate
from app.services.timeline_status import work_status
from tests.services.timeline.support import (
    HALTS,
    NOTICE,
    QUESTION,
    REPLIED,
    SLOTS,
    _bear,
    _debriefed,
    _items,
    _job,
    _make,
    _retried,
    _run,
    _work,
)
from tests.support.estimates import ESTIMATES, listed, timed
from tests.support.statements import sent
from tests.support.working_on import Camp


def _worker(work: Item, environment: Environment) -> Worker:
    """The work item's session, as its bearer names it to `pilot-work`."""
    return Worker(work.id, work.project_id, environment.id, work.id)


def _step(
    code: str, label: str, state: ProgressState | None = None, why: str | None = None
) -> ProgressStepRequestSchema:
    return ProgressStepRequestSchema(code=code, label=label, state=state, why=why)


@pytest.mark.usefixtures("person")
class TestWorkStatus:
    def test_only_the_work_items_among_the_ids(
        self,
        container: ServiceContainer,
        session: DbSession,
        environment: Environment,
    ) -> None:
        project = _make(container)
        work = _work(session, project, environment, SessionState.RUNNING)
        no_work = _run(session, project, environment, SessionState.RUNNING)
        notice = _bear(container, project, no_work, "notice", "The site", NOTICE)

        found = work_status(
            session,
            [work.id, no_work.id, notice.id, uuid.uuid4()],
            unreachable=False,
            halts=HALTS,
            slots=SLOTS,
            estimates=ESTIMATES,
            uses=container.session_uses(),
        )

        assert list(found) == [work.id]
        assert found[work.id].state == SessionState.RUNNING

    def test_a_run_whose_turn_ended_on_its_open_documents_waits_on_them(
        self,
        container: ServiceContainer,
        session: DbSession,
        person: User,
    ) -> None:
        """DB 345, 651: the latest run of its conversation, done at its turn's
        end, while a document of that conversation is open, a clarification
        run that is the latest for the first run's documents; not the first
        run once its conversation goes on, nor one closed for good, one with
        no document open, a job, or one of an archived project."""
        camp = Camp(container, session)
        writer = camp.worker(conversation="conversation-1")
        camp.registered(writer, QUESTION)
        camp.ended(writer)
        pass_ = camp.job_after(writer)
        camp.ended(pass_)
        idle = camp.worker(conversation="conversation-2")
        camp.ended(idle)

        def waiting(*runs: models.Session) -> list[bool]:
            found = work_status(
                session,
                [run.id for run in runs],
                unreachable=False,
                halts=HALTS,
                slots=SLOTS,
                estimates=ESTIMATES,
                uses=container.session_uses(),
            )
            return [found[run.id].waiting_on_documents for run in runs]

        assert waiting(writer, pass_, idle) == [True, False, False]

        clarifying = camp.clarification(pass_, writer)
        assert waiting(writer, clarifying) == [False, False]
        camp.ended(clarifying)
        assert waiting(writer, clarifying) == [False, True]

        camp.project.archived = True
        session.flush()
        assert waiting(clarifying) == [False]
        camp.project.archived = False
        session.flush()

        container.record_service().close_work(
            camp.project, clarifying.id, person, "close the run"
        )
        session.flush()
        assert waiting(writer, clarifying) == [False, False]

    def test_no_ids_read_nothing(
        self, container: ServiceContainer, session: DbSession
    ) -> None:
        uses = container.session_uses()
        with sent(session) as each:
            assert (
                work_status(
                    session,
                    [],
                    unreachable=False,
                    halts=HALTS,
                    slots=SLOTS,
                    estimates=ESTIMATES,
                    uses=uses,
                )
                == {}
            )

        assert each.texts == []

    def test_each_work_item_carries_its_own_steps_in_order(
        self,
        container: ServiceContainer,
        session: DbSession,
        environment: Environment,
    ) -> None:
        """F145.1: the list its session published, each step's code, label
        and state, in order; one that published none lists none."""
        project = _make(container)
        first, second, quiet = (
            _work(session, project, environment, SessionState.RUNNING) for _ in range(3)
        )
        publish = container.pilot_work_service().set_progress
        publish(
            _worker(first, environment),
            [
                _step("P1.code", "P1 · code", ProgressState.DONE),
                _step("test", "Test", ProgressState.ACTIVE),
                _step("docs", "Docs"),
            ],
        )
        publish(_worker(second, environment), [_step("write", "Write")])

        found = work_status(
            session,
            [first.id, second.id, quiet.id],
            unreachable=False,
            halts=HALTS,
            slots=SLOTS,
            estimates=ESTIMATES,
            uses=container.session_uses(),
        )

        assert found[first.id].progress == [
            ProgressStepSchema(
                code="P1.code", label="P1 · code", state=ProgressState.DONE, why=None
            ),
            ProgressStepSchema(
                code="test", label="Test", state=ProgressState.ACTIVE, why=None
            ),
            ProgressStepSchema(
                code="docs", label="Docs", state=ProgressState.PENDING, why=None
            ),
        ]
        assert found[second.id].progress == [
            ProgressStepSchema(
                code="write", label="Write", state=ProgressState.PENDING, why=None
            )
        ]
        assert found[quiet.id].progress == []

    def test_a_steps_why_is_carried_as_the_last_call_gave_it(
        self,
        container: ServiceContainer,
        session: DbSession,
        environment: Environment,
    ) -> None:
        """F145.1, DB 327: under its label; a step given without one has none,
        and a call that leaves it out takes it away."""
        project = _make(container)
        work = _work(session, project, environment, SessionState.RUNNING)
        publish = container.pilot_work_service().set_progress
        why = "The reviewer found the downgrade left the column"
        publish(
            _worker(work, environment),
            [
                _step("P1.code", "P1 · code", ProgressState.DONE),
                _step("P1.code-2", "P1 · code 2", ProgressState.ACTIVE, why),
            ],
        )

        timeline = container.timeline_service()
        assert timeline.work(work.id).progress == [
            ProgressStepSchema(
                code="P1.code", label="P1 · code", state=ProgressState.DONE, why=None
            ),
            ProgressStepSchema(
                code="P1.code-2",
                label="P1 · code 2",
                state=ProgressState.ACTIVE,
                why=why,
            ),
        ]

        publish(_worker(work, environment), [_step("P1.code-2", "P1 · code 2")])

        assert [step.why for step in timeline.work(work.id).progress] == [None]

    def test_a_done_work_item_says_whether_its_session_gave_its_debrief(
        self,
        container: ServiceContainer,
        session: DbSession,
        environment: Environment,
    ) -> None:
        """F26.6, DB 329: from the turn's end, never while it is open; a run
        that gave none and a job say no."""
        project = _make(container)
        running = _work(session, project, environment, SessionState.RUNNING)
        _debriefed(session, running, {"section": "Test", "role": "test-agent"})
        done = _work(session, project, environment, SessionState.IDLE)
        _debriefed(session, done, {"section": "Test", "role": "test-agent"})
        quiet = _work(session, project, environment, SessionState.IDLE)
        job = _job(session, project, environment, SessionState.IDLE)
        for each in (done, quiet, job):
            container.record_service().work_done(each.id, REPLIED)

        found = work_status(
            session,
            [running.id, done.id, quiet.id, job.id],
            unreachable=False,
            halts=HALTS,
            slots=SLOTS,
            estimates=ESTIMATES,
            uses=container.session_uses(),
        )

        assert {item_id: each.debriefed for item_id, each in found.items()} == {
            running.id: False,
            done.id: True,
            quiet.id: False,
            job.id: False,
        }

    def test_a_list_emptied_lists_none(
        self,
        container: ServiceContainer,
        session: DbSession,
        environment: Environment,
    ) -> None:
        project = _make(container)
        work = _work(session, project, environment, SessionState.RUNNING)
        publish = container.pilot_work_service().set_progress
        publish(_worker(work, environment), [_step("test", "Test")])

        publish(_worker(work, environment), [])

        assert container.timeline_service().work(work.id).progress == []

    def test_a_retried_job_names_the_job_its_retry_placed_and_the_press(
        self,
        container: ServiceContainer,
        session: DbSession,
        environment: Environment,
    ) -> None:
        """D2, the ruling on Q3: its line says it was retried, by which job;
        the retry's line is not retried."""
        project = _make(container)
        failed = _job(session, project, environment, SessionState.FAILED)
        pressed = datetime(2026, 10, 28, 9, 30, tzinfo=UTC)
        retry = _job(session, project, environment, SessionState.HELD, pressed)
        _retried(session, failed, retry)

        found = work_status(
            session,
            [failed.id, retry.id],
            unreachable=False,
            halts=HALTS,
            slots=SLOTS,
            estimates=ESTIMATES,
            uses=container.session_uses(),
        )

        assert found[failed.id].retried == RetriedSchema(id=retry.id, at=pressed)
        assert found[failed.id].state is SessionState.FAILED
        assert found[retry.id].retried is None

    def test_the_setup_and_its_retry_are_the_setup_and_no_other_job_or_run_is(
        self,
        container: ServiceContainer,
        session: DbSession,
        environment: Environment,
    ) -> None:
        """F49, F59.1: the setup keeps a line of its own, a Retry of it
        taking its trigger; every other job shows on the item it follows
        from."""
        project = _make(container)
        failed = _job(session, project, environment, SessionState.FAILED)
        retry = _job(session, project, environment, SessionState.HELD)
        _retried(session, failed, retry)
        bearer = _run(session, project, environment, SessionState.RUNNING)
        notice = _bear(container, project, bearer, "notice", "The site", NOTICE)
        after = _job(session, project, environment, SessionState.RUNNING)
        placed = session.get_one(Work, after.id)
        placed.trigger_code = WorkTrigger.ITEM_DONE
        placed.trigger_item_id = notice.id
        session.flush()
        worker = _work(session, project, environment, SessionState.RUNNING)

        found = work_status(
            session,
            [failed.id, retry.id, after.id, worker.id],
            unreachable=False,
            halts=HALTS,
            slots=SLOTS,
            estimates=ESTIMATES,
            uses=container.session_uses(),
        )

        assert [found[each.id].setup for each in (failed, retry, after, worker)] == [
            True,
            True,
            False,
            False,
        ]

    @pytest.mark.parametrize(
        "state", [SessionState.HELD, SessionState.STOPPED, SessionState.FAILED]
    )
    def test_one_whose_start_provided_no_environment_yet_has_none(
        self,
        container: ServiceContainer,
        session: DbSession,
        environment: Environment,
        state: SessionState,
    ) -> None:
        """Held before its take, stopped there, or failed on a refused create
        (DB 107)."""
        project = _make(container)
        placed = _work(session, project, None, state)
        running = _work(session, project, environment, SessionState.RUNNING)

        found = work_status(
            session,
            [placed.id, running.id],
            unreachable=False,
            halts=HALTS,
            slots=SLOTS,
            estimates=ESTIMATES,
            uses=container.session_uses(),
        )

        assert found[placed.id].state == state
        assert found[placed.id].environment is None
        assert found[running.id].environment is not None

    def test_the_env_chip_names_the_environment_as_its_row_stands(
        self,
        container: ServiceContainer,
        session: DbSession,
        environment: Environment,
    ) -> None:
        project = _make(container)
        idle = _work(session, project, environment, SessionState.IDLE)
        environment.name = environment.id
        session.flush()

        found = work_status(
            session,
            [idle.id],
            unreachable=False,
            halts=HALTS,
            slots=SLOTS,
            estimates=ESTIMATES,
            uses=container.session_uses(),
        )[idle.id]

        assert found.environment is not None
        assert (found.environment.id, found.environment.name) == (
            environment.id,
            environment.id,
        )

    @pytest.mark.parametrize(
        ("work_max", "project_max", "running"),
        [
            # Across every project, or the project's own.
            (2, 3, 2),
            (3, 1, 1),
        ],
    )
    def test_a_held_one_waiting_for_a_slot_counts_the_work_items_that_fill_it(
        self,
        container: ServiceContainer,
        session: DbSession,
        environment: Environment,
        work_max: int,
        project_max: int,
        running: int,
    ) -> None:
        """F143.4: "Waiting for a slot · N running"."""
        project = _make(container)
        _work(session, project, environment, SessionState.RUNNING)
        _work(
            session, _make(container, name="Site"), environment, SessionState.STARTING
        )
        held = _work(session, project, environment, SessionState.HELD)

        found = work_status(
            session,
            [held.id],
            unreachable=False,
            halts=HALTS,
            slots=WorkSlots(work_max=work_max, project_max=project_max),
            estimates=ESTIMATES,
            uses=container.session_uses(),
        )[held.id]

        assert (found.held_reason, found.held_running) == (HeldReason.SLOT, running)

    @pytest.mark.parametrize(
        ("paused", "unreachable", "reason"),
        [
            (True, False, HeldReason.PAUSED),
            (False, True, HeldReason.CONTROLLER_UNREACHABLE),
            (True, True, HeldReason.PAUSED),
            # The gate open, its release on the way.
            (False, False, None),
        ],
    )
    def test_a_held_one_says_why_the_gate_holds_it_as_it_reads_now(
        self,
        container: ServiceContainer,
        session: DbSession,
        environment: Environment,
        paused: bool,
        unreachable: bool,
        reason: HeldReason | None,
    ) -> None:
        project = _make(container)
        project.paused = paused
        held = _work(session, project, environment, SessionState.HELD)
        running = _work(session, project, environment, SessionState.RUNNING)

        found = work_status(
            session,
            [held.id, running.id],
            unreachable=unreachable,
            halts=HALTS,
            slots=SLOTS,
            estimates=ESTIMATES,
            uses=container.session_uses(),
        )

        assert found[held.id].held_reason == reason
        assert found[held.id].held_running is None
        assert found[running.id].held_reason is None


def _began(session: DbSession, work: Item, minutes: float) -> None:
    """The work item's run began `minutes` ago."""
    run = session.get_one(models.Session, work.id)
    run.started_at = datetime.now(UTC) - timedelta(minutes=minutes)
    session.flush()


class _Asked(StepEstimates):
    """The estimate under the settings' defaults, which keeps the work items
    each read asks it for."""

    def __init__(self) -> None:
        super().__init__(window=20, running=60, slow_factor=1.6)
        self.asked: list[list[uuid.UUID]] = []

    def of(
        self, db: DbSession, work_ids: Any, now: datetime
    ) -> dict[uuid.UUID, WorkEstimate]:
        self.asked.append(list(work_ids))
        return super().of(db, work_ids, now)


@pytest.mark.usefixtures("person")
class TestWorkStatusEstimate:
    """A work item's status carries the time it still takes (F156.8), as the
    server computes it at the read (F156.12)."""

    def test_one_that_runs_has_the_time_it_still_takes(
        self,
        container: ServiceContainer,
        session: DbSession,
        environment: Environment,
    ) -> None:
        """A step that has run 5 of its kind's 20 minutes, and one not begun:
        15 and 20; its run has taken the ten timings of 20 minutes it holds,
        the kind's history here, and the step's 5, whatever its Session's
        clock says."""
        project = _make(container)
        work = _work(session, project, environment, SessionState.RUNNING)
        _began(session, work, 73)
        timed(session, work.id, "code-writer", 20)
        listed(session, work.id, "code-writer", running=5, pending=1)

        estimate = work_status(
            session,
            [work.id],
            unreachable=False,
            halts=HALTS,
            slots=SLOTS,
            estimates=ESTIMATES,
            uses=container.session_uses(),
        )[work.id].estimate

        assert estimate is not None
        assert (estimate.minutes, estimate.longer_than_usual, estimate.kind) == (
            35,
            None,
            "code-writer",
        )
        assert 205 * 60 <= estimate.ran_seconds < 206 * 60

    @pytest.mark.parametrize(
        ("ran", "marked", "priced", "shown"),
        [
            (5, True, True, (15, LongerThanUsual.MARKED, True)),
            (30, None, True, (None, LongerThanUsual.OUTRUN, False)),
            (30, True, True, (None, LongerThanUsual.OUTRUN, True)),
            (5, True, False, (None, LongerThanUsual.MARKED, True)),
        ],
    )
    def test_the_alerts_three_forms(
        self,
        container: ServiceContainer,
        session: DbSession,
        environment: Environment,
        ran: int,
        marked: bool | None,
        priced: bool,
        shown: tuple[int | None, LongerThanUsual, bool],
    ) -> None:
        """F156.7: a marked step keeps its time left; one that has outrun its
        kind's every timing has none, marked or not; a marked one with no
        estimate stands alone. F156.14: a marked one's sentence says its run
        marks it, outrun or not."""
        project = _make(container)
        work = _work(session, project, environment, SessionState.RUNNING)
        if priced:
            timed(session, work.id, "code-writer", 20)
        listed(session, work.id, "code-writer", running=ran, marked=marked)

        estimate = work_status(
            session,
            [work.id],
            unreachable=False,
            halts=HALTS,
            slots=SLOTS,
            estimates=ESTIMATES,
            uses=container.session_uses(),
        )[work.id].estimate

        assert estimate is not None
        assert (estimate.minutes, estimate.longer_than_usual, estimate.marked) == shown

    def test_one_with_no_estimate_has_none(
        self,
        container: ServiceContainer,
        session: DbSession,
        environment: Environment,
    ) -> None:
        """F156.6: its kind has no timing yet, and nothing stands in the
        estimate's place."""
        project = _make(container)
        work = _work(session, project, environment, SessionState.RUNNING)
        listed(session, work.id, "code-writer", running=5, pending=1)

        found = work_status(
            session,
            [work.id],
            unreachable=False,
            halts=HALTS,
            slots=SLOTS,
            estimates=ESTIMATES,
            uses=container.session_uses(),
        )

        assert found[work.id].estimate is None

    def test_the_estimate_is_read_for_those_that_run_alone(
        self,
        container: ServiceContainer,
        session: DbSession,
        environment: Environment,
    ) -> None:
        project = _make(container)
        works = {
            state: _work(session, project, environment, state)
            for state in (
                SessionState.HELD,
                SessionState.RUNNING,
                SessionState.IDLE,
                SessionState.STOPPED,
                SessionState.ENDED,
            )
        }
        timed(session, works[SessionState.ENDED].id, "code-writer", 20)
        for work in works.values():
            listed(session, work.id, "code-writer", pending=1)
        asked = _Asked()

        found = work_status(
            session,
            [work.id for work in works.values()],
            unreachable=False,
            halts=HALTS,
            slots=SLOTS,
            estimates=asked,
            uses=container.session_uses(),
        )

        assert asked.asked == [[works[SessionState.RUNNING].id]]
        assert {
            state: found[work.id].estimate is not None for state, work in works.items()
        } == {state: state is SessionState.RUNNING for state in works}

    def test_no_work_item_that_runs_reads_no_estimate(
        self,
        container: ServiceContainer,
        session: DbSession,
        environment: Environment,
    ) -> None:
        project = _make(container)
        idle = _work(session, project, environment, SessionState.IDLE)
        timed(session, idle.id, "code-writer", 20)
        listed(session, idle.id, "code-writer", pending=1)

        with sent(session) as each:
            work_status(
                session,
                [idle.id],
                unreachable=False,
                halts=HALTS,
                slots=SLOTS,
                estimates=ESTIMATES,
                uses=container.session_uses(),
            )

        assert [text for text in each.texts if "step_timings" in text] == []

    def test_a_long_list_and_a_long_history_cost_a_read_no_more_statements(
        self,
        container: ServiceContainer,
        session: DbSession,
        environment: Environment,
    ) -> None:
        """The status rides `work_moved`, which the relay sends on most
        records it writes: a work item placed in a repo adds the estimate's
        one statement, whatever its list and its kind's history."""
        project = _make(container)
        short = _work(session, project, environment, SessionState.RUNNING)
        timed(session, short.id, "code-writer", 20, count=5)
        listed(session, short.id, "code-writer", running=5)
        long = _work(session, project, environment, SessionState.RUNNING)
        timed(session, long.id, "code-reviewer", 20, count=300)
        listed(session, long.id, "code-reviewer", running=5, pending=99)
        idle = _work(session, project, environment, SessionState.IDLE)
        for work in (short, long, idle):
            session.get_one(Work, work.id).repo = "example/Camp"
        session.flush()

        def statements(work: Item) -> int:
            with sent(session) as each:
                found = work_status(
                    session,
                    [work.id],
                    unreachable=False,
                    halts=HALTS,
                    slots=SLOTS,
                    estimates=ESTIMATES,
                    uses=container.session_uses(),
                )
            assert (found[work.id].estimate is None) == (work is idle)
            return len(each.texts)

        assert statements(short) == statements(long) == statements(idle) + 1

    def test_a_timelines_work_item_carries_it_under_the_settings(
        self,
        container: ServiceContainer,
        session: DbSession,
        environment: Environment,
    ) -> None:
        project = _make(container)
        work = _work(session, project, environment, SessionState.RUNNING)
        timed(session, work.id, "code-writer", 20)
        listed(session, work.id, "code-writer", pending=2)

        _opening, entry = _items(container, project)

        # Its run has taken the ten timings of 20 minutes it holds, the
        # kind's history here; with no turn it has no start, and no row.
        assert entry["work"]["estimate"] == {
            "minutes": 40,
            "longer_than_usual": None,
            "marked": False,
            "kind": None,
            "ran_seconds": 200 * 60,
            "step_figures": [],
            "run_figures": None,
        }
        assert container.timeline_service().work(work.id).estimate == EstimateSchema(
            minutes=40,
            longer_than_usual=None,
            marked=False,
            kind=None,
            ran_seconds=200 * 60,
            step_figures=[],
            run_figures=None,
        )
