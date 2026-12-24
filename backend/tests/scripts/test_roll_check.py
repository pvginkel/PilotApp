"""The roll check's ends (`scripts/roll-check.py`), each by its exit: the site
back after the roll's gap, down for too long or not back, the old pod still
there, the build its push started ended and nothing to roll, red or green with no
pin written, and each of them with a read that failed outside the gap; no check,
and a push that failed. The stage and Jenkins are one server of the test's own,
the pods a file, and the push a real one, to a repository beside. A check that is
run as a process has `cexec` or its pods as a command of the test's own."""

import base64
import re
import signal
import subprocess
import sys
import threading
import time
from collections import Counter
from collections.abc import Callable, Generator, Iterable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import ModuleType
from typing import Any, NamedTuple

import pytest

from tests.scripts.support import ROOT, Command, ends, git, load, says
from tests.support.serving import Serving

SERVING = "pilot-old   Running   true,true,true   True   <none>   <none>\n"
LEAVING = "pilot-old   Running   true,true,true   True   2026-12-23T11:51:19Z   70\n"
STARTING = "pilot-new   Pending   false,false,false   False   <none>   <none>\n"
READY = "pilot-new   Running   true,true,true   True   <none>   <none>\n"
NEWER = READY.replace("pilot-new", "pilot-newer")
EVICTED = "pilot-evicted   Failed   <none>   False   <none>   <none>\n"
COMPLETED = (
    "pilot-completed   Succeeded   false,false,false   False   <none>   <none>\n"
)
CRASHING = "pilot-old   Running   false,true,true   False   <none>   <none>\n"
STUCK = "pilot-stuck   Running   true,true,true   True   2026-12-23T11:51:19Z   70\n"
SECOND_ROLL = [LEAVING.replace("pilot-old", "pilot-new"), "", NEWER]
"""The pods as `kubectl` lists them for the check: name, phase, its containers'
readiness, its own, and its deletion's time and grace."""

UP = {"/": "200 OK", "/api/auth/self": "401 UNAUTHORIZED"}
UI_ALONE = {"/": "200 OK", "/api/auth/self": "502 BAD GATEWAY"}
DOWN = {"/": "502 BAD GATEWAY", "/api/auth/self": "502 BAD GATEWAY"}

NEVER = 30
"""Seconds the check may watch where the test expects it to end by itself, and
that a command takes which hangs."""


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
        summary = _SUMMARY.format(result=result) if result else ""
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


@pytest.fixture
def stage(tmp_path: Path) -> Stage:
    return Stage(tmp_path)


@pytest.fixture
def script(monkeypatch: pytest.MonkeyPatch) -> ModuleType:
    return load("roll-check", monkeypatch)


