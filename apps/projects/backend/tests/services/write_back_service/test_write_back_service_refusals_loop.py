"""The write-back's refusals, a refusal of the controller's own once its wait has passed, and its loop, whose tests run it on a database of its own, as the supervisor does."""

import uuid
from collections.abc import Iterator

import pytest
from flask import Flask
from sqlalchemy import text as sql
from sqlalchemy.orm import Session as DbSession

from app import extensions, models
from app.database import scoped_session
from app.models import Document, Item, Project, User
from app.models.reference import UserKind
from app.services import refusal_waits
from app.services.container import ServiceContainer
from app.services.controller_client import ControllerClient
from app.services.fake_controller_records import FakeControllerProblem
from app.services.write_back_service import WRITE_BACK_JOB
from tests.services.write_back_service.support import (
    DECISION,
    ENV,
    OTHER,
    OWN,
    PATH,
    REVIEW,
    WAIT,
    WRITE_BACK_LOGGER,
    _answer,
    _document,
    _kept_open,
    _refused,
    _registered,
    _run,
    _servers,
    _service,
    _Stopped,
    _write_back,
    _write_of,
    _writes,
    _WriteWatched,
)
from tests.support.clock import clock_by_hand
from tests.support.fake_controller import ServedFakeController, client_of
from tests.support.locks import in_thread, lock_waits
from tests.support.supervisor import LogWaiter, Supervise, listening, wait_until

SUPERVISOR_LOGGER = "app.services.supervisor"


OWN_REASON = "the controller answered 500 something: its own"


