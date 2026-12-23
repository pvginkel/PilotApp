"""The relay at a turn's end and the usage: the Turn's tokens and cost (F135.9), a work item's end on a `halted:` line and without it (F135.3, F141.3), and a turn ended at the quota wall (F135.3). The relay's run is called as its loop calls it, once the fake holds the turn."""

import json
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from dependency_injector import providers
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app import models
from app.app_config import HaltSetting
from app.engine.bus import EngineEvent, ProjectChanged, WorkMoved
from app.models import (
    ClarificationRun,
    Project,
    TokenCount,
    Turn,
    UsageReading,
    WindowShare,
    Work,
)
from app.models.reference import SessionState, UsageWindow, WorkTrigger
from app.services.container import ServiceContainer
from app.services.controller_client import ControllerClient
from app.services.fake_controller_state import FinishOutcome
from app.services.halt_file_service import HaltFileService
from app.services.job_service import NEXT_TITLE
from app.services.pilot_store_brain import Brain
from app.services.relay_service import RelayService
from app.services.session_start_held import START_JOB
from app.services.session_start_resume import NUDGE_KEY
from app.services.start_gate import WorkSlots
from app.services.token_counts import CACHE_READ, CACHE_WRITE, INPUT, OUTPUT
from app.services.usage_halts import UsageHalts
from tests.services.relay.support import (
    CAMP,
    LIMIT,
    NOTES,
    REPLY,
    _agent_session,
    _carrying_on,
    _clarifications,
    _done_run,
    _item_done,
    _jobs_after,
    _moves,
    _opened,
    _pass_of,
    _project_chat,
    _read_requested,
    _relay,
    _send,
    _turn_of,
)
from tests.support.fake_controller import ServedFakeController, raw_turn
from tests.support.supervisor import Supervise

pytestmark = pytest.mark.usefixtures("store")


def _spent(db: DbSession, turn: Turn) -> tuple[dict[str, int], Decimal | None]:
    """The Turn's Token Counts by kind, and its cost."""
    counts = db.execute(
        select(TokenCount.token_kind_code, TokenCount.tokens).where(
            TokenCount.turn_id == turn.id
        )
    ).all()
    return dict(counts), turn.cost


def _tokens(
    input_tokens: int, cache_write: int, cache_read: int, output: int
) -> dict[str, int]:
    return {
        INPUT: input_tokens,
        CACHE_WRITE: cache_write,
        CACHE_READ: cache_read,
        OUTPUT: output,
    }


