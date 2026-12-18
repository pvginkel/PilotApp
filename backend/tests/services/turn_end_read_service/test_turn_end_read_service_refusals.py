"""The turn-end read's refusals: a read the controller refuses for a reason of its own made again,
and failed once its wait has passed (slice 030 V09, slice 046 V02); then the job after the
worker's turn (design 3 D2; slice 025 V12). The loop's tests run the read on a database of its
own, as the supervisor does."""

import time
import uuid
from collections.abc import Callable, Iterator
from datetime import UTC, datetime
from urllib.parse import quote

import pytest
from flask import Flask
from sqlalchemy import text as sql
from sqlalchemy.orm import Session as DbSession
from werkzeug.wrappers import Request, Response

from app import extensions, models
from app.database import scoped_session
from app.engine.documents import awaits_read
from app.models import Document, Item, Project, User
from app.models.reference import ProjectState, SessionState, UserKind
from app.services.container import ServiceContainer
from app.services.controller_client import ControllerClient
from app.services.controller_outage import ControllerOutage
from app.services.controller_shapes import ControllerUnreachable
from app.services.fake_controller_records import FakeControllerProblem
from app.services.turn_end_read_service import TurnEndReadService
from tests.services.turn_end_read_service.support import (
    ENV,
    OTHER,
    PATH,
    SURVEY,
    TEXT,
    WAIT,
    _document,
    _end,
    _failed,
    _file_reads,
    _jobs_after,
    _place,
    _read,
    _register,
    _run,
    _servers,
    _service,
)
from tests.support.environments import store_environment
from tests.support.fake_controller import ServedFakeController, client_of
from tests.support.locks import in_thread, lock_waits
from tests.support.supervisor import LogWaiter, Supervise, listening, wait_until

pytestmark = pytest.mark.usefixtures("store")


SUPERVISOR_LOGGER = "app.services.supervisor"


READ_LOGGER = "app.services.turn_end_read_service"


LINK_LOOP = FakeControllerProblem(409, "conflict", "too many levels of links")


LINK_LOOP_REASON = "the controller answered 409 conflict: too many levels of links"


def _read_of(path: str) -> str:
    return f"GET /environments/{ENV}/file?path={quote(path, safe='')}"


class _ReadWatched(ServedFakeController):
    """The fake, calling `on_read` with the path before it answers a read,
    and answering a `502` page an ingress writes instead while `unanswered`,
    else `refusal` while it is set."""

    def __init__(self, keepalive_seconds: float) -> None:
        super().__init__(keepalive_seconds)
        self.on_read: Callable[[str], None] | None = None
        self.unanswered = False
        self.refusal: FakeControllerProblem | None = None

    def _read_file(self, request: Request, env_id: str) -> Response:
        if self.on_read is not None:
            self.on_read(request.args["path"])
        if self.unanswered:
            return Response("Bad Gateway", status=502, content_type="text/html")
        if self.refusal is not None:
            raise self.refusal
        return super()._read_file(request, env_id)


def _unanswering(fake: _ReadWatched, unanswered: str) -> Callable[[str], None]:
    """An `on_read` that has the fake leave the read of `unanswered`, and
    every read after it, unanswered."""

    def on_read(path: str) -> None:
        if path == unanswered:
            fake.unanswered = True

    return on_read


@pytest.fixture
def watched(
    session: DbSession,
    container: ServiceContainer,
    controller_outage: ControllerOutage,
    project: Project,
) -> Iterator[tuple[_ReadWatched, models.Session]]:
    """The fake as `_ReadWatched`, holding the document's file, and a work
    item's Session in its environment; the client's outage the test's own."""
    fake = _ReadWatched(keepalive_seconds=0.2)
    client_of(container, fake)
    fake.add_environment(ENV, status="running")
    fake.put_file(ENV, PATH, TEXT.encode())
    try:
        yield fake, _run(session, container, project)
    finally:
        fake.close()


