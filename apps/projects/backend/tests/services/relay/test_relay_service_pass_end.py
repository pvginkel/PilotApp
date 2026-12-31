"""The relay at a pass's end: the debrief's notice it places (F26.12; DB 609) and the clarification run its questions go to the writer as (design 3 §6.4)."""

import json
from collections.abc import Iterator
from typing import Any

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app import models
from app.agents.controller_shapes import EnvironmentStatus
from app.models import Block, ClarificationRun, Item, Project, Turn, User, Work
from app.models.reference import ProjectState, SessionState, TurnCause, WorkTrigger
from app.services.brief_service import is_restarted
from app.services.container import ServiceContainer
from app.services.controller_session_shapes import HeadlessCreateRequest
from app.services.fake_controller_state import FinishOutcome
from app.services.pilot_store_brain import Brain
from app.services.relay_service import CONTINUE, RelayService
from app.services.session_start_held import START_JOB
from app.services.session_start_service import SessionStartService
from app.services.session_start_stops import PASS_STOPPED_KEY
from app.services.supervisor import LoopHandle, LoopRun
from tests.services.relay.support import (
    CAMP,
    CUT_OVER,
    DRAIN,
    ENV,
    LIMIT,
    REPLY,
    _agent_session,
    _carrying_on,
    _clarifications,
    _done_run,
    _environment_row,
    _jobs_after,
    _pass_of,
    _relay,
    _send,
    _Settling,
    _stopped,
    _turn_of,
    _turn_saying,
    _turns,
)
from tests.support.debriefs import give_debrief
from tests.support.fake_controller import (
    ControllerClient,
    ServedFakeController,
    raw_turn,
)
from tests.support.supervisor import loops_asked

pytestmark = pytest.mark.usefixtures("store")


def _debrief_notices(db: DbSession, project: Project) -> list[Item]:
    """The project's debrief's notices."""
    return list(
        db.scalars(
            select(Item).where(
                Item.project_id == project.id, Item.kind_code == "debrief_notice"
            )
        )
    )


def _notable(container: ServiceContainer, project: Project, notice: Item) -> object:
    """Pilot's lines in the notice's row of `timeline.json`."""
    [row] = [
        row
        for row in json.loads(container.view_service().timeline(project).text)["items"]
        if row["id"] == str(notice.id)
    ]
    return row["notable"]


