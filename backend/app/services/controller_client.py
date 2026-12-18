"""Pilot's client of the KubeCoder controller (design 2 §14, D10).

One synchronous client under Pilot's named client credential, making the calls
of design 2 §2. The two streams, a session's response stream on `format=raw`
and the fleet `/stream`, are iterators of frames. The contract is KubeCoder's
`docs/api/controller-api.md` and `docs/api/worker-api.md`.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any
from urllib.parse import quote

import requests

from app.core_exceptions import ExternalServiceException
from app.services.controller_outage import ControllerOutage
from app.services.controller_shapes import (
    _PROBLEM_STATUS,
    ControllerEnvironment,
    ControllerProblem,
    ControllerProblemType,
    ControllerUnreachable,
    EnvironmentList,
    EnvironmentWait,
    FileContent,
    HeadlessCreateRequest,
    ImageDrift,
    LaunchFolders,
    RestartOutcome,
    SessionSnapshot,
    SessionView,
    StartOutcome,
    _ControllerModel,
    _FileEntry,
    _FileListing,
    _parse,
    _reason,
    _RepositoryList,
    _SessionList,
    _SessionLog,
    _TimerList,
)
from app.services.controller_stream import (
    ControllerStream,
    FleetFrame,
    RawFrame,
    ResponseFrame,
    _fleet_frame,
    _response_frame,
)
from app.services.health_service import CheckResult, CheckStatus, HealthService

STREAM_READ_TIMEOUT_SECONDS = 60
"""A stream silent this long has dropped; the controller's keepalive is every 20 s."""

WAIT_MS_CAP = 3_600_000
"""The longest `waitMs` the controller holds a call for; it clamps a longer one."""

FILE_SIZE_CAP = 16 * 1024 * 1024
"""The most bytes a file route reads or writes: `413 file-too-large` past it."""

CONTENT_SHA256_HEADER = "KubeCoder-Content-Sha256"
"""The header a file read or write answers with: the bytes' lowercase hex SHA-256."""

WAIT_HEADER = "KubeCoder-Wait"
"""The header a held call of an op route answers with: `answered` when the
environment it carries satisfies the wait, `not-answered` when the wait ran out
first."""

LISTING_PAGE_CAP = 1000
"""The most entries a page of a folder's listing holds: its `limit`'s bound."""

_CONNECT_TIMEOUT_SECONDS = 10
_CALL_TIMEOUT_SECONDS = 30
_READINESS_TIMEOUT_SECONDS = 2


class _ProblemData(_ControllerModel):
    type: str | None = None
    title: str | None = None
    detail: str | None = None


