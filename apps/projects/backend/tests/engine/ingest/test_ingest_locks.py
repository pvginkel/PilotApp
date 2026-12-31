"""The engine's side of the file put (design 1 §5.3, §6), driven as the sidecar drives it: two saves of one document never interleave."""

import threading
import time
import uuid
from typing import Any

import pilot_dsl as dsl
import pytest
from flask import Flask
from psycopg.errors import LockNotAvailable
from sqlalchemy import select
from sqlalchemy import text as sql
from sqlalchemy.exc import OperationalError

from app import models
from app.database import scoped_session
from app.engine.documents import DocumentService
from app.engine.ingest import Ingested, IngestService, PathKind
from app.engine.paths import sha256_hex, tree_path
from app.extensions import db
from app.models import (
    Block,
    Chat,
    Document,
    Environment,
    PlanTask,
    Project,
    SessionRecord,
    User,
)
from app.models.reference import ChatKind, SessionState, UserKind, VersionCause
from app.services.effect_service import EffectService
from app.services.pilot_store_brain import Brain
from tests.engine.ingest.support import (
    HANDBOOK,
    MISSPELT_PLAN,
    PLAN,
    UNANSWERED,
    _versions,
)
from tests.support.environments import environment_rows
from tests.support.locks import in_thread
from tests.support.supervisor import WAIT_SECONDS
from tests.support.turns import end_turns, turn_in_flight

ASKING = "---\ntitle: Badge colours\n---\n\n```question id=Q1\ndefault: Blue\n```\n"


ASKING_RETITLED = ASKING.replace("Badge colours", "Badge palette")


SHORTER = HANDBOOK.replace("Keep it short.", "Keep it shorter.")


TWO_ASKS = UNANSWERED + "\n```question id=Q1\ndefault: The lake\n```\n"


TWO_ASKS_EDITED = TWO_ASKS.replace("The lake", "The river")


ENVIRONMENT_ID = "example-env-1"


def _committed_handbook(app: Flask) -> tuple[str, uuid.UUID]:
    """A draft project with its handbook, committed: the handbook's path and
    its id."""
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
        session.add_all(environment_rows(ENVIRONMENT_ID, "Example-1"))
        session.flush()
        handbook = container.document_service().bear_handbook(project, HANDBOOK)
        return f"draft-{project.number}/handbook.md", handbook.id


def _committed_run(app: Flask, document_id: uuid.UUID) -> uuid.UUID:
    """A Session of the document's project with a Turn in flight, committed:
    its id."""
    with scoped_session(app.container) as session:
        run = models.Session(
            project_id=session.get_one(Document, document_id).project_id,
            environment_id=ENVIRONMENT_ID,
            kind_code="chat",
            cwd="/work/PilotProjects",
            token_hash="1" * 64,
            state_code=SessionState.RUNNING,
        )
        session.add(run)
        session.flush()
        turn_in_flight(session, run)
        return run.id


def _committed_item(app: Flask, run_id: uuid.UUID) -> tuple[str, uuid.UUID]:
    """A document of two asks the Session `run_id` bore in its project,
    committed: its tree path and its id."""
    container = app.container
    with scoped_session(container) as session:
        run = session.get_one(models.Session, run_id)
        project = session.get_one(Project, run.project_id)
        item = container.document_service().bear_item(
            project, "document", "Which tent?", run, TWO_ASKS
        )
        return tree_path(project, session.get_one(Document, item.id).path), item.id


def _committed_definition_chat(app: Flask) -> tuple[str, uuid.UUID, uuid.UUID]:
    """A draft whose `project.md` asks Q1, and its definition chat with a
    Turn in flight, committed: the draft's path, its id and the chat's."""
    _, handbook_id = _committed_handbook(app)
    chat_id = _committed_run(app, handbook_id)
    container = app.container
    with scoped_session(container) as session:
        project = session.get_one(
            Project, session.get_one(models.Session, chat_id).project_id
        )
        draft = container.document_service().bear_draft(project, ASKING)
        session.add(
            Chat(
                id=chat_id,
                project_id=project.id,
                session_kind_code="chat",
                kind_code=ChatKind.DEFINITION,
            )
        )
        return f"draft-{project.number}/project.md", draft.id, chat_id


def _save(
    app: Flask, path: str, content: str, run_id: uuid.UUID | None = None
) -> Ingested:
    """The save of `path` on the handbook's hash, credited to the Session
    `run_id`."""
    container = app.container
    with scoped_session(container) as session:
        return container.ingest_service().ingest(
            path,
            content.encode(),
            sha256_hex(HANDBOOK),
            session.get_one(Environment, ENVIRONMENT_ID),
            None if run_id is None else session.get_one(models.Session, run_id),
        )


