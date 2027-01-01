"""A chat's life: anyone's Stop (F180.1), the close on the timer and on demand (F180.2), the resume (F180.3), a turn that cannot start (F180.4; DB 675), and the timer's close meeting a message."""

import threading
import uuid
from datetime import UTC, datetime

import pytest
from flask import Flask
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app import models
from app.agents.calls import FAILED
from app.database import scoped_session
from app.exceptions import InvalidOperationException, RecordNotFoundException
from app.models import Hold, StandaloneChat, StandaloneChatRun, Turn, User
from app.models.reference import (
    ModelFamily,
    ReasoningEffort,
    RecordKind,
    SessionState,
    UserKind,
)
from app.services.chat_close_service import CLOSED, ChatCloseService
from app.services.container import ServiceContainer
from app.services.controller_problems import ControllerUnreachable
from app.services.fake_controller_records import FakeControllerProblem, Issue
from app.services.relay_service import STOPPED_UNSENT, RelayService
from app.services.session_start_held import START_FAILED
from app.services.session_start_service import SessionStartService
from app.services.sse_connection_manager import SSEConnection
from app.services.standalone_chat_read_service import TranscriptPage
from app.services.standalone_chat_service import Offer, StandaloneChatService, _Followed
from app.services.standalone_chat_use import _Told
from app.services.supervisor import LoopHandle
from app.utils import after_commit as after_commit_module
from app.utils.after_commit import (
    clear_after_commit_callbacks,
    run_after_commit_callbacks,
)
from tests.services.standalone_chat.support import (
    CWD,
    ENV,
    ENV_NAME,
    IN_CWD,
    NO_FOLDER,
    POD_FAILED,
    REFUSED,
    REPO,
    THREAD,
    WORDS,
    _changes,
    _chat_id,
    _chat_of,
    _Chats,
    _chats,
    _closed_at,
    _closed_on_the_timer,
    _due,
    _first,
    _idle,
    _last,
    _read,
    _running,
    _services,
    _told,
    _up,
    _with_folder,
)
from tests.support.fake_controller import client_of
from tests.support.locks import in_thread, lock_waits
from tests.support.supervisor import WAIT_SECONDS, Supervise, wait_until