class TestTurnEndReadServiceRefusals:
    def test_a_file_that_is_not_regular_fails_the_read(
        self,
        session: DbSession,
        container: ServiceContainer,
        supervise: Supervise,
        project: Project,
        watched: tuple[_ReadWatched, models.Session],
    ) -> None:
        fake, run = watched
        item = _register(container, project, run)
        _end(session, container, run)
        fake.refusal = FakeControllerProblem(409, "not-a-file", "a FIFO")

        _read(_service(container, supervise)[0], run.id)

        assert _file_reads(fake) == [_read_of(PATH)]
        assert _servers(session, run.id) == [
            (
                None,
                _failed(item, PATH, "the controller answered 409 not-a-file: a FIFO"),
            )
        ]
        assert _document(session, item).read_failed_at is not None

    def test_a_conflict_is_made_again_then_fails_the_read_once_its_wait_has_passed(
        self,
        session: DbSession,
        container: ServiceContainer,
        supervise: Supervise,
        project: Project,
        watched: tuple[_ReadWatched, models.Session],
    ) -> None:
        fake, run = watched
        item = _register(container, project, run)
        _end(session, container, run)
        fake.refusal = LINK_LOOP
        began = time.perf_counter()

        _read(_service(container, supervise)[0], run.id)

        assert time.perf_counter() - began >= WAIT
        reads = _file_reads(fake)
        # Made again at least once; how many rounds fit in WAIT is the machine's.
        assert len(reads) >= 2
        assert set(reads) == {_read_of(PATH)}
        assert _servers(session, run.id) == [
            (None, _failed(item, PATH, LINK_LOOP_REASON))
        ]
        document = _document(session, item)
        assert document.read_failed_at is not None
        assert not awaits_read(item, document)
        # The run's last read settled: the job after its turn is placed.
        assert len(_jobs_after(session, run)) == 1

    @pytest.mark.parametrize(
        "refusal",
        [
            FakeControllerProblem(409, "conflict", "the path changed"),
            FakeControllerProblem(503, "environment-unreadable", "not read"),
            FakeControllerProblem(500, "something", "its own"),
        ],
        ids=["conflict", "unreadable", "its-own"],
    )
    def test_a_refusal_of_its_own_that_settles_within_its_wait_is_read(
        self,
        session: DbSession,
        container: ServiceContainer,
        supervise: Supervise,
        project: Project,
        watched: tuple[_ReadWatched, models.Session],
        refusal: FakeControllerProblem,
    ) -> None:
        fake, run = watched
        item = _register(container, project, run)
        _end(session, container, run)
        fake.refusal = refusal
        reads: list[str] = []

        def settles(path: str) -> None:
            reads.append(path)
            if len(reads) == 3:
                fake.refusal = None

        fake.on_read = settles

        _read(_service(container, supervise, wait=5.0)[0], run.id)

        assert reads == [PATH] * 3
        document = _document(session, item)
        assert document.published_text == TEXT
        assert document.read_failed_at is None
        assert _servers(session, run.id) == []

    def test_the_runs_reads_wait_side_by_side_not_one_after_another(
        self,
        session: DbSession,
        container: ServiceContainer,
        supervise: Supervise,
        project: Project,
        watched: tuple[_ReadWatched, models.Session],
    ) -> None:
        fake, run = watched
        first = _register(container, project, run)
        second = _register(container, project, run, OTHER)
        _end(session, container, run)
        fake.refusal = LINK_LOOP

        _read(_service(container, supervise)[0], run.id)

        reads = _file_reads(fake)
        rounds = len(reads) // 2
        assert rounds > 1
        assert reads == [_read_of(PATH), _read_of(OTHER)] * rounds
        assert _servers(session, run.id) == [
            (None, _failed(first, PATH, LINK_LOOP_REASON)),
            (None, _failed(second, OTHER, LINK_LOOP_REASON)),
        ]

    @pytest.mark.parametrize(
        ("status", "problem"),
        [
            (401, "unauthenticated"),
            (422, "invalid"),
            (500, "something"),
            (409, "a-type-pilot-does-not-know"),
        ],
        ids=["unauthenticated", "invalid", "its-own", "unknown"],
    )
    def test_a_refusal_of_the_controllers_own_is_made_again_then_fails_the_read(
        self,
        session: DbSession,
        container: ServiceContainer,
        supervise: Supervise,
        project: Project,
        watched: tuple[_ReadWatched, models.Session],
        status: int,
        problem: str,
    ) -> None:
        fake, run = watched
        item = _register(container, project, run)
        _end(session, container, run)
        fake.refusal = FakeControllerProblem(status, problem, "its own")
        began = time.perf_counter()

        _read(_service(container, supervise)[0], run.id)

        assert time.perf_counter() - began >= WAIT
        reads = _file_reads(fake)
        assert len(reads) >= 2
        assert set(reads) == {_read_of(PATH)}
        assert _servers(session, run.id) == [
            (
                None,
                _failed(
                    item, PATH, f"the controller answered {status} {problem}: its own"
                ),
            )
        ]
        document = _document(session, item)
        assert document.read_failed_at is not None
        assert not awaits_read(item, document)
        assert len(_jobs_after(session, run)) == 1


