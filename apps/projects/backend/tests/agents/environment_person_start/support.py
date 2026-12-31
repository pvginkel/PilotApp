"""The helpers the person's start's tests share."""

from datetime import UTC, datetime, timedelta

import pytest

from app.agents.environment_answers import PersonStartFailed
from app.agents.environment_person_start import PersonStart, StartUnderWay
from app.services.container import ServiceContainer
from app.services.fake_controller import FakeController
from tests.support.environments import ENV
from tests.support.supervisor import WAIT_SECONDS, wait_until

START = f"POST /environments/{ENV}/start"


CAP = "node example-node is at its environment limit"


OLDER = "yours-older"


NEWER = "yours-newer"


"""Two environments of the operator's, last used by KubeCoder in that order."""


ROOM_LOGGER = "app.agents.environment_room"


ERROR = "The environment's pod cannot start"


def _person_start(container: ServiceContainer) -> PersonStart:
    return PersonStart(
        container=container,
        environment_service=container.environment_service(),
        outage=container.controller_outage(),
        tell_ended=container.environment_pages().start_ended,
    )


def _starts(fake: FakeController) -> list[str]:
    return [call for call in fake.calls if call == START]


def _waiting(fake: FakeController) -> None:
    """Wait until the start waits on the environment's bring-up."""
    wait_until(
        lambda: any(
            call.startswith(f"GET /environments/{ENV}?wait=") for call in fake.calls
        ),
        "waiting on the bring-up",
    )


def _failure(start: StartUnderWay) -> PersonStartFailed:
    with pytest.raises(PersonStartFailed) as raised:
        start.ended(WAIT_SECONDS)
    return raised.value


def _hours_ago(hours: float) -> datetime:
    return datetime.now(UTC).replace(microsecond=0) - timedelta(hours=hours)
