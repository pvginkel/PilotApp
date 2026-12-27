"""The fake controller's routes on environments: their list, their create, read
and ops, their image drift, their editor's token and their files, the timers
and the repositories (`FakeController`)."""

from __future__ import annotations

import hashlib
import secrets
from typing import Any, get_args

from werkzeug.wrappers import Request, Response

from app.services.controller_client import (
    CONTENT_SHA256_HEADER,
    FILE_SIZE_CAP,
    LISTING_PAGE_CAP,
    WAIT_HEADER,
    WAIT_MS_CAP,
)
from app.services.controller_shapes import EnvironmentStatus
from app.services.fake_controller_records import (
    _WORK,
    CLIENT_NAME,
    FakeControllerProblem,
    FakeEnvironment,
    _compact,
)
from app.services.fake_controller_verbs import (
    _RECENT_CAP,
    VerbsLayer,
    _no_such_path,
    _not_a_file,
    _pod_path,
    _store,
)

_ENVIRONMENT_FIELDS = {"repo", "managed", "name"}

_NAME_MAX = 64

_AT_REST: tuple[EnvironmentStatus, ...] = ("running", "error", "stopped", "deleting")
"""The statuses that end a wait: there, or none coming without a new op."""

_HOLD_SECONDS = 30
"""How long a held search or folder read waits for its release before it
answers anyway: the controller client's call timeout, past which no caller
hears it."""


