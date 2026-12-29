"""A fake of the KubeCoder controller, for the suites (design 2 §12, Q6).

A WSGI application the real ControllerClient reaches by URL: served on a thread
under pytest (`tests/support/fake_controller.py`), and mounted for Playwright
under `/api/projects/testing/controller` (`app/api/testing_controller.py`). It holds
environments and headless sessions with the controller's state machines,
answers with the controller's status codes and problem+json, and serves the
response stream and the fleet stream in the controller's SSE framing, and
reads, writes, deletes and lists the files of an environment's `/work`,
whatever its status, as the controller does off its share. A boxed headless
session keeps the worker's rules: its create refused for a folder not on that
tree or a pod without the sandbox profile, and a turn failing at its spawn
once a folder of its box is gone. It lists each environment's declared repositories, its
primary first and then the extras a test gives it. It serves the subscription's usage reading as a
test sets it, the usage endpoint's answer with it, on its route and as the fleet stream's `usage`
frame, one at each poll a test has it make. Its node's cap is a count of the
environments holding a slot, which a stop frees and a create takes before any exemption is
read; a node with no limit configured refuses every bring-up, an exempt one's too. It
restarts an environment onto a new pod, and serves its image drift, its last use
and the timers' runs as a test sets them. It serves an environment's reason, its issues, its
setup's steps and its ports as a test sets them, each bring-up clearing its issues as it begins
and a stop or a kill its errors; it kills an environment from any status; it answers the
folders a session may launch in, which the controller reads itself in every status, and the
repositories, the recent ones and those a search matches, a create putting its own first among
the recent ones, and holds a search's answer or a folder read's while a test holds it. It
serves an environment's editor as a test sets it, on every read of the environment, and the
editor's token on its own route, which a stop keeps and a reset replaces.

A test drives it through its verbs, `VerbsLayer`'s public methods: in process under
pytest, and over HTTP as `POST /fake/<verb>`, the verb's name hyphenated and its
keyword arguments the JSON body.

A headless session takes the lowest free name, as KubeCoder's do, a name freed
when its session ends or its environment restarts or loses its pod, so that a
name may come back holding another conversation; the fake numbers its names
from `claude-1`, where KubeCoder's first is `claude`. A session's conversation
is the one its create resumed, else the first its lines name. Its title is the
worker's, in Claude Code's order: one a test sets, standing for a title set or
generated, then the last prompt it was sent as Claude Code records it, then its
name. Claude Code records a prompt whole, and one that opens with a slash
command as the command, a space and the rest, its lines joined and cut at 200
UTF-16 units with "…".

Simplifications of the real controller: a session keeps the first conversation
it is bound to, where the worker takes the last id a turn's stream reports, so
no suite meets a conversation bound anew; a title reads the prompts the session
itself was sent, never its conversation's before a resume, and no summary or first
prompt; an environment that is not `running` holds no headless session;
`wait=settled` is `wait=ready`, since no setup runs here; the
create and the reset answer at once, taking no `wait`; a restart goes from
`running` to `starting`, with no `stopped` between, and validates no manifest; a
stop's and a delete's teardown end as they are answered, the pod gone with them;
the node's cap is set as the slots held at a test's word, and one environment's
bring-up may be refused whatever the count; a timer is a run a test names, with
no schedule; an environment's editor is `none` until a test sets it, and again
once the environment leaves `running`, and a reset's new token is there as the
reset is answered. An environment's `/work` holds files alone, with no link, shared
repo or mode, a folder there while a file is under it, and its path is
normalised before it is checked; a write takes no `expectedSha256`, and a
write or a delete is refused while the environment reads `provisioning` or
`starting`, a bring-up under way, or `deleting`; a reset clears the tree, and a bring-up clones nothing
into it. A primary's URL is on the fake's own clone host, `CLONE_HOST`, and an
extra's `ref` is null. A box's roots on that tree are its cwd and its writable folders:
`$HOME` and `/tmp`, writable roots of every box, are off it, so a read-only cwd
meets no writable root but a listed folder. The usage reading is the one a
verb last set, with no poll behind it. A kill is the fake's stop, which takes no
time either. The reason is the newest error's detail, else the phrase a test
gives while the environment comes up. The profile is `default`, every service
`ready` with no termination, and every port given a URL an `http` one, `tcp`
without. The search matches where each word of the query begins the owner or
the name, with no typo allowed, every match at a distance of 0; the fake serves
the search alone, never the namespaces' whole list.
"""

