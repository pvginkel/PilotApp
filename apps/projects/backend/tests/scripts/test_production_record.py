"""Production's pod and images recorded before a push and compared after it
(`scripts/production-record.py`): the wait for a promotion's roll, and what a
change of either is, a promotion's and a hand's among them. The cluster is a
command of the test's own that answers one listing after another, and PilotDeploy
a clone with an origin beside."""

import json
import sys
import time
from collections.abc import Callable
from pathlib import Path

import pytest

from tests.scripts.support import Command, Repo, ends, git, load, run, says

NEVER = 30
"""Seconds a wait may take where the test expects it to end by itself, and that a
command takes which hangs."""

PODS = (
    "iac kubectl -n pilot-prd get pods -l app.kubernetes.io/name=pilot"
    " --request-timeout=10s -o json"
)
PRD_VALUES = "config/prd/values.yaml"


def _images(build: int) -> list[str]:
    """What the backend's, the MCP server's, the UI's and the editors' proxy's
    containers run."""
    backend, ui, editors = (
        f"registry:5000/{image}:prd-{build}"
        for image in ("pilot", "pilot-ui", "pilot-codeproxy")
    )
    return [backend, backend, ui, editors]


def _pod(
    name: str, build: int = 7, phase: str = "Running", leaving: bool = False
) -> dict[str, object]:
    deleted = {"deletionTimestamp": "2026-12-23T11:51:19Z"} if leaving else {}
    return {
        "metadata": {"name": name} | deleted,
        "spec": {"containers": [{"image": image} for image in _images(build)]},
        "status": {"phase": phase},
    }


def _pods(*pods: dict[str, object]) -> str:
    """A listing as kubectl gives it."""
    return says(json.dumps({"items": pods}))


def _line(name: str, build: int = 7) -> str:
    return f"{' '.join([name, *_images(build)])}\n"


def _values(build: int, ui: int | None = None) -> str:
    """Production's values, as a build's pins and a promotion have them."""
    pins = f"  pilot: ':prd-{build}'\n  pilotUI: ':prd-{ui or build}'\n"
    others = f"  collector: ':prd-{build}'\n  codeproxy: ':prd-{build}'\n"
    return f"stage: prd\nimages:\n{pins}{others}  glue: ':1'\n"


OLD = _pod("pilot-old")
EVICTED = _pod("pilot-evicted", build=6, phase="Failed")
LEAVING = _pod("pilot-old", leaving=True)
NO_ANSWER = says("", 1)

Record = Callable[..., int]


