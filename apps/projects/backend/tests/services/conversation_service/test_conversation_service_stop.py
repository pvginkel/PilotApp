"""A conversation's caller's interrupt and end, a person's Stop, and its project's Finish, Reopen and Archive (F150.10, F150.12; DB 334)."""

import threading
import uuid
from datetime import UTC, datetime
from typing import Any

import pytest
from flask import Flask
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession
from werkzeug.wrappers import Request, Response

from app import models
from app.database import scoped_session
from app.engine.bus import ProjectChanged
from app.exceptions import InvalidOperationException, RecordNotFoundException
from app.models import Chat, Project, Turn, User
from app.models.reference import (
    CloseCause,
    ProjectState,
    RecordKind,
    SessionState,
    TransitionKind,
)
from app.services.container import ServiceContainer
from app.services.conversation_service import ConversationService
from app.services.relay_service import RelayService
from app.services.session_record_service import read_records
from app.services.session_start_service import SessionStartService
from app.services.supervisor import LoopHandle
from app.utils.after_commit import clear_after_commit_callbacks
from tests.services.conversation_service.support import (
    KIND,
    _callbacks,
    _committed_idle,
    _conversations,
    _emitted,
    _idle,
    _open,
    _read,
    _records,
    _row,
    _rows,
    _Sent,
    _starts,
    _transition,
    _turns,
)
from tests.support.chats import open_chat
from tests.support.fake_sidecar import STORE_ENVIRONMENT_ID
from tests.support.locks import in_thread, lock_waits
from tests.support.supervisor import WAIT_SECONDS, Supervise, wait_until

pytestmark = pytest.mark.usefixtures("store")


def _last(db: DbSession, run_id: uuid.UUID) -> Any:
    """The payload of the Session's last record."""
    (last,) = read_records(db, run_id, limit=1, newest_first=True)
    return last.record.payload


def _stopped_turn_ends(
    services: tuple[SessionStartService, RelayService],
    db: DbSession,
    fake: _Sent,
    run_id: uuid.UUID,
) -> models.Session:
    """The stopped conversation's turn in flight ended by the controller's
    interrupt, relayed to its `result` as its loop relays it."""
    run = _read(db, run_id)
    assert run.controller_session is not None
    fake.finish(STORE_ENVIRONMENT_ID, run.controller_session, "interrupted")
    services[1].relay(run.id, LoopHandle(f"relay:{run.id}"))
    clear_after_commit_callbacks()
    return _read(db, run_id)


