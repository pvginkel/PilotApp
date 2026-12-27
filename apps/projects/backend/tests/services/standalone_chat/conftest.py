"""The fixtures the standalone chat's tests share."""

from collections.abc import Iterator

import pytest
from sqlalchemy.orm import Session as DbSession

from app.models import Environment, User
from app.models.reference import UserKind
from app.services.chat_close_service import ChatCloseService
from app.services.container import ServiceContainer
from app.services.relay_service import RelayService
from app.services.session_start_service import SessionStartService
from app.services.sse_connection_manager import SSEConnection
from app.services.standalone_chat_service import StandaloneChatService
from app.services.standalone_chat_title import StandaloneChatTitles
from app.utils.after_commit import clear_after_commit_callbacks
from tests.services.standalone_chat.support import (
    CLOSE_AFTER,
    ENV,
    ENV_NAME,
    REPO,
    _Chats,
    _chats,
    _in_the_fleet,
    _services,
    _with_folder,
)
from tests.support.fake_controller import client_of
from tests.support.supervisor import Supervise


@pytest.fixture(autouse=True)
def _no_callbacks() -> Iterator[None]:
    clear_after_commit_callbacks()
    yield
    clear_after_commit_callbacks()


@pytest.fixture
def fake(container: ServiceContainer) -> Iterator[_Chats]:
    """The fake controller, `container`'s client on it, with the chat's
    environment, stopped, the chat's folder on its tree."""
    served = _Chats(keepalive_seconds=0.2)
    client_of(container, served)
    served.add_environment(ENV, name=ENV_NAME, repo=REPO, status="stopped")
    _with_folder(served, ENV)
    try:
        yield served
    finally:
        served.close()


@pytest.fixture
def services(
    container: ServiceContainer, fake: _Chats, supervise: Supervise
) -> tuple[SessionStartService, RelayService]:
    return _services(container, supervise)


@pytest.fixture
def chats(
    container: ServiceContainer, services: tuple[SessionStartService, RelayService]
) -> StandaloneChatService:
    return _chats(container, services)


@pytest.fixture
def other(session: DbSession) -> User:
    """A second person who has signed in."""
    user = User(
        kind_code=UserKind.PERSON,
        subject="subject-bo",
        handle="bo",
        name="Bo Example",
        avatar_slot=2,
    )
    session.add(user)
    session.flush()
    return user


@pytest.fixture
def connection(container: ServiceContainer, person: User) -> Iterator[SSEConnection]:
    """An open connection of the person's, which hears Chat's events."""
    manager = container.sse_connection_manager()
    assert person.subject is not None
    opened = manager.on_connect("ada-1", person.subject)
    try:
        yield opened
    finally:
        manager.on_disconnect(opened)


@pytest.fixture
def closes(container: ServiceContainer, supervise: Supervise) -> ChatCloseService:
    """The close timer, `chat_close_timeout` `CLOSE_AFTER`."""
    supervisor, _ = supervise(container)
    return ChatCloseService(
        container=container,
        supervisor=supervisor,
        session_streams=container.session_stream_service(),
        close_after_seconds=CLOSE_AFTER,
    )


@pytest.fixture
def titles(container: ServiceContainer, supervise: Supervise) -> StandaloneChatTitles:
    supervisor, _ = supervise(container)
    return StandaloneChatTitles(container=container, supervisor=supervisor)


@pytest.fixture
def the_store(store: Environment, fake: _Chats) -> Environment:
    """The store the record names, stopped in the fleet."""
    _in_the_fleet(fake, store.id, "stopped")
    return store
