"""What the tests of `scripts/roll-check.py` watch a push on: the dev stage, a server
of the test's own that goes through the steps it is given, each with the listing of its
pods and its site's answers, until the check has taken them in; Jenkins, on the same
server; and the checkout the push is made from, with its origin beside it."""

import base64
import json
import sys
import threading
from collections import Counter
from collections.abc import Callable, Generator, Iterable
from contextlib import contextmanager
from http import HTTPStatus
from pathlib import Path
from types import ModuleType
from typing import Any, NamedTuple

import pytest

from scripts.tests.serving import Serving
from scripts.tests.support import git

NEVER = 30
"""Seconds the check may watch where the test expects it to end by itself, and
that a command takes which hangs."""

SERVING = (
    "pilot-old   pilot   Running   true,true,true   True   <none>   <none>   5d8f\n"
)
LEAVES = ("<none>   <none>", "2026-12-23T11:51:19Z   70")
LEAVING = SERVING.replace(*LEAVES)
STARTING = "pilot-new   pilot   Pending   <none>   <none>   <none>   <none>   77c9\n"
READY = SERVING.replace("pilot-old", "pilot-new").replace("5d8f", "77c9")
NEWER = SERVING.replace("pilot-old", "pilot-newer").replace("5d8f", "b6a4")
EVICTED = "pilot-evicted   pilot   Failed   <none>   False   <none>   <none>   5d8f\n"
COMPLETED = EVICTED.replace("evicted", "completed").replace("Failed", "Succeeded")
CRASHING = SERVING.replace("true,true,true   True", "false,true,true   False")
STUCK = LEAVING.replace("pilot-old", "pilot-stuck")
AGAIN = SERVING.replace("pilot-old", "pilot-again")
AGAIN_STARTING = STARTING.replace("pilot-new", "pilot-again").replace("77c9", "5d8f")
SECOND_ROLL = [READY.replace(*LEAVES), "", NEWER]
"""The pods as `kubectl` lists them for the check: name, Deployment, phase, its
containers' readiness, its own, its deletion's time and grace, and its template's
hash."""


def core(pods: str) -> str:
    """The same pods as Core's Deployment has them."""
    return pods.replace("pilot-", "pilot-core-").replace(" pilot ", " pilot-core ")


PAGE = "/ui/projects/"
"""Today's page, which Core's page server passes on. `/` is the shell, its own."""

NO_ROUTE = "/api/projects/no-such-address"
BACKENDS = "404 Resource not found"
CORES = "404 No app has this address"
"""What the backend says of an address that no route has, and Core's page server of
one that it passes on to no app."""

UP = {"/": "200", PAGE: "200", NO_ROUTE: BACKENDS}
SHELL_ALONE = {"/": "200", PAGE: "502", NO_ROUTE: "502"}
UI_ALONE = UP | {NO_ROUTE: "502"}
API_ALONE = UP | {PAGE: "502"}
NOT_PASSED_ON = UP | {NO_ROUTE: CORES}
SWAPPED = UP | {"/": BACKENDS, NO_ROUTE: "200"}
DOWN = dict.fromkeys(UP, "502")
"""What the site answers, as the check has it: a status, and behind it the error that
a JSON answer names."""


class Step(NamedTuple):
    """One moment of the stage: the listing of today's app's pods, None for one that
    fails, its site's answers, and Core's pods in that listing."""

    pods: str | None
    site: dict[str, str] = UP
    core: str = core(SERVING)

    @property
    def swapped(self) -> "Step":
        """The same moment with the pods of the one Deployment as the other's."""
        return Step(SERVING, self.site, core(self.pods or ""))


GAP = [
    Step(SERVING),
    Step(LEAVING),
    Step(LEAVING, DOWN),
    Step("", DOWN),
    Step(STARTING, DOWN),
]
"""A roll until its new pod is ready."""

ROLL = [*GAP, Step(READY, DOWN), Step(READY, UI_ALONE), Step(READY)]
"""A good one: the site comes back a moment after the new pod is ready, the UI
before the API."""

PIN_LINE = (
    f"[2026-12-22T19:55:14.021Z] pvginkel/PilotDeploy {'9ab8d400' * 5} pins"
    " config/dev/values.yaml, config/prd/values.yaml.\n"
)
"""As `cicd.writeVersionPins` prints it, behind the console's own time."""

SUMMARY = """\
=== Build tracking summary ===
PilotApp/Build-Main  #326  {result}    1m12s  https://jenkins.invalid/326/
                           ↳ queued ?  started ?  ended ?

Result: the tracker's own words.
"""


