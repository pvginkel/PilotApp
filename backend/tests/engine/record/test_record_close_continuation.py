"""The close that continues a run whose documents are all closed (decision 44; reviews 1 and 3)."""

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app import models
from app.database import scoped_session
from app.engine.bus import EngineEvent, ProjectChanged, WriteBackOwed
from app.engine.paths import tree_path
from app.engine.record_close import owes_write_back, resume_message, write_back_owed
from app.exceptions import InvalidOperationException
from app.models import Document, DocumentVersion, Item, Project, User
from app.models.reference import SessionState
from app.services.container import ServiceContainer
from app.utils.after_commit import clear_after_commit_callbacks
from tests.engine.record.support import (
    ACTION,
    CONTINUED,
    DECISION,
    FINISH,
    NOTICE,
    RECOMMENDED,
    REGISTERED_PATH,
    SURVEY_PATH,
    TWO_ASKS,
    _agent,
    _bear,
    _continuations,
    _ended_run,
    _first_message,
    _owed_events,
    _registered,
)


class TestRecordServiceWriteBackOwed:
    """A close of a registered document owes its text, the answers in it, to
    its file once it commits (F65.1); Finish's close owes none (review 4)."""

    @pytest.mark.parametrize(
        ("text", "close"),
        [
            pytest.param(RECOMMENDED, "done", id="done"),
            pytest.param(DECISION, "answer", id="the-answer-that-closes-it"),
            pytest.param(ACTION, "done_action", id="the-done-that-closes-it"),
            pytest.param(NOTICE, "reviewed", id="reviewed"),
        ],
    )
    def test_a_close_owes_its_write_back_once_it_commits(
        self,
        session: DbSession,
        container: ServiceContainer,
        engine_events: list[EngineEvent],
        project: Project,
        project_session: models.Session,
        person: User,
        text: str,
        close: str,
    ) -> None:
        item, document = _registered(session, container, project, project_session, text)
        records = container.record_service()

        with scoped_session(container):
            if close == "answer":
                records.answer(document, "D1", person, "Tunnel")
            elif close == "done_action":
                records.done_action(document, "A1", person)
            else:
                getattr(records, close)(item, person)
            assert _owed_events(engine_events) == []

        assert item.done_at is not None
        assert owes_write_back(item, document)
        assert _owed_events(engine_events) == [WriteBackOwed(project_session.id)]

    def test_an_answer_that_leaves_it_open_owes_nothing(
        self,
        session: DbSession,
        container: ServiceContainer,
        engine_events: list[EngineEvent],
        project: Project,
        project_session: models.Session,
        person: User,
    ) -> None:
        item, document = _registered(
            session, container, project, project_session, TWO_ASKS
        )

        with scoped_session(container):
            container.record_service().answer(document, "D1", person, "Dome")

        assert not owes_write_back(item, document)
        assert _owed_events(engine_events) == []

    def test_finishs_close_owes_nothing(
        self,
        session: DbSession,
        container: ServiceContainer,
        engine_events: list[EngineEvent],
        project: Project,
        project_session: models.Session,
        person: User,
    ) -> None:
        item, document = _registered(
            session, container, project, project_session, DECISION
        )

        with scoped_session(container):
            container.record_service().close_unanswered(project, person, FINISH)

        assert item.done_cause_code == "finished"
        assert not owes_write_back(item, document)
        assert _owed_events(engine_events) == []

    def test_a_document_whose_read_failed_owes_nothing(
        self,
        session: DbSession,
        container: ServiceContainer,
        engine_events: list[EngineEvent],
        project: Project,
        project_session: models.Session,
        person: User,
    ) -> None:
        documents = container.document_service()
        item = documents.register(project, project_session, REGISTERED_PATH).item
        document = session.get_one(Document, item.id)
        documents.fail_read(document)

        with scoped_session(container):
            container.record_service().reviewed(item, person)

        assert item.done_at is not None
        assert not owes_write_back(item, document)
        assert _owed_events(engine_events) == []

    def test_a_document_pilot_added_owes_nothing(
        self,
        session: DbSession,
        container: ServiceContainer,
        engine_events: list[EngineEvent],
        project: Project,
        project_session: models.Session,
        person: User,
    ) -> None:
        item, document = _bear(
            session,
            container,
            project,
            project_session,
            "decision",
            "Which tent?",
            DECISION,
        )

        with scoped_session(container):
            container.record_service().answer(document, "D1", person, "Tunnel")

        assert item.done_at is not None
        assert not owes_write_back(item, document)
        assert _owed_events(engine_events) == []

    @pytest.mark.parametrize("outcome", ["wrote_back", "refuse_write_back"])
    def test_undo_clears_its_write_back_and_its_next_close_owes_it_again(
        self,
        session: DbSession,
        container: ServiceContainer,
        engine_events: list[EngineEvent],
        project: Project,
        project_session: models.Session,
        person: User,
        outcome: str,
    ) -> None:
        item, document = _registered(
            session, container, project, project_session, DECISION
        )
        records = container.record_service()
        records.answer(document, "D1", person, "Tunnel")
        getattr(container.document_service(), outcome)(document)
        assert not owes_write_back(item, document)

        records.undo(item)

        assert (document.written_back_at, document.write_back_refused_at) == (
            None,
            None,
        )
        assert not owes_write_back(item, document)
        with scoped_session(container):
            records.answer(document, "D1", person, "Dome")
        assert owes_write_back(item, document)
        assert _owed_events(engine_events) == [WriteBackOwed(project_session.id)]

    def test_the_querys_condition_names_the_documents_owed(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
        person: User,
    ) -> None:
        records = container.record_service()
        documents = container.document_service()
        made: list[tuple[Item, Document]] = []
        for number in range(5):
            made.append(
                _registered(
                    session,
                    container,
                    project,
                    project_session,
                    DECISION,
                    f"/work/Example/doc-{number}.md",
                )
            )
        (owed, _), (_, written), (_, refused) = made[:3]
        for _, document in made[:3]:
            records.answer(document, "D1", person, "Tunnel")
        documents.wrote_back(written)
        documents.refuse_write_back(refused)
        # The fourth stays open; Finish closes it, and the fifth with it.
        records.answer(made[4][1], "D1", person, "Dome")
        records.undo(made[4][0])
        records.close_unanswered(project, person, FINISH)

        named = session.scalars(
            select(Document.id)
            .join(Item, Item.id == Document.id)
            .where(write_back_owed())
        ).all()

        assert named == [owed.id]
        assert [owes_write_back(item, document) for item, document in made] == [
            True,
            False,
            False,
            False,
            False,
        ]


