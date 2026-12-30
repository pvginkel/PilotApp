"""What the tests of `scripts/follow-delivery.py` follow a push on: Jenkins, a server
of the test's own that answers the fields it is asked for and no other, as the real one
does; `track_build.py`, a command that gives the exit and the report the real one gives
of each of those builds; and the repositories, which are real ones."""

import base64
import json
import re
import socket
import struct
import time
from collections.abc import Callable, Generator, Iterable
from contextlib import contextmanager
from dataclasses import dataclass, field
from functools import cached_property
from pathlib import Path
from types import ModuleType
from typing import Any
from urllib.parse import parse_qs

import pytest

from scripts.tests.serving import Serving
from scripts.tests.support import Command, Repo, git, load, run, says

MAIN = "PilotApp/Build-Main"
MODEL = "AaC/PilotApp"
DEPLOY_MODEL = "AaC/PilotDeployDev"

TREE = {
    "apps/projects/backend/tests/services.py": "",
    "apps/projects/backend/tests/services/test_lamp.py": "",
    "apps/projects/backend/packages/pilot-collection/tests/test_package.py": "",
    "apps/projects/frontend/tests/shell/lamp.spec.ts": "",
    "apps/projects/frontend/tests/support/lamps.test.ts": "",
    "apps/projects/frontend/src/lib/lamp.test.ts": "",
}
"""The test files of the app's repository, and a module with the name of a folder."""

LEFT_OUT = 'Stage "Write image pins" skipped due to earlier failure(s)\n'
"""As a console says it of a stage that Jenkins gives as failed."""

SKIPPED = "Skipped: only docs or environment configuration changed since #341."

ROLLS = {
    0: "Result: rolled — Argo CD runs the handed-off commit, or a later one, on"
    " pilot-dev.",
    5: "Result: the roll FAILED on pilot-dev; Argo CD's own words are above.",
    6: "Result: pilot-dev had not rolled at the 600s roll deadline.",
    7: "Result: Argo CD had not seen the commit on pilot-dev after 120s.",
    8: "Result: pilot-dev rolled the commit but stays Degraded by a CronJob run.",
}
"""How the tracker's report of a green build ends, by its exit."""

NOTHING_HANDED_OVER = "Result: done at SUCCESS — a job that releases outside Argo CD."


def case(file: str, name: str, status: str = "FAILED") -> dict[str, Any]:
    return {"className": file, "name": name, "status": status}


LAMP = case("tests.services.test_lamp.TestLamp", "test_it_burns")
"""A failed test of the backend's."""

LAMPS_NAME = (
    "apps/projects/backend/tests/services/test_lamp.py::TestLamp::test_it_burns"
)


