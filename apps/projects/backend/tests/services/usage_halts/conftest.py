"""The fixtures the usage halts' tests share."""

from collections.abc import Iterator

import pytest

from app.services import usage_halts as usage_halts_module
from tests.services.usage_halts.support import RECEIVED_AT, _Clock


@pytest.fixture
def clock(monkeypatch: pytest.MonkeyPatch) -> Iterator[type[_Clock]]:
    """The halts' clock, at RECEIVED_AT until a test moves it."""

    class Clock(_Clock):
        at = RECEIVED_AT

    monkeypatch.setattr(usage_halts_module, "datetime", Clock)
    yield Clock
