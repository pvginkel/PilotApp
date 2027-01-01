"""A chat's environment: stopped or deleted under it (F183.9; DB 675), the pick that binds the chat to another and the bind back (F180.5; DB 676), and the name the chat gives it (F182.7)."""

import uuid
from collections.abc import Iterator
from datetime import UTC, datetime
from typing import Any

import pytest
from flask import Flask
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app import models
from app.agents.calls import DELETED, GONE, EnvironmentAnswer
from app.database import scoped_session
from app.exceptions import InvalidOperationException, RecordNotFoundException
from app.models import Environment, StandaloneChat, Turn, User
from app.models.reference import (
    ModelFamily,
    ReasoningEffort,
    RecordKind,
    SessionState,
    StandaloneChatKind,
)
from app.schemas.timeline_work import HeldReason, StopCause
from app.services.chat_close_service import CLOSED
from app.services.container import ServiceContainer
from app.services.controller_outage import ControllerOutage
from app.services.controller_problems import ControllerUnreachable
from app.services.fake_controller_records import FakeControllerProblem, Issue
from app.services.relay_service import RESTARTING, RelayService
from app.services.session_record_service import read_records
from app.services.session_start_service import SessionStartService
from app.services.sse_connection_manager import SSEConnection
from app.services.standalone_chat_service import (
    ChatEnvironment,
    StandaloneChatService,
    chat_environment,
)
from app.services.start_gate import Held
from app.services.supervisor import LoopHandle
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
    _first,
    _idle,
    _last,
    _read,
    _running,
    _services,
    _to_pilot,
    _up,
    _with_folder,
)
from tests.support.agents import no_answer, unanswered
from tests.support.environments import environment_rows
from tests.support.fake_controller import client_of
from tests.support.people import put_person
from tests.support.supervisor import Supervise

ENV_2 = "example-camp-4d5e6f"


ENV_3 = "example-camp-7a8b9c"


"""Two more environments of the chat's repository."""


def _relayed(
    services: tuple[SessionStartService, RelayService], db: DbSession, run_id: uuid.UUID
) -> models.Session:
    """The run's relay run, as its loop calls it."""
    services[1].relay(run_id, LoopHandle(f"relay:{run_id}"))
    return _read(db, run_id)


def _latest_turn(db: DbSession, run_id: uuid.UUID) -> Turn:
    return db.scalars(
        select(Turn)
        .where(Turn.session_id == run_id)
        .order_by(Turn.seq.desc())
        .limit(1)
        .execution_options(populate_existing=True)
    ).one()


def _gone(
    services: tuple[SessionStartService, RelayService],
    chats: StandaloneChatService,
    db: DbSession,
    container: ServiceContainer,
    fake: _Chats,
    person: User,
) -> uuid.UUID:
    """A chat whose environment is gone, its first run come up there and
    closed at the fleet stream's report; and `ENV_2`, stopped, of its
    repository, the chat's folder on its tree. Its id."""
    run = _idle(services, chats, db, fake, person)
    fake.remove_environment(ENV)
    db.get_one(Environment, ENV).last_state = GONE
    db.flush()
    container.session_uses().of(run).environment_stopped(
        db, run, StopCause.ENVIRONMENT_GONE, datetime.now(UTC), None
    )
    clear_after_commit_callbacks()
    fake.add_environment(ENV_2, name="Camp-2", repo=REPO, status="stopped")
    _with_folder(fake, ENV_2)
    return _chat_id(db, run.id)


