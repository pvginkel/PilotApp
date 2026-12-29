"""The dev seed's first layer, the record a spec makes through `/api/projects/testing/`
(TEST-6, D027): an agent's saves and attachments, Pilot's Done and the end of its turn."""

import base64
import hashlib
import json
import uuid
from typing import Any

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app.database import scoped_session
from app.engine.bus import EngineEvent, ProjectChanged, TreeHashMoved
from app.engine.tree import TreeFile
from app.exceptions import (
    InvalidOperationException,
    RecordNotFoundException,
    ValidationException,
)
from app.models import (
    Attachment,
    Document,
    DocumentVersion,
    Environment,
    Item,
    ItemAttachment,
    Project,
    Turn,
    User,
)
from app.models.reference import AttachmentSource, DocumentRole, TurnCause, VersionCause
from app.schemas.testing_record import InventedFileSchema
from app.services.container import ServiceContainer
from tests.services.seed_data.support import _items, _session_of, _spec, _user


class TestSave:
    @pytest.fixture
    def notice(self, container: ServiceContainer, camp: Project) -> Item:
        return container.test_data_service().item(
            camp.id, "notice", "Palette", "Blue and green.\n"
        )

    def test_a_save_with_a_fault_is_held(
        self,
        container: ServiceContainer,
        session: DbSession,
        camp: Project,
        notice: Item,
    ) -> None:
        document = session.get_one(Document, notice.id)
        published = document.published_text

        ingested = container.test_data_service().save(notice.id, "Red.\n")

        assert (ingested.held, [fault.message for fault in ingested.faults]) == (
            True,
            [
                "the item has no title: give it `title` in the front matter"
                " or a first heading"
            ],
        )
        assert container.tree_service().held(camp, document)
        assert (document.published_text, document.ingested_text) == (
            published,
            "Red.\n",
        )

    def test_a_clean_save_is_published_by_the_session(
        self,
        container: ServiceContainer,
        session: DbSession,
        camp: Project,
        notice: Item,
    ) -> None:
        text = "---\ntitle: Palette\n---\nRed.\n"

        ingested = container.test_data_service().save(notice.id, text)

        assert (ingested.held, ingested.faults, ingested.stale) == (False, (), False)
        document = session.get_one(Document, notice.id)
        assert document.published_text == text
        version = session.scalars(
            select(DocumentVersion)
            .where(DocumentVersion.document_id == document.id)
            .order_by(DocumentVersion.id.desc())
            .limit(1)
        ).one()
        assert version.session_id == _session_of(session, camp).id

    def test_saves_are_the_sessions_turns_one_turn_until_its_end(
        self,
        container: ServiceContainer,
        session: DbSession,
        camp: Project,
        notice: Item,
    ) -> None:
        """A save is its session's in its turn (design 1 §7): the first opens
        a Turn in flight, the next lands in it."""
        service = container.test_data_service()
        run = _session_of(session, camp)
        before = run.turns

        service.save(notice.id, "Red.\n")
        service.save(notice.id, "---\ntitle: Palette\n---\nRed.\n")

        turns = session.scalars(
            select(Turn).where(Turn.session_id == run.id).order_by(Turn.seq)
        ).all()
        assert [turn.ended_at for turn in turns][-1:] == [None]
        assert turns[-1].cause_code is TurnCause.BRIEF
        assert sum(turn.ended_at is None for turn in turns) == 1
        assert (run.turns, run.turn_started_at, run.turn_ended_at) == (
            before + 1,
            turns[-1].started_at,
            None,
        )
        assert session.get_one(Document, notice.id).writing_session_id == run.id

    def test_a_save_after_a_held_one_is_on_its_hash(
        self, container: ServiceContainer, notice: Item
    ) -> None:
        service = container.test_data_service()
        service.save(notice.id, "Red.\n")

        ingested = service.save(notice.id, "---\ntitle: Palette\n---\nRed.\n")

        assert (ingested.held, ingested.stale) == (False, False)

    def test_an_unknown_item_is_not_found(self, container: ServiceContainer) -> None:
        item_id = uuid.uuid4()

        with pytest.raises(RecordNotFoundException) as raised:
            container.test_data_service().save(item_id, "Red.")

        assert raised.value.message == f"Item {item_id} was not found"

    def test_an_archived_projects_item_is_not_found(
        self,
        container: ServiceContainer,
        session: DbSession,
        person: User,
        environment: Environment,
    ) -> None:
        project = container.test_data_service().project(
            _spec(archived=True, environment_id=environment.id)
        )
        [opening] = _items(session, project)

        with pytest.raises(RecordNotFoundException):
            container.test_data_service().save(opening.id, "Red.")

    def test_a_project_without_a_session_is_refused(
        self, container: ServiceContainer, session: DbSession, person: User
    ) -> None:
        project = container.test_data_service().project(_spec())
        [opening] = _items(session, project)

        with pytest.raises(InvalidOperationException) as raised:
            container.test_data_service().save(opening.id, "Red.")

        assert raised.value.message == (
            f"Cannot save item {opening.id} because the project has no session: "
            "make it with an environment_id"
        )


