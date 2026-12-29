"""Pilot's acts a spec makes through `/api/projects/testing/` (TEST-6, D027): what a
work item's worker registers, attaches, publishes and gives, with Pilot's lines on its
debrief; a pre-ruling pass's questions and clarification run."""

import uuid
from collections.abc import Iterator
from datetime import UTC, datetime

import pytest
from dependency_injector import providers
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app import models
from app.database import scoped_session
from app.engine.bus import EngineEvent, WorkMoved
from app.exceptions import (
    AuthorizationException,
    InvalidOperationException,
    RecordNotFoundException,
)
from app.models import (
    ClarificationRun,
    Document,
    Environment,
    Item,
    ItemAttachment,
    ProgressStep,
    Project,
    Turn,
    User,
    Work,
    WriterQuestion,
)
from app.models.reference import ProgressState, SessionState, TurnCause, WorkTrigger
from app.schemas.pilot_work import DebriefEntryRequestSchema, ProgressStepRequestSchema
from app.schemas.testing_record import InventedWriterQuestionSchema
from app.services.container import ServiceContainer
from app.services.controller_client import ControllerClient
from app.services.session_record_service import read_records
from app.utils.after_commit import clear_after_commit_callbacks
from tests.support.debriefs import DEBRIEF, FIGURES
from tests.support.fake_controller import ServedFakeController
from tests.support.starts import configured_starts
from tests.support.supervisor import Supervise

REGISTERED = "/work/Camp/docs/refinement.md"


class TestRegisterDocument:
    @pytest.fixture
    def work_item(
        self,
        session: DbSession,
        container: ServiceContainer,
        controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        project: Project,
        environment: Environment,
    ) -> models.Session:
        """A work item's Session running in an environment the fake holds,
        where its worker wrote the document's file."""
        fake_controller.add_environment(environment.id, status="running")
        fake_controller.put_file(environment.id, REGISTERED, b"# Two sites\n")
        run = models.Session(
            project_id=project.id,
            environment_id=environment.id,
            kind_code="work",
            cwd="/work/Camp",
            token_hash="2" * 64,
            state_code=SessionState.RUNNING,
        )
        session.add(run)
        session.flush()
        container.record_service().place_work(
            project, run, "Building the camp", repo="example/Camp"
        )
        return run

    def test_the_work_items_session_registers_it_as_its_worker_does(
        self,
        session: DbSession,
        container: ServiceContainer,
        work_item: models.Session,
    ) -> None:
        service = container.test_data_service()

        registration = service.register_document(work_item.id, REGISTERED, None)

        assert registration.minted
        item = registration.item
        assert (item.kind_code, item.created_by_session_id) == ("review", work_item.id)
        document = session.get_one(Document, item.id)
        assert (document.source_environment_id, document.source_path) == (
            work_item.environment_id,
            REGISTERED,
        )
        again = service.register_document(work_item.id, REGISTERED, None)
        assert (again.item.id, again.minted) == (item.id, False)

    def test_an_item_that_is_no_work_item_is_not_found(
        self, container: ServiceContainer, item: Item
    ) -> None:
        with pytest.raises(RecordNotFoundException):
            container.test_data_service().register_document(item.id, REGISTERED, None)

    def test_a_work_item_with_no_environment_yet_is_refused(
        self,
        session: DbSession,
        container: ServiceContainer,
        work_item: models.Session,
    ) -> None:
        work_item.environment_id = None
        session.flush()

        with pytest.raises(InvalidOperationException) as raised:
            container.test_data_service().register_document(
                work_item.id, REGISTERED, None
            )

        assert raised.value.cause == f"work item {work_item.id} has no environment yet"

    def test_a_file_that_cannot_be_registered_is_refused(
        self, container: ServiceContainer, work_item: models.Session
    ) -> None:
        with pytest.raises(InvalidOperationException) as raised:
            container.test_data_service().register_document(
                work_item.id, "/work/Camp/missing.md", None
            )

        assert raised.value.cause.startswith("the controller answered 404")

    def test_a_tool_use_id_names_the_effect_in_the_turn_in_flight(
        self,
        session: DbSession,
        container: ServiceContainer,
        work_item: models.Session,
    ) -> None:
        session.add(
            Turn(
                session_id=work_item.id,
                seq=1,
                message="Build the camp.",
                started_at=datetime.now(UTC),
                cause_code=TurnCause.BRIEF,
            )
        )
        session.flush()

        container.test_data_service().register_document(
            work_item.id, REGISTERED, "toolu_01"
        )

        [record] = read_records(session, work_item.id, limit=10)
        assert record.record.payload["toolUseId"] == "toolu_01"