class TestRelayTokens:
    """Each Turn keeps the tokens its run used per kind and the cost it
    reports, from `claude`'s `result` line, written as the line is recorded:
    `modelUsage` summed over every model, sub-agents included, less what the
    conversation reported before the Turn (F135.9; DB 272, 273, 275; V17)."""

    @pytest.mark.parametrize("kind", ["work", "job", "chat"])
    def test_every_session_kinds_turn_keeps_its_result_lines_counts_and_cost(
        self,
        session: DbSession,
        container: ServiceContainer,
        relays: RelayService,
        fake_controller: ServedFakeController,
        controller_session: str,
        project: Project,
        idle: models.Session,
        kind: str,
    ) -> None:
        idle.kind_code = kind
        session.flush()
        if kind == "job":
            # A job is placed with its Work.
            container.record_service().place_work(
                project, idle, "Setting up", trigger=WorkTrigger.SETUP
            )
        if kind == "chat":
            _project_chat(session, idle)
        turn = _send(relays, session, idle)
        _turn_of(fake_controller, controller_session, raw_turn("turn_text"))

        _relay(relays, idle)

        assert _spent(session, turn) == (_tokens(3, 350, 1200, 11), Decimal("0.0021"))

    def test_a_sub_agents_calls_count_with_the_main_threads(
        self,
        session: DbSession,
        relays: RelayService,
        fake_controller: ServedFakeController,
        controller_session: str,
        idle: models.Session,
    ) -> None:
        turn = _send(relays, session, idle)
        _turn_of(fake_controller, controller_session, raw_turn("turn_subagent"))

        _relay(relays, idle)

        assert _spent(session, turn) == (
            _tokens(12, 2150, 2400, 49),
            Decimal("0.0043"),
        )

    def test_a_resumed_turn_keeps_its_own_figures(
        self,
        session: DbSession,
        relays: RelayService,
        fake_controller: ServedFakeController,
        controller_session: str,
        idle: models.Session,
    ) -> None:
        """The second turn's run resumes the conversation, so its `result`
        line reports the conversation's figures so far (V08)."""
        first = _send(relays, session, idle)
        _turn_of(fake_controller, controller_session, raw_turn("turn_text"))
        _relay(relays, idle)
        second = _send(relays, session, idle)
        _turn_of(fake_controller, controller_session, raw_turn("turn_resumed"))

        _relay(relays, idle)

        assert _spent(session, first) == (_tokens(3, 350, 1200, 11), Decimal("0.0021"))
        assert _spent(session, second) == (_tokens(3, 120, 1550, 9), Decimal("0.0008"))

    def test_a_turn_carrying_the_conversation_on_in_a_new_session_keeps_its_own(
        self,
        session: DbSession,
        relays: RelayService,
        fake_controller: ServedFakeController,
        controller_session: str,
        controller_client: ControllerClient,
        project: Project,
        idle: models.Session,
    ) -> None:
        """A continuation, a wait's later run: the conversation spans its
        Sessions."""
        _send(relays, session, idle)
        _turn_of(fake_controller, controller_session, raw_turn("turn_text"))
        _relay(relays, idle)
        carrying_on = _carrying_on(controller_client, CAMP)
        continuation = _agent_session(session, project, carrying_on)
        continuation.conversation_id = CAMP
        session.flush()
        turn = _send(relays, session, continuation)
        _turn_of(fake_controller, carrying_on, raw_turn("turn_resumed"))

        _relay(relays, continuation)

        assert _spent(session, turn) == (_tokens(3, 120, 1550, 9), Decimal("0.0008"))

    def test_a_runs_last_result_line_stands(
        self,
        session: DbSession,
        relays: RelayService,
        fake_controller: ServedFakeController,
        controller_session: str,
        idle: models.Session,
    ) -> None:
        """A backgrounded task wakes the run again after a `result` line; each
        line carries the run's figures so far."""
        lines = raw_turn("turn_text")
        earlier = {
            **json.loads(lines[-1]),
            "total_cost_usd": 0.0011,
            "modelUsage": {"claude-example-1": {"inputTokens": 2, "outputTokens": 5}},
        }
        turn = _send(relays, session, idle)
        _turn_of(
            fake_controller,
            controller_session,
            [*lines[:-1], json.dumps(earlier), lines[-1]],
        )

        _relay(relays, idle)

        assert _spent(session, turn) == (_tokens(3, 350, 1200, 11), Decimal("0.0021"))

    def test_a_turn_at_the_wall_spent_nothing(
        self,
        session: DbSession,
        relays: RelayService,
        fake_controller: ServedFakeController,
        controller_session: str,
        idle: models.Session,
    ) -> None:
        turn = _send(relays, session, idle)
        _turn_of(
            fake_controller, controller_session, raw_turn("turn_wall"), "error", LIMIT
        )

        _relay(relays, idle)

        assert _spent(session, turn) == (_tokens(0, 0, 0, 0), Decimal("0"))

    def test_a_turn_cut_before_claude_printed_its_result_line_keeps_none(
        self,
        session: DbSession,
        relays: RelayService,
        fake_controller: ServedFakeController,
        controller_session: str,
        idle: models.Session,
    ) -> None:
        lines = [
            line
            for line in raw_turn("turn_text")
            if json.loads(line)["type"] != "result"
        ]
        turn = _send(relays, session, idle)
        _turn_of(fake_controller, controller_session, lines, "interrupted", "")

        _relay(relays, idle)

        assert turn.ended_at is not None
        assert _spent(session, turn) == ({}, None)


def _usage(db: DbSession, *, week: float, five_hour: float = 0.1) -> None:
    """A fresh Usage Reading recorded now with these shares."""
    now = datetime.now(UTC)
    reading = UsageReading(taken_at=now, received_at=now, stale=False)
    db.add(reading)
    db.flush()
    db.add_all(
        WindowShare(
            reading_id=reading.id,
            window_code=window,
            share=share,
            resets_at=now + timedelta(days=1),
        )
        for window, share in (
            (UsageWindow.SEVEN_DAY, week),
            (UsageWindow.FIVE_HOUR, five_hour),
        )
    )
    db.flush()


