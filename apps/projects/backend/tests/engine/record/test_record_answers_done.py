"""The record's own writes: Done on a document, Read and Reviewed (design 1 §6.4, F32.4)."""

from datetime import UTC, datetime

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app import models
from app.database import scoped_session
from app.engine.bus import EngineEvent, WriteBackOwed
from app.exceptions import InvalidOperationException
from app.models import Block, Project, User
from app.models.reference import AnswerChannel, VersionCause
from app.services.container import ServiceContainer
from tests.engine.record.support import (
    CLAIMED,
    CLAIMED_ACTION,
    DECISION,
    NOTICE,
    RECOMMENDED,
    SETTLED,
    SETTLED_ONE_BLOCK,
    UNREADY,
    _agent,
    _bear,
    _continuations,
    _done,
    _ended_run,
    _owed_events,
    _registered,
    _textless,
    _versions,
    _z,
)
from tests.support.pilot_notes import a_turn, noted


class TestRecordServiceDone:
    def test_done_records_the_recommendations_and_cuts_a_version(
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

        container.record_service().done(item, person)

        at = _z(item.done_at)
        recommended = RECOMMENDED
        for after, answer in [
            ("recommend: Dome\n", "Dome"),
            ("proposal: Cook on the fire.\n", "Agree"),
            ("proposal: Book the site.\n", "Yes"),
            ("default: The lake\n", "The lake"),
        ]:
            recommended = recommended.replace(
                after,
                f"{after}answer: {answer}\nby: ada\nat: {at}\nvia: recommended\n",
            )
        assert document.published_text == recommended
        assert _done(item) == (item.done_at, "marked", person.id)
        assert _versions(session, document) == [
            (1, VersionCause.BORN, RECOMMENDED),
            (2, VersionCause.DONE, recommended),
        ]
        assert [
            (block.local_id, block.via_code)
            for block in session.scalars(
                select(Block)
                .where(Block.document_id == document.id)
                .order_by(Block.position)
            )
        ] == [
            ("D1", AnswerChannel.RECOMMENDED),
            ("D2", AnswerChannel.RECOMMENDED),
            ("C1", AnswerChannel.RECOMMENDED),
            ("Q1", AnswerChannel.RECOMMENDED),
            ("A1", AnswerChannel.APP),
        ]

    def test_done_with_every_block_answered_leaves_the_text(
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
            SETTLED,
        )
        published_at = document.published_at

        container.record_service().done(item, person)

        assert (document.published_text, document.published_at) == (
            SETTLED,
            published_at,
        )
        assert _done(item) == (item.done_at, "marked", person.id)
        assert _versions(session, document) == [
            (1, VersionCause.BORN, SETTLED),
            (2, VersionCause.DONE, SETTLED),
        ]

    def test_done_is_refused_while_a_block_has_neither(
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
            "Camp chores",
            UNREADY,
        )

        with pytest.raises(InvalidOperationException) as refused:
            container.record_service().done(item, person)

        assert refused.value.cause == (
            "these blocks have neither an answer nor a recommendation: Q1, A1"
        )
        assert document.published_text == UNREADY
        assert _done(item) == (None, None, None)
        assert len(_versions(session, document)) == 1

    def test_a_block_pilots_note_differs_on_has_no_recommendation(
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
        turn = a_turn(session, project_session)
        noted(session, item, "D1", turn, suggested_answer="Tunnel")
        noted(session, item, "C1", turn, suggested_answer="No")

        with pytest.raises(InvalidOperationException) as refused:
            container.record_service().done(item, person)

        assert refused.value.cause == (
            "these blocks have neither an answer nor a recommendation: D1, C1"
            " (Pilot's note on D1, C1 suggests another answer than its"
            " recommendation)"
        )
        assert document.published_text == RECOMMENDED
        assert _done(item) == (None, None, None)
        assert len(_versions(session, document)) == 1

    def test_done_records_the_recommendations_beside_a_differing_blocks_answer(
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
        noted(
            session,
            item,
            "D1",
            a_turn(session, project_session),
            suggested_answer="Tunnel",
        )
        records = container.record_service()
        records.answer(document, "D1", person, "Tunnel")

        records.done(item, person)

        assert [
            (block.local_id, block.answer, block.via_code)
            for block in session.scalars(
                select(Block)
                .where(Block.document_id == document.id)
                .order_by(Block.position)
            )
        ] == [
            ("D1", "Tunnel", AnswerChannel.APP),
            ("D2", "Agree", AnswerChannel.RECOMMENDED),
            ("C1", "Yes", AnswerChannel.RECOMMENDED),
            ("Q1", "The lake", AnswerChannel.RECOMMENDED),
            ("A1", None, AnswerChannel.APP),
        ]
        assert _done(item) == (item.done_at, "marked", person.id)

    def test_a_note_that_agrees_suggests_nothing_or_is_withdrawn_changes_nothing(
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
        turn = a_turn(session, project_session)
        noted(session, item, "D1", turn, suggested_answer="Dome")
        noted(session, item, "D2", turn, text="The fire ban ended on Friday.")
        noted(session, item, "Q1", turn, suggested_answer="The hill")
        noted(session, item, "Q1", turn, text="Gone.", withdrawn=True)

        container.record_service().done(item, person)

        assert [
            (block.local_id, block.via_code)
            for block in session.scalars(
                select(Block)
                .where(Block.document_id == document.id)
                .order_by(Block.position)
            )
        ] == [
            ("D1", AnswerChannel.RECOMMENDED),
            ("D2", AnswerChannel.RECOMMENDED),
            ("C1", AnswerChannel.RECOMMENDED),
            ("Q1", AnswerChannel.RECOMMENDED),
            ("A1", AnswerChannel.APP),
        ]

    def test_a_suggestion_on_a_block_with_no_recommendation_changes_no_refusal(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
        person: User,
    ) -> None:
        item, _ = _bear(
            session,
            container,
            project,
            project_session,
            "document",
            "Camp chores",
            UNREADY,
        )
        noted(
            session,
            item,
            "Q1",
            a_turn(session, project_session),
            suggested_answer="Oak",
        )

        with pytest.raises(InvalidOperationException) as refused:
            container.record_service().done(item, person)

        assert refused.value.cause == (
            "these blocks have neither an answer nor a recommendation: Q1, A1"
        )

    def test_pilots_done_settles_a_document_answered_whole(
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
        agent = _agent(session)

        container.record_service().done(item, agent)

        assert _done(item) == (item.done_at, "settled", agent.id)
        assert document.published_text == SETTLED
        assert [cause for _, cause, _ in _versions(session, document)] == [
            VersionCause.BORN,
            VersionCause.DONE,
        ]

    def test_pilots_done_records_no_recommendation(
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
            RECOMMENDED,
        )

        with pytest.raises(InvalidOperationException) as refused:
            container.record_service().done(item, _agent(session))

        assert refused.value.cause == (
            "Pilot marks done only a document it settled whole, and these blocks"
            " are unanswered: D1, D2, C1, Q1"
        )
        assert document.published_text == RECOMMENDED

    def test_done_is_refused_on_an_item_that_is_no_document(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
        person: User,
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
            container.record_service().done(item, person)

        assert refused.value.cause == "a decision item is not done by Done"

    @pytest.mark.parametrize("kind", ["work", "card_wait"])
    def test_done_is_refused_on_an_item_without_text(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
        person: User,
        kind: str,
    ) -> None:
        item = _textless(session, project, project_session, kind)

        with pytest.raises(InvalidOperationException) as refused:
            container.record_service().done(item, person)

        assert refused.value.cause == f"a {kind} item is not done by Done"
        assert _done(item) == (None, None, None)

    def test_pilots_done_is_refused_while_an_action_it_claimed_is_not_done(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
    ) -> None:
        item, document = _registered(
            session, container, project, project_session, CLAIMED
        )

        with pytest.raises(InvalidOperationException) as refused:
            container.record_service().done(item, _agent(session))

        assert refused.value.cause == (
            "Pilot marks done only a document it settled whole, and these blocks"
            " are unanswered: A1"
        )
        assert _done(item) == (None, None, None)
        assert document.published_text == CLAIMED

    def test_a_persons_done_is_refused_while_a_claimed_action_has_no_recommendation(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
        person: User,
    ) -> None:
        item, _ = _registered(session, container, project, project_session, CLAIMED)

        with pytest.raises(InvalidOperationException) as refused:
            container.record_service().done(item, person)

        assert refused.value.cause == (
            "these blocks have neither an answer nor a recommendation: A1"
        )

    @pytest.mark.parametrize(
        ("settled", "kind"),
        [
            ("answered", "decision"),
            ("deferred", "question"),
            ("claimed-and-done", "action"),
        ],
    )
    def test_pilots_done_takes_a_registered_document_of_one_block_it_settled(
        self,
        session: DbSession,
        container: ServiceContainer,
        engine_events: list[EngineEvent],
        project: Project,
        project_session: models.Session,
        settled: str,
        kind: str,
    ) -> None:
        run = _ended_run(container, project, project_session)
        item, document = _registered(
            session, container, project, run, SETTLED_ONE_BLOCK[settled]
        )
        assert item.kind_code == kind
        agent = _agent(session)

        with scoped_session(container):
            container.record_service().done(item, agent)

        assert _done(item) == (item.done_at, "settled", agent.id)
        assert _owed_events(engine_events) == [WriteBackOwed(run.id)]
        (continuation,) = _continuations(session, project)
        assert continuation.trigger_item_id == item.id
        assert item.consumed_session_id == continuation.id

    def test_pilots_done_is_refused_on_a_one_block_document_still_claimed(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
    ) -> None:
        item, _ = _registered(
            session, container, project, project_session, CLAIMED_ACTION
        )

        with pytest.raises(InvalidOperationException) as refused:
            container.record_service().done(item, _agent(session))

        assert refused.value.cause == (
            "Pilot marks done only a document it settled whole, and these blocks"
            " are unanswered: A1"
        )

    def test_a_one_block_item_not_registered_or_a_persons_done_is_refused_by_kind(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
        person: User,
    ) -> None:
        pilots, _ = _bear(
            session,
            container,
            project,
            project_session,
            "decision",
            "Which tent?",
            SETTLED_ONE_BLOCK["answered"],
        )
        registered, _ = _registered(
            session,
            container,
            project,
            project_session,
            SETTLED_ONE_BLOCK["deferred"],
        )
        records = container.record_service()

        with pytest.raises(InvalidOperationException) as not_registered:
            records.done(pilots, _agent(session))
        with pytest.raises(InvalidOperationException) as a_persons:
            records.done(registered, person)

        assert not_registered.value.cause == "a decision item is not done by Done"
        assert a_persons.value.cause == "a question item is not done by Done"


class TestRecordServiceMarks:
    @pytest.mark.parametrize(
        ("kind", "mark"), [("notice", "read"), ("review", "reviewed")]
    )
    def test_a_mark_is_the_items_and_leaves_the_text(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
        person: User,
        kind: str,
        mark: str,
    ) -> None:
        item, document = _bear(
            session, container, project, project_session, kind, "The palette", NOTICE
        )
        published_at = document.published_at
        before = datetime.now(UTC).replace(microsecond=0)

        getattr(container.record_service(), mark)(item, person)

        assert item.done_at is not None
        assert before <= item.done_at <= datetime.now(UTC)
        assert _done(item) == (item.done_at, "marked", person.id)
        assert (document.published_text, document.published_at) == (
            NOTICE,
            published_at,
        )
        assert len(_versions(session, document)) == 1

    @pytest.mark.parametrize(
        ("kind", "mark", "cause"),
        [
            ("review", "read", "a review item is not marked Read"),
            ("notice", "reviewed", "a notice item is not marked Reviewed"),
            ("decision", "read", "a decision item is not marked Read"),
        ],
    )
    def test_a_mark_of_another_kind_is_refused(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
        person: User,
        kind: str,
        mark: str,
        cause: str,
    ) -> None:
        text = DECISION if kind == "decision" else NOTICE
        item, _ = _bear(
            session, container, project, project_session, kind, "The palette", text
        )

        with pytest.raises(InvalidOperationException) as refused:
            getattr(container.record_service(), mark)(item, person)

        assert refused.value.cause == cause
        assert _done(item) == (None, None, None)

    @pytest.mark.parametrize(
        ("kind", "mark", "cause"),
        [
            ("work", "read", "a work item is not marked Read"),
            ("card_wait", "reviewed", "a card_wait item is not marked Reviewed"),
        ],
    )
    def test_a_mark_on_an_item_without_text_is_refused(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
        person: User,
        kind: str,
        mark: str,
        cause: str,
    ) -> None:
        item = _textless(session, project, project_session, kind)

        with pytest.raises(InvalidOperationException) as refused:
            getattr(container.record_service(), mark)(item, person)

        assert refused.value.cause == cause
        assert _done(item) == (None, None, None)

    @pytest.mark.parametrize("mark", ["read", "reviewed"])
    def test_pilot_marks_no_read_or_reviewed(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
        mark: str,
    ) -> None:
        kind = "notice" if mark == "read" else "review"
        item, _ = _bear(
            session, container, project, project_session, kind, "The palette", NOTICE
        )

        with pytest.raises(InvalidOperationException) as refused:
            getattr(container.record_service(), mark)(item, _agent(session))

        assert refused.value.cause == (
            "Pilot marks done only a document it settled whole"
        )
