"""The conversation of a run whose documents are all closed continued as a new
work item (decision 44; F26.7, F65; DB 241), and the close for good of a work
item whose turn ended while a document of that conversation is open (DB 345,
347 to 349, 651)."""

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from dependency_injector import providers
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app import models
from app.exceptions import InvalidOperationException
from app.models import (
    ClarificationRun,
    Document,
    Item,
    ProgressStep,
    Project,
    User,
    Work,
)
from app.models.reference import ProgressState, SessionState, TurnCause
from app.schemas.pilot_work import ProgressStepSchema
from app.schemas.timeline_work import HeldReason
from app.services.container import ServiceContainer
from app.services.controller_outage import ControllerOutage
from app.services.timeline_status import work_status
from app.utils.after_commit import clear_after_commit_callbacks
from tests.services.session_start.support import (
    CWD,
    REPO,
    STARTING_ENV,
    _read,
    _Recording,
    _server,
    _services,
    _turns,
)
from tests.services.session_start.support_runs import (
    CONTINUED,
    CONVERSATION,
    REASON,
    REFINEMENT,
    REFINEMENT_TEXT,
    RUN_ENV,
    SURVEY,
    SURVEY_TEXT,
    _answered_and_reviewed,
    _callbacks,
    _continuation,
    _document,
    _done,
    _ended_run,
    _jobs_after,
    _pilot_id,
    _plan_task,
    _read_at_its_end,
)
from tests.support.debriefs import give_debrief, pass_after
from tests.support.estimates import ESTIMATES
from tests.support.leases import send_leases, waiting_lease
from tests.support.supervisor import Supervise

pytestmark = pytest.mark.usefixtures("store")


@pytest.mark.usefixtures("continues")
class TestContinueRun:
    """The close that leaves no document of a work item's ended run open
    places its continuation through the gate, in its transaction (decision
    44; F26.7; review 1; DB 240, 241; V09, V11, V12)."""

    def test_the_last_close_places_it_in_the_runs_environment_on_its_conversation(
        self,
        container: ServiceContainer,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
    ) -> None:
        run, refinement, survey = _answered_and_reviewed(
            session, container, fake, project, person
        )

        continuation = _continuation(session, run)
        assert continuation.state_code == SessionState.STARTING
        assert (
            continuation.environment_id,
            continuation.conversation_id,
            continuation.controller_session,
            continuation.cwd,
            continuation.agent,
            continuation.model,
            continuation.reasoning_effort,
        ) == (RUN_ENV, CONVERSATION, None, CWD, "writer", "opus", "high")
        assert len(continuation.token_hash) == 64
        assert continuation.token_hash != run.token_hash
        (turn,) = _turns(session, continuation.id)
        assert (turn.seq, turn.message, turn.author_user_id, turn.ended_at) == (
            1,
            CONTINUED,
            None,
            None,
        )
        assert turn.cause_code is TurnCause.CONTINUATION
        work = session.get_one(Work, continuation.id)
        assert (work.trigger_item_id, work.trigger_code, work.repo) == (
            survey.id,
            None,
            REPO,
        )
        item = session.get_one(Item, continuation.id)
        assert (item.kind_code, item.title, item.seq) == (
            "work",
            "Refining the camp",
            survey.seq + 1,
        )
        # Its environment is the run's, never reset: started, not prepared.
        assert _server(session, continuation.id) == [(None, STARTING_ENV)]
        assert [refinement.consumed_session_id, survey.consumed_session_id] == [
            continuation.id,
            continuation.id,
        ]
        assert fake.calls == []

    def test_it_starts_with_no_steps_and_the_run_keeps_its_own(
        self,
        container: ServiceContainer,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
    ) -> None:
        """F145.1: each work item a list of its own, a resume after Done
        starting with none."""
        run = _ended_run(session, container, fake, project)
        refinement = _read_at_its_end(
            session, container, fake, project, run, REFINEMENT, REFINEMENT_TEXT
        )
        done = datetime.now(UTC)
        session.add(
            ProgressStep(
                work_id=run.id,
                code="P1.code",
                label="P1 · code",
                position=1,
                state_code=ProgressState.DONE,
                started_at=done,
                ended_at=done,
            )
        )
        session.flush()

        container.record_service().answer(
            session.get_one(Document, refinement.id), "D1", person, "The lake"
        )

        continuation = _continuation(session, run)
        timeline = container.timeline_service()
        assert timeline.work(continuation.id).progress == []
        assert timeline.work(run.id).progress == [
            ProgressStepSchema(
                code="P1.code", label="P1 · code", state=ProgressState.DONE, why=None
            )
        ]

    def test_it_is_placed_on_the_runs_plan_task(
        self,
        container: ServiceContainer,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
    ) -> None:
        session.add(_plan_task(project, "camp"))
        session.flush()

        run, _, _ = _answered_and_reviewed(
            session, container, fake, project, person, "camp"
        )

        continuation = _continuation(session, run)
        assert session.get_one(Item, continuation.id).plan_task_id == "camp"

    def test_a_task_removed_from_the_plan_since_places_it_on_none(
        self,
        container: ServiceContainer,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
    ) -> None:
        task = _plan_task(project, "camp")
        session.add(task)
        session.flush()
        run = _ended_run(session, container, fake, project, "camp")
        refinement = _read_at_its_end(
            session, container, fake, project, run, REFINEMENT, REFINEMENT_TEXT
        )
        task.removed_at = datetime.now(UTC)
        task.position = None
        session.flush()

        container.record_service().answer(
            session.get_one(Document, refinement.id), "D1", person, "The lake"
        )

        continuation = _continuation(session, run)
        assert session.get_one(Item, continuation.id).plan_task_id is None

    @pytest.mark.parametrize(
        ("closed_by", "reason"),
        [
            ("pause", HeldReason.PAUSED),
            ("outage", HeldReason.CONTROLLER_UNREACHABLE),
            ("slot", HeldReason.SLOT),
        ],
    )
    def test_through_a_closed_gate_it_is_held_and_keeps_the_environment_bound(
        self,
        container: ServiceContainer,
        supervise: Supervise,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
        controller_outage: ControllerOutage,
        closed_by: str,
        reason: HeldReason,
    ) -> None:
        starts, _, pool, _ = _services(container, supervise, work_max=1)
        container.session_start_service.override(providers.Object(starts))
        if closed_by == "pause":
            project.paused = True
        elif closed_by == "outage":
            controller_outage.call_unanswered()
        else:
            # Another work item runs: the slot of one is full.
            session.add(
                models.Session(
                    project_id=project.id,
                    kind_code="work",
                    cwd=CWD,
                    token_hash=uuid.uuid4().hex,
                    state_code=SessionState.RUNNING,
                )
            )
        session.flush()

        run, _, _ = _answered_and_reviewed(session, container, fake, project, person)

        continuation = _continuation(session, run)
        assert continuation.state_code == SessionState.HELD
        assert continuation.environment_id == RUN_ENV
        assert _server(session, continuation.id) == []
        status = work_status(
            session,
            [continuation.id],
            unreachable=controller_outage.holds,
            halts=starts._halts,
            slots=starts._slots,
            estimates=ESTIMATES,
            uses=container.session_uses(),
        )[continuation.id]
        assert status.held_reason == reason
        # Bound by the held continuation from the close on (DB 240).
        send_leases(container)
        assert pool.take(session, REPO, waiting_lease(session).id) is None
        assert fake.calls == []


