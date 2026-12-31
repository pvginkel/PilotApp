"""An environment's folders, read for the environment picker's folder screen
at a pick of it, whatever its status (F176.6, F176.8, F176.9): KubeCoder's
launch-folder read, each folder made absolute.

KubeCoder answers the folders in its display form, relative to `/work` where
they are under it, and absolute otherwise; `/work/` is put before a relative
one, so that a resume elsewhere finds the same path. The configured folder is
put first where the read leaves it out. The controller answers the read
itself, in every status and with no call to the worker: `404 not-found` for an
environment it does not have.
"""

from app.agents.controller_environments import ControllerEnvironments

WORK = "/work"


class EnvironmentFolders:
    """Reads an environment's folders from the controller."""

    def __init__(self, controller_environments: ControllerEnvironments) -> None:
        self._client = controller_environments

    def read(self, env_id: str) -> list[str]:
        """The folders a session of the environment may launch in, each an
        absolute path, the configured one first where the read leaves it
        out.

        Raises:
            ControllerProblem: `not-found` if the controller has no such
                environment
            ControllerUnreachable: The controller did not answer
            ExternalServiceException: The controller failed otherwise
        """
        read = self._client.list_launch_folders(env_id)
        folders = read.cwds
        if read.configured_cwd not in folders:
            folders = [read.configured_cwd, *folders]
        return [_absolute(folder) for folder in folders]


def _absolute(folder: str) -> str:
    return folder if folder.startswith("/") else f"{WORK}/{folder}"