class TestInterrupt:
    """Its caller's interrupt: the turn in flight stopped, the conversation
    kept for the next message (F150.10)."""

    def test_a_running_turn_is_stopped_by_the_caller_interrupted_once_it_commits(
        self,
        session: DbSession,
        conversations: ConversationService,
        services: tuple[SessionStartService, RelayService],
        fake: _Sent,
        opened: Project,
        service_user: User,
    ) -> None:
        run = _idle(services, conversations, session, fake, opened, service_user)
        conversations.send(run.id, service_user, "Two")
        clear_after_commit_callbacks()
        before = datetime.now(UTC)

        conversation = conversations.interrupt(run.id, service_user)

        assert (conversation.id, conversation.closed_at) == (run.id, None)
        run = _read(session, run.id)
        assert (run.state_code, run.stopped_by_user_id, run.current_line) == (
            SessionState.STOPPED,
            service_user.id,
            None,
        )
        assert run.stopped_at is not None and run.stopped_at >= before
        # The turn stays in flight for its relay; the interrupt follows the commit.
        assert run.turn_ended_at is None
        assert "_InterruptStart" in _callbacks()
        assert ProjectChanged(opened.id) in _emitted()

    def test_after_its_interrupted_turn_the_next_message_goes_to_its_thread(
        self,
        session: DbSession,
        conversations: ConversationService,
        services: tuple[SessionStartService, RelayService],
        fake: _Sent,
        opened: Project,
        service_user: User,
    ) -> None:
        run = _idle(services, conversations, session, fake, opened, service_user)
        conversations.send(run.id, service_user, "Two")
        conversations.interrupt(run.id, service_user)
        clear_after_commit_callbacks()

        with pytest.raises(
            InvalidOperationException, match="a turn of its conversation is in flight"
        ):
            conversations.send(run.id, service_user, "Too soon")

        run = _stopped_turn_ends(services, session, fake, run.id)
        assert (run.state_code, run.turn_ended_at is not None) == (
            SessionState.STOPPED,
            True,
        )
        fake.sent.clear()

        turn = conversations.send(run.id, service_user, "Three")

        assert (turn.session_id, turn.seq, turn.message) == (run.id, 3, "Three")
        assert fake.sent == ["Three"]
        assert _read(session, run.id).state_code == SessionState.RUNNING

    @pytest.mark.parametrize("state", [SessionState.HELD, SessionState.STARTING])
    def test_a_start_held_or_under_way_ends_its_turn_unsent_and_the_next_message_briefs_it(
        self,
        session: DbSession,
        conversations: ConversationService,
        opened: Project,
        service_user: User,
        state: SessionState,
    ) -> None:
        first = _open(conversations, opened, service_user, "One")
        _read(session, first.session_id).state_code = state
        session.flush()
        clear_after_commit_callbacks()

        conversations.interrupt(first.session_id, service_user)

        run = _read(session, first.session_id)
        assert run.state_code == SessionState.STOPPED
        turn = session.get_one(Turn, first.id, populate_existing=True)
        assert turn.ended_at == run.stopped_at == run.turn_ended_at
        assert "_InterruptStart" not in _callbacks()
        clear_after_commit_callbacks()

        again = conversations.send(first.session_id, service_user, "Two")

        assert (again.session_id, again.seq, again.words) == (run.id, 2, "Two")
        assert again.message.startswith(KIND)
        assert _read(session, run.id).state_code == SessionState.STARTING

    def test_with_no_turn_in_flight_it_changes_nothing(
        self,
        session: DbSession,
        conversations: ConversationService,
        services: tuple[SessionStartService, RelayService],
        fake: _Sent,
        opened: Project,
        service_user: User,
    ) -> None:
        """As KubeCoder's interrupt of an idle session; a closed
        conversation's included."""
        run = _idle(services, conversations, session, fake, opened, service_user)
        fake.calls.clear()

        conversations.interrupt(run.id, service_user)

        run = _read(session, run.id)
        assert (run.state_code, run.stopped_at) == (SessionState.IDLE, None)
        conversations.end(run.id, service_user)
        clear_after_commit_callbacks()
        records = len(_records(session, run.id))

        conversation = conversations.interrupt(run.id, service_user)

        assert conversation.close_cause_code is CloseCause.ENDED
        assert _read(session, run.id).state_code == SessionState.IDLE
        assert len(_records(session, run.id)) == records
        assert _callbacks() == set()
        assert fake.calls == []

    def test_no_conversation_has_the_id(
        self,
        session: DbSession,
        conversations: ConversationService,
        opened: Project,
        service_user: User,
    ) -> None:
        chat = open_chat(session, opened)

        for unknown in (uuid.uuid4(), chat.id):
            with pytest.raises(RecordNotFoundException):
                conversations.interrupt(unknown, service_user)
            with pytest.raises(RecordNotFoundException):
                conversations.end(unknown, service_user)
        assert session.get_one(Chat, chat.id).closed_at is None