def _waiting_run(
    db: DbSession,
    container: ServiceContainer,
    fake: _Recording,
    project: Project,
    *,
    ended_at: datetime | None = None,
) -> tuple[models.Session, Item, Item]:
    """A work item's run whose turn ended on its conversation, at `ended_at`
    when given, and waits on its two documents, read at its end and open (DB
    345): the run, its refinement and its survey."""
    run = _ended_run(db, container, fake, project, ended_at=ended_at)
    refinement = _read_at_its_end(
        db, container, fake, project, run, REFINEMENT, REFINEMENT_TEXT
    )
    survey = _read_at_its_end(db, container, fake, project, run, SURVEY, SURVEY_TEXT)
    clear_after_commit_callbacks()
    return run, refinement, survey


def _later_run(
    db: DbSession,
    container: ServiceContainer,
    project: Project,
    run: models.Session,
) -> models.Session:
    """The clarification run of the pass after `run`'s turn, on its
    conversation, its own turn ended and its work item done (DB 254)."""
    pass_ = pass_after(db, container, project, run)
    container.record_service().work_done(pass_.id, datetime.now(UTC))
    later = models.Session(
        project_id=project.id,
        environment_id=run.environment_id,
        kind_code="work",
        conversation_id=run.conversation_id,
        cwd=CWD,
        agent="writer",
        token_hash=uuid.uuid4().hex,
        state_code=SessionState.IDLE,
        turns=1,
    )
    db.add(later)
    db.flush()
    records = container.record_service()
    records.place_work(project, later, "Clarify refinement.md", repo=REPO)
    db.add(ClarificationRun(id=later.id, pass_id=pass_.id))
    records.work_done(later.id, datetime.now(UTC))
    db.flush()
    return later