def _no_new_work(container: ServiceContainer, supervise: Supervise) -> None:
    """The container's halt files on halts whose settings are both no new
    work: no file is wanted under them."""
    settings = {
        "week_halt": HaltSetting.NO_NEW_WORK,
        "five_hour_halt": HaltSetting.NO_NEW_WORK,
    }
    halt_files = HaltFileService(
        container=container,
        supervisor=supervise(container)[0],
        usage_halts=UsageHalts(
            week_limit=0.9,
            week_allowance=0.05,
            week_second_limit=0.98,
            five_hour_limit=0.75,
            **settings,
        ),
        work_slots=WorkSlots(work_max=3, project_max=3),
        **settings,
    )
    container.halt_file_service.override(providers.Object(halt_files))


HALTED = "Two of the four badges are renamed.\n\nhalted: before the third badge"
"""A last message on whose `halted:` line a turn ended."""

FINISHED = "All four badges are renamed."


def _holding(db: DbSession, project: Project, cause: str) -> None:
    """What `cause` names holds from now on: a usage halt, the project's
    pause, both, or nothing."""
    _usage(
        db,
        week=0.95 if cause in ("week", "both") else 0.5,
        five_hour=0.8 if cause == "five-hour" else 0.1,
    )
    project.paused = cause in ("pause", "both")
    db.flush()


def _nudges_asked(container: ServiceContainer) -> bool:
    """Whether the nudges' loop was asked for: it waits for a STARTUP that
    never fires here, and a second ask of it is none."""
    supervisor = container.session_start_service()._supervisor
    return not supervisor.start_loop(START_JOB, lambda handle: None, key=NUDGE_KEY)


def _last_words(db: DbSession, run: models.Session) -> str:
    """What the brief of the job after the run's turn quotes of its last
    message, the run having registered nothing."""
    brief = db.scalars(
        select(Turn.message)
        .join(Work, Work.id == Turn.session_id)
        .where(Work.trigger_item_id == run.id, Turn.seq == 1)
    ).one()
    lines = brief.partition("Its final message, whole:\n")[2].split("\n\n")[0]
    return "\n".join(line.removeprefix(">").strip() for line in lines.split("\n"))


