"""The close of an item of Pilot's own that places the job after it, which its Undo withdraws before its brief (DB decision 45; F14.1; V24, V29)."""

import uuid

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app import models
from app.engine.record_close import close_starts_work
from app.exceptions import InvalidOperationException
from app.models import Document, Environment, Item, Project, User
from app.models.reference import AnswerChannel, SessionState
from app.services.container import ServiceContainer
from app.services.job_service import NEXT_TITLE
from app.services.timeline_status import waiting_on
from app.services.working_on_reading import Reading
from tests.engine.record.support import (
    ACTION,
    DECISION,
    FINISH,
    NOTICE,
    RECOMMENDED,
    REVIEW,
    SETTLED,
    SURVEY_PATH,
    TWO_ASKS,
    _agent,
    _bear,
    _block,
    _brain,
    _continuations,
    _ended_run,
    _jobs_after,
    _registered,
    _stopped_work,
)
from tests.support.statements import sent


@pytest.mark.usefixtures("placing")
class TestRecordServiceItemDone:
    """A person's close of an item of Pilot's own places one job after it,
    its trigger item the item, in the close's transaction (DB decision 45;
    F59; V01, V24)."""

    @pytest.mark.parametrize(
        ("kind", "text", "close"),
        [
            pytest.param("decision", DECISION, "answer", id="answered"),
            pytest.param("action", ACTION, "done_action", id="an-actions-done"),
            pytest.param("document", RECOMMENDED, "done", id="a-documents-done"),
            pytest.param("review", REVIEW, "reviewed", id="a-reviews-reviewed"),
        ],
    )
    def test_a_persons_close_places_the_job_after_it(
        self,
        session: DbSession,
        container: ServiceContainer,
        opened: Project,
        person: User,
        kind: str,
        text: str,
        close: str,
    ) -> None:
        item, document = _bear(
            session, container, opened, _brain(session, opened), kind, "Camp", text
        )
        records = container.record_service()

        match close:
            case "answer":
                records.answer(document, "D1", person, "Tunnel")
            case "done_action":
                records.done_action(document, "A1", person)
            case "done":
                records.done(item, person)
            case "reviewed":
                records.reviewed(item, person)

        (job,) = _jobs_after(session, item)
        line = session.get_one(Item, job.id)
        assert (job.kind_code, line.title, line.kind_code) == (
            "job",
            NEXT_TITLE,
            "work",
        )
        assert line.seq == item.seq + 1

    @pytest.mark.parametrize(
        ("kind", "text", "close", "cause"),
        [
            pytest.param("decision", DECISION, "answer", "answered", id="answered"),
            pytest.param("document", RECOMMENDED, "done", "marked", id="done"),
            pytest.param("review", REVIEW, "reviewed", "marked", id="reviewed"),
        ],
    )
    def test_a_close_the_chat_records_on_a_persons_behalf_places_none(
        self,
        session: DbSession,
        container: ServiceContainer,
        opened: Project,
        person: User,
        kind: str,
        text: str,
        close: str,
        cause: str,
    ) -> None:
        """The person's close, the chat's own turn carrying it out (P-182)."""
        item, document = _bear(
            session, container, opened, _brain(session, opened), kind, "Camp", text
        )
        records = container.record_service()

        chat = item.created_by_session_id

        match close:
            case "answer":
                records.answer(
                    document,
                    "D1",
                    person,
                    "Tunnel",
                    via=AnswerChannel.CHAT,
                    session_id=chat,
                )
            case "done":
                records.done(item, person, via=AnswerChannel.CHAT, session_id=chat)
            case "reviewed":
                records.reviewed(item, person, via=AnswerChannel.CHAT, session_id=chat)

        assert (item.done_cause_code, item.done_by_user_id) == (cause, person.id)
        assert _jobs_after(session, item) == []

    def test_a_notices_read_and_pilots_own_done_place_none(
        self,
        session: DbSession,
        container: ServiceContainer,
        opened: Project,
        person: User,
    ) -> None:
        brain = _brain(session, opened)
        notice, _ = _bear(
            session, container, opened, brain, "notice", "Palette", NOTICE
        )
        settled, _ = _bear(
            session, container, opened, brain, "document", "Camp plan", SETTLED
        )
        records = container.record_service()

        records.read(notice, person)
        records.done(settled, _agent(session))

        assert (notice.done_cause_code, settled.done_cause_code) == (
            "marked",
            "settled",
        )
        assert _jobs_after(session, notice) == _jobs_after(session, settled) == []

    def test_an_answer_that_leaves_the_item_open_places_none(
        self,
        session: DbSession,
        container: ServiceContainer,
        opened: Project,
        person: User,
    ) -> None:
        item, document = _bear(
            session,
            container,
            opened,
            _brain(session, opened),
            "document",
            "Camp plan",
            TWO_ASKS,
        )

        container.record_service().answer(document, "D1", person, "Tunnel")

        assert item.done_at is None
        assert _jobs_after(session, item) == []

    def test_an_item_a_workers_session_added_places_none(
        self,
        session: DbSession,
        container: ServiceContainer,
        opened: Project,
        person: User,
        project_session: models.Session,
    ) -> None:
        item, document = _bear(
            session,
            container,
            opened,
            project_session,
            "decision",
            "Which tent?",
            DECISION,
        )

        container.record_service().answer(document, "D1", person, "Tunnel")

        assert item.done_cause_code == "answered"
        assert _jobs_after(session, item) == []

    def test_finishs_close_places_none(
        self,
        session: DbSession,
        container: ServiceContainer,
        opened: Project,
        person: User,
    ) -> None:
        item, _ = _bear(
            session,
            container,
            opened,
            _brain(session, opened),
            "decision",
            "Which tent?",
            DECISION,
        )

        container.record_service().close_unanswered(opened, person, FINISH)

        assert item.done_cause_code == "finished"
        assert _jobs_after(session, item) == []


