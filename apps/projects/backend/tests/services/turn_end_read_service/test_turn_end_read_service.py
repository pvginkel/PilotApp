"""The turn-end read (TD §4.4; F65.1, F89; ruling D1; design 2 §8; V07, V08,
V24): the documents a work item's run registered, read through the fake
controller once the run ends, and published as written or their read failed;
then the job after the worker's turn (design 3 D2; slice 025 V12); a read
the controller refuses for a reason of its own made again, and failed once
its wait has passed (slice 030 V09, slice 046 V02).

The read's run is called on the test's session as its loop calls it; the
loop's tests run it on a database of its own, as the supervisor does."""

import time
from collections.abc import Callable
from datetime import UTC, datetime
from urllib.parse import quote

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app import models
from app.engine.documents import awaits_read
from app.models import Block, DocumentVersion, Item, Project, Turn, User
from app.models.reference import SessionState, TurnCause, VersionCause
from app.services.container import ServiceContainer
from app.services.controller_outage import ControllerOutage
from app.services.controller_problems import ControllerUnreachable
from app.services.controller_transport import FILE_SIZE_CAP
from app.services.job_service import NEXT_TITLE
from app.services.turn_end_read_service import TurnEndReadService
from app.utils import after_commit as after_commit_module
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
    _job_after,
    _jobs_after,
    _pass_ends,
    _place,
    _read,
    _register,
    _servers,
)
from tests.support.agents import no_answer, unanswered
from tests.support.debriefs import give_debrief
from tests.support.fake_controller import ServedFakeController

pytestmark = pytest.mark.usefixtures("store")


UNREADABLE_REASON = (
    f"the controller answered 503 environment-unreadable: environment {ENV!r}"
    " could not be read; the environment is still there but the controller"
    " could not read its record; try again"
)


def _versions(db: DbSession, item: Item) -> list[tuple[int, VersionCause, str]]:
    return [
        (version.number, version.cause_code, version.text)
        for version in db.scalars(
            select(DocumentVersion)
            .where(DocumentVersion.document_id == item.id)
            .order_by(DocumentVersion.number)
        )
    ]