@pytest.fixture
def check(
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
    monkeypatch.setattr(
        script,
        "PROBES",
        {f"{served.url}/": 200, f"{served.url}/api/auth/self": 401},
    )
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


reads = pytest.mark.parametrize(
    ("before", "failed"),
    [
        pytest.param([], 0, id="read"),
        pytest.param([Step(SERVING, DOWN)], 1, id="a failed read"),
    ],
)
"""Every end with each read as expected, and with failed ones while the old pod
serves, which add 1."""


@reads
def test_a_green_build_that_pinned_is_watched_until_the_site_is_back(
    stage: Stage,
    check: Callable[..., int],
    capsys: pytest.CaptureFixture[str],
    before: list[Step],
    failed: int,
) -> None:
    stage.play(*before, *ROLL)
    stage.held = True
    stage.console = f"Started by GitHub push\n{PIN_LINE}Finished: SUCCESS\n"

    assert check(stage.tracker(0, "SUCCESS")) == 0 + failed

    printed = capsys.readouterr().out
    assert "pilot-old is gone; the new pod: pilot-new" in printed
    assert "wrote its pins: the roll has 900 s" in printed
    assert ("reads failed outside a roll's gap" in printed) == bool(failed)
    down = re.search(r"site was down for \d+\.\d s, from \S+ to (\S+)$", printed, re.M)
    assert down is not None
    assert f"\n{down[1]} 401 " in (stage.out / "probes").read_text()
    assert (stage.out / "new").read_text() == "pilot-new\n"
    assert f"--hash {stage.pushed}" in stage.tracked.read_text()


@pytest.mark.parametrize(
    "end",
    [
        pytest.param(
            [Step(STARTING), Step(STARTING, DOWN), Step(READY)],
            id="before a listing has the new pod ready",
        ),
        pytest.param(
            [Step(READY, UI_ALONE), Step(READY, DOWN), Step(READY)],
            id="the UI, before the API is back",
        ),
        pytest.param(
            [Step(READY), Step(READY, DOWN), Step(READY)],
            id="while the site settles",
        ),
        pytest.param(
            [Step(READY), *(Step(pods, DOWN) for pods in SECOND_ROLL), Step(NEWER)],
            id="a second roll",
        ),
    ],
)
def test_a_read_that_fails_once_its_url_is_back_is_a_failure(
    stage: Stage, check: Callable[..., int], end: list[Step]
) -> None:
    stage.play(*GAP, *end)

    assert check() == 1


def test_a_read_that_fails_while_the_old_pod_ends_and_still_serves_is_a_failure(
    stage: Stage, check: Callable[..., int]
) -> None:
    deletion = datetime.now(UTC) + timedelta(seconds=70)
    leaving = LEAVING.replace("2026-12-23T11:51:19Z", f"{deletion:%Y-%m-%dT%H:%M:%SZ}")
    stage.play(Step(SERVING), Step(leaving, DOWN), Step(""), Step(READY))

    assert check() == 1


@reads
def test_a_gap_over_the_limit_has_its_own_exit(
    stage: Stage,
    script: ModuleType,
    check: Callable[..., int],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    before: list[Step],
    failed: int,
) -> None:
    monkeypatch.setattr(script, "GAP_LIMIT", 0)
    stage.play(*before, *ROLL)

    assert check() == 10 + failed

    assert "over the limit of 0 s" in capsys.readouterr().out


@reads
@pytest.mark.parametrize(
    ("end", "lack"),
    [
        pytest.param([], "no new pod got ready", id="no pod ready"),
        pytest.param([Step(STARTING)], "no new pod got ready", id="none listed so"),
        pytest.param(
            [Step(READY, UI_ALONE)], "the site did not come back", id="the API down"
        ),
    ],
)
def test_a_roll_that_does_not_end_has_its_own_exit(
    stage: Stage,
    check: Callable[..., int],
    capsys: pytest.CaptureFixture[str],
    end: list[Step],
    lack: str,
    before: list[Step],
    failed: int,
) -> None:
    stage.play(*before, *GAP, *end)

    assert check() == 12 + failed

    assert f"the roll did not end: {lack}\n" in capsys.readouterr().out


@reads
def test_an_old_pod_that_stays_terminating_outlives_the_check(
    stage: Stage,
    check: Callable[..., int],
    capsys: pytest.CaptureFixture[str],
    before: list[Step],
    failed: int,
) -> None:
    stage.play(*before, Step(SERVING), Step(LEAVING), Step(LEAVING, DOWN))

    assert check() == 2 + failed

    assert "pilot-old is terminating, and not gone" in capsys.readouterr().out


def test_a_roll_in_which_no_read_failed_was_no_time_down(
    stage: Stage, check: Callable[..., int], capsys: pytest.CaptureFixture[str]
) -> None:
    stage.play(Step(SERVING), Step(LEAVING), Step(""), Step(READY))

    assert check() == 0

    assert "no read failed in the roll's gap" in capsys.readouterr().out


@pytest.mark.parametrize(
    ("deletion", "opened"),
    [
        pytest.param("2026-12-23T11:51:18Z", "11:50:21", id="by the pod's own data"),
        pytest.param("2026-12-23T11:50:57Z", "11:50:01", id="not before a listing"),
        pytest.param(None, "11:50:01", id="the termination not listed"),
    ],
)
def test_the_gap_opens_two_seconds_before_the_old_pod_stops_serving(
    script: ModuleType, deletion: str | None, opened: str
) -> None:
    def at(clock: str) -> datetime:
        return datetime.fromisoformat(f"2026-12-23T{clock}Z").astimezone(UTC)

    leaving = LEAVING.replace("2026-12-23T11:51:19Z", deletion or "")
    roll = script.Roll("pilot-old", {"pilot-old"}, standing=at("11:49:00"))

    roll.listed([script._pod(SERVING)], at("11:50:01"), at("11:50:02"))
    assert roll.opened is None
    roll.listed(
        [script._pod(leaving)] if deletion else [], at("11:50:12"), at("11:50:13")
    )

    assert roll.opened == at(opened)


@reads
def test_a_green_build_without_a_pin_ends_the_check(
    stage: Stage,
    check: Callable[..., int],
    capsys: pytest.CaptureFixture[str],
    before: list[Step],
    failed: int,
) -> None:
    stage.play(*before, Step(SERVING))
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
    before: list[Step],
    failed: int,
) -> None:
    stage.play(*before, Step(SERVING))

    assert check(stage.tracker(1, "FAILURE")) == 6 + failed

    printed = capsys.readouterr().out
    assert "PilotApp/Build-Main  #326  FAILURE" in printed
    assert "ended other than green: no roll to wait for" in printed


