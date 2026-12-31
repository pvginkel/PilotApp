"""Documents born in the record: a registered one, its read and its write-back to its file (F65.1)."""

import itertools
import threading
from datetime import UTC, datetime

import pytest
from flask import Flask
from psycopg.errors import LockNotAvailable
from sqlalchemy import func, select
from sqlalchemy import text as sql
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session as DbSession

from app import models
from app.database import scoped_session
from app.engine.bus import EngineEvent, ProjectChanged, TreeHashMoved
from app.engine.documents import DocumentService, awaiting_read, awaits_read
from app.engine.paths import sha256_hex
from app.exceptions import InvalidOperationException
from app.extensions import db
from app.models import Document, Environment, Item, Project, User
from app.models.reference import SessionState, UserKind, VersionCause
from app.services.container import ServiceContainer
from tests.engine.documents.support import (
    BROKEN,
    ONE_DECISION,
    QUESTION,
    _blocks,
    _versions,
)
from tests.support.environments import environment_rows
from tests.support.locks import in_thread, lock_waits
from tests.support.supervisor import WAIT_SECONDS, wait_until

REGISTERED_PATH = "/work/Example/docs/refinement.md"


def _committed_run(app: Flask) -> tuple[object, object]:
    """A draft project and a work Session of it, committed: their ids."""
    with scoped_session(app.container) as session:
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
        session.add_all(environment_rows("example-env-1", "Example-1"))
        session.flush()
        run = models.Session(
            project_id=project.id,
            environment_id="example-env-1",
            kind_code="work",
            cwd="/work/Example",
            token_hash="1" * 64,
            state_code=SessionState.RUNNING,
        )
        session.add(run)
        session.flush()
        return project.id, run.id