SURVEY = "/work/Camp/docs/survey.md"


class TestAttachAsWorker:
    @pytest.fixture
    def work_item(
        self,
        session: DbSession,
        container: ServiceContainer,
        controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        project: Project,
        environment: Environment,
    ) -> models.Session:
        """A work item's Session running in an environment the fake holds,
        its brief in flight, where its worker wrote a file."""
        fake_controller.add_environment(environment.id, status="running")
        fake_controller.put_file(environment.id, SURVEY, b"# Sites\n")
        run = models.Session(
            project_id=project.id,
            environment_id=environment.id,
            kind_code="work",
            cwd="/work/Camp",
            token_hash="2" * 64,
            state_code=SessionState.RUNNING,
        )
        session.add(run)
        session.flush()
        container.record_service().place_work(
            project, run, "Building the camp", repo="example/Camp"
        )
        session.add(
            Turn(
                session_id=run.id,
                seq=1,
                message="Build the camp.",
                started_at=datetime.now(UTC),
                cause_code=TurnCause.BRIEF,
            )
        )
        session.flush()
        return run

    def test_the_file_is_attached_as_the_worker_attaches_it_with_its_effect(
        self,
        session: DbSession,
        container: ServiceContainer,
        work_item: models.Session,
    ) -> None:
        [attachment] = container.test_data_service().attach_as_worker(
            work_item.id, SURVEY, None, "toolu_01"
        )

        assert (attachment.source_path, attachment.title) == (SURVEY, "Sites")
        assert session.scalars(
            select(ItemAttachment.item_id).where(
                ItemAttachment.attachment_id == attachment.id
            )
        ).all() == [work_item.id]
        [record] = read_records(session, work_item.id, limit=10)
        assert record.record.payload == {
            "type": "effect",
            "toolUseId": "toolu_01",
            "effect": {
                "verb": "Attached",
                "label": "Sites",
                "itemId": str(work_item.id),
            },
        }

    def test_an_item_that_is_no_work_item_is_not_found(
        self, container: ServiceContainer, item: Item
    ) -> None:
        with pytest.raises(RecordNotFoundException):
            container.test_data_service().attach_as_worker(item.id, SURVEY, None, None)

    def test_a_work_item_with_no_environment_yet_is_refused(
        self,
        session: DbSession,
        container: ServiceContainer,
        work_item: models.Session,
    ) -> None:
        work_item.environment_id = None
        session.flush()

        with pytest.raises(InvalidOperationException) as raised:
            container.test_data_service().attach_as_worker(
                work_item.id, SURVEY, None, None
            )

        assert raised.value.cause == f"work item {work_item.id} has no environment yet"


