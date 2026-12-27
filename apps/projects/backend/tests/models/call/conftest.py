"""The fixtures the call model's tests share."""

import pytest
from sqlalchemy.orm import Session as DbSession

from app.models import Call, ComponentVersion, Model, Tool, Transcript
from tests.support import transcripts
from tests.support.transcripts import OPUS, OTHER


@pytest.fixture
def collector(session: DbSession) -> ComponentVersion:
    """The collector's version that reads the transcripts."""
    return transcripts.component_version(session)


@pytest.fixture
def thread(session: DbSession, collector: ComponentVersion) -> Transcript:
    """A main thread, with the model that answers its Calls and the tool
    they call met."""
    transcripts.reference(session, Model, OPUS)
    transcripts.reference(session, Tool, "Bash")
    return transcripts.transcript(session, collector)


@pytest.fixture
def other(session: DbSession, collector: ComponentVersion) -> Transcript:
    """Another main thread."""
    return transcripts.transcript(session, collector, session_id=OTHER)


@pytest.fixture
def request_(session: DbSession, thread: Transcript) -> Call:
    """The main thread's first Call."""
    return transcripts.call(session, thread, 1)
