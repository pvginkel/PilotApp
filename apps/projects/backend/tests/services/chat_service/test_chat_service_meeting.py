"""A message meeting another, Finish's close, a project's transition or Create project, each on transactions of its own (F48.1, F48.2)."""

import threading
import uuid
from datetime import UTC, datetime

import pytest
from flask import Flask
from sqlalchemy import select
from werkzeug.wrappers import Request, Response

from app import models
from app.database import scoped_session
from app.exceptions import InvalidOperationException
from app.models import Chat, Project, Turn, User
from app.models.reference import (
    ChatKind,
    CloseCause,
    ProjectState,
    RecordKind,
    SessionState,
    TransitionKind,
    TurnCause,
    UserKind,
)
from app.services.chat_close_service import CLOSED
from app.services.container import ServiceContainer
from app.services.controller_session_shapes import HeadlessCreateRequest
from app.services.pilot_store_brain import Brain
from tests.services.chat_service.support import (
    CONVERSATION,
    STORE_REPO,
    _chats,
    _last,
    _read,
    _Sent,
    _starts,
)
from tests.support.environments import store_environment
from tests.support.fake_controller import client_of
from tests.support.fake_sidecar import STORE_ENVIRONMENT_ID
from tests.support.locks import in_thread, lock_waits
from tests.support.supervisor import WAIT_SECONDS, Supervise, wait_until

pytestmark = pytest.mark.usefixtures("store")


def _committed(
    container: ServiceContainer, state: ProjectState = ProjectState.OPEN
) -> tuple[uuid.UUID, uuid.UUID]:
    """A person and a project in `state`, committed; their ids. A draft's
    `project.md` names the project and its slug, so Create project takes it."""
    with scoped_session(container) as db:
        store_environment(db, name="PilotProjects", exempt=True, state=None, seen=False)
        person = User(
            kind_code=UserKind.PERSON,
            subject="subject-ada",
            handle="ada",
            name="Ada Example",
            avatar_slot=1,
        )
        db.add(person)
        db.flush()
        draft = state is ProjectState.DRAFT
        project = Project(
            created_by_user_id=person.id,
            state_code=state,
            slug=None if draft else "soup-club",
            name="Soup club",
        )
        db.add(project)
        db.flush()
        if draft:
            container.document_service().bear_draft(
                project, "---\nslug: soup-club\n---\n# Soup club\n"
            )
        return person.id, project.id


class TestTwoMessages:
    def test_two_messages_with_no_chat_open_start_one_chat(
        self, committed_app: Flask, supervise: Supervise
    ) -> None:
        """The second waits on the project's row the first start holds, then
        finds its chat starting."""
        container = committed_app.container
        person_id, project_id = _committed(container)
        services = _starts(container, supervise)
        written, proceed = threading.Event(), threading.Event()

        def send(words: str) -> uuid.UUID:
            with scoped_session(container) as db:
                chat_id = (
                    _chats(container, *services)
                    .send(project_id, db.get_one(User, person_id), words)
                    .session_id
                )
                if words == "One":
                    written.set()
                    assert proceed.wait(WAIT_SECONDS)
                return chat_id

        first = in_thread(lambda: send("One"))
        assert written.wait(WAIT_SECONDS)
        second = in_thread(lambda: send("Two"))
        wait_until(lambda: lock_waits(container) == 1, "the second send waiting")
        proceed.set()

        chat_id = first.result()
        with pytest.raises(InvalidOperationException, match="its chat is starting"):
            second.result()
        with scoped_session(container) as db:
            assert db.scalars(select(Chat.id)).all() == [chat_id]
            assert db.scalars(select(Turn.words)).all() == ["One"]


