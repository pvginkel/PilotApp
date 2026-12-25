"""`pilot-store`'s `mark` on one action's block: a person's Done on it, given in the chat (F42.1, F86.3), on the project's items and a draft's, each call that changed the record writing its Effect (F41)."""

import uuid
from typing import Any

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app import models
from app.engine.record_close import owes_write_back
from app.exceptions import InvalidOperationException, RecordNotFoundException
from app.models import Block, Document, Environment, Item, Project, User
from app.models.reference import AnswerChannel, ChatKind, EffectKind, SessionState
from app.schemas.timeline_parts import Doing
from app.services.container import ServiceContainer
from app.services.effect_service import EffectLine
from app.services.item_service import PILOTS_ITEM
from app.services.session_record_service import read_records
from app.utils.after_commit import clear_after_commit_callbacks
from tests.services.pilot_store.support import (
    TOOL_USE_ID,
    _added,
    _admitted,
    _bear,
    _block,
    _brain,
    _chat,
    _effect_record,
    _effects,
    _jobs_after,
    _opened,
    _other_project,
    _registered,
    _service,
    _work,
)
from tests.support.working_on import Camp

WORDS = "Pitched it this morning, by the lake."

ACTION = """---
title: Pitch the tent
---

```action id=A1
```
"""

CHORES = """---
title: Camp chores
---

```action id=A1
```

```action id=A2
```

```action id=A3
options:
  - Dry
  - Wet
```

```question id=Q1
default: The lake
```
"""
"""Actions with no options beside one with, and a question."""

CLAIMED = """# The cut-over

```action id=A1
answer: Pilot does it
by: agent
at: 2026-11-02T09:00:00Z
```

```action id=A2
```
"""
"""An action the pass claimed beside one that waits on the person."""

DONE_BY_PILOT = """```action id=A1
answer: Pilot does it
by: agent
at: 2026-11-02T09:00:00Z
done: 2026-11-02T10:00:00Z
```

```action id=A2
```
"""

DRAFT = """---
title: Camp
slug: camp
---

```action id=A1
check: the site has a pitch free
```

```question id=Q1
```
"""


def _done(
    container: ServiceContainer,
    run: models.Session,
    block_id: str | None,
    *,
    item_id: uuid.UUID | None = None,
    mark: Any = "done",
    person: str | None = "ada",
    note: str | None = WORDS,
) -> EffectLine:
    """`mark` on the block as the brain `run` calls it."""
    return _service(container).mark(
        _admitted(run),
        item_id,
        mark,
        person,
        TOOL_USE_ID,
        block_id=block_id,
        note=note,
    )


def _text(db: DbSession, item: Item) -> str | None:
    return db.get_one(Document, item.id).published_text


