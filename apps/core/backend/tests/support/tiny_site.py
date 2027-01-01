"""The tiny app's servers, as `python -m tests.support.tiny_site`: the browser suite runs them
beside each Core and its shell.

One page serves for every app of the suite's list, at `/ui/<app>/`, so that there is more than
one, and each can go wrong by itself. The harbour alone has a backend (`tiny_app.py`), which
keeps logs, each with a channel of its own, `harbour/<name>/log`. Its page reads them at
`/api/harbour/ui/logs/<name>`. To somebody who is signed in, by the check that every app makes
of that, it answers four calls more:

- `GET /api/harbour/ui/chart` is a picture, one pixel wide.
- `POST /api/harbour/ui/book` signs its book.
- `POST /api/harbour/ui/messages/read` takes away the dot of whoever has a message there.
- `POST /api/harbour/ui/pilots/<ships>` is what the button of a condition can call, and is
  refused where there is no ship.

`PUT /testing/<app>` says how an app answers from there on:

- `well`, as each does until a test says something else.
- `not`: its page server has only an error to show, as nginx has while an app is away.
- `late`: whoever asks waits until a test says something else, which is the answer then.
- `halfway`: its page comes at once, and what that page loads is as `late`.
- `unchecked`: its backend can't check a sign-in yet, as before its first word from Core.
- `refusing`: its backend takes nobody's sign-in, however new it is.
- `strangely`: its page says things of another version than the shell takes.

The harbour's radar, `/radar/`, is a page of its own and no part of the shell, as the list says.

Nothing of today's app runs here, for which the shell has a few things of its own. So whoever calls
`/api/projects/` finds nothing there, and can be made to find it away by `PUT /testing/projects`,
`not` or `late`.

Each app's page has a version, which its page server names at `/ui/<app>/version.json` too.
`POST /testing/<app>/release` is the next one of it, as after a build of the app alone.

What a test has the harbour's backend do is under `/testing/harbour/`: a line written in a log,
a message left for somebody by their handle or taken back, the weather, which is a list of
conditions, and its end and a new start, as in a roll, by which it has no message and no weather
any more."""

import argparse
import threading
import time
from base64 import b64decode
from collections import Counter, defaultdict
from collections.abc import Callable
from pathlib import Path
from typing import Literal, get_args
from uuid import UUID

import httpx
from flask import Flask, Response, abort, jsonify, request, send_from_directory
from pilot_core_client.core import Core
from pilot_core_client.kept import KeptCheck, KeptToken
from pilot_core_client.people import UserSchema
from pilot_core_client.tokens import (
    Caller,
    CannotCheckYetError,
    TokenExpiredError,
    TokenInvalidError,
)
from werkzeug.serving import run_simple

from tests.support.channels import Json
from tests.support.tiny_app import CLIENT, HARBOUR, TinyApp

type Answers = Literal[
    "well", "not", "late", "halfway", "unchecked", "refusing", "strangely"
]

_PAGE = """<!doctype html>
<html lang="en" data-theme="light" data-version="{version}" data-answers="{answers}">
  <head>
    <meta charset="UTF-8" />
    <title>{app}</title>
    <link rel="stylesheet" href="/ui/{app}/assets/page.css" />
  </head>
  <body>
    <div id="root"></div>
    <script type="module" src="/ui/{app}/assets/page.js"></script>
  </body>
</html>
"""

_AWAY = """<html>
<head><title>502 Bad Gateway</title></head>
<body>
<center><h1>502 Bad Gateway</h1></center>
<hr><center>nginx</center>
</body>
</html>
"""

_RADAR = """<!doctype html>
<html lang="en">
  <head>
    <meta charset="UTF-8" />
    <title>Radar</title>
  </head>
  <body>Nothing in sight</body>
</html>
"""

_CHART = b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5E"
    "rkJggg=="
)


class Manners:
    """How each app answers now."""

    def __init__(self) -> None:
        self._now: dict[str, Answers] = defaultdict(lambda: "well")
        self._changed = threading.Condition()

    def set(self, app: str, answers: Answers) -> None:
        with self._changed:
            self._now[app] = answers
            self._changed.notify_all()

    def of(self, app: str, late: tuple[Answers, ...] = ("late",)) -> Answers:
        """How it does, once that is none of those that are `late` for what is asked."""
        with self._changed:
            self._changed.wait_for(lambda: self._now[app] not in late)
            return self._now[app]