class TestStop:
    """Anyone in the chat ends its turn where it is, whoever sent its
    message (F180.1; DB 672, 675)."""

    def test_a_running_turn_is_interrupted_and_its_run_stays_open(
        self,
        session: DbSession,
        services: tuple[SessionStartService, RelayService],
        chats: StandaloneChatService,
        fake: _Chats,
        person: User,
        other: User,
    ) -> None:
        run = _running(services, chats, session, fake, person)
        chat_id = _chat_id(session, run.id)

        chats.stop(chat_id, other)

        assert _told() == [(chat_id, "turn_ended")]
        clear_after_commit_callbacks()
        stopped = _read(session, run.id)
        assert (stopped.state_code, stopped.stopped_by_user_id) == (
            SessionState.STOPPED,
            other.id,
        )
        assert _closed_at(session, run.id) is None
        services[1].interrupt(run.id, LoopHandle(f"interrupt:{run.id}"))
        services[1].relay(run.id, LoopHandle(f"relay:{run.id}"))
        clear_after_commit_callbacks()
        assert _read(session, run.id).turn_ended_at is not None
        assert _chat_of(session, run.id).conversation_id == THREAD
        assert _closed_at(session, run.id) is None

        turn = chats.send(chat_id, person, "Go on.")

        assert turn.session_id == run.id
        assert turn.seq == 3

    def test_a_controller_that_does_not_answer_lets_the_turn_run_out(
        self,
        session: DbSession,
        services: tuple[SessionStartService, RelayService],
        chats: StandaloneChatService,
        fake: _Chats,
        person: User,
    ) -> None:
        run = _running(services, chats, session, fake, person)
        assert run.controller_session is not None
        chats.stop(_chat_id(session, run.id), person)
        clear_after_commit_callbacks()
        fake.outage()

        services[1].interrupt(run.id, LoopHandle(f"interrupt:{run.id}"))

        fake.outage(on=False)
        assert fake.session(ENV, run.controller_session).status == "busy"
        fake.finish(ENV, run.controller_session, "success", "The header too.")
        services[1].relay(run.id, LoopHandle(f"relay:{run.id}"))
        ended = _read(session, run.id)
        assert (ended.state_code, ended.turn_ended_at is not None) == (
            SessionState.STOPPED,
            True,
        )
        assert _closed_at(session, run.id) is None

    def test_a_held_start_ends_unsent_and_closes_its_run(
        self,
        session: DbSession,
        container: ServiceContainer,
        chats: StandaloneChatService,
        person: User,
    ) -> None:
        """DB 675: a Stop before the run's Session came up closes the run at
        its stopped Turn's end; the chat then reads stopped."""
        container.controller_outage().call_unanswered()
        turn = _first(chats, person)
        chat_id = _chat_id(session, turn.session_id)
        clear_after_commit_callbacks()

        chats.stop(chat_id, person)

        run = _read(session, turn.session_id)
        assert run.state_code == SessionState.STOPPED
        assert session.get_one(Turn, turn.id).ended_at == run.turn_ended_at
        assert _closed_at(session, run.id) == run.turn_ended_at
        assert _last(session, run.id) == {"type": STOPPED_UNSENT}
        assert (
            session.scalars(
                select(Hold).where(Hold.session_id == run.id, Hold.ended_at.is_(None))
            ).all()
            == []
        )
        assert _told() == [(chat_id, "turn_ended"), (chat_id, "closed")]

    def test_one_stopped_while_its_environment_starts_closes_as_the_start_goes_on(
        self,
        session: DbSession,
        services: tuple[SessionStartService, RelayService],
        chats: StandaloneChatService,
        fake: _Chats,
        person: User,
        other: User,
    ) -> None:
        turn = _first(chats, person)
        chat_id = _chat_id(session, turn.session_id)
        clear_after_commit_callbacks()
        fake.during_settle = lambda: chats.stop(chat_id, other)

        run = _up(services, session, turn.session_id)

        assert (run.state_code, run.controller_session) == (SessionState.STOPPED, None)
        assert _closed_at(session, run.id) == run.turn_ended_at
        assert fake.environment(ENV).status == "running"
        assert (fake.create_bodies, fake.sent) == ([], [])

    def test_one_stopped_while_its_session_is_created_closes_and_records_none(
        self,
        session: DbSession,
        services: tuple[SessionStartService, RelayService],
        chats: StandaloneChatService,
        fake: _Chats,
        person: User,
    ) -> None:
        """The session the create made is left to the controller's reaper."""
        turn = _first(chats, person)
        chat_id = _chat_id(session, turn.session_id)
        clear_after_commit_callbacks()
        fake.during_create = lambda: chats.stop(chat_id, person)

        run = _up(services, session, turn.session_id)

        assert (run.state_code, run.controller_session) == (SessionState.STOPPED, None)
        assert _closed_at(session, run.id) == run.turn_ended_at
        assert fake.sent == []

    def test_the_next_message_after_one_starts_afresh(
        self,
        session: DbSession,
        container: ServiceContainer,
        chats: StandaloneChatService,
        person: User,
    ) -> None:
        container.controller_outage().call_unanswered()
        first = _first(chats, person)
        chat_id = _chat_id(session, first.session_id)
        chats.stop(chat_id, person)
        container.controller_outage().probe_answered()
        clear_after_commit_callbacks()

        turn = chats.send(chat_id, person, "Again")

        run = _read(session, turn.session_id)
        assert run.id != first.session_id
        assert (run.state_code, run.conversation_id) == (SessionState.STARTING, None)

    def test_one_after_its_session_came_up_leaves_its_run_open(
        self,
        session: DbSession,
        container: ServiceContainer,
        chats: StandaloneChatService,
        person: User,
    ) -> None:
        """A start held after its create, its send unanswered, came up."""
        container.controller_outage().call_unanswered()
        turn = _first(chats, person)
        run = _read(session, turn.session_id)
        run.controller_session = "claude-1"
        session.flush()

        chats.stop(_chat_id(session, run.id), person)

        assert _read(session, run.id).state_code == SessionState.STOPPED
        assert _closed_at(session, run.id) is None

    @pytest.mark.parametrize("closed", [False, True])
    def test_with_no_turn_in_flight_it_is_refused_and_changes_nothing(
        self,
        session: DbSession,
        services: tuple[SessionStartService, RelayService],
        chats: StandaloneChatService,
        fake: _Chats,
        person: User,
        closed: bool,
    ) -> None:
        run = _idle(services, chats, session, fake, person)
        if closed:
            session.get_one(StandaloneChatRun, run.id).closed_at = datetime.now(UTC)
            session.flush()

        with pytest.raises(
            InvalidOperationException,
            match="Cannot stop Claude's answer because no turn is in flight",
        ):
            chats.stop(_chat_id(session, run.id), person)

        assert _read(session, run.id).state_code == SessionState.IDLE
        assert _told() == []

    def test_a_turn_stopped_already_and_still_ending_is_refused(
        self,
        session: DbSession,
        services: tuple[SessionStartService, RelayService],
        chats: StandaloneChatService,
        fake: _Chats,
        person: User,
        other: User,
    ) -> None:
        run = _running(services, chats, session, fake, person)
        chat_id = _chat_id(session, run.id)
        chats.stop(chat_id, person)
        clear_after_commit_callbacks()

        with pytest.raises(
            InvalidOperationException,
            match="Cannot stop Claude's answer because it was stopped already",
        ):
            chats.stop(chat_id, other)

        assert _read(session, run.id).stopped_by_user_id == person.id

    def test_no_chat_has_the_id(
        self, chats: StandaloneChatService, person: User
    ) -> None:
        with pytest.raises(RecordNotFoundException):
            chats.stop(uuid.uuid4(), person)