class TestPilotStoreServiceMarkAction:
    def test_it_is_the_persons_done_through_the_chat_and_its_effect_names_the_block(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        person: User,
    ) -> None:
        run = _brain(session, project, environment)
        item = _bear(container, project, run, "document", "Camp chores", CHORES)

        line = _done(container, run, f"{item.id}/A1")

        block = _block(session, item, "A1")
        assert (
            block.answer,
            block.answered_by_user_id,
            block.via_code,
            block.note,
        ) == (None, person.id, AnswerChannel.CHAT, WORDS)
        assert block.done_at is not None
        # The document's other blocks stand as they were, and it is open.
        assert _block(session, item, "A2").done_at is None
        assert _block(session, item, "Q1").answer is None
        assert item.done_at is None
        assert (line.verb, line.label) == ("Marked done", "A1 · Camp chores")
        assert _effect_record(session, run) == {
            "type": "effect",
            "toolUseId": TOOL_USE_ID,
            "effect": {
                "verb": "Marked done",
                "label": "A1 · Camp chores",
                "itemId": str(item.id),
                "blockId": f"{item.id}/A1",
            },
        }
        [effect] = _effects(session)
        assert (effect.kind_code, effect.block_id, effect.item_id) == (
            EffectKind.ANSWERED,
            block.id,
            None,
        )

    @pytest.mark.usefixtures("placing")
    def test_on_a_one_ask_item_it_is_the_items_done_with_no_job_and_no_undo(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        person: User,
    ) -> None:
        """The chat's own turn carries out what it closes (D139), which takes
        the item (D225)."""
        run = _brain(session, project, environment)
        item = _bear(container, project, run, "action", "Pitch the tent", ACTION)

        _done(container, run, f"{item.id}/A1")

        assert (item.done_cause_code, item.done_by_user_id) == ("answered", person.id)
        assert item.done_at == _block(session, item, "A1").done_at
        assert _jobs_after(session, item) == []
        assert item.consumed_session_id == run.id
        assert container.record_service().offers_undo(item) is False

    def test_on_a_registered_documents_one_action_it_closes_it_and_owes_its_file(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        person: User,
    ) -> None:
        run = _brain(session, project, environment)
        item = _registered(session, container, project, environment, ACTION)

        _done(container, run, f"{item.id}/A1")

        assert (item.done_cause_code, item.done_by_user_id) == ("answered", person.id)
        assert owes_write_back(item, session.get_one(Document, item.id))

    def test_without_a_note_none_is_written(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        person: User,
    ) -> None:
        run = _brain(session, project, environment)
        item = _bear(container, project, run, "document", "Camp chores", CHORES)

        _done(container, run, f"{item.id}/A1", note=None)

        block = _block(session, item, "A1")
        assert (block.done_at is None, block.note) == (False, None)

    @pytest.mark.usefixtures("placing")
    def test_a_turn_records_one_on_an_item_it_added_itself(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        person: User,
    ) -> None:
        """An item that a turn still running added is no work of Pilot's that
        a person's Done would cut across: that turn records it."""
        run = _chat(session, _brain(session, _opened(session, project), environment))
        added = _service(container).add_item(
            _admitted(run),
            _added(kind="action", title="Pitch the tent", markdown=ACTION),
            "toolu_00",
        )
        clear_after_commit_callbacks()

        line = _done(container, run, f"{added.item.id}/A1")

        assert line.label == "A1 · Pitch the tent"
        assert (added.item.done_cause_code, added.item.done_by_user_id) == (
            "answered",
            person.id,
        )
        assert [effect.kind_code for effect in _effects(session)] == [
            EffectKind.ADDED,
            EffectKind.ANSWERED,
        ]

    @pytest.mark.parametrize(
        ("local_id", "changed", "cause"),
        [
            pytest.param(
                "A3",
                {},
                "an action with options is answered with one of them",
                id="an-action-with-options",
            ),
            pytest.param(
                "Q1", {}, "block Q1 is a question, not an action", id="no-action"
            ),
            pytest.param(
                "A1",
                {"person": None},
                "Done on one action is a person's, named by `for`: Pilot settles an"
                " action in the file",
                id="no-for",
            ),
            pytest.param(
                "A1",
                {"mark": "read"},
                "a block takes `done` alone: Read and Reviewed are an item's",
                id="read",
            ),
            pytest.param(
                "A1",
                {"mark": "reviewed"},
                "a block takes `done` alone: Read and Reviewed are an item's",
                id="reviewed",
            ),
        ],
    )
    def test_what_it_does_not_take_is_refused_and_nothing_is_recorded(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        person: User,
        local_id: str,
        changed: dict[str, Any],
        cause: str,
    ) -> None:
        run = _brain(session, project, environment)
        item = _bear(container, project, run, "document", "Camp chores", CHORES)

        with pytest.raises(InvalidOperationException) as refused:
            _done(container, run, f"{item.id}/{local_id}", **changed)

        assert refused.value.cause == cause
        assert _text(session, item) == CHORES
        assert _effects(session) == []
        assert read_records(session, run.id, limit=10) == []

    def test_an_item_that_is_done_is_refused_a_repeat_among_them(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        person: User,
    ) -> None:
        run = _brain(session, project, environment)
        item = _registered(session, container, project, environment, ACTION)
        _done(container, run, f"{item.id}/A1")
        text = _text(session, item)

        with pytest.raises(InvalidOperationException) as refused:
            _done(container, run, f"{item.id}/A1")

        assert refused.value.cause == "the item is done"
        assert _text(session, item) == text
        assert len(_effects(session)) == 1

    @pytest.mark.parametrize("by", ["the app", "the chat", "Pilot"])
    def test_an_action_done_already_keeps_its_done(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        person: User,
        by: str,
    ) -> None:
        run = _brain(session, project, environment)
        item = _bear(
            container,
            project,
            run,
            "document",
            "Camp chores",
            DONE_BY_PILOT if by == "Pilot" else CHORES,
        )
        if by == "the app":
            container.record_service().done_action(
                session.get_one(Document, item.id), "A1", person, note="Mine."
            )
        elif by == "the chat":
            _done(container, run, f"{item.id}/A1", note="Mine.")
        text, effects = _text(session, item), len(_effects(session))

        with pytest.raises(InvalidOperationException) as refused:
            _done(container, run, f"{item.id}/A1")

        assert refused.value.cause == "action A1 is done already"
        assert _text(session, item) == text
        assert len(_effects(session)) == effects

    @pytest.mark.parametrize("named", ["neither", "both"])
    def test_a_call_names_an_item_or_a_block(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        person: User,
        named: str,
    ) -> None:
        run = _brain(session, project, environment)
        item = _bear(container, project, run, "document", "Camp chores", CHORES)
        both = named == "both"

        with pytest.raises(InvalidOperationException) as refused:
            _done(
                container,
                run,
                f"{item.id}/A1" if both else None,
                item_id=item.id if both else None,
            )

        assert refused.value.message == (
            "Cannot mark done because a mark is on an `item` or on one action's"
            f" `block`, and the call names {named}"
        )
        assert _text(session, item) == CHORES
        assert _effects(session) == []

    def test_a_block_or_a_person_the_project_does_not_have_is_not_found(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        person: User,
    ) -> None:
        run = _brain(session, project, environment)
        item = _bear(container, project, run, "document", "Camp chores", CHORES)
        other = _other_project(session, person)
        theirs = _bear(
            container, other, _work(session, container, other), "action", "Tent", ACTION
        )
        work = _work(session, container, project)

        for block_id, handle, missing in (
            (f"{theirs.id}/A1", "ada", f"Item {theirs.id}"),
            (f"{work.id}/A1", "ada", f"Block {work.id}/A1"),
            (f"{item.id}/A9", "ada", f"Block {item.id}/A9"),
            (f"{item.id}/A1", "nobody", "Person nobody"),
        ):
            with pytest.raises(RecordNotFoundException) as refused:
                _done(container, run, block_id, person=handle)
            assert refused.value.message == f"{missing} was not found"
        assert (_text(session, item), _text(session, theirs)) == (CHORES, ACTION)
        assert _effects(session) == []


