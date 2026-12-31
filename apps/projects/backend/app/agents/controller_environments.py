"""Pilot's client of the KubeCoder controller, its half on environments and on the
files in them (design 2 §2, §14), with the reads of sessions that a stop goes by,
and the fleet's `/stream`, an iterator of frames. The half on sessions is not
Agents' (`app/services/controller_sessions.py`)."""

from __future__ import annotations

from typing import Any

import requests

from app.agents.controller_fleet_stream import FleetFrame, fleet_frame
from app.agents.controller_shapes import (
    ControllerEnvironment,
    EnvironmentList,
    EnvironmentWait,
    FileContent,
    FileEntry,
    FileListing,
    ImageDrift,
    LaunchFolders,
    RepositoryList,
    RestartOutcome,
    SessionList,
    SessionView,
    StartOutcome,
    TimerList,
)
from app.core_exceptions import ExternalServiceException
from app.services.controller_problems import ControllerProblem, ControllerProblemType
from app.services.controller_stream import ControllerStream
from app.services.controller_transport import (
    CALL_TIMEOUT_SECONDS,
    CONTENT_SHA256_HEADER,
    LISTING_PAGE_CAP,
    STREAM_READ_TIMEOUT_SECONDS,
    WAIT_HEADER,
    WAIT_MS_CAP,
    ControllerTransport,
    parse_answer,
    path_segment,
)