class TestStop:
    """A person's Stop of Pilot's answer in a conversation of their project,
    as a chat's Stop (F150.12, F44)."""

    def test_a_running_turn_is_stopped_by_the_person_and_the_conversation_kept(
        self,
        session: DbSession,
        conversations: ConversationService,
        services: tuple[SessionStartService, RelayService],
        fake: _Sent,
        opened: Project,
        service_user: User,
        person: User,
    ) -> None:
        run = _idle(services, conversations, session, fake, opened, service_user)
        conversations.send(run.id, service_user, "Two")
        clear_after_commit_callbacks()

        conversations.stop(opened.id, run.id, person)

        run = _read(session, run.id)
        assert (run.state_code, run.stopped_by_user_id) == (
            SessionState.STOPPED,
            person.id,
        )
        assert run.turn_ended_at is None
        assert "_InterruptStart" in _callbacks()
        assert ProjectChanged(opened.id) in _emitted()
        assert _row(session, run.id).closed_at is None

    def test_after_the_stopped_turn_its_callers_next_message_goes_to_its_thread(
        self,
        session: DbSession,
        conversations: ConversationService,
        services: tuple[SessionStartService, RelayService],
        fake: _Sent,
        opened: Project,
        service_user: User,
        person: User,
    ) -> None:
        run = _idle(services, conversations, session, fake, opened, service_user)
        conversations.send(run.id, service_user, "Two")
        conversations.stop(opened.id, run.id, person)
        clear_after_commit_callbacks()
        _stopped_turn_ends(services, session, fake, run.id)
        fake.sent.clear()

        turn = conversations.send(run.id, service_user, "Three")

        assert (turn.session_id, turn.seq, turn.message) == (run.id, 3, "Three")
        assert fake.sent == ["Three"]

    @pytest.mark.parametrize("state", [SessionState.HELD, SessionState.STARTING])
    def test_a_start_held_or_under_way_ends_its_turn_unsent(
        self,
        session: DbSession,
        conversations: ConversationService,
        opened: Project,
        service_user: User,
        person: User,
        state: SessionState,
    ) -> None:
        first = _open(conversations, opened, service_user, "One")
        _read(session, first.session_id).state_code = state
        session.flush()
        clear_after_commit_callbacks()

        conversations.stop(opened.id, first.session_id, person)

        run = _read(session, first.session_id)
        assert (run.state_code, run.stopped_by_user_id) == (
            SessionState.STOPPED,
            person.id,
        )
        turn = session.get_one(Turn, first.id, populate_existing=True)
        assert turn.ended_at == run.stopped_at == run.turn_ended_at
        assert "_InterruptStart" not in _callbacks()

    @pytest.mark.parametrize(
        ("state", "why"),
        [
            (SessionState.IDLE, "it is not answering"),
            (SessionState.STOPPED, "it was stopped already"),
            (SessionState.FAILED, "its session failed to start"),
            (SessionState.ENDED, "its session has ended"),
        ],
    )
    def test_a_conversation_pilot_is_not_answering_in_is_refused(
        self,
        session: DbSession,
        conversations: ConversationService,
        opened: Project,
        service_user: User,
        person: User,
        state: SessionState,
        why: str,
    ) -> None:
        first = _open(conversations, opened, service_user, "One")
        _read(session, first.session_id).state_code = state
        session.flush()
        clear_after_commit_callbacks()

        with pytest.raises(InvalidOperationException) as refused:
            conversations.stop(opened.id, first.session_id, person)

        assert str(refused.value) == f"Cannot stop Pilot in Soup club because {why}"
        assert _read(session, first.session_id).stopped_by_user_id is None

    def test_another_projects_conversation_is_answered_as_an_id_that_never_was(
        self,
        session: DbSession,
        conversations: ConversationService,
        opened: Project,
        service_user: User,
        person: User,
    ) -> None:
        first = _open(conversations, opened, service_user, "One")
        other = Project(
            created_by_user_id=person.id,
            state_code=ProjectState.OPEN,
            slug="bike-log",
            name="Bike log",
        )
        session.add(other)
        session.flush()

        for project_id, unknown in (
            (other.id, first.session_id),
            (opened.id, uuid.uuid4()),
        ):
            with pytest.raises(
                RecordNotFoundException, match=f"Conversation {unknown} was not found"
            ):
                conversations.stop(project_id, unknown, person)

        assert _read(session, first.session_id).state_code == SessionState.STARTING