class TestTheClose:
    """The close timer closes an open run `chat_close_timeout` after its last
    turn's end, ending its controller session, and the chat keeps everything
    else (F180.2; DB 675)."""

    def test_an_idle_run_past_the_timeout_closes_its_session_ended(
        self,
        session: DbSession,
        services: tuple[SessionStartService, RelayService],
        chats: StandaloneChatService,
        closes: ChatCloseService,
        fake: _Chats,
        person: User,
    ) -> None:
        run = _idle(services, chats, session, fake, person)
        chat_id = _chat_id(session, run.id)
        _due(session, run)
        clear_after_commit_callbacks()

        closes.run_close_timer(session)

        closed = _read(session, run.id)
        assert closed.state_code == SessionState.ENDED
        assert _closed_at(session, run.id) == closed.ended_at
        assert _last(session, run.id) == {"type": CLOSED, "cause": "timeout"}
        assert fake.sessions(ENV) == []
        chat = _chat_of(session, run.id)
        assert (chat.environment_id, chat.cwd, chat.conversation_id) == (
            ENV,
            CWD,
            THREAD,
        )
        assert (chat.model_code, chat.reasoning_effort_code) == (
            ModelFamily.OPUS,
            ReasoningEffort.XHIGH,
        )
        assert _told() == [(chat_id, "closed")]

    def test_a_run_short_of_the_timeout_or_with_a_turn_in_flight_stays_open(
        self,
        session: DbSession,
        services: tuple[SessionStartService, RelayService],
        chats: StandaloneChatService,
        closes: ChatCloseService,
        fake: _Chats,
        person: User,
    ) -> None:
        idle = _idle(services, chats, session, fake, person)
        running = _running(services, chats, session, fake, person)
        _due(session, running)

        closes.run_close_timer(session)

        assert _closed_at(session, idle.id) is None
        assert _read(session, running.id).state_code == SessionState.RUNNING

    def test_a_controller_that_does_not_answer_leaves_it_open_for_the_next_round(
        self,
        session: DbSession,
        services: tuple[SessionStartService, RelayService],
        chats: StandaloneChatService,
        closes: ChatCloseService,
        fake: _Chats,
        person: User,
    ) -> None:
        run = _idle(services, chats, session, fake, person)
        _due(session, run)
        fake.outage()

        with pytest.raises(ControllerUnreachable):
            closes.run_close_timer(session)

        assert _closed_at(session, run.id) is None
        fake.outage(on=False)
        closes.run_close_timer(session)
        assert _closed_at(session, run.id) is not None