class TestDocumentServiceRegister:
    def test_a_registered_document_is_minted_with_no_text(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        project_session: models.Session,
    ) -> None:
        documents = container.document_service()
        documents.bear_item(project, "notice", "The palette", project_session)

        registration = documents.register(project, project_session, REGISTERED_PATH)

        item = registration.item
        assert registration.minted
        assert (item.project_id, item.seq, item.kind_code, item.title) == (
            project.id,
            2,
            "review",
            None,
        )
        assert (item.created_by_session_id, item.created_by_user_id) == (
            project_session.id,
            None,
        )
        assert item.done_at is None
        document = session.get_one(Document, item.id)
        assert (
            document.path,
            document.source_environment_id,
            document.source_path,
        ) == ("inbox/2-refinement.md", environment.id, REGISTERED_PATH)
        assert (document.published_text, document.ingested_text) == (None, None)
        assert (document.summary, document.written_back_at) == (None, None)
        assert _versions(session, document) == []
        assert _blocks(session, document.id) == []
        assert awaits_read(item, document)

    @pytest.mark.parametrize(
        ("source_path", "path"),
        [
            (
                "/work/Example/TheTVDB v4 or TVmaze.md",
                "inbox/1-thetvdb-v4-or-tvmaze.md",
            ),
            ("/work/Example/Crème brûlée.md", "inbox/1-creme-brulee.md"),
            ("/work/Example/notes", "inbox/1-notes.md"),
            ("/work/Example/¿?.md", "inbox/1.md"),
            ("/work/Example/" + "x" * 80 + ".md", f"inbox/1-{'x' * 60}.md"),
        ],
    )
    def test_its_file_in_the_tree_is_named_by_its_files_name(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
        source_path: str,
        path: str,
    ) -> None:
        registration = container.document_service().register(
            project, project_session, source_path
        )

        assert session.get_one(Document, registration.item.id).path == path

    def test_a_path_registered_again_in_the_run_is_the_same_item(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
    ) -> None:
        documents = container.document_service()
        first = documents.register(project, project_session, REGISTERED_PATH)

        again = documents.register(project, project_session, REGISTERED_PATH)
        other = documents.register(project, project_session, "/work/Example/other.md")

        assert (again.item.id, again.minted) == (first.item.id, False)
        assert (other.item.seq, other.minted) == (2, True)
        assert session.scalar(select(func.count()).select_from(Item)) == 2

    def test_a_later_runs_registration_of_the_path_is_a_new_item(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        project_session: models.Session,
        person: User,
    ) -> None:
        documents = container.document_service()
        answered = documents.register(project, project_session, REGISTERED_PATH).item
        answered.done_at = datetime.now(UTC)
        answered.done_cause_code = "finished"
        answered.done_by_user_id = person.id
        continuation = models.Session(
            project_id=project.id,
            environment_id=environment.id,
            kind_code="work",
            cwd="/work/Example",
            token_hash="2" * 64,
            state_code=SessionState.RUNNING,
        )
        session.add(continuation)
        session.flush()

        registration = documents.register(project, continuation, REGISTERED_PATH)

        assert registration.minted
        assert registration.item.id != answered.id
        assert registration.item.created_by_session_id == continuation.id
        assert answered.done_cause_code == "finished"

    def test_a_registration_moves_the_timeline_and_no_path_of_the_tree(
        self,
        container: ServiceContainer,
        engine_events: list[EngineEvent],
        project: Project,
        project_session: models.Session,
    ) -> None:
        with scoped_session(container):
            container.document_service().register(
                project, project_session, REGISTERED_PATH
            )

        assert engine_events == [
            TreeHashMoved(
                f"draft-{project.number}/timeline.json",
                container.view_service().timeline(project).hash,
            ),
            ProjectChanged(project.id),
        ]

    def test_a_registration_waits_for_the_projects_row(
        self, committed_app: Flask
    ) -> None:
        project_id, run_id = _committed_run(committed_app)
        container = committed_app.container
        with committed_app.app_context():
            engine = db.engine

        with engine.connect() as holder:
            holder.execute(
                sql("SELECT id FROM projects WHERE id = :id FOR KEY SHARE"),
                {"id": project_id},
            )
            with (
                pytest.raises(OperationalError) as raised,
                scoped_session(container) as session,
            ):
                session.execute(sql("SET LOCAL lock_timeout = '200ms'"))
                container.document_service().register(
                    session.get_one(Project, project_id),
                    session.get_one(models.Session, run_id),
                    REGISTERED_PATH,
                )
            holder.rollback()

        assert isinstance(raised.value.orig, LockNotAvailable)
        with scoped_session(container) as session:
            assert session.scalar(select(func.count()).select_from(Item)) == 0

    def test_a_path_registered_twice_at_once_is_minted_once(
        self, committed_app: Flask, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        project_id, run_id = _committed_run(committed_app)
        container = committed_app.container
        locked, release = threading.Event(), threading.Event()
        next_seq = DocumentService.next_seq
        calls = itertools.count()

        def held_next_seq(self: DocumentService, project: Project) -> int:
            seq = next_seq(self, project)
            # The first registration's: the second is made once it holds.
            if next(calls) == 0:
                locked.set()
                assert release.wait(WAIT_SECONDS)
            return seq

        def register() -> tuple[object, bool]:
            with scoped_session(container) as session:
                registration = container.document_service().register(
                    session.get_one(Project, project_id),
                    session.get_one(models.Session, run_id),
                    REGISTERED_PATH,
                )
                return registration.item.id, registration.minted

        monkeypatch.setattr(DocumentService, "next_seq", held_next_seq)
        first = in_thread(register)
        try:
            assert locked.wait(WAIT_SECONDS)
            second = in_thread(register)
            wait_until(lambda: lock_waits(container) == 1, "the second waiting")
        finally:
            release.set()

        first_id, minted = first.result()
        assert minted
        assert second.result() == (first_id, False)
        with scoped_session(container) as session:
            assert session.scalar(select(func.count()).select_from(Item)) == 1

    def test_its_first_text_gives_it_its_file_and_shows_on_the_timeline(
        self,
        session: DbSession,
        container: ServiceContainer,
        engine_events: list[EngineEvent],
        project: Project,
        project_session: models.Session,
    ) -> None:
        with scoped_session(container):
            documents = container.document_service()
            item_id = documents.register(
                project, project_session, REGISTERED_PATH
            ).item.id
        engine_events.clear()
        text = "# Refinement\n\nTwo options.\n"

        with scoped_session(container) as db_session:
            documents = container.document_service()
            documents.publish(db_session.get_one(Document, item_id), text)

        folder = f"draft-{project.number}"
        assert engine_events == [
            TreeHashMoved(f"{folder}/inbox/1-refinement.md", sha256_hex(text)),
            TreeHashMoved(
                f"{folder}/timeline.json",
                container.view_service().timeline(project).hash,
            ),
            ProjectChanged(project.id),
        ]
        assert (
            container.tree_service().read(f"{folder}/inbox/1-refinement.md").content
            == text.encode()
        )


class TestAwaitsRead:
    def test_a_registered_document_awaits_its_read_while_open_with_no_text(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
        person: User,
    ) -> None:
        documents = container.document_service()
        item = documents.register(project, project_session, REGISTERED_PATH).item
        document = session.get_one(Document, item.id)
        assert awaits_read(item, document)

        item.done_at = datetime.now(UTC)
        item.done_cause_code = "finished"
        item.done_by_user_id = person.id
        assert not awaits_read(item, document)

    def test_a_document_with_a_text_awaits_nothing(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        project_session: models.Session,
    ) -> None:
        documents = container.document_service()
        own = documents.bear_item(project, "notice", "The palette", project_session)
        registered = documents.bear_item(project, "review", "Notes", project_session)
        registered_document = session.get_one(Document, registered.id)
        registered_document.source_environment_id = environment.id
        registered_document.source_path = REGISTERED_PATH

        assert not awaits_read(own, session.get_one(Document, own.id))
        assert not awaits_read(registered, registered_document)

    def test_a_document_whose_read_failed_awaits_nothing(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
    ) -> None:
        documents = container.document_service()
        item = documents.register(project, project_session, REGISTERED_PATH).item
        document = session.get_one(Document, item.id)

        documents.fail_read(document)

        assert not awaits_read(item, document)


class TestAwaitingRead:
    def test_the_condition_holds_for_the_documents_the_predicate_does(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
        person: User,
    ) -> None:
        documents = container.document_service()
        awaiting = documents.register(project, project_session, REGISTERED_PATH).item
        failed = documents.register(project, project_session, "/work/E/f.md").item
        documents.fail_read(session.get_one(Document, failed.id))
        read = documents.register(project, project_session, "/work/E/r.md").item
        documents.publish_read(
            session.get_one(Document, read.id), QUESTION, project_session.id
        )
        closed = documents.register(project, project_session, "/work/E/c.md").item
        closed.done_at = datetime.now(UTC)
        closed.done_cause_code = "finished"
        closed.done_by_user_id = person.id
        own = documents.bear_item(project, "notice", "The palette", project_session)
        session.flush()

        matching = session.scalars(
            select(Item.id)
            .join(Document, Document.id == Item.id)
            .where(awaiting_read())
        ).all()

        assert matching == [awaiting.id]
        assert [
            awaits_read(item, session.get_one(Document, item.id))
            for item in (awaiting, failed, read, closed, own)
        ] == [True, False, False, False, False]


class TestDocumentServicePublishRead:
    @pytest.mark.usefixtures("build_task")
    def test_the_file_is_published_as_written_its_first_version_registered(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
        person: User,
    ) -> None:
        documents = container.document_service()
        item = documents.register(project, project_session, REGISTERED_PATH).item
        document = session.get_one(Document, item.id)

        documents.publish_read(document, ONE_DECISION, project_session.id)

        assert document.published_text == ONE_DECISION
        assert document.summary == "Two nights at the lake."
        assert (
            item.kind_code,
            item.title,
            item.plan_task_id,
            item.urgent,
            item.for_user_id,
        ) == ("decision", "Which tent for the trip?", "build", True, person.id)
        assert [block.local_id for block in _blocks(session, document.id)] == ["D1"]
        [version] = _versions(session, document)
        assert (
            version.number,
            version.cause_code,
            version.text,
            version.session_id,
        ) == (1, VersionCause.REGISTERED, ONE_DECISION, project_session.id)
        assert not awaits_read(item, document)

    def test_it_gives_the_document_its_file_in_the_tree_live(
        self,
        container: ServiceContainer,
        engine_events: list[EngineEvent],
        project: Project,
        project_session: models.Session,
    ) -> None:
        with scoped_session(container) as session:
            documents = container.document_service()
            item = documents.register(project, project_session, REGISTERED_PATH).item
        engine_events.clear()

        with scoped_session(container) as session:
            documents.publish_read(
                session.get_one(Document, item.id), QUESTION, project_session.id
            )

        path = f"draft-{project.number}/inbox/1-refinement.md"
        assert TreeHashMoved(path, sha256_hex(QUESTION)) in engine_events
        assert ProjectChanged(project.id) in engine_events
        assert container.tree_service().read(path).content == QUESTION.encode()

    def test_a_text_with_a_fault_is_refused_and_nothing_written(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
    ) -> None:
        documents = container.document_service()
        item = documents.register(project, project_session, REGISTERED_PATH).item
        document = session.get_one(Document, item.id)

        with pytest.raises(InvalidOperationException):
            documents.publish_read(document, BROKEN, project_session.id)

        assert document.published_text is None
        assert _versions(session, document) == []
        assert awaits_read(item, document)


class TestDocumentServiceFailRead:
    def test_the_document_keeps_no_text_and_says_so_live(
        self,
        container: ServiceContainer,
        engine_events: list[EngineEvent],
        project: Project,
        project_session: models.Session,
    ) -> None:
        with scoped_session(container) as session:
            documents = container.document_service()
            item = documents.register(project, project_session, REGISTERED_PATH).item
        engine_events.clear()
        before = datetime.now(UTC)

        with scoped_session(container) as session:
            document = session.get_one(Document, item.id)
            documents.fail_read(document)

        assert document.read_failed_at is not None
        assert before <= document.read_failed_at <= datetime.now(UTC)
        assert (document.published_text, document.source_path) == (
            None,
            REGISTERED_PATH,
        )
        assert _versions(session, document) == []
        # Its file is nowhere: the tree and timeline.json are unmoved.
        assert engine_events == [ProjectChanged(project.id)]

    def test_a_document_with_a_text_has_no_failed_read(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
    ) -> None:
        documents = container.document_service()
        item = documents.register(project, project_session, REGISTERED_PATH).item
        document = session.get_one(Document, item.id)
        documents.publish_read(document, QUESTION, project_session.id)

        with pytest.raises(IntegrityError, match="ck_documents_read_failed"):
            documents.fail_read(document)


class TestDocumentServiceWriteBack:
    """A closed registered document's write-back to its file: written, or
    refused (F65.1)."""

    @pytest.fixture
    def registered(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
    ) -> Document:
        """A document `project_session` registered, read at its run's end."""
        documents = container.document_service()
        item = documents.register(project, project_session, REGISTERED_PATH).item
        document = session.get_one(Document, item.id)
        documents.publish_read(document, QUESTION, project_session.id)
        return document

    def test_wrote_back_says_when(
        self, container: ServiceContainer, registered: Document
    ) -> None:
        before = datetime.now(UTC)

        container.document_service().wrote_back(registered)

        assert registered.written_back_at is not None
        assert before <= registered.written_back_at <= datetime.now(UTC)
        assert registered.write_back_refused_at is None

    def test_refuse_write_back_says_when(
        self, container: ServiceContainer, registered: Document
    ) -> None:
        before = datetime.now(UTC)

        container.document_service().refuse_write_back(registered)

        assert registered.write_back_refused_at is not None
        assert before <= registered.write_back_refused_at <= datetime.now(UTC)
        assert registered.written_back_at is None

    def test_a_document_written_back_has_no_refused_write_back(
        self, container: ServiceContainer, registered: Document
    ) -> None:
        documents = container.document_service()
        documents.wrote_back(registered)

        with pytest.raises(IntegrityError, match="ck_documents_write_back_refused"):
            documents.refuse_write_back(registered)

    def test_a_document_with_no_text_has_no_refused_write_back(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
    ) -> None:
        documents = container.document_service()
        item = documents.register(project, project_session, REGISTERED_PATH).item
        document = session.get_one(Document, item.id)
        documents.fail_read(document)

        with pytest.raises(IntegrityError, match="ck_documents_write_back_refused"):
            documents.refuse_write_back(document)