class TestEnd:
    """Its caller's end: closed `ended`, a turn in flight stopped first (DB
    334)."""

    def test_an_idle_conversation_closes_ended_its_record_last_and_no_controller_called(
        self,
        session: DbSession,
        conversations: ConversationService,
        services: tuple[SessionStartService, RelayService],
        fake: _Sent,
        opened: Project,
        service_user: User,
    ) -> None:
        run = _idle(services, conversations, session, fake, opened, service_user)
        fake.calls.clear()
        before = datetime.now(UTC)

        conversation = conversations.end(run.id, service_user)

        assert conversation.id == run.id
        assert conversation.close_cause_code is CloseCause.ENDED
        assert conversation.closed_at is not None and conversation.closed_at >= before
        assert _last(session, run.id) == {"type": "closed", "cause": "ended"}
        assert ProjectChanged(opened.id) in _emitted()
        run = _read(session, run.id)
        assert (run.state_code, run.stopped_at) == (SessionState.IDLE, None)
        assert run.controller_session is not None
        assert fake.calls == []

    def test_a_turn_in_flight_is_stopped_first_the_close_written_after_its_end(
        self,
        session: DbSession,
        conversations: ConversationService,
        services: tuple[SessionStartService, RelayService],
        fake: _Sent,
        opened: Project,
        service_user: User,
    ) -> None:
        run = _idle(services, conversations, session, fake, opened, service_user)
        conversations.send(run.id, service_user, "Two")
        clear_after_commit_callbacks()

        conversations.end(run.id, service_user)

        assert _row(session, run.id).close_cause_code is CloseCause.ENDED
        run = _read(session, run.id)
        assert (run.state_code, run.stopped_by_user_id, run.turn_ended_at) == (
            SessionState.STOPPED,
            service_user.id,
            None,
        )
        assert "_InterruptStart" in _callbacks()
        assert _last(session, run.id) != {"type": "closed", "cause": "ended"}
        clear_after_commit_callbacks()

        _stopped_turn_ends(services, session, fake, run.id)

        assert _last(session, run.id) == {"type": "closed", "cause": "ended"}

    def test_a_start_under_way_ends_its_turn_unsent_then_closes(
        self,
        session: DbSession,
        conversations: ConversationService,
        opened: Project,
        service_user: User,
    ) -> None:
        first = _open(conversations, opened, service_user, "One")
        clear_after_commit_callbacks()

        conversations.end(first.session_id, service_user)

        run = _read(session, first.session_id)
        assert run.state_code == SessionState.STOPPED
        assert run.turn_ended_at is not None
        payloads = [
            stored.record.payload
            for stored in _records(session, run.id)
            if stored.record.kind_code == RecordKind.SERVER
        ]
        assert payloads[-2:] == [
            {"type": "stopped-unsent"},
            {"type": "closed", "cause": "ended"},
        ]

    def test_an_ended_conversation_takes_no_turn(
        self,
        session: DbSession,
        conversations: ConversationService,
        services: tuple[SessionStartService, RelayService],
        fake: _Sent,
        opened: Project,
        service_user: User,
    ) -> None:
        run = _idle(services, conversations, session, fake, opened, service_user)
        conversations.end(run.id, service_user)
        clear_after_commit_callbacks()

        with pytest.raises(
            InvalidOperationException, match="its conversation is closed"
        ):
            conversations.send(run.id, service_user, "Two")

        assert fake.sent == []
        assert _turns(session) == 1

    def test_one_closed_already_stays_as_it_closed(
        self,
        session: DbSession,
        conversations: ConversationService,
        services: tuple[SessionStartService, RelayService],
        fake: _Sent,
        opened: Project,
        service_user: User,
    ) -> None:
        run = _idle(services, conversations, session, fake, opened, service_user)
        closed_at = datetime(2026, 10, 26, 9, 30, tzinfo=UTC)
        conversation = _row(session, run.id)
        conversation.closed_at = closed_at
        conversation.close_cause_code = CloseCause.TIMEOUT
        session.flush()
        records = len(_records(session, run.id))

        ended = conversations.end(run.id, service_user)

        assert (ended.closed_at, ended.close_cause_code) == (
            closed_at,
            CloseCause.TIMEOUT,
        )
        assert len(_records(session, run.id)) == records
        assert _emitted() == []

    def test_the_other_conversations_and_the_chat_stay_open(
        self,
        session: DbSession,
        conversations: ConversationService,
        opened: Project,
        service_user: User,
    ) -> None:
        chat = open_chat(session, opened)
        first = _open(conversations, opened, service_user, "One")
        second = _open(conversations, opened, service_user, "Another")
        clear_after_commit_callbacks()

        conversations.end(first.session_id, service_user)

        assert _row(session, second.session_id).closed_at is None
        assert _read(session, second.session_id).state_code == SessionState.STARTING
        assert session.get_one(Chat, chat.id).closed_at is None