from __future__ import annotations

import json
import socket
import threading
from collections.abc import Callable, Iterable
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

from pydantic import ValidationError
from werkzeug.exceptions import HTTPException
from werkzeug.routing import Map, Rule
from werkzeug.wrappers import Request, Response

from app.services.controller_shapes import EnvironmentStatus
from app.services.fake_controller_environment_routes import _json
from app.services.fake_controller_records import (
    FakeControllerProblem,
    FakeEnvironment,
    FakeSession,
    FakeTimer,
    _Subscriber,
)
from app.services.fake_controller_session_routes import SessionRoutesLayer
from app.services.fake_controller_state import Unanswered
from app.services.fake_controller_verbs import _NO_READING_YET

if TYPE_CHECKING:
    from _typeshed.wsgi import StartResponse, WSGIEnvironment

_INGRESS_PAGE = (
    "<html><head><title>502 Bad Gateway</title></head>"
    "<body><center><h1>502 Bad Gateway</h1></center></body></html>"
)


_ROUTES = Map(
    [
        Rule("/readyz", endpoint="readyz", methods=["GET"]),
        Rule("/stream", endpoint="fleet_stream", methods=["GET"]),
        Rule("/usage", endpoint="usage", methods=["GET"]),
        Rule("/timers", endpoint="list_timers", methods=["GET"]),
        Rule("/repos", endpoint="search_repositories", methods=["GET"]),
        Rule("/repos/recent", endpoint="recent_repositories", methods=["GET"]),
        Rule("/environments", endpoint="list_environments", methods=["GET"]),
        Rule("/environments", endpoint="create_environment", methods=["POST"]),
        Rule("/environments/<env_id>", endpoint="get_environment", methods=["GET"]),
        Rule(
            "/environments/<env_id>", endpoint="delete_environment", methods=["DELETE"]
        ),
        Rule("/environments/<env_id>/start", endpoint="start", methods=["POST"]),
        Rule("/environments/<env_id>/stop", endpoint="stop", methods=["POST"]),
        Rule("/environments/<env_id>/kill", endpoint="kill", methods=["POST"]),
        Rule(
            "/environments/<env_id>/restart",
            endpoint="restart_environment",
            methods=["POST"],
        ),
        Rule(
            "/environments/<env_id>/image-drift",
            endpoint="image_drift",
            methods=["GET"],
        ),
        Rule(
            "/environments/<env_id>/editor/token",
            endpoint="editor_token",
            methods=["GET"],
        ),
        Rule(
            "/environments/<env_id>/reset",
            endpoint="reset_environment",
            methods=["POST"],
        ),
        Rule("/environments/<env_id>/rename", endpoint="rename", methods=["POST"]),
        Rule("/environments/<env_id>/file", endpoint="read_file", methods=["GET"]),
        Rule("/environments/<env_id>/file", endpoint="write_file", methods=["PUT"]),
        Rule("/environments/<env_id>/file", endpoint="delete_file", methods=["DELETE"]),
        Rule("/environments/<env_id>/files", endpoint="list_files", methods=["GET"]),
        Rule(
            "/environments/<env_id>/sessions",
            endpoint="list_sessions",
            methods=["GET"],
        ),
        Rule(
            "/environments/<env_id>/sessions/cwds",
            endpoint="launch_folders",
            methods=["GET"],
        ),
        Rule(
            "/environments/<env_id>/sessions/headless",
            endpoint="create_session",
            methods=["POST"],
        ),
        Rule(
            "/environments/<env_id>/sessions/<name>",
            endpoint="get_session",
            methods=["GET"],
        ),
        Rule(
            "/environments/<env_id>/sessions/<name>",
            endpoint="end_session",
            methods=["DELETE"],
        ),
        Rule(
            "/environments/<env_id>/sessions/headless/<name>/messages",
            endpoint="send",
            methods=["POST"],
        ),
        Rule(
            "/environments/<env_id>/sessions/headless/<name>/interrupt",
            endpoint="interrupt",
            methods=["POST"],
        ),
        Rule(
            "/environments/<env_id>/sessions/headless/<name>/response",
            endpoint="response",
            methods=["GET"],
        ),
        Rule(
            "/environments/<env_id>/sessions/headless/<name>/log",
            endpoint="log",
            methods=["GET"],
        ),
        Rule("/fake/<verb>", endpoint="verb", methods=["POST"]),
    ]
)