def _starting(session: DbSession, project: Project, *items: Item) -> set[uuid.UUID]:
    """Which of `items`, `project`'s, `close_starts_work` reads as starting
    work, each with its document."""
    return close_starts_work(
        session,
        project,
        [(item, session.get(Document, item.id)) for item in items],
    )


@pytest.mark.usefixtures("placing")
class TestCloseStartsWork:
    """The page's reading of whether a person's close starts Pilot's work
    (F59.3), as the close then does: each case closes the item it reads."""

    @pytest.mark.parametrize(
        ("kind", "text", "close"),
        [
            pytest.param("decision", DECISION, "answer", id="answered"),
            pytest.param("action", ACTION, "done_action", id="an-actions-done"),
            pytest.param("document", RECOMMENDED, "done", id="a-documents-done"),
            pytest.param("review", REVIEW, "reviewed", id="a-reviews-reviewed"),
        ],
    )
    def test_an_item_of_pilots_own_starts_work_as_its_close_places_the_job(
        self,
        session: DbSession,
        container: ServiceContainer,
        opened: Project,
        person: User,
        kind: str,
        text: str,
        close: str,
    ) -> None:
        item, document = _bear(
            session, container, opened, _brain(session, opened), kind, "Camp", text
        )
        records = container.record_service()

        assert _starting(session, opened, item) == {item.id}

        match close:
            case "answer":
                records.answer(document, "D1", person, "Tunnel")
            case "done_action":
                records.done_action(document, "A1", person)
            case "done":
                records.done(item, person)
            case "reviewed":
                records.reviewed(item, person)

        assert len(_jobs_after(session, item)) == 1
        assert _starting(session, opened, item) == set()

    def test_a_notice_of_pilots_own_and_a_workers_item_start_none_as_their_close(
        self,
        session: DbSession,
        container: ServiceContainer,
        opened: Project,
        project_session: models.Session,
        person: User,
    ) -> None:
        notice, _ = _bear(
            session,
            container,
            opened,
            _brain(session, opened),
            "notice",
            "Palette",
            NOTICE,
        )
        workers, document = _bear(
            session, container, opened, project_session, "decision", "Tent", DECISION
        )
        records = container.record_service()

        assert _starting(session, opened, notice, workers) == set()

        records.read(notice, person)
        records.answer(document, "D1", person, "Tunnel")

        assert _jobs_after(session, notice) == _jobs_after(session, workers) == []

    def test_an_archived_projects_items_start_none(
        self,
        session: DbSession,
        container: ServiceContainer,
        opened: Project,
    ) -> None:
        item, _ = _bear(
            session,
            container,
            opened,
            _brain(session, opened),
            "decision",
            "Tent",
            DECISION,
        )
        opened.archived = True
        session.flush()

        assert _starting(session, opened, item) == set()

    def test_the_last_open_document_of_an_ended_run_starts_work_as_its_close_continues_it(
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

        assert _starting(session, project, decision, survey) == set()

        records.answer(document, "D1", person, "Tunnel")

        assert _starting(session, project, decision, survey) == {survey.id}

        records.reviewed(survey, person)

        (work,) = _continuations(session, project)
        assert work.trigger_item_id == survey.id

    def test_a_document_of_a_run_not_ended_starts_none_as_its_close(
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

        assert _starting(session, project, item) == set()

        container.record_service().answer(document, "D1", person, "Tunnel")

        assert _continuations(session, project) == []

    def test_a_document_of_a_cancelled_run_starts_none_as_its_close(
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
        records.cancel(project, [survey.id], person, "cancel the run")

        assert _starting(session, project, decision) == set()

        records.answer(document, "D1", person, "Tunnel")

        assert _continuations(session, project) == []

    def test_a_document_of_a_conversation_closed_for_good_starts_none_as_its_close(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
        environment: Environment,
        person: User,
    ) -> None:
        run = _ended_run(container, project, project_session)
        decision, document = _registered(session, container, project, run, DECISION)
        later = _stopped_work(session, container, project, environment, "conv-1")
        records = container.record_service()
        assert _starting(session, project, decision) == {decision.id}

        records.close_work(project, later.id, person, "close Renaming")

        assert _starting(session, project, decision) == set()

        records.answer(document, "D1", person, "Tunnel")

        assert _continuations(session, project) == []

    def test_items_it_can_find_nothing_for_send_no_statement(
        self,
        session: DbSession,
        container: ServiceContainer,
        opened: Project,
        person: User,
    ) -> None:
        brain = _brain(session, opened)
        notice, _ = _bear(
            session, container, opened, brain, "notice", "Palette", NOTICE
        )
        done, _ = _bear(session, container, opened, brain, "notice", "Lake", NOTICE)
        container.record_service().read(done, person)
        items = [
            (notice, session.get(Document, notice.id)),
            (done, session.get(Document, done.id)),
        ]

        with sent(session) as each:
            assert close_starts_work(session, opened, items) == set()

        assert each.texts == []


@pytest.mark.usefixtures("placing")
class TestRecordServiceItemDoneUndo:
    """The item keeps Undo until its job's brief goes out, which consumes
    it; an Undo before then withdraws the job (F14.1; V29)."""

    @pytest.fixture
    def paused(self, session: DbSession, opened: Project) -> Project:
        opened.paused = True
        session.flush()
        return opened

    def _answered(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        person: User,
    ) -> Item:
        item, document = _bear(
            session,
            container,
            project,
            _brain(session, project),
            "decision",
            "Which tent?",
            DECISION,
        )
        container.record_service().answer(document, "D1", person, "Tunnel")
        return item

    def test_once_its_brief_went_out_the_item_is_consumed_and_takes_no_undo(
        self,
        session: DbSession,
        container: ServiceContainer,
        opened: Project,
        person: User,
    ) -> None:
        """Placed in an idle project, the job is briefed at once, in the
        close's transaction."""
        item = self._answered(session, container, opened, person)
        (job,) = _jobs_after(session, item)
        records = container.record_service()

        assert (job.state_code, job.turns) == (SessionState.STARTING, 1)
        assert (item.consumed_session_id, item.consumed_at) == (
            job.id,
            job.turn_started_at,
        )
        assert records.offers_undo(item) is False
        with pytest.raises(InvalidOperationException) as refused:
            records.undo(item)
        assert refused.value.cause == "a session has taken the item's answers"

    def test_while_its_job_is_held_the_item_keeps_undo(
        self,
        session: DbSession,
        container: ServiceContainer,
        paused: Project,
        person: User,
    ) -> None:
        item = self._answered(session, container, paused, person)
        (job,) = _jobs_after(session, item)

        assert (job.state_code, job.turns) == (SessionState.HELD, 0)
        assert item.consumed_at is None
        assert container.record_service().offers_undo(item) is True

    def test_an_undo_withdraws_the_held_job_which_never_starts(
        self,
        session: DbSession,
        container: ServiceContainer,
        paused: Project,
        person: User,
    ) -> None:
        item = self._answered(session, container, paused, person)
        (job,) = _jobs_after(session, item)
        records = container.record_service()

        records.undo(item)

        (job,) = _jobs_after(session, item)
        line = session.get_one(Item, job.id)
        assert item.done_at is None
        assert _block(session, session.get_one(Document, item.id), "D1").answer is None
        assert (job.state_code, job.turns, job.stopped_by_user_id) == (
            SessionState.STOPPED,
            0,
            None,
        )
        assert (line.done_cause_code, line.done_by_user_id) == ("withdrawn", None)
        assert line.done_at == job.stopped_at
        assert records.offers_undo(line) is False
        assert session.scalars(
            select(Item.id).where(
                Item.project_id == paused.id, waiting_on(person, Reading(session))
            )
        ).all() == [item.id]

    def test_the_items_next_close_places_another_job(
        self,
        session: DbSession,
        container: ServiceContainer,
        paused: Project,
        person: User,
    ) -> None:
        item = self._answered(session, container, paused, person)
        records = container.record_service()
        records.undo(item)

        records.answer(session.get_one(Document, item.id), "D1", person, "Dome")

        withdrawn, placed = _jobs_after(session, item)
        assert (withdrawn.state_code, placed.state_code) == (
            SessionState.STOPPED,
            SessionState.HELD,
        )
        assert session.get_one(Item, placed.id).done_at is None

    def test_an_undo_of_an_item_with_no_job_withdraws_none(
        self,
        session: DbSession,
        container: ServiceContainer,
        paused: Project,
        person: User,
        project_session: models.Session,
    ) -> None:
        item, document = _bear(
            session,
            container,
            paused,
            project_session,
            "decision",
            "Which tent?",
            DECISION,
        )
        records = container.record_service()
        records.answer(document, "D1", person, "Tunnel")

        records.undo(item)

        assert item.done_at is None
        assert _jobs_after(session, item) == []