class TestDebriefNoticeAtThePassEnd:
    """The debrief's notice of a worker's run is placed once the pass after
    its turn has ended, `idle` or `failed`, the lines the pass wrote in it; a
    stopped end places none and the end of its retry, a fresh job after the
    same run, does; a turn dead at the quota wall is no end (F26.12; DB 609,
    281)."""

    LINES = "Its first stop: the suite lock was held for forty minutes."

    @pytest.mark.parametrize(
        ("outcome", "state"),
        [("success", SessionState.IDLE), ("error", SessionState.FAILED)],
    )
    def test_the_passs_last_turns_end_places_it_with_the_lines_it_wrote(
        self,
        session: DbSession,
        container: ServiceContainer,
        relays: RelayService,
        fake_controller: ServedFakeController,
        controller_session: str,
        project: Project,
        outcome: FinishOutcome,
        state: SessionState,
    ) -> None:
        """A pass that failed before it wrote any places it without them."""
        run, _, _ = _done_run(session, container, project)
        give_debrief(session, run)
        asking = _pass_of(session, container, project, run, controller_session)
        _send(relays, session, asking, "/pre-rule")
        if outcome == "success":
            container.pilot_store_service().write_notable(
                Brain(asking.id, project.id, "job"), self.LINES
            )
        assert _debrief_notices(session, project) == []
        _turn_of(fake_controller, controller_session, raw_turn("turn_text"), outcome)

        _relay(relays, asking)

        assert asking.state_code is state
        [notice] = _debrief_notices(session, project)
        assert session.get_one(Work, run.id).debrief_notice_id == notice.id
        assert notice.seq == session.get_one(Item, asking.id).seq + 1
        assert _notable(container, project, notice) == (
            [self.LINES] if outcome == "success" else []
        )

    def test_a_stopped_end_places_none_and_the_end_of_its_retry_places_it(
        self,
        session: DbSession,
        container: ServiceContainer,
        relays: RelayService,
        fake_controller: ServedFakeController,
        controller_client: ControllerClient,
        controller_session: str,
        project: Project,
    ) -> None:
        """DB 281: the store's update stops the pass under its turn, the
        Session `stopped` before the interrupt ends the turn, and the server
        retries it at the lift, a fresh job after the same run
        (`JobService.retry`), whose end places the notice."""
        run, _, _ = _done_run(session, container, project)
        give_debrief(session, run)
        asking = _pass_of(session, container, project, run, controller_session)
        _send(relays, session, asking, "/pre-rule")
        _stopped(asking)
        session.flush()
        _turn_of(
            fake_controller, controller_session, raw_turn("turn_text"), "interrupted"
        )
        _relay(relays, asking)
        assert asking.state_code is SessionState.STOPPED
        assert _debrief_notices(session, project) == []

        retried = controller_client.sessions.create_headless_session(
            ENV, HeadlessCreateRequest()
        ).name
        retrying = _pass_of(session, container, project, run, retried)
        _send(relays, session, retrying, "/pre-rule")
        container.pilot_store_service().write_notable(
            Brain(retrying.id, project.id, "job"), self.LINES
        )
        _turn_of(fake_controller, retried, raw_turn("turn_text"))
        _relay(relays, retrying)

        assert retrying.state_code is SessionState.IDLE
        [notice] = _debrief_notices(session, project)
        assert notice.seq == session.get_one(Item, retrying.id).seq + 1
        assert _notable(container, project, notice) == [self.LINES]

    def test_a_persons_retry_after_the_failure_that_placed_it_places_no_second(
        self,
        session: DbSession,
        container: ServiceContainer,
        relays: RelayService,
        fake_controller: ServedFakeController,
        controller_client: ControllerClient,
        controller_session: str,
        project: Project,
    ) -> None:
        """DB 607: once per Work; the lines of the Retry, a fresh job after
        the same run, show in the notice the failure placed (F26.12)."""
        run, _, _ = _done_run(session, container, project)
        give_debrief(session, run)
        asking = _pass_of(session, container, project, run, controller_session)
        _send(relays, session, asking, "/pre-rule")
        _turn_of(fake_controller, controller_session, raw_turn("turn_text"), "error")
        _relay(relays, asking)
        [notice] = _debrief_notices(session, project)
        assert _notable(container, project, notice) == []

        retried = controller_client.sessions.create_headless_session(
            ENV, HeadlessCreateRequest()
        ).name
        retrying = _pass_of(session, container, project, run, retried)
        _send(relays, session, retrying, "/pre-rule")
        container.pilot_store_service().write_notable(
            Brain(retrying.id, project.id, "job"), self.LINES
        )
        _turn_of(fake_controller, retried, raw_turn("turn_text"))
        _relay(relays, retrying)

        assert retrying.state_code is SessionState.IDLE
        assert _debrief_notices(session, project) == [notice]
        assert _notable(container, project, notice) == [self.LINES]

    def test_a_pass_dead_at_the_wall_places_it_once_its_nudges_run_ends(
        self,
        session: DbSession,
        container: ServiceContainer,
        relays: RelayService,
        fake_controller: ServedFakeController,
        controller_session: str,
        project: Project,
    ) -> None:
        """The ruling on the wall: a pass `failed` there with its nudge owed
        is not at its end."""
        run, _, _ = _done_run(session, container, project)
        give_debrief(session, run)
        asking = _pass_of(session, container, project, run, controller_session)
        _send(relays, session, asking, "/pre-rule")
        _turn_of(
            fake_controller, controller_session, raw_turn("turn_wall"), "error", LIMIT
        )
        _relay(relays, asking)
        assert asking.state_code is SessionState.FAILED
        assert asking.nudge_owed_at is not None
        assert _debrief_notices(session, project) == []

        # The nudge's turn, as its send leaves the Session.
        asking.nudge_owed_at = None
        session.flush()
        _send(relays, session, asking, "The subscription quota ran out.")
        _turn_of(fake_controller, controller_session, raw_turn("turn_text"))
        _relay(relays, asking)

        [notice] = _debrief_notices(session, project)
        assert session.get_one(Work, run.id).debrief_notice_id == notice.id