class TestEndTurn:
    @pytest.fixture
    def notice(self, container: ServiceContainer, camp: Project) -> Item:
        return container.test_data_service().item(
            camp.id, "notice", "Palette", "Blue and green.\n"
        )

    def test_the_sessions_documents_are_written_no_longer_and_versioned(
        self,
        container: ServiceContainer,
        session: DbSession,
        camp: Project,
        notice: Item,
    ) -> None:
        service = container.test_data_service()
        service.save(notice.id, "---\ntitle: Palette\n---\nRed.\n")
        document = session.get_one(Document, notice.id)
        assert document.writing_session_id == _session_of(session, camp).id

        service.end_turn(camp.id)

        assert (document.writing_session_id, document.writing_since) == (None, None)
        assert session.execute(
            select(DocumentVersion.cause_code, DocumentVersion.session_id)
            .where(DocumentVersion.document_id == document.id)
            .order_by(DocumentVersion.number)
        ).all() == [
            (VersionCause.BORN, _session_of(session, camp).id),
            (VersionCause.TURN, _session_of(session, camp).id),
        ]

    def test_its_turn_ends_and_the_next_save_opens_another(
        self,
        container: ServiceContainer,
        session: DbSession,
        camp: Project,
        notice: Item,
    ) -> None:
        service = container.test_data_service()
        run = _session_of(session, camp)
        service.save(notice.id, "---\ntitle: Palette\n---\nRed.\n")

        service.end_turn(camp.id)
        ended = session.scalars(
            select(Turn).where(Turn.session_id == run.id, Turn.ended_at.is_(None))
        ).all()
        service.save(notice.id, "---\ntitle: Palette\n---\nGreen.\n")

        assert ended == []
        assert run.turn_ended_at is None
        assert session.get_one(Document, notice.id).writing_session_id == run.id

    def test_a_turn_that_saved_nothing_cuts_no_version(
        self,
        container: ServiceContainer,
        session: DbSession,
        camp: Project,
        notice: Item,
    ) -> None:
        container.test_data_service().end_turn(camp.id)

        assert session.scalars(
            select(DocumentVersion.cause_code).where(
                DocumentVersion.document_id == notice.id
            )
        ).all() == [VersionCause.BORN]

    def test_an_unknown_project_is_not_found(self, container: ServiceContainer) -> None:
        project_id = uuid.uuid4()

        with pytest.raises(RecordNotFoundException) as raised:
            container.test_data_service().end_turn(project_id)

        assert raised.value.message == f"Project {project_id} was not found"

    def test_a_project_without_a_session_is_refused(
        self, container: ServiceContainer, person: User
    ) -> None:
        project = container.test_data_service().project(_spec())

        with pytest.raises(InvalidOperationException) as raised:
            container.test_data_service().end_turn(project.id)

        assert raised.value.message == (
            f"Cannot end a turn of project {project.id} because the project has no "
            "session: make it with an environment_id"
        )