class TestRelayHaltedEnd:
    """A work item's turn that ends well on a `halted:` line leaves it open,
    `idle`, waiting on nobody, its nudge owed, whatever holds then; one that
    ends without the line is done, under a usage halt and its project's pause
    too (F135.3, F141.3; D379, D380; DB 232)."""

    @pytest.mark.parametrize("cause", ["week", "five-hour", "pause", "both", "nothing"])
    def test_on_the_line_it_stays_open_its_nudge_owed_and_nothing_of_a_done_end_happens(
        self,
        session: DbSession,
        container: ServiceContainer,
        relays: RelayService,
        fake_controller: ServedFakeController,
        controller_session: str,
        project: Project,
        work_item: models.Session,
        engine_events: list[EngineEvent],
        cause: str,
    ) -> None:
        container.document_service().register(project, work_item, NOTES)
        _holding(session, project, cause)
        turn = _send(relays, session, work_item)
        opened = _opened(relays)
        _turn_of(
            fake_controller, controller_session, raw_turn("turn_text"), result=HALTED
        )
        engine_events.clear()

        _relay(relays, work_item)

        assert work_item.state_code is SessionState.IDLE
        assert work_item.nudge_owed_at == turn.ended_at is not None
        assert (turn.error, work_item.current_line) == (None, None)
        assert _item_done(session, work_item) == (None, None, None)
        # Its documents await the end of the run, and the job after it too.
        assert not _read_requested(relays, work_item)
        assert _jobs_after(session, work_item.id) == []
        # The nudge goes at once where nothing holds it.
        assert _nudges_asked(container)
        # Its slot opens, and its halt file goes (`WorkSlots.left`); its
        # line moves, and no job after it is placed.
        assert opened.calls == 1
        assert _moves(engine_events)[-2:] == [
            WorkMoved(project.id, work_item.id),
            ProjectChanged(project.id),
        ]

    @pytest.mark.parametrize("cause", ["week", "five-hour", "pause", "both"])
    def test_without_the_line_it_is_done_whatever_holds_and_the_job_after_it_placed(
        self,
        session: DbSession,
        container: ServiceContainer,
        relays: RelayService,
        fake_controller: ServedFakeController,
        controller_session: str,
        project: Project,
        work_item: models.Session,
        cause: str,
    ) -> None:
        _holding(session, project, cause)
        turn = _send(relays, session, work_item)
        _turn_of(
            fake_controller, controller_session, raw_turn("turn_text"), result=FINISHED
        )

        _relay(relays, work_item)

        assert (work_item.state_code, work_item.nudge_owed_at) == (
            SessionState.IDLE,
            None,
        )
        assert _item_done(session, work_item) == (turn.ended_at, "turn_ended", None)
        assert _jobs_after(session, work_item.id) == [NEXT_TITLE]
        assert not _nudges_asked(container)

    @pytest.mark.parametrize("cause", ["week", "pause"])
    def test_without_the_line_its_documents_are_read_whatever_holds(
        self,
        session: DbSession,
        container: ServiceContainer,
        relays: RelayService,
        fake_controller: ServedFakeController,
        controller_session: str,
        project: Project,
        work_item: models.Session,
        cause: str,
    ) -> None:
        container.document_service().register(project, work_item, NOTES)
        _holding(session, project, cause)
        _send(relays, session, work_item)
        _turn_of(fake_controller, controller_session, raw_turn("turn_text"))

        _relay(relays, work_item)

        assert _read_requested(relays, work_item)
        # The job after its turn waits for the read.
        assert _jobs_after(session, work_item.id) == []

    @pytest.mark.parametrize(
        ("outcome", "state"),
        [("error", SessionState.FAILED), ("interrupted", SessionState.STOPPED)],
    )
    def test_a_turn_that_did_not_end_well_owes_no_nudge(
        self,
        session: DbSession,
        relays: RelayService,
        fake_controller: ServedFakeController,
        controller_session: str,
        project: Project,
        work_item: models.Session,
        outcome: FinishOutcome,
        state: SessionState,
    ) -> None:
        """It waits on a person, the line in its last message or not (F125,
        F67)."""
        _holding(session, project, "both")
        _send(relays, session, work_item)
        _turn_of(
            fake_controller,
            controller_session,
            raw_turn("turn_text"),
            outcome,
            HALTED,
        )

        _relay(relays, work_item)

        assert (work_item.state_code, work_item.nudge_owed_at) == (state, None)

    @pytest.mark.parametrize("on_the_line", [True, False])
    def test_under_no_new_work_the_line_alone_decides_too(
        self,
        session: DbSession,
        container: ServiceContainer,
        relays: RelayService,
        supervise: Supervise,
        fake_controller: ServedFakeController,
        controller_session: str,
        project: Project,
        work_item: models.Session,
        on_the_line: bool,
    ) -> None:
        """No halt file is written under no new work (F135.6), and a run may
        halt for a usage limit all the same."""
        _no_new_work(container, supervise)
        _usage(session, week=0.95, five_hour=0.8)
        turn = _send(relays, session, work_item)
        _turn_of(
            fake_controller,
            controller_session,
            raw_turn("turn_text"),
            result=HALTED if on_the_line else FINISHED,
        )

        _relay(relays, work_item)

        assert work_item.state_code is SessionState.IDLE
        if on_the_line:
            assert work_item.nudge_owed_at == turn.ended_at
            assert _item_done(session, work_item) == (None, None, None)
            assert _jobs_after(session, work_item.id) == []
        else:
            assert work_item.nudge_owed_at is None
            assert _item_done(session, work_item) == (
                turn.ended_at,
                "turn_ended",
                None,
            )
            assert _jobs_after(session, work_item.id) == [NEXT_TITLE]

    @pytest.mark.parametrize("cause", ["week", "pause"])
    def test_a_jobs_turn_ends_done_on_the_line_too_with_no_nudge(
        self,
        session: DbSession,
        container: ServiceContainer,
        relays: RelayService,
        fake_controller: ServedFakeController,
        controller_session: str,
        project: Project,
        cause: str,
    ) -> None:
        """No halt holds a job (F135); a job's turn under the pause runs to
        its end, done (F141.3)."""
        run, _, _ = _done_run(session, container, project)
        job = _pass_of(session, container, project, run, controller_session)
        _holding(session, project, cause)
        turn = _send(relays, session, job, "/pre-rule")
        _turn_of(
            fake_controller, controller_session, raw_turn("turn_text"), result=HALTED
        )

        _relay(relays, job)

        assert (job.state_code, job.nudge_owed_at) == (SessionState.IDLE, None)
        assert _item_done(session, job) == (turn.ended_at, "turn_ended", None)

    def test_a_chats_turn_on_the_line_owes_no_nudge(
        self,
        session: DbSession,
        relays: RelayService,
        fake_controller: ServedFakeController,
        controller_session: str,
        project: Project,
        idle: models.Session,
    ) -> None:
        """D096: a chat is never nudged."""
        _project_chat(session, idle)
        _holding(session, project, "both")
        _send(relays, session, idle)
        _turn_of(
            fake_controller, controller_session, raw_turn("turn_text"), result=HALTED
        )

        _relay(relays, idle)

        assert (idle.state_code, idle.nudge_owed_at) == (SessionState.IDLE, None)

    def test_a_clarification_run_that_halted_has_replied_only_at_the_end_that_makes_it_done(
        self,
        session: DbSession,
        container: ServiceContainer,
        relays: RelayService,
        fake_controller: ServedFakeController,
        controller_session: str,
        controller_client: ControllerClient,
        project: Project,
    ) -> None:
        """DB 255: written once, the final text of the turn that did the
        work; a halted turn's is no answer."""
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
        _usage(session, week=0.95)
        _send(relays, session, clarifying, "Pilot asks about …")
        _turn_of(fake_controller, carrying_on, raw_turn("turn_text"), result=HALTED)
        _relay(relays, clarifying)
        [clarification] = _clarifications(session, asking)
        assert (clarification.reply, clarification.replied_at) == (None, None)
        assert _jobs_after(session, clarifying.id) == []

        _usage(session, week=0.5)
        # The nudge's turn, as its send leaves the Session.
        clarifying.nudge_owed_at = None
        session.flush()
        nudged = _send(relays, session, clarifying, "The subscription quota ran out.")
        _turn_of(fake_controller, carrying_on, raw_turn("turn_text"), result=REPLY)
        _relay(relays, clarifying)

        [clarification] = _clarifications(session, asking)
        assert (clarification.reply, clarification.replied_at) == (
            REPLY,
            nudged.ended_at,
        )
        assert _item_done(session, clarifying) == (
            nudged.ended_at,
            "turn_ended",
            None,
        )
        assert _jobs_after(session, clarifying.id) == ["Deciding what is next"]

    def test_the_brief_after_a_run_that_finished_under_a_halt_quotes_its_last_message(
        self,
        session: DbSession,
        relays: RelayService,
        fake_controller: ServedFakeController,
        controller_session: str,
        project: Project,
        work_item: models.Session,
    ) -> None:
        """P-657: the last message of the turn that did the work."""
        _holding(session, project, "week")
        _send(relays, session, work_item)
        _turn_of(
            fake_controller, controller_session, raw_turn("turn_text"), result=FINISHED
        )

        _relay(relays, work_item)

        assert _last_words(session, work_item) == FINISHED

    def test_the_brief_after_a_halted_run_quotes_the_nudges_turn_that_finished_it(
        self,
        session: DbSession,
        relays: RelayService,
        fake_controller: ServedFakeController,
        controller_session: str,
        project: Project,
        work_item: models.Session,
    ) -> None:
        _holding(session, project, "week")
        _send(relays, session, work_item)
        _turn_of(
            fake_controller, controller_session, raw_turn("turn_text"), result=HALTED
        )
        _relay(relays, work_item)
        _holding(session, project, "nothing")
        # The nudge's turn, as its send leaves the Session.
        work_item.nudge_owed_at = None
        session.flush()
        _send(relays, session, work_item, "The subscription quota ran out.")
        _turn_of(
            fake_controller, controller_session, raw_turn("turn_text"), result=FINISHED
        )

        _relay(relays, work_item)

        assert _last_words(session, work_item) == FINISHED


