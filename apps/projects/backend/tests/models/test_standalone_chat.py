"""Standalone Chat, Standalone Chat Run and Standalone Chat Read: what a row
must hold (DB decisions 93 and 94; assertions 662 to 682;
`design/database/physical-appendix.md`, Subtypes and Indexes worth naming)."""

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import DataError
from sqlalchemy.orm import Session as DbSession

from app.models import (
    Environment,
    Project,
    Session,
    StandaloneChat,
    StandaloneChatRead,
    StandaloneChatRun,
    User,
)
from app.models.reference import (
    ModelFamily,
    ReasoningEffort,
    SessionState,
    StandaloneChatKind,
)
from tests.support.database import violated_constraint

SENT_AT = datetime(2026, 12, 12, 9, 30, tzinfo=UTC)
CWD = "/work/Downloads"


def _chat(**overrides: object) -> StandaloneChat:
    """A chat in an environment, first sent at `SENT_AT`."""
    values: dict[str, object] = {
        "kind_code": StandaloneChatKind.ENVIRONMENT,
        "environment_id": None,
        "cwd": CWD,
        "model_code": ModelFamily.OPUS,
        "reasoning_effort_code": ReasoningEffort.XHIGH,
        "title": "Why the fetch times out on Sundays",
        "created_at": SENT_AT,
        "last_message_at": SENT_AT,
    }
    values.update(overrides)
    return StandaloneChat(**values)


def _pilot_chat(**overrides: object) -> StandaloneChat:
    """A Pilot chat: no environment, no folder."""
    values: dict[str, object] = {
        "kind_code": StandaloneChatKind.PILOT,
        "cwd": None,
        "title": "Which projects waited on me longest?",
    }
    values.update(overrides)
    return _chat(**values)


def _session(
    db: DbSession, environment: Environment, kind_code: str = "standalone"
) -> Session:
    """A Session on no project, of Session Kind `standalone` unless given."""
    run = Session(
        environment_id=environment.id,
        kind_code=kind_code,
        cwd=CWD,
        token_hash=uuid.uuid4().hex * 2,
        state_code=SessionState.STARTING,
    )
    db.add(run)
    db.flush()
    return run


def _run(
    db: DbSession, chat: StandaloneChat, environment: Environment, **overrides: object
) -> StandaloneChatRun:
    """A run of `chat`, open unless given its close, its Session made with
    it."""
    values: dict[str, object] = {
        "id": _session(db, environment).id,
        "session_kind_code": "standalone",
        "standalone_chat_id": chat.id,
    }
    values.update(overrides)
    return StandaloneChatRun(**values)


@pytest.fixture
def chat(session: DbSession, environment: Environment) -> StandaloneChat:
    """A chat in ``environment``."""
    row = _chat(environment_id=environment.id)
    session.add(row)
    session.flush()
    return row