@pytest.mark.parametrize("role", list(DocumentRole))
class TestSaveProjectDocument:
    def _document(
        self, session: DbSession, project: Project, role: DocumentRole
    ) -> Document:
        return session.scalars(
            select(Document).where(
                Document.project_id == project.id, Document.role_code == role
            )
        ).one()

    def test_a_clean_save_is_published_by_the_session(
        self,
        container: ServiceContainer,
        session: DbSession,
        camp: Project,
        role: DocumentRole,
    ) -> None:
        ingested = container.test_data_service().save_project_document(
            camp.id, role, "# Camp\n\nTwo tents.\n"
        )

        assert (ingested.held, ingested.faults, ingested.stale) == (False, (), False)
        document = self._document(session, camp, role)
        assert document.published_text == "# Camp\n\nTwo tents.\n"
        assert document.writing_session_id == _session_of(session, camp).id

    def test_a_save_with_a_fault_is_held(
        self,
        container: ServiceContainer,
        session: DbSession,
        camp: Project,
        role: DocumentRole,
    ) -> None:
        document = self._document(session, camp, role)
        published = document.published_text

        ingested = container.test_data_service().save_project_document(
            camp.id, role, "# Camp\n\n```decision id=D1\nnope: 1\n```\n"
        )

        assert ingested.held
        assert container.tree_service().held(camp, document)
        assert document.published_text == published

    def test_an_unknown_project_is_not_found(
        self, container: ServiceContainer, role: DocumentRole
    ) -> None:
        project_id = uuid.uuid4()

        with pytest.raises(RecordNotFoundException) as raised:
            container.test_data_service().save_project_document(
                project_id, role, "# Camp\n"
            )

        assert raised.value.message == f"Project {project_id} was not found"

    def test_an_archived_projects_document_is_not_found(
        self,
        container: ServiceContainer,
        person: User,
        environment: Environment,
        role: DocumentRole,
    ) -> None:
        project = container.test_data_service().project(
            _spec(archived=True, environment_id=environment.id)
        )

        with pytest.raises(RecordNotFoundException):
            container.test_data_service().save_project_document(
                project.id, role, "# Camp\n"
            )

    def test_a_project_without_a_session_is_refused(
        self, container: ServiceContainer, person: User, role: DocumentRole
    ) -> None:
        project = container.test_data_service().project(_spec())

        with pytest.raises(InvalidOperationException) as raised:
            container.test_data_service().save_project_document(
                project.id, role, "# Camp\n"
            )

        assert raised.value.message == (
            f"Cannot save the {role.value} of project {project.id} because the "
            "project has no session: make it with an environment_id"
        )


@pytest.mark.parametrize("role", [DocumentRole.HANDBOOK, DocumentRole.JOURNAL])
def test_a_drafts_handbook_and_journal_are_not_found(
    container: ServiceContainer,
    person: User,
    environment: Environment,
    role: DocumentRole,
) -> None:
    project = container.test_data_service().project(
        _spec(state="draft", environment_id=environment.id)
    )

    with pytest.raises(RecordNotFoundException) as raised:
        container.test_data_service().save_project_document(
            project.id, role, "# Camp\n"
        )

    assert raised.value.message == (
        f"{role.value.capitalize()} of project {project.id} was not found"
    )


SETTLED_WHOLE = """```decision id=D1
proposal: Cook on the fire.
answer: Agree
by: agent
at: 2026-10-20T09:00:00Z
```

```question id=Q1
default: Two nights
answer: deferred
by: agent
at: 2026-10-20T09:01:00Z
to: plan
```
"""


class TestMarkDone:
    def test_pilot_marks_a_document_it_settled_whole_done(
        self, container: ServiceContainer, session: DbSession, camp: Project
    ) -> None:
        service = container.test_data_service()
        item = service.item(camp.id, "document", "Camp plan", SETTLED_WHOLE)

        service.mark_done(item.id)

        assert (item.done_cause_code, item.done_by_user_id) == (
            "settled",
            _user(session, "agent").id,
        )
        assert session.scalars(
            select(DocumentVersion.cause_code)
            .where(DocumentVersion.document_id == item.id)
            .order_by(DocumentVersion.number)
        ).all() == [VersionCause.BORN, VersionCause.DONE]

    def test_a_document_with_a_block_unanswered_is_refused(
        self, container: ServiceContainer, camp: Project
    ) -> None:
        service = container.test_data_service()
        item = service.item(
            camp.id,
            "document",
            "Camp plan",
            SETTLED_WHOLE.replace("answer: Agree\nby: agent\n", "").replace(
                "at: 2026-10-20T09:00:00Z\n", ""
            ),
        )

        with pytest.raises(InvalidOperationException) as raised:
            service.mark_done(item.id)

        assert raised.value.cause == (
            "Pilot marks done only a document it settled whole, and these blocks "
            "are unanswered: D1"
        )
        assert item.done_at is None

    def test_an_unknown_item_is_not_found(self, container: ServiceContainer) -> None:
        item_id = uuid.uuid4()

        with pytest.raises(RecordNotFoundException) as raised:
            container.test_data_service().mark_done(item_id)

        assert raised.value.message == f"Item {item_id} was not found"

    def test_a_project_without_a_session_is_refused(
        self, container: ServiceContainer, session: DbSession, person: User
    ) -> None:
        project = container.test_data_service().project(_spec())
        [opening] = _items(session, project)

        with pytest.raises(InvalidOperationException) as raised:
            container.test_data_service().mark_done(opening.id)

        assert raised.value.message == (
            f"Cannot mark item {opening.id} done because the project has no "
            "session: make it with an environment_id"
        )


