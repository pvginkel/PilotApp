"""The record's own writes: a person's answer, Done on an action, undo, Done
on a document, Read and Reviewed (design 1 §6.4, F32.4); a work item's place
and its done at its turn's end (DB Work, decision 44); the close that continues
a run whose documents are all closed (decision 44; reviews 1 and 3); the
close of an item of Pilot's own that places the job after it, which its Undo
withdraws before its brief (DB decision 45; F14.1; V24, V29); and the debrief's
notice a work item's done places (DB decision 82)."""

import json
import uuid
from datetime import UTC, datetime, timedelta

import pilot_dsl
import pytest
from dependency_injector import providers
from flask import Flask
from psycopg.errors import LockNotAvailable
from sqlalchemy import event, select
from sqlalchemy import text as sql
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session as DbSession

from app import models
from app.database import scoped_session
from app.engine.bus import EngineEvent, ProjectChanged, TreeHashMoved, WriteBackOwed
from app.engine.paths import sha256_hex, tree_path
from app.engine.record import RecordService, autopilot_may_take
from app.engine.record_close import (
    close_starts_work,
    owes_write_back,
    resume_message,
    write_back_owed,
)
from app.exceptions import InvalidOperationException, RecordNotFoundException
from app.extensions import db
from app.models import (
    Block,
    Document,
    DocumentVersion,
    Environment,
    Item,
    PlanTask,
    Project,
    Turn,
    User,
    Wait,
    Work,
)
from app.models.reference import (
    AnswerChannel,
    ProjectState,
    SessionState,
    TaskStatus,
    TransitionKind,
    UserKind,
    VersionCause,
    WorkTrigger,
)
from app.services.auth_service import AuthContext
from app.services.container import ServiceContainer
from app.services.job_service import NEXT_TITLE
from app.services.session_scope import STORE_REPO
from app.services.timeline_service import waiting_on
from app.services.working_on_reading import Reading
from app.utils.after_commit import clear_after_commit_callbacks
from tests.support.debriefs import give_debrief, pass_after, placed_notice
from tests.support.environments import store_environment
from tests.support.fake_sidecar import FakeSidecar
from tests.support.locks import in_thread, lock_waits
from tests.support.pilot_notes import a_turn, noted
from tests.support.starts import configured_starts
from tests.support.statements import sent
from tests.support.supervisor import Supervise, wait_until
from tests.support.working_on import Camp

DECISION = """---
title: Which tent?
---

```decision id=D1
options:
  - Dome
  - Tunnel
recommend: Dome
```
"""

ACTION = """---
title: Put the key into OpenBao
---

```action id=A1
```
"""

ACTION_WITH_OPTIONS = """---
title: Try the fix
---

```action id=A1
options:
  - Works
  - Doesn't
```
"""

QUESTION_DRAFT = """---
title: Badges
---

```question id=Q1
default: Blue
```
"""

TWO_ASKS = """---
title: Camp plan
---

```decision id=D1
options:
  - Dome
  - Tunnel
```

```question id=Q1
default: The lake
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

RECOMMENDED = """---
title: Camp plan
---

```decision id=D1
options:
  - Dome
  - Tunnel
recommend: Dome
```

```decision id=D2
proposal: Cook on the fire.
```

```decision id=C1
type: confirmation
because: rider
proposal: Book the site.
```

```question id=Q1
default: The lake
```

```action id=A1
done: 2026-10-12T11:00:00Z
by: ada
```
"""

UNREADY = """---
title: Camp chores
---

```question id=Q1
```

```action id=A1
```

```question id=Q2
default: The lake
```
"""

SETTLED = """---
title: Camp plan
---

```decision id=D1
options:
  - Dome
  - Tunnel
answer: Dome
by: agent
at: 2026-10-12T09:30:00Z
```

```question id=Q1
answer: deferred
by: agent
at: 2026-10-12T09:30:00Z
to: plan
```
"""

NOTICE = "---\ntitle: The palette\n---\n\nBlue and green.\n"

CLAIMED = """---
title: Cut-over plan
---

```decision id=D1
options:
  - Dome
  - Tunnel
answer: Dome
by: agent
at: 2026-10-12T09:30:00Z
```

```action id=A1
answer: Pilot does it
by: agent
at: 2026-10-12T09:30:00Z
note: Rotating the CI token
```
"""

CLAIMED_ACTION = """---
title: Rotate the CI token
---

```action id=A1
answer: Pilot does it
by: agent
at: 2026-10-12T09:30:00Z
```
"""

SETTLED_ONE_BLOCK = {
    "answered": """---
title: Which tent?
---

```decision id=D1
options:
  - Dome
  - Tunnel
answer: Dome
by: agent
at: 2026-10-12T09:30:00Z
```
""",
    "deferred": """---
title: Where to camp?
---

```question id=Q1
answer: deferred
by: agent
at: 2026-10-12T09:30:00Z
to: plan
```
""",
    "claimed-and-done": """---
title: Rotate the CI token
---

```action id=A1
done: 2026-10-12T10:30:00Z
by: agent
note: Rotated; the runners took the new token
```
""",
}


def _z(moment: datetime | None) -> str:
    assert moment is not None
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _bear(
    session: DbSession,
    container: ServiceContainer,
    project: Project,
    project_session: models.Session,
    kind: str,
    title: str,
    text: str,
) -> tuple[Item, Document]:
    item = container.document_service().bear_item(
        project, kind, title, project_session, text
    )
    return item, session.get_one(Document, item.id)


def _block(session: DbSession, document: Document, local_id: str) -> Block:
    return session.scalars(
        select(Block).where(
            Block.document_id == document.id, Block.local_id == local_id
        )
    ).one()


def _versions(
    session: DbSession, document: Document
) -> list[tuple[int, VersionCause, str]]:
    return [
        (version.number, version.cause_code, version.text)
        for version in session.scalars(
            select(DocumentVersion)
            .where(DocumentVersion.document_id == document.id)
            .order_by(DocumentVersion.number)
        )
    ]


def _agent(session: DbSession) -> User:
    return session.scalars(select(User).where(User.handle == "agent")).one()


def _task(
    session: DbSession, project: Project, task_id: str, *, removed: bool = False
) -> PlanTask:
    task = PlanTask(
        project_id=project.id,
        task_id=task_id,
        position=None if removed else 1,
        title=f"Task {task_id}",
        status_code=TaskStatus.PENDING,
        removed_at=datetime.now(UTC) if removed else None,
    )
    session.add(task)
    session.flush()
    return task


def _writer_without_the_block(
    monkeypatch: pytest.MonkeyPatch, writer: str, local_id: str
) -> None:
    """The DSL's `writer` handed the text with block `local_id` gone, which
    the engine's own look-up of the block keeps from it: its real refusal."""
    real = getattr(pilot_dsl, writer)
    monkeypatch.setattr(
        pilot_dsl,
        writer,
        lambda text, *args, **kwargs: real(
            text.replace(f"id={local_id}", "id=Z9"), *args, **kwargs
        ),
    )


def _done(item: Item) -> tuple[datetime | None, str | None, uuid.UUID | None]:
    return item.done_at, item.done_cause_code, item.done_by_user_id


def _textless(
    session: DbSession,
    project: Project,
    project_session: models.Session,
    kind: str,
    seq: int = 1,
) -> Item:
    """An open item of `kind`, a work or wait item, which has no Document."""
    item = Item(
        project_id=project.id,
        seq=seq,
        kind_code=kind,
        title="Build the camp",
        created_by_session_id=project_session.id,
    )
    session.add(item)
    session.flush()
    return item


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
        ben = container.test_data_service().person("ben", "Ben Example")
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

    @pytest.mark.parametrize(
        ("close", "kind", "text"), [each for each in RESENT if each[0] != "done_action"]
    )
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


FINISH = datetime(2026, 10, 19, 15, 0, 1, 250000, tzinfo=UTC)
"""Finish's instant, kept whole by the close."""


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


REGISTERED_PATH = "/work/Example/refinement.md"


def _registered(
    session: DbSession,
    container: ServiceContainer,
    project: Project,
    project_session: models.Session,
    text: str,
    path: str = REGISTERED_PATH,
) -> tuple[Item, Document]:
    """A document `project_session` registered, read at the end of its run."""
    documents = container.document_service()
    item = documents.register(project, project_session, path).item
    document = session.get_one(Document, item.id)
    documents.publish_read(document, text, project_session.id)
    return item, document


def _owed_events(events: list[EngineEvent]) -> list[EngineEvent]:
    return [event for event in events if isinstance(event, WriteBackOwed)]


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


SURVEY_PATH = "/work/Example/survey.md"
CONTINUED = (
    "Your documents were answered and written back in place: {paths}."
    " Read the answers and continue."
)


def _ended_run(
    container: ServiceContainer,
    project: Project,
    run: models.Session,
    at: datetime | None = None,
) -> models.Session:
    """`run` placed as a work item whose run ended on its conversation, its
    work item done at its turn's end (decision 44), `at` when given, else
    now."""
    run.conversation_id = "conv-1"
    run.state_code = SessionState.IDLE
    records = container.record_service()
    records.place_work(project, run, "Refining the camp", repo="example/Example")
    records.work_done(run.id, at or datetime.now(UTC))
    return run


def _continuations(session: DbSession, project: Project) -> list[Work]:
    """The project's work items that continue a run (decision 44)."""
    return list(
        session.scalars(
            select(Work)
            .where(Work.project_id == project.id, Work.trigger_item_id.is_not(None))
            .execution_options(populate_existing=True)
        )
    )


def _first_message(session: DbSession, work: Work) -> str:
    (turn,) = session.scalars(select(Turn).where(Turn.session_id == work.id))
    return turn.message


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