class TestACloseOnDemand:
    """A chat's open run closed now as the close timer closes it, for the
    dev stage's checks (F180.2; DB 675)."""

    def test_an_idle_run_closes_as_the_timer_closes_it(
        self,
        session: DbSession,
        services: tuple[SessionStartService, RelayService],
        chats: StandaloneChatService,
        fake: _Chats,
        person: User,
    ) -> None:
        run = _idle(services, chats, session, fake, person)
        chat_id = _chat_id(session, run.id)

        chats.close(chat_id)

        closed = _read(session, run.id)
        assert closed.state_code == SessionState.ENDED
        assert _closed_at(session, run.id) == closed.ended_at
        assert _last(session, run.id) == {"type": CLOSED, "cause": "timeout"}
        assert fake.sessions(ENV) == []
        chat = _chat_of(session, run.id)
        assert (chat.environment_id, chat.cwd, chat.conversation_id) == (
            ENV,
            CWD,
            THREAD,
        )
        assert _told() == [(chat_id, "closed")]

    def test_its_next_message_resumes_it_in_a_run_its_views_take_first(
        self,
        session: DbSession,
        container: ServiceContainer,
        services: tuple[SessionStartService, RelayService],
        chats: StandaloneChatService,
        fake: _Chats,
        person: User,
    ) -> None:
        """F180.3, F182.10: the chat's open views take the new run before the
        browsers hear of the turn that began it."""
        run = _idle(services, chats, session, fake, person)
        chat_id = _chat_id(session, run.id)
        chats.close(chat_id)
        clear_after_commit_callbacks()

        turn = chats.send(chat_id, person, "And the header?")

        assert turn.session_id != run.id
        assert _read(session, turn.session_id).conversation_id == THREAD
        callbacks = list(after_commit_module._callbacks.get())
        assert callbacks.index(
            _Followed(container, chat_id, turn.session_id)
        ) < callbacks.index(_Told(container, chat_id, "turn_began", turn.session_id))

    def test_one_with_a_turn_in_flight_is_refused(
        self,
        session: DbSession,
        services: tuple[SessionStartService, RelayService],
        chats: StandaloneChatService,
        fake: _Chats,
        person: User,
    ) -> None:
        running = _running(services, chats, session, fake, person)

        with pytest.raises(
            InvalidOperationException,
            match="^Cannot close the chat because a turn is in flight$",
        ):
            chats.close(_chat_id(session, running.id))

        assert _closed_at(session, running.id) is None
        assert _read(session, running.id).state_code == SessionState.RUNNING

    def test_a_stopped_chat_is_refused(
        self,
        session: DbSession,
        services: tuple[SessionStartService, RelayService],
        chats: StandaloneChatService,
        fake: _Chats,
        person: User,
    ) -> None:
        run = _idle(services, chats, session, fake, person)
        chat_id = _chat_id(session, run.id)
        chats.close(chat_id)

        with pytest.raises(
            InvalidOperationException,
            match="^Cannot close the chat because it is stopped$",
        ):
            chats.close(chat_id)

    def test_a_controller_that_does_not_answer_leaves_it_open(
        self,
        session: DbSession,
        services: tuple[SessionStartService, RelayService],
        chats: StandaloneChatService,
        fake: _Chats,
        person: User,
    ) -> None:
        run = _idle(services, chats, session, fake, person)
        fake.outage()

        with pytest.raises(ControllerUnreachable):
            chats.close(_chat_id(session, run.id))

        assert _closed_at(session, run.id) is None

    def test_no_chat_has_the_id(self, chats: StandaloneChatService) -> None:
        with pytest.raises(RecordNotFoundException):
            chats.close(uuid.uuid4())