class TestRecordServiceCancel:
    """A person's Cancel on a run's documents (F28.9; DB 297 to 299): each
    open one done at once, `cancelled`, by them, which offers no undo, owes
    no write-back and continues nothing."""

    def test_each_open_document_is_done_cancelled_by_the_person_at_once(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
        person: User,
        engine_events: list[EngineEvent],
    ) -> None:
        run = _ended_run(container, project, project_session)
        asked, document = _registered(session, container, project, run, TWO_ASKS)
        survey, _ = _registered(session, container, project, run, NOTICE, SURVEY_PATH)
        records = container.record_service()
        records.answer(document, "D1", person, "Dome")
        text = document.published_text
        versions = session.scalars(
            select(DocumentVersion.id).where(DocumentVersion.document_id == asked.id)
        ).all()
        clear_after_commit_callbacks()

        with scoped_session(container):
            records.cancel(project, [asked.id, survey.id], person, "cancel the run")

        for each in (asked, survey):
            assert (each.done_cause_code, each.done_by_user_id) == (
                "cancelled",
                person.id,
            )
        assert asked.done_at is not None and asked.done_at == survey.done_at
        assert document.published_text == text
        assert (
            session.scalars(
                select(DocumentVersion.id).where(
                    DocumentVersion.document_id == asked.id
                )
            ).all()
            == versions
        )
        assert not owes_write_back(asked, document)
        assert (
            session.scalars(
                select(Document.id)
                .join(Item, Item.id == Document.id)
                .where(write_back_owed())
            ).all()
            == []
        )
        assert _owed_events(engine_events) == []
        assert ProjectChanged(project.id) in engine_events
        assert _continuations(session, project) == []
        assert not records.offers_undo(asked)
        with pytest.raises(InvalidOperationException) as refused:
            records.undo(asked)
        assert refused.value.cause == "an item done as cancelled offers no undo"

    def test_a_later_close_of_another_document_of_the_run_continues_nothing(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
        person: User,
    ) -> None:
        # DB 299: no Work continues a cancelled run's conversation.
        run = _ended_run(container, project, project_session)
        decision, document = _registered(session, container, project, run, DECISION)
        survey, _ = _registered(session, container, project, run, NOTICE, SURVEY_PATH)
        records = container.record_service()

        records.cancel(project, [survey.id], person, "cancel the run")
        records.answer(document, "D1", person, "Tunnel")

        assert decision.done_cause_code == "answered"
        assert _continuations(session, project) == []
        assert (decision.consumed_at, survey.consumed_at) == (None, None)

    def test_a_document_done_already_stays_as_it_was_closed(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
        person: User,
    ) -> None:
        run = _ended_run(container, project, project_session)
        survey, _ = _registered(session, container, project, run, NOTICE)
        records = container.record_service()
        records.reviewed(survey, person)

        records.cancel(project, [survey.id], person, "cancel the run")

        assert survey.done_cause_code == "marked"

    def test_pilot_cancels_nothing(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
    ) -> None:
        run = _ended_run(container, project, project_session)
        survey, _ = _registered(session, container, project, run, NOTICE)
        with pytest.raises(InvalidOperationException) as refused:
            container.record_service().cancel(
                project, [survey.id], _agent(session), "cancel the run"
            )

        assert (refused.value.operation, refused.value.cause) == (
            "cancel the run",
            "a Cancel is a person's",
        )
        assert survey.done_at is None

    def test_an_archived_projects_run_is_refused(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
        person: User,
    ) -> None:
        run = _ended_run(container, project, project_session)
        survey, _ = _registered(session, container, project, run, NOTICE)
        project.archived = True
        session.flush()

        with pytest.raises(InvalidOperationException) as refused:
            container.record_service().cancel(
                project, [survey.id], person, "cancel the run"
            )

        assert refused.value.cause == "its project is archived"
        assert survey.done_at is None