class TestSetProgress:
    @pytest.fixture
    def work_item(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> models.Session:
        """A work item's Session, its turn running."""
        run = models.Session(
            project_id=project.id,
            environment_id=environment.id,
            kind_code="work",
            cwd="/work/Camp",
            token_hash="2" * 64,
            state_code=SessionState.RUNNING,
        )
        session.add(run)
        session.flush()
        container.record_service().place_work(
            project, run, "Building the camp", repo="example/Camp"
        )
        return run

    def test_the_list_is_replaced_as_the_worker_replaces_it_and_moves_its_work(
        self,
        container: ServiceContainer,
        project: Project,
        work_item: models.Session,
        engine_events: list[EngineEvent],
    ) -> None:
        steps = [
            ProgressStepRequestSchema(code="P1.code", label="P1 · code", state=None),
            ProgressStepRequestSchema(
                code="test", label="Test", state=ProgressState.ACTIVE
            ),
        ]

        with scoped_session(container):
            listed = container.test_data_service().set_progress(work_item.id, steps)

        assert [(step.code, step.position, step.state_code) for step in listed] == [
            ("P1.code", 1, ProgressState.PENDING),
            ("test", 2, ProgressState.ACTIVE),
        ]
        assert engine_events == [WorkMoved(project.id, work_item.id)]

    def test_an_item_that_is_no_work_item_is_not_found(
        self, container: ServiceContainer, item: Item
    ) -> None:
        with pytest.raises(RecordNotFoundException):
            container.test_data_service().set_progress(item.id, [])

    def test_a_work_item_with_no_environment_yet_is_refused(
        self,
        session: DbSession,
        container: ServiceContainer,
        work_item: models.Session,
    ) -> None:
        work_item.environment_id = None
        session.flush()

        with pytest.raises(InvalidOperationException) as raised:
            container.test_data_service().set_progress(work_item.id, [])

        assert raised.value.cause == f"work item {work_item.id} has no environment yet"

    def test_a_session_with_no_turn_running_is_refused_and_lists_nothing(
        self,
        session: DbSession,
        container: ServiceContainer,
        work_item: models.Session,
    ) -> None:
        work_item.state_code = SessionState.IDLE
        session.flush()
        step = ProgressStepRequestSchema(code="test", label="Test", state=None)

        with pytest.raises(AuthorizationException):
            container.test_data_service().set_progress(work_item.id, [step])

        assert session.scalars(select(ProgressStep)).all() == []


QUESTIONED = "```question id=Q1\n```\n\n```question id=Q2\n```\n"


class TestRegisterDebriefAndWriteNotable:
    """A work item's debrief with the loop's figures, and Pilot's lines on
    it, each as its call stores it (DB 635, 636)."""

    ENTRY = DebriefEntryRequestSchema(
        section="P1 · The client", round=1, role="code-writer", duration=540
    )

    @pytest.fixture
    def work_item(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> models.Session:
        """A work item's Session, its turn running."""
        run = models.Session(
            project_id=project.id,
            environment_id=environment.id,
            kind_code="work",
            cwd="/work/Camp",
            token_hash="2" * 64,
            state_code=SessionState.RUNNING,
        )
        session.add(run)
        session.flush()
        container.record_service().place_work(
            project, run, "Building the camp", repo="example/Camp"
        )
        return run

    def test_the_debrief_is_stored_with_its_figures_as_the_worker_stores_it(
        self,
        session: DbSession,
        container: ServiceContainer,
        work_item: models.Session,
    ) -> None:
        stored = container.test_data_service().register_debrief(
            work_item.id,
            DEBRIEF,
            [self.ENTRY],
            subject="Slice 4",
            completes=False,
            figures=FIGURES,
        )

        assert [(entry.position, entry.role) for entry in stored] == [
            (1, "code-writer")
        ]
        work = session.get_one(Work, work_item.id)
        assert (
            work.debrief,
            work.debrief_subject,
            work.debrief_completes,
            work.debrief_figures,
        ) == (DEBRIEF, "Slice 4", False, FIGURES)

    def test_pilots_lines_are_written_and_replaced_with_no_pass(
        self,
        session: DbSession,
        container: ServiceContainer,
        work_item: models.Session,
    ) -> None:
        service = container.test_data_service()
        service.register_debrief(work_item.id, DEBRIEF, [self.ENTRY])
        sessions = session.scalars(select(models.Session.id)).all()

        first = service.write_notable(work_item.id, "Its first stop.")
        second = service.write_notable(work_item.id, "A second stop.")

        assert (first, second) == ("written", "replaced")
        assert session.get_one(Work, work_item.id).debrief_notable == "A second stop."
        assert session.scalars(select(models.Session.id)).all() == sessions

    def test_lines_on_a_work_item_with_no_debrief_or_on_no_work_item_are_refused(
        self,
        session: DbSession,
        container: ServiceContainer,
        work_item: models.Session,
    ) -> None:
        service = container.test_data_service()

        with pytest.raises(InvalidOperationException) as refused:
            service.write_notable(work_item.id, "Its first stop.")
        with pytest.raises(RecordNotFoundException):
            service.write_notable(uuid.uuid4(), "Its first stop.")

        assert refused.value.cause == "it gave no debrief"
        assert session.get_one(Work, work_item.id).debrief_notable is None


class TestAskWriter:
    @pytest.fixture
    def document(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> Item:
        """A document a worker registered, read at its run's end."""
        run = models.Session(
            project_id=project.id,
            environment_id=environment.id,
            kind_code="work",
            cwd="/work/Camp",
            token_hash="2" * 64,
            state_code=SessionState.IDLE,
        )
        session.add(run)
        session.flush()
        documents = container.document_service()
        item = documents.register(project, run, REGISTERED).item
        documents.publish_read(session.get_one(Document, item.id), QUESTIONED, run.id)
        return item

    def test_the_questions_are_asked_in_one_ended_turn_of_a_job_placed_for_them(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        document: Item,
    ) -> None:
        asked = container.test_data_service().ask_writer(
            document.id,
            [
                InventedWriterQuestionSchema(block="Q2", question="Which lake?"),
                InventedWriterQuestionSchema(block="Q1", question="Which site?"),
            ],
        )

        assert asked == ["Q1", "Q2"]
        [job] = session.scalars(
            select(models.Session).where(models.Session.kind_code == "job")
        )
        assert (job.project_id, job.state_code, job.environment_id) == (
            project.id,
            SessionState.IDLE,
            None,
        )
        [turn] = session.scalars(select(Turn).where(Turn.session_id == job.id))
        assert (turn.author_user_id, turn.ended_at) == (None, turn.started_at)
        assert turn.cause_code is TurnCause.BRIEF
        assert [
            (question.turn_id, question.question)
            for question in session.scalars(
                select(WriterQuestion).order_by(WriterQuestion.id)
            )
        ] == [(turn.id, "Which lake?"), (turn.id, "Which site?")]

    def test_an_unknown_item_is_not_found(self, container: ServiceContainer) -> None:
        with pytest.raises(RecordNotFoundException):
            container.test_data_service().ask_writer(
                uuid.uuid4(),
                [InventedWriterQuestionSchema(block="Q1", question="Which?")],
            )

    def test_a_block_the_pass_may_not_ask_about_is_refused(
        self,
        container: ServiceContainer,
        person: User,
        document: Item,
    ) -> None:
        container.record_service().answer(
            container.db_session().get_one(Document, document.id), "Q1", person, "Here"
        )

        with pytest.raises(InvalidOperationException) as raised:
            container.test_data_service().ask_writer(
                document.id,
                [InventedWriterQuestionSchema(block="Q1", question="Which?")],
            )

        assert raised.value.cause == "block Q1 is answered"


class TestClarify:
    @pytest.fixture(autouse=True)
    def _no_callbacks(self) -> Iterator[None]:
        clear_after_commit_callbacks()
        yield
        clear_after_commit_callbacks()

    @pytest.fixture
    def starts(
        self, container: ServiceContainer, supervise: Supervise
    ) -> Iterator[None]:
        """The start a run with no reply is placed through, its loops never
        run."""
        container.session_start_service.override(
            providers.Object(configured_starts(container, supervise))
        )
        try:
            yield
        finally:
            container.session_start_service.reset_override()

    @pytest.fixture
    def document(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> Item:
        """A document a worker's run registered, read at its run's end."""
        run = models.Session(
            project_id=project.id,
            environment_id=environment.id,
            kind_code="work",
            conversation_id="conv-camp",
            cwd="/work/Camp",
            agent="writer",
            token_hash="2" * 64,
            state_code=SessionState.IDLE,
        )
        session.add(run)
        session.flush()
        container.record_service().place_work(
            project, run, "Writing the refinement", repo="example/Camp"
        )
        documents = container.document_service()
        item = documents.register(project, run, REGISTERED).item
        documents.publish_read(session.get_one(Document, item.id), QUESTIONED, run.id)
        return item

    def test_the_passs_run_is_placed_on_the_writers_conversation_with_the_reply(
        self,
        session: DbSession,
        container: ServiceContainer,
        environment: Environment,
        document: Item,
    ) -> None:
        service = container.test_data_service()
        service.ask_writer(
            document.id,
            [InventedWriterQuestionSchema(block="Q2", question="Which lake?")],
        )

        run = service.clarify(document.id, "## Q2\nLake Ilm.")

        [clarification] = session.scalars(select(ClarificationRun))
        assert (clarification.id, clarification.reply) == (run.id, "## Q2\nLake Ilm.")
        assert clarification.replied_at is not None
        asking = session.get_one(Work, clarification.pass_id)
        assert (asking.trigger_code, asking.trigger_item_id) == (
            WorkTrigger.WORKER_TURN_ENDED,
            document.created_by_session_id,
        )
        assert session.get_one(Item, asking.id).done_at is not None
        assert (
            run.kind_code,
            run.environment_id,
            run.conversation_id,
            run.agent,
            run.state_code,
        ) == ("work", environment.id, "conv-camp", "writer", SessionState.IDLE)
        item = session.get_one(Item, run.id)
        assert (item.title, item.done_at) == (
            "Clarify refinement.md",
            clarification.replied_at,
        )
        [turn] = session.scalars(select(Turn).where(Turn.session_id == run.id))
        assert turn.message.startswith(f"Pilot asks about {REGISTERED}:\n- Q2: Which")
        assert turn.cause_code is TurnCause.CLARIFICATION
        assert session.get_one(Work, run.id).repo == "example/Camp"

    def test_an_unknown_item_is_not_found(self, container: ServiceContainer) -> None:
        with pytest.raises(RecordNotFoundException):
            container.test_data_service().clarify(uuid.uuid4(), "Lake Ilm.")

    def test_a_document_whose_writer_was_asked_nothing_is_refused(
        self, container: ServiceContainer, document: Item
    ) -> None:
        with pytest.raises(InvalidOperationException) as raised:
            container.test_data_service().clarify(document.id, "Lake Ilm.")

        assert raised.value.cause == "its writer was asked nothing"

    def test_a_pass_with_its_run_already_is_refused(
        self, container: ServiceContainer, document: Item
    ) -> None:
        service = container.test_data_service()
        service.ask_writer(
            document.id,
            [InventedWriterQuestionSchema(block="Q1", question="Which site?")],
        )
        service.clarify(document.id, "The north shore.")

        with pytest.raises(InvalidOperationException) as raised:
            service.clarify(document.id, "The south shore.")

        assert raised.value.cause == (
            "the pass that asked has its clarification run already"
        )

    @pytest.mark.usefixtures("starts")
    def test_with_no_reply_the_passs_run_is_placed_to_start_through_the_gate(
        self,
        session: DbSession,
        container: ServiceContainer,
        environment: Environment,
        document: Item,
    ) -> None:
        service = container.test_data_service()
        service.ask_writer(
            document.id,
            [InventedWriterQuestionSchema(block="Q2", question="Which lake?")],
        )

        run = service.clarify(document.id, None)

        [clarification] = session.scalars(select(ClarificationRun))
        assert (clarification.id, clarification.reply, clarification.replied_at) == (
            run.id,
            None,
            None,
        )
        assert session.get_one(Item, clarification.pass_id).done_at is not None
        assert (run.environment_id, run.conversation_id, run.state_code) == (
            environment.id,
            "conv-camp",
            SessionState.STARTING,
        )
        item = session.get_one(Item, run.id)
        assert (item.title, item.done_at) == ("Clarify refinement.md", None)
        [turn] = session.scalars(select(Turn).where(Turn.session_id == run.id))
        assert turn.cause_code is TurnCause.CLARIFICATION
        assert (
            turn.message.startswith(f"Pilot asks about {REGISTERED}:"),
            turn.ended_at,
        ) == (
            True,
            None,
        )

    @pytest.mark.usefixtures("starts")
    def test_with_no_reply_an_archived_project_is_refused(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        document: Item,
    ) -> None:
        service = container.test_data_service()
        service.ask_writer(
            document.id,
            [InventedWriterQuestionSchema(block="Q2", question="Which lake?")],
        )
        project.archived = True
        session.flush()

        with pytest.raises(InvalidOperationException) as raised:
            service.clarify(document.id, None)

        assert raised.value.cause == "its project is archived"