class TestTheOffer:
    def test_it_offers_the_two_lists_in_order_and_the_brains_defaults(
        self, chats: StandaloneChatService
    ) -> None:
        """F178.6, F181.5; ruling D1."""
        offer = chats.offer()

        assert offer == Offer(
            [ModelFamily.SONNET, ModelFamily.OPUS, ModelFamily.FABLE],
            [
                ReasoningEffort.LOW,
                ReasoningEffort.MEDIUM,
                ReasoningEffort.HIGH,
                ReasoningEffort.XHIGH,
                ReasoningEffort.MAX,
            ],
            "opus",
            "xhigh",
        )


class TestTheResume:
    """After a close, the next message, whoever sends it, makes a new run
    that resumes the chat's conversation in its environment and folder, on
    its model and effort (F180.3; DB 673)."""

    def test_the_next_message_resumes_the_conversation_in_a_new_run(
        self,
        session: DbSession,
        services: tuple[SessionStartService, RelayService],
        chats: StandaloneChatService,
        closes: ChatCloseService,
        fake: _Chats,
        person: User,
        other: User,
    ) -> None:
        first = _idle(services, chats, session, fake, person)
        _due(session, first)
        closes.run_close_timer(session)
        fake.create_bodies.clear()

        turn = chats.send(_chat_id(session, first.id), other, "Picking this up.")
        clear_after_commit_callbacks()
        run = _up(services, session, turn.session_id)

        assert run.id != first.id
        assert run.state_code == SessionState.RUNNING
        assert fake.create_bodies == [
            {
                "cwd": CWD,
                "resume": THREAD,
                "model": "opus",
                "reasoningEffort": "xhigh",
            }
        ]
        assert fake.sent == [turn.message]

    def test_a_resume_the_controller_refuses_fails_with_its_reason_and_no_fresh_one(
        self,
        session: DbSession,
        services: tuple[SessionStartService, RelayService],
        chats: StandaloneChatService,
        closes: ChatCloseService,
        fake: _Chats,
        person: User,
    ) -> None:
        first = _idle(services, chats, session, fake, person)
        _due(session, first)
        closes.run_close_timer(session)
        fake.create_bodies.clear()
        fake.refusal = FakeControllerProblem(422, "validation-error", REFUSED)

        turn = chats.send(_chat_id(session, first.id), person, "Back again.")
        clear_after_commit_callbacks()
        run = _up(services, session, turn.session_id)

        assert run.state_code == SessionState.FAILED
        assert session.get_one(Turn, turn.id).error == REFUSED
        assert _last(session, run.id) == {"type": START_FAILED, "reason": REFUSED}
        assert _closed_at(session, run.id) is not None
        assert [body.get("resume") for body in fake.create_bodies] == [THREAD]

    def test_the_browsers_are_told_the_run_that_its_next_message_starts(
        self,
        session: DbSession,
        services: tuple[SessionStartService, RelayService],
        chats: StandaloneChatService,
        closes: ChatCloseService,
        fake: _Chats,
        person: User,
        other: User,
        connection: SSEConnection,
    ) -> None:
        """Before it has come up, so that a page can listen to all it says."""
        first = _idle(services, chats, session, fake, person)
        chat_id = _closed_on_the_timer(session, closes, first)
        clear_after_commit_callbacks()
        _changes(connection)

        turn = chats.send(chat_id, other, "Picking this up.")
        run_after_commit_callbacks()

        assert turn.session_id != first.id
        assert _changes(connection) == [
            (str(chat_id), "turn_began", str(turn.session_id))
        ]

    def test_the_transcript_stands_the_resume_and_the_close_before_it(
        self,
        session: DbSession,
        container: ServiceContainer,
        services: tuple[SessionStartService, RelayService],
        chats: StandaloneChatService,
        closes: ChatCloseService,
        fake: _Chats,
        person: User,
        other: User,
    ) -> None:
        """F180.2, F180.3: the Resumed divider under the message, and the
        Stopped divider, the close's `closed` record, after the run before."""
        first = _idle(services, chats, session, fake, person)
        chat_id = _closed_on_the_timer(session, closes, first)

        turn = chats.send(chat_id, other, "Picking this up.")
        clear_after_commit_callbacks()
        _up(services, session, turn.session_id)

        page = _transcript(container, chat_id)
        assert [(each.id, each.resumes) for each in page.runs] == [
            (first.id, False),
            (turn.session_id, True),
        ]
        assert _dividers(page) == [first.id]

    @pytest.mark.parametrize("ending", ["refused", "stopped"])
    def test_a_resume_closed_before_it_came_up_stands_no_divider(
        self,
        session: DbSession,
        container: ServiceContainer,
        services: tuple[SessionStartService, RelayService],
        chats: StandaloneChatService,
        closes: ChatCloseService,
        fake: _Chats,
        person: User,
        ending: str,
    ) -> None:
        """F180.1, F180.4: a resume whose start failed, or that a Stop ended
        before its session came up, ends in its Turn, with no Resumed divider
        over it and no Stopped divider after it."""
        first = _idle(services, chats, session, fake, person)
        chat_id = _closed_on_the_timer(session, closes, first)
        if ending == "refused":
            fake.refusal = FakeControllerProblem(422, "validation-error", REFUSED)
        else:
            fake.during_create = lambda: chats.stop(chat_id, person)

        turn = chats.send(chat_id, person, "Back again.")
        clear_after_commit_callbacks()
        run = _up(services, session, turn.session_id)

        assert (run.conversation_id, _closed_at(session, run.id) is not None) == (
            THREAD,
            True,
        )
        page = _transcript(container, chat_id)
        assert [(each.id, each.resumes) for each in page.runs] == [
            (first.id, False),
            (turn.session_id, False),
        ]
        assert _dividers(page) == [first.id]


