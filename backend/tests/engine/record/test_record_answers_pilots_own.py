"""The close of an item of Pilot's own (DB decision 45; F14.1; V24, V29), by its save, by the chat and by a person."""

import uuid

import pytest
from sqlalchemy.orm import Session as DbSession

from app import models
from app.exceptions import InvalidOperationException
from app.models import Document, Item, Project, User
from app.models.reference import AnswerChannel, SessionState
from app.services.container import ServiceContainer
from app.services.session_scope import STORE_REPO
from tests.engine.record.support import (
    ACTION,
    CLAIMED_ACTION,
    DECISION,
    FINISH,
    NOTICE,
    RECOMMENDED,
    REVIEW,
    SETTLED,
    _agent,
    _bear,
    _brain,
    _jobs_after,
    _registered,
    _work_item,
)

CUT_OVER = """---
title: Cut-over
---

```decision id=D1
options:
  - Dome
  - Tunnel
```

```action id=A1
```
"""


def _done_by_pilot(text: str) -> str:
    """`text` with its action A1 done by Pilot."""
    return text.replace(
        "```action id=A1\n",
        "```action id=A1\ndone: 2026-11-05T10:30:00Z\nby: agent\n"
        "note: Put in; the deploy read it\n",
    )


def _saved(
    container: ServiceContainer,
    project: Project,
    item: Item,
    document: Document,
    text: str,
    *,
    by: models.Session | None,
) -> None:
    """An agent's save of the item as the ingest takes it, credited to `by`,
    none for a save no Session's: `text` published, and the item done by it
    where it closes it."""
    before = document.published_text
    assert before is not None
    container.document_service().publish(document, text)
    container.record_service().done_by_its_save(project, item, document, before, by)


@pytest.mark.usefixtures("placing")
class TestRecordServiceDoneByItsSave:
    """An item of Pilot's own is done by Pilot, cause `settled`, at the save
    that writes its last open block's `done`, and no job follows it (DB 163;
    P-181, P-182)."""

    def test_the_done_of_its_one_block_closes_it(
        self,
        session: DbSession,
        container: ServiceContainer,
        opened: Project,
    ) -> None:
        brain = _brain(session, opened)
        item, document = _bear(
            session, container, opened, brain, "action", "Key", ACTION
        )

        _saved(container, opened, item, document, _done_by_pilot(ACTION), by=brain)

        assert item.done_at is not None
        assert (item.done_cause_code, item.done_by_user_id) == (
            "settled",
            _agent(session).id,
        )
        assert _jobs_after(session, item) == []

    def test_the_done_of_the_block_a_persons_answer_left_open_closes_it(
        self,
        session: DbSession,
        container: ServiceContainer,
        opened: Project,
        person: User,
    ) -> None:
        brain = _brain(session, opened)
        item, document = _bear(
            session,
            container,
            opened,
            brain,
            "document",
            "Cut-over",
            CUT_OVER,
        )
        container.record_service().answer(document, "D1", person, "Dome")
        answered = document.published_text
        assert answered is not None
        assert item.done_at is None

        _saved(container, opened, item, document, _done_by_pilot(answered), by=brain)

        assert item.done_cause_code == "settled"
        assert _jobs_after(session, item) == []

    def test_a_persons_close_after_it_is_refused_and_places_none(
        self,
        session: DbSession,
        container: ServiceContainer,
        opened: Project,
        person: User,
    ) -> None:
        brain = _brain(session, opened)
        item, document = _bear(
            session, container, opened, brain, "action", "Key", ACTION
        )
        _saved(container, opened, item, document, _done_by_pilot(ACTION), by=brain)

        with pytest.raises(InvalidOperationException, match="the item is done"):
            container.record_service().done_action(document, "A1", person)

        assert item.done_cause_code == "settled"
        assert _jobs_after(session, item) == []

    @pytest.mark.parametrize(
        ("kind", "text", "saved"),
        [
            pytest.param(
                "document",
                CUT_OVER,
                _done_by_pilot(CUT_OVER),
                id="a-block-left-open",
            ),
            pytest.param(
                "decision",
                DECISION,
                DECISION.replace(
                    "recommend: Dome\n",
                    "recommend: Dome\nanswer: Dome\nby: agent\n"
                    "at: 2026-11-05T10:30:00Z\n",
                ),
                id="an-answer-and-no-done",
            ),
        ],
    )
    def test_a_save_that_writes_no_last_done_leaves_it_open(
        self,
        session: DbSession,
        container: ServiceContainer,
        opened: Project,
        kind: str,
        text: str,
        saved: str,
    ) -> None:
        brain = _brain(session, opened)
        item, document = _bear(session, container, opened, brain, kind, "Camp", text)

        _saved(container, opened, item, document, saved, by=brain)

        assert item.done_at is None

    def test_the_save_after_an_undo_of_it_leaves_it_open(
        self,
        session: DbSession,
        container: ServiceContainer,
        opened: Project,
    ) -> None:
        """Its block was done before that save. The save that closed it was no
        Session's, which leaves its Undo."""
        brain = _brain(session, opened)
        item, document = _bear(
            session, container, opened, brain, "action", "Key", ACTION
        )
        done = _done_by_pilot(ACTION)
        _saved(container, opened, item, document, done, by=None)
        container.record_service().undo(item)

        _saved(
            container,
            opened,
            item,
            document,
            done + "\nThe deploy read it.\n",
            by=brain,
        )

        assert item.done_at is None

    def test_it_opens_as_its_closing_save_left_it_after_an_undone_done(
        self,
        session: DbSession,
        container: ServiceContainer,
        opened: Project,
    ) -> None:
        settled = _done_by_pilot(CUT_OVER).replace(
            "  - Tunnel\n",
            "  - Tunnel\nanswer: Dome\nby: agent\nat: 2026-11-05T10:00:00Z\n",
        )
        brain = _brain(session, opened)
        item, document = _bear(
            session,
            container,
            opened,
            brain,
            "document",
            "Cut-over",
            settled,
        )
        container.record_service().done(item, _agent(session))
        container.record_service().undo(item)
        widened = (
            settled.replace("title: Cut-over\n", "title: Cut-over, both halves\n")
            + "\n```action id=A2\n```\n"
        )
        _saved(container, opened, item, document, widened, by=brain)
        assert item.done_at is None

        _saved(
            container,
            opened,
            item,
            document,
            widened.replace(
                "```action id=A2\n",
                "```action id=A2\ndone: 2026-11-05T11:00:00Z\nby: agent\n",
            ),
            by=brain,
        )

        assert item.done_cause_code == "settled"
        opens = container.timeline_service().item_document(item.id)
        assert opens.title == "Cut-over, both halves"

    def test_an_item_done_already_or_of_an_archived_project_stays_as_it_is(
        self,
        session: DbSession,
        container: ServiceContainer,
        opened: Project,
        person: User,
    ) -> None:
        brain = _brain(session, opened)
        finished, finished_document = _bear(
            session, container, opened, brain, "action", "Key", ACTION
        )
        container.record_service().close_unanswered(opened, person, FINISH)
        archived, archived_document = _bear(
            session, container, opened, brain, "action", "Token", ACTION
        )
        opened.archived = True
        session.flush()

        _saved(
            container,
            opened,
            finished,
            finished_document,
            _done_by_pilot(ACTION),
            by=brain,
        )
        _saved(
            container,
            opened,
            archived,
            archived_document,
            _done_by_pilot(ACTION),
            by=brain,
        )

        assert (finished.done_cause_code, finished.done_by_user_id) == (
            "finished",
            person.id,
        )
        assert archived.done_at is None