def _end_turn(app: Flask, run_id: uuid.UUID) -> None:
    """The Session's turn ended as the relay ends it: under the Session's
    lock, its Turns ended and the engine's turn end."""
    container = app.container
    with scoped_session(container) as session:
        run = container.session_record_service().lock_session(run_id)
        end_turns(session, run)
        container.document_service().turn_ended(run)


class _Save(threading.Thread):
    def __init__(
        self, app: Flask, path: str, content: str, run_id: uuid.UUID | None = None
    ) -> None:
        super().__init__()
        self.app, self.path, self.content, self.run_id = app, path, content, run_id
        self.answer: Ingested | None = None
        self.error: Exception | None = None

    def run(self) -> None:
        try:
            self.answer = _save(self.app, self.path, self.content, self.run_id)
        except Exception as error:
            self.error = error


class _TurnEnd(threading.Thread):
    def __init__(self, app: Flask, run_id: uuid.UUID) -> None:
        super().__init__()
        self.app, self.run_id = app, run_id
        self.error: Exception | None = None

    def run(self) -> None:
        try:
            _end_turn(self.app, self.run_id)
        except Exception as error:
            self.error = error


def _committed_versions(
    app: Flask, document_id: uuid.UUID
) -> list[tuple[VersionCause, str | None, uuid.UUID | None]]:
    with scoped_session(app.container) as session:
        return [
            (cause, text, session_id)
            for _, cause, text, session_id in _versions(
                session, session.get_one(Document, document_id)
            )
        ]


def _writing(app: Flask, document_id: uuid.UUID) -> uuid.UUID | None:
    with scoped_session(app.container) as session:
        return session.get_one(Document, document_id).writing_session_id