class TestTransitions:
    """Finish, Reopen and Archive close every open conversation of the
    project, its sessions stopped first (DB 334)."""

    @pytest.mark.parametrize(
        ("kind", "cause"),
        [
            (TransitionKind.FINISHED, CloseCause.FINISHED),
            (TransitionKind.REOPENED, CloseCause.REOPENED),
            (TransitionKind.ARCHIVED, CloseCause.ARCHIVED),
        ],
    )
    def test_each_closes_every_open_conversation_a_running_one_stopped_first(
        self,
        session: DbSession,
        container: ServiceContainer,
        conversations: ConversationService,
        services: tuple[SessionStartService, RelayService],
        fake: _Sent,
        opened: Project,
        person: User,
        service_user: User,
        kind: TransitionKind,
        cause: CloseCause,
    ) -> None:
        if kind is TransitionKind.REOPENED:
            _transition(container, opened, person, TransitionKind.FINISHED)
        ended = _open(conversations, opened, service_user, "Earlier")
        clear_after_commit_callbacks()
        conversations.end(ended.session_id, service_user)
        idle = _idle(services, conversations, session, fake, opened, service_user)
        running = _idle(services, conversations, session, fake, opened, service_user)
        conversations.send(running.id, service_user, "Two")
        clear_after_commit_callbacks()

        container.project_service().transition_as(person, opened.id, kind)

        closed = {row.id: row for row in _rows(session, opened)}
        assert closed[ended.session_id].close_cause_code is CloseCause.ENDED
        assert closed[idle.id].close_cause_code is cause
        assert closed[running.id].close_cause_code is cause
        assert closed[idle.id].closed_at == closed[running.id].closed_at
        assert _read(session, idle.id).state_code == SessionState.IDLE
        assert _last(session, idle.id) == {"type": "closed", "cause": cause.value}
        stopped = _read(session, running.id)
        assert (stopped.state_code, stopped.stopped_by_user_id) == (
            SessionState.STOPPED,
            person.id,
        )
        assert stopped.stopped_at == closed[running.id].closed_at
        # Its close's record waits for its stopped turn's end.
        assert _last(session, running.id) != {"type": "closed", "cause": cause.value}
        assert "_InterruptStart" in _callbacks()
        clear_after_commit_callbacks()
        _stopped_turn_ends(services, session, fake, running.id)
        assert _last(session, running.id) == {"type": "closed", "cause": cause.value}

    def test_another_projects_conversation_stays_open(
        self,
        session: DbSession,
        container: ServiceContainer,
        conversations: ConversationService,
        opened: Project,
        person: User,
        service_user: User,
    ) -> None:
        other = Project(
            created_by_user_id=person.id,
            state_code=ProjectState.OPEN,
            slug="camp",
            name="Camp",
        )
        session.add(other)
        session.flush()
        mine = _open(conversations, opened, service_user, "One")
        theirs = _open(conversations, other, service_user, "Another")
        clear_after_commit_callbacks()

        _transition(container, opened, person, TransitionKind.FINISHED)

        assert _row(session, mine.session_id).close_cause_code is CloseCause.FINISHED
        assert _row(session, theirs.session_id).closed_at is None
        assert _read(session, theirs.session_id).state_code == SessionState.STARTING

    def test_after_finish_a_conversation_opens_and_after_archive_none_is_left_open(
        self,
        session: DbSession,
        container: ServiceContainer,
        conversations: ConversationService,
        opened: Project,
        person: User,
        service_user: User,
    ) -> None:
        container.project_service().finish_and_archive(person, person, opened.id)
        clear_after_commit_callbacks()

        with pytest.raises(InvalidOperationException, match="its project is archived"):
            _open(conversations, opened, service_user)

        assert _rows(session, opened) == []


class _SendHeld(_Sent):
    """The fake, holding each send until `release` is set."""

    def __init__(self, keepalive_seconds: float) -> None:
        super().__init__(keepalive_seconds)
        self.sending, self.release = threading.Event(), threading.Event()

    def _send(self, request: Request, env_id: str, name: str) -> Response:
        self.sending.set()
        assert self.release.wait(WAIT_SECONDS)
        return super()._send(request, env_id, name)