@pytest.mark.usefixtures("placing")
class TestRecordServiceLastDoneTakesUndo:
    """When the done that closes an item of Pilot's own is written, by Pilot
    doing the action itself or by the job after a worker did a claimed one,
    the item offers no Undo from then on; Pilot's own close of an item with
    no done written keeps it (D5; V13)."""

    def test_the_save_that_closes_it_is_consumed_by_the_session_it_is_credited_to(
        self,
        session: DbSession,
        container: ServiceContainer,
        opened: Project,
    ) -> None:
        brain = _brain(session, opened)
        item, document = _bear(
            session, container, opened, brain, "action", "Key", ACTION
        )
        records = container.record_service()

        _saved(container, opened, item, document, _done_by_pilot(ACTION), by=brain)

        assert item.done_cause_code == "settled"
        assert (item.consumed_at, item.consumed_session_id) == (item.done_at, brain.id)
        assert records.offers_undo(item) is False
        with pytest.raises(InvalidOperationException) as refused:
            records.undo(item)
        assert refused.value.cause == "a session has taken the item's answers"
        assert item.done_at is not None

    def test_the_jobs_save_of_a_claimed_actions_done_closes_it_with_no_undo(
        self,
        session: DbSession,
        container: ServiceContainer,
        opened: Project,
    ) -> None:
        """A worker did the action Pilot claimed of its own item (D224): the job
        after its turn writes the `done`."""
        item, document = _bear(
            session,
            container,
            opened,
            _brain(session, opened),
            "action",
            "Rotate the CI token",
            CLAIMED_ACTION,
        )
        records = container.record_service()
        records.give(
            opened,
            _work_item(session, container, opened),
            records.claimable(opened, [f"{item.id}/A1"], "add a work item"),
        )
        job = _brain(session, opened)
        job.kind_code = "job"
        session.flush()

        _saved(
            container,
            opened,
            item,
            document,
            CLAIMED_ACTION.replace(
                "at: 2026-10-12T09:30:00Z\n",
                "at: 2026-10-12T09:30:00Z\ndone: 2026-10-12T11:00:00Z\n",
            ),
            by=job,
        )

        assert (item.done_cause_code, item.done_by_user_id) == (
            "settled",
            _agent(session).id,
        )
        assert item.consumed_session_id == job.id
        assert records.offers_undo(item) is False
        assert _jobs_after(session, item) == []

    def test_a_save_no_sessions_leaves_its_undo(
        self,
        session: DbSession,
        container: ServiceContainer,
        opened: Project,
    ) -> None:
        item, document = _bear(
            session, container, opened, _brain(session, opened), "action", "Key", ACTION
        )

        _saved(container, opened, item, document, _done_by_pilot(ACTION), by=None)

        assert item.done_cause_code == "settled"
        assert item.consumed_at is None
        assert container.record_service().offers_undo(item) is True

    def test_pilots_own_close_with_no_done_written_keeps_its_undo(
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
            "document",
            "Camp plan",
            SETTLED,
        )
        records = container.record_service()

        records.done(item, _agent(session))

        assert item.done_cause_code == "settled"
        assert item.consumed_at is None
        assert records.offers_undo(item) is True


