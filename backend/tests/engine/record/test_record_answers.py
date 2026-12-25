"""The record's own writes: a person's answer and Done on an action (design 1 §6.4, F32.4)."""

from datetime import UTC, datetime

import pilot_dsl
import pytest
from sqlalchemy.orm import Session as DbSession

from app import models
from app.database import scoped_session
from app.engine.bus import EngineEvent, WriteBackOwed
from app.engine.paths import sha256_hex
from app.exceptions import InvalidOperationException, RecordNotFoundException
from app.models import Document, Project, User
from app.models.reference import AnswerChannel, VersionCause
from app.services.container import ServiceContainer
from tests.engine.record.support import (
    ACTION,
    CLAIMED_ACTION,
    DECISION,
    QUESTION_DRAFT,
    TWO_ASKS,
    UNREADY,
    _agent,
    _bear,
    _block,
    _done,
    _owed_events,
    _registered,
    _task,
    _versions,
    _writer_without_the_block,
    _z,
)

ACTION_WITH_OPTIONS = """---
title: Try the fix
---

```action id=A1
options:
  - Works
  - Doesn't
```
"""


PRE_RULED = """---
title: Camp plan
---

```decision id=D1
options:
  - Dome
  - Tunnel
answer: deferred
by: agent
at: 2026-10-12T09:30:00Z
to: plan
note: Decide at the site.
```

```question id=Q1
default: The lake
```
"""