class TestTurnEndReadServiceRead:
    def test_each_document_the_run_registered_is_published_as_its_file_reads(
        self,
        session: DbSession,
        container: ServiceContainer,
        reads: TurnEndReadService,
        fake_controller: ServedFakeController,
        project: Project,
        run: models.Session,
    ) -> None:
        fake_controller.put_file(ENV, OTHER, SURVEY.encode())
        first = _register(container, project, run)
        second = _register(container, project, run, OTHER)
        _end(session, container, run)

        _read(reads, run.id)

        assert _file_reads(fake_controller) == [
            f"GET /environments/{ENV}/file?path={quote(PATH, safe='')}",
            f"GET /environments/{ENV}/file?path={quote(OTHER, safe='')}",
        ]
        document = _document(session, first)
        assert document.published_text == TEXT
        assert (first.kind_code, first.title) == ("question", "Two sites for the camp")
        assert _versions(session, first) == [(1, VersionCause.REGISTERED, TEXT)]
        assert session.scalars(
            select(DocumentVersion.session_id).where(
                DocumentVersion.document_id == first.id
            )
        ).all() == [run.id]
        assert not awaits_read(first, document)
        assert _document(session, second).published_text == SURVEY
        assert (second.kind_code, second.title) == ("review", "The survey")
        assert _servers(session, run.id) == []

    def test_a_stopped_environments_file_is_read(
        self,
        session: DbSession,
        container: ServiceContainer,
        reads: TurnEndReadService,
        fake_controller: ServedFakeController,
        project: Project,
        run: models.Session,
    ) -> None:
        # F89: the controller reads the environment's share, never its pod.
        item = _register(container, project, run)
        _end(session, container, run)
        fake_controller.set_status(ENV, "stopped")

        _read(reads, run.id)

        assert _document(session, item).published_text == TEXT

    @pytest.mark.parametrize(
        ("change", "reason"),
        [
            pytest.param(
                lambda fake: fake.remove_file(ENV, PATH),
                "the controller answered 404 not-found",
                id="moved",
            ),
            pytest.param(
                lambda fake: (
                    fake.remove_file(ENV, PATH),
                    fake.put_file(ENV, f"{PATH}/notes.md", b"Notes.\n"),
                ),
                "the controller answered 409 not-a-file",
                id="a-folder-now",
            ),
            pytest.param(
                lambda fake: fake.put_file(ENV, PATH, b"x" * (FILE_SIZE_CAP + 1)),
                "the controller answered 413 file-too-large",
                id="over-the-cap",
            ),
            pytest.param(
                lambda fake: fake.remove_environment(ENV),
                "the controller answered 404 not-found",
                id="its-environment-gone",
            ),
        ],
    )
    def test_a_file_the_controller_refuses_fails_the_read_saying_why(
        self,
        session: DbSession,
        container: ServiceContainer,
        reads: TurnEndReadService,
        fake_controller: ServedFakeController,
        project: Project,
        run: models.Session,
        change: Callable[[ServedFakeController], object],
        reason: str,
    ) -> None:
        item = _register(container, project, run)
        _end(session, container, run)
        change(fake_controller)

        _read(reads, run.id)

        document = _document(session, item)
        assert document.published_text is None
        assert document.read_failed_at is not None
        assert _versions(session, item) == []
        assert not awaits_read(item, document)
        [(turn, payload)] = _servers(session, run.id)
        assert turn is None
        assert isinstance(payload, dict)
        assert payload["reason"].startswith(reason)
        assert payload == _failed(item, PATH, payload["reason"])

    def test_a_path_outside_work_fails_the_read(
        self,
        session: DbSession,
        container: ServiceContainer,
        reads: TurnEndReadService,
        project: Project,
        run: models.Session,
    ) -> None:
        # Registered through the engine: the tool refuses such a path.
        item = _register(container, project, run, "/etc/notes.md")
        _end(session, container, run)

        _read(reads, run.id)

        [(_, payload)] = _servers(session, run.id)
        assert payload == _failed(
            item,
            "/etc/notes.md",
            "the controller answered 403 path-outside-work: the path is outside"
            " the environment's /work; '/etc/notes.md' leaves /work; only absolute"
            " paths under /work are reachable",
        )

    def test_a_text_with_faults_fails_the_read_with_each_and_its_line(
        self,
        session: DbSession,
        container: ServiceContainer,
        reads: TurnEndReadService,
        fake_controller: ServedFakeController,
        project: Project,
        run: models.Session,
    ) -> None:
        item = _register(container, project, run)
        _end(session, container, run)
        broken = "---\nfor: nobody\n---\n\nCamp \xff notes.\n"
        fake_controller.put_file(ENV, PATH, broken.encode("latin-1"))

        _read(reads, run.id)

        assert _document(session, item).published_text is None
        assert _servers(session, run.id) == [
            (
                None,
                _failed(
                    item,
                    PATH,
                    "its text holds faults: line 2: front matter: `for: nobody`"
                    " names no handle; line 5: the file is not UTF-8 text: each"
                    " sequence that is not, and each NUL, is replaced by U+FFFD",
                ),
            )
        ]

    def test_a_failed_read_leaves_the_others_of_the_run_read(
        self,
        session: DbSession,
        container: ServiceContainer,
        reads: TurnEndReadService,
        fake_controller: ServedFakeController,
        project: Project,
        run: models.Session,
    ) -> None:
        fake_controller.put_file(ENV, OTHER, SURVEY.encode())
        gone = _register(container, project, run)
        read = _register(container, project, run, OTHER)
        _end(session, container, run)
        fake_controller.remove_file(ENV, PATH)

        _read(reads, run.id)

        assert _document(session, gone).read_failed_at is not None
        assert _document(session, read).published_text == SURVEY

    def test_a_read_the_controller_does_not_answer_raises_and_reads_nothing(
        self,
        session: DbSession,
        container: ServiceContainer,
        reads: TurnEndReadService,
        fake_controller: ServedFakeController,
        controller_outage: ControllerOutage,
        project: Project,
        run: models.Session,
    ) -> None:
        item = _register(container, project, run)
        _end(session, container, run)
        fake_controller.outage()

        with pytest.raises(ControllerUnreachable):
            _read(reads, run.id)

        assert controller_outage.holds
        assert awaits_read(item, _document(session, item))
        assert _servers(session, run.id) == []

    @no_answer
    def test_a_read_that_agents_does_not_answer_raises_and_is_made_again(
        self,
        session: DbSession,
        container: ServiceContainer,
        reads: TurnEndReadService,
        controller_outage: ControllerOutage,
        project: Project,
        run: models.Session,
        arrived: bool,
    ) -> None:
        item = _register(container, project, run)
        _end(session, container, run)

        with (
            unanswered(container, "read_file", arrived=arrived) as asked,
            pytest.raises(ControllerUnreachable),
        ):
            _read(reads, run.id)

        assert asked == [(ENV, PATH)]
        assert controller_outage.holds
        assert awaits_read(item, _document(session, item))
        assert _servers(session, run.id) == []
        # The loop's run after the one that raised.
        _read(reads, run.id)
        document = _document(session, item)
        assert not awaits_read(item, document)
        assert document.read_failed_at is None

    def test_an_environment_the_controller_cannot_read_is_made_again_then_fails_the_read(
        self,
        session: DbSession,
        container: ServiceContainer,
        reads: TurnEndReadService,
        fake_controller: ServedFakeController,
        project: Project,
        run: models.Session,
    ) -> None:
        item = _register(container, project, run)
        _end(session, container, run)
        fake_controller.unreadable(ENV)
        began = time.perf_counter()

        _read(reads, run.id)

        assert time.perf_counter() - began >= WAIT
        assert len(_file_reads(fake_controller)) >= 2
        assert _servers(session, run.id) == [
            (None, _failed(item, PATH, UNREADABLE_REASON))
        ]
        assert _document(session, item).read_failed_at is not None
        # The run's last read settled: the job after its turn is placed.
        assert len(_jobs_after(session, run)) == 1

    @pytest.mark.parametrize(
        "state", [SessionState.RUNNING, SessionState.STOPPED, SessionState.FAILED]
    )
    def test_a_run_that_has_not_ended_well_reads_nothing(
        self,
        session: DbSession,
        container: ServiceContainer,
        reads: TurnEndReadService,
        fake_controller: ServedFakeController,
        project: Project,
        run: models.Session,
        state: SessionState,
    ) -> None:
        # A stopped or failed run's documents await the end of its Resume's.
        item = _register(container, project, run)
        run.state_code = state
        session.flush()

        _read(reads, run.id)

        assert _file_reads(fake_controller) == []
        assert awaits_read(item, _document(session, item))

    def test_a_document_finish_closed_is_not_read(
        self,
        session: DbSession,
        container: ServiceContainer,
        reads: TurnEndReadService,
        fake_controller: ServedFakeController,
        project: Project,
        person: User,
        run: models.Session,
    ) -> None:
        item = _register(container, project, run)
        _end(session, container, run)
        container.record_service().close_unanswered(project, person, datetime.now(UTC))

        _read(reads, run.id)

        assert _file_reads(fake_controller) == []
        document = _document(session, item)
        assert (document.published_text, document.read_failed_at) == (None, None)
        assert item.done_cause_code == "finished"
        assert _jobs_after(session, run) == []

    def test_a_document_already_read_is_not_read_again(
        self,
        session: DbSession,
        container: ServiceContainer,
        reads: TurnEndReadService,
        fake_controller: ServedFakeController,
        project: Project,
        run: models.Session,
    ) -> None:
        item = _register(container, project, run)
        _end(session, container, run)
        _read(reads, run.id)
        fake_controller.calls.clear()

        _read(reads, run.id)

        assert _file_reads(fake_controller) == []
        assert _versions(session, item) == [(1, VersionCause.REGISTERED, TEXT)]