def _committed_idle_chat(
    container: ServiceContainer,
    fake: _Sent,
    state: ProjectState = ProjectState.OPEN,
) -> tuple[uuid.UUID, uuid.UUID, uuid.UUID]:
    """A person, a project in `state` and its idle chat on a headless session
    in the store, a draft's its definition chat, committed; their ids."""
    person_id, project_id = _committed(container, state)
    name = (
        client_of(container, fake)
        .sessions.create_headless_session(
            STORE_ENVIRONMENT_ID, HeadlessCreateRequest(resume=CONVERSATION)
        )
        .name
    )
    with scoped_session(container) as db:
        now = datetime.now(UTC)
        run = models.Session(
            project_id=project_id,
            environment_id=STORE_ENVIRONMENT_ID,
            kind_code="chat",
            cwd=STORE_REPO,
            conversation_id=CONVERSATION,
            controller_session=name,
            token_hash="a" * 64,
            state_code=SessionState.IDLE,
            turns=1,
            turn_started_at=now,
            turn_ended_at=now,
        )
        db.add(run)
        db.flush()
        db.add(
            Chat(
                id=run.id,
                project_id=project_id,
                session_kind_code="chat",
                kind_code=(
                    ChatKind.DEFINITION
                    if state is ProjectState.DRAFT
                    else ChatKind.PROJECT
                ),
            )
        )
        db.add(
            Turn(
                session_id=run.id,
                seq=1,
                author_user_id=person_id,
                message="/chat",
                words="One",
                started_at=now,
                ended_at=now,
                cause_code=TurnCause.PERSON,
            )
        )
        return person_id, project_id, run.id


class TestAMessageMeetingFinish:
    def test_a_message_to_the_chat_finish_closes_meanwhile_starts_the_next(
        self, committed_app: Flask, supervise: Supervise
    ) -> None:
        """The send waits on the chat's Session, which Finish's close holds;
        once Finish commits it finds the chat closed, lets its lock go and
        starts the finished project's chat, sending nothing to the closed
        one."""
        container = committed_app.container
        fake = _Sent(keepalive_seconds=0.2)
        try:
            fake.add_environment(
                STORE_ENVIRONMENT_ID, name="PilotProjects", status="running"
            )
            person_id, project_id, chat_id = _committed_idle_chat(container, fake)
            services = _starts(container, supervise)
            finished, finish_ends = threading.Event(), threading.Event()
            sent, send_ends = threading.Event(), threading.Event()

            def finish() -> None:
                with scoped_session(container) as db:
                    container.project_service().transition_as(
                        db.get_one(User, person_id), project_id, TransitionKind.FINISHED
                    )
                    finished.set()
                    assert finish_ends.wait(WAIT_SECONDS)

            def send() -> uuid.UUID:
                with scoped_session(container) as db:
                    turn = _chats(container, *services).send(
                        project_id, db.get_one(User, person_id), "Two"
                    )
                    sent.set()
                    assert send_ends.wait(WAIT_SECONDS)
                    return turn.session_id

            finishing = in_thread(finish)
            assert finished.wait(WAIT_SECONDS)
            sending = in_thread(send)
            wait_until(lambda: lock_waits(container) == 1, "the send waiting")
            finish_ends.set()
            finishing.result()
            assert sent.wait(WAIT_SECONDS)
            # The closed chat's Session is free while the send's transaction
            # still runs: the savepoint that locked it let it go.
            with scoped_session(container) as db:
                db.execute(
                    select(models.Session.id)
                    .where(models.Session.id == chat_id)
                    .with_for_update(nowait=True)
                ).one()
            send_ends.set()
            new_chat = sending.result()

            assert new_chat != chat_id
            assert fake.sent == []
            with scoped_session(container) as db:
                assert db.get_one(Chat, chat_id).close_cause_code is CloseCause.FINISHED
                assert _last(db, chat_id) == (
                    RecordKind.SERVER,
                    {"type": CLOSED, "cause": "finished"},
                )
                turn = db.scalars(select(Turn).where(Turn.session_id == new_chat)).one()
                assert turn.message.startswith(
                    "/chat\n\nPilot's brief · a finished project's chat ·"
                )
        finally:
            fake.close()


class _SendHeld(_Sent):
    """The fake, holding each send until `release` is set."""

    def __init__(self, keepalive_seconds: float) -> None:
        super().__init__(keepalive_seconds)
        self.sending, self.release = threading.Event(), threading.Event()

    def _send(self, request: Request, env_id: str, name: str) -> Response:
        self.sending.set()
        assert self.release.wait(WAIT_SECONDS)
        return super()._send(request, env_id, name)


def _committed_job(container: ServiceContainer, project_id: uuid.UUID) -> uuid.UUID:
    """An idle job of Pilot's in the project, committed: its id."""
    with scoped_session(container) as db:
        job = models.Session(
            project_id=project_id,
            environment_id=STORE_ENVIRONMENT_ID,
            kind_code="job",
            cwd=STORE_REPO,
            token_hash="b" * 64,
            state_code=SessionState.IDLE,
        )
        db.add(job)
        db.flush()
        return job.id