def test_a_red_build_does_not_end_the_check_of_a_roll_under_way(
    stage: Stage, check: Callable[..., int]
) -> None:
    stage.play(*ROLL)
    under_way = f"until grep -q 11:51:19 {stage.out}/pods; do sleep 0.01; done"
    tracker = stage.tracker(1, "FAILURE")

    assert check([*tracker[:2], f"{under_way}; {tracker[2]}", tracker[3]]) == 0


@reads
def test_an_old_pod_that_outlives_the_window_ends_the_check(
    stage: Stage, check: Callable[..., int], before: list[Step], failed: int
) -> None:
    stage.play(*before, Step(SERVING))

    assert check(stage.tracker(3), window=1) == 2 + failed


@pytest.mark.parametrize(
    ("tracked", "console", "longest"),
    [
        pytest.param((0, "SUCCESS"), PIN_LINE, NEVER, id="that wrote its pins"),
        pytest.param((0, "SUCCESS"), None, NEVER, id="whose console is not read"),
        pytest.param((3,), None, 0, id="that is not followed, and its own time"),
    ],
)
def test_a_roll_that_never_comes_has_its_time_from_the_builds_end(
    stage: Stage,
    script: ModuleType,
    check: Callable[..., int],
    monkeypatch: pytest.MonkeyPatch,
    tracked: tuple[Any, ...],
    console: str | None,
    longest: int,
) -> None:
    monkeypatch.setattr(script, "BUILD_LONGEST", longest)
    monkeypatch.setattr(script, "ROLL_WINDOW", 1)
    stage.console = console
    began = time.monotonic()

    assert check(stage.tracker(*tracked)) == 2

    assert time.monotonic() - began < NEVER


def test_a_console_not_read_leaves_the_roll_to_end_the_check(
    stage: Stage, check: Callable[..., int], capsys: pytest.CaptureFixture[str]
) -> None:
    stage.play(*ROLL)
    stage.held = True

    assert check(stage.tracker(0, "SUCCESS")) == 0

    assert "the green build's console is not read" in capsys.readouterr().out


def test_a_push_that_leaves_main_alone_follows_no_build(
    stage: Stage, check: Callable[..., int]
) -> None:
    stage.play(*ROLL)

    assert check(stage.tracker(1, "FAILURE"), push=["true"]) == 0

    assert not stage.tracked.exists()


class TestThePodToWatch:
    """The first listing, in each state that a Deployment of one replica under
    `Recreate` can be in."""

    @pytest.mark.parametrize(
        ("pods", "watched"),
        [
            pytest.param(SERVING, "pilot-old", id="one that is ready"),
            pytest.param(EVICTED + SERVING, "pilot-old", id="beside an evicted one"),
            pytest.param(COMPLETED + SERVING, "pilot-old", id="beside a completed one"),
            pytest.param(STUCK + SERVING, "pilot-old", id="beside a terminating one"),
            pytest.param(CRASHING, "pilot-old", id="one that crashes"),
            pytest.param(EVICTED + CRASHING, "pilot-old", id="an evicted one, too"),
            pytest.param(STARTING, "pilot-new", id="one that never starts"),
            pytest.param(STUCK, "pilot-stuck", id="one that terminates"),
        ],
    )
    def test_is_the_one_that_serves_or_the_only_one_there_is(
        self, stage: Stage, check: Callable[..., int], pods: str, watched: str
    ) -> None:
        stage.play(Step(pods))

        check(stage.tracker(1, "FAILURE"))

        assert git(stage.origin, "rev-parse", "main") == stage.pushed
        assert (stage.out / "old").read_text() == f"{watched}\n"

    @pytest.mark.parametrize(
        "pods",
        [
            pytest.param(None, id="the listing failed"),
            pytest.param("", id="no pod"),
            pytest.param(EVICTED, id="an evicted one"),
            pytest.param(COMPLETED, id="a completed one"),
            pytest.param(STUCK + STARTING, id="one that terminates and its successor"),
        ],
    )
    def test_is_missing_and_nothing_is_pushed(
        self, stage: Stage, check: Callable[..., int], pods: str | None
    ) -> None:
        stage.play(Step(pods))

        assert check() == 4

        assert git(stage.origin, "rev-parse", "main") != stage.pushed

    def test_gives_way_to_a_new_one_that_no_pod_beside_it_is_taken_for(
        self, stage: Stage, check: Callable[..., int]
    ) -> None:
        beside = EVICTED + STUCK
        stage.play(*(Step(beside + (step.pods or ""), step.site) for step in GAP))

        assert check() == 12

        assert (stage.out / "new").read_text() == "pilot-new\n"