class Harbour:
    """Its backend, for as long as the process is there."""

    def __init__(self, core: str) -> None:
        self._core = core
        self._app: TinyApp | None = None
        self._calls = Core(core)
        self._token = KeptToken(lambda: self._calls.app_token(*CLIENT)).token
        self._sign_ins = KeptCheck(self._calls.sign_in_check, retry=0.2)
        self._lines: Counter[str] = Counter()
        # Of the two above, and so that the pages hear of the lines in their order.
        self._one_at_a_time = threading.Lock()

    def begin(self) -> None:
        """Start it, once Core is there and its Keycloak knows it. The browser suite starts
        its Core behind this."""
        service = dict(zip(("client_id", "client_secret"), CLIENT, strict=True))
        address = f"{self._core}/api/core/testing/keycloak/services"
        while True:
            try:
                httpx.post(address, json={**service, "roles": ["editor"]})
                break
            except httpx.TransportError:
                time.sleep(0.2)
        self._sign_ins.start()
        self.roll()

    def roll(self) -> None:
        with self._one_at_a_time:
            if self._app is not None:
                self._app.stop()
            self._app = TinyApp(self._core)
            self._app.start()

    def is_connected(self) -> bool:
        """Whether its web socket to Core is open."""
        return self._app is not None and self._app.channels.is_open

    def write(self, name: str) -> int:
        """Write a line in a log, and tell the pages. Gives how many it has now."""
        with self._one_at_a_time:
            self._lines[name] += 1
            lines = self._lines[name]
            assert self._app is not None
            self._app.channels.send(
                f"{HARBOUR}/{name}/log", "log_grew", {"up_to": lines}
            )
            return lines

    def lines(self, name: str) -> int:
        return self._lines[name]

    def leave_a_message(self, handle: str) -> None:
        user_id = self._user(lambda user: user.handle == handle)
        with self._one_at_a_time:
            assert self._app is not None
            self._app.leave_a_message(user_id)

    def take_a_message(self, handle: str) -> None:
        self._take_a_message_of(self._user(lambda user: user.handle == handle))

    def read_messages(self, caller: Caller) -> None:
        self._take_a_message_of(self._user(lambda user: user.subject == caller.subject))

    def have_weather(self, weather: list[Json]) -> None:
        with self._one_at_a_time:
            assert self._app is not None
            self._app.have_weather(*weather)

    def caller(self, manner: Answers) -> Caller:
        """Whoever sends the request that it is answering, by the check of their sign-in.

        Raises:
            CannotCheckYetError, TokenExpiredError, TokenInvalidError: as the check does, or
                as a test says.
        """
        if manner == "unchecked":
            raise CannotCheckYetError
        if manner == "refusing":
            raise TokenInvalidError
        return self._sign_ins.check(request.cookies.get("access_token", ""))

    def _user(self, is_them: Callable[[UserSchema], bool]) -> UUID:
        return next(
            user.id for user in self._calls.users(self._token()).users if is_them(user)
        )

    def _take_a_message_of(self, user_id: UUID) -> None:
        with self._one_at_a_time:
            assert self._app is not None
            if user_id in self._app.messages:
                self._app.take_a_message(user_id)