def _transcript(container: ServiceContainer, chat_id: uuid.UUID) -> TranscriptPage:
    """Every run of the chat and every record of them."""
    return container.standalone_chat_read_service().transcript(chat_id, None, 0, 1000)


def _dividers(page: TranscriptPage) -> list[uuid.UUID]:
    """The runs whose close's `closed` record the page holds: the Stopped
    divider, which the face draws from it as a project chat's."""
    return [
        run_id
        for run_id, stored in page.records
        if stored.record.kind_code is RecordKind.SERVER
        and stored.record.payload.get("type") == CLOSED
    ]


class TestATurnThatCannotStart:
    """It ends at once as a failed Turn with its reason and closes its run;
    the message stays, and the next one tries again from the start (F180.4;
    DB 675)."""

    def test_an_environment_whose_start_fails_fails_it_with_the_reason(
        self,
        session: DbSession,
        services: tuple[SessionStartService, RelayService],
        chats: StandaloneChatService,
        fake: _Chats,
        person: User,
    ) -> None:
        """F183.4: an environment that settles in error, the title of its
        newest error issue. A new chat whose first start fails is made."""
        fake.settle_starts(ENV, "error", Issue(severity="error", title=POD_FAILED))
        turn = _first(chats, person)
        chat_id = _chat_id(session, turn.session_id)
        clear_after_commit_callbacks()

        run = _up(services, session, turn.session_id)

        failed = session.get_one(Turn, turn.id)
        assert run.state_code == SessionState.FAILED
        assert (failed.error, failed.words) == (POD_FAILED, WORDS)
        assert failed.ended_at == run.turn_ended_at
        assert _closed_at(session, run.id) == failed.ended_at
        assert _last(session, run.id) == {"type": START_FAILED, "reason": POD_FAILED}
        assert session.get(StandaloneChat, chat_id) is not None

    def test_a_start_the_controller_gives_no_words_for_fails_it_with_none(
        self,
        session: DbSession,
        services: tuple[SessionStartService, RelayService],
        chats: StandaloneChatService,
        fake: _Chats,
        person: User,
    ) -> None:
        """F183.4: an environment that settles in error with no error issue.
        Its record says nothing, so the turn reads "· Failed" alone; its Turn
        failed, "Failed"; the Session keeps the start's sentence."""
        fake.settle_starts(ENV, "error")
        turn = _first(chats, person)
        clear_after_commit_callbacks()

        run = _up(services, session, turn.session_id)

        assert run.state_code == SessionState.FAILED
        assert session.get_one(Turn, turn.id).error == FAILED
        assert _last(session, run.id) == {"type": START_FAILED, "reason": ""}
        assert run.error is not None and run.error.startswith(
            f"Cannot start environment {ENV}"
        )

    def test_a_create_kubecoder_refuses_fails_it_with_kubecoders_reason(
        self,
        session: DbSession,
        services: tuple[SessionStartService, RelayService],
        chats: StandaloneChatService,
        fake: _Chats,
        person: User,
        connection: SSEConnection,
    ) -> None:
        """With no repair."""
        fake.refusal = FakeControllerProblem(422, "validation-error", REFUSED)
        turn = _first(chats, person)
        chat_id = _chat_id(session, turn.session_id)
        clear_after_commit_callbacks()
        _changes(connection)

        run = _up(services, session, turn.session_id)

        assert session.get_one(Turn, turn.id).error == REFUSED
        assert _last(session, run.id) == {"type": START_FAILED, "reason": REFUSED}
        assert _closed_at(session, run.id) is not None
        assert len(fake.create_bodies) == 1
        assert _changes(connection) == [
            (str(chat_id), "turn_ended", str(run.id)),
            (str(chat_id), "closed", str(run.id)),
        ]

    @pytest.mark.parametrize(
        ("there", "words"),
        [(None, NO_FOLDER), (CWD, "'/work/Camp' is not a directory")],
    )
    def test_its_folder_no_folder_in_its_environment_fails_it_before_its_create(
        self,
        session: DbSession,
        services: tuple[SessionStartService, RelayService],
        chats: StandaloneChatService,
        fake: _Chats,
        person: User,
        there: str | None,
        words: str,
    ) -> None:
        """DB 676: its start lists the chat's folder off the environment's
        tree before the create, which KubeCoder leaves unchecked; nothing
        there, or a file, fails it in the listing's words, with no create."""
        fake.remove_file(ENV, IN_CWD)
        if there is not None:
            fake.put_file(ENV, there, b"")
        turn = _first(chats, person)
        clear_after_commit_callbacks()

        run = _up(services, session, turn.session_id)

        assert run.state_code == SessionState.FAILED
        assert session.get_one(Turn, turn.id).error == words
        assert _last(session, run.id) == {"type": START_FAILED, "reason": words}
        assert _closed_at(session, run.id) is not None
        assert fake.create_bodies == []

    def test_its_folder_off_the_share_goes_unchecked(
        self,
        session: DbSession,
        services: tuple[SessionStartService, RelayService],
        chats: StandaloneChatService,
        fake: _Chats,
        person: User,
    ) -> None:
        """A folder outside `/work`, which KubeCoder's file routes do not
        reach: its create is made."""
        turn = chats.first_send(person, WORDS, ENV, "/home/ubuntu")
        clear_after_commit_callbacks()

        run = _up(services, session, turn.session_id)

        assert run.state_code == SessionState.RUNNING
        assert [body["cwd"] for body in fake.create_bodies] == ["/home/ubuntu"]

    def test_the_next_message_tries_again_from_the_start(
        self,
        session: DbSession,
        services: tuple[SessionStartService, RelayService],
        chats: StandaloneChatService,
        fake: _Chats,
        person: User,
    ) -> None:
        fake.refusal = FakeControllerProblem(422, "validation-error", REFUSED)
        first = _first(chats, person)
        clear_after_commit_callbacks()
        _up(services, session, first.session_id)
        fake.refusal = None

        turn = chats.send(_chat_id(session, first.session_id), person, "Again")
        clear_after_commit_callbacks()
        run = _up(services, session, turn.session_id)

        assert run.id != first.session_id
        assert (run.state_code, run.conversation_id) == (SessionState.RUNNING, None)
        assert fake.create_bodies[-1] == {
            "cwd": CWD,
            "model": "opus",
            "reasoningEffort": "xhigh",
        }

    def test_the_controllers_outage_holds_it_and_closes_nothing(
        self,
        session: DbSession,
        container: ServiceContainer,
        services: tuple[SessionStartService, RelayService],
        chats: StandaloneChatService,
        fake: _Chats,
        person: User,
    ) -> None:
        turn = _first(chats, person)
        clear_after_commit_callbacks()
        fake.during_settle = fake.outage

        run = _up(services, session, turn.session_id)

        assert run.state_code == SessionState.HELD
        assert _closed_at(session, run.id) is None
        assert session.get_one(Turn, turn.id).error is None