class TestTurnEndReadServiceJob:
    """The job after the worker's turn, placed in the transaction that
    settles the last document the run registered (design 3 D2; V12)."""

    def test_it_is_placed_with_the_runs_last_read_and_not_before(
        self,
        session: DbSession,
        container: ServiceContainer,
        supervise: Supervise,
        project: Project,
        watched: tuple[_ReadWatched, models.Session],
    ) -> None:
        fake, run = watched
        fake.put_file(ENV, OTHER, SURVEY.encode())
        first = _register(container, project, run)
        second = _register(container, project, run, OTHER)
        _end(session, container, run)
        reads = _service(container, supervise)[0]

        fake.on_read = _unanswering(fake, OTHER)
        with pytest.raises(ControllerUnreachable):
            _read(reads, run.id)

        assert _document(session, first).published_text == TEXT
        assert _jobs_after(session, run) == []

        fake.on_read, fake.unanswered = None, False
        _read(reads, run.id)
        _read(reads, run.id)

        places = [
            _place(item, _document(session, item).path) for item in (first, second)
        ]
        assert _jobs_after(session, run) == [f"Pre-ruling {places[0]} and {places[1]}"]

    def test_a_failed_read_settles_its_document_as_a_published_one_does(
        self,
        session: DbSession,
        container: ServiceContainer,
        reads: TurnEndReadService,
        fake_controller: ServedFakeController,
        project: Project,
        run: models.Session,
    ) -> None:
        fake_controller.remove_file(ENV, PATH)
        item = _register(container, project, run)
        _end(session, container, run)

        _read(reads, run.id)

        assert _document(session, item).read_failed_at is not None
        assert _jobs_after(session, run) == [
            f"Pre-ruling {_place(item, _document(session, item).path)}"
        ]

    @pytest.mark.parametrize("closed", ["finished", "archived"])
    def test_a_project_finished_or_archived_meanwhile_gets_none(
        self,
        session: DbSession,
        container: ServiceContainer,
        reads: TurnEndReadService,
        project: Project,
        run: models.Session,
        closed: str,
    ) -> None:
        item = _register(container, project, run)
        _end(session, container, run)
        if closed == "finished":
            project.slug, project.state_code = "camp", ProjectState.FINISHED
        else:
            project.archived = True
        session.flush()

        _read(reads, run.id)

        assert _document(session, item).published_text == TEXT
        assert _jobs_after(session, run) == []


def _committed_rows(app: Flask, fake: ServedFakeController) -> tuple[uuid.UUID, ...]:
    """A project, a work item's Session in the fake's environment and the
    document it registered there, its file written, committed: their ids."""
    fake.add_environment(ENV, status="running")
    fake.put_file(ENV, PATH, TEXT.encode())
    container = app.container
    with scoped_session(container) as db:
        store_environment(db)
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
        item = _register(container, project, run)
        return project.id, run.id, item.id, person.id


def _end_committed(
    container: ServiceContainer, reads: TurnEndReadService, run_id: uuid.UUID
) -> None:
    """The run's end committed, as the relay's: its reads requested with it."""
    with scoped_session(container) as db:
        run = db.get_one(models.Session, run_id)
        _end(db, container, run)
        reads.run_ended(db, run)


def _published(container: ServiceContainer, item_id: uuid.UUID) -> str | None:
    with scoped_session(container) as db:
        return db.get_one(Document, item_id).published_text


