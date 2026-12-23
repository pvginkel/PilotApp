"""A pass that asked its writer places its clarification run on the run's
conversation through the gate (DB decision 63; 183, 241, 254); one whose turn
died at the quota wall puts its questions to the writer once (DB 254; V25);
an end of a pass that is no turn's end places the debrief's notice of the run
it followed (F26.12; DB 609; decision 85)."""

from datetime import UTC, datetime
from typing import Any

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app import models
from app.database import scoped_session
from app.models import (
    Block,
    ClarificationRun,
    Document,
    Environment,
    Item,
    Project,
    Turn,
    User,
    Work,
)
from app.models.reference import ProjectState, SessionState, TransitionKind
from app.schemas.timeline_work import HeldReason
from app.services.container import ServiceContainer
from app.services.session_start_held import START_FAILED_KEY, START_JOB
from app.services.session_start_resume import NUDGE
from app.services.session_start_service import SessionStartService
from app.services.session_start_stops import PASS_STOPPED_KEY
from app.services.start_gate import Held
from app.services.supervisor import LoopHandle, LoopRun
from app.services.working_on_reading import Reading
from app.utils import after_commit as after_commit_module
from app.utils.after_commit import clear_after_commit_callbacks
from tests.services.item_service.support import ADA
from tests.services.session_start.support import (
    CWD,
    REPO,
    STARTING_ENV,
    _job,
    _project_named,
    _read,
    _Recording,
    _release,
    _server,
    _turns,
    _usage,
)
from tests.services.session_start.support_runs import (
    CONVERSATION,
    REFINEMENT,
    REFINEMENT_TEXT,
    RUN_ENV,
    _callbacks,
    _clarifying,
    _debrief_notices,
    _ended_run,
    _handed_at,
    _held_reason,
    _holds,
    _nudge,
    _pass,
    _plan_task,
    _read_at_its_end,
    _released,
    _streamed_wall,
    _transition,
    _walled_job,
)
from tests.support.debriefs import give_debrief
from tests.support.supervisor import loops_asked

pytestmark = pytest.mark.usefixtures("store")