def _file(filename: str, content: bytes, content_type: str = "text/markdown") -> Any:
    return InventedFileSchema.model_validate(
        {
            "title": "Sketch",
            "filename": filename,
            "content_type": content_type,
            "content": base64.b64encode(content).decode(),
        }
    )


def _hung(session: DbSession, item: Item) -> list[tuple[int, int, str]]:
    """The item's attachments in order: position, batch and filename."""
    return [
        (position, batch, filename)
        for position, batch, filename in session.execute(
            select(ItemAttachment.position, Attachment.batch, Attachment.filename)
            .join(Attachment, Attachment.id == ItemAttachment.attachment_id)
            .where(ItemAttachment.item_id == item.id)
            .order_by(ItemAttachment.position)
        )
    ]


class TestAttach:
    @pytest.fixture
    def notice(self, container: ServiceContainer, camp: Project) -> Item:
        return container.test_data_service().item(
            camp.id, "notice", "Palette", "Blue and green.\n"
        )

    def test_the_projects_session_copies_them_through_the_store(
        self,
        container: ServiceContainer,
        session: DbSession,
        camp: Project,
        notice: Item,
        environment: Environment,
    ) -> None:
        [attachment] = container.test_data_service().attach(
            notice.id, [_file("sketch.png", b"\x89PNG", "image/png")]
        )

        project_session = _session_of(session, camp)
        assert (
            attachment.title,
            attachment.filename,
            attachment.content_type,
            attachment.size,
            attachment.sha256,
            attachment.source_code,
            attachment.source_environment_id,
            attachment.source_path,
            attachment.created_by_session_id,
        ) == (
            "Sketch",
            "sketch.png",
            "image/png",
            4,
            hashlib.sha256(b"\x89PNG").hexdigest(),
            AttachmentSource.FILE,
            environment.id,
            f"{project_session.cwd}/sketch.png",
            project_session.id,
        )
        assert container.attachment_store().get(attachment) == b"\x89PNG"

    def test_one_call_is_one_batch_the_projects_next_after_the_items_own(
        self,
        container: ServiceContainer,
        session: DbSession,
        camp: Project,
        notice: Item,
    ) -> None:
        service = container.test_data_service()
        other = service.item(camp.id, "notice", "Tents", "Dome.\n")

        service.attach(notice.id, [_file("a.md", b"A"), _file("b.md", b"B")])
        service.attach(notice.id, [_file("a.md", b"C")])
        service.attach(other.id, [_file("c.md", b"D")])

        assert _hung(session, notice) == [
            (1, 1, "a.md"),
            (2, 1, "b.md"),
            (3, 2, "a.md"),
        ]
        assert _hung(session, other) == [(1, 3, "c.md")]

    def test_the_stores_tree_holds_them_and_the_timeline_lists_them(
        self, container: ServiceContainer, camp: Project, notice: Item
    ) -> None:
        [attachment] = container.test_data_service().attach(
            notice.id, [_file("sketch.md", b"# Sketch\n")]
        )

        path = f"{camp.slug}/attachments/1/sketch.md"
        assert container.tree_service().read(path) == TreeFile(
            b"# Sketch\n", hashlib.sha256(b"# Sketch\n").hexdigest()
        )
        timeline = json.loads(container.view_service().timeline(camp).text)
        [item] = [entry for entry in timeline["items"] if entry["title"] == "Palette"]
        assert item["attachments"] == [
            {"id": str(attachment.id), "path": "attachments/1/sketch.md"}
        ]

    def test_their_paths_and_the_timeline_move_after_the_commit(
        self,
        container: ServiceContainer,
        engine_events: list[EngineEvent],
        person: User,
        environment: Environment,
    ) -> None:
        with scoped_session(container):
            service = container.test_data_service()
            project = service.project(_spec(name="Camp", environment_id=environment.id))
            notice = service.item(project.id, "notice", "Palette", "Blue.\n")
            attachments = service.attach(
                notice.id, [_file("a.md", b"A"), _file("b.md", b"B")]
            )
            moved = [
                TreeHashMoved(
                    f"{project.slug}/attachments/1/{attachment.filename}",
                    attachment.sha256,
                )
                for attachment in attachments
            ] + [
                TreeHashMoved(
                    f"{project.slug}/timeline.json",
                    container.view_service().timeline(project).hash,
                ),
                ProjectChanged(project.id),
            ]
            assert engine_events == []

        assert [event for event in moved if event not in engine_events] == []

    def test_an_unknown_item_is_not_found(self, container: ServiceContainer) -> None:
        item_id = uuid.uuid4()

        with pytest.raises(RecordNotFoundException) as raised:
            container.test_data_service().attach(item_id, [_file("a.md", b"A")])

        assert raised.value.message == f"Item {item_id} was not found"

    def test_a_project_without_a_session_is_refused(
        self, container: ServiceContainer, session: DbSession, person: User
    ) -> None:
        project = container.test_data_service().project(_spec())
        [opening] = _items(session, project)

        with pytest.raises(InvalidOperationException) as raised:
            container.test_data_service().attach(opening.id, [_file("a.md", b"A")])

        assert raised.value.message == (
            f"Cannot attach files to item {opening.id} because the project has no "
            "session: make it with an environment_id"
        )
        assert session.scalars(select(Attachment)).all() == []

    def test_a_file_over_16_mib_is_refused_and_none_kept(
        self, container: ServiceContainer, session: DbSession, notice: Item
    ) -> None:
        over = 16 * 1024 * 1024 + 1

        with pytest.raises(ValidationException) as raised:
            container.test_data_service().attach(
                notice.id, [_file("a.md", b"A"), _file("big.bin", bytes(over))]
            )

        assert raised.value.message == (
            f"big.bin is {over} bytes, over the 16777216-byte cap"
        )
        assert session.scalars(select(Attachment)).all() == []