class TestStandaloneChat:
    def test_a_chat_in_an_environment_is_bound_to_it_in_a_folder(
        self, session: DbSession, chat: StandaloneChat, environment: Environment
    ) -> None:
        """DB 670; its conversation none until a run comes up (673)."""
        session.expire(chat)

        assert (
            chat.kind_code,
            chat.environment_id,
            chat.cwd,
            chat.model_code,
            chat.reasoning_effort_code,
            chat.conversation_id,
            chat.created_at,
            chat.last_message_at,
        ) == (
            StandaloneChatKind.ENVIRONMENT,
            environment.id,
            CWD,
            ModelFamily.OPUS,
            ReasoningEffort.XHIGH,
            None,
            SENT_AT,
            SENT_AT,
        )

    def test_a_pilot_chat_has_no_environment_and_no_folder(
        self, session: DbSession
    ) -> None:
        chat = _pilot_chat(
            model_code=ModelFamily.FABLE, reasoning_effort_code=ReasoningEffort.MAX
        )
        session.add(chat)
        session.flush()
        session.expire(chat)

        assert (chat.environment_id, chat.cwd, chat.model_code) == (
            None,
            None,
            ModelFamily.FABLE,
        )

    def test_a_chat_bound_to_a_gone_environment_stays_bound(
        self, session: DbSession, chat: StandaloneChat, environment: Environment
    ) -> None:
        """DB 670: until a pick binds it to another."""
        environment.last_state = "gone"
        session.flush()
        session.expire(chat)

        assert chat.environment_id == environment.id

    def test_a_chat_in_an_environment_is_bound(
        self, session: DbSession, environment: Environment
    ) -> None:
        session.add(_chat())

        assert violated_constraint(session) == "ck_standalone_chats_binding"

    def test_a_chat_in_an_environment_has_a_folder(
        self, session: DbSession, environment: Environment
    ) -> None:
        session.add(_chat(environment_id=environment.id, cwd=None))

        assert violated_constraint(session) == "ck_standalone_chats_binding"

    def test_a_pilot_chat_is_bound_to_no_environment(
        self, session: DbSession, environment: Environment
    ) -> None:
        session.add(_pilot_chat(environment_id=environment.id))

        assert violated_constraint(session) == "ck_standalone_chats_binding"

    def test_a_pilot_chat_has_no_folder(self, session: DbSession) -> None:
        session.add(_pilot_chat(cwd=CWD))

        assert violated_constraint(session) == "ck_standalone_chats_binding"

    def test_it_is_bound_to_an_environment_pilot_has_touched(
        self, session: DbSession
    ) -> None:
        session.add(_chat(environment_id="example-unknown-1"))

        assert violated_constraint(session) == "standalone_chats_environment_id_fkey"

    @pytest.mark.parametrize(
        ("column", "value", "enum"),
        [
            ("kind_code", "project", "standalone_chat_kind"),
            ("model_code", "haiku", "model_family"),
            ("reasoning_effort_code", "extra", "reasoning_effort"),
        ],
    )
    def test_its_kind_model_and_effort_are_on_their_lists(
        self, session: DbSession, column: str, value: str, enum: str
    ) -> None:
        """DB 662, 664, 665: the lists are the record's (DB Standalone chats
        and Turns)."""
        values = {
            "kind_code": "pilot",
            "model_code": "opus",
            "reasoning_effort_code": "xhigh",
        } | {column: value}

        with pytest.raises(DataError, match=enum):
            session.execute(
                text(
                    "INSERT INTO standalone_chats (id, kind_code, model_code,"
                    " reasoning_effort_code, title, last_message_at)"
                    " VALUES (:id, :kind_code, :model_code,"
                    " :reasoning_effort_code, 'Hello', now())"
                ),
                {"id": uuid.uuid4(), **values},
            )


