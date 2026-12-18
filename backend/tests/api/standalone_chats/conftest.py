"""The fixtures the standalone chats' tests share."""

from collections.abc import Iterator

import pytest
from dependency_injector import providers
from sqlalchemy.orm import Session as DbSession

from app.models import User
from app.models.reference import UserKind
from app.services.container import ServiceContainer
from app.services.environment_service import EnvironmentService
from app.services.standalone_chat_service import StandaloneChatService
from app.utils.after_commit import clear_after_commit_callbacks
from tests.api.standalone_chats.support import BEA, ENV, ENV_NAME, REPO
from tests.support.fake_controller import ServedFakeController, client_of
from tests.support.starts import configured_starts_and_relays
from tests.support.supervisor import Supervise


@pytest.fixture(autouse=True)
def _no_callbacks() -> Iterator[None]:
    clear_after_commit_callbacks()
    yield
    clear_after_commit_callbacks()


@pytest.fixture
def bea(session: DbSession) -> User:
    """A second person who has signed in."""
    user = User(
        kind_code=UserKind.PERSON,
        subject=BEA,
        handle="bea",
        name="Bea Example",
        avatar_slot=2,
    )
    session.add(user)
    session.flush()
    return user


@pytest.fixture
def fake(container: ServiceContainer) -> Iterator[ServedFakeController]:
    """The fake controller, the container's client on it, with the chat's
    environment, stopped."""
    served = ServedFakeController(keepalive_seconds=0.2)
    client_of(container, served)
    served.add_environment(ENV, name=ENV_NAME, repo=REPO, status="stopped")
    try:
        yield served
    finally:
        served.close()


@pytest.fixture
def chats(
    container: ServiceContainer, supervise: Supervise, fake: ServedFakeController
) -> Iterator[StandaloneChatService]:
    """The routes' Chat service with a controller configured, its starts on a
    supervisor whose loops never run, the brain's model and effort `opus` and
    `xhigh`."""
    starts, relays = configured_starts_and_relays(container, supervise)
    service = StandaloneChatService(
        db=container.db_session(),
        container=container,
        relay_service=relays,
        session_start_service=starts,
        session_record_service=container.session_record_service(),
        environment_service=EnvironmentService(
            container=container, stop_after_seconds=1800
        ),
        controller_configured=True,
        brain_model="opus",
        brain_reasoning_effort="xhigh",
    )
    container.standalone_chat_service.override(providers.Object(service))
    try:
        yield service
    finally:
        container.standalone_chat_service.reset_last_overriding()
