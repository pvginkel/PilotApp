"""The record's own writes: a person's answer, Done on an action, undo, Done on a document, Read and Reviewed (design 1 §6.4, F32.4), and the closes they refuse."""

import uuid
from datetime import datetime

import pytest
from sqlalchemy.orm import Session as DbSession

from app import models
from app.database import scoped_session
from app.engine.bus import EngineEvent
from app.engine.paths import tree_path
from app.engine.record import RecordService
from app.exceptions import InvalidOperationException, RecordNotFoundException
from app.models import Document, Item, Project, User
from app.models.reference import AnswerChannel
from app.services.container import ServiceContainer
from tests.engine.record.support import (
    ACTION,
    DECISION,
    FINISH,
    NOTICE,
    RECOMMENDED,
    SETTLED,
    _agent,
    _bear,
    _block,
    _done,
    _versions,
)
from tests.support.people import put_person

RESENT = [
    ("answer", "decision", DECISION),
    ("done_action", "action", ACTION),
    ("done", "document", RECOMMENDED),
    ("read", "notice", NOTICE),
    ("reviewed", "review", NOTICE),
]


"""Each close a person gives, with an item it closes."""


def _close(
    records: RecordService,
    close: str,
    item: Item,
    document: Document,
    user: User,
) -> None:
    if close == "answer":
        records.answer(document, "D1", user, "Tunnel")
    elif close == "done_action":
        records.done_action(document, "A1", user)
    else:
        getattr(records, close)(item, user)


def _standing(
    session: DbSession, item: Item, document: Document
) -> tuple[str | None, tuple[datetime | None, str | None, uuid.UUID | None], int]:
    """What a close leaves of an item: its text, its done and its Versions."""
    return document.published_text, _done(item), len(_versions(session, document))