class TestTurnEndReadServiceLoop:
    @pytest.fixture
    def loop_log(self) -> Iterator[LogWaiter]:
        with listening(SUPERVISOR_LOGGER, READ_LOGGER) as waiter:
            yield waiter

    def test_the_end_of_a_run_reads_its_documents_once_it_commits(
        self,
        committed_app: Flask,
        committed_controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        supervise: Supervise,
        loop_log: LogWaiter,
    ) -> None:
        container = committed_app.container
        _, run_id, item_id, _ = _committed_rows(committed_app, fake_controller)
        reads, coordinator = _service(container, supervise)
        coordinator.fire_startup()

        _end_committed(container, reads, run_id)

        loop_log.wait_for(rf"Loop read:{run_id} ended")
        assert _published(container, item_id) == TEXT

    def test_a_read_waits_the_outage_out(
        self,
        committed_app: Flask,
        committed_controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        supervise: Supervise,
        loop_log: LogWaiter,
    ) -> None:
        container = committed_app.container
        _, run_id, item_id, _ = _committed_rows(committed_app, fake_controller)
        reads, coordinator = _service(container, supervise)
        coordinator.fire_startup()
        fake_controller.outage()

        _end_committed(container, reads, run_id)

        loop_log.wait_for(rf"Loop read:{run_id} raised; restarting in .*", 2)
        assert _published(container, item_id) is None
        fake_controller.outage(on=False)
        loop_log.wait_for(rf"Loop read:{run_id} ended")
        assert _published(container, item_id) == TEXT

    def test_startup_makes_the_reads_owed_from_the_rows(
        self,
        committed_app: Flask,
        committed_controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        supervise: Supervise,
        loop_log: LogWaiter,
    ) -> None:
        container = committed_app.container
        project_id, run_id, item_id, _ = _committed_rows(committed_app, fake_controller)
        with scoped_session(container) as db:
            # A second run, stopped under its turn: it owes nothing yet.
            stopped = _run(db, container, db.get_one(Project, project_id))
            stopped.state_code = SessionState.STOPPED
            waiting = _register(container, db.get_one(Project, project_id), stopped)
            # The first's end committed, and the process stopped before its
            # read.
            _end(db, container, db.get_one(models.Session, run_id))
            stopped_id, waiting_id = stopped.id, waiting.id
        _, coordinator = _service(container, supervise)

        coordinator.fire_startup()

        loop_log.wait_for(rf"Loop read:{run_id} ended")
        assert _published(container, item_id) == TEXT
        assert loop_log.matching(rf".*{stopped_id}.*") == []
        with scoped_session(container) as db:
            assert awaits_read(
                db.get_one(Item, waiting_id), db.get_one(Document, waiting_id)
            )
            assert len(_jobs_after(db, db.get_one(models.Session, run_id))) == 1
            assert _jobs_after(db, db.get_one(models.Session, stopped_id)) == []

    def test_a_restart_in_the_middle_of_the_reads_places_the_job_once(
        self,
        committed_app: Flask,
        supervise: Supervise,
        loop_log: LogWaiter,
    ) -> None:
        container = committed_app.container
        fake = _ReadWatched(keepalive_seconds=0.2)
        try:
            client_of(container, fake)
            project_id, run_id, item_id, _ = _committed_rows(committed_app, fake)
            fake.put_file(ENV, OTHER, SURVEY.encode())
            with scoped_session(container) as db:
                run = db.get_one(models.Session, run_id)
                other_id = _register(
                    container, db.get_one(Project, project_id), run, OTHER
                ).id
                _end(db, container, run)
            fake.on_read = _unanswering(fake, OTHER)
            with pytest.raises(ControllerUnreachable):
                # The process stops after the first read committed.
                _read(_service(container, supervise)[0], run_id)
            assert _published(container, item_id) == TEXT
            fake.on_read, fake.unanswered = None, False
            reads, coordinator = _service(container, supervise)

            coordinator.fire_startup()

            loop_log.wait_for(rf"Loop read:{run_id} ended")
            _read(reads, run_id)
        finally:
            fake.close()

        assert _published(container, other_id) == SURVEY
        with scoped_session(container) as db:
            assert len(_jobs_after(db, db.get_one(models.Session, run_id))) == 1

    def test_a_document_finish_closed_during_its_read_is_left_as_finish_closed_it(
        self,
        committed_app: Flask,
        supervise: Supervise,
        loop_log: LogWaiter,
    ) -> None:
        container = committed_app.container
        fake = _ReadWatched(keepalive_seconds=0.2)
        try:
            client_of(container, fake)
            project_id, run_id, item_id, person_id = _committed_rows(
                committed_app, fake
            )

            def finish(path: str) -> None:
                with scoped_session(container) as db:
                    container.record_service().close_unanswered(
                        db.get_one(Project, project_id),
                        db.get_one(User, person_id),
                        datetime.now(UTC),
                    )

            fake.on_read = finish
            reads, _ = _service(container, supervise)
            with scoped_session(container) as db:
                _end(db, container, db.get_one(models.Session, run_id))

            _read(reads, run_id)
        finally:
            fake.close()

        loop_log.wait_for(rf"Document {PATH} of session {run_id} no longer awaits.*")
        with scoped_session(container) as db:
            document = db.get_one(Document, item_id)
            assert (document.published_text, document.read_failed_at) == (None, None)
            assert db.get_one(Item, item_id).done_cause_code == "finished"
            assert _servers(db, run_id) == []

    def test_a_read_takes_the_projects_row_before_the_sessions(
        self,
        committed_app: Flask,
        committed_controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        supervise: Supervise,
    ) -> None:
        # The start's lock order (P-45): the Project's row, then the
        # Session's, then the Document's.
        container = committed_app.container
        project_id, run_id, item_id, _ = _committed_rows(committed_app, fake_controller)
        reads, _ = _service(container, supervise)
        with scoped_session(container) as db:
            _end(db, container, db.get_one(models.Session, run_id))
        with committed_app.app_context():
            engine = extensions.db.engine

        with engine.connect() as holder:
            holder.execute(
                sql("SELECT id FROM projects WHERE id = :id FOR KEY SHARE"),
                {"id": project_id},
            )
            outcome = in_thread(lambda: _read(reads, run_id))
            wait_until(lambda: lock_waits(container) == 1, "the read waits")
            with engine.connect() as other:
                other.execute(
                    sql("SELECT id FROM sessions WHERE id = :id FOR UPDATE NOWAIT"),
                    {"id": run_id},
                )
                other.rollback()
            assert _published(container, item_id) is None
            holder.rollback()

        outcome.result()
        assert _published(container, item_id) == TEXT