def tiny_site(page: Path, harbour: Harbour) -> Flask:
    """`page` is the folder with the page as it was built: `page.js` and `page.css`."""
    site = Flask(__name__)
    manners = Manners()
    versions: Counter[str] = Counter()

    @site.get("/ui/<app>/", defaults={"path": ""})
    @site.get("/ui/<app>/<path:path>")
    def its_page(app: str, path: str) -> Response:
        is_asset = path.startswith("assets/")
        answers = manners.of(app, ("late", "halfway") if is_asset else ("late",))
        if answers == "not":
            return Response(_AWAY, status=502)
        if is_asset:
            return send_from_directory(page.resolve(), path.removeprefix("assets/"))
        if path == "version.json":
            return jsonify(version=versions[app])
        return Response(_PAGE.format(app=app, version=versions[app], answers=answers))

    @site.route("/api/projects/<path:_>", methods=["GET", "POST", "PUT", "DELETE"])
    def todays_app(_: str) -> Response:
        if manners.of("projects") == "not":
            return Response(_AWAY, status=502)
        abort(404)

    @site.get("/radar/")
    def its_radar() -> str:
        return _RADAR

    @site.get("/api/harbour/ui/chart")
    def its_chart() -> Response:
        harbour.caller(manners.of(HARBOUR))
        return Response(_CHART, mimetype="image/png")

    @site.get("/api/harbour/ui/logs/<name>")
    def its_log(name: str) -> tuple[dict[str, int], int]:
        if manners.of(HARBOUR) == "not":
            return {}, 502
        return {"lines": harbour.lines(name)}, 200

    @site.errorhandler(CannotCheckYetError)
    def cannot_check_yet(_: CannotCheckYetError) -> tuple[dict[str, str], int]:
        return {"error": "Cannot check yet", "code": "SIGN_IN_UNAVAILABLE"}, 503

    @site.errorhandler(TokenExpiredError)
    @site.errorhandler(TokenInvalidError)
    def nobody_is_signed_in(_: Exception) -> tuple[dict[str, str], int]:
        return {"error": "Nobody is signed in"}, 401

    @site.post("/api/harbour/ui/book")
    def its_book() -> dict[str, str]:
        harbour.caller(manners.of(HARBOUR))
        return {"signed": request.get_json()["words"]}

    @site.post("/api/harbour/ui/messages/read")
    def its_messages() -> tuple[str, int]:
        harbour.read_messages(harbour.caller(manners.of(HARBOUR)))
        return "", 204

    @site.post("/api/harbour/ui/pilots/<int:ships>")
    def its_pilots(ships: int) -> Response | tuple[dict[str, str], int]:
        manner = manners.of(HARBOUR)
        if manner == "not":
            return Response(_AWAY, status=502)
        caller = harbour.caller(manner)
        if ships == 0:
            return {"error": "Cannot send the pilots out because no ship waits"}, 409
        return {"done": f"{caller.name} sent the pilots out to {ships} ships."}, 201

    @site.post("/testing/harbour/logs/<name>")
    def its_new_line(name: str) -> dict[str, int]:
        return {"lines": harbour.write(name)}

    @site.put("/testing/harbour/messages/<handle>")
    def its_new_message(handle: str) -> tuple[str, int]:
        harbour.leave_a_message(handle)
        return "", 204

    @site.delete("/testing/harbour/messages/<handle>")
    def its_message_taken_back(handle: str) -> tuple[str, int]:
        harbour.take_a_message(handle)
        return "", 204

    @site.put("/testing/harbour/weather")
    def its_weather() -> tuple[str, int]:
        harbour.have_weather(request.get_json())
        return "", 204

    @site.post("/testing/harbour/roll")
    def its_roll() -> tuple[str, int]:
        harbour.roll()
        return "", 204

    @site.get("/testing/harbour/connected")
    def its_web_socket() -> tuple[str, int]:
        return "", 204 if harbour.is_connected() else 503

    @site.post("/testing/<app>/release")
    def its_next_version(app: str) -> dict[str, int]:
        versions[app] += 1
        return {"version": versions[app]}

    @site.put("/testing/<app>")
    def its_manners(app: str) -> tuple[str, int]:
        answers = request.get_json()["answers"]
        assert answers in get_args(Answers.__value__), answers
        manners.set(app, answers)
        return "", 204

    @site.get("/ready")
    def ready() -> str:
        return "ready"

    return site


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, required=True)
    parser.add_argument("--page", type=Path, required=True)
    parser.add_argument("--core", required=True, help="Where its Core is, or will be")
    args = parser.parse_args()
    harbour = Harbour(args.core)
    threading.Thread(target=harbour.begin, daemon=True).start()
    run_simple("127.0.0.1", args.port, tiny_site(args.page, harbour), threaded=True)