class TestWriteBackServiceRefusals:
    def test_a_text_over_the_cap_is_refused(
        self,
        session: DbSession,
        container: ServiceContainer,
        supervise: Supervise,
        project: Project,
        person: User,
        watched: tuple[_WriteWatched, models.Session],
    ) -> None:
        fake, run = watched
        item = _registered(session, container, project, run)
        _answer(session, container, item, person, "The hill")
        fake.refusal = FakeControllerProblem(413, "file-too-large", "too large")

        _write_back(_service(container, supervise)[0], run.id)

        assert _servers(session, run.id) == [
            (
                None,
                _refused(
                    item, PATH, "the controller answered 413 file-too-large: too large"
                ),
            )
        ]
        assert _document(session, item).write_back_refused_at is not None

    @pytest.mark.parametrize(
        ("problem", "reason"),
        [
            pytest.param(
                FakeControllerProblem(409, "conflict", "the path changed"),
                "the controller answered 409 conflict: the path changed",
                id="a-conflict",
            ),
            pytest.param(
                FakeControllerProblem(503, "environment-unreadable", "unreadable"),
                "the controller answered 503 environment-unreadable: unreadable",
                id="unreadable",
            ),
            pytest.param(
                FakeControllerProblem(401, "unauthorized", "no token"),
                "the controller answered 401 unauthorized: no token",
                id="unauthenticated",
            ),
            pytest.param(
                FakeControllerProblem(422, "validation-error", "invalid"),
                "the controller answered 422 validation-error: invalid",
                id="invalid",
            ),
            pytest.param(OWN, OWN_REASON, id="its-own"),
            pytest.param(
                FakeControllerProblem(409, "a-new-conflict", "unknown"),
                "the controller answered 409 a-new-conflict: unknown",
                id="unknown",
            ),
        ],
    )
    def test_a_refusal_of_the_controllers_own_is_made_again_then_refused_once_its_wait_has_passed(
        self,
        session: DbSession,
        container: ServiceContainer,
        supervise: Supervise,
        project: Project,
        person: User,
        watched: tuple[_WriteWatched, models.Session],
        problem: FakeControllerProblem,
        reason: str,
    ) -> None:
        fake, run = watched
        item = _registered(session, container, project, run)
        _answer(session, container, item, person, "The hill")
        fake.refusal = problem

        with clock_by_hand(refusal_waits) as move_on:
            _write_back(
                _service(container, supervise)[0],
                run.id,
                lambda waits: move_on(0.4 * WAIT),
            )

        # The fourth round is the first that starts past the wait.
        assert len(_writes(fake)) == 4
        assert set(_writes(fake)) == {_write_of(PATH)}
        assert _servers(session, run.id) == [(None, _refused(item, PATH, reason))]
        document = _document(session, item)
        assert document.written_back_at is None
        assert document.write_back_refused_at is not None

    def test_a_conflict_that_settles_within_its_wait_is_written(
        self,
        session: DbSession,
        container: ServiceContainer,
        supervise: Supervise,
        project: Project,
        person: User,
        watched: tuple[_WriteWatched, models.Session],
    ) -> None:
        fake, run = watched
        item = _registered(session, container, project, run)
        _answer(session, container, item, person, "The hill")
        fake.refusal = FakeControllerProblem(409, "conflict", "the path changed")
        writes: list[str] = []

        def settles(path: str) -> None:
            writes.append(path)
            if len(writes) == 3:
                fake.refusal = None

        fake.on_write = settles

        # Its wait never passes: the clock stands still.
        with clock_by_hand(refusal_waits):
            _write_back(_service(container, supervise)[0], run.id)

        assert writes == [PATH] * 3
        text = fake.file_text(ENV, PATH)
        assert text is not None and "answer: The hill" in text
        assert _document(session, item).written_back_at is not None
        assert _servers(session, run.id) == []

    def test_the_documents_wait_side_by_side_not_one_after_another(
        self,
        session: DbSession,
        container: ServiceContainer,
        supervise: Supervise,
        project: Project,
        person: User,
        watched: tuple[_WriteWatched, models.Session],
    ) -> None:
        fake, run = watched
        decision = _registered(session, container, project, run)
        survey = _registered(session, container, project, run, REVIEW, OTHER)
        _answer(session, container, decision, person, "The hill")
        container.record_service().reviewed(survey, person)
        fake.refusal = OWN

        _write_back(_service(container, supervise)[0], run.id)

        # Each round makes both: their waits start in the first, and pass in
        # the last.
        writes = _writes(fake)
        rounds = len(writes) // 2
        assert rounds > 1
        assert writes == [_write_of(PATH), _write_of(OTHER)] * rounds
        assert _servers(session, run.id) == [
            (None, _refused(decision, PATH, OWN_REASON)),
            (None, _refused(survey, OTHER, OWN_REASON)),
        ]

    def test_a_close_during_its_wait_owes_the_write_afresh_with_a_wait_of_its_own(
        self,
        session: DbSession,
        container: ServiceContainer,
        supervise: Supervise,
        project: Project,
        person: User,
        watched: tuple[_WriteWatched, models.Session],
    ) -> None:
        fake, run = watched
        item = _registered(session, container, project, run)
        _kept_open(session, container, project, run)
        _answer(session, container, item, person, "The hill")
        fake.refusal = OWN

        def between(waits: int) -> None:
            if waits == 1:
                container.record_service().undo(item)
                _answer(session, container, item, person, "The lake")
            else:
                raise _Stopped

        with (
            listening(WRITE_BACK_LOGGER) as log,
            pytest.raises(_Stopped),
        ):
            _write_back(_service(container, supervise)[0], run.id, between)

        assert (
            len(log.matching(rf"Write-back of document {PATH} .* made again for .*"))
            == 2
        )
        assert _servers(session, run.id) == []


def _committed_rows(
    app: Flask, fake: ServedFakeController, *, kept_open: bool = False
) -> tuple[uuid.UUID, uuid.UUID, uuid.UUID, uuid.UUID]:
    """A project, a work item's Session in the fake's environment whose run
    ended, and the document it registered there, read, committed, with
    another left open when `kept_open` (`_kept_open`): their ids and the
    person's."""
    fake.add_environment(ENV, status="running")
    fake.put_file(ENV, PATH, DECISION.encode())
    container = app.container
    with scoped_session(container) as db:
        person = User(
            kind_code=UserKind.PERSON,
            subject="subject-ada",
            handle="ada",
            name="Ada Example",
            avatar_slot=1,
        )
        db.add(person)
        db.flush()
        project = Project(created_by_user_id=person.id)
        db.add(project)
        db.flush()
        run = _run(db, container, project)
        item = _registered(db, container, project, run)
        if kept_open:
            _kept_open(db, container, project, run)
        return project.id, run.id, item.id, person.id