class TestRecordServiceRelease:
    """The close that leaves no document of a work item's ended run open
    continues its conversation as a new work item in its transaction, every
    document of the run consumed by it, its Undo gone (decision 44; review 1;
    V11, V13)."""

    def test_the_last_close_continues_the_run_and_consumes_its_documents(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
        person: User,
    ) -> None:
        run = _ended_run(container, project, project_session)
        decision, document = _registered(session, container, project, run, DECISION)
        survey, _ = _registered(session, container, project, run, NOTICE, SURVEY_PATH)
        records = container.record_service()
        records.answer(document, "D1", person, "Tunnel")
        assert _continuations(session, project) == []
        assert records.offers_undo(decision)

        records.reviewed(survey, person)

        (work,) = _continuations(session, project)
        item = session.get_one(Item, work.id)
        continuation = session.get_one(models.Session, work.id)
        assert (item.kind_code, item.title, item.seq) == (
            "work",
            "Refining the camp",
            survey.seq + 1,
        )
        assert item.created_by_session_id == continuation.id
        assert item.done_at is None
        assert (work.trigger_item_id, work.trigger_code, work.repo) == (
            survey.id,
            None,
            "example/Example",
        )
        assert (
            continuation.kind_code,
            continuation.environment_id,
            continuation.conversation_id,
            continuation.cwd,
        ) == ("work", run.environment_id, "conv-1", run.cwd)
        assert _first_message(session, work) == CONTINUED.format(
            paths=f"{REGISTERED_PATH}, {SURVEY_PATH}"
        )
        for each in (decision, survey):
            assert each.consumed_session_id == continuation.id
            assert each.consumed_at is not None
            assert not records.offers_undo(each)
        with pytest.raises(InvalidOperationException) as refused:
            records.undo(decision)
        assert refused.value.cause == "a session has taken the item's answers"

    @pytest.mark.parametrize(
        ("text", "close"),
        [
            pytest.param(RECOMMENDED, "done", id="done"),
            pytest.param(DECISION, "answer", id="the-answer-that-closes-it"),
            pytest.param(ACTION, "done_action", id="the-done-that-closes-it"),
            pytest.param(NOTICE, "reviewed", id="reviewed"),
        ],
    )
    def test_each_close_of_the_last_document_continues_the_run(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
        person: User,
        text: str,
        close: str,
    ) -> None:
        run = _ended_run(container, project, project_session)
        item, document = _registered(session, container, project, run, text)
        records = container.record_service()

        if close == "answer":
            records.answer(document, "D1", person, "Tunnel")
        elif close == "done_action":
            records.done_action(document, "A1", person)
        else:
            getattr(records, close)(item, person)

        (work,) = _continuations(session, project)
        assert work.trigger_item_id == item.id
        assert item.consumed_session_id == work.id

    def test_a_document_whose_read_failed_is_named_could_not_be_read(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
        person: User,
    ) -> None:
        run = _ended_run(container, project, project_session)
        _, document = _registered(session, container, project, run, DECISION)
        documents = container.document_service()
        unread = documents.register(project, run, SURVEY_PATH).item
        documents.fail_read(session.get_one(Document, unread.id))
        records = container.record_service()
        records.answer(document, "D1", person, "Tunnel")

        records.reviewed(unread, person)

        (work,) = _continuations(session, project)
        assert _first_message(session, work) == (
            CONTINUED.format(paths=REGISTERED_PATH)
            + f"\nCould not be read: {SURVEY_PATH}."
        )
        assert unread.consumed_session_id == work.id

    def test_with_every_read_failed_its_message_names_them_alone(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
        person: User,
    ) -> None:
        run = _ended_run(container, project, project_session)
        documents = container.document_service()
        unread = documents.register(project, run, SURVEY_PATH).item
        documents.fail_read(session.get_one(Document, unread.id))

        container.record_service().reviewed(unread, person)

        (work,) = _continuations(session, project)
        assert _first_message(session, work) == f"Could not be read: {SURVEY_PATH}."

    def test_an_answer_that_leaves_the_last_document_open_continues_nothing(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
        person: User,
    ) -> None:
        run = _ended_run(container, project, project_session)
        item, document = _registered(session, container, project, run, TWO_ASKS)

        container.record_service().answer(document, "D1", person, "Dome")

        assert _continuations(session, project) == []
        assert item.consumed_at is None

    def test_a_run_not_ended_continues_nothing(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
        person: User,
    ) -> None:
        container.record_service().place_work(
            project, project_session, "Refining the camp", repo="example/Example"
        )
        item, document = _registered(
            session, container, project, project_session, DECISION
        )

        container.record_service().answer(document, "D1", person, "Tunnel")

        assert item.done_at is not None
        assert _continuations(session, project) == []
        assert item.consumed_at is None

    def test_finishs_close_continues_nothing_nor_does_a_later_close(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
        person: User,
    ) -> None:
        # Review 4: Finish's close ends the round trip.
        run = _ended_run(container, project, project_session)
        decision, document = _registered(session, container, project, run, DECISION)
        survey, _ = _registered(session, container, project, run, NOTICE, SURVEY_PATH)
        records = container.record_service()
        records.answer(document, "D1", person, "Tunnel")

        records.close_unanswered(project, person, FINISH)
        records.undo(decision)
        records.answer(document, "D1", person, "Dome")

        assert survey.done_cause_code == "finished"
        assert _continuations(session, project) == []
        assert (decision.consumed_at, survey.consumed_at) == (None, None)

    def test_the_consumption_moves_the_project_once_it_commits(
        self,
        session: DbSession,
        container: ServiceContainer,
        engine_events: list[EngineEvent],
        project: Project,
        project_session: models.Session,
        person: User,
    ) -> None:
        run = _ended_run(container, project, project_session)
        item, _ = _registered(session, container, project, run, NOTICE)
        clear_after_commit_callbacks()

        with scoped_session(container):
            container.record_service().reviewed(item, person)
            assert engine_events == []

        assert item.consumed_at is not None
        assert ProjectChanged(project.id) in engine_events

    def test_in_an_archived_project_the_last_close_is_refused(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
        person: User,
    ) -> None:
        run = _ended_run(container, project, project_session)
        item, _ = _registered(session, container, project, run, NOTICE)
        project.archived = True
        session.flush()

        with pytest.raises(InvalidOperationException) as refused:
            container.record_service().reviewed(item, person)

        # Refused as every close there is (D012), before it would continue.
        path = tree_path(project, session.get_one(Document, item.id).path)
        assert refused.value.operation == f"mark {path} Reviewed"
        assert refused.value.cause == "its project is archived"
        assert _continuations(session, project) == []