@dataclass
class Build:
    """A build of a job as Jenkins knows it."""

    number: int
    commit: str
    """Empty where it checked nothing out."""
    result: str | None = "FAILURE"
    """None while it runs, but for one that a red stage has failed already."""
    description: str | None = None
    superseded_by: int | None = None
    building: bool = False
    """Whether it runs, which one with no result does too."""
    roll: int = 0
    """The tracker's exit of a green one."""
    red: dict[str, str] = field(
        default_factory=lambda: {"Test backend (1 of 2)": "FAILED"}
    )
    """The stages that are not green, beside the one left out."""
    backend: list[dict[str, Any]] = field(default_factory=lambda: [LAMP])
    """The first half of the backend's suite."""
    backend_too: list[dict[str, Any]] = field(default_factory=list)
    frontend: list[dict[str, Any]] = field(default_factory=list)
    unit: list[dict[str, Any]] = field(default_factory=list)
    console: str = LEFT_OUT
    said: str = "1 failed\n"
    """The end of each suite's own output."""

    def answers(self, repo: str) -> dict[str, Any]:
        """What Jenkins answers of it, by the path behind its own."""
        library = {"lastBuiltRevision": {"SHA1": "0" * 40}} | _remote(f"Not{repo}")
        checkout = {"lastBuiltRevision": {"SHA1": self.commit}} | _remote(repo)
        causes = ["Started by GitHub push by ada"]
        if self.superseded_by:
            causes.append(f"Superseded by #{self.superseded_by}")
        reports = {
            "Test backend (1 of 2)": self.backend,
            "Test backend (2 of 2)": self.backend_too,
            "Test frontend": self.frontend,
            "Test frontend-unit": self.unit,
        }
        stages = ["Checkout", *reports, "Test core", "Test sidecar"]
        files = ["test-results/junit.xml", "validation-summary.log", "validation.log"]
        suites = [
            "pilot-backend-validation",
            "pilot-backend-2-validation",
            "pilot-frontend-validation",
            "pilot-frontend-unit-validation",
            "pilot-core-validation",
        ]
        return {
            "api/json": {
                "number": self.number,
                "result": self.result,
                "building": self.building or self.result is None,
                "description": self.description,
                "actions": [
                    {"causes": [{"shortDescription": cause}]} for cause in causes
                ]
                + [{}, library]
                + ([checkout] if self.commit else []),
                "artifacts": [
                    {"relativePath": f"{suite}/{file}"}
                    for suite in suites
                    for file in files
                ],
            },
            "wfapi/describe": {
                "stages": [
                    {"name": stage, "status": self.red.get(stage, "SUCCESS")}
                    for stage in stages
                ]
                + [{"name": "Write image pins", "status": "FAILED"}]
            },
            "consoleText": f"Started by GitHub push\n{self.console}",
            "testReport/api/json": {
                "suites": [
                    {
                        "enclosingBlockNames": [stage, "Test and build images"],
                        "cases": cases,
                    }
                    for stage, cases in reports.items()
                ]
            },
        } | {
            f"artifact/{suite}/validation.log": f"What {suite} said.\n{self.said}"
            for suite in suites
        }


def _remote(repo: str) -> dict[str, list[str]]:
    return {"remoteUrls": [f"https://git.invalid/ada/{repo}.git"]}


def _fields(tree: str) -> dict[str, Any]:
    """The fields that a `tree` names, each with those named inside it."""
    named = re.sub(
        r"(\w+)(\[?)", lambda m: f'"{m[1]}":' + ("{" if m[2] else "{}"), tree
    )
    fields: dict[str, Any] = json.loads(f"{{{named.replace(']', '}')}}}")
    return fields


def _only(fields: dict[str, Any], answer: Any) -> Any:
    if isinstance(answer, list):
        return [_only(fields, one) for one in answer]
    if isinstance(answer, dict):
        return {
            name: _only(inside, answer[name])
            for name, inside in fields.items()
            if name in answer
        }
    return answer


Unanswered = Callable[[dict[str, Any], Callable[..., Any]], list[bytes]]


def fails(status: str) -> Unanswered:
    """A read answered with an error of the server's."""

    def _fails(_: dict[str, Any], start_response: Callable[..., Any]) -> list[bytes]:
        start_response(status, [])
        return []

    return _fails


def hangs_up(_: dict[str, Any], start_response: Callable[..., Any]) -> list[bytes]:
    """A connection that is closed with no answer."""
    raise ConnectionError


def resets(environ: dict[str, Any], _: Callable[..., Any]) -> list[bytes]:
    """A connection that is reset, as by a server that was killed."""
    connection = environ["werkzeug.socket"]
    connection.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("ii", 1, 0))
    socket.close(connection.detach())
    raise ConnectionError


def breaks_off(_: dict[str, Any], start_response: Callable[..., Any]) -> list[bytes]:
    """An answer that ends before it is whole."""
    start_response("200 OK", [("Content-Length", "9")])
    return [b"{"]


