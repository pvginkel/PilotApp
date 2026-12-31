"""The calls that the rest of `app/` makes of Agents' side, and their shapes: all
of it that a module outside may import, and what Agents' client package holds once
Agents is an app of its own."""

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import UTC, datetime

from pilot_platform.events.stream import EventStream
from sqlalchemy.orm import Session, sessionmaker

from app.agents.controller_environments import ControllerEnvironments
from app.agents.controller_shapes import EnvironmentStatus, FileContent
from app.agents.environment_answers import (
    ENVIRONMENT_CHANGED,
    GONE,
    LEAVING,
    EnvironmentAnswer,
    FleetAnswer,
    ToldEnvironment,
)
from app.agents.environment_rows import as_it_is, put, report_first
from app.agents.events import AgentsEventStream

__all__ = [
    "ENVIRONMENT_CHANGED",
    "GONE",
    "LEAVING",
    "Agents",
    "EnvironmentAnswer",
    "EnvironmentStatus",
    "FileContent",
    "FleetAnswer",
    "ToldEnvironment",
]


class Agents:
    """Agents, as the rest of `app/` calls it. It may be called from any thread.

    What KubeCoder refuses reaches the caller as KubeCoder worded it, a
    ControllerProblem where its callers switch on it. A call with no answer at
    all raises ControllerUnreachable, the outage on, whether it is KubeCoder that
    is silent or Agents: a caller takes the two for one silence. It may make any
    call again.

    A call on an environment has a transaction of its own, so it comes before its
    caller's or behind the commit of that. Its answer has the environment as it is
    and the number of the newest event, and a copy that is newer than that number
    keeps what it has.

    A file's path is absolute, under the environment's `/work`. A call on a file
    goes to KubeCoder alone, which reads and writes a stopped environment's files
    too, and touches no table, so it may stand in the caller's transaction.
    """

    def __init__(
        self,
        controller_environments: Callable[[], ControllerEnvironments],
        event_stream: Callable[[], AgentsEventStream],
        session_maker: Callable[[], sessionmaker[Session]],
    ) -> None:
        """
        Args:
            controller_environments: Builds the client of KubeCoder's that is
                Agents', at the call, so that Agents is built without a controller
            event_stream: Gives the stream of its events
            session_maker: Gives what makes the transactions of each call
        """
        self._controller_environments = controller_environments
        self._event_stream = event_stream
        self._session_maker = session_maker

    @property
    def event_stream(self) -> EventStream:
        """Agents' events, for whoever follows them: the stream itself, while Agents
        is a part of this app and has no address of its own."""
        return self._event_stream().stream

    def environment(self, env_id: str) -> EnvironmentAnswer:
        """The environment as it is, asked of KubeCoder where Agents has none of it.
        One that Agents has as gone is asked for too, and KubeCoder's refusal is the
        answer.

        Raises:
            ControllerProblem: `not-found` where KubeCoder has none
        """
        known = self.known_environment(env_id)
        if known is not None and known.environment.state != GONE:
            return known
        report = self._controller_environments().get_environment(env_id)
        with self._transaction() as db:
            report_first(db, report, datetime.now(UTC))
        # Behind the commit, so that the number has the event of a first row.
        answer = self.known_environment(env_id)
        assert answer is not None
        return answer

    def known_environment(self, env_id: str) -> EnvironmentAnswer | None:
        """The environment as Agents has it, KubeCoder not asked; None where Agents
        has none of it."""
        with self._transaction() as db:
            return as_it_is(db, env_id)

    def put_environment(
        self, env_id: str, name: str, *, own_from: str | None = None
    ) -> EnvironmentAnswer:
        """Have an environment that KubeCoder was never asked for, for the testing
        endpoints and the dev seed: as a report of KubeCoder's would leave it, in no
        state. With `own_from`, one of Pilot's own that was created from that repository
        and is exempt from the node's cap, as the store is."""
        with self._transaction() as db:
            exempt = own_from is not None
            put(db, env_id, name, own_from, exempt, datetime.now(UTC))
        answer = self.known_environment(env_id)
        assert answer is not None
        return answer

    @contextmanager
    def _transaction(self) -> Iterator[Session]:
        db = self._session_maker()()
        try:
            yield db
            db.commit()
        finally:
            db.close()

    def read_file(self, env_id: str, path: str) -> FileContent:
        """The file at `path`, whole."""
        return self._controller_environments().read_file(env_id, path)

    def write_file(self, env_id: str, path: str, data: bytes) -> str:
        """The file at `path` overwritten whole with `data`, or made, with the
        folders it needs. The SHA-256 of what was written."""
        return self._controller_environments().write_file(env_id, path, data)

    def delete_file(self, env_id: str, path: str) -> None:
        """The file at `path` deleted; one that is not there, or whose
        environment is not, is deleted already."""
        self._controller_environments().delete_file(env_id, path)

    def list_folder_files(self, env_id: str, path: str) -> list[str]:
        """The path of every file under the folder at `path`, its subfolders'
        too, in path order, each named through the folder."""
        return self._controller_environments().list_folder_files(env_id, path)

    def check_folder(self, env_id: str, path: str) -> None:
        """Returns where a folder is at `path`, and is refused where none is:
        `not-found`, or `not-a-directory` for a file."""
        self._controller_environments().check_folder(env_id, path)