def _wall_lines(sign: str) -> list[str]:
    """The invented turn at the wall, its stream showing it by `sign`: its
    `rate_limit_event` and its `result` line, the event alone, or the result's
    limit error alone."""
    dropped = {"both": None, "event": "result", "result": "rate_limit_event"}[sign]
    return [
        line for line in raw_turn("turn_wall") if json.loads(line)["type"] != dropped
    ]


class TestRelayWall:
    """A work item's or a job's turn that ends in error, its stream showing
    the quota wall, is `failed` with its nudge owed from its end, and a pass
    puts no question to the writer then; a chat's never is (the ruling on the
    wall; F135.3; DB 232, 254; V24, V25)."""

    @pytest.mark.parametrize("sign", ["both", "event", "result"])
    def test_a_work_items_turn_dead_at_the_wall_fails_its_nudge_owed(
        self,
        session: DbSession,
        relays: RelayService,
        fake_controller: ServedFakeController,
        controller_session: str,
        work_item: models.Session,
        sign: str,
    ) -> None:
        turn = _send(relays, session, work_item)
        opened = _opened(relays)
        _turn_of(fake_controller, controller_session, _wall_lines(sign), "error", LIMIT)

        _relay(relays, work_item)

        assert work_item.state_code is SessionState.FAILED
        assert work_item.nudge_owed_at == turn.ended_at is not None
        assert turn.error == LIMIT
        assert _item_done(session, work_item) == (None, None, None)
        assert opened.calls == 1

    def test_a_turn_that_ended_well_after_a_window_was_rejected_is_done_as_today(
        self,
        session: DbSession,
        relays: RelayService,
        fake_controller: ServedFakeController,
        controller_session: str,
        work_item: models.Session,
    ) -> None:
        turn = _send(relays, session, work_item)
        _turn_of(fake_controller, controller_session, _wall_lines("event"))

        _relay(relays, work_item)

        assert (work_item.state_code, work_item.nudge_owed_at) == (
            SessionState.IDLE,
            None,
        )
        assert _item_done(session, work_item) == (turn.ended_at, "turn_ended", None)

    def test_a_chats_turn_at_the_wall_is_never_flagged(
        self,
        session: DbSession,
        relays: RelayService,
        fake_controller: ServedFakeController,
        controller_session: str,
        idle: models.Session,
    ) -> None:
        """The ruling on a chat: the person sees its turn fail and sends
        again."""
        _project_chat(session, idle)
        _send(relays, session, idle)
        _turn_of(
            fake_controller, controller_session, raw_turn("turn_wall"), "error", LIMIT
        )

        _relay(relays, idle)

        assert (idle.state_code, idle.nudge_owed_at) == (SessionState.IDLE, None)

    @pytest.mark.parametrize(
        ("outcome", "state"),
        [("success", SessionState.IDLE), ("error", SessionState.FAILED)],
    )
    def test_a_pass_dead_at_the_wall_asks_its_writer_once_its_nudges_run_ends(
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
        """DB 254: one clarification run, placed at the end of the run the
        nudge continues, whether that run ends well or fails."""
        run, cut_over, _ = _done_run(session, container, project)
        asking = _pass_of(session, container, project, run, controller_session)
        walled = _send(relays, session, asking, "/pre-rule")
        container.pilot_store_service().ask_writer(
            Brain(asking.id, project.id, "job"), f"{cut_over.id}/D1", "Which Friday?"
        )
        _turn_of(
            fake_controller, controller_session, raw_turn("turn_wall"), "error", LIMIT
        )
        _relay(relays, asking)
        assert asking.state_code is SessionState.FAILED
        assert asking.nudge_owed_at == walled.ended_at is not None
        assert _clarifications(session, asking) == []

        # The nudge's turn, as its send leaves the Session.
        asking.nudge_owed_at = None
        session.flush()
        _send(relays, session, asking, "The subscription quota ran out.")
        _turn_of(
            fake_controller,
            controller_session,
            raw_turn("turn_text"),
            outcome,
            "The tests failed.",
        )
        _relay(relays, asking)

        assert (asking.state_code, asking.nudge_owed_at) == (state, None)
        assert len(_clarifications(session, asking)) == 1