class Jenkins:
    """Its answers, by their path: a text as it is, a byte that is no text as Python
    escapes it, and anything else as JSON."""

    def __init__(self) -> None:
        self.answers: dict[str, Any] = {}
        self.asked: list[str] = []
        """The path of each read, in their order."""
        self.away = 0
        """How many reads it still leaves unanswered."""
        self.unanswered = fails("503 SERVICE UNAVAILABLE")
        """What such a read gets."""
        self.slow = 0.0
        """How many seconds it takes over an answer."""
        self.changes: list[tuple[Callable[[], object], Callable[[], None]]] = []
        """What changes, each once its first one holds."""

    def has(self, job: str, *builds: Build, queued: int | None = None) -> None:
        """Gives the job these builds and no other, and one that waits for its turn
        under the number `queued`."""
        path = "".join(f"/job/{part}" for part in job.split("/"))
        repo = "PilotDeploy" if job == DEPLOY_MODEL else "PilotApp"
        known = {build.number: build.answers(repo) for build in builds}
        self.answers[f"{path}/api/json"] = {
            "inQueue": queued is not None,
            "nextBuildNumber": queued or max(known, default=0) + 1,
            "allBuilds": [known[number]["api/json"] for number in sorted(known)[::-1]],
        }
        for number, answers in known.items():
            for behind, answer in answers.items():
                self.answers[f"{path}/{number}/{behind}"] = answer

    def forgets(self, behind: str) -> None:
        """Leaves every read of a path that ends so unanswered."""
        self.answers = {
            path: answer
            for path, answer in self.answers.items()
            if not path.endswith(behind)
        }

    def __call__(
        self, environ: dict[str, Any], start_response: Callable[..., Any]
    ) -> Iterable[bytes]:
        path = environ["PATH_INFO"]
        self.asked.append(path)
        time.sleep(self.slow)
        account = base64.b64encode(b"ada:a-token").decode()
        if environ.get("HTTP_AUTHORIZATION") != f"Basic {account}":
            start_response("403 FORBIDDEN", [])
            return []
        for change in [change for change in self.changes if change[0]()]:
            self.changes.remove(change)
            change[1]()
        self.away -= 1
        if self.away >= 0 or path not in self.answers:
            return self.unanswered(environ, start_response)
        answer = self.answers[path]
        [tree] = parse_qs(environ["QUERY_STRING"]).get("tree", [""])
        start_response("200 OK", [])
        if isinstance(answer, str):
            return [answer.encode(errors="surrogateescape")]
        return [json.dumps(_only(_fields(tree), answer) if tree else answer).encode()]


def report(job: str, *builds: Build, end: str = "") -> str:
    """The tracker's, of builds of a job, with how it ends on what they rolled."""
    rows = [
        f"{job}  #{build.number}  {build.result}   39m53s  https://jenkins.invalid/\n"
        for build in builds
    ]
    return f"=== Build tracking summary ===\n{''.join(rows)}\n{end}\n"


def _said(job: str, *builds: Build) -> str:
    """The tracker's answer on builds of a job: its report and its exit."""
    if any(build.result != "SUCCESS" for build in builds):
        return says(report(job, *builds), 1)
    roll = max(build.roll for build in builds)
    rolls = job == MAIN and builds[-1].description != SKIPPED
    end = ROLLS.get(roll, "") if rolls else NOTHING_HANDED_OVER
    return says(report(job, *builds, end=end), roll)