class TestATransitionMeetingAMessage:
    """A message to an idle conversation and a transition that stops the
    project's sessions never leave a turn running in a closed conversation:
    the transition's stop locks every open conversation's Session, whatever
    its state, before it reads which to stop."""

    @pytest.mark.parametrize(
        ("kind", "state", "cause"),
        [
            (TransitionKind.FINISHED, ProjectState.OPEN, CloseCause.FINISHED),
            (TransitionKind.REOPENED, ProjectState.FINISHED, CloseCause.REOPENED),
            (TransitionKind.ARCHIVED, ProjectState.OPEN, CloseCause.ARCHIVED),
        ],
    )
    def test_it_stops_the_turn_a_send_in_flight_started(
        self,
        committed_app: Flask,
        supervise: Supervise,
        kind: TransitionKind,
        state: ProjectState,
        cause: CloseCause,
    ) -> None:
        """The transition's stop waits on the conversation's Session, which
        the send holds across the controller's call, and stops the turn it
        started."""
        container = committed_app.container
        fake = _SendHeld(keepalive_seconds=0.2)
        try:
            fake.add_environment(
                STORE_ENVIRONMENT_ID, name="PilotProjects", status="running"
            )
            caller_id, conversation_id, person_id, project_id = _committed_idle(
                container, fake, state
            )
            services = _starts(container, supervise)

            def send() -> int:
                with scoped_session(container) as db:
                    return (
                        _conversations(container, *services)
                        .send(conversation_id, db.get_one(User, caller_id), "Two")
                        .seq
                    )

            def transition() -> None:
                with scoped_session(container) as db:
                    container.project_service().transition_as(
                        db.get_one(User, person_id), project_id, kind
                    )

            sending = in_thread(send)
            assert fake.sending.wait(WAIT_SECONDS)
            transitioning = in_thread(transition)
            wait_until(lambda: lock_waits(container) == 1, "the transition waiting")
            fake.release.set()

            assert sending.result() == 2
            transitioning.result()
            assert fake.sent == ["Two"]
            with scoped_session(container) as db:
                run = _read(db, conversation_id)
                assert run.state_code == SessionState.STOPPED
                assert run.stopped_by_user_id == person_id
                assert _row(db, conversation_id).close_cause_code is cause
        finally:
            fake.close()

    def test_a_message_meeting_finish_is_refused(
        self, committed_app: Flask, supervise: Supervise
    ) -> None:
        """The send waits on the conversation's Session, which Finish's stop
        holds; once Finish commits it finds the conversation closed and
        sends nothing."""
        container = committed_app.container
        fake = _Sent(keepalive_seconds=0.2)
        try:
            fake.add_environment(
                STORE_ENVIRONMENT_ID, name="PilotProjects", status="running"
            )
            caller_id, conversation_id, person_id, project_id = _committed_idle(
                container, fake
            )
            services = _starts(container, supervise)
            finished, finish_ends = threading.Event(), threading.Event()

            def finish() -> None:
                with scoped_session(container) as db:
                    container.project_service().transition_as(
                        db.get_one(User, person_id),
                        project_id,
                        TransitionKind.FINISHED,
                    )
                    finished.set()
                    assert finish_ends.wait(WAIT_SECONDS)

            def send() -> None:
                with scoped_session(container) as db:
                    _conversations(container, *services).send(
                        conversation_id, db.get_one(User, caller_id), "Two"
                    )

            finishing = in_thread(finish)
            assert finished.wait(WAIT_SECONDS)
            sending = in_thread(send)
            wait_until(lambda: lock_waits(container) == 1, "the send waiting")
            finish_ends.set()
            finishing.result()

            with pytest.raises(
                InvalidOperationException, match="its conversation is closed"
            ):
                sending.result()
            assert fake.sent == []
            with scoped_session(container) as db:
                assert _read(db, conversation_id).state_code == SessionState.IDLE
                assert _row(db, conversation_id).close_cause_code is (
                    CloseCause.FINISHED
                )
                assert db.scalars(select(Turn.words)).all() == ["One"]
        finally:
            fake.close()

    def test_an_end_meeting_a_message_waits_for_its_send_and_stops_its_turn(
        self, committed_app: Flask, supervise: Supervise
    ) -> None:
        """The caller's end waits on the conversation's Session, which the
        send holds across the controller's call, and stops the turn it
        started before it closes."""
        container = committed_app.container
        fake = _SendHeld(keepalive_seconds=0.2)
        try:
            fake.add_environment(
                STORE_ENVIRONMENT_ID, name="PilotProjects", status="running"
            )
            caller_id, conversation_id, _, _ = _committed_idle(container, fake)
            services = _starts(container, supervise)

            def send() -> int:
                with scoped_session(container) as db:
                    return (
                        _conversations(container, *services)
                        .send(conversation_id, db.get_one(User, caller_id), "Two")
                        .seq
                    )

            def end() -> None:
                with scoped_session(container) as db:
                    _conversations(container, *services).end(
                        conversation_id, db.get_one(User, caller_id)
                    )

            sending = in_thread(send)
            assert fake.sending.wait(WAIT_SECONDS)
            ending = in_thread(end)
            wait_until(lambda: lock_waits(container) == 1, "the end waiting")
            fake.release.set()

            assert sending.result() == 2
            ending.result()
            with scoped_session(container) as db:
                run = _read(db, conversation_id)
                assert run.state_code == SessionState.STOPPED
                assert run.stopped_by_user_id == caller_id
                assert _row(db, conversation_id).close_cause_code is CloseCause.ENDED
        finally:
            fake.close()