@pytest.mark.usefixtures("continues")
class TestClarify:
    """A pass that asked its writer places its clarification run on the run's
    conversation through the gate, and the run's continuation and it wait for
    each other's turn to end, in either order (DB decision 63; 183, 241,
    254)."""

    def test_it_is_placed_in_the_runs_environment_on_its_conversation_never_reset(
        self,
        container: ServiceContainer,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        session.add(_plan_task(project, "camp"))
        session.flush()
        run = _ended_run(session, container, fake, project, "camp")
        refinement = _read_at_its_end(
            session, container, fake, project, run, REFINEMENT, REFINEMENT_TEXT
        )
        asking = _pass(session, container, project, run, (refinement, "D1", "Which?"))

        container.clarification_service().pass_ended(asking)

        clarifying = _clarifying(session, asking)
        assert clarifying.state_code == SessionState.STARTING
        assert (
            clarifying.environment_id,
            clarifying.conversation_id,
            clarifying.controller_session,
            clarifying.cwd,
            clarifying.agent,
            clarifying.model,
            clarifying.reasoning_effort,
        ) == (RUN_ENV, CONVERSATION, None, CWD, "writer", "opus", "high")
        (turn,) = _turns(session, clarifying.id)
        assert turn.message == (
            f"Pilot asks about {REFINEMENT}:\n"
            "- D1: Which?\n"
            "\n"
            "Answer each under a heading per block id (`## D1`); register nothing,"
            " start nothing; then end your turn."
        )
        work = session.get_one(Work, clarifying.id)
        assert (work.trigger_item_id, work.trigger_code, work.repo) == (
            None,
            None,
            REPO,
        )
        item = session.get_one(Item, clarifying.id)
        assert (item.kind_code, item.title, item.plan_task_id, item.seq) == (
            "work",
            "Clarify refinement.md",
            "camp",
            session.get_one(Item, asking.id).seq + 1,
        )
        # Its environment is the run's, never reset: started, not prepared.
        assert _server(session, clarifying.id) == [(None, STARTING_ENV)]
        # The document stays as it was, its blocks the operator's.
        assert session.get_one(Item, refinement.id).done_at is None
        assert fake.calls == []

    def test_under_the_pause_it_waits_for_the_resume_the_document_the_persons_at_a_take_over(
        self,
        container: ServiceContainer,
        continues: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
    ) -> None:
        """The read ran under the pause, and the debrief's notice comes at its
        end; what it starts waits (F141.4), and Stop and take over takes the
        document meanwhile (F28.9)."""
        run = _ended_run(session, container, fake, project)
        give_debrief(session, run)
        refinement = _read_at_its_end(
            session, container, fake, project, run, REFINEMENT, REFINEMENT_TEXT
        )
        _transition(session, project, person, TransitionKind.PAUSED)
        asking = _pass(session, container, project, run, (refinement, "D1", "Which?"))
        asking.state_code = SessionState.IDLE
        container.record_service().work_done(asking.id, datetime.now(UTC))

        container.clarification_service().pass_ended(asking)

        assert len(_debrief_notices(session, project)) == 1
        clarifying = _clarifying(session, asking)
        assert clarifying.state_code == SessionState.HELD
        assert _held_reason(session, continues, clarifying) is HeldReason.PAUSED
        _release(continues)
        assert _read(session, clarifying.id).state_code == SessionState.HELD
        assert refinement.id in Reading(session).found

        container.item_service().take_over(ADA, refinement.id)

        clarifying = _read(session, clarifying.id)
        assert (clarifying.state_code, clarifying.stopped_by_user_id) == (
            SessionState.STOPPED,
            person.id,
        )
        assert refinement.id not in Reading(session).found
        assert session.get_one(Project, project.id).paused is True
        container.record_service().answer(
            session.get_one(Document, refinement.id), "D1", person, "The lake"
        )
        continuation = _released(session, refinement)
        assert _held_reason(session, continues, continuation) is HeldReason.PAUSED

    def test_a_document_closed_while_it_runs_has_the_continuation_wait_for_its_turns_end(
        self,
        container: ServiceContainer,
        continues: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
    ) -> None:
        run = _ended_run(session, container, fake, project)
        refinement = _read_at_its_end(
            session, container, fake, project, run, REFINEMENT, REFINEMENT_TEXT
        )
        asking = _pass(session, container, project, run, (refinement, "D1", "Which?"))
        container.clarification_service().pass_ended(asking)
        clarifying = _clarifying(session, asking)
        clarifying.state_code = SessionState.RUNNING
        session.flush()

        container.record_service().answer(
            session.get_one(Document, refinement.id), "D1", person, "The lake"
        )

        continuation = _released(session, refinement)
        assert continuation.state_code == SessionState.HELD
        assert continuation.conversation_id == CONVERSATION
        assert _held_reason(session, continues, continuation) is (
            HeldReason.CONVERSATION
        )
        assert continues.held(session, continuation) == Held(HeldReason.CONVERSATION)
        # The release loop, run on any slot's change, holds it while the run
        # still runs.
        _release(continues)
        assert _read(session, continuation.id).state_code == SessionState.HELD

        clarifying.state_code = SessionState.IDLE
        session.flush()
        _release(continues)

        assert _read(session, continuation.id).state_code == SessionState.STARTING

    def test_with_every_document_closed_while_the_pass_runs_it_waits_for_the_continuations_turn_end(
        self,
        container: ServiceContainer,
        continues: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
    ) -> None:
        run = _ended_run(session, container, fake, project)
        refinement = _read_at_its_end(
            session, container, fake, project, run, REFINEMENT, REFINEMENT_TEXT
        )
        asking = _pass(session, container, project, run, (refinement, "D1", "Which?"))
        container.record_service().answer(
            session.get_one(Document, refinement.id), "D1", person, "The lake"
        )
        continuation = _released(session, refinement)
        assert continuation.state_code == SessionState.STARTING
        continuation.state_code = SessionState.RUNNING
        session.flush()

        container.clarification_service().pass_ended(asking)

        clarifying = _clarifying(session, asking)
        assert clarifying.state_code == SessionState.HELD
        assert _held_reason(session, continues, clarifying) is HeldReason.CONVERSATION
        # It holds the run's environment from its placement on (DB 240).
        assert clarifying.environment_id == RUN_ENV
        # The release loop, run on any slot's change, holds it while the
        # continuation still runs.
        _release(continues)
        assert _read(session, clarifying.id).state_code == SessionState.HELD

        continuation.state_code = SessionState.IDLE
        session.flush()
        _release(continues)

        assert _read(session, clarifying.id).state_code == SessionState.STARTING

    def test_a_resume_of_a_stopped_continuation_waits_for_it_too(
        self,
        container: ServiceContainer,
        continues: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
    ) -> None:
        run = _ended_run(session, container, fake, project)
        refinement = _read_at_its_end(
            session, container, fake, project, run, REFINEMENT, REFINEMENT_TEXT
        )
        asking = _pass(session, container, project, run, (refinement, "D1", "Which?"))
        container.record_service().answer(
            session.get_one(Document, refinement.id), "D1", person, "The lake"
        )
        continuation = _released(session, refinement)
        continuation.state_code = SessionState.STOPPED
        for turn in _turns(session, continuation.id):
            turn.ended_at = datetime.now(UTC)
        session.flush()
        container.clarification_service().pass_ended(asking)
        _clarifying(session, asking).state_code = SessionState.RUNNING
        session.flush()

        resumed = continues.resume(session, continuation.id)

        assert resumed.state_code == SessionState.HELD
        assert _held_reason(session, continues, resumed) is HeldReason.CONVERSATION


@pytest.mark.usefixtures("continues")
class TestQuotaWallsPass:
    """A pass whose turn died at the quota wall puts its questions to the
    writer once, when the run its nudge continues ends, or when a reading
    decides the wall missed (DB 254; the ruling on a session dead at the
    wall; V25)."""

    def _walled_pass(
        self,
        container: ServiceContainer,
        fake: _Recording,
        db: DbSession,
        project: Project,
    ) -> models.Session:
        """The pass after a run's turn, which gave a debrief that completes,
        asking its writer, `failed` at the wall with its nudge owed, a
        reading at 0.5 the one at its end."""
        run = _ended_run(db, container, fake, project)
        give_debrief(db, run)
        refinement = _read_at_its_end(
            db, container, fake, project, run, REFINEMENT, REFINEMENT_TEXT
        )
        asking = _pass(db, container, project, run, (refinement, "D1", "Which?"))
        asking.conversation_id = "conv-pass"
        _streamed_wall(container, db, asking, "pilot-pass")
        _usage(db, week=0.5, five_hour=0.1)
        ended = datetime.now(UTC)
        _turns(db, asking.id)[0].ended_at = ended
        asking.state_code = SessionState.FAILED
        asking.turn_ended_at = asking.nudge_owed_at = ended
        db.flush()
        return asking

    def test_a_reading_that_decides_the_wall_missed_asks_the_writer_then(
        self,
        container: ServiceContainer,
        continues: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        """And places the debrief's notice of the run whose turn it took
        (DB 609), before the clarification run."""
        asking = self._walled_pass(container, fake, session, project)
        _nudge(continues)
        assert (
            session.scalars(
                select(ClarificationRun).where(ClarificationRun.pass_id == asking.id)
            ).all()
            == []
        )
        assert _debrief_notices(session, project) == []

        _usage(session, week=0.51, five_hour=0.1)
        _nudge(continues)

        assert _read(session, asking.id).nudge_owed_at is None
        clarifying = _clarifying(session, asking)
        assert clarifying.state_code == SessionState.STARTING
        [notice] = _debrief_notices(session, project)
        assert session.get_one(Item, clarifying.id).seq == notice.seq + 1

    def test_under_the_pause_it_is_nudged_once_there_is_quota(
        self,
        container: ServiceContainer,
        continues: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
    ) -> None:
        """The pause lets Pilot's read of a document go on, and so its
        nudge (`pause_lets_through`): it is no Hold of the read's rest."""
        asking = self._walled_pass(container, fake, session, project)
        _transition(session, project, person, TransitionKind.PAUSED)
        _usage(session, week=1.0, five_hour=0.1)
        _release(continues)
        _nudge(continues)
        assert _read(session, asking.id).nudge_owed_at is not None
        assert _holds(session, asking.id) == []

        _usage(session, week=0.5, five_hour=0.1)
        _nudge(continues)

        asking = _read(session, asking.id)
        assert (asking.state_code, asking.nudge_owed_at) == (
            SessionState.STARTING,
            None,
        )
        assert _turns(session, asking.id)[-1].message == NUDGE

    @pytest.mark.parametrize(
        "standing",
        [{"state_code": ProjectState.FINISHED}, {"archived": True}],
        ids=["finished", "archived"],
    )
    def test_a_wall_missed_in_a_closed_project_asks_no_one_and_holds_no_nudge(
        self,
        container: ServiceContainer,
        continues: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        environment: Environment,
        person: User,
        standing: dict[str, Any],
    ) -> None:
        """Nothing of a closed project starts (F5.1, F128.1), its pass's
        clarification run with it, and the nudges owed elsewhere go on."""
        elsewhere = _walled_job(
            container,
            session,
            _project_named(session, person, "elsewhere"),
            environment,
            week=1.0,
        )
        asking = self._walled_pass(container, fake, session, project)
        for column, value in standing.items():
            setattr(project, column, value)
        _usage(session, week=0.51, five_hour=0.1)

        _nudge(continues)

        settled = _read(session, asking.id)
        assert (settled.state_code, settled.nudge_owed_at) == (
            SessionState.FAILED,
            None,
        )
        assert (
            session.scalars(
                select(ClarificationRun).where(ClarificationRun.pass_id == asking.id)
            ).all()
            == []
        )
        assert _debrief_notices(session, project) == []
        assert _read(session, elsewhere.id).state_code == SessionState.STARTING

    def test_a_continuation_that_fails_to_start_asks_the_writer_once_it_commits(
        self,
        container: ServiceContainer,
        continues: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        asking = self._walled_pass(container, fake, session, project)
        _usage(session, week=1.0, five_hour=0.1)
        _usage(session, week=0.1, five_hour=0.1)
        _nudge(continues)
        clear_after_commit_callbacks()
        nudged = _turns(session, asking.id)[-1]
        assert (_read(session, asking.id).state_code, nudged.message) == (
            SessionState.STARTING,
            NUDGE,
        )

        asked = session.scalars(select(Block).where(Block.local_id == "D1")).one()
        assert _handed_at(session, asked) is None

        continues._fail(session, asking.id, nudged.id, "refused", recorded=False)

        name, ends = _asked_at_commit(continues, "_StartFailed")
        assert name == f"{START_JOB}:{START_FAILED_KEY}:{asking.id}"
        # The failed pass leaves its document to the person, until its
        # questions go to the writer.
        assert _handed_at(session, asked) == _turns(session, asking.id)[-1].ended_at
        assert (
            session.scalars(
                select(ClarificationRun).where(ClarificationRun.pass_id == asking.id)
            ).all()
            == []
        )
        assert _debrief_notices(session, project) == []
        clear_after_commit_callbacks()
        ends(LoopHandle(name))
        assert _clarifying(session, asking).state_code == SessionState.STARTING
        assert _handed_at(session, asked) is None
        # The pass's end, with the debrief's notice of the run it followed.
        assert len(_debrief_notices(session, project)) == 1


def _asked_at_commit(starts: SessionStartService, kind: str) -> tuple[str, LoopRun]:
    """The loop the waiting callback of `kind` asks the start's supervisor
    for, as the commit runs it: its name and the run it hands over, not
    run."""
    [callback] = [
        callback
        for callback in after_commit_module._callbacks.get()
        if type(callback).__name__ == kind
    ]
    with pytest.MonkeyPatch.context() as patch:
        asked = loops_asked(starts._supervisor, patch)
        callback()
    [(name, run)] = asked.items()
    return name, run


class TestPassEndsOffItsTurnsEnd:
    """An end of a pass that is no turn's end, and that nothing of the
    server's retries, places the debrief's notice of the run it followed: its
    first turn's failed start, and a stop made elsewhere, each once its
    transaction has committed, on a loop of its own (F26.12; DB 609; decision
    85, "Every way the pass can end places the notice")."""

    def _starting_pass(
        self,
        container: ServiceContainer,
        fake: _Recording,
        db: DbSession,
        project: Project,
    ) -> tuple[models.Session, models.Session, Turn]:
        """A run whose debrief completes, done, and the pass after its turn,
        `starting` to send its brief, with that Turn."""
        run = _ended_run(db, container, fake, project)
        give_debrief(db, run)
        asking = _pass(db, container, project, run)
        asking.state_code = SessionState.STARTING
        db.flush()
        [brief] = _turns(db, asking.id)
        return run, asking, brief

    def test_a_first_turn_that_fails_to_start_places_it_once_the_failure_commits(
        self,
        container: ServiceContainer,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        run, asking, brief = self._starting_pass(container, fake, session, project)

        starts._fail(session, asking.id, brief.id, "refused", recorded=False)

        assert _read(session, asking.id).state_code == SessionState.FAILED
        name, ends = _asked_at_commit(starts, "_StartFailed")
        assert name == f"{START_JOB}:{START_FAILED_KEY}:{asking.id}"
        assert _debrief_notices(session, project) == []
        clear_after_commit_callbacks()
        ends(LoopHandle(name))
        [notice] = _debrief_notices(session, project)
        assert session.get_one(Work, run.id).debrief_notice_id == notice.id
        assert notice.seq == session.get_one(Item, asking.id).seq + 1
        # It asked nothing, and no clarification run follows it.
        assert (
            session.scalars(
                select(ClarificationRun).where(ClarificationRun.pass_id == asking.id)
            ).all()
            == []
        )

    def test_a_failed_starts_end_runs_on_a_loop_of_its_own_never_under_the_commit(
        self,
        container: ServiceContainer,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """A `scoped_session` opened by a callback of the commit would run
        that commit's callbacks again at its own, this one among them."""
        _, asking, brief = self._starting_pass(container, fake, session, project)
        asked = loops_asked(starts._supervisor, monkeypatch)
        clear_after_commit_callbacks()

        with scoped_session(container) as db:
            starts._fail(db, asking.id, brief.id, "refused", recorded=False)

        assert f"{START_JOB}:{START_FAILED_KEY}:{asking.id}" in asked
        assert _debrief_notices(session, project) == []

    def test_a_pass_stopped_elsewhere_has_it_placed_once_the_stop_commits(
        self,
        container: ServiceContainer,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        run = _ended_run(session, container, fake, project)
        give_debrief(session, run)
        asking = _pass(session, container, project, run)
        asked = loops_asked(starts._supervisor, monkeypatch)

        with scoped_session(container) as db:
            starts.pass_stopped(db, db.get_one(models.Session, asking.id))

        name = f"{START_JOB}:{PASS_STOPPED_KEY}:{asking.id}"
        assert list(asked) == [name]
        assert _debrief_notices(session, project) == []
        asked[name](LoopHandle(name))
        [notice] = _debrief_notices(session, project)
        assert session.get_one(Work, run.id).debrief_notice_id == notice.id
        # Once per Work (DB 607): a second run of the loop places no other.
        asked[name](LoopHandle(name))
        assert _debrief_notices(session, project) == [notice]

    def test_a_job_of_another_trigger_stopped_elsewhere_asks_for_no_placement(
        self,
        container: ServiceContainer,
        starts: SessionStartService,
        session: DbSession,
        project: Project,
        environment: Environment,
    ) -> None:
        setup = _job(container, session, project, environment, SessionState.STOPPED)
        clear_after_commit_callbacks()

        starts.pass_stopped(session, setup)

        assert "_PassStopped" not in _callbacks()

    @pytest.mark.parametrize(
        "standing",
        [{"state_code": ProjectState.FINISHED}, {"archived": True}],
        ids=["finished", "archived"],
    )
    def test_a_pass_stopped_in_a_project_closed_since_gets_none(
        self,
        container: ServiceContainer,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        standing: dict[str, Any],
    ) -> None:
        """DB 609: none in a project finished before the pass ended, nor in
        one archived, whose Bring back leaves the notice to a Retry's end."""
        run = _ended_run(session, container, fake, project)
        give_debrief(session, run)
        asking = _pass(session, container, project, run)
        for column, value in standing.items():
            setattr(project, column, value)
        session.flush()

        starts._pass_stopped(asking.id, LoopHandle("pass-stopped"))

        assert _debrief_notices(session, project) == []
