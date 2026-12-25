"""The roll check's ends (`scripts/roll-check.py`), each by its exit: the site
back after the roll's gap, down for too long or not back, the old pod still
there, the build its push started ended and nothing to roll, red or green with no
pin written, and each of them with a read that failed outside the gap; no check,
and a push that failed. The stage and Jenkins are one server of the test's own,
the pods a file, and the push a real one, to a repository beside. A check that is
run as a process has `cexec` or its pods as a command of the test's own."""

import base64
import http.client
import io
import re
import signal
import socket
import subprocess
import sys
import threading
import time
from collections import Counter
from collections.abc import Callable, Generator, Iterable
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import ModuleType
from typing import Any, NamedTuple

import pytest

from tests.scripts.support import ROOT, Command, ends, git, load, run, says
from tests.support.serving import Serving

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


def _now() -> datetime:
    return datetime.now(UTC)


def _at(clock: str) -> datetime:
    return datetime.fromisoformat(f"2026-12-23T{clock}Z").astimezone(UTC)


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
    capsys: pytest.CaptureFixture[str],
    before: list[Step],
    failed: int,
) -> None:
    vars(script).update(GAP_LIMIT=0)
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
    # Listed leaving while the site is still up, as in GAP: a read in flight when
    # the site goes down then began after the last listing that had the pod
    # standing, where the gap opens.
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
    leaving = LEAVING.replace("2026-12-23T11:51:19Z", deletion or "")
    then = [script._pod(leaving)] if deletion else []
    roll = script.Roll("pilot-old", "5d8f", {"pilot-old"}, standing=_at("11:49:00"))

    roll.listed([script._pod(SERVING)], _at("11:50:01"), _at("11:50:02"))
    assert roll.opened is None
    roll.listed(then, _at("11:50:12"), _at("11:50:13"))

    assert roll.opened == _at(opened)


class TestAnOldPodThatEndsOutsideARoll:
    """Its ReplicaSet makes another of the same template, which is no roll's."""

    ends = pytest.mark.parametrize(
        "end",
        [
            [SERVING.replace("Running", "Failed"), AGAIN_STARTING, AGAIN],
            [AGAIN],
            [LEAVING + AGAIN_STARTING, LEAVING + AGAIN, AGAIN],
        ],
        ids=["evicted", "evicted between two listings", "deleted"],
    )

    @ends
    @pytest.mark.parametrize(
        ("site", "failed"), [(UP, 0), (DOWN, 1)], ids=["up", "down"]
    )
    def test_gives_its_place_to_that_one_until_the_roll(
        self,
        stage: Stage,
        check: Callable[..., int],
        capsys: pytest.CaptureFixture[str],
        end: list[str],
        site: dict[str, str],
        failed: int,
    ) -> None:
        roll = [
            Step((step.pods or "").replace("pilot-old", "pilot-again"), step.site)
            for step in ROLL
        ]
        stage.play(Step(SERVING), *(Step(pods, site) for pods in end), *roll)

        assert check() == 0 + failed

        printed = capsys.readouterr().out
        assert printed.count("pilot-old ended outside a roll") == 1
        assert "pilot-again is gone; the new pod: pilot-new" in printed
        assert (stage.out / "new").read_text() == "pilot-new\n"

    @ends
    def test_opens_no_gap(
        self, stage: Stage, check: Callable[..., int], end: list[str]
    ) -> None:
        stage.play(Step(SERVING), *(Step(pods, DOWN) for pods in end), Step(AGAIN))
        stands = "tail -n 1 pods | grep -q 'pilot-again .* True'"
        tracker = stage.tracker(1, "FAILURE")
        waits = f"cd {stage.out}; until {stands}; do sleep 0.01; done"
        tracker[2] = f"{waits}; {tracker[2]}"

        assert check(tracker) == 7

    @pytest.mark.parametrize(
        ("then", "end"),
        [
            ([Step(LEAVING + AGAIN), Step(AGAIN), Step(""), Step(STARTING)], 12),
            ([Step(LEAVING + AGAIN_STARTING), *GAP[1:], Step(READY)], 0),
        ],
        ids=["the new pod not ready", "a roll before it was gone"],
    )
    def test_is_neither_the_new_one_nor_gone_before_it_is(
        self,
        stage: Stage,
        check: Callable[..., int],
        then: list[Step],
        end: int,
    ) -> None:
        stage.play(Step(SERVING), *then)

        assert check() == end


