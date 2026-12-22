"""The roll check's ends (`scripts/roll-check.py`), each by its exit: the old
pod gone, the window over, the build its push started ended and nothing to
roll, red or green with no pin written, and each of them with a failed read; no
check, and a push that failed. The stage and Jenkins are one server of the
test's own, the pods a file, and the push a real one, to a repository beside."""

import base64
import importlib.util
import sys
from collections.abc import Callable, Generator, Iterable
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from tests.scripts.support import ROOT, git
from tests.support.serving import Serving

OLD = "pilot-old   3/3   Running   0   2d\n"
NEW = "pilot-new   3/3   Running   0   9s\n"

NEVER = 30
"""Seconds the check may watch where the test expects it to end by itself."""

PIN_LINE = (
    f"[2026-12-22T19:55:14.021Z] pvginkel/PilotDeploy {'9ab8d400' * 5} pins"
    " config/dev/values.yaml, config/prd/values.yaml.\n"
)
"""As `cicd.writeVersionPins` prints it, behind the console's own time."""

_SUMMARY = """\
=== Build tracking summary ===
PilotApp/Build-Main  #326  {result}    1m12s  https://jenkins.invalid/326/
                           ↳ queued ?  started ?  ended ?

Result: the tracker's own words.
"""


class Stage:
    """The dev stage, its pods and Jenkins, as the check reads them, and the
    checkout it pushes from."""

    def __init__(self, folder: Path) -> None:
        self.pods = folder / "pods"
        self.pods.write_text(OLD)
        self.site = "200 OK"
        self.console: str | None = None
        """The text of build #326's console, or None for one Jenkins does not
        give."""
        self.rolls = False
        """Whether the old pod is gone once the console was asked for."""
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
        summary = _SUMMARY.format(result=result) if result else ""
        (self.tracked.parent / "summary").write_text(summary)
        script = f'echo "$@" > {self.tracked}; cat {self.tracked.parent}/summary'
        return ["sh", "-c", f"{script}; exit {exit_code}", "track_build.py"]

    def __call__(
        self, environ: dict[str, Any], start_response: Callable[..., Any]
    ) -> Iterable[bytes]:
        path = environ["PATH_INFO"]
        if path == "/":
            start_response(self.site, [])
        elif path == "/api/auth/self":
            start_response("401 UNAUTHORIZED", [])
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
        if self.rolls:
            self.pods.write_text(NEW)
        if self.console is None:
            start_response("503 SERVICE UNAVAILABLE", [])
            return []
        start_response("200 OK", [])
        return [self.console.encode()]


@pytest.fixture
def stage(tmp_path: Path) -> Stage:
    return Stage(tmp_path)


@pytest.fixture
def check(
    stage: Stage, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Generator[Callable[..., int]]:
    """The check of a push, on the stage: its exit status."""
    spec = importlib.util.spec_from_file_location(
        "roll_check", ROOT / "scripts" / "roll-check.py"
    )
    assert spec is not None and spec.loader is not None
    script: ModuleType = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, "roll_check", script)
    spec.loader.exec_module(script)

    served = Serving(stage)
    monkeypatch.setenv("JENKINS_URL", served.url)
    monkeypatch.setenv("JENKINS_USER", "ada")
    monkeypatch.setenv("JENKINS_TOKEN", "a-token")
    monkeypatch.setattr(script, "ROOT", stage.checkout)
    monkeypatch.setattr(script, "OUT", tmp_path / "roll")
    monkeypatch.setattr(
        script,
        "PROBES",
        {f"{served.url}/": 200, f"{served.url}/api/auth/self": 401},
    )
    monkeypatch.setattr(script, "LIST_PODS", ["cat", str(stage.pods)])
    monkeypatch.setattr(script, "PROBE_INTERVAL", 0.01)
    monkeypatch.setattr(script, "LIST_INTERVAL", 0.01)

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


BROKEN = "502 BAD GATEWAY"

reads = pytest.mark.parametrize(
    ("site", "failed"),
    [pytest.param("200 OK", 0, id="read"), pytest.param(BROKEN, 1, id="a failed read")],
)
"""Every end with each read as expected, and with failed ones, which add 1."""


@reads
def test_a_green_build_that_pinned_is_watched_until_the_old_pod_is_gone(
    stage: Stage,
    check: Callable[..., int],
    capsys: pytest.CaptureFixture[str],
    site: str,
    failed: int,
) -> None:
    stage.site = site
    stage.console = f"Started by GitHub push\n{PIN_LINE}Finished: SUCCESS\n"
    stage.rolls = True

    assert check(stage.tracker(0, "SUCCESS")) == 0 + failed

    assert "pilot-old is gone; the new pod: pilot-new" in capsys.readouterr().out
    assert f"--hash {stage.pushed}" in stage.tracked.read_text()


@reads
def test_a_green_build_without_a_pin_ends_the_check(
    stage: Stage,
    check: Callable[..., int],
    capsys: pytest.CaptureFixture[str],
    site: str,
    failed: int,
) -> None:
    stage.site = site
    stage.console = "Skipped: only docs changed. It wrote no pin.\nFinished: SUCCESS\n"

    assert check(stage.tracker(0, "SUCCESS")) == 8 + failed

    printed = capsys.readouterr().out
    assert "PilotApp/Build-Main  #326  SUCCESS" in printed
    assert "ended green and wrote no pin: no roll to wait for" in printed


@reads
def test_a_red_build_ends_the_check(
    stage: Stage,
    check: Callable[..., int],
    capsys: pytest.CaptureFixture[str],
    site: str,
    failed: int,
) -> None:
    stage.site = site

    assert check(stage.tracker(1, "FAILURE")) == 6 + failed

    printed = capsys.readouterr().out
    assert "PilotApp/Build-Main  #326  FAILURE" in printed
    assert "ended other than green: no roll to wait for" in printed


@reads
def test_an_old_pod_that_outlives_the_window_ends_the_check(
    stage: Stage, check: Callable[..., int], site: str, failed: int
) -> None:
    stage.site = site
    stage.console = PIN_LINE

    assert check(stage.tracker(0, "SUCCESS"), window=1) == 2 + failed


def test_a_build_not_followed_does_not_end_the_check(
    stage: Stage, check: Callable[..., int]
) -> None:
    assert check(stage.tracker(3), window=1) == 2


def test_a_console_not_read_leaves_the_roll_to_end_the_check(
    stage: Stage, check: Callable[..., int], capsys: pytest.CaptureFixture[str]
) -> None:
    stage.rolls = True

    assert check(stage.tracker(0, "SUCCESS")) == 0

    assert "the green build's console is not read" in capsys.readouterr().out


def test_a_push_that_leaves_main_alone_follows_no_build(
    stage: Stage, check: Callable[..., int]
) -> None:
    rolls = ["sh", "-c", f"echo '{NEW}' > {stage.pods}"]

    assert check(stage.tracker(1, "FAILURE"), push=rolls) == 0

    assert not stage.tracked.exists()


@pytest.mark.parametrize(
    "pods",
    [
        pytest.param(None, id="the listing failed"),
        pytest.param("", id="no pod"),
        pytest.param(OLD + NEW, id="two pods"),
    ],
)
def test_without_one_pod_nothing_is_pushed(
    stage: Stage, check: Callable[..., int], pods: str | None
) -> None:
    if pods is None:
        stage.pods.unlink()
    else:
        stage.pods.write_text(pods)

    assert check() == 4

    assert git(stage.origin, "rev-parse", "main") != stage.pushed


def test_a_failed_push_ends_the_check(check: Callable[..., int]) -> None:
    assert check(push=["false"]) == 5
