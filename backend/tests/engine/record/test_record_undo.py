"""The record's own writes: undo (design 1 §6.4, F32.4)."""

from datetime import UTC, datetime

import pytest
from sqlalchemy import event
from sqlalchemy.orm import Session as DbSession

from app import models
from app.exceptions import InvalidOperationException
from app.models import Document, Item, Project, User
from app.models.reference import VersionCause
from app.services.container import ServiceContainer
from tests.engine.record.support import (
    ACTION,
    DECISION,
    NOTICE,
    RECOMMENDED,
    SETTLED,
    _agent,
    _bear,
    _block,
    _done,
    _versions,
    _writer_without_the_block,
)


class TestRecordServiceUndo:
    def test_undo_clears_a_one_ask_items_answer(
        self,
        session: DbSession,
        container: ServiceContainer,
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
        records = container.record_service()
        records.answer(document, "D1", person, "Tunnel", note="Room for six.")

        records.undo(item)

        assert _done(item) == (None, None, None)
        assert document.published_text == DECISION
        assert _block(session, document, "D1").answer is None

    def test_undo_of_an_actions_done_clears_it(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
        person: User,
    ) -> None:
        item, document = _bear(
            session,
            container,
            project,
            project_session,
            "action",
            "Put the key into OpenBao",
            ACTION,
        )
        records = container.record_service()
        records.done_action(document, "A1", person, note="Stored.")

        records.undo(item)

        assert _done(item) == (None, None, None)
        assert document.published_text == ACTION

    def test_undo_restores_no_answer_of_pilots(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
        person: User,
    ) -> None:
        pre_ruled = DECISION.replace(
            "recommend: Dome\n",
            "recommend: Dome\nanswer: Dome\nby: agent\nat: 2026-10-12T09:30:00Z\n",
        )
        item, document = _bear(
            session,
            container,
            project,
            project_session,
            "decision",
            "Which tent?",
            pre_ruled,
        )
        records = container.record_service()
        records.answer(document, "D1", person, "Tunnel")

        records.undo(item)

        assert document.published_text == DECISION

    def test_undo_of_a_mark_leaves_the_text(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
        person: User,
    ) -> None:
        item, document = _bear(
            session,
            container,
            project,
            project_session,
            "notice",
            "The palette",
            NOTICE,
        )
        records = container.record_service()
        records.read(item, person)
        published_at = document.published_at

        records.undo(item)

        assert _done(item) == (None, None, None)
        assert (document.published_text, document.published_at) == (
            NOTICE,
            published_at,
        )

    def test_undo_of_a_done_document_keeps_its_answers_and_version(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
        person: User,
    ) -> None:
        item, document = _bear(
            session,
            container,
            project,
            project_session,
            "document",
            "Camp plan",
            RECOMMENDED,
        )
        records = container.record_service()
        records.done(item, person)
        done = document.published_text

        records.undo(item)

        assert _done(item) == (None, None, None)
        assert document.published_text == done
        assert [cause for _, cause, _ in _versions(session, document)] == [
            VersionCause.BORN,
            VersionCause.DONE,
        ]

    def test_undo_of_pilots_settled_document_is_offered(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
    ) -> None:
        item, document = _bear(
            session,
            container,
            project,
            project_session,
            "document",
            "Camp plan",
            SETTLED,
        )
        records = container.record_service()
        records.done(item, _agent(session))

        records.undo(item)

        assert _done(item) == (None, None, None)
        assert document.published_text == SETTLED

    def test_undo_is_refused_once_a_session_took_the_item(
        self,
        session: DbSession,
        container: ServiceContainer,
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
        records = container.record_service()
        records.answer(document, "D1", person, "Tunnel")
        answered = document.published_text
        item.consumed_at = datetime.now(UTC)
        item.consumed_session_id = project_session.id
        session.flush()

        with pytest.raises(InvalidOperationException) as refused:
            records.undo(item)

        assert refused.value.cause == "a session has taken the item's answers"
        assert item.done_cause_code == "answered"
        assert document.published_text == answered

    def test_undo_is_refused_where_the_done_cause_offers_none(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
    ) -> None:
        item, _ = _bear(
            session,
            container,
            project,
            project_session,
            "decision",
            "Which tent?",
            DECISION,
        )
        item.done_at = datetime.now(UTC)
        item.done_cause_code = "finished"
        session.flush()

        with pytest.raises(InvalidOperationException) as refused:
            container.record_service().undo(item)

        assert refused.value.cause == "an item done as finished offers no undo"
        assert item.done_cause_code == "finished"

    def test_undo_is_refused_on_an_item_not_done(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
    ) -> None:
        item, _ = _bear(
            session,
            container,
            project,
            project_session,
            "decision",
            "Which tent?",
            DECISION,
        )

        with pytest.raises(InvalidOperationException) as refused:
            container.record_service().undo(item)

        assert refused.value.cause == "the item is not done"

    def test_undo_is_not_offered_on_work(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
    ) -> None:
        work = Item(
            project_id=project.id,
            seq=1,
            kind_code="work",
            title="Build the camp",
            created_by_session_id=project_session.id,
            done_at=datetime.now(UTC),
            done_cause_code="turn_ended",
        )
        session.add(work)
        session.flush()

        with pytest.raises(InvalidOperationException) as refused:
            container.record_service().undo(work)

        assert refused.value.cause == "a work item offers no undo"

    def test_a_refusal_of_the_writer_is_an_invalid_operation(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
        person: User,
        monkeypatch: pytest.MonkeyPatch,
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
        records = container.record_service()
        records.answer(document, "D1", person, "Tunnel")
        answered = document.published_text
        _writer_without_the_block(monkeypatch, "clear_answer", "D1")

        with pytest.raises(InvalidOperationException) as refused:
            records.undo(item)

        assert refused.value.message == (
            "Cannot undo the answer of block D1 because the text has no block D1"
        )
        assert document.published_text == answered


class TestRecordServiceOffersUndo:
    """`offers_undo` reads `undo`'s own rule (DB 164, F14.1)."""

    def _decision(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
    ) -> tuple[Item, Document]:
        return _bear(
            session,
            container,
            project,
            project_session,
            "decision",
            "Which tent?",
            DECISION,
        )

    def test_an_answered_item_offers_undo(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
        person: User,
    ) -> None:
        item, document = self._decision(session, container, project, project_session)
        records = container.record_service()
        records.answer(document, "D1", person, "Tunnel")

        assert records.offers_undo(item) is True

    def test_an_item_a_session_took_offers_none(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
        person: User,
    ) -> None:
        item, document = self._decision(session, container, project, project_session)
        records = container.record_service()
        records.answer(document, "D1", person, "Tunnel")
        item.consumed_at = datetime.now(UTC)
        item.consumed_session_id = project_session.id
        session.flush()

        assert records.offers_undo(item) is False

    def test_an_item_done_by_a_cause_that_offers_none_offers_none(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
    ) -> None:
        item, _ = self._decision(session, container, project, project_session)
        item.done_at = datetime.now(UTC)
        item.done_cause_code = "finished"
        session.flush()

        assert container.record_service().offers_undo(item) is False

    def test_an_open_item_offers_none(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
    ) -> None:
        item, _ = self._decision(session, container, project, project_session)

        assert container.record_service().offers_undo(item) is False

    def test_work_offers_none(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
    ) -> None:
        work = Item(
            project_id=project.id,
            seq=1,
            kind_code="work",
            title="Build the camp",
            created_by_session_id=project_session.id,
            done_at=datetime.now(UTC),
            done_cause_code="marked",
        )
        session.add(work)
        session.flush()

        assert container.record_service().offers_undo(work) is False

    def test_a_kind_and_a_cause_are_read_once_per_process(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
        person: User,
    ) -> None:
        # The timeline asks it of every done item of a project.
        items = []
        for title in ("Which tent?", "Which stove?"):
            item, document = _bear(
                session,
                container,
                project,
                project_session,
                "decision",
                title,
                DECISION,
            )
            container.record_service().answer(document, "D1", person, "Tunnel")
            items.append(item)
        container.references.reset()
        statements: list[str] = []

        def executed(conn: object, cursor: object, statement: str, *_: object) -> None:
            statements.append(statement)

        event.listen(session.get_bind(), "before_cursor_execute", executed)
        try:
            # A record service of each request's own.
            for _ in range(2):
                records = container.record_service()
                assert [records.offers_undo(item) for item in items] == [True, True]
        finally:
            event.remove(session.get_bind(), "before_cursor_execute", executed)

        assert sum("FROM item_kinds" in each for each in statements) == 1
        assert sum("FROM done_causes" in each for each in statements) == 1