def test_a_roll_that_has_started_is_watched_past_the_window(
    stage: Stage, script: ModuleType, check: Callable[..., int]
) -> None:
    listed = script._list

    def outlasts_the_window(*arguments: Any) -> None:
        vars(script).update(_list=listed)
        listed(*arguments)
        time.sleep(1)

    vars(script).update(_list=outlasts_the_window, SETTLE=0)
    stage.play(Step(LEAVING), *GAP[3:], Step(READY, DOWN), Step(READY))

    assert check(window=1) == 0


@reads
@pytest.mark.parametrize(
    ("tracked", "result", "end", "ended"),
    [
        (0, "SUCCESS", 8, "green and wrote no pin"),
        (1, "FAILURE", 6, "other than green"),
    ],
    ids=["green without a pin", "red"],
)
def test_a_build_that_rolls_nothing_ends_the_check(
    stage: Stage,
    check: Callable[..., int],
    capsys: pytest.CaptureFixture[str],
    before: list[Step],
    failed: int,
    tracked: int,
    result: str,
    end: int,
    ended: str,
) -> None:
    stage.play(*before, Step(SERVING))
    stage.console = "Skipped: only docs changed. It wrote no pin.\nFinished: SUCCESS\n"

    assert check(stage.tracker(tracked, result)) == end + failed

    printed = capsys.readouterr().out
    assert f"PilotApp/Build-Main  #326  {result}" in printed
    assert f"ended {ended}: no roll to wait for" in printed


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


def test_a_roll_that_never_comes_has_its_time_from_the_builds_end(
    stage: Stage, script: ModuleType, check: Callable[..., int]
) -> None:
    vars(script).update(ROLL_WINDOW=1)
    stage.console = PIN_LINE
    began = time.monotonic()

    assert check(stage.tracker(0, "SUCCESS")) == 2

    assert time.monotonic() - began < NEVER


@pytest.mark.usefixtures("check")
@pytest.mark.parametrize(
    ("tracked", "result", "console", "minutes"),
    [
        pytest.param(0, "SUCCESS", PIN_LINE, 15, id="that wrote its pins"),
        pytest.param(0, "SUCCESS", None, 15, id="whose console is not read"),
        pytest.param(0, "ABORTED", None, 60 + 15, id="that no row calls green"),
        pytest.param(1, "", None, 60 + 15, id="whose tracker broke"),
        pytest.param(3, "FAILURE", None, 60 + 15, id="that is not followed"),
        pytest.param(3, "SUCCESS", PIN_LINE, 60 + 15, id="nor to its end"),
    ],
)
def test_a_build_leaves_its_roll_the_time_it_may_still_take(
    stage: Stage,
    script: ModuleType,
    tracked: int,
    result: str,
    console: str | None,
    minutes: int,
) -> None:
    stage.out.mkdir()
    summary = _SUMMARY.format(result=result) if result else ""
    (stage.out / "summary").write_text(summary)
    stage.console = console

    assert script._after_build(tracked) == minutes * 60


@pytest.mark.parametrize(
    ("line", "pinned"),
    [
        pytest.param(PIN_LINE, True, id="with its time"),
        pytest.param(PIN_LINE.partition("] ")[2], True, id="without"),
        pytest.param(f"+ echo {PIN_LINE.partition('] ')[2]}", False, id="a command"),
        pytest.param(PIN_LINE.replace("pins", "already on"), False, id="no commit"),
    ],
)
def test_a_pin_commit_is_told_by_its_line(
    script: ModuleType, line: str, pinned: bool
) -> None:
    assert bool(script.PINS.search(f"Started\n{line}Finished\n")) == pinned


@pytest.mark.parametrize("lacks", ["a tracker", "its console", "part of it"])
def test_a_build_that_is_not_read_leaves_the_roll_to_end_the_check(
    stage: Stage, script: ModuleType, check: Callable[..., int], lacks: str
) -> None:
    def breaks_off(_: str) -> bool:
        raise http.client.IncompleteRead(b"")

    stage.play(*ROLL)
    stage.held = lacks == "its console"
    if lacks == "part of it":
        vars(script).update(_wrote_pins=breaks_off)
    tracker = ["none"] if lacks == "a tracker" else stage.tracker(0, "SUCCESS")

    assert check(tracker) == 0


def test_a_push_that_leaves_main_alone_follows_no_build(
    stage: Stage, check: Callable[..., int]
) -> None:
    stage.play(*ROLL)

    assert check(stage.tracker(1, "FAILURE"), push=["true"]) == 0

    assert not stage.tracked.exists()


