"""`pilot-store`'s `ask_writer`, writing its Writer Question (DB decision 59), and `write_notable`, Pilot's lines on a debrief (TD §4.5, F86)."""

from datetime import UTC, datetime

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session as DbSession

from app import models
from app.database import scoped_session
from app.engine.bus import EngineEvent, ProjectChanged, TreeHashMoved
from app.exceptions import (
    AuthorizationException,
    InvalidOperationException,
    RecordNotFoundException,
)
from app.models import (
    ClarificationRun,
    Document,
    Environment,
    Project,
    Turn,
    User,
    Work,
    WriterQuestion,
)
from app.models.reference import SessionState, WorkTrigger
from app.services.container import ServiceContainer
from app.services.pilot_store_notes import PASS_QUESTIONS_TOTAL
from app.services.session_record_service import read_records
from tests.services.pilot_store.support import (
    DECISION,
    _admitted,
    _bear,
    _block,
    _brain,
    _effects,
    _opened,
    _other_project,
    _pass,
    _registered,
    _service,
    _work,
)
from tests.support.debriefs import give_debrief
from tests.support.supervisor import metric_value


class TestPilotStoreServiceAskWriter:
    def test_a_jobs_question_is_recorded_with_its_turn_and_counted(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        job = _brain(session, project, environment, "job")
        item = _registered(session, container, project, environment)
        counted = metric_value(PASS_QUESTIONS_TOTAL, project=str(project.id))
        service = _service(container)

        first = service.ask_writer(
            _admitted(job), f"{item.id}/Q2", "Which lake? The north one?"
        )
        second = service.ask_writer(
            _admitted(job), f"{item.id}/Q1", "What does 'the site' mean?"
        )

        assert (first, second) == (["Q2"], ["Q1", "Q2"])
        [turn] = session.scalars(select(Turn).where(Turn.session_id == job.id))
        assert [
            (question.turn_id, question.block_id, question.question)
            for question in session.scalars(
                select(WriterQuestion).order_by(WriterQuestion.id)
            )
        ] == [
            (turn.id, _block(session, item, "Q2").id, "Which lake? The north one?"),
            (turn.id, _block(session, item, "Q1").id, "What does 'the site' mean?"),
        ]
        assert metric_value(PASS_QUESTIONS_TOTAL, project=str(project.id)) == (
            counted + 2
        )
        assert _effects(session) == []
        assert read_records(session, job.id, limit=10) == []

    def test_the_timeline_moves_once_the_question_commits(
        self,
        session: DbSession,
        container: ServiceContainer,
        engine_events: list[EngineEvent],
        project: Project,
        environment: Environment,
    ) -> None:
        job = _brain(session, project, environment, "job")
        item = _registered(session, container, project, environment)
        brain, item_id, project_id = _admitted(job), item.id, project.id
        with scoped_session(container):
            pass
        engine_events.clear()

        with scoped_session(container):
            _service(container).ask_writer(brain, f"{item_id}/Q1", "Which?")

        assert ProjectChanged(project_id) in engine_events

    def test_a_chats_question_is_refused(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        chat = _brain(session, project, environment, "chat")
        item = _registered(session, container, project, environment)

        with pytest.raises(AuthorizationException) as refused:
            _service(container).ask_writer(_admitted(chat), f"{item.id}/Q1", "Which?")

        assert refused.value.message == (
            f"Cannot ask the writer about block {item.id}/Q1 because session"
            f" {chat.id} is a chat session: the pre-ruling pass, a job's, asks"
        )

    def test_a_blank_question_is_refused(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        job = _brain(session, project, environment, "job")
        item = _registered(session, container, project, environment)

        with pytest.raises(InvalidOperationException) as refused:
            _service(container).ask_writer(_admitted(job), f"{item.id}/Q1", "  \n")

        assert refused.value.message.endswith("because the question is blank")

    def test_a_document_pilot_added_is_no_registered_document(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        job = _brain(session, project, environment, "job")
        item = _bear(container, project, job, "decision", "Which tent?", DECISION)

        with pytest.raises(InvalidOperationException) as refused:
            _service(container).ask_writer(_admitted(job), f"{item.id}/D1", "Which?")

        assert refused.value.message.endswith(
            f"because item {item.id} is no registered document"
        )

    def test_a_block_the_document_does_not_hold_is_not_found(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        job = _brain(session, project, environment, "job")
        item = _registered(session, container, project, environment)

        with pytest.raises(RecordNotFoundException) as refused:
            _service(container).ask_writer(_admitted(job), f"{item.id}/Q9", "Which?")

        assert refused.value.message == f"Block {item.id}/Q9 was not found"

    def test_an_answered_block_is_refused(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        person: User,
    ) -> None:
        job = _brain(session, project, environment, "job")
        item = _registered(session, container, project, environment)
        container.record_service().answer(
            session.get_one(Document, item.id), "Q1", person, "The lake"
        )

        with pytest.raises(InvalidOperationException) as refused:
            _service(container).ask_writer(_admitted(job), f"{item.id}/Q1", "Which?")

        assert refused.value.message.endswith("because block Q1 is answered")

    def test_a_block_asked_about_already_is_refused(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        job = _brain(session, project, environment, "job")
        item = _registered(session, container, project, environment)
        service = _service(container)
        service.ask_writer(_admitted(job), f"{item.id}/Q1", "Which?")

        with pytest.raises(InvalidOperationException) as refused:
            service.ask_writer(_admitted(job), f"{item.id}/Q1", "And?")

        assert refused.value.message.endswith(
            "because its writer was asked about block Q1 already"
        )

    def test_a_done_document_is_refused(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        person: User,
    ) -> None:
        job = _brain(session, project, environment, "job")
        item = _registered(session, container, project, environment)
        container.record_service().close_unanswered(
            _opened(session, project), person, datetime.now(UTC)
        )

        with pytest.raises(InvalidOperationException) as refused:
            _service(container).ask_writer(_admitted(job), f"{item.id}/Q1", "Which?")

        assert refused.value.message.endswith("because the document is done")

    def test_a_document_of_another_project_is_not_found(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        person: User,
    ) -> None:
        other = _other_project(session, person)
        theirs = _registered(session, container, other, environment)
        job = _brain(session, project, environment, "job")

        with pytest.raises(RecordNotFoundException) as refused:
            _service(container).ask_writer(_admitted(job), f"{theirs.id}/Q1", "Which?")

        assert refused.value.message == f"Item {theirs.id} was not found"

    def test_a_job_whose_turn_has_ended_is_refused(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        job = _brain(session, project, environment, "job")
        for turn in session.scalars(select(Turn).where(Turn.session_id == job.id)):
            turn.ended_at = datetime.now(UTC)
        item = _registered(session, container, project, environment)

        with pytest.raises(AuthorizationException) as refused:
            _service(container).ask_writer(_admitted(job), f"{item.id}/Q1", "Which?")

        assert refused.value.message == (
            f"Cannot call pilot-store because session {job.id} has no turn running"
        )
        assert list(session.scalars(select(WriterQuestion))) == []

    def test_a_retry_of_a_pass_that_asked_asks_nothing(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        """One round per worker turn: a pass whose run another pass asked
        about, a Retry of it, keeping its trigger item, asks nothing (DB
        254)."""
        run = _work(session, container, project, SessionState.IDLE)
        item = _registered(session, container, project, environment)
        first = _pass(session, container, project, environment, run, token="first")
        service = _service(container)
        service.ask_writer(_admitted(first), f"{item.id}/Q1", "Which?")
        retry = _pass(session, container, project, environment, run)

        with pytest.raises(InvalidOperationException) as refused:
            service.ask_writer(_admitted(retry), f"{item.id}/Q2", "Which lake?")

        assert refused.value.message.endswith(
            "because another pass of the same run asked its writer already:"
            " one round per worker turn"
        )
        assert session.scalar(select(func.count()).select_from(WriterQuestion)) == 1

    def test_a_pass_of_another_run_asks(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        item = _registered(session, container, project, environment)
        first = _pass(
            session,
            container,
            project,
            environment,
            _work(session, container, project, SessionState.IDLE),
            token="first",
        )
        service = _service(container)
        service.ask_writer(_admitted(first), f"{item.id}/Q1", "Which?")
        other = _pass(
            session,
            container,
            project,
            environment,
            _work(session, container, project, SessionState.IDLE),
        )

        assert service.ask_writer(_admitted(other), f"{item.id}/Q2", "Which lake?") == [
            "Q1",
            "Q2",
        ]

    def test_the_pass_after_a_clarification_run_asks_nothing(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        """One round per worker turn: the job after the writer answered, its
        trigger item the clarification run, asks nothing (DB 256)."""
        run = _work(session, container, project, SessionState.IDLE)
        item = _registered(session, container, project, environment)
        asking = _pass(session, container, project, environment, run, token="first")
        clarifying = _work(session, container, project, SessionState.IDLE)
        session.add(ClarificationRun(id=clarifying.id, pass_id=asking.id))
        session.flush()
        after = _pass(session, container, project, environment, clarifying)

        with pytest.raises(InvalidOperationException) as refused:
            _service(container).ask_writer(_admitted(after), f"{item.id}/Q1", "Which?")

        assert refused.value.message.endswith(
            "because the writer has answered the questions of the pass before it:"
            " this pass asks nothing"
        )
        assert list(session.scalars(select(WriterQuestion))) == []


LINES = "The third slice in a row whose test phase waited on the suite lock."


def _debriefed(
    db: DbSession, container: ServiceContainer, project: Project
) -> models.Session:
    """A worker's run with its debrief given."""
    run = _work(db, container, project)
    give_debrief(db, run)
    return run


class TestPilotStoreServiceWriteNotable:
    """Pilot's lines on a debrief, the pass's alone to write (DB 636)."""

    def test_the_pass_after_the_turn_writes_them_on_its_work_with_no_effect(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        run = _debriefed(session, container, project)
        other = _debriefed(session, container, project)
        job = _pass(session, container, project, environment, run)

        outcome = _service(container).write_notable(_admitted(job), LINES)

        assert outcome == "written"
        assert session.get_one(Work, run.id).debrief_notable == LINES
        assert session.get_one(Work, other.id).debrief_notable is None
        assert _effects(session) == []
        assert read_records(session, job.id, limit=10) == []

    def test_a_later_call_and_a_retrys_replace_them(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        """DB 278, 636: a Retry is another job for the same trigger and
        trigger Item, so its lines land on the same Work."""
        run = _debriefed(session, container, project)
        job = _pass(session, container, project, environment, run)
        retry = _pass(session, container, project, environment, run, token="retry")
        session.get_one(Work, job.id).retried_by_id = retry.id
        session.flush()
        service = _service(container)

        service.write_notable(_admitted(job), LINES)
        again = service.write_notable(_admitted(job), "Its first stop.")
        retried = service.write_notable(_admitted(retry), "The retry's lines.")

        assert (again, retried) == ("replaced", "replaced")
        assert session.get_one(Work, run.id).debrief_notable == "The retry's lines."

    def test_a_chats_call_is_refused(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        run = _debriefed(session, container, project)
        chat = _brain(session, project, environment, "chat")

        with pytest.raises(AuthorizationException) as refused:
            _service(container).write_notable(_admitted(chat), LINES)

        assert refused.value.message == (
            f"Cannot write Pilot's lines on a debrief because session {chat.id} is"
            " a chat session: the job after a work item's turn writes them"
        )
        assert session.get_one(Work, run.id).debrief_notable is None

    @pytest.mark.parametrize(
        "trigger",
        [None, WorkTrigger.ITEM_DONE],
        ids=["no-work-item", "after-a-close"],
    )
    def test_a_job_that_follows_no_work_items_turn_is_refused(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        trigger: WorkTrigger | None,
    ) -> None:
        """DB 636: no other job writes them, the one after the close of the
        very work item included."""
        run = _debriefed(session, container, project)
        job = _brain(session, project, environment, "job")
        if trigger is not None:
            container.record_service().place_work(
                project,
                job,
                "Deciding what is next",
                trigger=trigger,
                trigger_item_id=run.id,
            )

        with pytest.raises(InvalidOperationException) as refused:
            _service(container).write_notable(_admitted(job), LINES)

        assert refused.value.message == (
            "Cannot write Pilot's lines on a debrief because this job follows no"
            " work item's turn"
        )
        assert session.get_one(Work, run.id).debrief_notable is None

    def test_a_turn_that_gave_no_debrief_is_refused(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        run = _work(session, container, project)
        job = _pass(session, container, project, environment, run)

        with pytest.raises(InvalidOperationException) as refused:
            _service(container).write_notable(_admitted(job), LINES)

        assert refused.value.message == (
            f"Cannot write Pilot's lines on the debrief of work item {run.id}"
            " because it gave no debrief"
        )
        assert session.get_one(Work, run.id).debrief_notable is None

    def test_lines_written_once_the_notice_stands_move_the_timeline(
        self,
        session: DbSession,
        container: ServiceContainer,
        engine_events: list[EngineEvent],
        project: Project,
        environment: Environment,
    ) -> None:
        """F26.12: a Retry after a failed pass writes them into the notice
        that its failure placed without them."""
        run = _debriefed(session, container, project)
        container.record_service().work_done(run.id, datetime.now(UTC))
        job = _pass(session, container, project, environment, run)
        container.clarification_service().pass_ended(job)
        brain, project_id = _admitted(job), project.id
        with scoped_session(container):
            pass
        engine_events.clear()

        with scoped_session(container):
            _service(container).write_notable(brain, LINES)

        timeline = container.view_service().timeline(project)
        assert engine_events == [
            TreeHashMoved(f"draft-{project.number}/timeline.json", timeline.hash),
            ProjectChanged(project_id),
        ]
        assert LINES in timeline.text