class TestATimerCloseMeetingAMessage:
    def test_a_message_that_waited_on_a_run_the_timer_closed_makes_the_next_run(
        self, committed_app: Flask, supervise: Supervise
    ) -> None:
        """The timer takes no chat's row: the message reads the run anew under
        its Session's lock."""
        container = committed_app.container
        fake = _Chats(keepalive_seconds=0.2)
        client_of(container, fake)
        fake.add_environment(ENV, name=ENV_NAME, repo=REPO, status="running")
        _with_folder(fake, ENV)
        try:
            services = _services(container, supervise)
            with scoped_session(container) as db:
                ada = User(
                    kind_code=UserKind.PERSON,
                    subject="subject-ada",
                    handle="ada",
                    name="Ada Example",
                    avatar_slot=1,
                )
                db.add(ada)
                db.flush()
                ada_id = ada.id
                run_id = (
                    _chats(container, services)
                    .first_send(ada, WORDS, ENV, CWD)
                    .session_id
                )
            services[0].run(run_id, LoopHandle(f"start:{run_id}"))
            with scoped_session(container) as db:
                run = db.get_one(models.Session, run_id)
                assert run.controller_session is not None
                fake.finish(ENV, run.controller_session, "success", "Done.")
            services[1].relay(run_id, LoopHandle(f"relay:{run_id}"))
            with scoped_session(container) as db:
                chat_id = _chat_id(db, run_id)
            locked, proceed = threading.Event(), threading.Event()

            def close() -> None:
                with scoped_session(container) as db:
                    container.session_record_service().lock_session(run_id)
                    db.get_one(StandaloneChatRun, run_id).closed_at = datetime.now(UTC)
                    locked.set()
                    assert proceed.wait(WAIT_SECONDS)

            def send() -> uuid.UUID:
                with scoped_session(container) as db:
                    return (
                        _chats(container, services)
                        .send(chat_id, db.get_one(User, ada_id), "Two")
                        .session_id
                    )

            closing = in_thread(close)
            assert locked.wait(WAIT_SECONDS)
            sending = in_thread(send)
            wait_until(lambda: lock_waits(container) == 1, "the message waiting")
            proceed.set()
            closing.result()

            assert sending.result() != run_id
        finally:
            fake.close()
