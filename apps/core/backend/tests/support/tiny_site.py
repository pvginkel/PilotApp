"""The tiny app's servers, as `python -m tests.support.tiny_site`: the browser suite runs them
beside each Core and its shell.

One page serves for every app of the suite's list, at `/ui/<app>/`, so that there is more than
one, and each can go wrong by itself. The harbour alone has a backend (`tiny_app.py`), which
keeps logs, each with a channel of its own, `harbour/<name>/log`. Its page reads them at
`/api/harbour/ui/logs/<name>`. And it has a book that only somebody who is signed in can
sign, at `/api/harbour/ui/book`, by the check that every app makes of a sign-in.

`PUT /testing/<app>` says how an app answers from there on:

- `well`, as each does until a test says something else.
- `not`: its page server has only an error to show, as nginx has while an app is away.
- `late`: whoever asks waits until a test says something else, which is the answer then.
- `unchecked`: its backend can't check a sign-in yet, as before its first word from Core.
- `refusing`: its backend takes nobody's sign-in, however new it is.

What a test has the harbour's backend do is under `/testing/harbour/`: a line written in a log,
and its end and a new start, as in a roll."""

import argparse
import threading
import time
from collections import Counter, defaultdict
from pathlib import Path
from typing import Literal, get_args

import httpx
from flask import Flask, Response, request, send_from_directory
from pilot_core_client.core import Core
from pilot_core_client.kept import KeptCheck
from pilot_core_client.tokens import (
    CannotCheckYetError,
    TokenExpiredError,
    TokenInvalidError,
)
from werkzeug.serving import run_simple

from tests.support.tiny_app import CLIENT, HARBOUR, TinyApp

type Answers = Literal["well", "not", "late", "unchecked", "refusing"]

_PAGE = """<!doctype html>
<html lang="en" data-theme="light">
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


class Manners:
    """How each app answers now."""

    def __init__(self) -> None:
        self._now: dict[str, Answers] = defaultdict(lambda: "well")
        self._changed = threading.Condition()

    def set(self, app: str, answers: Answers) -> None:
        with self._changed:
            self._now[app] = answers
            self._changed.notify_all()

    def of(self, app: str) -> Answers:
        """How it does, once that is no longer late."""
        with self._changed:
            self._changed.wait_for(lambda: self._now[app] != "late")
            return self._now[app]


class Harbour:
    """Its backend, for as long as the process is there."""

    def __init__(self, core: str) -> None:
        self._core = core
        self._app: TinyApp | None = None
        self._sign_ins = KeptCheck(Core(core).sign_in_check, retry=0.2)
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

    def signs_in(self, manner: Answers) -> tuple[dict[str, str], int] | None:
        """What it refuses the request that it is answering with, and none for one of
        somebody who is signed in."""
        try:
            if manner == "unchecked":
                raise CannotCheckYetError
            if manner == "refusing":
                raise TokenInvalidError
            self._sign_ins.check(request.cookies.get("access_token", ""))
        except CannotCheckYetError:
            return {"error": "Cannot check yet", "code": "SIGN_IN_UNAVAILABLE"}, 503
        except (TokenExpiredError, TokenInvalidError):
            return {"error": "Nobody is signed in"}, 401
        return None


def tiny_site(page: Path, harbour: Harbour) -> Flask:
    """`page` is the folder with the page as it was built: `page.js` and `page.css`."""
    site = Flask(__name__)
    manners = Manners()

    @site.get("/ui/<app>/", defaults={"path": ""})
    @site.get("/ui/<app>/<path:path>")
    def its_page(app: str, path: str) -> Response:
        if manners.of(app) == "not":
            return Response(_AWAY, status=502)
        if path.startswith("assets/"):
            return send_from_directory(page.resolve(), path.removeprefix("assets/"))
        return Response(_PAGE.format(app=app))

    @site.get("/api/harbour/ui/logs/<name>")
    def its_log(name: str) -> tuple[dict[str, int], int]:
        if manners.of(HARBOUR) == "not":
            return {}, 502
        return {"lines": harbour.lines(name)}, 200

    @site.post("/api/harbour/ui/book")
    def its_book() -> tuple[dict[str, str], int]:
        refusal = harbour.signs_in(manners.of(HARBOUR))
        return refusal or ({"signed": request.get_json()["words"]}, 200)

    @site.post("/testing/harbour/logs/<name>")
    def its_new_line(name: str) -> dict[str, int]:
        return {"lines": harbour.write(name)}

    @site.post("/testing/harbour/roll")
    def its_roll() -> tuple[str, int]:
        harbour.roll()
        return "", 204

    @site.get("/testing/harbour/connected")
    def its_web_socket() -> tuple[str, int]:
        return "", 204 if harbour.is_connected() else 503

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