class TestATransitionMeetingAMessage:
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
        """The transition's stop waits on the chat's Session, which the send
        holds across the controller's call, and stops the turn it started."""
        container = committed_app.container
        fake = _SendHeld(keepalive_seconds=0.2)
        try:
            fake.add_environment(
                STORE_ENVIRONMENT_ID, name="PilotProjects", status="running"
            )
            person_id, project_id, chat_id = _committed_idle_chat(
                container, fake, state
            )
            services = _starts(container, supervise)

            def send() -> uuid.UUID:
                with scoped_session(container) as db:
                    return (
                        _chats(container, *services)
                        .send(project_id, db.get_one(User, person_id), "Two")
                        .session_id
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

            assert sending.result() == chat_id
            transitioning.result()
            assert fake.sent == ["Two"]
            with scoped_session(container) as db:
                run = _read(db, chat_id)
                assert run.state_code == SessionState.STOPPED
                assert run.stopped_by_user_id == person_id
                assert db.get_one(Chat, chat_id).close_cause_code is cause
        finally:
            fake.close()

    def test_pilots_finish_meeting_a_message_waits_for_its_send(
        self, committed_app: Flask, supervise: Supervise
    ) -> None:
        """Pilot's own Finish, through pilot-store, takes the project's row
        exclusively before any Session's, and the send holds it shared before
        the chat's, across the controller's call: Finish waits for the send,
        then stops the turn it started, and neither deadlocks."""
        container = committed_app.container
        fake = _SendHeld(keepalive_seconds=0.2)
        try:
            fake.add_environment(
                STORE_ENVIRONMENT_ID, name="PilotProjects", status="running"
            )
            person_id, project_id, chat_id = _committed_idle_chat(container, fake)
            job_id = _committed_job(container, project_id)
            services = _starts(container, supervise)

            def send() -> uuid.UUID:
                with scoped_session(container) as db:
                    return (
                        _chats(container, *services)
                        .send(project_id, db.get_one(User, person_id), "Two")
                        .session_id
                    )

            def finish() -> None:
                with scoped_session(container):
                    container.pilot_store_service().finish(
                        Brain(job_id, project_id, "job"), None
                    )

            sending = in_thread(send)
            assert fake.sending.wait(WAIT_SECONDS)
            finishing = in_thread(finish)
            wait_until(lambda: lock_waits(container) == 1, "Finish waiting")
            fake.release.set()

            assert sending.result() == chat_id
            finishing.result()
            assert fake.sent == ["Two"]
            with scoped_session(container) as db:
                assert _read(db, chat_id).state_code == SessionState.STOPPED
                assert db.get_one(Project, project_id).state_code is (
                    ProjectState.FINISHED
                )
        finally:
            fake.close()

    def test_a_message_meeting_archive_is_refused(
        self, committed_app: Flask, supervise: Supervise
    ) -> None:
        """The send waits on the chat's Session, which Archive's stop holds;
        once Archive commits it finds the chat closed and the project archived
        and sends nothing."""
        container = committed_app.container
        fake = _Sent(keepalive_seconds=0.2)
        try:
            fake.add_environment(
                STORE_ENVIRONMENT_ID, name="PilotProjects", status="running"
            )
            person_id, project_id, chat_id = _committed_idle_chat(container, fake)
            services = _starts(container, supervise)
            archived, archive_ends = threading.Event(), threading.Event()

            def archive() -> None:
                with scoped_session(container) as db:
                    container.project_service().transition_as(
                        db.get_one(User, person_id), project_id, TransitionKind.ARCHIVED
                    )
                    archived.set()
                    assert archive_ends.wait(WAIT_SECONDS)

            def send() -> None:
                with scoped_session(container) as db:
                    _chats(container, *services).send(
                        project_id, db.get_one(User, person_id), "Two"
                    )

            archiving = in_thread(archive)
            assert archived.wait(WAIT_SECONDS)
            sending = in_thread(send)
            wait_until(lambda: lock_waits(container) == 1, "the send waiting")
            archive_ends.set()
            archiving.result()

            with pytest.raises(
                InvalidOperationException, match="its project is archived"
            ):
                sending.result()
            assert fake.sent == []
            with scoped_session(container) as db:
                assert _read(db, chat_id).state_code == SessionState.IDLE
                assert db.get_one(Chat, chat_id).close_cause_code is (
                    CloseCause.ARCHIVED
                )
                assert db.scalars(select(Chat.id)).all() == [chat_id]
        finally:
            fake.close()


class TestCreateMeetingAMessage:
    """Create project and a message to the definition chat never interleave
    (F48.1, F48.2)."""

    def test_create_meeting_a_send_in_flight_is_refused(
        self, committed_app: Flask, supervise: Supervise
    ) -> None:
        """Create waits on the chat's Session, which the send holds across
        the controller's call, and reads Pilot writing once it commits."""
        container = committed_app.container
        fake = _SendHeld(keepalive_seconds=0.2)
        try:
            fake.add_environment(
                STORE_ENVIRONMENT_ID, name="PilotProjects", status="running"
            )
            person_id, project_id, chat_id = _committed_idle_chat(
                container, fake, ProjectState.DRAFT
            )
            services = _starts(container, supervise)

            def send() -> None:
                with scoped_session(container) as db:
                    _chats(container, *services).send(
                        project_id, db.get_one(User, person_id), "Two"
                    )

            def create() -> None:
                with scoped_session(container) as db:
                    container.project_service().transition_as(
                        db.get_one(User, person_id), project_id, TransitionKind.OPENED
                    )

            sending = in_thread(send)
            assert fake.sending.wait(WAIT_SECONDS)
            creating = in_thread(create)
            wait_until(lambda: lock_waits(container) == 1, "Create waiting")
            fake.release.set()
            sending.result()

            with pytest.raises(
                InvalidOperationException,
                match="Cannot create Soup club because Pilot is writing",
            ):
                creating.result()
            with scoped_session(container) as db:
                assert db.get_one(Project, project_id).state_code is ProjectState.DRAFT
                assert db.get_one(Chat, chat_id).closed_at is None
        finally:
            fake.close()

    def test_a_message_meeting_create_starts_the_projects_chat(
        self, committed_app: Flask, supervise: Supervise
    ) -> None:
        """The send waits on the definition chat's Session, which Create
        holds; once Create commits it finds the chat closed and starts the
        open project's chat, sending nothing to the closed one."""
        container = committed_app.container
        fake = _Sent(keepalive_seconds=0.2)
        try:
            fake.add_environment(
                STORE_ENVIRONMENT_ID, name="PilotProjects", status="running"
            )
            person_id, project_id, chat_id = _committed_idle_chat(
                container, fake, ProjectState.DRAFT
            )
            services = _starts(container, supervise)
            created, create_ends = threading.Event(), threading.Event()

            def create() -> None:
                with scoped_session(container) as db:
                    container.project_service(
                        job_service=container.job_service(
                            session_start_service=services[0]
                        )
                    ).transition_as(
                        db.get_one(User, person_id), project_id, TransitionKind.OPENED
                    )
                    created.set()
                    assert create_ends.wait(WAIT_SECONDS)

            def send() -> uuid.UUID:
                with scoped_session(container) as db:
                    return (
                        _chats(container, *services)
                        .send(project_id, db.get_one(User, person_id), "Two")
                        .session_id
                    )

            creating = in_thread(create)
            assert created.wait(WAIT_SECONDS)
            sending = in_thread(send)
            wait_until(lambda: lock_waits(container) == 1, "the send waiting")
            create_ends.set()
            creating.result()
            new_chat = sending.result()

            assert new_chat != chat_id
            assert fake.sent == []
            with scoped_session(container) as db:
                assert [
                    (chat.id, chat.kind_code, chat.close_cause_code)
                    for chat in sorted(
                        db.scalars(select(Chat)), key=lambda chat: chat.id != chat_id
                    )
                ] == [
                    (chat_id, ChatKind.DEFINITION, CloseCause.CREATED),
                    (new_chat, ChatKind.PROJECT, None),
                ]
                assert _last(db, chat_id) == (
                    RecordKind.SERVER,
                    {"type": CLOSED, "cause": "created"},
                )
                turn = db.scalars(select(Turn).where(Turn.session_id == new_chat)).one()
                assert turn.message.startswith("/chat\n\nPilot's brief · ")
        finally:
            fake.close()