class TestRecordServiceRetryWriteBacks:
    """A Resume of a continuation owes again the write-backs the controller
    refused of the documents it carries (F125)."""

    def test_the_refused_write_backs_it_carries_are_owed_again(
        self,
        session: DbSession,
        container: ServiceContainer,
        engine_events: list[EngineEvent],
        project: Project,
        project_session: models.Session,
        person: User,
    ) -> None:
        run = _ended_run(container, project, project_session)
        item, document = _registered(session, container, project, run, NOTICE)
        # Another run's document, refused: no continuation carries it.
        other = models.Session(
            project_id=project.id,
            environment_id=run.environment_id,
            kind_code="work",
            cwd="/work/Example",
            token_hash="2" * 64,
            state_code=SessionState.IDLE,
        )
        session.add(other)
        session.flush()
        _, elsewhere = _registered(session, container, project, other, NOTICE)
        records = container.record_service()
        records.reviewed(item, person)
        records.reviewed(session.get_one(Item, elsewhere.id), person)
        documents = container.document_service()
        documents.refuse_write_back(document)
        documents.refuse_write_back(elsewhere)
        (work,) = _continuations(session, project)
        clear_after_commit_callbacks()

        with scoped_session(container):
            records.retry_write_backs(work.id)

        assert document.write_back_refused_at is None
        assert owes_write_back(item, document)
        assert elsewhere.write_back_refused_at is not None
        assert _owed_events(engine_events) == [WriteBackOwed(run.id)]

    def test_with_none_refused_it_changes_nothing(
        self,
        session: DbSession,
        container: ServiceContainer,
        engine_events: list[EngineEvent],
        project: Project,
        project_session: models.Session,
        person: User,
    ) -> None:
        run = _ended_run(container, project, project_session)
        item, document = _registered(session, container, project, run, NOTICE)
        container.record_service().reviewed(item, person)
        container.document_service().wrote_back(document)
        (work,) = _continuations(session, project)
        clear_after_commit_callbacks()

        with scoped_session(container):
            container.record_service().retry_write_backs(work.id)

        assert document.written_back_at is not None
        assert _owed_events(engine_events) == []


class TestResumeMessage:
    def test_it_names_the_documents_written_back_then_those_not_read(self) -> None:
        assert resume_message(["/work/a.md", "/work/b.md"], ["/work/c.md"]) == (
            "Your documents were answered and written back in place: /work/a.md,"
            " /work/b.md. Read the answers and continue.\n"
            "Could not be read: /work/c.md."
        )

    def test_each_line_only_when_it_names_one(self) -> None:
        assert resume_message(["/work/a.md"], []) == (
            "Your documents were answered and written back in place: /work/a.md."
            " Read the answers and continue."
        )
        assert resume_message([], ["/work/c.md", "/work/d.md"]) == (
            "Could not be read: /work/c.md, /work/d.md."
        )
