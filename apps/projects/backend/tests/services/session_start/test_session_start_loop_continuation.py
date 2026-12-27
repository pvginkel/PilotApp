"""A continuation's start writes back what the documents it carries owe before it
brings the run's environment up, never resets it, and sends its message on the
run's conversation; a write-back the controller refused fails it, and its
Resume tries again (F65.1, F89, F125; DB 241; V10, V11)."""

from collections.abc import Callable
from urllib.parse import quote

import pytest
from dependency_injector import providers
from sqlalchemy.orm import Session as DbSession

from app.engine.bus import EngineBus
from app.models import Project, User
from app.models.reference import SessionState
from app.services.container import ServiceContainer
from app.services.controller_outage import ControllerOutage
from app.services.fake_controller_records import FakeControllerProblem
from app.services.relay_service import CONTINUE
from app.services.session_start_held import START_FAILED, START_JOB
from app.services.session_start_service import SessionStartService
from app.services.supervisor import LoopHandle
from app.services.write_back_service import WRITE_BACK_REFUSED, WriteBackService
from app.utils.after_commit import clear_after_commit_callbacks
from tests.services.session_start.support import (
    CWD,
    _assert_failed,
    _calls_on,
    _read,
    _Recording,
    _run,
    _server,
    _turns,
    _verbs,
)
from tests.services.session_start.support_runs import (
    CONTINUED,
    CONVERSATION,
    REFINEMENT,
    RUN_ENV,
    SURVEY,
    SURVEY_TEXT,
    _answered_and_reviewed,
    _continuation,
    _document,
    _turn_ends,
)
from tests.support.supervisor import RoundsHandle, Supervise

pytestmark = pytest.mark.usefixtures("store")


def _put(path: str) -> str:
    return f"PUT /environments/{RUN_ENV}/file?path={quote(path, safe='')}"


def _a_folder_at(fake: _Recording, path: str) -> None:
    """The file at `path` made a folder: a write there is refused."""
    fake.remove_file(RUN_ENV, path)
    fake.put_file(RUN_ENV, f"{path}/notes.md", b"Notes.\n")


WRITE_BACK_WAIT = 0.2


"""The continuation tests' wait on a write-back the controller refuses for a
reason of its own."""


ITS_OWN = FakeControllerProblem(500, "something", "its own")


def _write_backs_waiting(
    container: ServiceContainer, supervise: Supervise, wait: float = WRITE_BACK_WAIT
) -> None:
    """The container's write-backs, which a continuation's start makes, a
    write the controller refuses for a reason of its own made again for
    `wait`, on a bus and a supervisor of their own."""
    supervisor, _ = supervise(container)
    container.write_back_service.override(
        providers.Object(
            WriteBackService(
                container=container,
                supervisor=supervisor,
                session_streams=container.session_stream_service(),
                engine_bus=EngineBus(),
                refusal_wait_seconds=wait,
                refusal_retry_seconds=0.01,
            )
        )
    )


def _puts(fake: _Recording) -> list[str]:
    return [call for call in _calls_on(fake, RUN_ENV) if call.startswith("PUT ")]