class TestDebriefNoticeAtAStopMadeElsewhere:
    """A pass stopped under its turn by a stop made elsewhere, which nothing
    retries, has the debrief's notice of the run it followed placed once the
    stop commits, on the start's loop for it; one the store's update stopped
    already keeps that stop, whose lift's retry places it (F26.12; DB 609,
    281; decision 85, "Every way the pass can end places the notice")."""

    LINES = "Its first stop: the suite lock was held for forty minutes."

    @pytest.fixture
    def fake_controller(self) -> Iterator[_Settling]:
        fake = _Settling(keepalive_seconds=0.2)
        try:
            yield fake
        finally:
            fake.close()

    @pytest.fixture
    def starts(
        self, container: ServiceContainer, relays: RelayService
    ) -> SessionStartService:
        """The start the relays reach through the container."""
        starts: SessionStartService = container.session_start_service()
        return starts

    @pytest.fixture
    def run(
        self, session: DbSession, container: ServiceContainer, project: Project
    ) -> models.Session:
        """A worker's done run whose debrief completes."""
        run, _, _ = _done_run(session, container, project)
        give_debrief(session, run)
        return run

    @pytest.fixture
    def asking(
        self,
        session: DbSession,
        container: ServiceContainer,
        relays: RelayService,
        project: Project,
        run: models.Session,
        controller_session: str,
    ) -> models.Session:
        """The pass after the run's turn, its turn in flight."""
        asking = _pass_of(session, container, project, run, controller_session)
        _send(relays, session, asking, "/pre-rule")
        return asking

    def _placed(
        self,
        db: DbSession,
        project: Project,
        run: models.Session,
        asking: models.Session,
        asked: dict[str, LoopRun],
    ) -> Item:
        """The notice the stop's loop places, asked for and not yet run,
        placed by the run the stop handed the supervisor."""
        assert (asking.state_code, asking.stopped_by_user_id) == (
            SessionState.STOPPED,
            None,
        )
        name = f"{START_JOB}:{PASS_STOPPED_KEY}:{asking.id}"
        assert name in asked
        assert _debrief_notices(db, project) == []
        asked[name](LoopHandle(name))
        [notice] = _debrief_notices(db, project)
        assert db.get_one(Work, run.id).debrief_notice_id == notice.id
        assert notice.seq == db.get_one(Item, asking.id).seq + 1
        return notice

    @pytest.mark.parametrize("status", ["stopped", "deleting", "error"])
    def test_an_environment_that_settles_stopped_under_the_pass_places_it(
        self,
        session: DbSession,
        container: ServiceContainer,
        relays: RelayService,
        starts: SessionStartService,
        fake_controller: _Settling,
        project: Project,
        run: models.Session,
        asking: models.Session,
        monkeypatch: pytest.MonkeyPatch,
        status: EnvironmentStatus,
    ) -> None:
        """Without Pilot's lines, as a failure places it."""
        fake_controller.set_status(ENV, status)
        asked = loops_asked(starts._supervisor, monkeypatch)

        _relay(relays, asking)

        notice = self._placed(session, project, run, asking, asked)
        assert _notable(container, project, notice) == []

    def test_an_environment_gone_while_waited_for_places_it_with_the_lines_written(
        self,
        session: DbSession,
        container: ServiceContainer,
        relays: RelayService,
        starts: SessionStartService,
        fake_controller: _Settling,
        project: Project,
        run: models.Session,
        asking: models.Session,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        container.pilot_store_service().write_notable(
            Brain(asking.id, project.id, "job"), self.LINES
        )
        fake_controller.set_status(ENV, "stopping")
        fake_controller.script = [None]
        asked = loops_asked(starts._supervisor, monkeypatch)

        _relay(relays, asking)

        notice = self._placed(session, project, run, asking, asked)
        assert _notable(container, project, notice) == [self.LINES]

    def test_an_environment_the_resume_does_not_find_places_it(
        self,
        session: DbSession,
        relays: RelayService,
        starts: SessionStartService,
        fake_controller: _Settling,
        project: Project,
        run: models.Session,
        asking: models.Session,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        fake_controller.remove_environment(ENV)
        asked = loops_asked(starts._supervisor, monkeypatch)

        _relay(relays, asking)

        self._placed(session, project, run, asking, asked)

    def test_a_turn_interrupted_from_elsewhere_places_it_at_the_turns_end(
        self,
        session: DbSession,
        container: ServiceContainer,
        relays: RelayService,
        fake_controller: _Settling,
        controller_session: str,
        project: Project,
        run: models.Session,
        asking: models.Session,
    ) -> None:
        """An interrupt no stop of Pilot's made finds the pass `running`:
        it stops by no one, and the lift retries Pilot's stops alone."""
        _turn_of(
            fake_controller, controller_session, raw_turn("turn_text"), "interrupted"
        )

        _relay(relays, asking)

        assert (asking.state_code, asking.stopped_by_user_id) == (
            SessionState.STOPPED,
            None,
        )
        [notice] = _debrief_notices(session, project)
        assert session.get_one(Work, run.id).debrief_notice_id == notice.id
        assert notice.seq == session.get_one(Item, asking.id).seq + 1
        assert _notable(container, project, notice) == []

    def test_a_pass_the_stores_update_stopped_already_keeps_that_stop(
        self,
        session: DbSession,
        relays: RelayService,
        starts: SessionStartService,
        fake_controller: _Settling,
        project: Project,
        asking: models.Session,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """DB 281: its lift retries it, and the retry's end places the
        notice; a stop a person made keeps what it placed."""
        stopped_at = _stopped(asking)
        session.flush()
        fake_controller.set_status(ENV, "stopped")
        asked = loops_asked(starts._supervisor, monkeypatch)

        _relay(relays, asking)

        assert asking.turn_ended_at is not None
        assert asking.stopped_at == stopped_at
        assert f"{START_JOB}:{PASS_STOPPED_KEY}:{asking.id}" not in asked
        assert _debrief_notices(session, project) == []

    def test_a_job_of_another_trigger_stopped_elsewhere_asks_for_none(
        self,
        session: DbSession,
        container: ServiceContainer,
        relays: RelayService,
        starts: SessionStartService,
        fake_controller: _Settling,
        project: Project,
        controller_session: str,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        _environment_row(session)
        setup = _agent_session(session, project, controller_session)
        setup.kind_code = "job"
        session.flush()
        container.record_service().place_work(
            project, setup, "Setting up the project", trigger=WorkTrigger.SETUP
        )
        _send(relays, session, setup, "/setup")
        fake_controller.set_status(ENV, "stopped")
        asked = loops_asked(starts._supervisor, monkeypatch)

        _relay(relays, setup)

        assert setup.state_code is SessionState.STOPPED
        assert not [name for name in asked if PASS_STOPPED_KEY in name]


class TestDebriefNoticeAfterARestart:
    """A pass's turn cut by its environment's restart is carried on as any
    job's is, never by the restart's turn a work item gets, so one that then
    ends with no text and no tool call ends `idle`, its pass's end, which
    places the notice: the failure of a turn that came back empty is a work
    item's alone (F71; DB 609)."""

    def test_a_resume_carries_a_pass_on_with_no_restarts_turn(
        self,
        session: DbSession,
        container: ServiceContainer,
        relays: RelayService,
        fake_controller: ServedFakeController,
        controller_session: str,
        project: Project,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        project.state_code, project.slug = ProjectState.OPEN, "soup-club"
        run, _, _ = _done_run(session, container, project)
        asking = _pass_of(session, container, project, run, controller_session)
        asking.cwd = "/work/PilotProjects"
        session.flush()
        _send(relays, session, asking, "/pre-rule")
        fake_controller.restart(ENV)
        fake_controller.set_status(ENV, "running")
        # The box the re-create keeps: the store's repo and the project's
        # folder.
        fake_controller.put_file(ENV, "/work/PilotProjects/CLAUDE.md", b"# Pilot\n")
        fake_controller.put_file(ENV, "/work/Projects/soup-club/plan.json", b"{}")
        handle = LoopHandle(f"relay:{asking.id}")
        resume = relays._resume

        def resume_once(*args: Any) -> None:
            resume(*args)
            handle._request_stop()

        monkeypatch.setattr(relays, "_resume", resume_once)

        relays.relay(asking.id, handle)

        carried_on = session.scalars(
            select(Turn).where(Turn.session_id == asking.id).order_by(Turn.seq.desc())
        ).first()
        assert carried_on is not None
        assert carried_on.cause_code is TurnCause.CARRY_ON
        assert not is_restarted(carried_on)

    def test_a_pass_carried_on_that_ends_empty_ends_idle_and_places_it(
        self,
        session: DbSession,
        container: ServiceContainer,
        relays: RelayService,
        fake_controller: ServedFakeController,
        controller_session: str,
        project: Project,
    ) -> None:
        run, _, _ = _done_run(session, container, project)
        give_debrief(session, run)
        asking = _pass_of(session, container, project, run, controller_session)
        turn = _send(relays, session, asking, CONTINUE)
        _turn_of(fake_controller, controller_session, _turn_saying(), result="")

        _relay(relays, asking)

        assert (asking.state_code, turn.error) == (SessionState.IDLE, None)
        [notice] = _debrief_notices(session, project)
        assert session.get_one(Work, run.id).debrief_notice_id == notice.id


class TestClarificationRun:
    """The pass's questions go to the writer as one clarification run when its
    job ends, failed too, a Stop placing none; the run's turn's final text is
    its reply; a failed run gets no job (design 3 §6.4; DB 254 to 256; V07)."""

    @pytest.mark.parametrize(
        ("outcome", "state"),
        [("success", SessionState.IDLE), ("error", SessionState.FAILED)],
    )
    def test_a_pass_asking_across_two_documents_gets_one_run_with_every_question(
        self,
        session: DbSession,
        container: ServiceContainer,
        relays: RelayService,
        fake_controller: ServedFakeController,
        controller_session: str,
        project: Project,
        outcome: FinishOutcome,
        state: SessionState,
    ) -> None:
        run, cut_over, drain = _done_run(session, container, project)
        asking = _pass_of(session, container, project, run, controller_session)
        _send(relays, session, asking, "/pre-rule")
        brain = Brain(asking.id, project.id, "job")
        container.pilot_store_service().ask_writer(
            brain, f"{drain.id}/Q1", "Whose broker?"
        )
        container.pilot_store_service().ask_writer(
            brain, f"{cut_over.id}/D1", "Which Friday?"
        )
        _turn_of(fake_controller, controller_session, raw_turn("turn_text"), outcome)

        _relay(relays, asking)

        assert asking.state_code is state
        [clarification] = _clarifications(session, asking)
        clarifying = session.get_one(models.Session, clarification.id)
        assert (clarifying.kind_code, clarifying.conversation_id) == (
            "work",
            CAMP,
        )
        assert session.get_one(Item, clarifying.id).title == (
            "Clarify cut-over.md and drain.md"
        )
        [first] = _turns(session, clarifying)
        assert first.message == (
            f"Pilot asks about {CUT_OVER}:\n"
            "- D1: Which Friday?\n"
            "\n"
            f"Pilot asks about {DRAIN}:\n"
            "- Q1: Whose broker?\n"
            "\n"
            "Answer each under a heading per block id (`## D1`, `## Q1`); register"
            " nothing, start nothing; then end your turn."
        )

    def test_a_pass_asking_nothing_gets_none(
        self,
        session: DbSession,
        container: ServiceContainer,
        relays: RelayService,
        fake_controller: ServedFakeController,
        controller_session: str,
        project: Project,
    ) -> None:
        run, _, _ = _done_run(session, container, project)
        asking = _pass_of(session, container, project, run, controller_session)
        _send(relays, session, asking, "/pre-rule")
        _turn_of(fake_controller, controller_session, raw_turn("turn_text"))

        _relay(relays, asking)

        assert asking.state_code is SessionState.IDLE
        assert _clarifications(session, asking) == []

    @pytest.mark.parametrize(
        ("outcome", "state"),
        [("success", SessionState.IDLE), ("interrupted", SessionState.STOPPED)],
    )
    def test_a_pass_that_ends_or_is_interrupted_hands_its_documents_blocks(
        self,
        session: DbSession,
        container: ServiceContainer,
        relays: RelayService,
        fake_controller: ServedFakeController,
        controller_session: str,
        project: Project,
        outcome: FinishOutcome,
        state: SessionState,
    ) -> None:
        """The Blocks of the documents the pass went over become the
        person's at its turn's end (DB decision 79, Block's `handed_at`)."""
        run, cut_over, _ = _done_run(session, container, project)
        asking = _pass_of(session, container, project, run, controller_session)
        _send(relays, session, asking, "/pre-rule")
        _turn_of(fake_controller, controller_session, raw_turn("turn_text"), outcome)

        _relay(relays, asking)

        assert asking.state_code is state
        session.expire_all()
        block = session.scalars(
            select(Block).where(
                Block.document_id == cut_over.id, Block.local_id == "D1"
            )
        ).one()
        assert asking.turn_ended_at is not None
        assert block.handed_at == asking.turn_ended_at

    @pytest.mark.parametrize("stop", ["interrupted", "stopped"])
    def test_a_pass_stopped_after_asking_gets_none(
        self,
        session: DbSession,
        container: ServiceContainer,
        relays: RelayService,
        fake_controller: ServedFakeController,
        controller_session: str,
        project: Project,
        person: User,
        stop: str,
    ) -> None:
        """A Stop places none (DB 254): an interrupt with no one's Stop, or a
        person's under the turn."""
        run, cut_over, _ = _done_run(session, container, project)
        asking = _pass_of(session, container, project, run, controller_session)
        _send(relays, session, asking, "/pre-rule")
        container.pilot_store_service().ask_writer(
            Brain(asking.id, project.id, "job"), f"{cut_over.id}/D1", "Which Friday?"
        )
        if stop == "stopped":
            _stopped(asking, person)
            session.flush()
        _turn_of(
            fake_controller, controller_session, raw_turn("turn_text"), "interrupted"
        )

        _relay(relays, asking)

        assert asking.state_code is SessionState.STOPPED
        assert _clarifications(session, asking) == []

    def test_its_turns_final_text_is_its_reply_and_its_job_the_writer_answered(
        self,
        session: DbSession,
        container: ServiceContainer,
        relays: RelayService,
        fake_controller: ServedFakeController,
        controller_session: str,
        controller_client: ControllerClient,
        project: Project,
    ) -> None:
        run, _, _ = _done_run(session, container, project)
        asking = _pass_of(session, container, project, run, None)
        carrying_on = _carrying_on(controller_client, CAMP)
        clarifying = _agent_session(session, project, carrying_on)
        clarifying.conversation_id = CAMP
        session.flush()
        container.record_service().place_work(
            project, clarifying, "Clarify cut-over.md"
        )
        session.add(ClarificationRun(id=clarifying.id, pass_id=asking.id))
        session.flush()
        turn = _send(relays, session, clarifying, "Pilot asks about …")
        _turn_of(fake_controller, carrying_on, raw_turn("turn_text"), result=REPLY)

        _relay(relays, clarifying)

        [clarification] = _clarifications(session, asking)
        assert (clarification.reply, clarification.replied_at) == (
            REPLY,
            turn.ended_at,
        )
        # The job after a worker's turn, its trigger item the run (DB 256).
        [job] = session.scalars(
            select(Work).where(Work.trigger_item_id == clarifying.id)
        )
        assert job.trigger_code is WorkTrigger.WORKER_TURN_ENDED
        assert _jobs_after(session, clarifying.id) == ["Deciding what is next"]
        assert (
            container.brief_service()
            .job(project, job, turn.ended_at, turn.ended_at)
            .startswith("/pre-rule\n\nPilot's brief · the writer answered ·")
        )

    @pytest.mark.parametrize("outcome", ["error", "ended", "interrupted"])
    def test_a_failed_run_has_no_reply_and_gets_no_job(
        self,
        session: DbSession,
        container: ServiceContainer,
        relays: RelayService,
        fake_controller: ServedFakeController,
        controller_session: str,
        controller_client: ControllerClient,
        project: Project,
        outcome: FinishOutcome,
    ) -> None:
        """A run whose turn failed or was interrupted gets no job, as any run
        (DB 256); its questions stand beside the asks."""
        run, _, _ = _done_run(session, container, project)
        asking = _pass_of(session, container, project, run, None)
        carrying_on = _carrying_on(controller_client, CAMP)
        clarifying = _agent_session(session, project, carrying_on)
        clarifying.conversation_id = CAMP
        session.flush()
        container.record_service().place_work(
            project, clarifying, "Clarify cut-over.md"
        )
        session.add(ClarificationRun(id=clarifying.id, pass_id=asking.id))
        session.flush()
        _send(relays, session, clarifying, "Pilot asks about …")
        _turn_of(
            fake_controller,
            carrying_on,
            raw_turn("turn_text"),
            outcome,
            result=REPLY,
        )

        _relay(relays, clarifying)

        [clarification] = _clarifications(session, asking)
        assert (clarification.reply, clarification.replied_at) == (None, None)
        assert _jobs_after(session, clarifying.id) == []