class TestARead:
    def test_is_good_with_its_own_urls_status_alone(
        self, stage: Stage, check: Callable[..., int]
    ) -> None:
        stage.play(Step(SERVING, SWAPPED), Step(SERVING))

        assert check(stage.tracker(1, "FAILURE")) == 7

    def test_follows_no_redirect(self, script: ModuleType) -> None:
        def moved(_: Any, start_response: Any) -> list[bytes]:
            start_response("302 FOUND", [("Location", "http://127.0.0.1:1/")])
            return []

        with closing(Serving(moved)) as served:
            assert script._status(served.url) == "302"

    def test_that_no_answer_comes_to_ends(self, script: ModuleType) -> None:
        vars(script).update(PROBE_TIMEOUT=0.1)
        with socket.create_server(("127.0.0.1", 0)) as silent:
            url = f"http://127.0.0.1:{silent.getsockname()[1]}/"

            assert script._status(url) == "000"

    def test_counts_by_when_it_began(self, stage: Stage, script: ModuleType) -> None:
        def at(second: int) -> datetime:
            return _at("11:50:00") + timedelta(seconds=second)

        ui, api = script.PROBES
        answers = [
            script.Read(at(began), at(ended), status, url)
            for began, ended, status, url in [
                (9, 11, "000", ui),
                (12, 17, "000", ui),
                (13, 14, "502", api),
                (19, 21, "200", ui),
                (22, 23, "502", ui),
                (30, 31, "200", ui),
                (40, 42, "401", api),
                (43, 44, "401", api),
            ]
        ]
        stage.out.mkdir()
        vars(script).update(OUT=stage.out)
        probes = script.Probes()
        probes.answers = answers

        reads = probes.against(opened=at(10), gone=at(20))

        assert reads.outside == answers[:1]
        assert (reads.back, reads.down) == (at(42), 30)

        vars(script).update(_status=lambda _: probes.stop.set() or _now())
        probes._read(ui)

        assert probes.answers[-1].began <= probes.answers[-1].status


class TestAListing:
    def test_counts_from_when_it_was_asked_for_until_it_was_answered(
        self, script: ModuleType
    ) -> None:
        listings: list[str | None] = [SERVING, READY, None, STARTING]
        asked = []

        def pods() -> list[Any]:
            asked.append(_now())
            listing = listings.pop(0)
            if listing is None:
                raise subprocess.TimeoutExpired("cexec", 30)
            return [script._pod(listing)]

        vars(script).update(_pods=pods)
        roll = script.Roll("pilot-old", "5d8f", {"pilot-old"}, standing=None)
        log = io.StringIO()
        while listings:
            script._list(roll, log)

        assert roll.opened == roll.standing <= asked[0]
        assert asked[1] <= roll.gone <= asked[2]
        assert roll.ready

    def test_asks_for_the_columns_a_pod_is_read_from(self, script: ModuleType) -> None:
        assert " ".join(script.LIST_PODS) == (
            "cexec iac kubectl -n pilot-dev get pods"
            " -l app.kubernetes.io/name=pilot --no-headers --request-timeout=10s"
            " -o custom-columns=NAME:.metadata.name,PHASE:.status.phase,"
            "CONTAINERS:.status.containerStatuses[*].ready,"
            'READY:.status.conditions[?(@.type=="Ready")].status,'
            "DELETION:.metadata.deletionTimestamp,"
            "GRACE:.metadata.deletionGracePeriodSeconds,"
            "TEMPLATE:.metadata.labels.pod-template-hash"
        )

    @pytest.mark.parametrize(
        ("columns", "ready", "since"),
        [
            ("Pending <none> <none> <none> <none>", False, None),
            ("Pending false,false,false False <none> <none>", False, None),
            ("Running true,false,true False <none> <none>", False, None),
            ("Running true,true,true True <none> <none>", True, None),
            ("Running true,true,true True 2026-12-23T11:51:19Z 70", False, "11:50:09"),
            ("Failed <none> False <none> <none>", False, None),
        ],
        ids=["new", "starting", "not ready", "ready", "terminating", "evicted"],
    )
    def test_tells_each_state_of_a_pod(
        self, script: ModuleType, columns: str, ready: bool, since: str | None
    ) -> None:
        name, phase = "pilot-5d8f-x7k2p", columns.split()[0]
        line = "   ".join([name, *columns.split(), "5d8f"])

        assert script._pod(line) == script.Pod(
            line, name, phase, ready, since and _at(since), "5d8f"
        )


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
        self, stage: Stage, script: ModuleType, check: Callable[..., int]
    ) -> None:
        vars(script).update(LIST_PODS=["sleep", str(NEVER)], LIST_LIMIT=0.1)
        began = time.monotonic()

        assert check() == 4

        assert time.monotonic() - began < NEVER
        assert git(stage.origin, "rev-parse", "main") != stage.pushed

    @pytest.mark.parametrize("hangs", ["", "/api/auth/self"], ids=["both", "one"])
    def test_the_sites_first_read_is_no_check(
        self,
        stage: Stage,
        script: ModuleType,
        check: Callable[..., int],
        monkeypatch: pytest.MonkeyPatch,
        hangs: str,
    ) -> None:
        read = script.Probes._read
        monkeypatch.setattr(
            script.Probes, "_read", lambda *a: a[1].endswith(hangs) or read(*a)
        )
        vars(script).update(MEASURING_WITHIN=0.5)

        assert check() == 4

        assert git(stage.origin, "rev-parse", "main") != stage.pushed

    def test_the_push_is_one_that_failed(
        self, script: ModuleType, check: Callable[..., int]
    ) -> None:
        vars(script).update(LIMIT=4)

        assert check(push=["sleep", str(NEVER)]) == 5


