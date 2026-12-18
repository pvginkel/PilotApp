"""The record's own writes (design 1 §6.4, F32.4): the archive question and a person's fold."""

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app import models
from app.database import scoped_session
from app.engine.bus import EngineEvent, ProjectChanged
from app.exceptions import InvalidOperationException
from app.models import Document, Item, Project, User, Wait, Work
from app.models.reference import ProjectState, WorkTrigger
from app.services.container import ServiceContainer
from tests.engine.record.support import (
    ACTION,
    DECISION,
    FINISH,
    NOTICE,
    RECOMMENDED,
    REVIEW,
    TWO_ASKS,
    _bear,
    _block,
    _done,
    _ended_run,
    _registered,
    _waiting,
)
from tests.support.working_on import Camp


def _question(
    session: DbSession, container: ServiceContainer, project: Project
) -> tuple[Item, Document]:
    question = container.document_service().bear_archive_question(project)
    return question, session.get_one(Document, question.id)


class TestRecordServiceArchiveQuestion:
    """The archive question, the server's one question after a finish, takes
    Archive or Keep, closes no job's way and takes no Undo (DB 263 to 265)."""

    @pytest.mark.parametrize(
        ("answer", "to"), [("Tunnel", None), ("Agree", None), ("deferred", "plan")]
    )
    def test_it_takes_archive_or_keep_alone(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        person: User,
        answer: str,
        to: str | None,
    ) -> None:
        question, document = _question(session, container, project)
        text = document.published_text

        with pytest.raises(InvalidOperationException) as refused:
            container.record_service().answer(document, "D1", person, answer, to=to)

        assert refused.value.cause == "an archive question is answered Archive or Keep"
        assert _done(question) == (None, None, None)
        assert document.published_text == text

    @pytest.mark.parametrize("answer", ["Archive", "Keep", " Keep "])
    def test_its_answer_is_its_done_by_the_person_and_places_no_job(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        person: User,
        answer: str,
    ) -> None:
        question, document = _question(session, container, project)

        container.record_service().answer(document, "D1", person, answer)

        assert question.done_cause_code == "answered"
        assert question.done_by_user_id == person.id
        assert question.kind_code == "archive_question"
        assert _block(session, document, "D1").answer == answer.strip()
        assert session.scalars(select(Work)).all() == []

    @pytest.mark.parametrize("state", [ProjectState.DRAFT, ProjectState.OPEN])
    def test_it_offers_no_undo_where_its_project_would(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        person: User,
        state: ProjectState,
    ) -> None:
        question, document = _question(session, container, project)
        records = container.record_service()
        records.answer(document, "D1", person, "Keep")
        project.state_code = state
        project.slug = None if state is ProjectState.DRAFT else "camp"
        session.flush()

        assert records.offers_undo(question) is False
        with pytest.raises(InvalidOperationException) as refused:
            records.undo(question)

        assert refused.value.operation == f"undo item {question.id}"
        assert refused.value.cause == "an archive question offers no undo"
        assert question.done_cause_code == "answered"
        assert _block(session, document, "D1").answer == "Keep"

    def test_finishs_close_of_it_offers_no_undo(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        person: User,
    ) -> None:
        question, _ = _question(session, container, project)
        records = container.record_service()
        records.close_unanswered(project, person, FINISH)
        project.state_code = ProjectState.OPEN
        project.slug = "camp"
        session.flush()

        assert question.done_cause_code == "finished"
        with pytest.raises(InvalidOperationException) as refused:
            records.undo(question)

        assert refused.value.cause == "an archive question offers no undo"

    @pytest.mark.parametrize("answer", ["Archive", "Keep"])
    def test_its_close_answers_the_open_question_by_the_user(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        person: User,
        answer: str,
    ) -> None:
        question, document = _question(session, container, project)

        container.record_service().close_archive_question(project, person, answer)

        assert (question.done_cause_code, question.done_by_user_id) == (
            "answered",
            person.id,
        )
        block = _block(session, document, "D1")
        assert (block.answer, block.answered_by_user_id) == (answer, person.id)

    def test_its_close_leaves_a_done_question_as_it_was_and_a_project_without_one(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        person: User,
    ) -> None:
        records = container.record_service()
        records.close_archive_question(project, person, "Keep")
        question, document = _question(session, container, project)
        records.answer(document, "D1", person, "Keep")
        answered = _done(question)

        records.close_archive_question(project, person, "Archive")

        assert _done(question) == answered
        assert _block(session, document, "D1").answer == "Keep"