class TestWhateverHangs:
    def test_a_listing_is_no_check(
        self,
        stage: Stage,
        script: ModuleType,
        check: Callable[..., int],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.setattr(script, "LIST_PODS", ["sleep", str(NEVER)])
        monkeypatch.setattr(script, "LIST_LIMIT", 0.1)
        began = time.monotonic()

        assert check() == 4

        assert time.monotonic() - began < NEVER
        assert git(stage.origin, "rev-parse", "main") != stage.pushed

    def test_the_sites_first_read_is_no_check(
        self,
        stage: Stage,
        script: ModuleType,
        check: Callable[..., int],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.setattr(script.Probes, "_read", lambda *_: None)
        monkeypatch.setattr(script, "MEASURING_WITHIN", 0.1)

        assert check() == 4

        assert git(stage.origin, "rev-parse", "main") != stage.pushed

    def test_the_push_is_one_that_failed(
        self,
        script: ModuleType,
        check: Callable[..., int],
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        monkeypatch.setattr(script, "LIMIT", 4)

        assert check(push=["sleep", str(NEVER)]) == 5

        assert "the push was cut off after 4 s" in capsys.readouterr().out


def test_a_failed_push_ends_the_check(check: Callable[..., int]) -> None:
    assert check(push=["false"]) == 5


def test_a_listing_that_fails_during_the_watch_is_kept_and_asked_again(
    stage: Stage, check: Callable[..., int]
) -> None:
    stage.play(Step(SERVING), Step(None), *ROLL[1:])

    assert check() == 0

    assert re.search(r"^\S+ no listing: cat: ", (stage.out / "pods").read_text(), re.M)


def test_a_check_that_breaks_has_an_exit_that_no_roll_has(
    stage: Stage, check: Callable[..., int], capsys: pytest.CaptureFixture[str]
) -> None:
    stage.play(Step(SERVING), Step("No pods, but words\n"))

    assert check() == 14

    assert "Traceback" in capsys.readouterr().err


def test_the_build_has_the_jenkinsfiles_own_cap(script: ModuleType) -> None:
    cap = re.search(
        r"timeout\(time: (\d+), unit: 'MINUTES'\)", (ROOT / "Jenkinsfile").read_text()
    )

    assert cap is not None
    assert int(cap[1]) * 60 == script.BUILD_LONGEST


class TestAsAProcess:
    @pytest.fixture(autouse=True)
    def alone(
        self, tmp_path: Path, script: ModuleType, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The check's files are the test's own, and its environment `load`'s."""
        monkeypatch.setenv("DEV_DELIVERY_DIR", str(tmp_path))
        monkeypatch.delenv("PYTHONUNBUFFERED", raising=False)

    def test_it_ends_with_its_verdict(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        Command(tmp_path, "cexec", monkeypatch).answers("get pods", says(""))

        ended = ends("roll-check", "--", "touch", str(tmp_path / "pushed"))

        assert ended.returncode == 4
        assert "the push was not run" in ended.stdout
        assert not (tmp_path / "pushed").exists()

    def test_ended_from_outside_it_leaves_what_it_said_and_read(
        self, tmp_path: Path, stage: Stage
    ) -> None:
        served = Serving(stage)
        patches = {
            "LIST_PODS": stage.list_pods(),
            "PROBES": {f"{served.url}/": 200, f"{served.url}/api/auth/self": 401},
        }
        runner = tmp_path / "check.py"
        runner.write_text(_RUNNER.format(patches=patches))
        pods = stage.out / "pods"

        with (tmp_path / "said").open("w") as said:
            check = subprocess.Popen(
                [sys.executable, str(runner), "--", "true"], stdout=said
            )
            deadline = time.monotonic() + NEVER
            while time.monotonic() < deadline and not pods.exists():
                time.sleep(0.01)
            check.terminate()
        served.close()

        assert check.wait() == -signal.SIGTERM
        lines = (tmp_path / "said").read_text()
        assert "the old pod is pilot-old" in lines
        assert "measuring since" in lines
        assert f" 401 {served.url}/api/auth/self" in (stage.out / "probes").read_text()


_RUNNER = f"""\
import sys
from importlib.util import module_from_spec, spec_from_file_location

spec = spec_from_file_location("roll_check", {str(ROOT / "scripts/roll-check.py")!r})
check = sys.modules["roll_check"] = module_from_spec(spec)
spec.loader.exec_module(check)
vars(check).update({{patches!r}})
sys.exit(check.main())
"""
"""The check with some of its settings the test's own."""
