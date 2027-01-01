"""The ways in which a start comes to its environment, each on real commits and run by
hand, for the tests of its lease and of the two calls that it makes of Agents."""

import uuid
from collections.abc import Callable

import pytest
from sqlalchemy.orm import Session as DbSession

from app.database import scoped_session
from app.models import Environment, Project, User
from app.models.reference import SessionState
from app.services.container import ServiceContainer
from app.services.session_start_service import SessionStartService
from app.utils.after_commit import clear_after_commit_callbacks
from tests.services.session_start.support import (
    CWD,
    NAMED,
    SLUG,
    _chat,
    _committed,
    _committed_project,
    _free,
    _not_pilots,
    _place_in,
    _Recording,
    _run,
    _services,
    _start_work,
)
from tests.services.standalone_chat.support import _chats, _person_start
from tests.support.fake_sidecar import STORE_ENVIRONMENT_ID
from tests.support.supervisor import Supervise

TITLE = "Renaming the badge"


class _Starts:
    """The starts on a project, each of which a test runs by hand."""

    def __init__(
        self, container: ServiceContainer, fake: _Recording, supervise: Supervise
    ) -> None:
        self.container = container
        self.fake = fake
        self.starts: SessionStartService = _services(container, supervise)[0]
        self.project = _committed_project(container)

    def written(
        self, write: "Callable[[_Starts, DbSession, Project], uuid.UUID]"
    ) -> uuid.UUID:
        """The Session of the start that `write` writes, committed and still to run;
        nothing has been asked of KubeCoder for it."""
        with scoped_session(self.container) as db:
            run_id = write(self, db, db.get_one(Project, self.project))
            clear_after_commit_callbacks()
        assert self.state(run_id) == SessionState.STARTING
        self.fake.calls.clear()
        return run_id

    def run(self, run_id: uuid.UUID) -> None:
        _run(self.starts, _committed(self.container, run_id))

    def state(self, run_id: uuid.UUID) -> SessionState:
        return _committed(self.container, run_id).state_code


def _takes_a_free_one(starts: _Starts, db: DbSession, project: Project) -> uuid.UUID:
    _free(db, starts.fake)
    return _start_work(starts.starts, db, project).id


def _has_one_made(starts: _Starts, db: DbSession, project: Project) -> uuid.UUID:
    return _start_work(starts.starts, db, project).id


def _placed_by_name(starts: _Starts, db: DbSession, project: Project) -> uuid.UUID:
    _not_pilots(starts.fake)
    return _place_in(starts.starts, db, project).id


def _goes_on(starts: _Starts, db: DbSession, project: Project) -> uuid.UUID:
    run_id = _placed_by_name(starts, db, project)
    starts.starts.stop(db, run_id, db.get_one(User, project.created_by_user_id))
    return starts.starts.resume(db, run_id).id


def _a_chats(starts: _Starts, db: DbSession, project: Project) -> uuid.UUID:
    _not_pilots(starts.fake)
    starts.fake.put_file(NAMED, f"{CWD}/README.md", b"# Example\n")
    _person_start(starts.container)
    chats = _chats(starts.container, (starts.starts, starts.container.relay_service()))
    ada = db.get_one(User, project.created_by_user_id)
    return chats.first_send(ada, TITLE, NAMED, CWD).session_id


def _in_the_store(starts: _Starts, db: DbSession, project: Project) -> uuid.UUID:
    starts.fake.add_environment(STORE_ENVIRONMENT_ID, status="running")
    for folder in (CWD, f"/work/Projects/{SLUG}"):
        starts.fake.put_file(STORE_ENVIRONMENT_ID, f"{folder}/a.md", b"")
    store = db.get_one(Environment, STORE_ENVIRONMENT_ID)
    return _chat(db, project, store, SessionState.STARTING).id


EVERY_WAY = pytest.mark.parametrize(
    ("write", "env_id"),
    [
        pytest.param(_takes_a_free_one, None, id="takes-a-free-one"),
        pytest.param(_has_one_made, None, id="has-one-made"),
        pytest.param(_placed_by_name, NAMED, id="placed-by-name"),
        pytest.param(_goes_on, NAMED, id="goes-on"),
        pytest.param(_a_chats, NAMED, id="a-chats"),
    ],
)
"""How a start comes to its environment, and the one that it has as it begins."""