class TestTurnEndReadServiceRunEnded:
    def test_a_run_that_registered_documents_has_them_read_once_it_commits(
        self,
        session: DbSession,
        container: ServiceContainer,
        reads: TurnEndReadService,
        project: Project,
        run: models.Session,
    ) -> None:
        _register(container, project, run)
        _end(session, container, run)

        reads.run_ended(session, run)

        assert "_ReadStart" in _pending()
        assert _jobs_after(session, run) == []

    def test_a_run_that_registered_none_reads_nothing_and_has_its_job_at_once(
        self,
        session: DbSession,
        container: ServiceContainer,
        reads: TurnEndReadService,
        project: Project,
        run: models.Session,
    ) -> None:
        _end(session, container, run)

        reads.run_ended(session, run)

        assert "_ReadStart" not in _pending()
        assert _jobs_after(session, run) == [NEXT_TITLE]

    def test_the_debriefs_notice_waits_on_the_pass_and_is_placed_at_its_end(
        self,
        session: DbSession,
        container: ServiceContainer,
        reads: TurnEndReadService,
        project: Project,
        run: models.Session,
    ) -> None:
        """F26.12, F26.15, DB 609: neither the turn's end nor the read of
        what it registered places it; the end of the job after the turn
        does, after that job's own item."""
        registered = _register(container, project, run)
        give_debrief(session, run)
        _end(session, container, run)

        reads.run_ended(session, run)

        assert _notices(session, project) == []
        assert awaits_read(registered, _document(session, registered))
        assert _jobs_after(session, run) == []

        _read(reads, run.id)

        job = _job_after(session, run)
        assert _notices(session, project) == []

        _pass_ends(session, container, job)

        [notice] = _notices(session, project)
        assert (job.seq, notice.seq) == (registered.seq + 1, registered.seq + 2)

    def test_a_run_that_registered_none_has_its_notice_at_its_jobs_end(
        self,
        session: DbSession,
        container: ServiceContainer,
        reads: TurnEndReadService,
        project: Project,
        run: models.Session,
    ) -> None:
        give_debrief(session, run)
        _end(session, container, run)

        reads.run_ended(session, run)

        job = _job_after(session, run)
        assert _notices(session, project) == []

        _pass_ends(session, container, job)

        [notice] = _notices(session, project)
        assert notice.seq == job.seq + 1