class TestRecordServiceCloseUnanswered:
    def test_every_open_item_but_the_opening_is_done_unanswered(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
        person: User,
    ) -> None:
        documents = container.document_service()
        opening = documents.bear_opening(project, "Camp", person, "Let's camp.\n")
        decision, _ = _bear(
            session,
            container,
            project,
            project_session,
            "decision",
            "Which tent?",
            DECISION,
        )
        notice, _ = _bear(
            session, container, project, project_session, "notice", "Palette", NOTICE
        )
        work = _textless(session, project, project_session, "work", seq=4)
        wait = _textless(session, project, project_session, "timed_wait", seq=5)
        records = container.record_service()
        records.read(notice, person)
        read = _done(notice)

        records.close_unanswered(project, person, FINISH)

        assert [_done(item) for item in (decision, work, wait)] == [
            (FINISH, "finished", person.id)
        ] * 3
        assert _done(notice) == read
        assert _done(opening) == (None, None, None)

    def test_the_text_is_untouched(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
        person: User,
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
        versions = _versions(session, document)

        container.record_service().close_unanswered(project, person, FINISH)

        assert document.published_text == DECISION
        assert _versions(session, document) == versions

    def test_a_closed_item_offers_no_undo(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
        person: User,
    ) -> None:
        item, _ = _bear(
            session, container, project, project_session, "notice", "Palette", NOTICE
        )
        records = container.record_service()
        records.close_unanswered(project, person, FINISH)

        with pytest.raises(InvalidOperationException) as refused:
            records.undo(item)

        assert refused.value.cause == "an item done as finished offers no undo"

    def test_another_projects_items_stay_open(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
        person: User,
    ) -> None:
        other = Project(created_by_user_id=person.id)
        session.add(other)
        session.flush()
        item, _ = _bear(
            session, container, project, project_session, "notice", "Palette", NOTICE
        )

        container.record_service().close_unanswered(other, person, FINISH)

        assert _done(item) == (None, None, None)

    def test_the_close_moves_the_timeline_once(
        self,
        session: DbSession,
        container: ServiceContainer,
        engine_events: list[EngineEvent],
        project: Project,
        project_session: models.Session,
        person: User,
    ) -> None:
        for title in ("Palette", "Badges"):
            _bear(session, container, project, project_session, "notice", title, NOTICE)
        with scoped_session(container):
            pass
        engine_events.clear()

        with scoped_session(container):
            container.record_service().close_unanswered(project, person, FINISH)

        assert engine_events == [
            TreeHashMoved(
                f"draft-{project.number}/timeline.json",
                container.view_service().timeline(project).hash,
            ),
            ProjectChanged(project.id),
        ]

    def test_with_nothing_open_nothing_moves(
        self,
        container: ServiceContainer,
        engine_events: list[EngineEvent],
        project: Project,
        person: User,
    ) -> None:
        with scoped_session(container):
            container.record_service().close_unanswered(project, person, FINISH)

        assert engine_events == []


class TestRecordServiceEvents:
    def test_an_answer_moves_its_path_and_the_timeline_and_modifies_nothing(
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
            pass
        engine_events.clear()

        with scoped_session(container):
            container.record_service().answer(document, "D1", person, "Tunnel")
            assert engine_events == []

        assert document.published_text is not None
        assert engine_events == [
            TreeHashMoved(
                f"draft-{project.number}/items/1-which-tent.md",
                sha256_hex(document.published_text),
            ),
            ProjectChanged(project.id),
            TreeHashMoved(
                f"draft-{project.number}/timeline.json",
                container.view_service().timeline(project).hash,
            ),
        ]

    def test_an_answer_in_a_document_moves_its_path_and_its_project(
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
            "document",
            "Camp plan",
            TWO_ASKS,
        )
        with scoped_session(container):
            pass
        engine_events.clear()

        with scoped_session(container):
            container.record_service().answer(document, "D1", person, "Dome")

        assert document.published_text is not None
        assert engine_events == [
            TreeHashMoved(
                f"draft-{project.number}/items/1-camp-plan.md",
                sha256_hex(document.published_text),
            ),
            ProjectChanged(project.id),
        ]

    @pytest.mark.parametrize("write", ["read", "undo"])
    def test_a_mark_and_its_undo_move_the_timeline_alone(
        self,
        session: DbSession,
        container: ServiceContainer,
        engine_events: list[EngineEvent],
        project: Project,
        project_session: models.Session,
        person: User,
        write: str,
    ) -> None:
        item, _ = _bear(
            session,
            container,
            project,
            project_session,
            "notice",
            "The palette",
            NOTICE,
        )
        records = container.record_service()
        if write == "undo":
            records.read(item, person)
        with scoped_session(container):
            pass
        engine_events.clear()

        with scoped_session(container):
            if write == "undo":
                records.undo(item)
            else:
                records.read(item, person)

        assert engine_events == [
            TreeHashMoved(
                f"draft-{project.number}/timeline.json",
                container.view_service().timeline(project).hash,
            ),
            ProjectChanged(project.id),
        ]

    def test_done_moves_its_path_and_the_timeline(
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
            "document",
            "Camp plan",
            RECOMMENDED,
        )
        with scoped_session(container):
            pass
        engine_events.clear()

        with scoped_session(container):
            container.record_service().done(item, person)

        assert document.published_text is not None
        assert engine_events == [
            TreeHashMoved(
                f"draft-{project.number}/items/1-camp-plan.md",
                sha256_hex(document.published_text),
            ),
            ProjectChanged(project.id),
            TreeHashMoved(
                f"draft-{project.number}/timeline.json",
                container.view_service().timeline(project).hash,
            ),
        ]

    def test_the_timeline_shows_the_done(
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

        shown = json.loads(container.view_service().timeline(project).text)
        assert shown["items"][0]["done"] == {
            "at": _z(item.done_at),
            "cause": "answered",
            "by": "ada",
        }


class TestRecordServiceSequences:
    """Design 1 §5.8's second sequence and the held case of §5.2, through the
    fake sidecar."""

    def test_a_record_write_reaches_the_file(
        self,
        session: DbSession,
        container: ServiceContainer,
        fake_sidecar: FakeSidecar,
        project: Project,
        project_session: models.Session,
        person: User,
    ) -> None:
        with scoped_session(container):
            item = container.document_service().bear_item(
                project, "decision", "Which tent?", project_session, DECISION
            )
        fake_sidecar.drain()
        path = f"draft-{project.number}/items/1-which-tent.md"
        document = session.get_one(Document, item.id)

        with scoped_session(container):
            container.record_service().answer(document, "D1", person, "Tunnel")

        assert fake_sidecar.drain() == [path, f"draft-{project.number}/timeline.json"]
        assert fake_sidecar.text(path) == document.published_text

        with scoped_session(container):
            container.record_service().undo(item)

        assert fake_sidecar.drain() == [path, f"draft-{project.number}/timeline.json"]
        assert fake_sidecar.text(path) == DECISION

    def test_a_write_while_held_rides_the_next_clean_save(
        self,
        session: DbSession,
        container: ServiceContainer,
        fake_sidecar: FakeSidecar,
        project: Project,
        project_session: models.Session,
        person: User,
    ) -> None:
        with scoped_session(container):
            item = container.document_service().bear_item(
                project, "document", "Camp plan", project_session, TWO_ASKS
            )
        fake_sidecar.drain()
        path = f"draft-{project.number}/items/1-camp-plan.md"
        broken = TWO_ASKS + "\n```question id=Q2\n"
        fake_sidecar.save(path, broken)
        assert container.tree_service().held_path(path)
        document = session.get_one(Document, item.id)

        with scoped_session(container):
            container.record_service().answer(document, "D1", person, "Dome")

        answered = document.published_text
        assert answered is not None
        assert "answer: Dome\nby: ada\n" in answered
        assert fake_sidecar.drain() == []
        assert container.tree_service().read(path).content == broken.encode()

        fixed = TWO_ASKS.replace("# Camp plan\n", "# Camp plan\n\nRain is due.\n")
        answer = fake_sidecar.save(path, fixed)

        merged = answered.replace("# Camp plan\n", "# Camp plan\n\nRain is due.\n")
        assert not container.tree_service().held_path(path)
        assert answer.content == merged.encode()
        assert fake_sidecar.text(path) == merged
        assert document.published_text == merged


ENVIRONMENT_ID = "example-env-1"


def _committed_items(app: Flask) -> tuple[uuid.UUID, uuid.UUID, uuid.UUID]:
    """A draft project with a decision and a notice, committed: the
    person's id and the two items'."""
    container = app.container
    with scoped_session(container) as session:
        person = User(
            kind_code=UserKind.PERSON,
            subject="subject-ada",
            handle="ada",
            name="Ada Example",
            avatar_slot=1,
        )
        session.add(person)
        session.flush()
        project = Project(created_by_user_id=person.id)
        session.add(project)
        session.add(Environment(id=ENVIRONMENT_ID, name="Example-1", exempt=False))
        session.flush()
        run = models.Session(
            project_id=project.id,
            environment_id=ENVIRONMENT_ID,
            kind_code="work",
            cwd="/work/Example",
            token_hash="1" * 64,
            state_code=SessionState.RUNNING,
        )
        session.add(run)
        session.flush()
        documents = container.document_service()
        decision = documents.bear_item(
            project, "decision", "Which tent?", run, DECISION
        )
        notice = documents.bear_item(project, "notice", "The palette", run, NOTICE)
        return person.id, decision.id, notice.id


class TestRecordServiceRowLock:
    """A record write and an ingest of one document never interleave (TD
    §8.5)."""

    @pytest.mark.parametrize("write", ["answer", "read"])
    def test_a_write_waits_for_the_documents_row(
        self, committed_app: Flask, write: str
    ) -> None:
        person_id, decision_id, notice_id = _committed_items(committed_app)
        item_id = decision_id if write == "answer" else notice_id
        container = committed_app.container
        with committed_app.app_context():
            engine = db.engine

        with engine.connect() as holder:
            holder.execute(
                sql("SELECT id FROM documents WHERE id = :id FOR KEY SHARE"),
                {"id": item_id},
            )
            with (
                pytest.raises(OperationalError) as raised,
                scoped_session(container) as session,
            ):
                session.execute(sql("SET LOCAL lock_timeout = '200ms'"))
                records = container.record_service()
                person = session.get_one(User, person_id)
                if write == "answer":
                    records.answer(
                        session.get_one(Document, item_id), "D1", person, "Tunnel"
                    )
                else:
                    records.read(session.get_one(Item, item_id), person)
            holder.rollback()

        assert isinstance(raised.value.orig, LockNotAvailable)
        with scoped_session(container) as session:
            assert session.get_one(Item, item_id).done_at is None
            assert session.get_one(Document, decision_id).published_text == DECISION

    def test_undo_waits_for_the_projects_row(self, committed_app: Flask) -> None:
        person_id, decision_id, _ = _committed_items(committed_app)
        container = committed_app.container
        with scoped_session(container) as session:
            container.record_service().answer(
                session.get_one(Document, decision_id),
                "D1",
                session.get_one(User, person_id),
                "Tunnel",
            )
            project_id = session.get_one(Item, decision_id).project_id
        with committed_app.app_context():
            engine = db.engine

        # What Finish and Reopen hold while they change the project's state.
        with engine.connect() as holder:
            holder.execute(
                sql("SELECT id FROM projects WHERE id = :id FOR NO KEY UPDATE"),
                {"id": project_id},
            )
            with (
                pytest.raises(OperationalError) as raised,
                scoped_session(container) as session,
            ):
                session.execute(sql("SET LOCAL lock_timeout = '200ms'"))
                container.record_service().undo(session.get_one(Item, decision_id))
            holder.rollback()

        assert isinstance(raised.value.orig, LockNotAvailable)
        with scoped_session(container) as session:
            assert session.get_one(Item, decision_id).done_cause_code == "answered"

    @pytest.mark.parametrize("write", ["answer", "read"])
    def test_a_close_waits_for_the_projects_row(
        self, committed_app: Flask, write: str
    ) -> None:
        person_id, decision_id, notice_id = _committed_items(committed_app)
        item_id = decision_id if write == "answer" else notice_id
        container = committed_app.container
        with scoped_session(container) as session:
            project_id = session.get_one(Item, item_id).project_id
        with committed_app.app_context():
            engine = db.engine

        # What Archive holds while it changes the project's standing (D012).
        with engine.connect() as holder:
            holder.execute(
                sql("SELECT id FROM projects WHERE id = :id FOR NO KEY UPDATE"),
                {"id": project_id},
            )
            with (
                pytest.raises(OperationalError) as raised,
                scoped_session(container) as session,
            ):
                session.execute(sql("SET LOCAL lock_timeout = '200ms'"))
                records = container.record_service()
                person = session.get_one(User, person_id)
                if write == "answer":
                    records.answer(
                        session.get_one(Document, item_id), "D1", person, "Tunnel"
                    )
                else:
                    records.read(session.get_one(Item, item_id), person)
            holder.rollback()

        assert isinstance(raised.value.orig, LockNotAvailable)
        with scoped_session(container) as session:
            assert session.get_one(Item, item_id).done_at is None

    def test_the_close_waits_for_an_open_items_document_row(
        self, committed_app: Flask
    ) -> None:
        person_id, decision_id, notice_id = _committed_items(committed_app)
        container = committed_app.container
        with committed_app.app_context():
            engine = db.engine

        with engine.connect() as holder:
            holder.execute(
                sql("SELECT id FROM documents WHERE id = :id FOR KEY SHARE"),
                {"id": notice_id},
            )
            with (
                pytest.raises(OperationalError) as raised,
                scoped_session(container) as session,
            ):
                session.execute(sql("SET LOCAL lock_timeout = '200ms'"))
                person = session.get_one(User, person_id)
                project = session.get_one(
                    Project, session.get_one(Item, notice_id).project_id
                )
                container.record_service().close_unanswered(project, person, FINISH)
            holder.rollback()

        assert isinstance(raised.value.orig, LockNotAvailable)
        with scoped_session(container) as session:
            assert [
                session.get_one(Item, item_id).done_at
                for item_id in (decision_id, notice_id)
            ] == [None, None]


ADA = AuthContext(
    subject="subject-ada", email=None, name="Ada Example", roles={"editor"}
)
"""The person `_committed_run` commits, signed in."""


def _committed_run(
    app: Flask, documents: int
) -> tuple[uuid.UUID, uuid.UUID, list[uuid.UUID]]:
    """An open project whose work item's run ended, with `documents`
    decisions it registered, each read at its end, committed: the person's
    id, the project's and the documents'."""
    container = app.container
    with scoped_session(container) as session:
        person = User(
            kind_code=UserKind.PERSON,
            subject="subject-ada",
            handle="ada",
            name="Ada Example",
            avatar_slot=1,
        )
        session.add(person)
        session.flush()
        project = Project(
            created_by_user_id=person.id, state_code=ProjectState.OPEN, slug="camp"
        )
        session.add(project)
        session.add(Environment(id=ENVIRONMENT_ID, name="Example-1", exempt=False))
        session.flush()
        run = models.Session(
            project_id=project.id,
            environment_id=ENVIRONMENT_ID,
            kind_code="work",
            cwd="/work/Example",
            token_hash="1" * 64,
            state_code=SessionState.IDLE,
        )
        session.add(run)
        session.flush()
        _ended_run(container, project, run)
        items = [
            _registered(
                session, container, project, run, DECISION, f"/work/Example/{n}.md"
            )[0].id
            for n in range(documents)
        ]
        return person.id, project.id, items


def _answered(
    container: ServiceContainer, person_id: uuid.UUID, item_id: uuid.UUID
) -> bool:
    """The person's answer that closes the decision, committed; False when
    Finish closed it first."""
    with scoped_session(container) as session:
        try:
            container.record_service().answer(
                session.get_one(Document, item_id),
                "D1",
                session.get_one(User, person_id),
                "Tunnel",
            )
        except InvalidOperationException as refused:
            assert refused.cause == "the item is done"
            return False
        return True


def _undone(container: ServiceContainer, item_id: uuid.UUID) -> bool:
    """The Undo of the item, committed; False when a continuation consumed
    it first."""
    with scoped_session(container) as session:
        try:
            container.record_service().undo(session.get_one(Item, item_id))
        except InvalidOperationException as refused:
            assert refused.cause == "a session has taken the item's answers"
            return False
        return True


def _committed_continuations(container: ServiceContainer) -> list[Work]:
    with scoped_session(container) as session:
        return list(
            session.scalars(select(Work).where(Work.trigger_item_id.is_not(None)))
        )


class TestRecordServiceReleaseLocks:
    """A close of a registered document takes its project's row first, in
    the start's lock order, so it serialises with Finish, an Undo and another
    close (review 3; V22)."""

    @pytest.mark.parametrize(
        "held",
        [
            pytest.param("FOR SHARE", id="an-undos"),
            pytest.param("FOR NO KEY UPDATE", id="finishs"),
            pytest.param("FOR UPDATE", id="another-closes"),
        ],
    )
    def test_it_waits_for_the_projects_row_before_it_locks_the_documents(
        self, committed_app: Flask, held: str
    ) -> None:
        person_id, project_id, (item_id,) = _committed_run(committed_app, 1)
        container = committed_app.container
        with committed_app.app_context():
            engine = db.engine

        with engine.connect() as holder:
            holder.execute(
                sql(f"SELECT id FROM projects WHERE id = :id {held}"),
                {"id": project_id},
            )
            close = in_thread(lambda: _answered(container, person_id, item_id))
            wait_until(lambda: lock_waits(container) == 1, "the close waiting")
            with engine.connect() as other:
                other.execute(
                    sql("SELECT id FROM documents WHERE id = :id FOR UPDATE NOWAIT"),
                    {"id": item_id},
                )
                other.rollback()
            holder.rollback()

        assert close.result()
        (work,) = _committed_continuations(container)
        with scoped_session(container) as session:
            assert session.get_one(Item, item_id).consumed_session_id == work.id

    def test_two_closes_of_the_runs_last_documents_place_one_continuation(
        self, committed_app: Flask
    ) -> None:
        person_id, project_id, items = _committed_run(committed_app, 2)
        container = committed_app.container
        with committed_app.app_context():
            engine = db.engine

        with engine.connect() as holder:
            holder.execute(
                sql("SELECT id FROM projects WHERE id = :id FOR SHARE"),
                {"id": project_id},
            )
            closes = [
                in_thread(
                    lambda item_id=item_id: _answered(container, person_id, item_id)
                )
                for item_id in items
            ]
            wait_until(lambda: lock_waits(container) == 2, "both closes waiting")
            holder.rollback()

        assert [close.result() for close in closes] == [True, True]
        (work,) = _committed_continuations(container)
        with scoped_session(container) as session:
            assert [
                session.get_one(Item, item_id).consumed_session_id for item_id in items
            ] == [work.id, work.id]

    def test_the_last_close_and_finish_at_once_neither_deadlock_nor_continue_both(
        self, committed_app: Flask
    ) -> None:
        person_id, project_id, (item_id,) = _committed_run(committed_app, 1)
        container = committed_app.container
        with committed_app.app_context():
            engine = db.engine

        def finish() -> None:
            with scoped_session(container):
                container.project_service().transition(
                    ADA, project_id, TransitionKind.FINISHED
                )

        with engine.connect() as holder:
            holder.execute(
                sql("SELECT id FROM projects WHERE id = :id FOR SHARE"),
                {"id": project_id},
            )
            close = in_thread(lambda: _answered(container, person_id, item_id))
            finished = in_thread(finish)
            wait_until(lambda: lock_waits(container) == 2, "both waiting")
            holder.rollback()

        answered = close.result()
        finished.result()
        continuations = _committed_continuations(container)
        with scoped_session(container) as session:
            item = session.get_one(Item, item_id)
            if answered:
                # The close went first: Finish stopped its continuation and
                # closed its work item.
                (work,) = continuations
                assert item.consumed_session_id == work.id
                assert (
                    session.get_one(models.Session, work.id).state_code
                    == SessionState.STOPPED
                )
                assert session.get_one(Item, work.id).done_cause_code == "finished"
            else:
                assert continuations == []
                assert item.done_cause_code == "finished"

    def test_an_undo_and_the_last_close_at_once_never_continue_a_reopened_run(
        self, committed_app: Flask
    ) -> None:
        person_id, project_id, (first, last) = _committed_run(committed_app, 2)
        container = committed_app.container
        assert _answered(container, person_id, first)
        with committed_app.app_context():
            engine = db.engine

        with engine.connect() as holder:
            holder.execute(
                sql("SELECT id FROM projects WHERE id = :id FOR NO KEY UPDATE"),
                {"id": project_id},
            )
            undo = in_thread(lambda: _undone(container, first))
            close = in_thread(lambda: _answered(container, person_id, last))
            wait_until(lambda: lock_waits(container) == 2, "both waiting")
            holder.rollback()

        undone = undo.result()
        assert close.result()
        continuations = _committed_continuations(container)
        with scoped_session(container) as session:
            reopened = session.get_one(Item, first)
            if undone:
                assert continuations == []
                assert reopened.done_at is None
            else:
                (work,) = continuations
                assert reopened.consumed_session_id == work.id


def _work_session(
    session: DbSession, project: Project, environment: Environment
) -> models.Session:
    """A work Session of `project` whose start is written, with no Item yet."""
    run = models.Session(
        project_id=project.id,
        environment_id=environment.id,
        kind_code="work",
        cwd="/work/Example",
        token_hash=uuid.uuid4().hex,
        state_code=SessionState.STARTING,
    )
    session.add(run)
    session.flush()
    return run


class TestRecordServicePlaceWork:
    def test_the_item_its_work_and_its_session_are_one_id(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
        environment: Environment,
    ) -> None:
        _bear(session, container, project, project_session, "notice", "Palette", NOTICE)
        run = _work_session(session, project, environment)

        work = container.record_service().place_work(project, run, "Renaming the badge")

        item = session.get_one(Item, run.id)
        assert work.id == item.id == run.id
        assert (item.project_id, item.seq, item.kind_code, item.title) == (
            project.id,
            2,
            "work",
            "Renaming the badge",
        )
        assert item.plan_task_id is None
        # Created by its own Session (DB Work), not the project's.
        assert (item.created_by_session_id, item.created_by_user_id) == (run.id, None)
        assert _done(item) == (None, None, None)
        assert (work.project_id, work.session_kind_code) == (project.id, "work")
        assert (work.trigger_code, work.trigger_item_id) == (None, None)
        assert session.get(Document, item.id) is None

    @pytest.mark.parametrize("autopilot", [True, False])
    def test_the_work_keeps_the_switchs_setting_it_was_placed_under(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        autopilot: bool,
    ) -> None:
        project.autopilot = autopilot
        session.flush()
        run = _work_session(session, project, environment)

        work = container.record_service().place_work(project, run, "Renaming")
        project.autopilot = not autopilot
        session.flush()

        assert session.get_one(Work, work.id, populate_existing=True).autopilot is (
            autopilot
        )

    def test_it_works_on_a_task_of_the_plan(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        _task(session, project, "build")
        run = _work_session(session, project, environment)

        container.record_service().place_work(project, run, "Building", "build")

        assert session.get_one(Item, run.id).plan_task_id == "build"

    @pytest.mark.parametrize("removed", [False, True], ids=["unknown", "removed"])
    def test_a_task_not_in_the_plan_is_not_found(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        removed: bool,
    ) -> None:
        if removed:
            _task(session, project, "build", removed=True)
        run = _work_session(session, project, environment)

        with pytest.raises(RecordNotFoundException) as raised:
            container.record_service().place_work(project, run, "Building", "build")

        assert raised.value.message == (f"Plan task {project.id}/build was not found")
        assert session.get(Item, run.id) is None
        assert session.get(Work, run.id) is None

    def test_its_place_moves_the_timeline(
        self,
        session: DbSession,
        container: ServiceContainer,
        engine_events: list[EngineEvent],
        project: Project,
        environment: Environment,
    ) -> None:
        run = _work_session(session, project, environment)

        with scoped_session(container):
            container.record_service().place_work(project, run, "Renaming")
            assert engine_events == []

        assert engine_events == [
            TreeHashMoved(
                f"draft-{project.number}/timeline.json",
                container.view_service().timeline(project).hash,
            ),
            ProjectChanged(project.id),
        ]
        timeline = json.loads(container.view_service().timeline(project).text)
        assert [(item["kind"], item["title"]) for item in timeline["items"]] == [
            ("work", "Renaming")
        ]

    def test_a_worker_s_run_keeps_its_brief_and_moves_its_file_before_the_timeline(
        self,
        session: DbSession,
        container: ServiceContainer,
        engine_events: list[EngineEvent],
        project: Project,
        environment: Environment,
    ) -> None:
        """The brief as given, its file born with the run (DB 652)."""
        run = _work_session(session, project, environment)
        brief = "Rename the badge.\n\nKeep the colour.\n"

        with scoped_session(container):
            work = container.record_service().place_work(
                project, run, "Renaming the badge", brief=brief
            )

        assert work.brief == brief
        assert engine_events == [
            TreeHashMoved(
                f"draft-{project.number}/briefs/1-renaming-the-badge.md",
                sha256_hex(brief),
            ),
            TreeHashMoved(
                f"draft-{project.number}/timeline.json",
                container.view_service().timeline(project).hash,
            ),
            ProjectChanged(project.id),
        ]

    def test_a_run_placed_with_no_brief_keeps_none_and_has_no_file(
        self,
        session: DbSession,
        container: ServiceContainer,
        engine_events: list[EngineEvent],
        project: Project,
        environment: Environment,
    ) -> None:
        run = _work_session(session, project, environment)

        with scoped_session(container):
            work = container.record_service().place_work(project, run, "Renaming")

        assert work.brief is None
        assert [
            event.path for event in engine_events if isinstance(event, TreeHashMoved)
        ] == [f"draft-{project.number}/timeline.json"]


class TestRecordServiceWorkDone:
    AT = datetime(2026, 10, 23, 9, 30, 0, tzinfo=UTC)

    def test_the_item_is_done_at_its_turns_end_by_no_one(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        run = _work_session(session, project, environment)
        records = container.record_service()
        records.place_work(project, run, "Renaming")

        records.work_done(run.id, self.AT)

        item = session.get_one(Item, run.id)
        assert _done(item) == (self.AT, "turn_ended", None)
        assert not records.offers_undo(item)

    def test_an_item_finish_closed_first_stays_closed(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        person: User,
    ) -> None:
        run = _work_session(session, project, environment)
        records = container.record_service()
        records.place_work(project, run, "Renaming")
        records.close_unanswered(project, person, FINISH)

        records.work_done(run.id, self.AT)

        assert _done(session.get_one(Item, run.id)) == (
            FINISH,
            "finished",
            person.id,
        )

    def test_its_done_moves_the_timeline(
        self,
        session: DbSession,
        container: ServiceContainer,
        engine_events: list[EngineEvent],
        project: Project,
        environment: Environment,
    ) -> None:
        run = _work_session(session, project, environment)
        with scoped_session(container):
            container.record_service().place_work(project, run, "Renaming")
        engine_events.clear()

        with scoped_session(container):
            container.record_service().work_done(run.id, self.AT)

        assert engine_events == [
            TreeHashMoved(
                f"draft-{project.number}/timeline.json",
                container.view_service().timeline(project).hash,
            ),
            ProjectChanged(project.id),
        ]
        (entry,) = json.loads(container.view_service().timeline(project).text)["items"]
        assert entry["done"] == {
            "at": _z(self.AT),
            "cause": "turn_ended",
            "by": None,
            "note": None,
        }

    def test_it_waits_for_the_items_row(self, committed_app: Flask) -> None:
        """What Finish's close holds while it closes the open items."""
        person_id, _, _ = _committed_items(committed_app)
        container = committed_app.container
        with scoped_session(container) as session:
            project = session.scalars(select(Project)).one()
            environment = session.get_one(Environment, ENVIRONMENT_ID)
            run = _work_session(session, project, environment)
            container.record_service().place_work(project, run, "Renaming")
            run_id = run.id
        with committed_app.app_context():
            engine = db.engine

        with engine.connect() as holder:
            holder.execute(
                sql("SELECT id FROM items WHERE id = :id FOR UPDATE"), {"id": run_id}
            )
            with (
                pytest.raises(OperationalError) as raised,
                scoped_session(container) as session,
            ):
                session.execute(sql("SET LOCAL lock_timeout = '200ms'"))
                container.record_service().work_done(run_id, self.AT)
            holder.rollback()

        assert isinstance(raised.value.orig, LockNotAvailable)
        with scoped_session(container) as session:
            assert session.get_one(Item, run_id).done_at is None


REVIEW = "---\ntitle: The camp survey\n---\n\nThe lake and the forest compared.\n"


def _stopped_work(
    session: DbSession,
    container: ServiceContainer,
    project: Project,
    environment: Environment,
    conversation: str | None = None,
) -> models.Session:
    """A worker's run placed and stopped, on `conversation` where given."""
    run = _work_session(session, project, environment)
    run.state_code = SessionState.STOPPED
    run.conversation_id = conversation
    container.record_service().place_work(project, run, "Renaming")
    return run


class TestRecordServiceCloseWork:
    """A work item's close for good (DB 345 to 350)."""

    REASON = "Replaced by the renaming that takes the badge in"

    def test_a_persons_close_is_done_cancelled_by_them_with_no_note(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        person: User,
    ) -> None:
        run = _stopped_work(session, container, project, environment)
        records = container.record_service()

        records.close_work(project, run.id, person, "close Renaming")

        item = session.get_one(Item, run.id)
        assert item.done_at is not None
        assert _done(item) == (item.done_at, "cancelled", person.id)
        assert session.get_one(Work, run.id).done_note is None
        assert not records.offers_undo(item)

    def test_pilots_close_holds_its_reason_which_the_stores_timeline_carries(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        """DB 346, 350: `timeline.json` carries the Work's `done_note` as it
        carries a Wait's."""
        run = _stopped_work(session, container, project, environment)
        pilot = _agent(session)

        container.record_service().close_work(
            project, run.id, pilot, "close Renaming", note=self.REASON
        )

        item = session.get_one(Item, run.id)
        assert _done(item) == (item.done_at, "cancelled", pilot.id)
        assert session.get_one(Work, run.id).done_note == self.REASON
        (entry,) = json.loads(container.view_service().timeline(project).text)["items"]
        assert entry["done"] == {
            "at": _z(item.done_at),
            "cause": "cancelled",
            "by": pilot.handle,
            "note": self.REASON,
        }

    def test_it_moves_the_timeline(
        self,
        session: DbSession,
        container: ServiceContainer,
        engine_events: list[EngineEvent],
        project: Project,
        environment: Environment,
        person: User,
    ) -> None:
        with scoped_session(container):
            run = _stopped_work(session, container, project, environment)
        engine_events.clear()

        with scoped_session(container):
            container.record_service().close_work(
                project, run.id, person, "close Renaming"
            )

        assert engine_events == [
            TreeHashMoved(
                f"draft-{project.number}/timeline.json",
                container.view_service().timeline(project).hash,
            ),
            ProjectChanged(project.id),
        ]

    def test_a_folded_one_is_closed_unfolded(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        person: User,
    ) -> None:
        """DB 318: the close sets the item's `done_at` and nothing more for
        its fold."""
        run = _stopped_work(session, container, project, environment)
        records = container.record_service()
        item = session.get_one(Item, run.id)
        records.fold(project, item, True)

        records.close_work(project, run.id, person, "close Renaming")
        session.flush()

        session.refresh(item)
        assert (item.done_cause_code, item.folded) == ("cancelled", False)

    def test_it_waits_on_nobody_once_closed(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        person: User,
    ) -> None:
        """DB 225: a stopped Work waits on a person only while it is open."""
        run = _stopped_work(session, container, project, environment)
        assert _waiting(session, project, person) == [run.id]

        container.record_service().close_work(project, run.id, person, "close Renaming")

        assert _waiting(session, project, person) == []

    def test_an_archived_project_refuses_it(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        person: User,
    ) -> None:
        run = _stopped_work(session, container, project, environment)
        project.archived = True

        with pytest.raises(InvalidOperationException) as refused:
            container.record_service().close_work(
                project, run.id, person, "close Renaming"
            )

        assert refused.value.message == (
            "Cannot close Renaming because its project is archived"
        )
        assert _done(session.get_one(Item, run.id)) == (None, None, None)

    @pytest.mark.parametrize(
        ("closed", "reason"),
        [
            ("for good", "it is closed for good"),
            ("at its turn's end", "no document of its conversation is open"),
        ],
    )
    def test_a_done_one_is_refused_and_stays_as_it_was_closed(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        person: User,
        closed: str,
        reason: str,
    ) -> None:
        run = _stopped_work(session, container, project, environment)
        records = container.record_service()
        if closed == "for good":
            records.close_work(project, run.id, person, "close Renaming")
        else:
            records.work_done(run.id, datetime.now(UTC))
        before = _done(session.get_one(Item, run.id))

        with pytest.raises(InvalidOperationException) as refused:
            records.close_work(
                project, run.id, _agent(session), "close Renaming", note=self.REASON
            )

        assert refused.value.message == f"Cannot close Renaming because {reason}"
        assert _done(session.get_one(Item, run.id)) == before
        assert session.get_one(Work, run.id).done_note is None

    def test_it_closes_no_document_and_the_close_of_its_own_continues_nothing(
        self,
        session: DbSession,
        container: ServiceContainer,
        engine_events: list[EngineEvent],
        project: Project,
        environment: Environment,
        person: User,
    ) -> None:
        """DB 348, 349: a document the closed item registered stays open, the
        person's once read; its close owes its write-back and continues
        nothing."""
        run = _stopped_work(session, container, project, environment, "conv-1")
        decision, document = _registered(session, container, project, run, DECISION)
        records = container.record_service()

        records.close_work(project, run.id, person, "close Renaming")

        assert decision.done_at is None

        with scoped_session(container):
            records.answer(document, "D1", person, "Tunnel")

        assert decision.done_cause_code == "answered"
        assert _owed_events(engine_events) == [WriteBackOwed(run.id)]
        assert _continuations(session, project) == []
        assert decision.consumed_at is None

    def test_it_ends_the_run_whose_conversation_it_was_the_latest_of(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
        environment: Environment,
        person: User,
    ) -> None:
        """DB 348: a later run of the conversation, a clarification run among
        them, closed while an earlier one's documents are open: their last
        close continues nothing."""
        run = _ended_run(container, project, project_session)
        decision, document = _registered(session, container, project, run, DECISION)
        later = _stopped_work(session, container, project, environment, "conv-1")
        records = container.record_service()

        records.close_work(project, later.id, person, "close Renaming")
        records.answer(document, "D1", person, "Tunnel")

        assert decision.done_cause_code == "answered"
        assert _continuations(session, project) == []
        assert decision.consumed_at is None

    def test_a_closed_run_of_another_conversation_ends_no_other(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
        environment: Environment,
        person: User,
    ) -> None:
        run = _ended_run(container, project, project_session)
        _, document = _registered(session, container, project, run, DECISION)
        other = _stopped_work(session, container, project, environment, "conv-2")
        records = container.record_service()

        records.close_work(project, other.id, person, "close Renaming")
        records.answer(document, "D1", person, "Tunnel")

        (work,) = _continuations(session, project)
        assert session.get_one(models.Session, work.id).conversation_id == "conv-1"


class TestRecordServiceCloseOfARunWaitingOnItsDocuments:
    """The close for good of a work item done at its turn's end, the latest
    of its conversation, while a document of that conversation is open (DB
    345, 651)."""

    REASON = "Replaced by the refining that takes the hill in"

    def test_its_done_state_is_written_anew_by_its_closer(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
    ) -> None:
        """DB 346, 651: `done_at` the close's time, `cancelled`, by Pilot,
        its reason its note; its document stays open."""
        turned = datetime.now(UTC) - timedelta(hours=1)
        run = _ended_run(container, project, project_session, turned)
        decision, _ = _registered(session, container, project, run, DECISION)
        pilot = _agent(session)

        container.record_service().close_work(
            project, run.id, pilot, "close Refining", note=self.REASON
        )

        item = session.get_one(Item, run.id)
        assert item.done_at is not None
        assert item.done_at > turned
        assert _done(item) == (item.done_at, "cancelled", pilot.id)
        assert session.get_one(Work, run.id).done_note == self.REASON
        assert decision.done_at is None

    def test_its_document_closed_afterwards_continues_nothing(
        self,
        session: DbSession,
        container: ServiceContainer,
        engine_events: list[EngineEvent],
        project: Project,
        project_session: models.Session,
        person: User,
    ) -> None:
        """DB 348, 651: the close is its conversation's end; the document's
        close owes its write-back as any other."""
        run = _ended_run(container, project, project_session)
        decision, document = _registered(session, container, project, run, DECISION)
        records = container.record_service()
        records.close_work(project, run.id, person, "close Refining")

        with scoped_session(container):
            records.answer(document, "D1", person, "Tunnel")

        assert decision.done_cause_code == "answered"
        assert _owed_events(engine_events) == [WriteBackOwed(run.id)]
        assert _continuations(session, project) == []
        assert decision.consumed_at is None

    def test_it_places_no_debrief_notice_its_pass_places_it(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
        person: User,
    ) -> None:
        """DB 609, 651: the notice its turn's end owed is the pass's to place,
        before the close or after it, and the close places none."""
        run = _ended_run(container, project, project_session)
        _registered(session, container, project, run, DECISION)
        give_debrief(session, run)
        records = container.record_service()

        records.close_work(project, run.id, person, "close Refining")

        assert _notices(session, project) == []
        _pass_ends(session, container, project, run, datetime.now(UTC))
        [(_, carried)] = _notices(session, project)
        assert carried == {run.id}

    def test_one_its_conversation_has_gone_on_from_is_refused(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
        environment: Environment,
        person: User,
    ) -> None:
        run = _ended_run(container, project, project_session)
        _registered(session, container, project, run, DECISION)
        later = _stopped_work(session, container, project, environment, "conv-1")
        records = container.record_service()
        records.work_done(later.id, datetime.now(UTC))

        with pytest.raises(InvalidOperationException) as refused:
            records.close_work(project, run.id, person, "close Refining")

        assert refused.value.message == (
            "Cannot close Refining because its conversation has gone on"
        )
        assert _done(session.get_one(Item, run.id))[1:] == ("turn_ended", None)


def _debriefed_run(
    session: DbSession,
    container: ServiceContainer,
    project: Project,
    environment: Environment,
    title: str,
    *,
    subject: str | None = None,
    completes: bool | None = True,
    task: str | None = None,
) -> models.Session:
    """A worker's run placed as `title` on `task`, its debrief given with
    `subject` and whether it `completes` it; `completes` None for a debrief
    given before the two were taken (DB 609)."""
    run = _work_session(session, project, environment)
    container.record_service().place_work(project, run, title, task)
    work = session.get_one(Work, run.id)
    work.debrief = f"How {title.lower()} went."
    work.debrief_subject = subject
    work.debrief_completes = completes
    session.flush()
    return run


def _notices(session: DbSession, project: Project) -> list[tuple[Item, set[uuid.UUID]]]:
    """The project's debrief's notices in order, each with the work items it
    carries."""
    return [
        (
            notice,
            set(
                session.scalars(
                    select(Work.id).where(Work.debrief_notice_id == notice.id)
                )
            ),
        )
        for notice in session.scalars(
            select(Item)
            .where(Item.project_id == project.id, Item.kind_code == "debrief_notice")
            .order_by(Item.seq)
        )
    ]


def _pass_ends(
    session: DbSession,
    container: ServiceContainer,
    project: Project,
    run: models.Session,
    at: datetime,
) -> Item:
    """The pass after the turn of `run`, a done run, placed and ended at
    `at`, its end placing the debrief's notice the run owes: its work
    item."""
    records = container.record_service()
    job = pass_after(session, container, project, run)
    records.work_done(job.id, at)
    records.debrief_notice_after_pass(project, session.get_one(Work, job.id))
    return session.get_one(Item, job.id)


class TestRecordServiceDebriefNotice:
    """The debrief's notice the end of the pass after a work item's turn
    places, and its close for good (DB 609 to 611)."""

    AT = datetime(2026, 11, 16, 9, 30, 0, tzinfo=UTC)
    SUBJECT = "Slice 4 · The tent list"

    def test_the_passs_end_places_a_completing_debriefs_notice_its_runs_done_none(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        """DB 609, 611: once the pass after its turn has ended, after the
        Items that turn registered and the pass's own; titled by its work
        item, it naming no subject."""
        _task(session, project, "build")
        run = _debriefed_run(
            session, container, project, environment, "Renaming", task="build"
        )
        registered, _ = _registered(session, container, project, run, DECISION)

        container.record_service().work_done(run.id, self.AT)

        assert _notices(session, project) == []
        assert session.get_one(Work, run.id).debrief_notice_id is None

        job = _pass_ends(session, container, project, run, self.AT)

        ((notice, carried),) = _notices(session, project)
        assert carried == {run.id}
        assert (job.seq, notice.seq) == (registered.seq + 1, registered.seq + 2)
        assert (notice.title, notice.plan_task_id, notice.urgent) == (
            "Debrief · Renaming",
            "build",
            False,
        )
        assert (notice.for_user_id, notice.created_by_session_id) == (None, None)
        assert notice.created_by_user_id == _agent(session).id
        assert _done(notice) == (None, None, None)
        assert session.get(Document, notice.id) is None
        work = session.get_one(Work, run.id)
        assert (work.debrief_notice_id, work.debrief_notice_kind_code) == (
            notice.id,
            "debrief_notice",
        )

    def test_it_carries_every_earlier_debrief_of_its_subject_that_no_notice_carries(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        """DB 609, 610: a slice planned twice carries both plannings; a
        subject's debrief carried once is carried by no later notice; another
        subject's, an open one's and one that completes, its pass ended in a
        finished project, stay as they are."""
        records = container.record_service()

        def done(title: str, **debrief: object) -> models.Session:
            run = _debriefed_run(
                session, container, project, environment, title, **debrief
            )
            records.work_done(run.id, self.AT)
            _pass_ends(session, container, project, run, self.AT)
            return run

        first = done("Planning", subject=self.SUBJECT, completes=False)
        second = done("Planning again", subject=self.SUBJECT, completes=False)
        other = done("Planning the stove", subject="Slice 5", completes=False)
        open_one = _debriefed_run(
            session,
            container,
            project,
            environment,
            "Planning, still",
            subject=self.SUBJECT,
            completes=False,
        )
        project.slug, project.state_code = "camp", ProjectState.FINISHED
        unplaced = done("Running, finished", subject=self.SUBJECT)
        project.state_code = ProjectState.OPEN
        assert _notices(session, project) == []

        run = done("Running", subject=self.SUBJECT)

        ((notice, carried),) = _notices(session, project)
        assert notice.title == f"Debrief · {self.SUBJECT}"
        assert carried == {first.id, second.id, run.id}
        replanned = done("Planning once more", subject=self.SUBJECT, completes=False)
        rerun = done("Running again", subject=self.SUBJECT)
        assert [carried for _, carried in _notices(session, project)] == [
            {first.id, second.id, run.id},
            {replanned.id, rerun.id},
        ]
        for left in (other, open_one, unplaced):
            assert session.get_one(Work, left.id).debrief_notice_id is None

    def test_it_carries_no_debrief_of_another_project(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        person: User,
    ) -> None:
        """DB 610: every Work a notice carries is of its own project; another
        project's planning of the same subject stays for its own run's."""
        other = Project(created_by_user_id=person.id)
        session.add(other)
        session.flush()
        records = container.record_service()
        elsewhere = _debriefed_run(
            session,
            container,
            other,
            environment,
            "Planning",
            subject=self.SUBJECT,
            completes=False,
        )
        records.work_done(elsewhere.id, self.AT)
        _pass_ends(session, container, other, elsewhere, self.AT)
        run = _debriefed_run(
            session, container, project, environment, "Running", subject=self.SUBJECT
        )
        records.work_done(run.id, self.AT)

        _pass_ends(session, container, project, run, self.AT)

        ((_, carried),) = _notices(session, project)
        assert carried == {run.id}
        assert _notices(session, other) == []
        assert session.get_one(Work, elsewhere.id).debrief_notice_id is None

    @pytest.mark.parametrize(
        "debrief",
        [
            {"subject": "Slice 4", "completes": False},
            {"completes": None},
            None,
        ],
        ids=["it does not complete", "given before its completion", "none"],
    )
    def test_a_debrief_that_does_not_complete_places_none(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        debrief: dict[str, object] | None,
    ) -> None:
        if debrief is None:
            run = _work_session(session, project, environment)
            container.record_service().place_work(project, run, "Renaming")
        else:
            run = _debriefed_run(
                session, container, project, environment, "Renaming", **debrief
            )
        container.record_service().work_done(run.id, self.AT)

        _pass_ends(session, container, project, run, self.AT)

        assert _notices(session, project) == []
        assert session.get_one(Work, run.id).debrief_notice_id is None

    @pytest.mark.parametrize("closed", ["finished", "archived"])
    def test_a_project_finished_or_archived_before_its_pass_ended_gets_none(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        closed: str,
    ) -> None:
        """DB 609, 613: a Finish leaves nothing open, and an archived
        project's timeline takes nothing new, the run done before either."""
        run = _debriefed_run(session, container, project, environment, "Renaming")
        container.record_service().work_done(run.id, self.AT)
        if closed == "finished":
            project.slug, project.state_code = "camp", ProjectState.FINISHED
        else:
            project.archived = True
        session.flush()

        _pass_ends(session, container, project, run, self.AT)

        assert _notices(session, project) == []
        assert session.get_one(Work, run.id).debrief_notice_id is None

    @pytest.mark.parametrize(
        "trigger", [WorkTrigger.ITEM_DONE, WorkTrigger.WAIT_FIRED, WorkTrigger.SETUP]
    )
    def test_the_end_of_a_job_that_is_no_pass_places_none(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        trigger: WorkTrigger,
    ) -> None:
        """A job names its trigger Item whatever its trigger: only the job
        after a worker's turn ends as that run's pass."""
        run = _debriefed_run(session, container, project, environment, "Renaming")
        records = container.record_service()
        records.work_done(run.id, self.AT)
        job = pass_after(session, container, project, run)
        work = session.get_one(Work, job.id)
        work.trigger_code = trigger
        if trigger is WorkTrigger.SETUP:
            work.trigger_item_id = None
        session.flush()
        records.work_done(job.id, self.AT)

        records.debrief_notice_after_pass(project, work)

        assert _notices(session, project) == []

    @pytest.mark.parametrize("first", ["a failed pass", "the run's done"])
    def test_a_work_its_notice_carries_already_is_skipped(
        self,
        session: DbSession,
        container: ServiceContainer,
        engine_events: list[EngineEvent],
        project: Project,
        environment: Environment,
        first: str,
    ) -> None:
        """DB 607: once per Work. A person's Retry of the pass whose failure
        placed it ends as a job after the same run, and a pass in flight when
        this rule landed follows a run whose done had placed it: neither
        places a second, and neither moves the timeline."""
        with scoped_session(container):
            run = _debriefed_run(session, container, project, environment, "Renaming")
            records = container.record_service()
            records.work_done(run.id, self.AT)
            if first == "a failed pass":
                _pass_ends(session, container, project, run, self.AT)
            else:
                records.place_debrief_notice(project, session.get_one(Item, run.id))
            job = pass_after(session, container, project, run)
            ((notice, _),) = _notices(session, project)
            placed = notice.id
        engine_events.clear()

        with scoped_session(container):
            container.record_service().debrief_notice_after_pass(
                project, session.get_one(Work, job.id)
            )

        assert [each.id for each, _ in _notices(session, project)] == [placed]
        assert engine_events == []

    @pytest.mark.parametrize("by", ["person", "Pilot"])
    def test_the_close_for_good_places_it(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        person: User,
        by: str,
    ) -> None:
        """DB 609: a person's Close and Pilot's `stop_work` alike, at the
        close, which no pass follows."""
        planning = _debriefed_run(
            session,
            container,
            project,
            environment,
            "Planning",
            subject=self.SUBJECT,
            completes=False,
        )
        records = container.record_service()
        records.work_done(planning.id, self.AT)
        run = _debriefed_run(
            session, container, project, environment, "Running", subject=self.SUBJECT
        )
        run.state_code = SessionState.STOPPED

        records.close_work(
            project,
            run.id,
            person if by == "person" else _agent(session),
            "close Running",
            note=None if by == "person" else "Replaced",
        )

        ((notice, carried),) = _notices(session, project)
        assert notice.seq == session.get_one(Item, run.id).seq + 1
        assert carried == {planning.id, run.id}

    def test_its_placement_moves_the_timeline(
        self,
        session: DbSession,
        container: ServiceContainer,
        engine_events: list[EngineEvent],
        project: Project,
        environment: Environment,
    ) -> None:
        with scoped_session(container):
            run = _debriefed_run(session, container, project, environment, "Renaming")
            records = container.record_service()
            records.work_done(run.id, self.AT)
            job = pass_after(session, container, project, run)
            records.work_done(job.id, self.AT)
        engine_events.clear()

        with scoped_session(container):
            container.record_service().debrief_notice_after_pass(
                project, session.get_one(Work, job.id)
            )

        assert engine_events == [
            TreeHashMoved(
                f"draft-{project.number}/timeline.json",
                container.view_service().timeline(project).hash,
            ),
            ProjectChanged(project.id),
        ]
        timeline = json.loads(container.view_service().timeline(project).text)
        assert [(item["kind"], item["title"]) for item in timeline["items"]] == [
            ("work", "Renaming"),
            ("work", "Pre-ruling"),
            ("debrief_notice", "Debrief · Renaming"),
        ]


class TestRecordServiceWriteNotable:
    """Pilot's lines on a Work's debrief (DB 636), and the notice's row that
    moves with them (DB 611)."""

    AT = datetime(2026, 11, 19, 9, 30, 0, tzinfo=UTC)
    LINES = "Its first stop: the suite lock was held for forty minutes."

    def test_the_first_lines_are_written_and_later_ones_replace_them(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        run = _debriefed_run(session, container, project, environment, "Renaming")
        records = container.record_service()

        assert records.write_notable(run.id, self.LINES) is False
        assert session.get_one(Work, run.id).debrief_notable == self.LINES

        assert records.write_notable(run.id, "Nothing else.") is True
        assert session.get_one(Work, run.id).debrief_notable == "Nothing else."

    def test_they_touch_nothing_else_of_the_debrief(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        run = _debriefed_run(
            session, container, project, environment, "Renaming", subject="Slice 4"
        )
        other = _debriefed_run(session, container, project, environment, "Planning")
        session.get_one(Work, run.id).debrief_figures = "Phases: 3."
        session.flush()

        container.record_service().write_notable(run.id, self.LINES)

        session.expire_all()
        work = session.get_one(Work, run.id)
        assert (work.debrief, work.debrief_subject, work.debrief_completes) == (
            "How renaming went.",
            "Slice 4",
            True,
        )
        assert (work.debrief_figures, work.debrief_notice_id) == ("Phases: 3.", None)
        assert session.get_one(Work, other.id).debrief_notable is None

    def test_no_work_of_the_id_is_not_found(
        self, container: ServiceContainer, project: Project
    ) -> None:
        missing = uuid.uuid4()

        with pytest.raises(RecordNotFoundException) as refused:
            container.record_service().write_notable(missing, self.LINES)

        assert refused.value.message == f"Work item {missing} was not found"

    def test_a_work_that_gave_no_debrief_is_refused_and_keeps_none(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        run = _work_session(session, project, environment)
        container.record_service().place_work(project, run, "Renaming")

        with pytest.raises(InvalidOperationException) as refused:
            container.record_service().write_notable(run.id, self.LINES)

        assert refused.value.message == (
            f"Cannot write Pilot's lines on the debrief of work item {run.id}"
            " because it gave no debrief"
        )
        assert session.get_one(Work, run.id).debrief_notable is None

    def test_the_projects_row_is_held_before_the_work_is_read(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        """The placement of the Work's notice takes the same row for the
        notice's `seq`, so a write that waited on it reads the notice it
        placed."""
        run = _debriefed_run(session, container, project, environment, "Renaming")

        with sent(session) as each:
            container.record_service().write_notable(run.id, self.LINES)

        held = next(
            index
            for index, text in enumerate(each.texts)
            if "FROM projects" in text and text.rstrip().endswith("FOR UPDATE")
        )
        written = next(
            index
            for index, text in enumerate(each.texts)
            if text.startswith("UPDATE work SET debrief_notable")
        )
        assert held < written
        assert all("debrief_notable" not in text for text in each.texts[:held]), (
            "the Work's lines are read under the project's row"
        )

    def test_lines_on_a_work_no_notice_carries_move_nothing(
        self,
        session: DbSession,
        container: ServiceContainer,
        engine_events: list[EngineEvent],
        project: Project,
        environment: Environment,
    ) -> None:
        """DB 611: the tree holds the lines in their notice's row alone."""
        with scoped_session(container):
            run = _debriefed_run(session, container, project, environment, "Renaming")
        engine_events.clear()
        before = container.view_service().timeline(project).hash

        with scoped_session(container):
            container.record_service().write_notable(run.id, self.LINES)

        assert engine_events == []
        assert container.view_service().timeline(project).hash == before

    def test_lines_on_a_work_its_notice_carries_move_the_timeline(
        self,
        session: DbSession,
        container: ServiceContainer,
        engine_events: list[EngineEvent],
        project: Project,
        environment: Environment,
    ) -> None:
        """F26.12: a Retry after a failed pass writes them once the notice
        stands; its row in `timeline.json` and its box show them."""
        with scoped_session(container):
            run = _debriefed_run(session, container, project, environment, "Renaming")
            container.record_service().work_done(run.id, self.AT)
            _pass_ends(session, container, project, run, self.AT)
        engine_events.clear()
        before = container.view_service().timeline(project).hash

        with scoped_session(container):
            container.record_service().write_notable(run.id, self.LINES)

        timeline = container.view_service().timeline(project)
        assert timeline.hash != before
        assert engine_events == [
            TreeHashMoved(f"draft-{project.number}/timeline.json", timeline.hash),
            ProjectChanged(project.id),
        ]
        assert json.loads(timeline.text)["items"][-1]["notable"] == [self.LINES]


def _committed_notice(app: Flask, *, read: bool) -> tuple[uuid.UUID, uuid.UUID]:
    """A draft project whose worker's run had its debrief's notice placed at
    its pass's end, committed, Read by the person where `read`: the person's id
    and the notice's."""
    container = app.container
    with scoped_session(container) as session:
        person = User(
            kind_code=UserKind.PERSON,
            subject="subject-ada",
            handle="ada",
            name="Ada Example",
            avatar_slot=1,
        )
        session.add(person)
        session.flush()
        project = Project(created_by_user_id=person.id)
        session.add(project)
        session.add(Environment(id=ENVIRONMENT_ID, name="Example-1", exempt=False))
        session.flush()
        run = models.Session(
            project_id=project.id,
            environment_id=ENVIRONMENT_ID,
            kind_code="work",
            cwd="/work/Example",
            token_hash="1" * 64,
            state_code=SessionState.RUNNING,
        )
        session.add(run)
        session.flush()
        container.record_service().place_work(project, run, "Renaming")
        notice = placed_notice(session, container, project, run)
        if read:
            container.record_service().read(notice, person)
        return person.id, notice.id


class TestRecordServiceDebriefNoticeRead:
    """A member's Read of the debrief's notice and its Undo (DB 613): a
    person's mark, with no Document, no job and no Session consuming it;
    Finish's close, the chat's cancel and the fold as on any open item."""

    @pytest.fixture
    def notice(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
    ) -> Item:
        container.record_service().place_work(project, project_session, "Renaming")
        return placed_notice(session, container, project, project_session)

    @pytest.mark.usefixtures("placing")
    def test_a_members_read_marks_it_theirs_with_undo_and_places_no_job(
        self,
        session: DbSession,
        container: ServiceContainer,
        notice: Item,
        person: User,
    ) -> None:
        records = container.record_service()

        records.read(notice, person)

        assert (notice.done_cause_code, notice.done_by_user_id) == (
            "marked",
            person.id,
        )
        assert notice.done_at is not None
        assert (notice.consumed_at, notice.consumed_session_id) == (None, None)
        assert _jobs_after(session, notice) == []
        assert records.offers_undo(notice) is True

    def test_read_again_by_the_same_member_changes_nothing_and_anothers_is_refused(
        self,
        session: DbSession,
        container: ServiceContainer,
        notice: Item,
        person: User,
    ) -> None:
        records = container.record_service()
        records.read(notice, person)
        read = _done(notice)
        other = User(
            kind_code=UserKind.PERSON,
            subject="subject-bo",
            handle="bo",
            name="Bo Example",
            avatar_slot=2,
        )
        session.add(other)
        session.flush()

        records.read(notice, person)
        with pytest.raises(InvalidOperationException) as refused:
            records.read(notice, other)

        assert refused.value.message == (
            f"Cannot mark item {notice.id} Read because the item is done"
        )
        assert _done(notice) == read

    def test_undo_reopens_the_same_notice(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
        notice: Item,
        person: User,
    ) -> None:
        """DB 607: the notice never moves or goes, and still carries its
        work item's debrief."""
        records = container.record_service()
        records.read(notice, person)

        records.undo(notice)

        assert _done(notice) == (None, None, None)
        assert _notices(session, project) == [(notice, {project_session.id})]
        assert records.offers_undo(notice) is False
        with pytest.raises(InvalidOperationException) as refused:
            records.undo(notice)
        assert refused.value.cause == "the item is not done"

    def test_pilot_reads_none_on_its_own_word(
        self, session: DbSession, container: ServiceContainer, notice: Item
    ) -> None:
        with pytest.raises(InvalidOperationException) as refused:
            container.record_service().read(notice, _agent(session))

        assert refused.value.cause == (
            "Pilot reads a debrief's notice only on a member's word"
        )
        assert _done(notice) == (None, None, None)

    @pytest.mark.parametrize(
        ("mark", "cause"),
        [
            ("done", "a debrief_notice item is not done by Done"),
            ("reviewed", "a debrief_notice item is not marked Reviewed"),
        ],
    )
    def test_done_and_reviewed_are_refused(
        self,
        container: ServiceContainer,
        notice: Item,
        person: User,
        mark: str,
        cause: str,
    ) -> None:
        with pytest.raises(InvalidOperationException) as refused:
            getattr(container.record_service(), mark)(notice, person)

        assert refused.value.cause == cause
        assert _done(notice) == (None, None, None)

    def test_an_archived_projects_takes_no_read(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        notice: Item,
        person: User,
    ) -> None:
        """D012: an archived project takes Bring back alone."""
        project.archived = True
        session.flush()

        with pytest.raises(InvalidOperationException) as refused:
            container.record_service().read(notice, person)

        assert refused.value.cause == "its project is archived"
        assert _done(notice) == (None, None, None)

    def test_an_archived_projects_read_one_offers_no_undo(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        notice: Item,
        person: User,
    ) -> None:
        records = container.record_service()
        records.read(notice, person)
        project.archived = True
        session.flush()

        with pytest.raises(InvalidOperationException) as refused:
            records.undo(notice)

        assert refused.value.cause == "its project is archived"
        assert records.offers_undo(notice) is False
        assert notice.done_cause_code == "marked"

    def test_finishs_close_closes_it_finished_with_no_undo(
        self,
        container: ServiceContainer,
        project: Project,
        notice: Item,
        person: User,
    ) -> None:
        records = container.record_service()

        records.close_unanswered(project, person, FINISH)

        assert _done(notice) == (FINISH, "finished", person.id)
        assert records.offers_undo(notice) is False
        with pytest.raises(InvalidOperationException) as refused:
            records.undo(notice)
        assert refused.value.cause == "an item done as finished offers no undo"

    def test_the_chats_cancel_is_refused(
        self, container: ServiceContainer, notice: Item, person: User
    ) -> None:
        with pytest.raises(InvalidOperationException) as refused:
            container.record_service().call_off(notice, person)

        assert refused.value.cause == "a debrief_notice item is no ask"
        assert _done(notice) == (None, None, None)

    def test_it_folds_and_unfolds_its_read_clearing_the_fold(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        notice: Item,
        person: User,
    ) -> None:
        """DB 316 to 318: folded as any open item, and unfolded by its
        close."""
        records = container.record_service()

        records.fold(project, notice, True)
        session.refresh(notice)
        assert notice.folded is True
        records.read(notice, person)
        assert notice.folded is False
        records.undo(notice)
        records.fold(project, notice, True)
        session.refresh(notice)
        assert notice.folded is True
        records.fold(project, notice, False)
        session.refresh(notice)

        assert notice.folded is False
        assert _done(notice) == (None, None, None)

    @pytest.mark.parametrize("write", ["read", "undo"])
    def test_its_read_and_its_undo_move_the_timeline_alone(
        self,
        container: ServiceContainer,
        engine_events: list[EngineEvent],
        project: Project,
        notice: Item,
        person: User,
        write: str,
    ) -> None:
        records = container.record_service()
        if write == "undo":
            records.read(notice, person)
        with scoped_session(container):
            pass
        engine_events.clear()

        with scoped_session(container):
            if write == "undo":
                records.undo(notice)
            else:
                records.read(notice, person)

        assert engine_events == [
            TreeHashMoved(
                f"draft-{project.number}/timeline.json",
                container.view_service().timeline(project).hash,
            ),
            ProjectChanged(project.id),
        ]

    @pytest.mark.parametrize(
        ("write", "held"),
        [
            ("read", "projects"),
            ("read", "items"),
            ("undo", "projects"),
            ("undo", "items"),
        ],
    )
    def test_a_read_and_an_undo_wait_for_the_projects_row_and_its_own(
        self, committed_app: Flask, write: str, held: str
    ) -> None:
        """The project's row is what Finish, Reopen and Archive hold while
        they change its state (D012); the notice's own row stands where a
        document's does in a prose item's close."""
        person_id, notice_id = _committed_notice(committed_app, read=write == "undo")
        container = committed_app.container
        with scoped_session(container) as session:
            before = _done(session.get_one(Item, notice_id))
            row_id = (
                session.get_one(Item, notice_id).project_id
                if held == "projects"
                else notice_id
            )
        with committed_app.app_context():
            engine = db.engine

        with engine.connect() as holder:
            holder.execute(
                sql(f"SELECT id FROM {held} WHERE id = :id FOR NO KEY UPDATE"),
                {"id": row_id},
            )
            with (
                pytest.raises(OperationalError) as raised,
                scoped_session(container) as session,
            ):
                session.execute(sql("SET LOCAL lock_timeout = '200ms'"))
                records = container.record_service()
                notice = session.get_one(Item, notice_id)
                if write == "undo":
                    records.undo(notice)
                else:
                    records.read(notice, session.get_one(User, person_id))
            holder.rollback()

        assert isinstance(raised.value.orig, LockNotAvailable)
        with scoped_session(container) as session:
            assert _done(session.get_one(Item, notice_id)) == before


def _brain(db: DbSession, project: Project) -> models.Session:
    """A chat of the project's: a session of Pilot's own, handed
    `pilot-store`, which adds items."""
    chat = models.Session(
        project_id=project.id,
        kind_code="chat",
        cwd=STORE_REPO,
        token_hash=uuid.uuid4().hex,
        state_code=SessionState.RUNNING,
    )
    db.add(chat)
    db.flush()
    return chat


def _jobs_after(db: DbSession, item: Item) -> list[models.Session]:
    """The jobs placed after the item's closes, in the order placed."""
    return list(
        db.scalars(
            select(models.Session)
            .join(Work, Work.id == models.Session.id)
            .join(Item, Item.id == Work.id)
            .where(
                Work.trigger_code == WorkTrigger.ITEM_DONE,
                Work.trigger_item_id == item.id,
            )
            .order_by(Item.seq)
            .execution_options(populate_existing=True)
        )
    )


@pytest.fixture
def opened(session: DbSession, project: Project, store: Environment) -> Project:
    """`project` open, with its slug, the store the record names."""
    project.state_code = ProjectState.OPEN
    project.slug = "camp"
    session.flush()
    return project


@pytest.fixture
def placing(container: ServiceContainer, supervise: Supervise) -> None:
    """The container's start on a controller, its loops never run, through
    which a close places the job after it."""
    container.session_start_service.override(
        providers.Object(configured_starts(container, supervise))
    )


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


def _committed_pilots(
    app: Flask, supervise: Supervise, items: int, *, paused: bool = False
) -> tuple[uuid.UUID, uuid.UUID, list[uuid.UUID]]:
    """An open project, `paused` or not, with `items` decisions its chat
    added, committed, the app's start on a controller: the person's id, the
    project's and the decisions'."""
    container = app.container
    container.session_start_service.override(
        providers.Object(configured_starts(container, supervise))
    )
    with scoped_session(container) as session:
        store_environment(session)
        person = User(
            kind_code=UserKind.PERSON,
            subject="subject-ada",
            handle="ada",
            name="Ada Example",
            avatar_slot=1,
        )
        session.add(person)
        session.flush()
        project = Project(
            created_by_user_id=person.id,
            state_code=ProjectState.OPEN,
            slug="camp",
            paused=paused,
        )
        session.add(project)
        session.flush()
        brain = _brain(session, project)
        documents = container.document_service()
        decisions = [
            documents.bear_item(project, "decision", f"Tent {n}?", brain, DECISION).id
            for n in range(items)
        ]
        return person.id, project.id, decisions


def _committed_jobs(container: ServiceContainer) -> list[models.Session]:
    """The jobs after a close, in the order placed."""
    with scoped_session(container) as session:
        return list(
            session.scalars(
                select(models.Session)
                .join(Work, Work.id == models.Session.id)
                .join(Item, Item.id == Work.id)
                .where(Work.trigger_code == WorkTrigger.ITEM_DONE)
                .order_by(Item.seq)
            )
        )


class TestRecordServiceItemDoneLocks:
    """A close of an item takes its project's row exclusively from the
    start, so two closes never both upgrade a shared hold; the Undo locks
    the job before it reads the item, so it and the brief never both take
    effect (the ruling on plan review r1 A1; V24, V29)."""

    def test_two_closes_in_one_project_at_once_both_commit_each_with_its_job(
        self, committed_app: Flask, supervise: Supervise
    ) -> None:
        person_id, project_id, items = _committed_pilots(committed_app, supervise, 2)
        container = committed_app.container
        with committed_app.app_context():
            engine = db.engine

        # An Undo's hold, which both closes would share were theirs shared.
        with engine.connect() as holder:
            holder.execute(
                sql("SELECT id FROM projects WHERE id = :id FOR SHARE"),
                {"id": project_id},
            )
            closes = [
                in_thread(
                    lambda item_id=item_id: _answered(container, person_id, item_id)
                )
                for item_id in items
            ]
            wait_until(lambda: lock_waits(container) == 2, "both closes waiting")
            holder.rollback()

        assert [close.result() for close in closes] == [True, True]
        jobs = _committed_jobs(container)
        with scoped_session(container) as session:
            assert sorted(
                session.get_one(Work, job.id).trigger_item_id for job in jobs
            ) == sorted(items)
        assert sorted(job.state_code for job in jobs) == sorted(
            [SessionState.STARTING, SessionState.HELD]
        )

    def test_an_items_close_waits_for_an_undos_hold(
        self, committed_app: Flask, supervise: Supervise
    ) -> None:
        person_id, project_id, (item_id,) = _committed_pilots(
            committed_app, supervise, 1
        )
        container = committed_app.container
        with committed_app.app_context():
            engine = db.engine

        with engine.connect() as holder:
            holder.execute(
                sql("SELECT id FROM projects WHERE id = :id FOR SHARE"),
                {"id": project_id},
            )
            with (
                pytest.raises(OperationalError) as raised,
                scoped_session(container) as session,
            ):
                session.execute(sql("SET LOCAL lock_timeout = '200ms'"))
                container.record_service().answer(
                    session.get_one(Document, item_id),
                    "D1",
                    session.get_one(User, person_id),
                    "Tunnel",
                )
            holder.rollback()

        assert isinstance(raised.value.orig, LockNotAvailable)
        assert _committed_jobs(container) == []

    def test_an_undo_waiting_for_the_job_finds_it_briefed_and_is_refused(
        self, committed_app: Flask, supervise: Supervise
    ) -> None:
        """The job's lock taken first, the Undo reads the item as the brief
        left it: consumed."""
        person_id, _, (item_id,) = _committed_pilots(
            committed_app, supervise, 1, paused=True
        )
        container = committed_app.container
        assert _answered(container, person_id, item_id)
        (job,) = _committed_jobs(container)
        with committed_app.app_context():
            engine = db.engine

        # The release's transaction, as it briefs the job: its Session locked,
        # moved to `starting` with its first Turn, the item consumed.
        with engine.connect() as release:
            release.execute(
                sql("SELECT id FROM sessions WHERE id = :id FOR UPDATE"),
                {"id": job.id},
            )
            undo = in_thread(lambda: _undone(container, item_id))
            wait_until(lambda: lock_waits(container) == 1, "the Undo waiting")
            release.execute(
                sql(
                    "UPDATE sessions SET state_code = 'starting', turns = 1"
                    " WHERE id = :id"
                ),
                {"id": job.id},
            )
            release.execute(
                sql(
                    "UPDATE items SET consumed_at = now(), consumed_session_id = :job"
                    " WHERE id = :id"
                ),
                {"id": item_id, "job": job.id},
            )
            release.commit()

        assert undo.result() is False
        with scoped_session(container) as session:
            item = session.get_one(Item, item_id)
            assert (item.done_cause_code, item.consumed_session_id) == (
                "answered",
                job.id,
            )

    def test_an_undo_that_takes_the_job_first_withdraws_it_before_any_brief(
        self, committed_app: Flask, supervise: Supervise
    ) -> None:
        person_id, _, (item_id,) = _committed_pilots(
            committed_app, supervise, 1, paused=True
        )
        container = committed_app.container
        assert _answered(container, person_id, item_id)

        assert _undone(container, item_id)

        (job,) = _committed_jobs(container)
        with scoped_session(container) as session:
            assert session.get_one(Item, item_id).consumed_at is None
            assert session.get_one(Item, job.id).done_cause_code == "withdrawn"
        assert (job.state_code, job.turns) == (SessionState.STOPPED, 0)


PUSH = """---
title: Push the release
---

```decision id=C1
type: confirmation
because: auto-pilot-off
proposal: Push the release.
```
"""


def _pushed_because(because: str) -> str:
    """`PUSH`, asked on `because`."""
    return PUSH.replace("because: auto-pilot-off", f"because: {because}")


CAMP_CHECKS = """---
title: Camp checks
---

```decision id=C1
type: confirmation
because: rider
proposal: Push with the map fix riding along.
```

```decision id=D1
proposal: Cook on the fire.
```

```decision id=C2
type: confirmation
because: standing-grant
proposal: Keep the deploy key past the project.
```

```decision id=C3
type: confirmation
because: auto-pilot-off
proposal: Tag the release.
answer: No
by: agent
at: 2026-10-12T09:30:00Z
note: The tag waits for the map.
```
"""


def _answer(
    block: Block,
) -> tuple[str | None, uuid.UUID | None, AnswerChannel | None]:
    return block.answer, block.answered_by_user_id, block.via_code


class TestAutopilotMayTake:
    """The open confirmations the switch answers, read from `because` (F4.2,
    F4.4; DB decision 58)."""

    def test_the_open_confirmations_whose_reason_the_switch_answers_in_order(
        self,
        session: DbSession,
        container: ServiceContainer,
        opened: Project,
        project_session: models.Session,
    ) -> None:
        checks = _bear(
            session,
            container,
            opened,
            project_session,
            "document",
            "Camp checks",
            CAMP_CHECKS,
        )[1]
        bear = {
            because: _bear(
                session,
                container,
                opened,
                project_session,
                "decision",
                "Push the release",
                _pushed_because(because),
            )[1]
            for because in ("auto-pilot-off", "irreversible", "rider")
        }
        closed = _bear(
            session,
            container,
            opened,
            project_session,
            "decision",
            "Push the release",
            PUSH,
        )[0]
        closed.done_at = datetime.now(UTC)
        closed.done_cause_code = "finished"
        session.flush()

        assert session.execute(autopilot_may_take(opened)).all() == [
            (checks.id, "C1"),
            (bear["auto-pilot-off"].id, "C1"),
            (bear["rider"].id, "C1"),
        ]

    def test_another_projects_are_not_the_projects(
        self,
        session: DbSession,
        container: ServiceContainer,
        opened: Project,
        project_session: models.Session,
        person: User,
    ) -> None:
        _bear(
            session,
            container,
            opened,
            project_session,
            "decision",
            "Push the release",
            PUSH,
        )
        other = Project(created_by_user_id=person.id)
        session.add(other)
        session.flush()

        assert session.execute(autopilot_may_take(other)).all() == []


class TestRecordServiceAutopilotYes:
    """The switch's Yes answers each open confirmation it would have taken as
    the person's Yes, through `autopilot`, each answer doing what a person's
    does (F4.2; DB decisions 7, 58; V02)."""

    def test_it_answers_each_as_the_persons_yes_through_autopilot(
        self,
        session: DbSession,
        container: ServiceContainer,
        opened: Project,
        project_session: models.Session,
        person: User,
    ) -> None:
        checks_item, checks = _bear(
            session,
            container,
            opened,
            project_session,
            "document",
            "Camp checks",
            CAMP_CHECKS,
        )
        push_item, push = _bear(
            session,
            container,
            opened,
            project_session,
            "decision",
            "Push the release",
            PUSH,
        )
        before = datetime.now(UTC).replace(microsecond=0)

        container.record_service().autopilot_yes(opened, person)

        yes = ("Yes", person.id, AnswerChannel.AUTOPILOT)
        assert _answer(_block(session, push, "C1")) == yes
        assert _answer(_block(session, checks, "C1")) == yes
        answered_at = _block(session, push, "C1").answered_at
        assert answered_at is not None
        assert before <= answered_at <= datetime.now(UTC)
        assert push.published_text == PUSH.replace(
            "proposal: Push the release.\n",
            "proposal: Push the release.\nanswer: Yes\nby: ada\n"
            f"at: {_z(answered_at)}\nvia: autopilot\n",
        )
        assert _done(push_item) == (answered_at, "answered", person.id)
        assert _done(checks_item) == (None, None, None)

    def test_a_kept_reason_another_ask_and_an_answered_one_are_left_as_they_are(
        self,
        session: DbSession,
        container: ServiceContainer,
        opened: Project,
        project_session: models.Session,
        person: User,
    ) -> None:
        _, checks = _bear(
            session,
            container,
            opened,
            project_session,
            "document",
            "Camp checks",
            CAMP_CHECKS,
        )
        kept = {
            because: _bear(
                session,
                container,
                opened,
                project_session,
                "decision",
                "Push the release",
                _pushed_because(because),
            )
            for because in (
                "irreversible",
                "product-hold",
                "self-approval",
                "standing-grant",
            )
        }

        container.record_service().autopilot_yes(opened, person)

        for item, document in kept.values():
            assert _answer(_block(session, document, "C1")) == (None, None, None)
            assert item.done_at is None
        assert _answer(_block(session, checks, "D1")) == (None, None, None)
        assert _answer(_block(session, checks, "C2")) == (None, None, None)
        assert _answer(_block(session, checks, "C3"))[0] == "No"
        assert _block(session, checks, "C3").answered_by_user_id == _agent(session).id

    def test_with_none_open_it_writes_nothing(
        self,
        session: DbSession,
        container: ServiceContainer,
        opened: Project,
        project_session: models.Session,
        person: User,
    ) -> None:
        _, document = _bear(
            session,
            container,
            opened,
            project_session,
            "decision",
            "Push the release",
            _pushed_because("irreversible"),
        )

        container.record_service().autopilot_yes(opened, person)

        assert _versions(session, document) == [
            (1, VersionCause.BORN, _pushed_because("irreversible"))
        ]

    @pytest.mark.usefixtures("placing")
    def test_an_item_of_pilots_own_places_the_job_after_each_yes(
        self,
        session: DbSession,
        container: ServiceContainer,
        opened: Project,
        person: User,
    ) -> None:
        brain = _brain(session, opened)
        pushed = [
            _bear(
                session,
                container,
                opened,
                brain,
                "decision",
                "Push the release",
                _pushed_because(because),
            )[0]
            for because in ("auto-pilot-off", "rider")
        ]

        container.record_service().autopilot_yes(opened, person)

        jobs = [_jobs_after(session, item) for item in pushed]
        assert [len(each) for each in jobs] == [1, 1]
        assert [session.get_one(Item, job.id).seq for (job,) in jobs] == [
            pushed[-1].seq + 1,
            pushed[-1].seq + 2,
        ]

    def test_a_registered_documents_yes_owes_its_write_back_and_continues_its_run(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
        person: User,
    ) -> None:
        run = _ended_run(container, project, project_session)
        item, document = _registered(session, container, project, run, PUSH)

        container.record_service().autopilot_yes(project, person)

        assert _done(item)[1:] == ("answered", person.id)
        assert owes_write_back(item, document)
        (work,) = _continuations(session, project)
        assert item.consumed_session_id == work.id
        assert _first_message(session, work) == CONTINUED.format(paths=REGISTERED_PATH)


@pytest.mark.usefixtures("placing")
class TestRecordServiceCallOff:
    """The chat's cancel of an ask Pilot added, on a person's word (DB 297,
    299): the item done `cancelled`, by them, its blocks as they stood, with
    no undo and no job after it; refused on every other item."""

    @pytest.mark.parametrize(
        ("kind", "text"),
        [
            pytest.param("decision", DECISION, id="decision"),
            pytest.param("confirmation", PUSH, id="confirmation"),
            pytest.param("question", QUESTION_DRAFT, id="question"),
            pytest.param("action", ACTION, id="action"),
            pytest.param("document", TWO_ASKS, id="document"),
        ],
    )
    def test_an_ask_pilot_added_is_done_cancelled_by_the_person_its_blocks_as_they_stood(
        self,
        session: DbSession,
        container: ServiceContainer,
        opened: Project,
        person: User,
        engine_events: list[EngineEvent],
        kind: str,
        text: str,
    ) -> None:
        item, document = _bear(
            session, container, opened, _brain(session, opened), kind, "Camp", text
        )
        versions = _versions(session, document)
        records = container.record_service()
        clear_after_commit_callbacks()

        with scoped_session(container):
            records.call_off(item, person)

        assert (item.done_cause_code, item.done_by_user_id) == ("cancelled", person.id)
        assert item.done_at is not None
        assert document.published_text == text
        assert _versions(session, document) == versions
        assert [
            (block.answer, block.done_at)
            for block in session.scalars(
                select(Block).where(Block.document_id == document.id)
            )
        ] == [(None, None)] * len(pilot_dsl.parse(text).blocks)
        assert _jobs_after(session, item) == []
        assert _owed_events(engine_events) == []
        assert ProjectChanged(opened.id) in engine_events
        assert not records.offers_undo(item)
        with pytest.raises(InvalidOperationException) as refused:
            records.undo(item)
        assert refused.value.cause == "an item done as cancelled offers no undo"

    def test_an_answer_given_before_it_stands(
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
            "Camp",
            TWO_ASKS,
        )
        records = container.record_service()
        records.answer(document, "D1", person, "Dome")
        text = document.published_text

        records.call_off(item, person)

        assert item.done_cause_code == "cancelled"
        assert document.published_text == text
        assert _block(session, document, "D1").answer == "Dome"

    def test_it_clears_the_items_fold(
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
            "Camp",
            DECISION,
        )
        records = container.record_service()
        records.fold(opened, item, True)

        records.call_off(item, person)

        session.refresh(item)
        assert (item.done_cause_code, item.folded) == ("cancelled", False)

    def test_a_registered_document_is_refused_naming_its_pages_cancel(
        self,
        session: DbSession,
        container: ServiceContainer,
        opened: Project,
        project_session: models.Session,
        person: User,
    ) -> None:
        run = _ended_run(container, opened, project_session)
        asked, document = _registered(session, container, opened, run, TWO_ASKS)

        with pytest.raises(InvalidOperationException) as refused:
            container.record_service().call_off(asked, person)

        assert refused.value.operation == (f"cancel {tree_path(opened, document.path)}")
        assert refused.value.cause == (
            "a document a work item's run registered is called off by the Cancel"
            " on its page, which ends that run"
        )
        assert _done(asked) == (None, None, None)
        assert _done(session.get_one(Item, run.id))[1] == "turn_ended"

    @pytest.mark.parametrize(
        ("kind", "text", "cause"),
        [
            pytest.param(
                "notice",
                NOTICE,
                "a notice asks nothing, and takes its Read",
                id="notice",
            ),
            pytest.param("review", REVIEW, "it is no ask Pilot added", id="review"),
        ],
    )
    def test_a_notice_and_a_review_of_pilots_own_are_refused(
        self,
        session: DbSession,
        container: ServiceContainer,
        opened: Project,
        person: User,
        kind: str,
        text: str,
        cause: str,
    ) -> None:
        item, _ = _bear(
            session, container, opened, _brain(session, opened), kind, "Camp", text
        )

        with pytest.raises(InvalidOperationException) as refused:
            container.record_service().call_off(item, person)

        assert refused.value.cause == cause
        assert _done(item) == (None, None, None)

    def test_an_ask_no_session_of_pilots_own_added_is_refused(
        self,
        session: DbSession,
        container: ServiceContainer,
        opened: Project,
        project_session: models.Session,
        person: User,
    ) -> None:
        item, _ = _bear(
            session, container, opened, project_session, "decision", "Camp", DECISION
        )

        with pytest.raises(InvalidOperationException) as refused:
            container.record_service().call_off(item, person)

        assert refused.value.cause == "it is no ask Pilot added"
        assert _done(item) == (None, None, None)

    def test_pilot_calls_none_off_on_its_own_word(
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
            "Camp",
            DECISION,
        )

        with pytest.raises(InvalidOperationException) as refused:
            container.record_service().call_off(item, _agent(session))

        assert refused.value.cause == "Pilot calls off no ask on its own word"
        assert _done(item) == (None, None, None)

    def test_a_done_ask_and_an_archived_projects_are_refused(
        self,
        session: DbSession,
        container: ServiceContainer,
        opened: Project,
        person: User,
    ) -> None:
        brain = _brain(session, opened)
        answered, document = _bear(
            session, container, opened, brain, "decision", "Camp", DECISION
        )
        standing, _ = _bear(session, container, opened, brain, "action", "Key", ACTION)
        records = container.record_service()
        records.answer(
            document,
            "D1",
            person,
            "Tunnel",
            via=AnswerChannel.CHAT,
            session_id=brain.id,
        )

        with pytest.raises(InvalidOperationException) as done:
            records.call_off(answered, person)
        opened.archived = True
        session.flush()
        with pytest.raises(InvalidOperationException) as archived:
            records.call_off(standing, person)

        assert done.value.cause == "the item is done"
        assert answered.done_cause_code == "answered"
        assert archived.value.cause == "its project is archived"
        assert _done(standing) == (None, None, None)

    def test_a_work_item_is_no_ask(
        self,
        session: DbSession,
        container: ServiceContainer,
        opened: Project,
        project_session: models.Session,
        person: User,
    ) -> None:
        run = _ended_run(container, opened, project_session)
        work = session.get_one(Item, run.id)

        with pytest.raises(InvalidOperationException) as refused:
            container.record_service().call_off(work, person)

        assert refused.value.operation == f"cancel item {work.id}"
        assert refused.value.cause == "a work item is no ask"


def _work_item(
    session: DbSession,
    container: ServiceContainer,
    project: Project,
    title: str = "Rotating the CI token",
) -> Work:
    """A worker's run placed as a work item of `project`."""
    run = models.Session(
        project_id=project.id,
        kind_code="work",
        cwd="/work/Example",
        token_hash=f"hash-{uuid.uuid4()}",
        state_code=SessionState.RUNNING,
    )
    session.add(run)
    session.flush()
    return container.record_service().place_work(
        project, run, title, repo="example/Example"
    )


class TestRecordServiceClaims:
    """The claimed actions a work item is named for at its `add_item`: open
    actions of registered documents of its project or of its items of
    Pilot's own (DB 261, widened by D224), one Claim Assignment each, never
    changed (DB 260; decision 64)."""

    def test_open_actions_a_claim_among_them_are_given_to_the_work_item(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
    ) -> None:
        claimed, _ = _registered(session, container, project, project_session, CLAIMED)
        unclaimed, _ = _registered(
            session, container, project, project_session, ACTION, SURVEY_PATH
        )
        records = container.record_service()
        blocks = records.claimable(
            project, [f"{unclaimed.id}/A1", f"{claimed.id}/A1"], "add a work item"
        )
        work = _work_item(session, container, project)

        records.give(project, work, blocks)

        assert [(block.document_id, block.local_id) for block in blocks] == [
            (unclaimed.id, "A1"),
            (claimed.id, "A1"),
        ]
        assert sorted(
            session.scalars(
                select(models.ClaimAssignment.block_id).where(
                    models.ClaimAssignment.work_id == work.id
                )
            )
        ) == sorted(block.id for block in blocks)

    def test_with_none_named_nothing_is_given(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
    ) -> None:
        records = container.record_service()
        work = _work_item(session, container, project)

        records.give(project, work, records.claimable(project, [], "add a work item"))

        assert session.scalars(select(models.ClaimAssignment)).all() == []

    @pytest.mark.parametrize(
        ("name", "cause"),
        [
            pytest.param(
                "decision",
                "block D1 of {path} is a decision, not an action",
                id="no-action",
            ),
            pytest.param(
                "done",
                "action A1 of {path} is answered",
                id="action-done",
            ),
            pytest.param(
                "deferred",
                "action A1 of {path} is answered",
                id="action-deferred",
            ),
            pytest.param("twice", "it names action A1 of {path} twice", id="twice"),
        ],
    )
    def test_a_block_that_is_no_open_action_is_refused(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
        name: str,
        cause: str,
    ) -> None:
        texts = {
            "decision": CLAIMED,
            "done": SETTLED_ONE_BLOCK["claimed-and-done"],
            "deferred": (
                "```action id=A1\nanswer: deferred\nby: agent\n"
                "at: 2026-10-12T09:30:00Z\nto: plan\n```\n"
            ),
            "twice": ACTION,
        }
        item, document = _registered(
            session, container, project, project_session, texts[name]
        )
        local_id = "D1" if name == "decision" else "A1"
        named = [f"{item.id}/{local_id}"]
        if name == "twice":
            named.append(f"{str(item.id).upper()}/A1")

        with pytest.raises(InvalidOperationException) as refused:
            container.record_service().claimable(project, named, "add a work item")

        assert refused.value.message == (
            "Cannot add a work item because "
            + cause.format(path=tree_path(project, document.path))
        )

    def test_an_item_neither_registered_nor_pilots_own_done_or_unread_is_refused(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
        person: User,
    ) -> None:
        """A worker's item it did not register is neither."""
        unregistered, _ = _bear(
            session,
            container,
            project,
            project_session,
            "action",
            "Rotate the CI token",
            ACTION,
        )
        done, done_document = _registered(
            session, container, project, project_session, ACTION
        )
        container.record_service().done_action(done_document, "A1", person)
        unread = (
            container.document_service()
            .register(project, project_session, SURVEY_PATH)
            .item
        )
        records = container.record_service()

        refusals = []
        for item in (unregistered, done, unread):
            with pytest.raises(InvalidOperationException) as refused:
                records.claimable(project, [f"{item.id}/A1"], "add a work item")
            refusals.append(refused.value.cause)

        assert refusals == [
            f"item {unregistered.id} is neither a registered document nor an item"
            " of Pilot's own: Pilot claims an action of a worker's document or of"
            " its own item",
            f"{tree_path(project, done_document.path)} is done",
            "its file has not been read yet: it is read at the end of the turn"
            " that registered it",
        ]

    def test_open_actions_of_an_item_of_pilots_own_are_given_to_the_work_item(
        self,
        session: DbSession,
        container: ServiceContainer,
        opened: Project,
    ) -> None:
        brain = _brain(session, opened)
        claimed, claimed_document = _bear(
            session, container, opened, brain, "action", "Rotate", CLAIMED_ACTION
        )
        unclaimed, unclaimed_document = _bear(
            session, container, opened, brain, "action", "Key", ACTION
        )
        records = container.record_service()
        blocks = records.claimable(
            opened, [f"{claimed.id}/A1", f"{unclaimed.id}/A1"], "add a work item"
        )
        work = _work_item(session, container, opened)

        records.give(opened, work, blocks)

        assert [block.id for block in blocks] == [
            _block(session, claimed_document, "A1").id,
            _block(session, unclaimed_document, "A1").id,
        ]
        assert sorted(
            session.scalars(
                select(models.ClaimAssignment.block_id).where(
                    models.ClaimAssignment.work_id == work.id
                )
            )
        ) == sorted(block.id for block in blocks)

    @pytest.mark.usefixtures("placing")
    def test_an_item_of_pilots_own_that_is_done_or_no_open_action_is_refused(
        self,
        session: DbSession,
        container: ServiceContainer,
        opened: Project,
        person: User,
    ) -> None:
        brain = _brain(session, opened)
        done, done_document = _bear(
            session, container, opened, brain, "action", "Key", ACTION
        )
        container.record_service().done_action(done_document, "A1", person)
        decision, decision_document = _bear(
            session, container, opened, brain, "decision", "Tent", DECISION
        )
        records = container.record_service()

        refusals = []
        for item, local_id in ((done, "A1"), (decision, "D1")):
            with pytest.raises(InvalidOperationException) as refused:
                records.claimable(opened, [f"{item.id}/{local_id}"], "add a work item")
            refusals.append(refused.value.cause)

        assert refusals == [
            f"{tree_path(opened, done_document.path)} is done",
            f"block D1 of {tree_path(opened, decision_document.path)} is a"
            " decision, not an action",
        ]

    def test_an_item_of_another_project_or_a_block_it_lacks_is_not_found(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
        person: User,
    ) -> None:
        other = Project(created_by_user_id=person.id)
        session.add(other)
        session.flush()
        mine, _ = _registered(session, container, project, project_session, ACTION)
        records = container.record_service()

        with pytest.raises(RecordNotFoundException) as not_theirs:
            records.claimable(other, [f"{mine.id}/A1"], "add a work item")
        with pytest.raises(RecordNotFoundException) as no_block:
            records.claimable(project, [f"{mine.id}/A9"], "add a work item")

        assert not_theirs.value.message == f"Item {mine.id} was not found"
        assert no_block.value.message == f"Block {mine.id}/A9 was not found"


class TestRecordServiceResearches:
    """The blocks a work item is named for at its `add_item` as checking a
    fact their answers rest on: blocks with neither an answer nor a `done` of
    open registered documents of its project (DB 293), one Research
    Assignment each, never changed (DB 292; decision 71)."""

    def test_unanswered_blocks_of_any_kind_are_researched_by_the_work_item(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
    ) -> None:
        asks, _ = _registered(session, container, project, project_session, TWO_ASKS)
        action, _ = _registered(
            session, container, project, project_session, ACTION, SURVEY_PATH
        )
        records = container.record_service()
        blocks = records.researchable(
            project,
            [f"{asks.id}/Q1", f"{action.id}/A1", f"{asks.id}/D1"],
            "add a work item",
        )
        work = _work_item(session, container, project, "Checking the hosts")

        records.research(project, work, blocks)

        assert [(block.document_id, block.local_id) for block in blocks] == [
            (asks.id, "Q1"),
            (action.id, "A1"),
            (asks.id, "D1"),
        ]
        assert sorted(
            session.scalars(
                select(models.ResearchAssignment.block_id).where(
                    models.ResearchAssignment.work_id == work.id
                )
            )
        ) == sorted(block.id for block in blocks)
        assert session.scalars(select(models.ClaimAssignment)).all() == []

    def test_with_none_named_nothing_is_researched(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
    ) -> None:
        records = container.record_service()
        work = _work_item(session, container, project)

        records.research(
            project, work, records.researchable(project, [], "add a work item")
        )

        assert session.scalars(select(models.ResearchAssignment)).all() == []

    @pytest.mark.parametrize(
        ("name", "local_id", "cause"),
        [
            pytest.param(
                "answered", "D1", "block D1 of {path} is answered", id="answered"
            ),
            pytest.param(
                "claimed", "A1", "block A1 of {path} is answered", id="claimed"
            ),
            pytest.param(
                "deferred", "Q1", "block Q1 of {path} is answered", id="deferred"
            ),
            pytest.param("done", "A1", "block A1 of {path} is done", id="done"),
            pytest.param(
                "twice", "Q1", "it names block Q1 of {path} twice", id="twice"
            ),
        ],
    )
    def test_a_block_that_is_answered_or_done_is_refused(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
        name: str,
        local_id: str,
        cause: str,
    ) -> None:
        texts = {
            "answered": SETTLED_ONE_BLOCK["answered"],
            "claimed": CLAIMED_ACTION,
            "deferred": SETTLED_ONE_BLOCK["deferred"],
            "done": SETTLED_ONE_BLOCK["claimed-and-done"],
            "twice": TWO_ASKS,
        }
        item, document = _registered(
            session, container, project, project_session, texts[name]
        )
        named = [f"{item.id}/{local_id}"]
        if name == "twice":
            named.append(f"{str(item.id).upper()}/{local_id}")

        with pytest.raises(InvalidOperationException) as refused:
            container.record_service().researchable(project, named, "add a work item")

        assert refused.value.message == (
            "Cannot add a work item because "
            + cause.format(path=tree_path(project, document.path))
        )

    def test_an_item_no_registered_document_done_or_unread_is_refused(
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
            DECISION,
        )
        done, done_document = _registered(
            session, container, project, project_session, RECOMMENDED
        )
        container.record_service().done(done, person)
        unread = (
            container.document_service()
            .register(project, project_session, SURVEY_PATH)
            .item
        )
        records = container.record_service()

        refusals = []
        for item in (pilots, done, unread):
            with pytest.raises(InvalidOperationException) as refused:
                records.researchable(project, [f"{item.id}/D1"], "add a work item")
            refusals.append(refused.value.cause)

        assert refusals == [
            f"item {pilots.id} is no registered document: Pilot researches a block"
            " of a worker's document",
            f"{tree_path(project, done_document.path)} is done",
            "its file has not been read yet: it is read at the end of the turn"
            " that registered it",
        ]

    def test_an_item_of_pilots_own_is_refused(
        self,
        session: DbSession,
        container: ServiceContainer,
        opened: Project,
    ) -> None:
        """Researches stay on registered documents (D224)."""
        item, _ = _bear(
            session,
            container,
            opened,
            _brain(session, opened),
            "decision",
            "Tent",
            DECISION,
        )

        with pytest.raises(InvalidOperationException) as refused:
            container.record_service().researchable(
                opened, [f"{item.id}/D1"], "add a work item"
            )

        assert refused.value.cause == (
            f"item {item.id} is no registered document: Pilot researches a block"
            " of a worker's document"
        )

    def test_an_item_of_another_project_or_a_block_it_lacks_is_not_found(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
        person: User,
    ) -> None:
        other = Project(created_by_user_id=person.id)
        session.add(other)
        session.flush()
        mine, _ = _registered(session, container, project, project_session, TWO_ASKS)
        records = container.record_service()

        with pytest.raises(RecordNotFoundException) as not_theirs:
            records.researchable(other, [f"{mine.id}/D1"], "add a work item")
        with pytest.raises(RecordNotFoundException) as no_block:
            records.researchable(project, [f"{mine.id}/Q9"], "add a work item")

        assert not_theirs.value.message == f"Item {mine.id} was not found"
        assert no_block.value.message == f"Block {mine.id}/Q9 was not found"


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


def _waiting(session: DbSession, project: Project, person: User) -> list[uuid.UUID]:
    """The project's items that wait on `person`."""
    return list(
        session.scalars(
            select(Item.id)
            .where(Item.project_id == project.id, waiting_on(person, Reading(session)))
            .order_by(Item.seq)
        )
    )