class TestAttachToDraft:
    def test_the_drafts_session_copies_them_in_one_batch_hung_on_nothing(
        self,
        container: ServiceContainer,
        session: DbSession,
        person: User,
        environment: Environment,
    ) -> None:
        service = container.test_data_service()
        draft = service.project(_spec(state="draft", environment_id=environment.id))

        first = service.attach_to_draft(
            draft.id, [_file("a.md", b"A"), _file("b.png", b"B", "image/png")]
        )
        [second] = service.attach_to_draft(draft.id, [_file("a.md", b"C")])

        project_session = _session_of(session, draft)
        assert [
            (attachment.batch, attachment.filename, attachment.source_path)
            for attachment in [*first, second]
        ] == [
            (1, "a.md", f"{project_session.cwd}/a.md"),
            (1, "b.png", f"{project_session.cwd}/b.png"),
            (2, "a.md", f"{project_session.cwd}/a.md"),
        ]
        assert session.scalars(select(ItemAttachment)).all() == []
        assert container.tree_service().read(
            f"draft-{draft.number}/attachments/2/a.md"
        ) == TreeFile(b"C", hashlib.sha256(b"C").hexdigest())

    def test_an_unknown_project_is_not_found(self, container: ServiceContainer) -> None:
        project_id = uuid.uuid4()

        with pytest.raises(RecordNotFoundException) as raised:
            container.test_data_service().attach_to_draft(
                project_id, [_file("a.md", b"A")]
            )

        assert raised.value.message == f"Project {project_id} was not found"

    def test_a_project_past_its_draft_is_refused(
        self, container: ServiceContainer, session: DbSession, camp: Project
    ) -> None:
        with pytest.raises(InvalidOperationException) as raised:
            container.test_data_service().attach_to_draft(
                camp.id, [_file("a.md", b"A")]
            )

        assert raised.value.message == (
            f"Cannot attach files to the draft of project {camp.id} because the"
            " project is no draft: a file hangs on nothing in one"
        )
        assert session.scalars(select(Attachment)).all() == []

    def test_a_draft_without_a_session_is_refused(
        self, container: ServiceContainer, session: DbSession, person: User
    ) -> None:
        draft = container.test_data_service().project(_spec(state="draft"))

        with pytest.raises(InvalidOperationException) as raised:
            container.test_data_service().attach_to_draft(
                draft.id, [_file("a.md", b"A")]
            )

        assert raised.value.message.endswith(
            "because the project has no session: make it with an environment_id"
        )
