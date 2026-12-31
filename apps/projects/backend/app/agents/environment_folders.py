"""An environment's folders, read for the environment picker's folder screen
at a pick of it, whatever its status (F176.6, F176.8, F176.9): KubeCoder's
launch-folder read, each folder made absolute, or the read's failure in the
controller's words.

KubeCoder answers the folders in its display form, relative to `/work` where
they are under it, and absolute otherwise; `/work/` is put before a relative
one, so that a resume elsewhere finds the same path. The configured folder is
put first where the read leaves it out. The controller answers the read
itself, in every status and with no call to the worker: `404 not-found` for an
environment it does not have.
"""

from app.agents.controller_environments import ControllerEnvironments
from app.agents.environment_acts import failure_words
from app.core_exceptions import ExternalServiceException
from app.schemas.environments import LaunchFoldersSchema

WORK = "/work"


class EnvironmentFolders:
    """Reads an environment's folders from the controller."""

    def __init__(self, controller_environments: ControllerEnvironments) -> None:
        self._client = controller_environments

    def read(self, env_id: str) -> LaunchFoldersSchema:
        """The folders a session of the environment may launch in, each an
        absolute path, the configured one first where the read leaves it
        out; or the read's failure: the title and the detail of the
        controller's answer, "the controller does not answer", or no reason
        where the controller gives none."""
        try:
            read = self._client.list_launch_folders(env_id)
        except ExternalServiceException as error:
            reason, detail = failure_words(error)
            return LaunchFoldersSchema(folders=None, reason=reason, detail=detail)
        folders = read.cwds
        if read.configured_cwd not in folders:
            folders = [read.configured_cwd, *folders]
        return LaunchFoldersSchema(
            folders=[_absolute(folder) for folder in folders],
            reason=None,
            detail=None,
        )


def _absolute(folder: str) -> str:
    return folder if folder.startswith("/") else f"{WORK}/{folder}"