class TestItsEnvironmentStopped:
    """What happens to a chat's environment reaches the chat (F183.9; DB
    675): stopped, a turn in flight ends where it is and the run closes then;
    deleted, that turn fails, "It was deleted", and the chat stays bound to
    it; restarted, the turn carries on in a new session."""

    def test_under_a_turn_it_ends_the_turn_where_it_is_and_closes_the_run(
        self,
        session: DbSession,
        services: tuple[SessionStartService, RelayService],
        chats: StandaloneChatService,
        fake: _Chats,
        person: User,
        connection: SSEConnection,
    ) -> None:
        run = _running(services, chats, session, fake, person)
        chat_id = _chat_id(session, run.id)
        _changes(connection)
        fake.set_status(ENV, "stopped")

        run = _relayed(services, session, run.id)

        turn = _latest_turn(session, run.id)
        assert (run.state_code, run.stopped_by_user_id) == (SessionState.STOPPED, None)
        assert turn.ended_at is not None and turn.error is None
        assert _closed_at(session, run.id) == turn.ended_at
        assert _last(session, run.id) == {
            "type": CLOSED,
            "cause": "environment_stopped",
        }
        assert _changes(connection) == [
            (str(chat_id), "turn_ended", str(run.id)),
            (str(chat_id), "closed", str(run.id)),
        ]

    def test_its_next_message_starts_the_environment_and_resumes_the_chat(
        self,
        session: DbSession,
        services: tuple[SessionStartService, RelayService],
        chats: StandaloneChatService,
        fake: _Chats,
        person: User,
    ) -> None:
        run = _running(services, chats, session, fake, person)
        fake.set_status(ENV, "stopped")
        _relayed(services, session, run.id)
        clear_after_commit_callbacks()

        turn = chats.send(_chat_id(session, run.id), person, "Again")
        clear_after_commit_callbacks()
        resumed = _up(services, session, turn.session_id)

        assert resumed.id != run.id
        assert resumed.state_code == SessionState.RUNNING
        assert fake.environment(ENV).status == "running"
        assert fake.create_bodies[-1]["resume"] == THREAD

    def test_one_a_person_stopped_closes_at_that_turns_end(
        self,
        session: DbSession,
        services: tuple[SessionStartService, RelayService],
        chats: StandaloneChatService,
        fake: _Chats,
        person: User,
    ) -> None:
        run = _running(services, chats, session, fake, person)
        chats.stop(_chat_id(session, run.id), person)
        clear_after_commit_callbacks()
        fake.set_status(ENV, "stopped")

        run = _relayed(services, session, run.id)

        turn = _latest_turn(session, run.id)
        assert run.state_code == SessionState.STOPPED
        assert run.stopped_by_user_id == person.id
        assert _closed_at(session, run.id) == turn.ended_at
        assert _last(session, run.id)["cause"] == "environment_stopped"

    def test_deleted_under_a_turn_it_fails_the_turn_and_the_chat_stays_bound(
        self,
        session: DbSession,
        services: tuple[SessionStartService, RelayService],
        chats: StandaloneChatService,
        fake: _Chats,
        person: User,
    ) -> None:
        """F183.4: "It was deleted"; DB 670."""
        run = _running(services, chats, session, fake, person)
        fake.remove_environment(ENV)

        run = _relayed(services, session, run.id)

        turn = _latest_turn(session, run.id)
        assert turn.error == DELETED
        assert _closed_at(session, run.id) == turn.ended_at
        assert _last(session, run.id)["cause"] == "environment_stopped"
        assert _chat_of(session, run.id).environment_id == ENV

    def test_restarted_under_a_turn_it_carries_on_in_a_new_session_and_stays_open(
        self,
        session: DbSession,
        services: tuple[SessionStartService, RelayService],
        chats: StandaloneChatService,
        fake: _Chats,
        person: User,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """As a project chat's does (F71; DB 675)."""
        run = _running(services, chats, session, fake, person)
        fake.restart(ENV)
        fake.during_settle = lambda: fake.set_status(ENV, "running")
        handle = LoopHandle(f"relay:{run.id}")
        resume = services[1]._resume

        def resume_once(*args: Any) -> None:
            resume(*args)
            handle._request_stop()

        monkeypatch.setattr(services[1], "_resume", resume_once)

        services[1].relay(run.id, handle)

        run = _read(session, run.id)
        restarting = [
            stored.record.payload
            for stored in read_records(
                session, run.id, kind=RecordKind.SERVER, limit=50
            )
            if stored.record.payload["type"] == RESTARTING
        ]
        assert restarting == [
            {"type": RESTARTING, "text": f"{ENV_NAME} is restarting…"}
        ]
        assert run.state_code == SessionState.RUNNING
        assert _closed_at(session, run.id) is None
        # Its controller session created anew on the chat's conversation, its
        # Turn carried on there by the relay's next run.
        assert fake.create_bodies[-1]["resume"] == THREAD
        assert run.controller_session is not None
        assert _latest_turn(session, run.id).ended_at is None


class TestThePick:
    """A pick binds a chat whose environment is gone to another environment
    of its repository, in its own folder, for everyone; any other is refused
    (F180.5; DB 663, 670, 674)."""

    def test_it_binds_the_chat_there_in_its_own_folder_and_tells_it(
        self,
        session: DbSession,
        container: ServiceContainer,
        services: tuple[SessionStartService, RelayService],
        chats: StandaloneChatService,
        fake: _Chats,
        person: User,
        connection: SSEConnection,
    ) -> None:
        chat_id = _gone(services, chats, session, container, fake, person)
        _changes(connection)

        chat = chats.bind(chat_id, ENV_2)
        run_after_commit_callbacks()

        assert (chat.environment_id, chat.cwd) == (ENV_2, CWD)
        assert _changes(connection) == [(str(chat_id), "bound", None)]

    def test_the_next_message_resumes_the_conversation_there(
        self,
        session: DbSession,
        container: ServiceContainer,
        services: tuple[SessionStartService, RelayService],
        chats: StandaloneChatService,
        fake: _Chats,
        person: User,
    ) -> None:
        chat_id = _gone(services, chats, session, container, fake, person)
        chats.bind(chat_id, ENV_2)

        turn = chats.send(chat_id, person, "And now?")
        clear_after_commit_callbacks()
        run = _up(services, session, turn.session_id)

        assert (run.environment_id, run.state_code) == (ENV_2, SessionState.RUNNING)
        assert fake.create_bodies[-1] == {
            "cwd": CWD,
            "model": "opus",
            "reasoningEffort": "xhigh",
            "resume": THREAD,
        }

    def test_a_chat_whose_environment_is_not_gone_is_refused(
        self,
        session: DbSession,
        services: tuple[SessionStartService, RelayService],
        chats: StandaloneChatService,
        fake: _Chats,
        person: User,
    ) -> None:
        """A stopped environment is not gone."""
        run = _idle(services, chats, session, fake, person)
        fake.add_environment(ENV_2, repo=REPO)

        with pytest.raises(InvalidOperationException) as refused:
            chats.bind(_chat_id(session, run.id), ENV_2)

        assert refused.value.message == (
            "Cannot pick an environment because its environment is not gone"
        )
        assert _chat_of(session, run.id).environment_id == ENV

    def test_a_chat_still_running_is_refused(
        self,
        session: DbSession,
        services: tuple[SessionStartService, RelayService],
        chats: StandaloneChatService,
        fake: _Chats,
        person: User,
    ) -> None:
        """Its run's Session stays in its environment (DB 674): the report
        of the environment gone has not closed it yet."""
        run = _idle(services, chats, session, fake, person)
        session.get_one(Environment, ENV).last_state = GONE
        fake.add_environment(ENV_2, repo=REPO)

        with pytest.raises(InvalidOperationException) as refused:
            chats.bind(_chat_id(session, run.id), ENV_2)

        assert refused.value.message == (
            "Cannot pick an environment because it is still running"
        )

    def test_an_environment_of_another_repository_is_refused(
        self,
        session: DbSession,
        container: ServiceContainer,
        services: tuple[SessionStartService, RelayService],
        chats: StandaloneChatService,
        fake: _Chats,
        person: User,
    ) -> None:
        chat_id = _gone(services, chats, session, container, fake, person)
        fake.add_environment(ENV_3, name="Other-1", repo="example/Other")

        with pytest.raises(InvalidOperationException) as refused:
            chats.bind(chat_id, ENV_3)

        assert refused.value.message == (
            "Cannot pick an environment because Other-1 is not of the chat's repository"
        )
        assert session.get_one(StandaloneChat, chat_id).environment_id == ENV

    def test_an_environment_deleting_or_gone_is_refused(
        self,
        session: DbSession,
        container: ServiceContainer,
        services: tuple[SessionStartService, RelayService],
        chats: StandaloneChatService,
        fake: _Chats,
        person: User,
    ) -> None:
        chat_id = _gone(services, chats, session, container, fake, person)
        chats.environment_copies.touch(ENV_2)
        session.get_one(Environment, ENV_2).last_state = GONE

        with pytest.raises(InvalidOperationException) as refused:
            chats.bind(chat_id, ENV_2)

        assert refused.value.message == (
            "Cannot pick an environment because Camp-2 is gone"
        )

    def test_one_the_controller_does_not_have_is_not_found(
        self,
        session: DbSession,
        container: ServiceContainer,
        services: tuple[SessionStartService, RelayService],
        chats: StandaloneChatService,
        fake: _Chats,
        person: User,
    ) -> None:
        chat_id = _gone(services, chats, session, container, fake, person)

        with pytest.raises(RecordNotFoundException):
            chats.bind(chat_id, "example-nowhere-000000")
        with pytest.raises(RecordNotFoundException):
            chats.bind(uuid.uuid4(), ENV_2)

    def test_a_pilot_chat_has_no_binding(
        self,
        session: DbSession,
        chats: StandaloneChatService,
        the_store: Environment,
        person: User,
    ) -> None:
        turn = _to_pilot(chats, person)

        with pytest.raises(InvalidOperationException) as refused:
            chats.bind(_chat_id(session, turn.session_id), ENV)

        assert refused.value.message == (
            "Cannot pick an environment because a chat with Pilot is bound to no "
            "environment"
        )
        assert chat_environment(session, _chat_of(session, turn.session_id)) is None


class TestAgentsIsAskedFirst:
    """Pilot's first touch of an environment is asked of Agents between two transactions,
    on commits that are real: a call within the first Send's or the pick's would take a
    second connection beside it, which fails a test here, and what a lock kept true
    before the ask is checked again behind it."""

    @pytest.fixture
    def committed_fake(self, committed_app: Flask) -> Iterator[_Chats]:
        served = _Chats(keepalive_seconds=0.2)
        client_of(committed_app.container, served)
        served.add_environment(ENV_2, name="Camp-2", repo=REPO, status="stopped")
        try:
            yield served
        finally:
            served.close()

    @pytest.fixture
    def on_commits(
        self, committed_app: Flask, committed_fake: _Chats, supervise: Supervise
    ) -> tuple[SessionStartService, RelayService]:
        return _services(committed_app.container, supervise)

    @pytest.fixture
    def gone_chat(self, committed_app: Flask) -> uuid.UUID:
        """A chat of no run whose environment is gone."""
        with scoped_session(committed_app.container) as db:
            db.add_all(environment_rows(ENV, ENV_NAME, repo=REPO, last_state=GONE))
            db.flush()
            chat = StandaloneChat(
                kind_code=StandaloneChatKind.ENVIRONMENT,
                environment_id=ENV,
                cwd=CWD,
                model_code=ModelFamily.OPUS,
                reasoning_effort_code=ReasoningEffort.HIGH,
                title=WORDS,
                last_message_at=datetime.now(UTC),
            )
            db.add(chat)
            db.flush()
            return chat.id

    def test_a_first_send_makes_the_copy_with_the_chat(
        self,
        committed_app: Flask,
        committed_fake: _Chats,
        on_commits: tuple[SessionStartService, RelayService],
    ) -> None:
        container = committed_app.container
        with scoped_session(container):
            ada = put_person(container, "ada", "Ada Example")
        with scoped_session(container):
            _chats(container, on_commits).first_send(ada, WORDS, ENV_2, CWD)
            clear_after_commit_callbacks()

        with scoped_session(container) as db:
            chat = db.scalars(select(StandaloneChat)).one()
            copy = db.get_one(Environment, ENV_2)
            assert (chat.environment_id, copy.name) == (ENV_2, "Camp-2")

    def test_a_pick_binds_the_chat_there(
        self,
        committed_app: Flask,
        committed_fake: _Chats,
        on_commits: tuple[SessionStartService, RelayService],
        gone_chat: uuid.UUID,
    ) -> None:
        container = committed_app.container
        with scoped_session(container):
            _chats(container, on_commits).bind(gone_chat, ENV_2)

        with scoped_session(container) as db:
            assert db.get_one(StandaloneChat, gone_chat).environment_id == ENV_2

    def test_a_pick_beside_another_that_was_there_first_is_refused(
        self,
        committed_app: Flask,
        committed_fake: _Chats,
        on_commits: tuple[SessionStartService, RelayService],
        gone_chat: uuid.UUID,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """The other one's commit finds the chat's row free while Agents is asked."""
        container = committed_app.container
        committed_fake.add_environment(ENV_3, name="Camp-3", repo=REPO)
        agents = container.agents()
        ask = agents.environment

        def another_picks_first(env_id: str, *, afresh: bool) -> EnvironmentAnswer:
            answer: EnvironmentAnswer = ask(env_id, afresh=afresh)
            with container.session_maker()() as db:
                db.add_all(environment_rows(ENV_3, "Camp-3", repo=REPO))
                db.get_one(
                    StandaloneChat, gone_chat, with_for_update={"nowait": True}
                ).environment_id = ENV_3
                db.commit()
            return answer

        monkeypatch.setattr(agents, "environment", another_picks_first)

        with (
            pytest.raises(InvalidOperationException, match="is not gone"),
            scoped_session(container),
        ):
            _chats(container, on_commits).bind(gone_chat, ENV_2)

        with scoped_session(container) as db:
            assert db.get_one(StandaloneChat, gone_chat).environment_id == ENV_3
            assert db.get(Environment, ENV_2) is None

    @no_answer
    @pytest.mark.parametrize("asking", ["first-send", "pick"])
    def test_one_that_agents_does_not_answer_writes_nothing_and_can_be_made_again(
        self,
        committed_app: Flask,
        committed_fake: _Chats,
        on_commits: tuple[SessionStartService, RelayService],
        gone_chat: uuid.UUID,
        asking: str,
        arrived: bool,
    ) -> None:
        container = committed_app.container
        with scoped_session(container):
            ada = put_person(container, "ada", "Ada Example")

        def ask() -> None:
            with scoped_session(container):
                chats = _chats(container, on_commits)
                if asking == "pick":
                    chats.bind(gone_chat, ENV_2)
                else:
                    chats.first_send(ada, WORDS, ENV_2, CWD)
                clear_after_commit_callbacks()

        def bound_there() -> int:
            with scoped_session(container) as db:
                return len(
                    db.scalars(
                        select(StandaloneChat.id).where(
                            StandaloneChat.environment_id == ENV_2
                        )
                    ).all()
                )

        with unanswered(container, "environment", arrived=arrived):
            with pytest.raises(ControllerUnreachable):
                ask()
        with scoped_session(container) as db:
            assert db.get(Environment, ENV_2) is None
        assert bound_there() == 0

        ask()

        assert bound_there() == 1


class TestTheStartForAPersonAsked:
    @no_answer
    def test_one_that_agents_does_not_answer_holds_the_runs_start_until_it_does(
        self,
        session: DbSession,
        container: ServiceContainer,
        services: tuple[SessionStartService, RelayService],
        chats: StandaloneChatService,
        fake: _Chats,
        person: User,
        arrived: bool,
    ) -> None:
        """Held as at KubeCoder's silence. Where Agents had started it, the start goes
        on with the environment that runs."""
        starts, _ = services
        turn = _first(chats, person)
        clear_after_commit_callbacks()

        with unanswered(container, "bring_up_for_person", arrived=arrived) as asked:
            run = _up(services, session, turn.session_id)

        assert (run.state_code, asked) == (SessionState.HELD, [(ENV,)])
        assert starts.held(session, run) == Held(HeldReason.CONTROLLER_UNREACHABLE)
        assert fake.environment(ENV).status == ("running" if arrived else "stopped")

        starts.run_probe(session)
        starts.release(LoopHandle("start:held"))
        clear_after_commit_callbacks()
        run = _up(services, session, run.id)

        assert (run.state_code, run.environment_id) == (SessionState.RUNNING, ENV)
        assert fake.environment(ENV).status == "running"
        assert len(fake.create_bodies) == 1


class TestItsFolderAsked:
    """The chat's folder is asked of Agents before its run's create (DB 676)."""

    @no_answer
    def test_a_folder_that_agents_does_not_answer_for_holds_the_start_until_it_does(
        self,
        session: DbSession,
        container: ServiceContainer,
        services: tuple[SessionStartService, RelayService],
        chats: StandaloneChatService,
        fake: _Chats,
        controller_outage: ControllerOutage,
        person: User,
        arrived: bool,
    ) -> None:
        """Held as at KubeCoder's silence, for that reason: a release while it
        lasts moves nothing, so the start does not go round and round."""
        starts, _ = services
        turn = _first(chats, person)
        clear_after_commit_callbacks()

        with unanswered(container, "check_folder", arrived=arrived) as asked:
            run = _up(services, session, turn.session_id)
            starts.release(LoopHandle("start:held"))
            run = _read(session, run.id)

            assert (run.state_code, asked) == (SessionState.HELD, [(ENV, CWD)])
            assert starts.held(session, run) == Held(HeldReason.CONTROLLER_UNREACHABLE)
            assert (controller_outage.holds, fake.create_bodies) == (True, [])

        # KubeCoder answers the gate's probe, which lets the start go on.
        starts.run_probe(session)
        starts.release(LoopHandle("start:held"))
        clear_after_commit_callbacks()
        run = _up(services, session, run.id)

        assert (run.state_code, run.environment_id) == (SessionState.RUNNING, ENV)
        assert (len(fake.create_bodies), len(fake.sent)) == (1, 1)


class TestTheBindBack:
    """A run whose start finds its folder missing from the environment a
    pick bound its chat to, listed before its create, binds the chat back, in
    that transaction, to the environment it ran in before (DB 676; F180.5)."""

    def test_its_chat_is_back_on_its_gone_environment_and_told(
        self,
        session: DbSession,
        container: ServiceContainer,
        services: tuple[SessionStartService, RelayService],
        chats: StandaloneChatService,
        fake: _Chats,
        person: User,
        connection: SSEConnection,
    ) -> None:
        chat_id = _gone(services, chats, session, container, fake, person)
        chats.bind(chat_id, ENV_2)
        turn = chats.send(chat_id, person, "And now?")
        clear_after_commit_callbacks()
        _changes(connection)
        fake.remove_file(ENV_2, IN_CWD)

        run = _up(services, session, turn.session_id)

        assert session.get_one(Turn, turn.id).error == NO_FOLDER
        assert _closed_at(session, run.id) is not None
        assert run.environment_id == ENV_2
        assert session.get_one(StandaloneChat, chat_id).environment_id == ENV
        assert _changes(connection) == [
            (str(chat_id), "turn_ended", str(run.id)),
            (str(chat_id), "closed", str(run.id)),
            (str(chat_id), "bound", None),
        ]

    def test_each_pick_that_misses_its_folder_is_undone_to_where_it_ran(
        self,
        session: DbSession,
        container: ServiceContainer,
        services: tuple[SessionStartService, RelayService],
        chats: StandaloneChatService,
        fake: _Chats,
        person: User,
    ) -> None:
        """A run that failed at its start ran nowhere: a second pick that
        misses its folder binds the chat back to its gone environment, never
        to the first pick's."""
        chat_id = _gone(services, chats, session, container, fake, person)
        fake.remove_file(ENV_2, IN_CWD)
        fake.add_environment(ENV_3, repo=REPO)
        for picked in (ENV_2, ENV_3):
            chats.bind(chat_id, picked)
            turn = chats.send(chat_id, person, "And now?")
            clear_after_commit_callbacks()
            _up(services, session, turn.session_id)

            assert session.get_one(StandaloneChat, chat_id).environment_id == ENV

    @pytest.mark.parametrize("failing", ["start", "create"])
    def test_a_start_failing_otherwise_keeps_the_pick(
        self,
        session: DbSession,
        container: ServiceContainer,
        services: tuple[SessionStartService, RelayService],
        chats: StandaloneChatService,
        fake: _Chats,
        person: User,
        failing: str,
    ) -> None:
        """Its environment's start failing, or its create refused, even
        `422`."""
        chat_id = _gone(services, chats, session, container, fake, person)
        chats.bind(chat_id, ENV_2)
        if failing == "start":
            fake.settle_starts(
                ENV_2, "error", Issue(severity="error", title=POD_FAILED)
            )
        else:
            fake.refusal = FakeControllerProblem(422, "validation-error", REFUSED)
        turn = chats.send(chat_id, person, "And now?")
        clear_after_commit_callbacks()

        _up(services, session, turn.session_id)

        assert session.get_one(StandaloneChat, chat_id).environment_id == ENV_2

    def test_its_folder_missing_where_no_pick_bound_it_binds_nothing(
        self,
        session: DbSession,
        container: ServiceContainer,
        services: tuple[SessionStartService, RelayService],
        chats: StandaloneChatService,
        fake: _Chats,
        person: User,
        connection: SSEConnection,
    ) -> None:
        """Its run before ran in the same environment."""
        run = _idle(services, chats, session, fake, person)
        chat_id = _chat_id(session, run.id)
        fake.set_status(ENV, "stopped")
        container.session_uses().of(run).environment_stopped(
            session, run, StopCause.ENVIRONMENT_STOPPED, datetime.now(UTC), None
        )
        turn = chats.send(chat_id, person, "And now?")
        clear_after_commit_callbacks()
        _changes(connection)
        fake.remove_file(ENV, IN_CWD)

        _up(services, session, turn.session_id)

        assert session.get_one(StandaloneChat, chat_id).environment_id == ENV
        assert "bound" not in [change for _, change, _ in _changes(connection)]


class TestItsEnvironmentsName:
    """While its environment exists a chat names it as KubeCoder names it
    now; once it is gone, by its last name, keeping its repository (F182.7)."""

    def test_it_follows_a_rename_and_keeps_the_last_name_once_gone(
        self,
        session: DbSession,
        services: tuple[SessionStartService, RelayService],
        chats: StandaloneChatService,
        fake: _Chats,
        person: User,
    ) -> None:
        run = _idle(services, chats, session, fake, person)
        chat = _chat_of(session, run.id)
        assert chat_environment(session, chat) == ChatEnvironment(
            id=ENV, name=ENV_NAME, repo=REPO, gone=False
        )
        row = session.get_one(Environment, ENV)

        # The fleet consumer writes each report of the environment on its row.
        row.name = "Camp-renamed"
        renamed = chat_environment(session, chat)
        row.last_state = GONE
        gone = chat_environment(session, chat)

        assert renamed is not None and renamed.name == "Camp-renamed"
        assert gone == ChatEnvironment(
            id=ENV, name="Camp-renamed", repo=REPO, gone=True
        )

    def test_one_no_report_reached_is_named_by_its_id(
        self, session: DbSession, person: User
    ) -> None:
        """As a transcript's publication writes it (`reported_columns`)."""
        session.add_all(environment_rows(ENV, ENV))
        chat = StandaloneChat(
            kind_code=StandaloneChatKind.ENVIRONMENT,
            environment_id=ENV,
            cwd=CWD,
            model_code=ModelFamily.OPUS,
            reasoning_effort_code=ReasoningEffort.XHIGH,
            title=WORDS,
            last_message_at=datetime.now(UTC),
        )
        session.add(chat)
        session.flush()

        named = chat_environment(session, chat)

        assert named is not None and (named.name, named.gone) == (ENV, False)