@pytest.mark.usefixtures("placing")
class TestRecordServiceChatsRuling:
    """The chat's record of a person's answer, Done or Reviewed on an item of
    Pilot's own consumes it for the chat's Session, as a Wait Pilot marks is
    consumed on the spot: no Undo after it, as after a job's brief; a notice's
    Read keeps its Undo (R11, D5; V12)."""

    @pytest.mark.parametrize(
        ("kind", "text", "close"),
        [
            pytest.param("decision", DECISION, "answer", id="answered"),
            pytest.param("action", ACTION, "done_action", id="done-on-its-action"),
            pytest.param("document", RECOMMENDED, "done", id="done"),
            pytest.param("review", REVIEW, "reviewed", id="reviewed"),
        ],
    )
    def test_its_close_is_consumed_by_the_chat_and_offers_no_undo(
        self,
        session: DbSession,
        container: ServiceContainer,
        opened: Project,
        person: User,
        kind: str,
        text: str,
        close: str,
    ) -> None:
        brain = _brain(session, opened)
        item, document = _bear(session, container, opened, brain, kind, "Camp", text)
        records = container.record_service()

        match close:
            case "answer":
                records.answer(
                    document,
                    "D1",
                    person,
                    "Tunnel",
                    via=AnswerChannel.CHAT,
                    session_id=brain.id,
                )
            case "done_action":
                records.done_action(
                    document,
                    "A1",
                    person,
                    via=AnswerChannel.CHAT,
                    session_id=brain.id,
                )
            case "done":
                records.done(item, person, via=AnswerChannel.CHAT, session_id=brain.id)
            case "reviewed":
                records.reviewed(
                    item, person, via=AnswerChannel.CHAT, session_id=brain.id
                )

        assert (item.consumed_at, item.consumed_session_id) == (item.done_at, brain.id)
        assert records.offers_undo(item) is False
        with pytest.raises(InvalidOperationException) as refused:
            records.undo(item)
        assert refused.value.cause == "a session has taken the item's answers"
        assert item.done_by_user_id == person.id
        assert _jobs_after(session, item) == []

    def test_a_notices_read_through_the_chat_keeps_its_undo(
        self,
        session: DbSession,
        container: ServiceContainer,
        opened: Project,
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
        records = container.record_service()

        records.read(notice, person, via=AnswerChannel.CHAT)

        assert notice.consumed_at is None
        assert records.offers_undo(notice) is True
        records.undo(notice)
        assert notice.done_at is None

    def test_a_workers_document_the_chat_closes_is_left_to_its_run(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
        person: User,
    ) -> None:
        """A registered document is consumed by the continuation of its run,
        not by the chat (`_release`)."""
        brain = _brain(session, project)
        item, document = _registered(
            session, container, project, project_session, DECISION
        )
        records = container.record_service()

        records.answer(
            document,
            "D1",
            person,
            "Tunnel",
            via=AnswerChannel.CHAT,
            session_id=brain.id,
        )

        assert item.done_cause_code == "answered"
        assert item.consumed_at is None
        assert records.offers_undo(item) is True


class TestRecordServicePilotsOwn:
    @pytest.mark.parametrize(
        ("kind", "own"),
        [("chat", True), ("job", True), ("work", False)],
    )
    def test_a_chats_and_a_jobs_items_are_pilots_own_and_a_workers_are_not(
        self,
        session: DbSession,
        container: ServiceContainer,
        opened: Project,
        kind: str,
        own: bool,
    ) -> None:
        run = models.Session(
            project_id=opened.id,
            kind_code=kind,
            cwd=STORE_REPO,
            token_hash=uuid.uuid4().hex,
            state_code=SessionState.RUNNING,
        )
        session.add(run)
        session.flush()
        item, _ = _bear(session, container, opened, run, "action", "Key", ACTION)

        assert container.record_service().pilots_own(item) is own