class TestStandaloneChatRun:
    def test_a_run_is_its_sessions_identity(
        self, session: DbSession, chat: StandaloneChat, environment: Environment
    ) -> None:
        """DB 667: a Session on no project, open until it closes (675)."""
        run = _run(session, chat, environment)
        session.add(run)
        session.flush()
        session.expire(run)

        held = session.get_one(Session, run.id)
        assert (run.standalone_chat_id, run.closed_at) == (chat.id, None)
        assert (held.kind_code, held.project_id) == ("standalone", None)

    def test_a_run_is_a_standalone_session(
        self, session: DbSession, chat: StandaloneChat, environment: Environment
    ) -> None:
        session.add(_run(session, chat, environment, session_kind_code="chat"))

        assert violated_constraint(session) == "ck_standalone_chat_runs_session_kind"

    def test_a_runs_session_is_of_its_kind(
        self,
        session: DbSession,
        chat: StandaloneChat,
        environment: Environment,
        project: Project,
    ) -> None:
        """The key reaches `sessions (id, kind_code)`, so a run is never
        another subtype's Session (`design/database/physical-appendix.md`,
        Subtypes)."""
        other = Session(
            project_id=project.id,
            environment_id=environment.id,
            kind_code="chat",
            cwd="/work/PilotProjects",
            token_hash=uuid.uuid4().hex * 2,
            state_code=SessionState.STARTING,
        )
        session.add(other)
        session.flush()
        session.add(_run(session, chat, environment, id=other.id))

        assert (
            violated_constraint(session)
            == "standalone_chat_runs_id_session_kind_code_fkey"
        )

    def test_a_run_runs_a_chat(
        self, session: DbSession, environment: Environment
    ) -> None:
        session.add(
            StandaloneChatRun(
                id=_session(session, environment).id,
                session_kind_code="standalone",
                standalone_chat_id=uuid.uuid4(),
            )
        )

        assert (
            violated_constraint(session)
            == "standalone_chat_runs_standalone_chat_id_fkey"
        )

    def test_a_chat_has_one_open_run_at_a_time(
        self, session: DbSession, chat: StandaloneChat, environment: Environment
    ) -> None:
        """DB 672."""
        session.add(_run(session, chat, environment))
        session.flush()
        session.add(_run(session, chat, environment))

        assert violated_constraint(session) == "uq_standalone_chat_runs_open"

    def test_its_closed_runs_stand_beside_its_open_one(
        self,
        session: DbSession,
        chat: StandaloneChat,
        environment: Environment,
    ) -> None:
        """DB 672: one at a time, many over time, each kept."""
        closed = [
            _run(session, chat, environment, closed_at=SENT_AT + timedelta(hours=n))
            for n in (1, 2)
        ]
        session.add_all([*closed, _run(session, chat, environment)])
        session.flush()

        assert session.scalars(
            select(StandaloneChatRun.closed_at)
            .where(StandaloneChatRun.standalone_chat_id == chat.id)
            .order_by(StandaloneChatRun.closed_at)
        ).all() == [SENT_AT + timedelta(hours=1), SENT_AT + timedelta(hours=2), None]

    def test_each_chat_has_its_own_open_run(
        self, session: DbSession, chat: StandaloneChat, environment: Environment
    ) -> None:
        other = _pilot_chat()
        session.add(other)
        session.flush()
        session.add_all(
            [_run(session, chat, environment), _run(session, other, environment)]
        )
        session.flush()

        assert set(
            session.scalars(
                select(StandaloneChatRun.standalone_chat_id).where(
                    StandaloneChatRun.closed_at.is_(None)
                )
            )
        ) == {chat.id, other.id}


class TestStandaloneChatRead:
    def test_a_person_reads_a_chat_to_a_moment(
        self, session: DbSession, chat: StandaloneChat, person: User
    ) -> None:
        read = StandaloneChatRead(
            user_id=person.id, standalone_chat_id=chat.id, read_at=SENT_AT
        )
        session.add(read)
        session.flush()
        session.expire(read)

        assert read.read_at == SENT_AT

    def test_a_person_has_one_read_mark_per_chat(
        self, session: DbSession, chat: StandaloneChat, person: User
    ) -> None:
        """DB 680: one per User and Standalone Chat."""
        session.add(
            StandaloneChatRead(
                user_id=person.id, standalone_chat_id=chat.id, read_at=SENT_AT
            )
        )
        session.flush()
        session.add(
            StandaloneChatRead(
                user_id=person.id,
                standalone_chat_id=chat.id,
                read_at=SENT_AT + timedelta(minutes=5),
            )
        )

        assert violated_constraint(session) == "standalone_chat_reads_pkey"

    def test_a_read_mark_is_of_a_chat(self, session: DbSession, person: User) -> None:
        session.add(
            StandaloneChatRead(
                user_id=person.id, standalone_chat_id=uuid.uuid4(), read_at=SENT_AT
            )
        )

        assert (
            violated_constraint(session)
            == "standalone_chat_reads_standalone_chat_id_fkey"
        )

    def test_a_read_mark_is_a_users(
        self, session: DbSession, chat: StandaloneChat
    ) -> None:
        session.add(
            StandaloneChatRead(
                user_id=uuid.uuid4(), standalone_chat_id=chat.id, read_at=SENT_AT
            )
        )

        assert violated_constraint(session) == "standalone_chat_reads_user_id_fkey"