class TestIngestServiceRowLock:
    """Two saves of one document never interleave (TD §8.5)."""

    def test_an_ingest_waits_for_the_documents_row(self, committed_app: Flask) -> None:
        path, document_id = _committed_handbook(committed_app)
        container = committed_app.container
        with committed_app.app_context():
            engine = db.engine

        with engine.connect() as holder:
            # FOR KEY SHARE conflicts with the ingest's FOR UPDATE and not with
            # the UPDATE that writes its ingest: only the lock the ingest takes
            # before it reads waits on it.
            holder.execute(
                sql("SELECT id FROM documents WHERE id = :id FOR KEY SHARE"),
                {"id": document_id},
            )
            with (
                pytest.raises(OperationalError) as raised,
                scoped_session(container) as session,
            ):
                session.execute(sql("SET LOCAL lock_timeout = '200ms'"))
                container.ingest_service().ingest(
                    path,
                    b"Keep it shorter.\n",
                    sha256_hex(HANDBOOK),
                    session.get_one(Environment, ENVIRONMENT_ID),
                    None,
                )
            holder.rollback()

        assert isinstance(raised.value.orig, LockNotAvailable)
        with scoped_session(container) as session:
            assert session.get_one(Document, document_id).ingested_text is None

    def test_two_saves_from_one_base_serialize(
        self, committed_app: Flask, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        path, document_id = _committed_handbook(committed_app)
        adds_q1 = HANDBOOK + "\n```question id=Q1\ndefault: The lake\n```\n"
        edits_prose = HANDBOOK.replace("Keep it short.", "Keep it shorter.")
        first = _Save(committed_app, path, adds_q1)
        second = _Save(committed_app, path, edits_prose)
        holding, release = threading.Event(), threading.Event()
        lock = DocumentService.lock

        def held_lock(self: DocumentService, document: Document) -> None:
            lock(self, document)
            if threading.current_thread() is first:
                holding.set()
                assert release.wait(WAIT_SECONDS)

        monkeypatch.setattr(DocumentService, "lock", held_lock)
        first.start()
        try:
            assert holding.wait(WAIT_SECONDS)
            second.start()
            _wait_for_a_lock_wait(committed_app)
        finally:
            release.set()
            first.join(WAIT_SECONDS)
            second.join(WAIT_SECONDS)

        assert first.error is None
        assert second.error is None
        assert first.answer == Ingested(
            kind=PathKind.DOCUMENT,
            content=None,
            hash=sha256_hex(adds_q1),
            stale=False,
            held=False,
            faults=(),
        )
        merged = adds_q1.replace("Keep it short.", "Keep it shorter.")
        assert second.answer == Ingested(
            kind=PathKind.DOCUMENT,
            content=merged.encode(),
            hash=sha256_hex(merged),
            stale=True,
            held=False,
            faults=(
                dsl.Fault(
                    9, "block Q1: only the draft's blocks may be removed; restored"
                ),
            ),
        )
        with scoped_session(committed_app.container) as session:
            assert session.get_one(Document, document_id).published_text == merged

    def test_a_save_of_an_item_of_pilots_own_waits_for_the_projects_row(
        self, committed_app: Flask
    ) -> None:
        """The lock a close takes, before the Session's and the document's."""
        _, handbook_id = _committed_handbook(committed_app)
        run_id = _committed_run(committed_app, handbook_id)
        path, item_id = _committed_item(committed_app, run_id)
        container = committed_app.container
        with committed_app.app_context():
            engine = db.engine
        with scoped_session(container) as session:
            project_id = session.get_one(Document, handbook_id).project_id

        with engine.connect() as holder:
            # As for a document's row: only the save's own lock conflicts.
            holder.execute(
                sql("SELECT id FROM projects WHERE id = :id FOR KEY SHARE"),
                {"id": project_id},
            )
            with (
                pytest.raises(OperationalError) as raised,
                scoped_session(container) as session,
            ):
                session.execute(sql("SET LOCAL lock_timeout = '200ms'"))
                container.ingest_service().ingest(
                    path,
                    TWO_ASKS_EDITED.encode(),
                    sha256_hex(TWO_ASKS),
                    session.get_one(Environment, ENVIRONMENT_ID),
                    session.get_one(models.Session, run_id),
                )
            holder.rollback()

        assert isinstance(raised.value.orig, LockNotAvailable)
        with scoped_session(container) as session:
            assert session.get_one(Document, item_id).ingested_text is None

    def test_a_plan_save_waits_for_the_projects_row(self, committed_app: Flask) -> None:
        path, document_id = _committed_handbook(committed_app)
        path = path.replace("handbook.md", "plan.json")
        container = committed_app.container
        with committed_app.app_context():
            engine = db.engine
        with scoped_session(container) as session:
            project_id = session.get_one(Document, document_id).project_id

        with engine.connect() as holder:
            # As for a document's row: only the save's own lock conflicts.
            holder.execute(
                sql("SELECT id FROM projects WHERE id = :id FOR KEY SHARE"),
                {"id": project_id},
            )
            with (
                pytest.raises(OperationalError) as raised,
                scoped_session(container) as session,
            ):
                session.execute(sql("SET LOCAL lock_timeout = '200ms'"))
                container.ingest_service().ingest(
                    path,
                    PLAN.encode(),
                    None,
                    session.get_one(Environment, ENVIRONMENT_ID),
                    None,
                )
            holder.rollback()

        assert isinstance(raised.value.orig, LockNotAvailable)
        with scoped_session(container) as session:
            assert session.scalars(select(PlanTask)).all() == []

    def test_a_write_down_waits_for_the_projects_row(
        self, committed_app: Flask
    ) -> None:
        path, document_id = _committed_handbook(committed_app)
        path = path.replace("handbook.md", "plan.json")
        container = committed_app.container
        with committed_app.app_context():
            engine = db.engine
        _save(committed_app, path, MISSPELT_PLAN)
        with scoped_session(container) as session:
            project_id = session.get_one(Document, document_id).project_id

        with engine.connect() as holder:
            holder.execute(
                sql("SELECT id FROM projects WHERE id = :id FOR UPDATE"),
                {"id": project_id},
            )
            with (
                pytest.raises(OperationalError) as raised,
                scoped_session(container) as session,
            ):
                session.execute(sql("SET LOCAL lock_timeout = '200ms'"))
                container.ingest_service().write_down([path])
            holder.rollback()

        assert isinstance(raised.value.orig, LockNotAvailable)
        with scoped_session(container) as session:
            assert container.tree_service().held_path(path)

    def test_a_sessions_save_takes_its_sessions_row_before_the_documents(
        self, committed_app: Flask
    ) -> None:
        """Every end of a Turn takes the Session's row before its documents'
        (`RelayService._end_turn`): the save takes them in that order."""
        path, document_id = _committed_handbook(committed_app)
        run_id = _committed_run(committed_app, document_id)
        with committed_app.app_context():
            engine = db.engine
        save = _Save(committed_app, path, SHORTER, run_id)

        with engine.connect() as holder, engine.connect() as other:
            holder.execute(
                sql("SELECT id FROM sessions WHERE id = :id FOR UPDATE"),
                {"id": run_id},
            )
            save.start()
            try:
                _wait_for_a_lock_wait(committed_app)
                # The waiting save holds no lock on the document's row.
                other.execute(
                    sql("SELECT id FROM documents WHERE id = :id FOR UPDATE NOWAIT"),
                    {"id": document_id},
                )
                other.rollback()
            finally:
                holder.rollback()
                save.join(WAIT_SECONDS)

        assert save.error is None
        assert _writing(committed_app, document_id) == run_id

    def test_a_save_behind_its_turns_end_finds_the_turn_ended(
        self, committed_app: Flask
    ) -> None:
        """The turn's end commits first: the save is late, its Version cut at
        once, and no session writes the document."""
        path, document_id = _committed_handbook(committed_app)
        run_id = _committed_run(committed_app, document_id)
        with committed_app.app_context():
            engine = db.engine
        save = _Save(committed_app, path, SHORTER, run_id)

        with engine.connect() as holder:
            holder.execute(
                sql("SELECT id FROM sessions WHERE id = :id FOR UPDATE"),
                {"id": run_id},
            )
            holder.execute(
                sql("UPDATE turns SET ended_at = now() WHERE session_id = :id"),
                {"id": run_id},
            )
            save.start()
            try:
                _wait_for_a_lock_wait(committed_app)
            finally:
                holder.commit()
                save.join(WAIT_SECONDS)

        assert save.error is None
        assert _writing(committed_app, document_id) is None
        assert _committed_versions(committed_app, document_id) == [
            (VersionCause.BORN, HANDBOOK, None),
            (VersionCause.TURN, SHORTER, run_id),
        ]

    def test_a_turn_end_behind_a_save_finds_the_document_written(
        self, committed_app: Flask, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The save commits first: it writes the document in the turn, and
        the turn's end cuts the one Version, of the save's text."""
        path, document_id = _committed_handbook(committed_app)
        run_id = _committed_run(committed_app, document_id)
        save = _Save(committed_app, path, SHORTER, run_id)
        turn_end = _TurnEnd(committed_app, run_id)
        holding, release = threading.Event(), threading.Event()
        lock = DocumentService.lock

        def held_lock(self: DocumentService, document: Document) -> None:
            lock(self, document)
            if threading.current_thread() is save:
                holding.set()
                assert release.wait(WAIT_SECONDS)

        monkeypatch.setattr(DocumentService, "lock", held_lock)
        save.start()
        try:
            assert holding.wait(WAIT_SECONDS)
            turn_end.start()
            _wait_for_a_lock_wait(committed_app)
        finally:
            release.set()
            save.join(WAIT_SECONDS)
            turn_end.join(WAIT_SECONDS)

        assert save.error is None
        assert turn_end.error is None
        assert _writing(committed_app, document_id) is None
        assert _committed_versions(committed_app, document_id) == [
            (VersionCause.BORN, HANDBOOK, None),
            (VersionCause.TURN, SHORTER, run_id),
        ]

    def test_every_save_takes_its_projects_row_before_its_sessions(
        self, committed_app: Flask
    ) -> None:
        """The order of a close, a tool call and a turn's end: a save waiting
        on the project's row holds no lock on its Session's."""
        path, document_id = _committed_handbook(committed_app)
        run_id = _committed_run(committed_app, document_id)
        with committed_app.app_context():
            engine = db.engine
        with scoped_session(committed_app.container) as session:
            project_id = session.get_one(Document, document_id).project_id
        save = _Save(committed_app, path, SHORTER, run_id)

        with engine.connect() as holder, engine.connect() as other:
            holder.execute(
                sql("SELECT id FROM projects WHERE id = :id FOR UPDATE"),
                {"id": project_id},
            )
            save.start()
            try:
                _wait_for_a_lock_wait(committed_app)
                other.execute(
                    sql("SELECT id FROM sessions WHERE id = :id FOR UPDATE NOWAIT"),
                    {"id": run_id},
                )
                other.rollback()
            finally:
                holder.rollback()
                save.join(WAIT_SECONDS)

        assert save.error is None
        assert _writing(committed_app, document_id) == run_id

    def test_a_save_shares_its_projects_row(self, committed_app: Flask) -> None:
        """`FOR KEY SHARE`: a save goes on while a change of the project's
        standing holds its row, and saves of one project take it at once."""
        path, document_id = _committed_handbook(committed_app)
        with committed_app.app_context():
            engine = db.engine
        with scoped_session(committed_app.container) as session:
            project_id = session.get_one(Document, document_id).project_id

        with engine.connect() as holder:
            holder.execute(
                sql("SELECT id FROM projects WHERE id = :id FOR NO KEY UPDATE"),
                {"id": project_id},
            )
            try:
                answer = _save(committed_app, path, SHORTER)
            finally:
                holder.rollback()

        assert answer.held is False
        with scoped_session(committed_app.container) as session:
            assert session.get_one(Document, document_id).published_text == SHORTER

    def test_a_drafts_retitling_save_and_its_definition_chats_answer_both_commit(
        self, committed_app: Flask, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """P-214: the save that writes the draft's title to the project's row
        takes that row first, exclusively, as the chat's answer does, so an
        answer made while the save holds the chat's Session waits for the
        save, and neither deadlocks."""
        path, draft_id, chat_id = _committed_definition_chat(committed_app)
        container = committed_app.container
        holding, release = threading.Event(), threading.Event()
        in_turn = IngestService._in_turn

        def held_in_turn(self: IngestService, session: models.Session) -> bool:
            taken = in_turn(self, session)
            if not holding.is_set():
                holding.set()
                assert release.wait(WAIT_SECONDS)
            return taken

        def save() -> Ingested:
            with scoped_session(container) as session:
                return container.ingest_service().ingest(
                    path,
                    ASKING_RETITLED.encode(),
                    sha256_hex(ASKING),
                    session.get_one(Environment, ENVIRONMENT_ID),
                    session.get_one(models.Session, chat_id),
                )

        def answer() -> None:
            with scoped_session(container) as session:
                run = session.get_one(models.Session, chat_id)
                container.pilot_store_service().answer(
                    Brain(run.id, run.project_id, run.kind_code),
                    "project.md/Q1",
                    "Green",
                    "ada",
                    note=None,
                    to=None,
                    tool_use_id=None,
                )

        monkeypatch.setattr(IngestService, "_in_turn", held_in_turn)
        saving = in_thread(save)
        try:
            assert holding.wait(WAIT_SECONDS)
            answering = in_thread(answer)
            _wait_for_a_lock_wait(committed_app)
        finally:
            release.set()

        assert saving.result().held is False
        answering.result()
        with scoped_session(container) as session:
            draft = session.get_one(Document, draft_id)
            assert draft.project_id is not None
            assert session.get_one(Project, draft.project_id).name == "Badge palette"
            assert (
                session.scalars(
                    select(Block.answer).where(
                        Block.document_id == draft_id, Block.local_id == "Q1"
                    )
                ).one()
                == "Green"
            )

    def test_a_save_while_its_brain_answers_waits_for_the_answer(
        self, committed_app: Flask, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The brain's answer takes its Session's row before the document's,
        as the save does: a save of the document while the brain answers in
        it waits for the answer, and neither deadlocks."""
        _, document_id = _committed_handbook(committed_app)
        run_id = _committed_run(committed_app, document_id)
        path, item_id = _committed_item(committed_app, run_id)
        container = committed_app.container
        save = _Save(committed_app, path, TWO_ASKS_EDITED, run_id)
        record = EffectService.record

        def saving_record(
            self: EffectService, *args: Any, **kwargs: Any
        ) -> SessionRecord | None:
            save.start()
            _wait_for_a_lock_wait(committed_app)
            return record(self, *args, **kwargs)

        monkeypatch.setattr(EffectService, "record", saving_record)
        try:
            with scoped_session(container) as session:
                run = session.get_one(models.Session, run_id)
                container.pilot_store_service().answer(
                    Brain(run.id, run.project_id, run.kind_code),
                    f"{item_id}/D1",
                    "Dome",
                    "ada",
                    note=None,
                    to=None,
                    tool_use_id=None,
                )
        finally:
            save.join(WAIT_SECONDS)

        assert save.error is None
        with scoped_session(container) as session:
            document = session.get_one(Document, item_id)
            assert document.ingested_session_id == run_id
            assert "default: The river" in (document.published_text or "")
            assert (
                session.scalars(
                    select(Block.answer).where(
                        Block.document_id == item_id, Block.local_id == "D1"
                    )
                ).one()
                == "Dome"
            )


def _wait_for_a_lock_wait(app: Flask) -> None:
    """Return once a backend of the app's database waits on a lock."""
    with app.app_context():
        engine = db.engine
    deadline = time.perf_counter() + WAIT_SECONDS
    with engine.connect() as connection:
        while True:
            waiting = connection.execute(
                sql(
                    "SELECT count(*) FROM pg_stat_activity"
                    " WHERE datname = current_database()"
                    " AND wait_event_type = 'Lock'"
                )
            ).scalar_one()
            # pg_stat_activity is read once per transaction.
            connection.rollback()
            if waiting:
                return
            assert time.perf_counter() < deadline, "no save waited on the lock"
            threading.Event().wait(0.01)