class Followed:
    """The two repositories, Jenkins and the tracker, and the follow of a push."""

    def __init__(
        self,
        folder: Path,
        script: ModuleType,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        self.folder = folder
        self.app = Repo(folder, "PilotApp", TREE)
        self.commit = self.app.commit()
        """The commit pushed to PilotApp."""
        self.jenkins = Jenkins()
        self.tracker = Command(folder, "track_build.py", monkeypatch)
        self.out = folder / "delivery"
        self.list = folder / "failed-tests.txt"
        self.script = script
        self._monkeypatch = monkeypatch
        self._capsys = capsys
        self.printed = ""
        monkeypatch.setattr(
            script, "__file__", str(self.app.root / "scripts" / "follow.py")
        )
        self.has(MODEL, Build(51, self.commit, "SUCCESS"))

    @cached_property
    def deploy(self) -> Repo:
        return Repo(self.folder, "PilotDeploy")

    @cached_property
    def later(self) -> str:
        """A commit that another pushed on top of the push, which the repository the
        push was made from has not fetched."""
        git(self.app.root, "push", "--quiet", "origin", "main")
        clone = self.folder / "clone"
        git(self.folder, "clone", "--quiet", str(self.app.origin), str(clone))
        git(clone, "commit", "--quiet", "--allow-empty", "-m", "Another's change")
        git(clone, "push", "--quiet", "origin", "main")
        return git(clone, "rev-parse", "HEAD")

    def has(self, job: str, *builds: Build, queued: int | None = None) -> None:
        """Gives Jenkins these builds of the job and no other, and the tracker what
        it says of each, and of those of one commit that are among the newest 40."""
        self.jenkins.has(job, *builds, queued=queued)
        for build in builds:
            self.tracker.answers(f"{job} --buildnr {build.number}", _said(job, build))
        newest = sorted(builds, key=lambda build: build.number)[-40:]
        for commit in {build.commit for build in newest}:
            of_it = [build for build in newest if build.commit == commit]
            self.tracker.answers(f"{job} --hash {commit}", _said(job, *of_it))

    def then(self, asked: str, job: str, *builds: Build) -> None:
        """Gives the job these builds once the tracker was asked so."""
        self.jenkins.changes.append(
            (lambda: self.tracker.calls(asked), lambda: self.has(job, *builds))
        )

    def is_red(self, **what: Any) -> None:
        """The commit's one build, #342, is red."""
        self.has(MAIN, Build(342, self.commit, **what))

    def is_green(self, **what: Any) -> None:
        self.has(MAIN, Build(342, self.commit, "SUCCESS", **what))

    def pushes(self, repo: Repo | None = None, pushed: str | None = None) -> None:
        """Sets what the driver hands the command for a push of the commit, or of a
        range in another repository, whose root it runs from."""
        root = (repo or self.app).root
        pushed = pushed or f"{self.app.first}..{self.commit}"
        self._monkeypatch.setenv("DEV_PUSH_REPO", str(root))
        self._monkeypatch.setenv("DEV_PUSH_RANGE", pushed)
        self._monkeypatch.setenv("DEV_PUSH_COMMIT", pushed.partition("..")[2])
        self._monkeypatch.setenv("DEV_DELIVERY_DIR", str(self.out))
        self._monkeypatch.setenv("DEV_FAILED_TESTS", str(self.list))
        self._monkeypatch.chdir(root)

    def follow(self, repo: Repo | None = None, pushed: str | None = None) -> int:
        """The exit, as the driver runs it."""
        self.pushes(repo, pushed)
        return self.by_hand(root=(repo or self.app).root)

    def by_hand(self, *arguments: str, root: Path | None = None) -> int:
        self._monkeypatch.chdir(root or self.app.root)
        end = run(self.script, self._monkeypatch, *arguments)
        self.printed = self._capsys.readouterr().out
        return end

    @property
    def last_line(self) -> str:
        return self.printed.splitlines()[-1]


@contextmanager
def following(
    folder: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> Generator[Followed]:
    """A follow that hardly pauses, searches once for a build that is not there, and
    ends soon where it waits for what never comes."""
    script = load("follow-delivery", monkeypatch)
    monkeypatch.setattr(script, "PATIENCE", 0.2)
    monkeypatch.setattr(script, "PAUSE", 0.01)
    monkeypatch.setattr(script, "APPEAR_WAIT", 0)
    monkeypatch.setattr(script, "WHOLE", 20)
    followed = Followed(folder, script, monkeypatch, capsys)
    served = Serving(followed.jenkins)
    monkeypatch.setenv("JENKINS_URL", f"{served.url}/")
    monkeypatch.setenv("JENKINS_USER", "ada")
    monkeypatch.setenv("JENKINS_TOKEN", "a-token")
    yield followed
    served.close()