def _close_committed(
    container: ServiceContainer, item_id: uuid.UUID, person_id: uuid.UUID, answer: str
) -> None:
    """The person's answer that closes the document, committed."""
    with scoped_session(container) as db:
        _answer(
            db,
            container,
            db.get_one(Item, item_id),
            db.get_one(User, person_id),
            answer,
        )


def _undo_committed(container: ServiceContainer, item_id: uuid.UUID) -> None:
    with scoped_session(container) as db:
        container.record_service().undo(db.get_one(Item, item_id))


def _file_and_stamp(
    container: ServiceContainer, fake: ServedFakeController, item_id: uuid.UUID
) -> tuple[str | None, str | None, bool]:
    """The file's text, the record's, and whether it was written back."""
    with scoped_session(container) as db:
        document = db.get_one(Document, item_id)
        return (
            fake.file_text(ENV, PATH),
            document.published_text,
            document.written_back_at is not None,
        )


class TestWriteBackServiceLoop:
    @pytest.fixture
    def loop_log(self) -> Iterator[LogWaiter]:
        with listening(SUPERVISOR_LOGGER, WRITE_BACK_LOGGER) as waiter:
            yield waiter

    def test_a_close_writes_its_document_back_once_it_commits(
        self,
        committed_app: Flask,
        committed_controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        supervise: Supervise,
        loop_log: LogWaiter,
    ) -> None:
        container = committed_app.container
        _, run_id, item_id, person_id = _committed_rows(committed_app, fake_controller)
        _, coordinator = _service(container, supervise, container.engine_bus())
        coordinator.fire_startup()

        _close_committed(container, item_id, person_id, "The hill")

        loop_log.wait_for(rf"Loop {WRITE_BACK_JOB}:{run_id} ended")
        file, record, written = _file_and_stamp(container, fake_controller, item_id)
        assert file == record
        assert written

    def test_a_write_back_waits_the_outage_out(
        self,
        committed_app: Flask,
        committed_controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        supervise: Supervise,
        loop_log: LogWaiter,
    ) -> None:
        container = committed_app.container
        _, run_id, item_id, person_id = _committed_rows(committed_app, fake_controller)
        _, coordinator = _service(container, supervise, container.engine_bus())
        coordinator.fire_startup()
        fake_controller.outage()

        _close_committed(container, item_id, person_id, "The hill")

        loop_log.wait_for(
            rf"Loop {WRITE_BACK_JOB}:{run_id} raised; restarting in .*", 2
        )
        assert not _file_and_stamp(container, fake_controller, item_id)[2]
        fake_controller.outage(on=False)
        loop_log.wait_for(rf"Loop {WRITE_BACK_JOB}:{run_id} ended")
        file, record, written = _file_and_stamp(container, fake_controller, item_id)
        assert file == record
        assert written

    def test_a_refusal_of_the_controllers_own_is_refused_once_its_wait_has_passed_with_no_restart(
        self,
        committed_app: Flask,
        supervise: Supervise,
        loop_log: LogWaiter,
    ) -> None:
        container = committed_app.container
        fake = _WriteWatched(keepalive_seconds=0.2)
        try:
            client_of(container, fake)
            _, run_id, item_id, person_id = _committed_rows(committed_app, fake)
            _, coordinator = _service(container, supervise, container.engine_bus())
            coordinator.fire_startup()
            fake.refusal = OWN

            _close_committed(container, item_id, person_id, "The hill")

            loop_log.wait_for(
                rf"Write-back of document {PATH} of session {run_id} refused:"
                f" {OWN_REASON}"
            )
            loop_log.wait_for(rf"Loop {WRITE_BACK_JOB}:{run_id} ended")
            assert loop_log.matching(r".* raised; restarting .*") == []
            with scoped_session(container) as db:
                assert db.get_one(Document, item_id).write_back_refused_at is not None
                assert _servers(db, run_id) == [
                    (None, _refused(db.get_one(Item, item_id), PATH, OWN_REASON))
                ]
        finally:
            fake.close()

    def test_startup_makes_the_write_backs_owed_from_the_rows(
        self,
        committed_app: Flask,
        committed_controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        supervise: Supervise,
        loop_log: LogWaiter,
    ) -> None:
        container = committed_app.container
        project_id, run_id, item_id, person_id = _committed_rows(
            committed_app, fake_controller
        )
        with scoped_session(container) as db:
            # A second run's document, still open: it owes nothing.
            other = _run(db, container, db.get_one(Project, project_id))
            open_item = _registered(
                db, container, db.get_one(Project, project_id), other, path=OTHER
            )
            other_id, open_id = other.id, open_item.id
        # The close committed, and the process stopped before its write.
        _close_committed(container, item_id, person_id, "The hill")
        _, coordinator = _service(container, supervise)

        coordinator.fire_startup()

        loop_log.wait_for(rf"Loop {WRITE_BACK_JOB}:{run_id} ended")
        file, record, written = _file_and_stamp(container, fake_controller, item_id)
        assert file == record
        assert written
        assert loop_log.matching(rf".*{other_id}.*") == []
        with scoped_session(container) as db:
            assert db.get_one(Document, open_id).written_back_at is None

    def test_an_undo_during_the_write_leaves_the_document_open_and_owing_nothing(
        self,
        committed_app: Flask,
        supervise: Supervise,
        loop_log: LogWaiter,
    ) -> None:
        container = committed_app.container
        fake = _WriteWatched(keepalive_seconds=0.2)
        try:
            client_of(container, fake)
            _, run_id, item_id, person_id = _committed_rows(
                committed_app, fake, kept_open=True
            )
            write_backs, _ = _service(container, supervise)
            _close_committed(container, item_id, person_id, "The hill")

            def undo(path: str) -> None:
                fake.on_write = None
                _undo_committed(container, item_id)

            fake.on_write = undo

            _write_back(write_backs, run_id)

            loop_log.wait_for(
                rf"Document {PATH} of session {run_id} no longer owes the text"
                " written"
            )
            with scoped_session(container) as db:
                document = db.get_one(Document, item_id)
                assert db.get_one(Item, item_id).done_at is None
                assert document.written_back_at is None
            assert len(_writes(fake)) == 1
        finally:
            fake.close()

    def test_a_text_closed_again_during_the_write_is_written_again(
        self,
        committed_app: Flask,
        supervise: Supervise,
        loop_log: LogWaiter,
    ) -> None:
        container = committed_app.container
        fake = _WriteWatched(keepalive_seconds=0.2)
        try:
            client_of(container, fake)
            _, run_id, item_id, person_id = _committed_rows(
                committed_app, fake, kept_open=True
            )
            write_backs, _ = _service(container, supervise)
            _close_committed(container, item_id, person_id, "The hill")

            def answered_again(path: str) -> None:
                fake.on_write = None
                _undo_committed(container, item_id)
                _close_committed(container, item_id, person_id, "The lake")

            fake.on_write = answered_again

            _write_back(write_backs, run_id)

            file, record, written = _file_and_stamp(container, fake, item_id)
            assert file is not None and "answer: The lake" in file
            assert file == record
            assert written
            assert len(_writes(fake)) == 2
        finally:
            fake.close()

    def test_a_write_back_takes_the_projects_row_before_the_sessions(
        self,
        committed_app: Flask,
        committed_controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        supervise: Supervise,
    ) -> None:
        # The start's lock order (P-45): the Project's row, then the
        # Session's, then the Document's.
        container = committed_app.container
        project_id, run_id, item_id, person_id = _committed_rows(
            committed_app, fake_controller
        )
        write_backs, _ = _service(container, supervise)
        _close_committed(container, item_id, person_id, "The hill")
        with committed_app.app_context():
            engine = extensions.db.engine

        with engine.connect() as holder:
            holder.execute(
                sql("SELECT id FROM projects WHERE id = :id FOR KEY SHARE"),
                {"id": project_id},
            )
            outcome = in_thread(lambda: _write_back(write_backs, run_id))
            wait_until(lambda: lock_waits(container) == 1, "the take waits")
            with engine.connect() as other:
                other.execute(
                    sql("SELECT id FROM sessions WHERE id = :id FOR UPDATE NOWAIT"),
                    {"id": run_id},
                )
                other.rollback()
            assert not _file_and_stamp(container, fake_controller, item_id)[2]
            holder.rollback()

        outcome.result()
        assert _file_and_stamp(container, fake_controller, item_id)[2]
