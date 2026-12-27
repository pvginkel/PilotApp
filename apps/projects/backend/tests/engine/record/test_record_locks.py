"""The close that continues a run whose documents are all closed (decision 44; reviews 1 and 3); the close of an item of Pilot's own that places the job after it, which its Undo withdraws before its brief (DB decision 45; F14.1; V24, V29): the locks they take."""

import uuid

import pytest
from dependency_injector import providers
from flask import Flask
from psycopg.errors import LockNotAvailable
from sqlalchemy import select
from sqlalchemy import text as sql
from sqlalchemy.exc import OperationalError

from app import models
from app.database import scoped_session
from app.exceptions import InvalidOperationException
from app.extensions import db
from app.models import Document, Environment, Item, Project, User, Work
from app.models.reference import (
    ProjectState,
    SessionState,
    TransitionKind,
    UserKind,
    WorkTrigger,
)
from app.services.auth_service import AuthContext
from app.services.container import ServiceContainer
from tests.engine.record.support import (
    DECISION,
    ENVIRONMENT_ID,
    FINISH,
    _brain,
    _committed_items,
    _ended_run,
    _registered,
)
from tests.support.environments import store_environment
from tests.support.locks import in_thread, lock_waits
from tests.support.starts import configured_starts
from tests.support.supervisor import Supervise, wait_until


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
