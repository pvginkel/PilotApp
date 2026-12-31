"""The calls that the rest of `app/` makes of Agents' side, and their shapes: all
of it that a module outside may import, and what Agents' client package holds once
Agents is an app of its own."""

from collections.abc import Callable

from app.agents.controller_environments import ControllerEnvironments
from app.agents.controller_shapes import EnvironmentStatus, FileContent

__all__ = ["Agents", "EnvironmentStatus", "FileContent"]


class Agents:
    """Agents, as the rest of `app/` calls it. It may be called from any thread.

    What KubeCoder refuses reaches the caller as KubeCoder worded it, a
    ControllerProblem where its callers switch on it. A call with no answer at
    all raises ControllerUnreachable, the outage on, whether it is KubeCoder that
    is silent or Agents: a caller takes the two for one silence. It may make any
    call again.

    A file's path is absolute, under the environment's `/work`. A call on a file
    goes to KubeCoder alone, which reads and writes a stopped environment's files
    too, and touches no table, so it may stand in the caller's transaction.
    """

    def __init__(
        self, controller_environments: Callable[[], ControllerEnvironments]
    ) -> None:
        """
        Args:
            controller_environments: Builds the client of KubeCoder's that is
                Agents', at the call, so that Agents is built without a controller
        """
        self._controller_environments = controller_environments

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