@pytest.mark.usefixtures("continues")
class TestRunContinuation:
    """A continuation's start writes back what the documents it carries owe
    before it brings the run's environment up, never resets it, and sends its
    message on the run's conversation; a write-back the controller refused
    fails it, and its Resume tries again (F65.1, F89, F125; DB 241; V10,
    V11)."""

    def test_it_writes_the_documents_back_then_starts_the_environment_and_sends_its_message(
        self,
        starts: SessionStartService,
        container: ServiceContainer,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
    ) -> None:
        run, refinement, survey = _answered_and_reviewed(
            session, container, fake, project, person
        )
        continuation = _continuation(session, run)

        _run(starts, continuation)

        assert _read(session, continuation.id).state_code == SessionState.RUNNING
        calls = _calls_on(fake, RUN_ENV)
        assert calls[:3] == [
            _put(REFINEMENT),
            _put(SURVEY),
            f"POST /environments/{RUN_ENV}/start",
        ]
        assert _verbs(fake, RUN_ENV) == ["start"]
        assert fake.environment(RUN_ENV).resets == 0
        written = fake.file_text(RUN_ENV, REFINEMENT)
        assert written is not None and "answer: The lake" in written
        assert fake.file_text(RUN_ENV, SURVEY) == SURVEY_TEXT
        assert _document(session, refinement).written_back_at is not None
        assert _document(session, survey).written_back_at is not None
        (body,) = fake.create_bodies
        assert (
            body["cwd"],
            body["resume"],
            body["agent"],
            body["model"],
            body["reasoningEffort"],
        ) == (CWD, CONVERSATION, "writer", "opus", "high")
        assert fake.sent == [CONTINUED]

    def test_a_write_back_the_controller_refuses_fails_the_start_with_its_reason(
        self,
        starts: SessionStartService,
        container: ServiceContainer,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
    ) -> None:
        run, refinement, survey = _answered_and_reviewed(
            session, container, fake, project, person
        )
        _a_folder_at(fake, REFINEMENT)
        continuation = _continuation(session, run)

        _run(starts, continuation)

        (refused,) = [
            payload
            for _, payload in _server(session, run.id)
            if payload["type"] == WRITE_BACK_REFUSED
        ]
        assert refused["item"] == str(refinement.id)
        assert refused["reason"].startswith("the controller answered 409 not-a-file")
        reason = f"Cannot write {REFINEMENT} back because {refused['reason']}"
        _assert_failed(session, continuation.id, reason)
        assert _server(session, continuation.id)[-1] == (
            None,
            {"type": START_FAILED, "reason": reason},
        )
        assert _document(session, survey).written_back_at is not None
        assert _verbs(fake, RUN_ENV) == []
        assert fake.create_bodies == []
        assert fake.sent == []

    def test_one_the_write_backs_loop_met_refused_first_fails_it_too(
        self,
        starts: SessionStartService,
        container: ServiceContainer,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
    ) -> None:
        run, refinement, _ = _answered_and_reviewed(
            session, container, fake, project, person
        )
        _a_folder_at(fake, REFINEMENT)
        container.write_back_service().write_back(
            (run.id,), LoopHandle(f"write-back:{run.id}")
        )
        assert _document(session, refinement).write_back_refused_at is not None
        fake.calls.clear()
        continuation = _continuation(session, run)

        _run(starts, continuation)

        failed = _assert_failed(session, continuation.id)
        assert failed.error is not None
        assert failed.error.startswith(
            f"Cannot write {REFINEMENT} back because the controller answered 409"
            " not-a-file"
        )
        assert _calls_on(fake, RUN_ENV) == []

    def test_its_resume_writes_it_again_and_sends_its_message_not_continue(
        self,
        starts: SessionStartService,
        container: ServiceContainer,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
    ) -> None:
        run, refinement, _ = _answered_and_reviewed(
            session, container, fake, project, person
        )
        _a_folder_at(fake, REFINEMENT)
        continuation = _continuation(session, run)
        _run(starts, continuation)
        fake.remove_file(RUN_ENV, f"{REFINEMENT}/notes.md")

        resumed = starts.resume(session, continuation.id)

        assert resumed.state_code == SessionState.STARTING
        _, again = _turns(session, continuation.id)
        assert (again.seq, again.message) == (2, CONTINUED)
        assert _document(session, refinement).write_back_refused_at is None
        clear_after_commit_callbacks()
        fake.calls.clear()

        _run(starts, resumed)

        assert _read(session, continuation.id).state_code == SessionState.RUNNING
        assert _calls_on(fake, RUN_ENV)[:2] == [
            _put(REFINEMENT),
            f"POST /environments/{RUN_ENV}/start",
        ]
        written = fake.file_text(RUN_ENV, REFINEMENT)
        assert written is not None and "answer: The lake" in written
        assert fake.sent == [CONTINUED]

    def test_a_resume_once_its_message_went_out_sends_continue(
        self,
        starts: SessionStartService,
        container: ServiceContainer,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
    ) -> None:
        run, _, _ = _answered_and_reviewed(session, container, fake, project, person)
        continuation = _continuation(session, run)
        _run(starts, continuation)
        clear_after_commit_callbacks()
        starts.stop(session, continuation.id, person)
        clear_after_commit_callbacks()
        _turn_ends(starts, fake, _read(session, continuation.id), "interrupted")

        starts.resume(session, continuation.id)

        assert [turn.message for turn in _turns(session, continuation.id)] == [
            CONTINUED,
            CONTINUE,
        ]

    def test_a_write_back_the_controller_does_not_answer_holds_the_start(
        self,
        starts: SessionStartService,
        container: ServiceContainer,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
        controller_outage: ControllerOutage,
    ) -> None:
        run, refinement, _ = _answered_and_reviewed(
            session, container, fake, project, person
        )
        continuation = _continuation(session, run)
        fake.outage()

        _run(starts, continuation)

        assert _read(session, continuation.id).state_code == SessionState.HELD
        assert controller_outage.holds
        assert _document(session, refinement).written_back_at is None
        assert fake.create_bodies == []

    @pytest.mark.parametrize(
        ("refuse", "reason"),
        [
            pytest.param(
                lambda fake: fake.set_status(RUN_ENV, "starting"),
                "the controller answered 409 conflict: the controller is building"
                " or removing the environment's /work",
                id="a-conflict",
            ),
            pytest.param(
                lambda fake: fake.unreadable(RUN_ENV),
                "the controller answered 503 environment-unreadable",
                id="unreadable",
            ),
            pytest.param(
                lambda fake: setattr(
                    fake,
                    "refuse_writes",
                    FakeControllerProblem(401, "unauthorized", "no token"),
                ),
                "the controller answered 401 unauthorized: no token",
                id="unauthenticated",
            ),
            pytest.param(
                lambda fake: setattr(
                    fake,
                    "refuse_writes",
                    FakeControllerProblem(422, "validation-error", "invalid"),
                ),
                "the controller answered 422 validation-error: invalid",
                id="invalid",
            ),
            pytest.param(
                lambda fake: setattr(fake, "refuse_writes", ITS_OWN),
                "the controller answered 500 something: its own",
                id="its-own",
            ),
        ],
    )
    def test_a_write_back_refused_for_the_controllers_own_reason_fails_it_once_its_wait_has_passed(
        self,
        starts: SessionStartService,
        container: ServiceContainer,
        supervise: Supervise,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
        refuse: Callable[[_Recording], object],
        reason: str,
    ) -> None:
        run, refinement, survey = _answered_and_reviewed(
            session, container, fake, project, person
        )
        _write_backs_waiting(container, supervise)
        continuation = _continuation(session, run)
        refuse(fake)

        _run(starts, continuation)

        assert len(_puts(fake)) > 2
        refused = [
            payload
            for _, payload in _server(session, run.id)
            if payload["type"] == WRITE_BACK_REFUSED
        ]
        assert [payload["item"] for payload in refused] == [
            str(refinement.id),
            str(survey.id),
        ]
        assert all(payload["reason"].startswith(reason) for payload in refused)
        assert _document(session, refinement).write_back_refused_at is not None
        _assert_failed(
            session,
            continuation.id,
            f"Cannot write {REFINEMENT} back because {refused[0]['reason']};"
            f" Cannot write {SURVEY} back because {refused[1]['reason']}",
        )
        assert _verbs(fake, RUN_ENV) == []
        assert fake.create_bodies == []
        assert fake.sent == []

    def test_its_documents_wait_side_by_side_not_one_after_another(
        self,
        starts: SessionStartService,
        container: ServiceContainer,
        supervise: Supervise,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
    ) -> None:
        run, _, _ = _answered_and_reviewed(session, container, fake, project, person)
        _write_backs_waiting(container, supervise)
        continuation = _continuation(session, run)
        fake.refuse_writes = ITS_OWN

        _run(starts, continuation)

        # Each round makes both writes: their waits start in the first and
        # pass in the last, one wait for the continuation, not one per
        # document.
        puts = _puts(fake)
        rounds = len(puts) // 2
        assert rounds > 1
        assert puts == [_put(REFINEMENT), _put(SURVEY)] * rounds
        _assert_failed(session, continuation.id)

    def test_a_write_back_conflict_that_settles_within_its_wait_lands_and_it_goes_on(
        self,
        starts: SessionStartService,
        container: ServiceContainer,
        supervise: Supervise,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
    ) -> None:
        run, refinement, survey = _answered_and_reviewed(
            session, container, fake, project, person
        )
        _write_backs_waiting(container, supervise, wait=5.0)
        continuation = _continuation(session, run)
        swapped = FakeControllerProblem(409, "conflict", "the path changed")
        fake.refuse_next_writes = [swapped, swapped]

        _run(starts, continuation)

        assert _read(session, continuation.id).state_code == SessionState.RUNNING
        assert _calls_on(fake, RUN_ENV)[:5] == [
            _put(REFINEMENT),
            _put(SURVEY),
            _put(REFINEMENT),
            _put(SURVEY),
            f"POST /environments/{RUN_ENV}/start",
        ]
        assert _document(session, refinement).written_back_at is not None
        assert _document(session, survey).written_back_at is not None
        assert [
            payload
            for _, payload in _server(session, run.id)
            if payload["type"] == WRITE_BACK_REFUSED
        ] == []
        assert fake.sent == [CONTINUED]

    def test_a_stop_during_its_wait_ends_it_with_nothing_brought_up(
        self,
        starts: SessionStartService,
        container: ServiceContainer,
        supervise: Supervise,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
    ) -> None:
        run, refinement, _ = _answered_and_reviewed(
            session, container, fake, project, person
        )
        _write_backs_waiting(container, supervise, wait=5.0)
        continuation = _continuation(session, run)
        fake.refuse_writes = ITS_OWN

        def stopped(waits: int) -> None:
            starts.stop(session, continuation.id, person)
            clear_after_commit_callbacks()

        starts.run(
            continuation.id, RoundsHandle(f"{START_JOB}:{continuation.id}", stopped)
        )

        assert _read(session, continuation.id).state_code == SessionState.STOPPED
        assert _puts(fake) == [_put(REFINEMENT), _put(SURVEY)]
        refused = _document(session, refinement)
        assert (refused.written_back_at, refused.write_back_refused_at) == (None, None)
        assert _verbs(fake, RUN_ENV) == []
        assert fake.create_bodies == []
