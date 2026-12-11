"""An environment's folders, read for the environment picker's folder screen
once a pick of it runs (F176.6, F176.8, F176.9): KubeCoder's launch-folder
read, each folder made absolute, or the read's failure in the controller's
words.

KubeCoder answers the folders in its display form, relative to `/work` where
they are under it, and absolute otherwise; `/work/` is put before a relative
one, so that a resume elsewhere finds the same path. The configured folder is
put first where the read leaves it out. The read answers only while the
environment runs: `409 conflict` otherwise.
"""

from app.core_exceptions import ExternalServiceException
from app.schemas.environments import LaunchFoldersSchema
from app.services.controller_client import (
    ControllerClient,
    ControllerProblem,
    ControllerUnreachable,
)
from app.services.environment_person_start import UNANSWERED

WORK = "/work"


class EnvironmentFolders:
    """Reads an environment's folders from the controller."""

    def __init__(self, controller_client: ControllerClient) -> None:
        self._client = controller_client

    def read(self, env_id: str) -> LaunchFoldersSchema:
        """The folders a session of the environment may launch in, each an
        absolute path, the configured one first where the read leaves it
        out; or the read's failure: the title and the detail of the
        controller's answer, "the controller does not answer", or no reason
        where the controller gives none."""
        try:
            read = self._client.list_launch_folders(env_id)
        except ControllerProblem as problem:
            return _failed(problem.title, problem.detail)
        except ControllerUnreachable:
            return _failed(UNANSWERED)
        except ExternalServiceException:
            return _failed(None)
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


def _failed(reason: str | None, detail: str | None = None) -> LaunchFoldersSchema:
    return LaunchFoldersSchema(folders=None, reason=reason, detail=detail)