class TestRecordServiceAnswer:
    def test_a_persons_answer_is_spliced_and_published(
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
        before = datetime.now(UTC).replace(microsecond=0)

        container.record_service().answer(
            document, "D1", person, "Tunnel", note="Room for six."
        )

        block = _block(session, document, "D1")
        assert block.answered_at is not None
        assert before <= block.answered_at <= datetime.now(UTC)
        assert document.published_text == DECISION.replace(
            "recommend: Dome\n",
            "recommend: Dome\nanswer: Tunnel\nby: ada\n"
            f"at: {_z(block.answered_at)}\nnote: Room for six.\n",
        )
        assert document.published_hash == sha256_hex(document.published_text)
        assert (block.answer, block.answered_by_user_id, block.note) == (
            "Tunnel",
            person.id,
            "Room for six.",
        )
        assert block.via_code is AnswerChannel.APP
        assert _versions(session, document) == [(1, VersionCause.BORN, DECISION)]

    def test_a_one_ask_items_answer_is_its_done(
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

        container.record_service().answer(document, "D1", person, "Tunnel")

        assert _done(item) == (
            _block(session, document, "D1").answered_at,
            "answered",
            person.id,
        )

    def test_the_opening_has_no_block_to_answer(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        person: User,
    ) -> None:
        opening = container.document_service().bear_opening(
            project, "Which tent?", person, DECISION
        )
        document = session.get_one(Document, opening.id)

        with pytest.raises(RecordNotFoundException) as missing:
            container.record_service().answer(document, "D1", person, "Tunnel")

        assert missing.value.message == f"Block {document.id}/D1 was not found"
        assert document.published_text == DECISION
        assert _done(opening) == (None, None, None)

    def test_an_answer_in_a_document_leaves_the_item_open(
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
            TWO_ASKS,
        )

        container.record_service().answer(document, "D1", person, "Dome")

        assert _done(item) == (None, None, None)
        assert item.kind_code == "document"
        assert _block(session, document, "D1").answer == "Dome"

    @pytest.mark.parametrize(
        ("via", "line"),
        [
            (AnswerChannel.APP, ""),
            (AnswerChannel.CHAT, "via: chat\n"),
            (AnswerChannel.RECOMMENDED, "via: recommended\n"),
            (AnswerChannel.AUTOPILOT, "via: autopilot\n"),
        ],
    )
    def test_every_answer_channel_is_written(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        person: User,
        via: AnswerChannel,
        line: str,
    ) -> None:
        draft = container.document_service().bear_draft(project, QUESTION_DRAFT)

        container.record_service().answer(draft, "Q1", person, "Green", via=via)

        block = _block(session, draft, "Q1")
        assert draft.published_text == QUESTION_DRAFT.replace(
            "default: Blue\n",
            f"default: Blue\nanswer: Green\nby: ada\nat: {_z(block.answered_at)}\n"
            + line,
        )
        assert block.via_code is via

    def test_an_answer_replaces_pilots_with_its_to_and_note(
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
            PRE_RULED,
        )

        container.record_service().answer(document, "D1", person, "Tunnel")

        block = _block(session, document, "D1")
        assert document.published_text == PRE_RULED.replace(
            "answer: deferred\nby: agent\nat: 2026-10-12T09:30:00Z\nto: plan\n"
            "note: Decide at the site.\n",
            f"answer: Tunnel\nby: ada\nat: {_z(block.answered_at)}\n",
        )
        assert (block.answer, block.note, block.deferred_to_task_id) == (
            "Tunnel",
            None,
            None,
        )

    def test_an_answer_replaces_a_persons_while_the_item_is_open(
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
            TWO_ASKS,
        )
        records = container.record_service()
        records.answer(document, "D1", person, "Dome", note="Lighter.")

        records.answer(document, "D1", person, "Tunnel")

        block = _block(session, document, "D1")
        assert document.published_text == TWO_ASKS.replace(
            "  - Tunnel\n",
            f"  - Tunnel\nanswer: Tunnel\nby: ada\nat: {_z(block.answered_at)}\n",
        )

    @pytest.mark.parametrize("to", ["t1", "plan"])
    def test_a_deferral_names_a_task_in_the_plan_or_the_plan(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        person: User,
        to: str,
    ) -> None:
        _task(session, project, "t1")
        draft = container.document_service().bear_draft(project, QUESTION_DRAFT)

        container.record_service().answer(
            draft, "Q1", person, "deferred", via=AnswerChannel.CHAT, to=to
        )

        block = _block(session, draft, "Q1")
        assert draft.published_text == QUESTION_DRAFT.replace(
            "default: Blue\n",
            "default: Blue\nanswer: deferred\nby: ada\n"
            f"at: {_z(block.answered_at)}\nvia: chat\nto: {to}\n",
        )
        assert block.deferred_to_task_id == (None if to == "plan" else to)

    @pytest.mark.parametrize(
        ("answer", "to", "cause"),
        [
            pytest.param(
                "deferred",
                "t9",
                "`to: t9` names neither `plan` nor a task in the plan",
                id="no-task",
            ),
            pytest.param(
                "deferred",
                "gone",
                "`to: gone` names neither `plan` nor a task in the plan",
                id="removed-task",
            ),
            pytest.param(
                "deferred",
                "elsewhere",
                "`to: elsewhere` names neither `plan` nor a task in the plan",
                id="another-projects-task",
            ),
            pytest.param("deferred", None, "`deferred` names no `to`", id="no-to"),
            pytest.param(
                "Green", "t1", "`to` goes with `deferred` alone", id="to-not-deferred"
            ),
            pytest.param("  ", None, "the answer is blank", id="blank"),
        ],
    )
    def test_an_answer_the_record_cannot_hold_is_refused(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        person: User,
        answer: str,
        to: str | None,
        cause: str,
    ) -> None:
        _task(session, project, "t1")
        _task(session, project, "gone", removed=True)
        other = Project(created_by_user_id=person.id)
        session.add(other)
        session.flush()
        _task(session, other, "elsewhere")
        draft = container.document_service().bear_draft(project, QUESTION_DRAFT)

        with pytest.raises(InvalidOperationException) as refused:
            container.record_service().answer(
                draft, "Q1", person, answer, via=AnswerChannel.CHAT, to=to
            )

        assert refused.value.cause == cause
        assert draft.published_text == QUESTION_DRAFT

    def test_values_are_written_trimmed_and_a_blank_note_is_none(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        person: User,
    ) -> None:
        draft = container.document_service().bear_draft(project, QUESTION_DRAFT)

        container.record_service().answer(draft, "Q1", person, "  Green ", note=" ")

        block = _block(session, draft, "Q1")
        assert draft.published_text == QUESTION_DRAFT.replace(
            "default: Blue\n",
            f"default: Blue\nanswer: Green\nby: ada\nat: {_z(block.answered_at)}\n",
        )

    def test_pilot_answers_in_the_file(
        self, session: DbSession, container: ServiceContainer, project: Project
    ) -> None:
        draft = container.document_service().bear_draft(project, QUESTION_DRAFT)

        with pytest.raises(InvalidOperationException) as refused:
            container.record_service().answer(draft, "Q1", _agent(session), "Green")

        assert refused.value.cause == "Pilot answers in the file, `by: agent`"
        assert draft.published_text == QUESTION_DRAFT

    def test_an_answer_to_a_done_item_is_refused(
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

        with pytest.raises(InvalidOperationException) as refused:
            records.answer(document, "D1", person, "Dome")

        assert refused.value.cause == "the item is done"
        assert document.published_text == answered

    def test_a_block_the_document_lacks_is_not_found(
        self, container: ServiceContainer, project: Project, person: User
    ) -> None:
        draft = container.document_service().bear_draft(project, QUESTION_DRAFT)

        with pytest.raises(RecordNotFoundException) as missing:
            container.record_service().answer(draft, "Q2", person, "Green")

        assert missing.value.message == f"Block {draft.id}/Q2 was not found"

    def test_an_action_without_options_is_done_not_answered(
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

        with pytest.raises(InvalidOperationException) as refused:
            records.answer(document, "A1", person, "Stored it")
        assert refused.value.cause == "an action without options is done, not answered"

        records.answer(
            document, "A1", person, "deferred", via=AnswerChannel.CHAT, to="plan"
        )
        block = _block(session, document, "A1")
        assert (block.answer, block.done_at) == ("deferred", None)
        assert _done(item) == (block.answered_at, "answered", person.id)

    def test_a_refusal_of_the_writer_is_an_invalid_operation(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
        person: User,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        _, document = _bear(
            session,
            container,
            project,
            project_session,
            "decision",
            "Which tent?",
            DECISION,
        )
        _writer_without_the_block(monkeypatch, "write_answer", "D1")

        with pytest.raises(InvalidOperationException) as refused:
            container.record_service().answer(document, "D1", person, "Tunnel")

        assert refused.value.message == (
            "Cannot write an answer into block D1 because the text has no block D1"
        )
        assert document.published_text == DECISION


class TestRecordServiceDoneAction:
    def test_done_writes_done_and_by_with_the_paste_back(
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

        container.record_service().done_action(
            document, "A1", person, note="Stored under secret/camp."
        )

        block = _block(session, document, "A1")
        assert document.published_text == ACTION.replace(
            "```action id=A1\n",
            f"```action id=A1\ndone: {_z(block.done_at)}\nby: ada\n"
            "note: Stored under secret/camp.\n",
        )
        assert (block.answer, block.answered_by_user_id) == (None, person.id)
        assert _done(item) == (block.done_at, "answered", person.id)

    def test_done_through_the_chat_writes_its_via_and_no_second_one(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
        person: User,
    ) -> None:
        """The app's Done writes over the one there; the chat's does not."""
        item, document = _bear(
            session,
            container,
            project,
            project_session,
            "document",
            "Camp chores",
            UNREADY,
        )
        records = container.record_service()

        records.done_action(
            document, "A1", person, via=AnswerChannel.CHAT, note="Both pitched."
        )

        block = _block(session, document, "A1")
        assert (block.via_code, block.note) == (AnswerChannel.CHAT, "Both pitched.")
        done = UNREADY.replace(
            "```action id=A1\n",
            f"```action id=A1\ndone: {_z(block.done_at)}\nby: ada\n"
            "note: Both pitched.\nvia: chat\n",
        )
        assert document.published_text == done
        with pytest.raises(InvalidOperationException) as refused:
            records.done_action(document, "A1", person, via=AnswerChannel.CHAT)
        assert refused.value.cause == "action A1 is done already"
        assert document.published_text == done

        records.done_action(document, "A1", person, note="All three.")

        block = _block(session, document, "A1")
        assert (block.via_code, block.note) == (AnswerChannel.APP, "All three.")
        assert _done(item) == (None, None, None)

    def test_the_opening_has_no_action_to_mark_done(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        person: User,
    ) -> None:
        opening = container.document_service().bear_opening(
            project, "Put the key into OpenBao", person, ACTION
        )
        document = session.get_one(Document, opening.id)

        with pytest.raises(RecordNotFoundException):
            container.record_service().done_action(document, "A1", person)

        assert document.published_text == ACTION
        assert _done(opening) == (None, None, None)

    def test_an_action_in_a_document_leaves_the_item_open(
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

        container.record_service().done_action(document, "A1", person)

        assert _block(session, document, "A1").done_at is not None
        assert _done(item) == (None, None, None)

    def test_an_action_with_options_is_answered_with_one(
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
            "Try the fix",
            ACTION_WITH_OPTIONS,
        )
        records = container.record_service()

        with pytest.raises(InvalidOperationException) as refused:
            records.done_action(document, "A1", person)
        assert refused.value.cause == (
            "an action with options is answered with one of them"
        )

        records.answer(document, "A1", person, "Works", note="Fixed.")
        block = _block(session, document, "A1")
        assert block.answer == "Works"
        assert _done(item) == (block.answered_at, "answered", person.id)

    def test_done_on_a_block_that_is_no_action_is_refused(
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

        with pytest.raises(InvalidOperationException) as refused:
            container.record_service().done_action(document, "D1", person)

        assert refused.value.cause == "block D1 is a decision, not an action"
        assert document.published_text == DECISION

    def test_pilot_settles_an_action_in_the_file(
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
            "action",
            "Put the key into OpenBao",
            ACTION,
        )

        with pytest.raises(InvalidOperationException) as refused:
            container.record_service().done_action(document, "A1", _agent(session))

        assert refused.value.cause == "Pilot settles an action in the file"

    def test_a_refusal_of_the_writer_is_an_invalid_operation(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
        person: User,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        _, document = _bear(
            session,
            container,
            project,
            project_session,
            "action",
            "Put the key into OpenBao",
            ACTION,
        )
        _writer_without_the_block(monkeypatch, "write_done", "A1")

        with pytest.raises(InvalidOperationException) as refused:
            container.record_service().done_action(document, "A1", person)

        assert refused.value.message == (
            "Cannot mark block A1 done because the text has no block A1"
        )
        assert document.published_text == ACTION

    def test_a_persons_done_on_an_action_pilot_claimed_closes_it_as_any_done(
        self,
        session: DbSession,
        container: ServiceContainer,
        engine_events: list[EngineEvent],
        project: Project,
        project_session: models.Session,
        person: User,
    ) -> None:
        item, document = _registered(
            session, container, project, project_session, CLAIMED_ACTION
        )

        with scoped_session(container):
            container.record_service().done_action(
                document, "A1", person, note="Rotated it myself"
            )

        assert _done(item) == (item.done_at, "answered", person.id)
        [block] = pilot_dsl.parse(document.published_text or "").blocks
        assert (block.done, block.by, block.answer, block.note) == (
            item.done_at,
            "ada",
            None,
            "Rotated it myself",
        )
        assert not block.claimed
        assert _owed_events(engine_events) == [WriteBackOwed(project_session.id)]
