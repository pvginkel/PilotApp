"""The helpers the reading's tests share."""

from collections.abc import Callable

from app.dashboard.reading import Checked
from app.dashboard.state import State

PROJECT = "5b0e6a4c-2f4a-4d7e-9b1e-0c3f0c7c1a2b"


Reads = Callable[..., Checked]


Refuses = Callable[[str], list[str]]


def _state(reads: Reads, written: str) -> State:
    checked: Checked = reads(written)
    assert checked.notes == ()
    return checked.state