@pytest.mark.usefixtures("continues")
class TestCloseOfARunWaitingOnItsDocuments:
    """The close for good of a work item whose turn ended, the latest run of
    its conversation, while a document of that conversation is open (DB 345,
    347 to 349, 651; the requirements' D1, "Close on its line")."""

    def test_a_persons_close_takes_it_as_it_stands_and_makes_nothing_again(
        self,
        container: ServiceContainer,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
    ) -> None:
        """DB 651: its done state is written anew at the close; its read, the
        job after its turn and its debrief's notice are its turn's end's, and
        the close makes none of them."""
        run, refinement, survey = _waiting_run(
            session,
            container,
            fake,
            project,
            ended_at=datetime.now(UTC) - timedelta(hours=1),
        )
        give_debrief(session, run)
        before = datetime.now(UTC)

        closed = container.session_start_service().close(session, run.id, person)

        item = session.get_one(Item, run.id)
        assert _done(session, run.id) == (True, "cancelled", person.id, None)
        assert item.done_at is not None
        assert item.done_at >= before.replace(microsecond=0)
        assert closed.state_code == SessionState.IDLE
        assert (refinement.done_at, survey.done_at) == (None, None)
        assert "_ReadStart" not in _callbacks()
        assert _jobs_after(session, run.id) == []
        assert session.get_one(Work, run.id).debrief_notice_id is None

    def test_pilots_close_takes_it_with_its_reason(
        self,
        container: ServiceContainer,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        run, _, _ = _waiting_run(session, container, fake, project)
        pilot = session.get_one(User, _pilot_id(session))

        container.session_start_service().close(session, run.id, pilot, reason=REASON)

        assert _done(session, run.id) == (True, "cancelled", pilot.id, REASON)
        assert _read(session, run.id).state_code == SessionState.IDLE

    def test_its_documents_answered_afterwards_continue_nothing(
        self,
        container: ServiceContainer,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
    ) -> None:
        """DB 348, 651: no close of a document of its conversation continues
        it; each owes its write-back as any other."""
        run, refinement, survey = _waiting_run(session, container, fake, project)
        container.session_start_service().close(session, run.id, person)

        records = container.record_service()
        records.answer(_document(session, refinement), "D1", person, "The lake")
        records.reviewed(survey, person)

        assert (refinement.done_at is not None, survey.done_at is not None) == (
            True,
            True,
        )
        assert (
            session.scalars(
                select(Work).where(Work.trigger_item_id.in_([refinement.id, survey.id]))
            ).all()
            == []
        )
        assert (refinement.consumed_at, survey.consumed_at) == (None, None)

    def test_a_clarification_run_that_is_the_latest_takes_it_for_the_first_runs(
        self,
        container: ServiceContainer,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
    ) -> None:
        """DB 345: the first run's documents keep its conversation waiting on
        the latest run, which takes the close; the first one's conversation
        has gone on."""
        run, refinement, survey = _waiting_run(session, container, fake, project)
        later = _later_run(session, container, project, run)
        starts = container.session_start_service()

        with pytest.raises(InvalidOperationException) as refused:
            starts.close(session, run.id, person)
        starts.close(session, later.id, person)

        assert refused.value.message == (
            "Cannot close Refining the camp because its conversation has gone on"
        )
        assert _done(session, later.id) == (True, "cancelled", person.id, None)
        records = container.record_service()
        records.answer(_document(session, refinement), "D1", person, "The lake")
        records.reviewed(survey, person)
        assert (
            session.scalars(
                select(Work).where(Work.trigger_item_id.in_([refinement.id, survey.id]))
            ).all()
            == []
        )

    def test_one_its_conversation_has_gone_on_from_is_refused(
        self,
        container: ServiceContainer,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
    ) -> None:
        run, _, _ = _answered_and_reviewed(session, container, fake, project, person)
        continuation = _continuation(session, run)

        with pytest.raises(InvalidOperationException) as refused:
            container.session_start_service().close(session, run.id, person)

        assert refused.value.message == (
            "Cannot close Refining the camp because its conversation has gone on"
        )
        assert _done(session, run.id) == (True, "turn_ended", None, None)
        assert _read(session, continuation.id).state_code == SessionState.STARTING

    def test_one_of_an_archived_project_is_refused(
        self,
        container: ServiceContainer,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
    ) -> None:
        run, _, _ = _waiting_run(session, container, fake, project)
        project.archived = True
        session.flush()

        with pytest.raises(InvalidOperationException) as refused:
            container.session_start_service().close(session, run.id, person)

        assert refused.value.message == (
            "Cannot close Refining the camp because its project is archived"
        )
        assert _done(session, run.id) == (True, "turn_ended", None, None)

    def test_one_closed_already_is_refused(
        self,
        container: ServiceContainer,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
    ) -> None:
        run, _, _ = _waiting_run(session, container, fake, project)
        starts = container.session_start_service()
        starts.close(session, run.id, person)

        with pytest.raises(InvalidOperationException) as refused:
            starts.close(
                session,
                run.id,
                session.get_one(User, _pilot_id(session)),
                reason=REASON,
            )

        assert refused.value.message == (
            "Cannot close Refining the camp because it is closed for good"
        )
        assert _done(session, run.id) == (True, "cancelled", person.id, None)