class ControllerEnvironments:
    """The controller's calls on environments and files, each failing as the
    transport says."""

    def __init__(self, transport: ControllerTransport) -> None:
        self._transport = transport

    def list_environments(self) -> EnvironmentList:
        operation = "list the controller's environments"
        response = self._transport.call(
            "GET", "/environments", operation, expect=(200,)
        )
        return parse_answer(EnvironmentList, response.text, operation)

    def get_environment(
        self,
        env_id: str,
        wait: EnvironmentWait | None = None,
        wait_ms: int = WAIT_MS_CAP,
    ) -> ControllerEnvironment:
        """The environment; with `wait`, once it is there, it reads `error`,
        `stopped` or `deleting`, or `wait_ms` ran out, whichever comes first."""
        operation = f"read environment {env_id}"
        params: dict[str, str | int] = {}
        timeout: float = CALL_TIMEOUT_SECONDS
        if wait is not None:
            params = {"wait": wait, "waitMs": wait_ms}
            timeout += min(wait_ms, WAIT_MS_CAP) / 1000
        response = self._transport.call(
            "GET",
            f"/environments/{path_segment(env_id)}",
            operation,
            expect=(200,),
            params=params,
            timeout=timeout,
        )
        return parse_answer(ControllerEnvironment, response.text, operation)

    def start_environment(self, env_id: str) -> StartOutcome:
        """Start the environment, without `wait`: only then does the status say
        whether this call scheduled the bring-up."""
        operation = f"start environment {env_id}"
        response = self._transport.call(
            "POST",
            f"/environments/{path_segment(env_id)}/start",
            operation,
            expect=(200, 202),
        )
        environment = parse_answer(ControllerEnvironment, response.text, operation)
        return StartOutcome(environment, started=response.status_code == 202)

    def stop_environment(self, env_id: str) -> ControllerEnvironment:
        operation = f"stop environment {env_id}"
        response = self._transport.call(
            "POST",
            f"/environments/{path_segment(env_id)}/stop",
            operation,
            expect=(200, 202),
        )
        return parse_answer(ControllerEnvironment, response.text, operation)

    def kill_environment(self, env_id: str) -> ControllerEnvironment:
        """Stop the environment from any status, its pod deleted at once with
        no grace: a stop's answers and refusals otherwise."""
        operation = f"kill environment {env_id}"
        response = self._transport.call(
            "POST",
            f"/environments/{path_segment(env_id)}/kill",
            operation,
            expect=(200, 202),
        )
        return parse_answer(ControllerEnvironment, response.text, operation)

    def create_environment(
        self, repo: str, name: str | None = None, *, managed: bool = True
    ) -> ControllerEnvironment:
        """Create an environment of `repo`, `owner/Name`, managed by Pilot's
        client, or with `managed` false by none, without `wait`: the answer,
        `provisioning`, carries its env id before its bring-up ends in a
        running pod."""
        operation = f"create an environment of {repo}"
        body: dict[str, Any] = {"repo": repo}
        if managed:
            body["managed"] = True
        if name is not None:
            body["name"] = name
        response = self._transport.call(
            "POST", "/environments", operation, expect=(202,), json_body=body
        )
        return parse_answer(ControllerEnvironment, response.text, operation)

    def reset_environment(self, env_id: str) -> ControllerEnvironment:
        """Reset a stopped environment, without `wait`: its folder cleared and
        its bring-up run again, it answers `starting` and ends in a running
        pod, as a start does."""
        operation = f"reset environment {env_id}"
        response = self._transport.call(
            "POST",
            f"/environments/{path_segment(env_id)}/reset",
            operation,
            expect=(202,),
        )
        return parse_answer(ControllerEnvironment, response.text, operation)

    def restart_environment(
        self, env_id: str, wait: EnvironmentWait, wait_ms: int = WAIT_MS_CAP
    ) -> RestartOutcome:
        """Restart the running environment onto a new pod, its manifest and its
        images read afresh, held until that bring-up is there (`wait`) or
        `wait_ms` ran out. A refusal before the stop leaves it running: `409
        conflict` for one not running, `409 admission-blocked` at the node's
        cap, `422 validation-error` for a manifest that does not compose. One
        after the stop leaves it `error`."""
        operation = f"restart environment {env_id}"
        response = self._transport.call(
            "POST",
            f"/environments/{path_segment(env_id)}/restart",
            operation,
            expect=(202,),
            params={"wait": wait, "waitMs": wait_ms},
            timeout=CALL_TIMEOUT_SECONDS + min(wait_ms, WAIT_MS_CAP) / 1000,
        )
        environment = parse_answer(ControllerEnvironment, response.text, operation)
        return RestartOutcome(environment, _wait_answered(response, operation))

    def schedule_restart(self, env_id: str) -> ControllerEnvironment:
        """`restart_environment`, without `wait`: the answer is the snapshot
        before the bring-up, still `running` while the old pod goes."""
        operation = f"restart environment {env_id}"
        response = self._transport.call(
            "POST",
            f"/environments/{path_segment(env_id)}/restart",
            operation,
            expect=(202,),
        )
        return parse_answer(ControllerEnvironment, response.text, operation)

    def image_drift(self, env_id: str) -> ImageDrift:
        """The environment's pod's images whose tag has moved on since it was
        composed, and those the registry did not answer for. Nothing restarts
        it: the remedy is `restart_environment`."""
        operation = f"read the image drift of environment {env_id}"
        response = self._transport.call(
            "GET",
            f"/environments/{path_segment(env_id)}/image-drift",
            operation,
            expect=(200,),
        )
        return parse_answer(ImageDrift, response.text, operation)

    def timer_run_environments(self) -> frozenset[str]:
        """The environments a timer's run is running on, every project's: the
        `envId` of each run in flight that has picked one."""
        operation = "list the controller's timers"
        response = self._transport.call("GET", "/timers", operation, expect=(200,))
        timers = parse_answer(TimerList, response.text, operation).items
        return frozenset(
            timer.running.env_id
            for timer in timers
            if timer.running is not None and timer.running.env_id is not None
        )

    def recent_repositories(self) -> list[str]:
        """The last repositories an environment was created for, `owner/Name`,
        the latest first: at most ten."""
        operation = "list the controller's recent repositories"
        response = self._transport.call(
            "GET", "/repos/recent", operation, expect=(200,)
        )
        return [
            item.repo
            for item in parse_answer(RepositoryList, response.text, operation).items
        ]

    def search_repositories(self, query: str) -> list[str]:
        """The repositories of the namespaces KubeCoder takes that its fuzzy
        match on the owner and the name finds for `query`, `owner/Name`, the
        best first; none for a blank one. GitHub not answering is the
        controller's `502 github-unreachable`."""
        operation = f"search the repositories for {query!r}"
        response = self._transport.call(
            "GET", "/repos", operation, expect=(200,), params={"q": query}
        )
        return [
            item.repo
            for item in parse_answer(RepositoryList, response.text, operation).items
        ]

    def rename_environment(self, env_id: str, name: str) -> ControllerEnvironment:
        """Set the environment's display name; a blank `name` clears it."""
        operation = f"rename environment {env_id}"
        response = self._transport.call(
            "POST",
            f"/environments/{path_segment(env_id)}/rename",
            operation,
            expect=(200,),
            json_body={"name": name},
        )
        return parse_answer(ControllerEnvironment, response.text, operation)

    def delete_environment(self, env_id: str) -> None:
        """Delete the environment; one already gone, answered `404`, is deleted."""
        try:
            self._transport.call(
                "DELETE",
                f"/environments/{path_segment(env_id)}",
                f"delete environment {env_id}",
                expect=(202,),
            )
        except ControllerProblem as problem:
            if problem.problem_type is not ControllerProblemType.NOT_FOUND:
                raise

    def list_sessions(self, env_id: str) -> list[SessionView]:
        operation = f"list the sessions of environment {env_id}"
        response = self._transport.call(
            "GET",
            f"/environments/{path_segment(env_id)}/sessions",
            operation,
            expect=(200,),
        )
        return parse_answer(SessionList, response.text, operation).sessions

    def list_launch_folders(self, env_id: str) -> LaunchFolders:
        """The folders a session of the environment may launch in, which the
        controller reads itself in every status, with no call to the worker:
        `404 not-found` for an environment it does not have."""
        operation = f"list the launch folders of environment {env_id}"
        response = self._transport.call(
            "GET",
            f"/environments/{path_segment(env_id)}/sessions/cwds",
            operation,
            expect=(200,),
        )
        return parse_answer(LaunchFolders, response.text, operation)

    def read_file(self, env_id: str, path: str) -> FileContent:
        """The file at `path`, an absolute path under the environment's
        `/work`, read off its share: a stopped environment's too."""
        operation = f"read {path} in environment {env_id}"
        response = self._transport.call(
            "GET",
            f"/environments/{path_segment(env_id)}/file",
            operation,
            expect=(200,),
            params={"path": path},
        )
        return FileContent(response.content, _content_sha256(response, operation))

    def write_file(self, env_id: str, path: str, data: bytes) -> str:
        """Overwrite the file at `path` with `data`, or create it and the
        folders it needs, on the environment's share: a stopped environment's
        too. The SHA-256 of what it wrote.

        It sends no `expectedSha256`: a write is a whole overwrite. Its
        `409 conflict` is the controller's own work on the tree — a bring-up
        under way, a delete accepted, the pod changing the path during the
        call — which the controller's contract says to retry once settled.
        """
        operation = f"write {path} in environment {env_id}"
        response = self._transport.call(
            "PUT",
            f"/environments/{path_segment(env_id)}/file",
            operation,
            expect=(204,),
            params={"path": path},
            content=data,
        )
        return _content_sha256(response, operation)

    def delete_file(self, env_id: str, path: str) -> None:
        """Delete the file at `path` on the environment's share: a stopped
        environment's too. Nothing at the path, or no such environment,
        answered `404`, is deleted. Its `409 conflict` is `write_file`'s, the
        controller's own work on the tree, to retry once settled."""
        try:
            self._transport.call(
                "DELETE",
                f"/environments/{path_segment(env_id)}/file",
                f"delete {path} in environment {env_id}",
                expect=(204,),
                params={"path": path},
            )
        except ControllerProblem as problem:
            if problem.problem_type is not ControllerProblemType.NOT_FOUND:
                raise

    def list_folder_files(self, env_id: str, path: str) -> list[str]:
        """Every file under the folder at `path`, its subfolders' included, in
        path order: each `path` joined with the file's path relative to it, so
        a file a link leads to is named through the folder, as the read
        follows it. A link loop under it is the controller's `409 conflict`."""
        files: list[str] = []
        folders = [path]
        while folders:
            folder = folders.pop()
            prefix = folder.rstrip("/")
            for entry in self._list_folder(env_id, folder):
                child = f"{prefix}/{entry.path.rstrip('/').rsplit('/', 1)[-1]}"
                if entry.is_directory:
                    folders.append(f"{child}/")
                else:
                    files.append(child)
        return sorted(files)

    def check_folder(self, env_id: str, path: str) -> None:
        """Whether the folder at `path` is on the environment's share, a
        stopped environment's too: its listing's first entry read. Refused
        `404 not-found` where nothing is at the path, or the environment is
        not there, `409 not-a-directory` where the path is no folder, and
        `403 path-outside-work` for a path off the share."""
        self._transport.call(
            "GET",
            f"/environments/{path_segment(env_id)}/files",
            f"list {path} in environment {env_id}",
            expect=(200,),
            params={"path": path, "offset": 0, "limit": 1},
        )

    def _list_folder(self, env_id: str, path: str) -> list[FileEntry]:
        """Every entry of the folder at `path`, over as many pages as it takes."""
        operation = f"list {path} in environment {env_id}"
        entries: list[FileEntry] = []
        while True:
            response = self._transport.call(
                "GET",
                f"/environments/{path_segment(env_id)}/files",
                operation,
                expect=(200,),
                params={
                    "path": path,
                    "offset": len(entries),
                    "limit": LISTING_PAGE_CAP,
                },
            )
            page = parse_answer(FileListing, response.text, operation)
            entries.extend(page.files)
            if not page.limit_hit:
                return entries

    def open_fleet_stream(self) -> ControllerStream[FleetFrame]:
        """Every environment's `state`, `gone` and `sessions` frames, and the
        `usage` frames, as they come.

        The state channel opens with no snapshot: open the stream first, then
        list the environments, and apply the list before the frames that came
        meanwhile. The usage channel's first frame is the reading at the
        connect. The other channels' frames are not Pilot's and are skipped.
        """
        operation = "read the controller's fleet stream"
        response = self._transport.call(
            "GET",
            "/stream",
            operation,
            expect=(200,),
            timeout=STREAM_READ_TIMEOUT_SECONDS,
            stream=True,
        )
        return ControllerStream(
            response,
            operation,
            lambda event: fleet_frame(event, operation),
            lambda frame: False,
            "the controller ended the stream",
        )


def _content_sha256(response: requests.Response, operation: str) -> str:
    sha256 = response.headers.get(CONTENT_SHA256_HEADER)
    if sha256 is None:
        raise ExternalServiceException(
            operation, f"the answer came without its {CONTENT_SHA256_HEADER}"
        )
    return sha256


def _wait_answered(response: requests.Response, operation: str) -> bool:
    answer = response.headers.get(WAIT_HEADER)
    if answer not in ("answered", "not-answered"):
        raise ExternalServiceException(
            operation,
            f"the answer's {WAIT_HEADER} is {answer!r}, not answered or not-answered",
        )
    return answer == "answered"