class TestRecordServiceSentAgain:
    """A close that reaches the record a second time, from the person who
    gave it, is taken as done and changes nothing, where a done item refuses
    every other close (slice 041's R1)."""

    @pytest.mark.parametrize(("close", "kind", "text"), RESENT)
    def test_a_close_sent_again_by_its_person_changes_nothing(
        self,
        session: DbSession,
        container: ServiceContainer,
        engine_events: list[EngineEvent],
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
        with scoped_session(container):
            _close(records, close, item, document, person)
        before = _standing(session, item, document)
        engine_events.clear()

        with scoped_session(container):
            _close(records, close, item, document, person)

        assert before[1][2] == person.id
        assert _standing(session, item, document) == before
        assert engine_events == []

    @pytest.mark.parametrize(("close", "kind", "text"), RESENT)
    def test_the_same_close_by_another_person_is_refused(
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
        ben = put_person(container, "ben", "Ben Example")
        item, document = _bear(
            session, container, project, project_session, kind, "Camp", text
        )
        records = container.record_service()
        _close(records, close, item, document, person)
        before = _standing(session, item, document)

        with pytest.raises(InvalidOperationException) as refused:
            _close(records, close, item, document, ben)

        assert refused.value.cause == "the item is done"
        assert _standing(session, item, document) == before

    @pytest.mark.parametrize(("close", "kind", "text"), RESENT)
    def test_a_close_sent_again_is_taken_ahead_of_the_archives_refusal(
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
        _close(records, close, item, document, person)
        project.archived = True
        session.flush()
        before = _standing(session, item, document)

        _close(records, close, item, document, person)

        assert _standing(session, item, document) == before

    @pytest.mark.parametrize(("close", "kind", "text"), RESENT)
    def test_the_same_close_through_the_chat_is_refused(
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
        _close(records, close, item, document, person)
        before = _standing(session, item, document)

        with pytest.raises(InvalidOperationException) as refused:
            if close == "answer":
                records.answer(document, "D1", person, "Tunnel", via=AnswerChannel.CHAT)
            elif close == "done_action":
                records.done_action(document, "A1", person, via=AnswerChannel.CHAT)
            else:
                getattr(records, close)(item, person, via=AnswerChannel.CHAT)

        assert refused.value.cause == "the item is done"
        assert _standing(session, item, document) == before

    def test_an_answer_sent_again_with_its_note_and_its_to_is_taken_as_done(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
        person: User,
    ) -> None:
        item, document = _bear(
            session, container, project, project_session, "decision", "Camp", DECISION
        )
        records = container.record_service()
        note = "  Not this week.\n\nAfter the trip. "
        records.answer(document, "D1", person, " deferred ", note=note, to="plan")
        before = _standing(session, item, document)

        records.answer(document, "D1", person, " deferred ", note=note, to="plan")

        assert _block(session, document, "D1").note == note.strip()
        assert _standing(session, item, document) == before

    @pytest.mark.parametrize(
        ("answer", "note"),
        [("Dome", "More room."), ("Tunnel", None), ("Tunnel", "Less wind.")],
    )
    def test_another_answer_or_note_on_a_done_item_is_refused(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
        person: User,
        answer: str,
        note: str | None,
    ) -> None:
        item, document = _bear(
            session, container, project, project_session, "decision", "Camp", DECISION
        )
        records = container.record_service()
        records.answer(document, "D1", person, "Tunnel", note="More room.")
        before = _standing(session, item, document)

        with pytest.raises(InvalidOperationException) as refused:
            records.answer(document, "D1", person, answer, note=note)

        assert refused.value.cause == "the item is done"
        assert _standing(session, item, document) == before

    def test_done_with_another_paste_back_is_refused(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
        person: User,
    ) -> None:
        item, document = _bear(
            session, container, project, project_session, "action", "Camp", ACTION
        )
        records = container.record_service()
        records.done_action(document, "A1", person, note="key-1")
        before = _standing(session, item, document)

        records.done_action(document, "A1", person, note=" key-1 ")
        with pytest.raises(InvalidOperationException) as refused:
            records.done_action(document, "A1", person, note="key-2")

        assert refused.value.cause == "the item is done"
        assert _standing(session, item, document) == before

    def test_a_mark_on_an_item_finish_closed_under_the_same_person_is_refused(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
        person: User,
    ) -> None:
        item, _ = _bear(
            session, container, project, project_session, "notice", "Camp", NOTICE
        )
        records = container.record_service()
        records.close_unanswered(project, person, FINISH)

        with pytest.raises(InvalidOperationException) as refused:
            records.read(item, person)

        assert refused.value.cause == "the item is done"
        assert _done(item) == (FINISH, "finished", person.id)

    def test_pilots_done_sent_again_is_refused(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
    ) -> None:
        item, document = _bear(
            session, container, project, project_session, "document", "Camp", SETTLED
        )
        records = container.record_service()
        records.done(item, _agent(session))

        with pytest.raises(InvalidOperationException) as refused:
            records.done(item, _agent(session))

        assert refused.value.cause == "the item is done"
        assert len(_versions(session, document)) == 2


_AWAITING = (
    "its file has not been read yet: it is read at the end of the turn that"
    " registered it"
)


class TestRecordServiceAwaitingRead:
    """A registered document takes no close before its read at the end of the
    turn that registered it (review 7); Finish's close still takes it."""

    @pytest.mark.parametrize(
        ("close", "operation"),
        [
            ("reviewed", "mark {path} Reviewed"),
            ("read", "mark {path} Read"),
            ("done", "mark {path} done"),
            ("answer", "answer block D1 of {path}"),
            ("done_action", "mark action A1 of {path} done"),
        ],
    )
    def test_every_close_is_refused_with_the_reason(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
        person: User,
        close: str,
        operation: str,
    ) -> None:
        item = (
            container.document_service()
            .register(project, project_session, "/work/Example/refinement.md")
            .item
        )
        document = session.get_one(Document, item.id)
        records = container.record_service()

        with pytest.raises(InvalidOperationException) as refused:
            if close == "answer":
                records.answer(document, "D1", person, "Dome")
            elif close == "done_action":
                records.done_action(document, "A1", person)
            else:
                getattr(records, close)(item, person)

        path = f"draft-{project.number}/inbox/1-refinement.md"
        assert refused.value.operation == operation.format(path=path)
        assert refused.value.cause == _AWAITING
        assert _done(item) == (None, None, None)
        assert document.published_text is None

    def test_finishs_close_takes_it_and_it_awaits_nothing_more(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
        person: User,
    ) -> None:
        item = (
            container.document_service()
            .register(project, project_session, "/work/Example/refinement.md")
            .item
        )
        records = container.record_service()

        records.close_unanswered(project, person, FINISH)

        assert _done(item) == (FINISH, "finished", person.id)
        with pytest.raises(InvalidOperationException) as refused:
            records.reviewed(item, person)
        assert refused.value.cause == "the item is done"
        assert session.get_one(Document, item.id).published_text is None


class TestRecordServiceArchived:
    """An archived project takes Bring back alone (D012): its items take no
    close and no Undo, each refused naming the archive."""

    @pytest.mark.parametrize(
        ("close", "kind", "text", "operation"),
        [
            ("answer", "decision", DECISION, "answer block D1 of {path}"),
            ("done_action", "action", ACTION, "mark action A1 of {path} done"),
            ("done", "document", RECOMMENDED, "mark {path} done"),
            ("read", "notice", NOTICE, "mark {path} Read"),
            ("reviewed", "review", NOTICE, "mark {path} Reviewed"),
        ],
    )
    def test_every_close_is_refused_naming_the_archive(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
        person: User,
        close: str,
        kind: str,
        text: str,
        operation: str,
    ) -> None:
        item, document = _bear(
            session, container, project, project_session, kind, "Camp", text
        )
        project.archived = True
        session.flush()
        records = container.record_service()

        with pytest.raises(InvalidOperationException) as refused:
            if close == "answer":
                records.answer(document, "D1", person, "Dome")
            elif close == "done_action":
                records.done_action(document, "A1", person)
            else:
                getattr(records, close)(item, person)

        path = tree_path(project, document.path)
        assert refused.value.operation == operation.format(path=path)
        assert refused.value.cause == "its project is archived"
        assert _done(item) == (None, None, None)
        assert document.published_text == text

    def test_undo_is_refused_naming_the_archive_and_not_offered(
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
        project.archived = True
        session.flush()

        assert records.offers_undo(item) is False
        with pytest.raises(InvalidOperationException) as refused:
            records.undo(item)

        assert refused.value.operation == f"undo item {item.id}"
        assert refused.value.cause == "its project is archived"
        assert item.done_cause_code == "answered"


class TestRecordServiceFailedRead:
    """A registered document whose read failed has no text and no block, and
    closes with Reviewed, as any document with none (ruling D1)."""

    @pytest.fixture
    def failed(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
    ) -> Item:
        documents = container.document_service()
        item = documents.register(
            project, project_session, "/work/Example/refinement.md"
        ).item
        documents.fail_read(session.get_one(Document, item.id))
        return item

    def test_reviewed_closes_it_and_undo_reopens_it(
        self,
        session: DbSession,
        container: ServiceContainer,
        person: User,
        failed: Item,
    ) -> None:
        records = container.record_service()

        records.reviewed(failed, person)

        assert _done(failed)[1:] == ("marked", person.id)
        assert records.offers_undo(failed)
        records.undo(failed)
        assert _done(failed) == (None, None, None)
        assert session.get_one(Document, failed.id).published_text is None

    @pytest.mark.parametrize(
        ("close", "cause"),
        [
            ("read", "a review item is not marked Read"),
            ("done", "a review item is not done by Done"),
        ],
    )
    def test_a_close_its_kind_does_not_take_is_refused(
        self,
        container: ServiceContainer,
        person: User,
        failed: Item,
        close: str,
        cause: str,
    ) -> None:
        with pytest.raises(InvalidOperationException) as refused:
            getattr(container.record_service(), close)(failed, person)

        assert refused.value.cause == cause
        assert _done(failed) == (None, None, None)

    @pytest.mark.parametrize("close", ["answer", "done_action"])
    def test_it_has_no_block_to_answer(
        self,
        session: DbSession,
        container: ServiceContainer,
        person: User,
        failed: Item,
        close: str,
    ) -> None:
        document = session.get_one(Document, failed.id)
        records = container.record_service()

        with pytest.raises(RecordNotFoundException):
            if close == "answer":
                records.answer(document, "D1", person, "Dome")
            else:
                records.done_action(document, "A1", person)

        assert _done(failed) == (None, None, None)
        assert document.published_text is None