class FakeController(SessionRoutesLayer):
    """The controller, with the environments and sessions a test gives it.

    `calls` is every controller call it answered, `METHOD /path?query`, in order.
    """

    def __init__(self, token: str, keepalive_seconds: float = 20.0) -> None:
        self._token = token
        self._keepalive = keepalive_seconds
        self._changed = threading.Condition()
        self._environments: dict[str, FakeEnvironment] = {}
        self._sessions: dict[tuple[str, str], FakeSession] = {}
        self._subscribers: list[_Subscriber] = []
        self._drops = 0
        self._closed = False
        self._unanswered: Unanswered | None = None
        self._max_environments: int | None = None
        self._no_limit = False
        self._unlisted_owners: set[str] = set()
        self._exempt_repositories: set[str] = set()
        self._timers: dict[str, FakeTimer] = {}
        self._repositories: list[str] = []
        self._recent: list[str] = []
        self._github_unreachable = False
        self._held_searches: set[str] = set()
        self._held_folders: set[str] = set()
        self._creates_settle_to: EnvironmentStatus | None = "running"
        self._last_pod_started_at = datetime.min.replace(tzinfo=UTC)
        self._usage = dict(_NO_READING_YET)
        self._last_answered_at = datetime.min.replace(tzinfo=UTC)
        # The endpoint's, which a restart of the controller leaves as they are.
        self._window_resets: dict[str, str] = {}
        self.calls: list[str] = []
        self._endpoints: dict[str, Callable[..., Response]] = {
            "readyz": self._readyz,
            "fleet_stream": self._fleet_stream,
            "usage": self._usage_reading,
            "list_timers": self._list_timers,
            "search_repositories": self._search_repositories,
            "recent_repositories": self._recent_repositories,
            "list_environments": self._list_environments,
            "create_environment": self._create_environment,
            "get_environment": self._get_environment,
            "delete_environment": self._delete_environment,
            "start": self._start,
            "stop": self._stop,
            "kill": self._kill,
            "restart_environment": self._restart_environment,
            "image_drift": self._image_drift,
            "editor_token": self._editor_token,
            "reset_environment": self._reset_environment,
            "rename": self._rename,
            "read_file": self._read_file,
            "write_file": self._write_file,
            "delete_file": self._delete_file,
            "list_files": self._list_files,
            "list_sessions": self._list_sessions,
            "launch_folders": self._launch_folders,
            "create_session": self._create_session,
            "get_session": self._get_session,
            "end_session": self._end_session,
            "send": self._send,
            "interrupt": self._interrupt,
            "response": self._response,
            "log": self._log,
            "verb": self._verb,
        }
        self._verbs: dict[str, Callable[..., Any]] = {
            "add-environment": self.add_environment,
            "set-extras": self.set_extras,
            "remove-environment": self.remove_environment,
            "set-status": self.set_status,
            "set-exempt": self.set_exempt,
            "set-mode": self.set_mode,
            "setup-running": self.setup_running,
            "setup-steps": self.setup_steps,
            "set-reason": self.set_reason,
            "add-issue": self.add_issue,
            "set-ports": self.set_ports,
            "set-editor": self.set_editor,
            "set-folders": self.set_folders,
            "repositories": self.repositories,
            "recent-repositories": self.recent_repositories,
            "github-unreachable": self.github_unreachable,
            "hold-search": self.hold_search,
            "hold-folders": self.hold_folders,
            "last-use": self.last_use,
            "image-drift": self.image_drift,
            "exempt-repository": self.exempt_repository,
            "timer-run": self.timer_run,
            "settle-starts": self.settle_starts,
            "settle-creates": self.settle_creates,
            "restart": self.restart,
            "recreate-pod": self.recreate_pod,
            "unreachable": self.unreachable,
            "outage": self.outage,
            "capped": self.capped,
            "no-limit": self.no_limit,
            "not-whitelisted": self.not_whitelisted,
            "unprojectable": self.unprojectable,
            "unreadable": self.unreadable,
            "serve-status": self.serve_status,
            "serve-session": self.serve_session,
            "no-sandbox-profile": self.no_sandbox_profile,
            "put-file": self.put_file,
            "file-text": self.file_text,
            "remove-file": self.remove_file,
            "session-env": self.session_env,
            "session-prompts": self.session_prompts,
            "busy": self.busy,
            "title-session": self.title_session,
            "play": self.play,
            "finish": self.finish,
            "write-log": self.write_log,
            "publish-state": self.publish_state,
            "publish-sessions": self.publish_sessions,
            "drop-streams": self.drop_streams,
            "usage": self.usage,
            "usage-stale": self.usage_stale,
            "usage-unreadable": self.usage_unreadable,
            "controller-restarted": self.controller_restarted,
            "reset": self.reset,
        }

    def __call__(
        self, environ: WSGIEnvironment, start_response: StartResponse
    ) -> Iterable[bytes]:
        response = self._respond(Request(environ))
        return response(environ, start_response)

    # -- HTTP -----------------------------------------------------------------

    def _respond(self, request: Request) -> Response:
        adapter = _ROUTES.bind_to_environ(request.environ)
        try:
            endpoint, arguments = adapter.match()
        except HTTPException as error:
            # The controller's router answers a path or method it has no route
            # for itself, with no problem type.
            return Response(
                json.dumps({"detail": error.name}),
                status=error.code,
                content_type="application/json",
            )
        if endpoint != "verb":
            with self._changed:
                unanswered = self._unanswered
            if unanswered is not None:
                return _unanswered(request, unanswered)
        try:
            if endpoint not in ("readyz", "verb"):
                with self._changed:
                    path = request.full_path.removesuffix("?")
                    self.calls.append(f"{request.method} {path}")
                if request.headers.get("Authorization") != f"Bearer {self._token}":
                    raise FakeControllerProblem(
                        401,
                        "unauthenticated",
                        "the bearer is not a client's credential",
                    )
            return self._endpoints[endpoint](request, **arguments)
        except FakeControllerProblem as problem:
            return problem.response()

    def _readyz(self, request: Request) -> Response:
        return _json({"status": "ok", "checks": {}})

    def _verb(self, request: Request, verb: str) -> Response:
        method = self._verbs.get(verb)
        if method is None:
            raise FakeControllerProblem(
                404, "not-found", f"the fake has no verb {verb}"
            )
        arguments = request.get_json(silent=True) or {}
        if not isinstance(arguments, dict):
            raise FakeControllerProblem(
                422, "validation-error", "a verb's body is its keyword arguments"
            )
        try:
            answer = method(**arguments)
        except ValidationError as error:
            raise FakeControllerProblem(422, "validation-error", str(error)) from error
        if answer is None:
            return Response(status=204)
        return _json(answer)


def _unanswered(request: Request, answer: Unanswered) -> Response:
    if answer == "ingress":
        return Response(_INGRESS_PAGE, status=502, content_type="text/html")
    # The connection shut, the server's write of this answer fails, and it
    # drops the connection with nothing sent.
    request.environ["werkzeug.socket"].shutdown(socket.SHUT_RDWR)
    return Response(status=204)