class ControllerClient:
    """The KubeCoder controller, under Pilot's named client credential.

    A call the controller answers with a problem its callers switch on raises
    ControllerProblem; a call it does not answer raises ControllerUnreachable
    and turns the outage on; any other failure raises ExternalServiceException.
    A stream that drops once its call was answered turns nothing on.
    """

    def __init__(
        self,
        base_url: str,
        token: str,
        health_service: HealthService,
        outage: ControllerOutage,
        ca_file: Path | None = None,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._outage = outage
        self._headers = {"Authorization": f"Bearer {token}"}
        self._verify: str | bool = str(ca_file) if ca_file is not None else True
        # Not critical: Pilot serves its record without the controller.
        health_service.register_check(
            "controller", self.check_readiness, critical=False
        )

    def check_readiness(self) -> CheckResult:
        """Readiness check: the controller answers its own `/readyz`."""
        response = requests.get(
            f"{self._base_url}/readyz",
            timeout=_READINESS_TIMEOUT_SECONDS,
            verify=self._verify,
        )
        if response.status_code != 200:
            return CheckResult(
                CheckStatus.ERROR, f"the controller answered {response.status_code}"
            )
        return CheckResult(CheckStatus.OK)

    def probe(self) -> None:
        """The gate's probe (design 2 §13.4): returns once the controller
        answers its own `/readyz` with `200`."""
        self._call(
            "GET",
            "/readyz",
            "probe the controller",
            expect=(200,),
            timeout=_READINESS_TIMEOUT_SECONDS,
        )

    def list_environments(self) -> EnvironmentList:
        operation = "list the controller's environments"
        response = self._call("GET", "/environments", operation, expect=(200,))
        return _parse(EnvironmentList, response.text, operation)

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
        timeout: float = _CALL_TIMEOUT_SECONDS
        if wait is not None:
            params = {"wait": wait, "waitMs": wait_ms}
            timeout += min(wait_ms, WAIT_MS_CAP) / 1000
        response = self._call(
            "GET",
            f"/environments/{_segment(env_id)}",
            operation,
            expect=(200,),
            params=params,
            timeout=timeout,
        )
        return _parse(ControllerEnvironment, response.text, operation)

    def start_environment(self, env_id: str) -> StartOutcome:
        """Start the environment, without `wait`: only then does the status say
        whether this call scheduled the bring-up."""
        operation = f"start environment {env_id}"
        response = self._call(
            "POST",
            f"/environments/{_segment(env_id)}/start",
            operation,
            expect=(200, 202),
        )
        environment = _parse(ControllerEnvironment, response.text, operation)
        return StartOutcome(environment, started=response.status_code == 202)

    def stop_environment(self, env_id: str) -> ControllerEnvironment:
        operation = f"stop environment {env_id}"
        response = self._call(
            "POST",
            f"/environments/{_segment(env_id)}/stop",
            operation,
            expect=(200, 202),
        )
        return _parse(ControllerEnvironment, response.text, operation)

    def kill_environment(self, env_id: str) -> ControllerEnvironment:
        """Stop the environment from any status, its pod deleted at once with
        no grace: a stop's answers and refusals otherwise."""
        operation = f"kill environment {env_id}"
        response = self._call(
            "POST",
            f"/environments/{_segment(env_id)}/kill",
            operation,
            expect=(200, 202),
        )
        return _parse(ControllerEnvironment, response.text, operation)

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
        response = self._call(
            "POST", "/environments", operation, expect=(202,), json_body=body
        )
        return _parse(ControllerEnvironment, response.text, operation)

    def reset_environment(self, env_id: str) -> ControllerEnvironment:
        """Reset a stopped environment, without `wait`: its folder cleared and
        its bring-up run again, it answers `starting` and ends in a running
        pod, as a start does."""
        operation = f"reset environment {env_id}"
        response = self._call(
            "POST",
            f"/environments/{_segment(env_id)}/reset",
            operation,
            expect=(202,),
        )
        return _parse(ControllerEnvironment, response.text, operation)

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
        response = self._call(
            "POST",
            f"/environments/{_segment(env_id)}/restart",
            operation,
            expect=(202,),
            params={"wait": wait, "waitMs": wait_ms},
            timeout=_CALL_TIMEOUT_SECONDS + min(wait_ms, WAIT_MS_CAP) / 1000,
        )
        environment = _parse(ControllerEnvironment, response.text, operation)
        return RestartOutcome(environment, _wait_answered(response, operation))

    def schedule_restart(self, env_id: str) -> ControllerEnvironment:
        """`restart_environment`, without `wait`: the answer is the snapshot
        before the bring-up, still `running` while the old pod goes."""
        operation = f"restart environment {env_id}"
        response = self._call(
            "POST",
            f"/environments/{_segment(env_id)}/restart",
            operation,
            expect=(202,),
        )
        return _parse(ControllerEnvironment, response.text, operation)

    def image_drift(self, env_id: str) -> ImageDrift:
        """The environment's pod's images whose tag has moved on since it was
        composed, and those the registry did not answer for. Nothing restarts
        it: the remedy is `restart_environment`."""
        operation = f"read the image drift of environment {env_id}"
        response = self._call(
            "GET",
            f"/environments/{_segment(env_id)}/image-drift",
            operation,
            expect=(200,),
        )
        return _parse(ImageDrift, response.text, operation)

    def timer_run_environments(self) -> frozenset[str]:
        """The environments a timer's run is running on, every project's: the
        `envId` of each run in flight that has picked one."""
        operation = "list the controller's timers"
        response = self._call("GET", "/timers", operation, expect=(200,))
        timers = _parse(_TimerList, response.text, operation).items
        return frozenset(
            timer.running.env_id
            for timer in timers
            if timer.running is not None and timer.running.env_id is not None
        )

    def recent_repositories(self) -> list[str]:
        """The last repositories an environment was created for, `owner/Name`,
        the latest first: at most ten."""
        operation = "list the controller's recent repositories"
        response = self._call("GET", "/repos/recent", operation, expect=(200,))
        return [
            item.repo
            for item in _parse(_RepositoryList, response.text, operation).items
        ]

    def search_repositories(self, query: str) -> list[str]:
        """The repositories of the namespaces KubeCoder takes that its fuzzy
        match on the owner and the name finds for `query`, `owner/Name`, the
        best first; none for a blank one. GitHub not answering is the
        controller's `502 github-unreachable`."""
        operation = f"search the repositories for {query!r}"
        response = self._call(
            "GET", "/repos", operation, expect=(200,), params={"q": query}
        )
        return [
            item.repo
            for item in _parse(_RepositoryList, response.text, operation).items
        ]

    def rename_environment(self, env_id: str, name: str) -> ControllerEnvironment:
        """Set the environment's display name; a blank `name` clears it."""
        operation = f"rename environment {env_id}"
        response = self._call(
            "POST",
            f"/environments/{_segment(env_id)}/rename",
            operation,
            expect=(200,),
            json_body={"name": name},
        )
        return _parse(ControllerEnvironment, response.text, operation)

    def delete_environment(self, env_id: str) -> None:
        """Delete the environment; one already gone, answered `404`, is deleted."""
        try:
            self._call(
                "DELETE",
                f"/environments/{_segment(env_id)}",
                f"delete environment {env_id}",
                expect=(202,),
            )
        except ControllerProblem as problem:
            if problem.problem_type is not ControllerProblemType.NOT_FOUND:
                raise

    def create_headless_session(
        self, env_id: str, request: HeadlessCreateRequest
    ) -> SessionSnapshot:
        operation = f"create a headless session in environment {env_id}"
        response = self._call(
            "POST",
            f"/environments/{_segment(env_id)}/sessions/headless",
            operation,
            expect=(200,),
            json_body=request.model_dump(by_alias=True, exclude_none=True),
        )
        return _parse(SessionSnapshot, response.text, operation)

    def send_message(self, env_id: str, name: str, message: str) -> None:
        """Send a turn: on return, the session is `busy` with it."""
        self._call(
            "POST",
            f"{_headless(env_id, name)}/messages",
            f"send a turn to session {name} in environment {env_id}",
            expect=(202,),
            json_body={"message": message},
        )

    def interrupt(self, env_id: str, name: str) -> None:
        self._call(
            "POST",
            f"{_headless(env_id, name)}/interrupt",
            f"interrupt session {name} in environment {env_id}",
            expect=(204,),
        )

    def end_session(self, env_id: str, name: str) -> None:
        """End the session, deleting its files; ending one already gone is a no-op."""
        self._call(
            "DELETE",
            _session(env_id, name),
            f"end session {name} in environment {env_id}",
            expect=(204,),
        )

    def get_session(self, env_id: str, name: str) -> SessionSnapshot:
        operation = f"read session {name} in environment {env_id}"
        response = self._call("GET", _session(env_id, name), operation, expect=(200,))
        return _parse(SessionSnapshot, response.text, operation)

    def get_session_holding(
        self, env_id: str, name: str, conversation_id: str | None
    ) -> SessionSnapshot:
        """The headless session `name` while it holds the conversation
        `conversation_id`; any headless one for None, a Session whose first
        turn has named none yet.

        KubeCoder gives a name an end or a restart freed to the next create,
        and a send names no conversation, so a name holding another
        conversation, or an interactive session, is the controller session
        gone, as a `404` is.

        Raises:
            ControllerProblem: `not-found` for a session gone, or one holding
                another conversation or none
        """
        snapshot = self.get_session(env_id, name)
        if snapshot.mode == "headless" and (
            conversation_id is None or snapshot.session_id == conversation_id
        ):
            return snapshot
        if snapshot.mode != "headless":
            cause = f"session {name} is an interactive session"
        else:
            held = snapshot.session_id or None
            cause = (
                f"session {name} holds conversation {held or 'none'}, "
                f"not {conversation_id}"
            )
        raise ControllerProblem(
            f"read session {name} in environment {env_id}",
            ControllerProblemType.NOT_FOUND,
            f"session {name} holds another conversation",
            cause=cause,
        )

    def list_sessions(self, env_id: str) -> list[SessionView]:
        operation = f"list the sessions of environment {env_id}"
        response = self._call(
            "GET",
            f"/environments/{_segment(env_id)}/sessions",
            operation,
            expect=(200,),
        )
        return _parse(_SessionList, response.text, operation).sessions

    def list_launch_folders(self, env_id: str) -> LaunchFolders:
        """The folders a session of the environment may launch in, read off its
        worker, which answers only while the environment runs: `409 conflict`
        otherwise, `502 worker-unreachable` where the worker does not answer."""
        operation = f"list the launch folders of environment {env_id}"
        response = self._call(
            "GET",
            f"/environments/{_segment(env_id)}/sessions/cwds",
            operation,
            expect=(200,),
        )
        return _parse(LaunchFolders, response.text, operation)

    def read_log(
        self, env_id: str, name: str, head: int | None = None, tail: int | None = None
    ) -> list[str]:
        """The session's condensed log lines: the first `head`, the last `tail`."""
        operation = f"read the log of session {name} in environment {env_id}"
        params: dict[str, str | int] = {
            key: value
            for key, value in (("head", head), ("tail", tail))
            if value is not None
        }
        response = self._call(
            "GET",
            f"{_headless(env_id, name)}/log",
            operation,
            expect=(200,),
            params=params,
        )
        return _parse(_SessionLog, response.text, operation).lines

    def read_file(self, env_id: str, path: str) -> FileContent:
        """The file at `path`, an absolute path under the environment's
        `/work`, read off its share: a stopped environment's too."""
        operation = f"read {path} in environment {env_id}"
        response = self._call(
            "GET",
            f"/environments/{_segment(env_id)}/file",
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
        response = self._call(
            "PUT",
            f"/environments/{_segment(env_id)}/file",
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
            self._call(
                "DELETE",
                f"/environments/{_segment(env_id)}/file",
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
        self._call(
            "GET",
            f"/environments/{_segment(env_id)}/files",
            f"list {path} in environment {env_id}",
            expect=(200,),
            params={"path": path, "offset": 0, "limit": 1},
        )

    def _list_folder(self, env_id: str, path: str) -> list[_FileEntry]:
        """Every entry of the folder at `path`, over as many pages as it takes."""
        operation = f"list {path} in environment {env_id}"
        entries: list[_FileEntry] = []
        while True:
            response = self._call(
                "GET",
                f"/environments/{_segment(env_id)}/files",
                operation,
                expect=(200,),
                params={
                    "path": path,
                    "offset": len(entries),
                    "limit": LISTING_PAGE_CAP,
                },
            )
            page = _parse(_FileListing, response.text, operation)
            entries.extend(page.files)
            if not page.limit_hit:
                return entries

    def open_response_stream(
        self, env_id: str, name: str, offset: int, wait_ms: int | None = None
    ) -> ControllerStream[ResponseFrame]:
        """The turn's raw lines from `offset` on, then its result: open it after
        the send's `202`, or it delivers the previous turn's buffered result.
        With `wait_ms` it ends at that bound with an `incomplete` frame."""
        operation = (
            f"read the response stream of session {name} in environment {env_id}"
        )
        params: dict[str, str | int] = {"format": "raw", "offset": offset}
        if wait_ms is not None:
            params["waitMs"] = wait_ms
        response = self._call(
            "GET",
            f"{_headless(env_id, name)}/response",
            operation,
            expect=(200,),
            params=params,
            timeout=STREAM_READ_TIMEOUT_SECONDS,
            stream=True,
        )
        return ControllerStream(
            response,
            operation,
            lambda event: _response_frame(event, operation),
            lambda frame: not isinstance(frame, RawFrame),
            "the stream ended before the turn's result",
        )

    def open_fleet_stream(self) -> ControllerStream[FleetFrame]:
        """Every environment's `state`, `gone` and `sessions` frames, and the
        `usage` frames, as they come.

        The state channel opens with no snapshot: open the stream first, then
        list the environments, and apply the list before the frames that came
        meanwhile. The usage channel's first frame is the reading at the
        connect. The other channels' frames are not Pilot's and are skipped.
        """
        operation = "read the controller's fleet stream"
        response = self._call(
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
            lambda event: _fleet_frame(event, operation),
            lambda frame: False,
            "the controller ended the stream",
        )

    def _call(
        self,
        method: str,
        path: str,
        operation: str,
        *,
        expect: tuple[int, ...],
        params: dict[str, str | int] | None = None,
        json_body: dict[str, Any] | None = None,
        content: bytes | None = None,
        timeout: float = _CALL_TIMEOUT_SECONDS,
        stream: bool = False,
    ) -> requests.Response:
        headers = self._headers
        if content is not None:
            headers = {**headers, "Content-Type": "application/octet-stream"}
        try:
            response = requests.request(
                method,
                f"{self._base_url}{path}",
                params=params,
                json=json_body,
                data=content,
                headers=headers,
                timeout=(_CONNECT_TIMEOUT_SECONDS, timeout),
                stream=stream,
                verify=self._verify,
            )
        except requests.RequestException as error:
            self._outage.call_unanswered()
            raise ControllerUnreachable(
                operation, f"the controller did not answer: {error}"
            ) from error
        if response.status_code in expect:
            return response
        failure = _failure(operation, response)
        response.close()
        if isinstance(failure, ControllerUnreachable):
            self._outage.call_unanswered()
        raise failure


def _failure(operation: str, response: requests.Response) -> ExternalServiceException:
    """What a status the call did not expect means: a 5xx without the
    controller's own problem+json is not the controller's answer."""
    problem = _ProblemData()
    if response.headers.get("Content-Type", "").startswith("application/problem+json"):
        problem = _parse(_ProblemData, response.text, operation)
    elif response.status_code >= 500:
        return ControllerUnreachable(
            operation,
            f"the controller did not answer: {response.status_code} "
            f"{response.reason}, not the controller's own",
        )
    title = problem.title or response.reason
    for known, status in _PROBLEM_STATUS.items():
        if problem.type == known and response.status_code == status:
            return ControllerProblem(operation, known, title, problem.detail)
    answer = " ".join(
        str(part) for part in (response.status_code, problem.type) if part
    )
    return ExternalServiceException(
        operation,
        f"the controller answered {answer}: {_reason(title, problem.detail)}",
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


def _segment(value: str) -> str:
    return quote(value, safe="")


def _session(env_id: str, name: str) -> str:
    return f"/environments/{_segment(env_id)}/sessions/{_segment(name)}"


def _headless(env_id: str, name: str) -> str:
    return f"/environments/{_segment(env_id)}/sessions/headless/{_segment(name)}"