class TestRecordServiceFold:
    """A person's fold of an open item and their unfold (F12.3; DB 316 to
    321): the item's own, taken on what the timeline draws as a box, cleared
    by every close, and nothing of the store's tree."""

    @pytest.mark.parametrize(
        ("kind", "text"),
        [
            ("decision", DECISION),
            ("action", ACTION),
            ("notice", NOTICE),
            ("review", REVIEW),
            ("document", TWO_ASKS),
        ],
    )
    def test_a_prose_item_folds_and_unfolds(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
        kind: str,
        text: str,
    ) -> None:
        item, document = _bear(
            session, container, project, project_session, kind, "Camp", text
        )
        records = container.record_service()

        records.fold(project, item, True)
        session.refresh(item)
        assert item.folded is True
        assert document.published_text == text

        records.fold(project, item, False)
        session.refresh(item)
        assert item.folded is False
        assert _done(item) == (None, None, None)

    def test_the_archive_question_folds(
        self, session: DbSession, container: ServiceContainer, project: Project
    ) -> None:
        question = container.document_service().bear_archive_question(project)

        container.record_service().fold(project, question, True)

        session.refresh(question)
        assert question.folded is True

    def test_a_work_items_run_the_setups_job_and_a_wait_fold(
        self, session: DbSession, container: ServiceContainer, person: User
    ) -> None:
        camp = Camp(container, session)
        run = camp.worker()
        setup = camp.job_on(None, WorkTrigger.SETUP)
        wait = camp.wait(run)
        records = container.record_service()

        for item in (camp.line(run), camp.line(setup), wait):
            records.fold(camp.project, item, True)
            session.refresh(item)
            assert item.folded is True

    def test_a_fold_that_stands_already_changes_nothing(
        self,
        session: DbSession,
        container: ServiceContainer,
        engine_events: list[EngineEvent],
        project: Project,
        project_session: models.Session,
    ) -> None:
        item, _ = _bear(
            session, container, project, project_session, "notice", "Camp", NOTICE
        )
        records = container.record_service()
        with scoped_session(container):
            records.fold(project, item, True)
        engine_events.clear()

        with scoped_session(container):
            records.fold(project, item, True)
        assert item.folded is True
        with scoped_session(container):
            records.fold(project, item, False)
            records.fold(project, item, False)

        assert item.folded is False
        assert engine_events == [ProjectChanged(project.id)]

    @pytest.mark.parametrize("folded", [True, False])
    def test_it_tells_the_projects_screens_and_moves_nothing_of_the_tree(
        self,
        session: DbSession,
        container: ServiceContainer,
        engine_events: list[EngineEvent],
        project: Project,
        project_session: models.Session,
        folded: bool,
    ) -> None:
        item, _ = _bear(
            session, container, project, project_session, "notice", "Camp", NOTICE
        )
        records = container.record_service()
        if not folded:
            records.fold(project, item, True)
        with scoped_session(container):
            pass
        engine_events.clear()
        timeline = container.view_service().timeline(project)

        with scoped_session(container):
            records.fold(project, item, folded)
            assert engine_events == []

        assert engine_events == [ProjectChanged(project.id)]
        assert container.view_service().timeline(project) == timeline
        assert "folded" not in timeline.text

    def test_the_opening_does_not_fold(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        person: User,
    ) -> None:
        opening = container.document_service().bear_opening(
            project, "Camp", person, "Let's camp.\n"
        )

        with pytest.raises(InvalidOperationException) as refused:
            container.record_service().fold(project, opening, True)

        assert refused.value.message == (
            f"Cannot fold item {opening.id} because the opening does not fold"
        )
        assert opening.folded is False

    def test_a_job_on_another_item_and_a_retried_job_do_not_fold(
        self, session: DbSession, container: ServiceContainer, person: User
    ) -> None:
        camp = Camp(container, session)
        run = camp.worker()
        camp.ended(run)
        job = camp.job_after(run)
        setup = camp.job_on(None, WorkTrigger.SETUP)
        camp.retried(setup)
        records = container.record_service()

        with pytest.raises(InvalidOperationException) as on_another:
            records.fold(camp.project, camp.line(job), True)
        with pytest.raises(InvalidOperationException) as retried:
            records.fold(camp.project, camp.line(setup), True)

        assert on_another.value.cause == "a job shows on the item it follows from"
        assert retried.value.cause == "a retried job is a line"
        assert camp.line(job).folded is False
        assert camp.line(setup).folded is False

    @pytest.mark.parametrize("folded", [True, False])
    def test_a_done_item_takes_neither(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
        person: User,
        folded: bool,
    ) -> None:
        item, _ = _bear(
            session, container, project, project_session, "notice", "Camp", NOTICE
        )
        records = container.record_service()
        records.read(item, person)

        with pytest.raises(InvalidOperationException) as refused:
            records.fold(project, item, folded)

        act = "fold" if folded else "unfold"
        assert refused.value.message == (
            f"Cannot {act} item {item.id} because the item is done"
        )
        assert item.folded is False

    @pytest.mark.parametrize("folded", [True, False])
    def test_an_archived_projects_item_takes_neither(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
        folded: bool,
    ) -> None:
        item, _ = _bear(
            session, container, project, project_session, "notice", "Camp", NOTICE
        )
        records = container.record_service()
        records.fold(project, item, True)
        project.archived = True
        session.flush()

        with pytest.raises(InvalidOperationException) as refused:
            records.fold(project, item, folded)

        assert refused.value.cause == "its project is archived"
        session.refresh(item)
        assert item.folded is True

    @pytest.mark.parametrize(
        ("close", "kind", "text"),
        [
            ("answer", "decision", DECISION),
            ("done_action", "action", ACTION),
            ("done", "document", RECOMMENDED),
            ("read", "notice", NOTICE),
            ("reviewed", "review", NOTICE),
            ("finish", "decision", DECISION),
        ],
    )
    def test_a_prose_items_close_clears_it_and_its_undo_brings_it_back_unfolded(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
        person: User,
        close: str,
        kind: str,
        text: str,
    ) -> None:
        item, document = _bear(
            session, container, project, project_session, kind, "Camp", text
        )
        records = container.record_service()
        records.fold(project, item, True)

        if close == "answer":
            records.answer(document, "D1", person, "Dome")
        elif close == "done_action":
            records.done_action(document, "A1", person)
        elif close == "finish":
            records.close_unanswered(project, person, FINISH)
        else:
            getattr(records, close)(item, person)

        session.refresh(item)
        assert item.done_at is not None
        assert item.folded is False
        if close != "finish":
            records.undo(item)
            session.refresh(item)
            assert (item.done_at, item.folded) == (None, False)

    def test_a_cancel_clears_it(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
        person: User,
    ) -> None:
        run = _ended_run(container, project, project_session)
        asked, _ = _registered(session, container, project, run, TWO_ASKS)
        records = container.record_service()
        records.fold(project, asked, True)

        records.cancel(project, [asked.id], person, "cancel the run")

        session.refresh(asked)
        assert (asked.done_cause_code, asked.folded) == ("cancelled", False)

    def test_a_turns_end_and_a_waits_close_clear_it(
        self, session: DbSession, container: ServiceContainer, person: User
    ) -> None:
        camp = Camp(container, session)
        run = camp.worker()
        wait = camp.wait(run)
        records = container.record_service()
        records.fold(camp.project, camp.line(run), True)
        records.fold(camp.project, wait, True)

        camp.ended(run)
        container.wait_service().close(
            camp.project, session.get_one(Wait, wait.id), camp.pilot(), run.id, "Open"
        )

        for item in (camp.line(run), wait):
            session.refresh(item)
            assert item.done_at is not None
            assert item.folded is False

    def test_the_archive_questions_close_clears_it(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        person: User,
    ) -> None:
        question = container.document_service().bear_archive_question(project)
        records = container.record_service()
        records.fold(project, question, True)

        records.close_archive_question(project, person, "Keep")

        session.refresh(question)
        assert (question.done_cause_code, question.folded) == ("answered", False)

    def test_a_publish_of_its_text_leaves_it(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
        person: User,
    ) -> None:
        item, document = _bear(
            session, container, project, project_session, "document", "Camp", TWO_ASKS
        )
        records = container.record_service()
        records.fold(project, item, True)

        records.answer(document, "D1", person, "Dome")

        session.refresh(item)
        assert (item.done_at, item.folded) == (None, True)

    def test_a_fold_changes_nothing_of_what_waits(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
        person: User,
    ) -> None:
        item, _ = _bear(
            session, container, project, project_session, "decision", "Camp", DECISION
        )
        waits = _waiting(session, project, person)
        assert waits == [item.id]

        container.record_service().fold(project, item, True)

        assert _waiting(session, project, person) == waits