@pytest.fixture
def kubectl(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Command:
    return Command(tmp_path, "cexec", monkeypatch)


@pytest.fixture
def deploy(tmp_path: Path) -> Repo:
    """PilotDeploy, whose `prd` on origin runs build 7."""
    deploy = Repo(tmp_path, "PilotDeploy", {PRD_VALUES: _values(7)})
    git(deploy.root, "push", "--quiet", "origin", "main:prd")
    return deploy


def _move(deploy: Repo, values: str, tag: str | None = None) -> str:
    """Moves `prd` on origin alone, to a commit with these values, and tags it
    where a tag is named, as the promotion job does; the line of a record then."""
    job = deploy.root.with_name("job")
    if not job.exists():
        git(job.parent, "clone", "--quiet", "-b", "prd", str(deploy.origin), str(job))
    (job / PRD_VALUES).write_text(values)
    git(job, "commit", "--quiet", "--all", "-m", "Pins")
    git(job, "push", "--quiet", "origin", "prd")
    if tag:
        git(job, "tag", "-a", tag, "-m", f"{tag}: promoted to prd")
        git(job, "push", "--quiet", "origin", tag)
    return _prd(deploy, tag if tag and tag.startswith("release-") else BY_HAND)


BY_HAND = "no release, committed by Ada"


def _prd(deploy: Repo, by: str = BY_HAND) -> str:
    """The line of a record on `prd` as it is on origin."""
    return f"# PilotDeploy's prd: {git(deploy.origin, 'rev-parse', 'prd')}, {by}\n"


def _recorded_pods(tmp_path: Path) -> str:
    """The record's lines before the one on `prd`."""
    recorded = (tmp_path / "delivery" / "production").read_text()
    return recorded.partition("#")[0]


@pytest.fixture
def record(
    tmp_path: Path, kubectl: Command, deploy: Repo, monkeypatch: pytest.MonkeyPatch
) -> Record:
    """The script's exit, with the listings it gets in turn, the last one ever
    after."""
    script = load("production-record", monkeypatch)
    monkeypatch.setattr(script, "ROOT", tmp_path / "PilotApp")
    monkeypatch.setattr(script, "LIST_INTERVAL", 0)
    monkeypatch.setenv("DEV_DELIVERY_DIR", str(tmp_path / "delivery"))

    def record(*arguments: str, listings: list[str], wait: int = NEVER) -> int:
        monkeypatch.setattr(script, "ROLL_WAIT", wait)
        kubectl.answers(PODS, *listings)
        return run(script, monkeypatch, *arguments)

    return record


class TestARecord:
    @pytest.mark.parametrize("release", [None, "release-82"])
    def test_is_the_pods_name_and_images_and_prds_commit_in_the_file_it_names(
        self,
        tmp_path: Path,
        deploy: Repo,
        record: Record,
        capsys: pytest.CaptureFixture[str],
        release: str | None,
    ) -> None:
        prd = _move(deploy, _values(8), release)

        assert record(listings=[_pods(OLD)]) == 0

        file = tmp_path / "delivery" / "production"
        assert file.read_text() == _line("pilot-old") + prd
        printed = capsys.readouterr().out
        assert str(file) in printed
        assert _line("pilot-old") + prd in printed

    @pytest.mark.parametrize("gone", ["origin", "PilotDeploy"])
    def test_is_of_the_pods_alone_where_prd_cannot_be_asked(
        self,
        tmp_path: Path,
        deploy: Repo,
        record: Record,
        capsys: pytest.CaptureFixture[str],
        gone: str,
    ) -> None:
        (tmp_path / gone).rename(tmp_path / "elsewhere")

        assert record(listings=[_pods(OLD)]) == 0

        file = tmp_path / "delivery" / "production"
        assert file.read_text() == _line("pilot-old")
        assert "PilotDeploy's prd was not read" in capsys.readouterr().out

    @pytest.mark.parametrize("error", [FileNotFoundError, ValueError])
    def test_is_of_the_pods_alone_whatever_git_does(
        self,
        tmp_path: Path,
        record: Record,
        monkeypatch: pytest.MonkeyPatch,
        error: type[Exception],
    ) -> None:
        def breaks(*_: str) -> str:
            raise error

        monkeypatch.setattr(sys.modules["production_record"], "_git", breaks)

        assert record(listings=[_pods(OLD)]) == 0

        recorded = (tmp_path / "delivery" / "production").read_text()
        assert recorded == _line("pilot-old")

    def test_is_in_the_checkout_with_no_folder_of_the_drivers(
        self, tmp_path: Path, record: Record, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.delenv("DEV_DELIVERY_DIR")

        assert record(listings=[_pods(OLD)]) == 0

        file = tmp_path / "PilotApp" / "tmp" / "delivery" / "production"
        assert file.read_text().startswith(_line("pilot-old"))

    @pytest.mark.parametrize(
        "before",
        [
            pytest.param(_pods(LEAVING), id="the old pod terminates"),
            pytest.param(_pods(), id="no pod is there"),
            pytest.param(_pods(OLD, _pod("pilot-new")), id="two are"),
            pytest.param(NO_ANSWER, id="the listing fails"),
            pytest.param(says("Unable to connect\n"), id="it is no JSON"),
        ],
    )
    def test_waits_for_one_pod_that_stays(
        self, tmp_path: Path, kubectl: Command, record: Record, before: str
    ) -> None:
        listings = [before, before, _pods(_pod("pilot-new", build=8))]

        assert record(listings=listings) == 0

        assert _recorded_pods(tmp_path) == _line("pilot-new", build=8)
        assert len(kubectl.calls()) == 3

    @pytest.mark.parametrize(
        "beside",
        [
            pytest.param(EVICTED, id="an evicted one"),
            pytest.param(_pod("pilot-done", phase="Succeeded"), id="a completed one"),
            pytest.param(_pod("pilot-stuck", leaving=True), id="one that never ends"),
        ],
    )
    def test_is_of_the_pod_that_stays_at_once(
        self,
        tmp_path: Path,
        kubectl: Command,
        record: Record,
        beside: dict[str, object],
    ) -> None:
        assert record(listings=[_pods(beside, OLD)]) == 0

        assert _recorded_pods(tmp_path) == _line("pilot-old")
        assert len(kubectl.calls()) == 1

    @pytest.mark.parametrize(
        ("listing", "recorded"),
        [
            pytest.param(_pods(EVICTED), "", id="no pod"),
            pytest.param(
                _pods(OLD, _pod("pilot-new")),
                _line("pilot-new") + _line("pilot-old"),
                id="two pods",
            ),
            pytest.param(_pods(LEAVING), _line("pilot-old"), id="one that terminates"),
        ],
    )
    def test_takes_what_is_there_once_the_wait_is_over(
        self, tmp_path: Path, record: Record, listing: str, recorded: str
    ) -> None:
        assert record(listings=[listing], wait=0) == 0

        assert _recorded_pods(tmp_path) == recorded

    @pytest.mark.parametrize(
        "listing",
        [
            pytest.param(NO_ANSWER, id="an error"),
            pytest.param(says('{"items": []}', 1), id="an error, and a list"),
            pytest.param(says("Unable to connect\n"), id="no JSON"),
            pytest.param(says('{"items": [{}]}'), id="no pod as pods are"),
        ],
    )
    def test_is_not_written_where_no_listing_ever_answers(
        self, tmp_path: Path, record: Record, listing: str
    ) -> None:
        assert record(listings=[listing], wait=0) == 2

        assert not (tmp_path / "delivery" / "production").exists()


class TestAComparison:
    @pytest.fixture
    def recorded(self, tmp_path: Path, deploy: Repo) -> str:
        file = tmp_path / "recorded"
        file.write_text(_line("pilot-old") + _prd(deploy))
        return str(file)

    def test_with_the_same_pod_and_images_is_0(
        self, record: Record, recorded: str, capsys: pytest.CaptureFixture[str]
    ) -> None:
        assert record("--compare", recorded, listings=[_pods(OLD)]) == 0

        assert "pilot-prd is as it was" in capsys.readouterr().out

    def test_with_the_same_images_in_a_pod_started_anew_is_0_and_says_so(
        self, record: Record, recorded: str, capsys: pytest.CaptureFixture[str]
    ) -> None:
        now = _pods(_pod("pilot-new"))

        assert record("--compare", recorded, listings=[now]) == 0

        printed = capsys.readouterr().out
        assert "started anew" in printed
        assert _line("pilot-old") in printed
        assert _line("pilot-new") in printed

    @pytest.mark.parametrize(
        ("release", "end", "said"),
        [
            pytest.param("release-82", 0, "the operator promoted", id="promotion"),
            pytest.param(None, 1, "no release records prd's commit", id="hand"),
            pytest.param("mine", 1, "no release records prd's commit", id="its tag"),
        ],
    )
    @pytest.mark.parametrize("build", [8, 6], ids=["on", "back"])
    @pytest.mark.parametrize("older", [False, True], ids=["", "with no line on prd"])
    def test_with_images_prd_pins_is_0_for_a_promotions_alone(
        self,
        deploy: Repo,
        record: Record,
        recorded: str,
        capsys: pytest.CaptureFixture[str],
        release: str | None,
        end: int,
        said: str,
        build: int,
        older: bool,
    ) -> None:
        if older:
            Path(recorded).write_text(_line("pilot-old"))
        prd = _move(deploy, _values(build), release)
        now = _pods(_pod("pilot-new", build))

        assert record("--compare", recorded, listings=[now]) == end

        printed = capsys.readouterr().out
        assert said in printed
        assert prd.removeprefix("# ") in printed
        pins = f"registry:5000/pilot-ui:prd-{build}, registry:5000/pilot:prd-{build}"
        assert pins in printed

    @pytest.mark.parametrize("pin", ["", "  codeproxy: ''\n"], ids=["no", "an empty"])
    def test_with_a_rollback_to_a_release_that_has_no_editors_proxy_is_0(
        self, deploy: Repo, record: Record, recorded: str, pin: str
    ) -> None:
        _move(
            deploy,
            _values(6).replace("  codeproxy: ':prd-6'\n", pin),
            "release-82",
        )
        now = _pod("pilot-new", build=6)
        now["spec"] = {"containers": [{"image": image} for image in _images(6)[:-1]]}

        assert record("--compare", recorded, listings=[_pods(now)]) == 0

    @pytest.mark.parametrize(
        ("release", "end"),
        [
            pytest.param("release-82", 0, id="promotion"),
            pytest.param(None, 1, id="hand"),
        ],
    )
    @pytest.mark.parametrize("name", ["pilot-old", "pilot-new"])
    def test_with_the_same_images_says_who_moved_prd(
        self,
        deploy: Repo,
        record: Record,
        recorded: str,
        capsys: pytest.CaptureFixture[str],
        release: str | None,
        end: int,
        name: str,
    ) -> None:
        was = _prd(deploy).removeprefix("# PilotDeploy's prd: ")
        prd = _move(deploy, f"{_values(7)}work: {{parallelismMax: 60}}\n", release)

        assert record("--compare", recorded, listings=[_pods(_pod(name))]) == end

        printed = capsys.readouterr().out
        assert f"moved from {was}" in printed
        assert prd.removeprefix("# ") in printed

    def test_with_a_record_that_does_not_say_where_prd_was_goes_by_the_images(
        self, deploy: Repo, record: Record, recorded: str
    ) -> None:
        Path(recorded).write_text(_line("pilot-old"))
        _move(deploy, f"{_values(7)}work: {{parallelismMax: 60}}\n")

        assert record("--compare", recorded, listings=[_pods(OLD)]) == 0

    def test_knows_a_release_whose_tag_comes_while_the_pod_rolls(
        self, tmp_path: Path, deploy: Repo, record: Record
    ) -> None:
        _move(deploy, _values(8))
        assert record(listings=[_pods(OLD)]) == 0
        tags = f"git -C {deploy.origin} tag release-82 prd"
        now = f"{tags}; {_pods(_pod('pilot-new', build=8))}"
        recorded = str(tmp_path / "delivery" / "production")

        assert record("--compare", recorded, listings=[now]) == 0

    @pytest.mark.parametrize(
        ("pinned", "now", "runs"),
        [
            pytest.param(
                _values(7), [_pod("pilot-new", 8)], _line("pilot-new", 8), id="none"
            ),
            pytest.param(
                _values(9), [_pod("pilot-new", 8)], _line("pilot-new", 8), id="others"
            ),
            pytest.param(
                _values(8, ui=9),
                [_pod("pilot-new", 8)],
                _line("pilot-new", 8),
                id="one of them",
            ),
            pytest.param(_values(8), [EVICTED], "no pod\n", id="them, and no pod runs"),
        ],
    )
    def test_with_images_no_promotion_pinned_is_1_and_prints_both(
        self,
        deploy: Repo,
        record: Record,
        recorded: str,
        capsys: pytest.CaptureFixture[str],
        pinned: str,
        now: list[dict[str, object]],
        runs: str,
    ) -> None:
        if pinned != _values(7):
            _move(deploy, pinned, "release-82")

        assert record("--compare", recorded, listings=[_pods(*now)], wait=0) == 1

        printed = capsys.readouterr().out
        assert f"was:\n{_line('pilot-old')}" in printed
        assert f"is:\n{runs}" in printed

    @pytest.mark.parametrize("gone", ["origin", "PilotDeploy"])
    def test_whose_pins_cannot_be_asked_is_2_where_it_needs_them_alone(
        self, tmp_path: Path, record: Record, recorded: str, gone: str
    ) -> None:
        (tmp_path / gone).rename(tmp_path / "elsewhere")
        same, other = _pods(_pod("pilot-new")), _pods(_pod("pilot-new", build=8))

        assert record("--compare", recorded, listings=[same]) == 0
        assert record("--compare", recorded, listings=[other]) == 2

    def test_with_values_that_pin_nothing_is_2(
        self, deploy: Repo, record: Record, recorded: str
    ) -> None:
        _move(deploy, "stage: prd\n", "release-82")
        now = _pods(_pod("pilot-new", build=8))

        assert record("--compare", recorded, listings=[now]) == 2

    def test_with_no_record_is_2(self, tmp_path: Path, record: Record) -> None:
        gone = str(tmp_path / "gone")

        assert record("--compare", gone, listings=[_pods(OLD)]) == 2

    def test_where_no_listing_ever_answers_is_2(
        self, record: Record, recorded: str
    ) -> None:
        assert record("--compare", recorded, listings=[NO_ANSWER], wait=0) == 2

    def test_writes_no_record(
        self, tmp_path: Path, record: Record, recorded: str
    ) -> None:
        before = Path(recorded).read_text()

        record("--compare", recorded, listings=[_pods(_pod("pilot-new"))])

        assert Path(recorded).read_text() == before
        assert not (tmp_path / "delivery").exists()


@pytest.mark.parametrize("arguments", [["--compare"], ["production"]])
def test_arguments_it_does_not_know_record_nothing(
    tmp_path: Path, record: Record, arguments: list[str]
) -> None:
    assert record(*arguments, listings=[_pods(OLD)]) == 2

    assert not (tmp_path / "delivery").exists()


class TestItsTime:
    def test_is_not_spent_without_cexec(
        self, tmp_path: Path, record: Record, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("PATH", str(tmp_path / "nothing"))
        began = time.monotonic()

        assert record(listings=[_pods(OLD)]) == 2

        assert time.monotonic() - began < NEVER

    def test_a_listing_that_hangs_is_one_that_failed(
        self, kubectl: Command, record: Record, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        script = load("production-record", monkeypatch)
        monkeypatch.setattr(script, "LIST_LIMIT", 0.5)
        monkeypatch.setattr(script, "ROLL_WAIT", 0)
        kubectl.answers(PODS, f"exec sleep {NEVER}")
        began = time.monotonic()

        assert run(script, monkeypatch) == 2

        assert time.monotonic() - began < NEVER

    def test_is_not_spent_on_a_fetch_that_hangs(
        self,
        tmp_path: Path,
        kubectl: Command,
        record: Record,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        Command(tmp_path, "git", monkeypatch).answers("fetch", f"exec sleep {NEVER}")
        script = load("production-record", monkeypatch)
        monkeypatch.setattr(script, "GIT_LIMIT", 0.5)
        monkeypatch.setenv("DEV_DELIVERY_DIR", str(tmp_path / "delivery"))
        kubectl.answers(PODS, _pods(OLD))
        began = time.monotonic()

        assert run(script, monkeypatch) == 0

        assert time.monotonic() - began < NEVER
        assert _recorded_pods(tmp_path) == _line("pilot-old")

    def test_is_above_a_rolls_and_under_what_a_check_has(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        script = load("production-record", monkeypatch)
        argo_rolls, a_check = 600, 900

        assert script.ROLL_WAIT > argo_rolls
        waits = script.ROLL_WAIT + script.LIST_INTERVAL + 2 * script.LIST_LIMIT
        assert waits + 2 * script.GIT_LIMIT == 845 < a_check


class TestAsAProcess:
    @pytest.fixture(autouse=True)
    def alone(
        self, tmp_path: Path, record: Record, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """With a `git` of the test's own, since the script's clone of
        PilotDeploy is the one beside this checkout."""
        prd = "9ab8d400" * 5
        fetched = Command(tmp_path, "git", monkeypatch)
        fetched.answers("fetch", "exit 0")
        fetched.answers("log", says(f"{prd}\nAda\ntag: release-81\n"))
        fetched.answers(f"show {prd}:{PRD_VALUES}", says(_values(7)))

    def test_it_ends_with_its_verdict(self, tmp_path: Path, kubectl: Command) -> None:
        kubectl.answers(PODS, _pods(OLD))
        recorded = str(tmp_path / "delivery" / "production")

        assert ends("production-record").returncode == 0
        assert ends("production-record", "--compare", recorded).returncode == 0

        kubectl.answers(PODS, _pods(_pod("pilot-new", build=8)))
        assert ends("production-record", "--compare", recorded).returncode == 1
