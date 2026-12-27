"""The fixtures the labeller's tests share."""

from pathlib import Path

import pytest
from pilot_scenario import SCENARIO, Builder

from tests.labeller.support import UNTIL


@pytest.fixture
def home(tmp_path: Path) -> Path:
    """A fleet's home that holds the scenario's transcripts and the stub
    labeller's run records."""
    Builder(SCENARIO, UNTIL).write(tmp_path)
    return tmp_path