class Stage:
    """The dev stage, its pods and Jenkins, as the check reads them, and the
    checkout it pushes from."""

    def __init__(self, folder: Path) -> None:
        self.out = folder / "roll"
        self.pods = folder / "pods"
        self.listings = folder / "listings"
        """A byte for each listing that ended."""
        self.listings.touch()
        self.lock = threading.Lock()
        self.over: Callable[[], None] = lambda: None
        """Called once the check has taken in the last step."""
        self.play(Step(SERVING))
        self.console: str | None = None
        """The text of build #326's console, or None for one Jenkins does not
        give."""
        self.held = False
        """Whether the first step lasts until the console was asked for."""
        self.tracked = folder / "tracked"
        """The tracker's arguments, once it ran."""
        self.origin = folder / "origin"
        self.origin.mkdir()
        git(self.origin, "init", "--quiet", "--bare", "-b", "main")
        self.checkout = folder / "checkout"
        self.checkout.mkdir()
        git(self.checkout, "init", "--quiet", "-b", "main")
        git(self.checkout, "remote", "add", "origin", str(self.origin))
        self._commit()
        git(self.checkout, "push", "--quiet", "origin", "main")
        self.pushed = self._commit()

    def _commit(self) -> str:
        git(self.checkout, "commit", "--quiet", "--allow-empty", "-m", "A change")
        return git(self.checkout, "rev-parse", "HEAD")

    def tracker(self, exit_code: int, result: str = "") -> list[str]:
        """A `track_build.py` that ends at once: what the check runs, before
        the arguments it adds."""
        summary = SUMMARY.format(result=result) if result else ""
        (self.tracked.parent / "summary").write_text(summary)
        script = f'echo "$@" > {self.tracked}; cat {self.tracked.parent}/summary'
        return ["sh", "-c", f"{script}; exit {exit_code}", "track_build.py"]

    def list_pods(self) -> list[str]:
        """What the check runs for a listing."""
        script = 'cat "$0"; ended=$?; printf . >> "$1"; exit $ended'
        return ["sh", "-c", script, str(self.pods), str(self.listings)]

    def play(self, *steps: Step) -> None:
        """Sets the steps the stage goes through, each until the check has taken
        it in."""
        self._set(steps[0])
        self.rest = list(steps[1:])

    def _set(self, step: Step) -> None:
        self.step = step
        if step.pods is None:
            self.pods.unlink()
        else:
            written = self.pods.with_name("pods.new")
            written.write_text(step.pods + step.core)
            written.replace(self.pods)
        self.asked: Counter[str] = Counter()
        self.listed = self.listings.stat().st_size

    def _taken_in(self) -> bool:
        """Whether the check has the step's pods and answers. Of three listings
        that ended in the step the second began in it, and was read before the
        third; of two answers the first was recorded before the second read."""
        listings = self.listings.stat().st_size - self.listed
        return listings >= 3 and all(self.asked[path] >= 2 for path in UP)

    def _answer(self, path: str) -> str:
        with self.lock:
            if not self.held and self._taken_in():
                if self.rest:
                    self._set(self.rest.pop(0))
                else:
                    self.over()
            self.asked[path] += 1
            return self.step.site[path]

    def __call__(
        self, environ: dict[str, Any], start_response: Callable[..., Any]
    ) -> Iterable[bytes]:
        path = environ["PATH_INFO"]
        if path in UP:
            status, _, error = self._answer(path).partition(" ")
            kind = "application/json" if error else "text/html"
            reason = HTTPStatus(int(status)).phrase
            start_response(f"{status} {reason}", [("Content-Type", kind)])
            return [json.dumps({"error": error}).encode() if error else b"<p>Words</p>"]
        elif path == "/job/PilotApp/job/Build-Main/326/consoleText":
            return self._console(environ, start_response)
        else:
            start_response("404 NOT FOUND", [])
        return []

    def _console(
        self, environ: dict[str, Any], start_response: Callable[..., Any]
    ) -> Iterable[bytes]:
        account = base64.b64encode(b"ada:a-token").decode()
        if environ.get("HTTP_AUTHORIZATION") != f"Basic {account}":
            start_response("403 FORBIDDEN", [])
            return []
        self.held = False
        if self.console is None:
            start_response("503 SERVICE UNAVAILABLE", [])
            return []
        start_response("200 OK", [])
        return [self.console.encode()]


def probes(served: Serving, script: ModuleType) -> dict[str, str]:
    """What the check reads, at the test's own server."""
    return {
        url.replace("https://pilot-dev.home", served.url): answer
        for url, answer in script.PROBES.items()
    }


@contextmanager
def checking(
    stage: Stage, script: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> Generator[Callable[..., int]]:
    """The check of a push, on the stage: its exit status. It waits for a site to
    come back, and to settle, until the stage's steps are over."""
    served = Serving(stage)
    monkeypatch.setenv("JENKINS_URL", served.url)
    monkeypatch.setenv("JENKINS_USER", "ada")
    monkeypatch.setenv("JENKINS_TOKEN", "a-token")
    monkeypatch.setattr(script, "ROOT", stage.checkout)
    monkeypatch.setattr(script, "OUT", stage.out)
    monkeypatch.setattr(script, "PROBES", probes(served, script))
    monkeypatch.setattr(script, "LIST_PODS", stage.list_pods())
    monkeypatch.setattr(script, "PROBE_INTERVAL", 0.01)
    monkeypatch.setattr(script, "LIST_INTERVAL", 0.01)
    monkeypatch.setattr(script, "SETTLE", NEVER)

    def over() -> None:
        vars(script).update(SETTLE=0, BACK_WITHIN=0)

    stage.over = over

    def run(
        tracker: list[str] | None = None,
        push: list[str] | None = None,
        window: int = NEVER,
    ) -> int:
        monkeypatch.setattr(script, "TRACK_BUILD", tracker or ["false"])
        to_main = ["git", "-C", str(stage.checkout), "push", "-q", "origin", "main"]
        arguments = ["--timeout", str(window), "--", *(push or to_main)]
        monkeypatch.setattr(sys, "argv", ["roll-check.py", *arguments])
        status: int = script.main()
        return status

    yield run
    served.close()
