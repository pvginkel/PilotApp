"""The tiny app's page server, as `python -m tests.support.tiny_site`: the browser suite runs one
beside each Core and its shell.

One page serves for every app of the suite's list, at `/ui/<app>/`, so that there is more than
one, and each can go wrong by itself. `PUT /testing/<app>` says how an app answers from there
on:

- `well`, as each does until a test says something else.
- `not`: its page server has only an error to show, as nginx has while an app is away.
- `late`: whoever asks waits until a test says something else, which is the answer then."""

import argparse
import threading
from collections import defaultdict
from pathlib import Path
from typing import Literal, get_args

from flask import Flask, Response, request, send_from_directory
from werkzeug.serving import run_simple

type Answers = Literal["well", "not", "late"]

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

    def answers(self, app: str) -> bool:
        """Whether it does, once that is no longer late."""
        with self._changed:
            self._changed.wait_for(lambda: self._now[app] != "late")
            return self._now[app] == "well"


def tiny_site(page: Path) -> Flask:
    """`page` is the folder with the page as it was built: `page.js` and `page.css`."""
    site = Flask(__name__)
    manners = Manners()

    @site.get("/ui/<app>/", defaults={"path": ""})
    @site.get("/ui/<app>/<path:path>")
    def its_page(app: str, path: str) -> Response:
        if not manners.answers(app):
            return Response(_AWAY, status=502)
        if path.startswith("assets/"):
            return send_from_directory(page.resolve(), path.removeprefix("assets/"))
        return Response(_PAGE.format(app=app))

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
    args = parser.parse_args()
    run_simple("127.0.0.1", args.port, tiny_site(args.page), threaded=True)