def test_a_failed_push_ends_the_check(check: Callable[..., int]) -> None:
    assert check(push=["false"]) == 5


def test_a_listing_that_fails_during_the_watch_is_asked_again(
    stage: Stage, check: Callable[..., int]
) -> None:
    stage.play(Step(SERVING), Step(None), *ROLL[1:])

    assert check() == 0


def test_a_check_that_breaks_has_an_exit_that_no_roll_has(
    stage: Stage, check: Callable[..., int], capsys: pytest.CaptureFixture[str]
) -> None:
    stage.play(Step(SERVING), Step("No pods, but words\n"))

    assert check() == 14

    assert "Traceback" in capsys.readouterr().err


def test_the_limits_that_decide_an_exit(script: ModuleType) -> None:
    minute = 60
    the_drain, a_start = 55, minute
    argo_sees, argo_rolls = 2 * minute, 10 * minute
    jenkinsfile = (ROOT / "Jenkinsfile").read_text()
    [a_build] = re.findall(r"timeout\(time: (\d+), unit: 'MINUTES'\)", jenkinsfile)

    assert script.SERVES == timedelta(seconds=15)
    assert script.CLOCKS == timedelta(seconds=2)
    assert the_drain + a_start < script.GAP_LIMIT == 2 * minute
    assert script.BACK_WITHIN == argo_rolls
    assert script.SETTLE == 15
    assert script.APPEARS_WITHIN == 2 * minute
    assert script.BUILD_LONGEST == int(a_build) * minute == 60 * minute
    assert argo_sees + argo_rolls + script.SETTLE < script.ROLL_WINDOW == 15 * minute
    assert script.WINDOW == (2 + 2 * 60 + 15) * minute
    assert (script.PROBE_INTERVAL, script.CONSOLE_TIMEOUT) == (0.5, 30)


def test_what_it_reads_and_follows_and_for_how_long(
    script: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert script.PROBES == {
        "https://pilot-dev.home/": 200,
        "https://pilot-dev.home/api/auth/self": 401,
    }
    assert " ".join(script.TRACK_BUILD) == (
        "track_build.py PilotApp/Build-Main --appear-timeout 120"
        f" --no-wait-downstream --no-follow-argocd --log-dir {script.OUT}"
    )
    vars(script).update(_check=lambda _, timeout: timeout)
    assert run(script, monkeypatch, "--", "true") == script.WINDOW


@pytest.mark.parametrize(
    ("opened", "ready", "back", "over"),
    [
        pytest.param(None, False, None, False, id="with no gap"),
        pytest.param(60, True, 16, True, id="once the site settled"),
        pytest.param(60, True, 10, False, id="while it settles"),
        pytest.param(700, True, 10, False, id="even late"),
        pytest.param(60, False, 16, False, id="before a pod was listed ready"),
        pytest.param(590, True, None, False, id="while the site is not back"),
        pytest.param(601, True, None, True, id="or had its time"),
    ],
)
def test_a_gap_is_watched_until_the_site_settled_or_had_its_time(
    script: ModuleType, opened: int | None, ready: bool, back: int | None, over: bool
) -> None:
    def ago(seconds: int | None) -> datetime | None:
        return None if seconds is None else _now() - timedelta(seconds=seconds)

    roll = script.Roll("pilot-old", "5d8f", set(), _now(), ago(opened), ready=ready)
    returns = {} if back is None else dict.fromkeys(script.PROBES, ago(back))

    assert roll.over(script.Reads(returns=returns)) == over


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
