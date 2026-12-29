"""The helpers the standalone chats' tests share."""

import uuid
from datetime import UTC, datetime, timedelta

from flask.testing import FlaskClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session as DbSession

from app import models
from app.models import Environment, StandaloneChat, StandaloneChatRun, Turn, User
from app.models.reference import (
    ModelFamily,
    ReasoningEffort,
    RecordKind,
    SessionState,
    StandaloneChatKind,
    TurnCause,
)
from app.services.container import ServiceContainer

SUBJECT = "subject-ada"


BEA = "subject-bea"


CHATS = "/api/projects/ui/chat"


ENV = "example-camp-1a2b3c"


ENV_NAME = "Camp-1"


REPO = "example/Camp"


CWD = "/work/Camp"


TITLE = "Why the badge renders twice"


THREAD = "thread-1"


def _sign_in(client: FlaskClient, subject: str = SUBJECT) -> None:
    response = client.post(
        "/api/projects/testing/auth/session",
        json={"subject": subject, "roles": ["editor"]},
    )
    assert response.status_code == 201, response.get_json()


def _stamp(at: datetime) -> str:
    """A time as the API writes it."""
    return at.isoformat().replace("+00:00", "Z")


def _ago(minutes: int) -> datetime:
    return datetime.now(UTC) - timedelta(minutes=minutes)


def _environment(
    db: DbSession,
    env_id: str = ENV,
    *,
    name: str = ENV_NAME,
    repo: str | None = REPO,
    state: str | None = "running",
) -> Environment:
    row = Environment(id=env_id, name=name, repo=repo, exempt=False, last_state=state)
    db.add(row)
    db.flush()
    return row


def _chat(
    db: DbSession,
    *,
    title: str = TITLE,
    env_id: str | None = ENV,
    last: datetime | None = None,
    conversation: str | None = None,
) -> StandaloneChat:
    """A chat in `env_id`, a chat with Pilot where None, its last message
    `last`."""
    if env_id is not None and db.get(Environment, env_id) is None:
        _environment(db, env_id)
    chat = StandaloneChat(
        kind_code=StandaloneChatKind.ENVIRONMENT
        if env_id is not None
        else StandaloneChatKind.PILOT,
        environment_id=env_id,
        cwd=CWD if env_id is not None else None,
        model_code=ModelFamily.OPUS,
        reasoning_effort_code=ReasoningEffort.XHIGH,
        conversation_id=conversation,
        title=title,
        last_message_at=last or _ago(5),
    )
    db.add(chat)
    db.flush()
    return chat


def _run(
    db: DbSession,
    chat: StandaloneChat,
    *,
    at: datetime,
    state: SessionState = SessionState.IDLE,
    closed: datetime | None = None,
    conversation: str | None = None,
    controller_session: str | None = None,
) -> models.Session:
    """A run of the chat, its Session made at `at`."""
    run = models.Session(
        environment_id=chat.environment_id,
        kind_code="standalone",
        cwd=chat.cwd or "/work/PilotProjects",
        conversation_id=conversation,
        controller_session=controller_session,
        token_hash=uuid.uuid4().hex,
        state_code=state,
        created_at=at,
    )
    db.add(run)
    db.flush()
    db.add(
        StandaloneChatRun(
            id=run.id,
            session_kind_code="standalone",
            standalone_chat_id=chat.id,
            closed_at=closed,
        )
    )
    db.flush()
    return run


def _turn(
    container: ServiceContainer,
    run: models.Session,
    author: User,
    words: str,
    *,
    at: datetime,
    ended: datetime | None = None,
) -> Turn:
    """A person's Turn of the run, sent at `at`, its `send` record written."""
    db = container.db_session()
    seq = (
        db.scalar(select(func.max(Turn.seq)).where(Turn.session_id == run.id)) or 0
    ) + 1
    turn = Turn(
        session_id=run.id,
        seq=seq,
        author_user_id=author.id,
        message=f"The message, from {author.handle}:\n{words}",
        words=words,
        started_at=at,
        ended_at=ended,
        cause_code=TurnCause.PERSON,
    )
    db.add(turn)
    db.flush()
    container.session_record_service().append(run.id, RecordKind.SEND, turn_id=turn.id)
    return turn