def _notices(db: DbSession, project: Project) -> list[Item]:
    """The project's debrief's notices."""
    return list(
        db.scalars(
            select(Item).where(
                Item.project_id == project.id, Item.kind_code == "debrief_notice"
            )
        )
    )


def _close(
    db: DbSession,
    container: ServiceContainer,
    project: Project,
    run: models.Session,
    person: User,
    *,
    turn_ended: bool = True,
) -> None:
    """The run stopped under its turn and its work item closed for good by
    `person` (DB 345), its stopped turn ended, as its relay ends it, or still
    in flight."""
    now = datetime.now(UTC)
    turn = Turn(
        session_id=run.id,
        seq=1,
        message="Refine the camp.",
        started_at=now,
        cause_code=TurnCause.BRIEF,
    )
    db.add(turn)
    run.state_code = SessionState.STOPPED
    run.stopped_at = now
    run.stopped_by_user_id = person.id
    if turn_ended:
        turn.ended_at = now
        run.turn_ended_at = now
    db.flush()
    container.record_service().close_work(
        project, run.id, person, "close Refining the camp"
    )
    db.flush()


class TestTurnEndReadServiceRunClosed:
    """A stopped run's documents, read at its work item's close for good (DB
    349)."""

    def test_a_closed_runs_documents_are_read_once_the_close_commits(
        self,
        session: DbSession,
        container: ServiceContainer,
        reads: TurnEndReadService,
        project: Project,
        person: User,
        run: models.Session,
    ) -> None:
        _register(container, project, run)
        _close(session, container, project, run, person)

        reads.run_closed(session, run)

        assert "_ReadStart" in _pending()

    def test_one_whose_stopped_turn_is_still_ending_reads_nothing_yet(
        self,
        session: DbSession,
        container: ServiceContainer,
        reads: TurnEndReadService,
        fake_controller: ServedFakeController,
        project: Project,
        person: User,
        run: models.Session,
    ) -> None:
        item = _register(container, project, run)
        _close(session, container, project, run, person, turn_ended=False)

        reads.run_closed(session, run)
        _read(reads, run.id)

        assert "_ReadStart" not in _pending()
        assert _file_reads(fake_controller) == []
        assert awaits_read(item, _document(session, item))

        # Its relay ends the stopped turn, and tells the reads.
        run.turn_ended_at = datetime.now(UTC)
        reads.run_closed(session, run)

        assert "_ReadStart" in _pending()

    def test_a_stopped_run_still_open_reads_nothing(
        self,
        session: DbSession,
        container: ServiceContainer,
        reads: TurnEndReadService,
        project: Project,
        run: models.Session,
    ) -> None:
        _register(container, project, run)
        run.state_code = SessionState.STOPPED
        run.turn_ended_at = datetime.now(UTC)
        session.flush()

        reads.run_closed(session, run)

        assert "_ReadStart" not in _pending()

    def test_a_closed_run_that_registered_none_reads_nothing_and_gets_no_job(
        self,
        session: DbSession,
        container: ServiceContainer,
        reads: TurnEndReadService,
        project: Project,
        person: User,
        run: models.Session,
    ) -> None:
        _close(session, container, project, run, person)

        reads.run_closed(session, run)

        assert "_ReadStart" not in _pending()
        assert _jobs_after(session, run) == []

    def test_its_documents_are_published_as_their_files_read_and_no_job_follows(
        self,
        session: DbSession,
        container: ServiceContainer,
        reads: TurnEndReadService,
        fake_controller: ServedFakeController,
        project: Project,
        person: User,
        run: models.Session,
    ) -> None:
        """Read, a document is the person's: open, with its text. The run did
        not end its turn, so no pass follows the read (DB 348, 349)."""
        fake_controller.put_file(ENV, OTHER, SURVEY.encode())
        first = _register(container, project, run)
        second = _register(container, project, run, OTHER)
        _close(session, container, project, run, person)

        _read(reads, run.id)

        assert _document(session, first).published_text == TEXT
        assert _document(session, second).published_text == SURVEY
        assert (first.done_at, second.done_at) == (None, None)
        assert not awaits_read(first, _document(session, first))
        assert _jobs_after(session, run) == []

    def test_a_file_the_controller_refuses_fails_its_read_and_no_job_follows(
        self,
        session: DbSession,
        container: ServiceContainer,
        reads: TurnEndReadService,
        fake_controller: ServedFakeController,
        project: Project,
        person: User,
        run: models.Session,
    ) -> None:
        item = _register(container, project, run, OTHER)
        _close(session, container, project, run, person)

        _read(reads, run.id)

        document = _document(session, item)
        assert document.published_text is None and document.read_failed_at is not None
        assert _jobs_after(session, run) == []

    def test_the_last_read_hands_the_earlier_documents_asks_at_that_read(
        self,
        session: DbSession,
        container: ServiceContainer,
        reads: TurnEndReadService,
        project: Project,
        person: User,
        run: models.Session,
    ) -> None:
        """Read first, a document's question is Pilot's while another of the
        run awaits its read; the last read, which no job follows, leaves it
        the person's, handed at that read."""
        first = _register(container, project, run)
        _register(container, project, run, OTHER)
        _close(session, container, project, run, person)
        before = datetime.now(UTC)

        _read(reads, run.id)

        (block,) = session.scalars(
            select(Block)
            .where(Block.document_id == first.id)
            .execution_options(populate_existing=True)
        )
        assert block.handed_at is not None and block.handed_at >= before