class TestPilotStoreServiceMarkActionWhilePilotWorks:
    """An item that Pilot reads or settles and a block Pilot holds take no
    Done from the chat, as they take none from the app (DB 295, 296)."""

    @pytest.fixture
    def camp(
        self, container: ServiceContainer, session: DbSession, person: User
    ) -> Camp:
        return Camp(container, session)

    @staticmethod
    def _passed(camp: Camp, text: str) -> Item:
        """A document a worker registered and its pass went over."""
        writer = camp.worker()
        document = camp.registered(writer, text)
        camp.ended(writer)
        camp.ended(camp.job_after(writer))
        return document

    def _refused(self, camp: Camp, item: Item) -> str:
        """The cause of the refusal of a Done on the item's A1, given in a
        chat, with nothing recorded."""
        run = _brain(camp.session, camp.project, camp.environment)
        text = _text(camp.session, item)
        with pytest.raises(InvalidOperationException) as refused:
            _done(camp.container, run, f"{item.id}/A1")
        assert _text(camp.session, item) == text
        assert item.done_at is None
        assert _effects(camp.session) == []
        return refused.value.cause

    @pytest.mark.parametrize(
        "doing",
        [
            Doing.AWAITING_RUN,
            Doing.PRE_RULING,
            Doing.ASKING_WRITER,
            pytest.param(Doing.RESEARCHING, id="every block held"),
        ],
    )
    def test_an_item_that_is_pilots_is_refused(self, camp: Camp, doing: Doing) -> None:
        if doing is Doing.RESEARCHING:
            document = self._passed(camp, CHORES)
            work = camp.worker(conversation="conversation-2")
            for local_id in ("A1", "A2", "A3", "Q1"):
                camp.research(document, local_id, work)
        else:
            writer = camp.worker(conversation="conversation-1")
            document = camp.registered(writer, CHORES)
            if doing is Doing.AWAITING_RUN:
                camp.registered(writer, read=False)
            camp.ended(writer)
            if doing is not Doing.AWAITING_RUN:
                job = camp.job_after(writer)
                if doing is Doing.ASKING_WRITER:
                    camp.ask_writer(job, document, "Q1")
                    camp.ended(job)
                    camp.clarification(job, writer)

        working = camp.of(document)
        assert working is not None and working.doing is doing
        assert self._refused(camp, document) == PILOTS_ITEM

    def test_a_block_pilot_holds_is_refused_and_its_neighbour_is_not(
        self, camp: Camp
    ) -> None:
        document = self._passed(camp, CLAIMED)
        camp.claim(document, "A1", camp.worker(conversation="conversation-2"))

        assert self._refused(camp, document) == "Pilot is working on block A1"

        run = _brain(camp.session, camp.project, camp.environment, token="another")
        _done(camp.container, run, f"{document.id}/A2")

        assert camp.block(document, "A2").done_at is not None

    def test_an_action_pilots_work_left_undone_takes_it(self, camp: Camp) -> None:
        document = self._passed(camp, CLAIMED)
        doing = camp.worker(conversation="conversation-2")
        camp.claim(document, "A1", doing)
        doing.state_code = SessionState.FAILED
        camp.session.flush()
        run = _brain(camp.session, camp.project, camp.environment)

        _done(camp.container, run, f"{document.id}/A1")

        block = camp.block(document, "A1")
        assert (block.answer, block.via_code, block.note) == (
            None,
            AnswerChannel.CHAT,
            WORDS,
        )
        assert block.done_at is not None