class EnvironmentRoutesLayer(VerbsLayer):
    """Answers the controller's routes on environments, the timers and the
    repositories."""

    def _list_environments(self, request: Request) -> Response:
        """The filters combine; `unprojectable` ignores them."""
        status = request.args.get("status")
        if status is not None and status not in get_args(EnvironmentStatus):
            raise FakeControllerProblem(422, "validation-error", f"status={status}")
        repo = request.args.get("repo")
        manager = request.args.get("managedBy")
        if manager is not None:
            manager = manager.strip().lower()
        with self._changed:
            environments = self._environments.values()
            items = [
                e.to_json()
                for e in environments
                if not e.unprojectable
                and status in (None, e.status)
                and repo in (None, e.repo)
                and manager in (None, e.managed_by)
            ]
            unprojectable = [e.env_id for e in environments if e.unprojectable]
        return _json({"items": items, "unprojectable": unprojectable})

    def _create_environment(self, request: Request) -> Response:
        """The controller's synchronous checks, in its order, each refusing
        with no environment created."""
        body = request.get_json(silent=True)
        if not isinstance(body, dict):
            raise FakeControllerProblem(
                422, "validation-error", "the body is an object"
            )
        unknown = set(body) - _ENVIRONMENT_FIELDS
        if unknown:
            raise FakeControllerProblem(
                422, "validation-error", f"unknown fields {sorted(unknown)}"
            )
        repo = body.get("repo")
        managed = body.get("managed", False)
        name = body.get("name")
        if (
            not isinstance(repo, str)
            or not isinstance(managed, bool)
            or not isinstance(name, str | None)
        ):
            raise FakeControllerProblem(
                422,
                "validation-error",
                "repo is a string, managed a boolean, name a string or null",
            )
        owner, _, project = repo.partition("/")
        if not owner or not project or "/" in project:
            raise FakeControllerProblem(
                422, "validation-error", f"repo {repo!r} is not owner/Name"
            )
        label = None if name is None else _display_name(name)
        with self._changed:
            if owner.casefold() in self._unlisted_owners:
                raise FakeControllerProblem(
                    403,
                    "namespace-not-whitelisted",
                    f"namespace {owner!r} is not whitelisted",
                )
            env_id = self._new_env_id(repo)
            if label is not None:
                self._require_unique_label(env_id, label)
            if self._no_limit or self._at_cap(None):
                raise self._admission_blocked()
            environment = FakeEnvironment(
                env_id,
                label,
                repo,
                "provisioning",
                exempt=False,
                settles_to=self._creates_settle_to,
                managed_by=CLIENT_NAME if managed else None,
            )
            self._environments[env_id] = environment
            self._publish(self._state_frame(environment))
            self._recent = [repo, *(r for r in self._recent if r != repo)][:_RECENT_CAP]
            created = environment.to_json()
            environment.exempt = repo.casefold() in self._exempt_repositories
            if environment.settles_to is not None:
                self._set_status(environment, environment.settles_to)
        response = _json(created, 202)
        response.headers["Location"] = f"/environments/{env_id}"
        return response

    def _delete_environment(self, request: Request, env_id: str) -> Response:
        with self._changed:
            environment = self._environment(env_id)
            self._set_status(environment, "deleting")
            body = environment.to_json()
            self._remove(environment)
        return _json(body, 202)

    def _reset_environment(self, request: Request, env_id: str) -> Response:
        """A stopped environment's folder cleared, its editor's token with it,
        and its bring-up run again, ending in a running pod as a start does."""
        with self._changed:
            environment = self._environment(env_id)
            if environment.status != "stopped":
                raise FakeControllerProblem(
                    409,
                    "conflict",
                    f"{env_id} is {environment.status}: it must be stopped to reset",
                )
            if self._blocked(environment):
                raise self._admission_blocked()
            environment.resets += 1
            environment.files.clear()
            environment.editor_token = secrets.token_hex(32)
            body = self._bring_up(environment)
        return _json(body, 202)

    def _rename(self, request: Request, env_id: str) -> Response:
        body = request.get_json(silent=True)
        if (
            not isinstance(body, dict)
            or set(body) != {"name"}
            or not isinstance(body["name"], str)
        ):
            raise FakeControllerProblem(
                422, "validation-error", "the body is {name: string}"
            )
        label = _display_name(body["name"])
        with self._changed:
            environment = self._environment(env_id)
            if environment.status == "deleting":
                raise FakeControllerProblem(409, "conflict", f"{env_id} is deleting")
            if label is not None:
                self._require_unique_label(env_id, label)
            environment.name = label
            self._publish(self._state_frame(environment))
            renamed = environment.to_json()
        return _json(renamed)

    def _get_environment(self, request: Request, env_id: str) -> Response:
        wait = request.args.get("wait", "none")
        if wait not in ("none", "ready", "settled"):
            raise FakeControllerProblem(422, "validation-error", f"wait={wait}")
        with self._changed:
            environment = self._readable(env_id)
            if wait != "none":
                wait_ms = min(
                    request.args.get("waitMs", 900_000, type=int), WAIT_MS_CAP
                )
                self._changed.wait_for(
                    lambda: self._closed or environment.status in _AT_REST,
                    timeout=wait_ms / 1000,
                )
            body = environment.to_json()
        return _json(body)

    def _start(self, request: Request, env_id: str) -> Response:
        with self._changed:
            environment = self._environment(env_id)
            if environment.status == "deleting":
                raise FakeControllerProblem(409, "conflict", f"{env_id} is deleting")
            if environment.status == "running":
                return _json(environment.to_json())
            if self._blocked(environment):
                raise self._admission_blocked()
            body = self._bring_up(environment)
        return _json(body, 202)

    def _stop(self, request: Request, env_id: str) -> Response:
        return self._halt(env_id)

    def _kill(self, request: Request, env_id: str) -> Response:
        """A stop whose pod goes at once: the fake's stop takes no time either."""
        return self._halt(env_id)

    def _halt(self, env_id: str) -> Response:
        """A stop or a kill: from any status but `deleting`, the error issues
        dropped and the warnings kept."""
        with self._changed:
            environment = self._environment(env_id)
            if environment.status == "deleting":
                raise FakeControllerProblem(409, "conflict", f"{env_id} is deleting")
            if environment.status == "stopped":
                return _json(environment.to_json())
            environment.issues = [
                issue for issue in environment.issues if issue["severity"] != "error"
            ]
            self._set_status(environment, "stopping")
            body = environment.to_json()
            self._set_status(environment, "stopped")
        return _json(body, 202)

    def _restart_environment(self, request: Request, env_id: str) -> Response:
        """A running environment onto a new pod, refused before its stop; held
        with `wait` until that pod's bring-up is there or comes to rest."""
        wait = request.args.get("wait", "none")
        if wait not in ("none", "ready", "settled"):
            raise FakeControllerProblem(422, "validation-error", f"wait={wait}")
        with self._changed:
            environment = self._environment(env_id)
            if environment.status != "running":
                raise FakeControllerProblem(
                    409, "conflict", f"{env_id} is {environment.status}, not running"
                )
            if self._blocked(environment):
                raise self._admission_blocked()
            # KubeCoder answers its start's snapshot: the issues cleared, still
            # `running` while the old pod goes.
            environment.issues = []
            snapshot = environment.to_json()
            self._new_pod(environment)
            self._bring_up(environment)
            if wait == "none":
                return _json(snapshot, 202)
            wait_ms = min(request.args.get("waitMs", 900_000, type=int), WAIT_MS_CAP)
            self._changed.wait_for(
                lambda: self._closed or environment.status in _AT_REST,
                timeout=wait_ms / 1000,
            )
            answered = environment.status in _AT_REST
            body = environment.to_json()
        response = _json(body, 202)
        response.headers[WAIT_HEADER] = "answered" if answered else "not-answered"
        return response

    def _image_drift(self, request: Request, env_id: str) -> Response:
        with self._changed:
            environment = self._readable(env_id)
            pod = environment.pod_started_at is not None
            drift = {
                "stale": list(environment.stale) if pod else [],
                "unchecked": list(environment.unchecked) if pod else [],
            }
        return _json(drift)

    def _editor_token(self, request: Request, env_id: str) -> Response:
        """The token the editor's gate checks, behind the worker's gate."""
        with self._changed:
            token = self._gate(env_id).editor_token
        if token is None:
            raise FakeControllerProblem(
                409,
                "capability-unavailable",
                "the environment's editor holds no token yet",
            )
        return _json({"token": token})

    def _list_timers(self, request: Request) -> Response:
        with self._changed:
            items = [timer.to_json() for timer in self._timers.values()]
        return _json({"items": items})

    def _search_repositories(self, request: Request) -> Response:
        """A repository matches where each word of the query begins its owner
        or its name, casefolded, at a distance of 0; a search held answers
        once it is released."""
        query = request.args.get("q")
        if query is None:
            raise FakeControllerProblem(
                422, "validation-error", "the fake serves the search alone"
            )
        words = query.casefold().split()
        with self._changed:
            self._changed.wait_for(
                lambda: self._closed or query not in self._held_searches,
                timeout=_HOLD_SECONDS,
            )
        if not words:
            return _json({"items": []})
        with self._changed:
            if self._github_unreachable:
                raise FakeControllerProblem(
                    502,
                    "github-unreachable",
                    "GitHub could not be reached",
                    "no whitelisted namespace could be enumerated",
                )
            repos = [
                repo
                for repo in self._repositories
                if repo.partition("/")[0].casefold() not in self._unlisted_owners
            ]
        items = [
            {**_repository(repo), "distance": 0}
            for repo in repos
            if all(
                any(part.casefold().startswith(word) for part in repo.split("/", 1))
                for word in words
            )
        ]
        return _json({"items": items})

    def _recent_repositories(self, request: Request) -> Response:
        with self._changed:
            items = [_repository(repo) for repo in self._recent]
        return _json({"items": items})

    def _read_file(self, request: Request, env_id: str) -> Response:
        raw = _path_argument(request)
        with self._changed:
            environment = self._readable(env_id)
            path = _pod_path(raw)
            data = environment.files.get(path)
            if data is None and environment.holds_folder(path):
                raise _not_a_file(raw)
        if data is None:
            raise _no_such_path(raw)
        if len(data) > FILE_SIZE_CAP:
            raise _too_large(raw)
        return _file_answer(data, data)

    def _write_file(self, request: Request, env_id: str) -> Response:
        raw = _path_argument(request)
        if "expectedSha256" in request.args:
            raise FakeControllerProblem(
                422, "validation-error", "the fake takes no expectedSha256"
            )
        data = request.get_data()
        if len(data) > FILE_SIZE_CAP:
            raise _too_large(raw)
        with self._changed:
            _store(self._settled(env_id), raw, data)
        return _file_answer(b"", data, 204)

    def _delete_file(self, request: Request, env_id: str) -> Response:
        raw = _path_argument(request)
        with self._changed:
            environment = self._settled(env_id)
            path = _pod_path(raw)
            if environment.holds_folder(path):
                raise _not_a_file(raw)
            if environment.files.pop(path, None) is None:
                raise _no_such_path(raw)
        return Response(status=204)

    def _list_files(self, request: Request, env_id: str) -> Response:
        raw = request.args.get("path", _WORK)
        offset = request.args.get("offset", 0, type=int)
        limit = request.args.get("limit", 100, type=int)
        if offset < 0 or not 1 <= limit <= LISTING_PAGE_CAP:
            raise FakeControllerProblem(
                422,
                "validation-error",
                f"offset is at least 0 and limit 1 to {LISTING_PAGE_CAP}",
            )
        with self._changed:
            environment = self._readable(env_id)
            path = _pod_path(raw)
            if path in environment.files:
                raise FakeControllerProblem(
                    409, "not-a-directory", f"{raw!r} is not a directory"
                )
            if not environment.holds_folder(path):
                raise _no_such_path(raw)
            prefix = f"{path}/"
            folders: set[str] = set()
            files: set[str] = set()
            for key in environment.files:
                if key.startswith(prefix):
                    name, _, rest = key.removeprefix(prefix).partition("/")
                    (folders if rest else files).add(name)
        entries = [
            {"path": f"{prefix}{name}/", "isDirectory": True}
            for name in sorted(folders, key=_name_order)
        ] + [
            {"path": f"{prefix}{name}", "isDirectory": False}
            for name in sorted(files, key=_name_order)
        ]
        return _json(
            {
                "files": entries[offset : offset + limit],
                "totalCount": len(entries),
                "limitHit": offset + limit < len(entries),
            }
        )


