"""The session starts and the fake controller of the starts' own tests, so that
a work item comes to each state here as it does there."""

from tests.services.session_start.conftest import (  # noqa: F401
    _no_callbacks,
    fake,
    hard_starts,
    project,
    slotted,
    starts,
)