class TestPilotStoreServiceMarkActionDraft:
    """In a draft's definition chat, `mark` takes the draft's actions by
    `project.md/<local id>`, as `answer` takes its asks (F47.4, F42.1)."""

    @staticmethod
    def _draft_block(db: DbSession, draft: Document, local_id: str) -> Block:
        return db.scalars(
            select(Block).where(
                Block.document_id == draft.id, Block.local_id == local_id
            )
        ).one()

    def test_in_its_definition_chat_the_drafts_action_is_done_in_project_md(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        person: User,
    ) -> None:
        draft = container.document_service().bear_draft(project, DRAFT)
        run = _chat(session, _brain(session, project, environment))

        line = _done(container, run, "project.md/A1")

        block = self._draft_block(session, draft, "A1")
        assert (block.answered_by_user_id, block.via_code, block.note) == (
            person.id,
            AnswerChannel.CHAT,
            WORDS,
        )
        assert block.done_at is not None
        assert draft.published_text is not None
        assert f"by: ada\nnote: {WORDS}\nvia: chat\n" in draft.published_text
        assert (line.verb, line.label) == ("Marked done", "A1 · Camp")
        assert _effect_record(session, run)["effect"] == {
            "verb": "Marked done",
            "label": "A1 · Camp",
            "blockId": "project.md/A1",
        }
        [effect] = _effects(session)
        assert (effect.kind_code, effect.block_id) == (EffectKind.ANSWERED, block.id)

        with pytest.raises(InvalidOperationException) as refused:
            _done(container, run, "project.md/A1", note="Again.")

        assert refused.value.cause == "action A1 is done already"
        assert self._draft_block(session, draft, "A1").note == WORDS

    @pytest.mark.parametrize("caller", ["a job", "its chat past Create"])
    def test_nowhere_else_is_it_taken(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        person: User,
        caller: str,
    ) -> None:
        draft = container.document_service().bear_draft(project, DRAFT)
        if caller == "a job":
            run = _brain(session, project, environment, "job")
        else:
            run = _chat(
                session, _brain(session, project, environment), ChatKind.DEFINITION
            )
            _opened(session, project)

        with pytest.raises(InvalidOperationException) as refused:
            _done(container, run, "project.md/A1")

        assert refused.value.message == (
            "Cannot mark block project.md/A1 done because `project.md` takes answers"
            " in its draft's definition chat alone"
        )
        assert draft.published_text == DRAFT
        assert _effects(session) == []

    def test_a_block_the_draft_does_not_hold_is_not_found_by_its_name(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        person: User,
    ) -> None:
        container.document_service().bear_draft(project, DRAFT)
        run = _chat(session, _brain(session, project, environment))

        with pytest.raises(RecordNotFoundException) as refused:
            _done(container, run, "project.md/A9")

        assert refused.value.message == "Block project.md/A9 was not found"
        assert _effects(session) == []