class TestTurnEndReadServiceRunClosedWaiting:
    """A run closed for good while its documents awaited the read its turn's
    end owed (DB 345, 651)."""

    def test_it_has_its_read_and_the_job_after_its_turn_with_its_last(
        self,
        session: DbSession,
        container: ServiceContainer,
        reads: TurnEndReadService,
        fake_controller: ServedFakeController,
        project: Project,
        person: User,
        run: models.Session,
    ) -> None:
        """The close is no turn's end: what that end owed is made as it owes
        it, after the close."""
        fake_controller.put_file(ENV, OTHER, SURVEY.encode())
        run.conversation_id = "conv-camp"
        first = _register(container, project, run)
        second = _register(container, project, run, OTHER)
        _end(session, container, run)
        # The relay's end of the turn writes its time on the Session.
        run.turn_ended_at = datetime.now(UTC)
        container.record_service().close_work(
            project, run.id, person, "close Refining the camp"
        )
        session.flush()

        _read(reads, run.id)

        assert _document(session, first).published_text == TEXT
        assert _document(session, second).published_text == SURVEY
        assert (first.done_at, second.done_at) == (None, None)
        places = [
            _place(item, _document(session, item).path) for item in (first, second)
        ]
        assert _jobs_after(session, run) == [f"Pre-ruling {places[0]} and {places[1]}"]


def _pending() -> set[str]:
    """The kinds of the after-commit callbacks the transaction holds."""
    return {
        type(callback).__name__ for callback in after_commit_module._callbacks.get()
    }
