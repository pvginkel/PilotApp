"""What the tests of `scripts/roll-check.py` watch a push on: the dev stage, a server
of the test's own that goes through the steps it is given, each with the listing of its
pods and its site's answers, until the check has taken them in; Jenkins, on the same
server; and the checkout the push is made from, with its origin beside it."""

import base64
import threading
from collections import Counter
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import Any, NamedTuple

from tests.scripts.support import git

SERVING = "pilot-old   Running   true,true,true   True   <none>   <none>   5d8f\n"
LEAVES = ("<none>   <none>", "2026-12-23T11:51:19Z   70")
LEAVING = SERVING.replace(*LEAVES)
STARTING = "pilot-new   Pending   <none>   <none>   <none>   <none>   77c9\n"
READY = "pilot-new   Running   true,true,true   True   <none>   <none>   77c9\n"
NEWER = "pilot-newer   Running   true,true,true   True   <none>   <none>   b6a4\n"
EVICTED = "pilot-evicted   Failed   <none>   False   <none>   <none>   5d8f\n"
COMPLETED = EVICTED.replace("evicted   Failed", "completed   Succeeded")
CRASHING = SERVING.replace("true,true,true   True", "false,true,true   False")
STUCK = LEAVING.replace("pilot-old", "pilot-stuck")
AGAIN = SERVING.replace("pilot-old", "pilot-again")
AGAIN_STARTING = STARTING.replace("pilot-new", "pilot-again").replace("77c9", "5d8f")
SECOND_ROLL = [READY.replace(*LEAVES), "", NEWER]
"""The pods as `kubectl` lists them for the check: name, phase, its containers'
readiness, its own, its deletion's time and grace, and its template's hash."""

UP = {"/": "200 OK", "/api/auth/self": "401 UNAUTHORIZED"}
UI_ALONE = {"/": "200 OK", "/api/auth/self": "502 BAD GATEWAY"}
SWAPPED = {"/": "401 UNAUTHORIZED", "/api/auth/self": "200 OK"}
DOWN = {"/": "502 BAD GATEWAY", "/api/auth/self": "502 BAD GATEWAY"}


class Step(NamedTuple):
    """One moment of the stage: the listing of its pods, None for one that fails,
    and its site's answers."""

    pods: str | None
    site: dict[str, str] = UP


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
            written.write_text(step.pods)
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
            start_response(self._answer(path), [])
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