def _repository(repo: str) -> dict[str, Any]:
    namespace, _, name = repo.partition("/")
    return {
        "repo": repo,
        "namespace": namespace,
        "name": name,
        "description": None,
        "lastActivityAt": None,
    }


def _path_argument(request: Request) -> str:
    raw = request.args.get("path")
    if raw is None:
        raise FakeControllerProblem(422, "validation-error", "path is required")
    return raw


def _too_large(raw: str) -> FakeControllerProblem:
    return FakeControllerProblem(
        413,
        "file-too-large",
        f"{raw!r} is too large",
        f"the file surface reads and writes files of at most {FILE_SIZE_CAP} bytes",
    )


def _file_answer(body: bytes, data: bytes, status: int = 200) -> Response:
    """`body`, with the SHA-256 of `data` as the controller's header."""
    return Response(
        body,
        status=status,
        content_type="application/octet-stream",
        headers={CONTENT_SHA256_HEADER: hashlib.sha256(data).hexdigest()},
    )


def _name_order(name: str) -> tuple[str, str]:
    """A listing's order within its folders and within its files: case-insensitive."""
    return name.casefold(), name


def _display_name(raw: str) -> str | None:
    """A display name as the controller stores it: trimmed, None when blank;
    `422` past 64 characters or with a control character."""
    name = raw.strip()
    if not name:
        return None
    if len(name) > _NAME_MAX or not name.isprintable():
        raise FakeControllerProblem(
            422,
            "validation-error",
            f"a display name is at most {_NAME_MAX} printable characters",
        )
    return name


def _json(body: Any, status: int = 200) -> Response:
    return Response(_compact(body), status=status, content_type="application/json")
