"""Production's pod and images recorded before a push and compared after it
(`scripts/production-record.py`): the wait for a promotion's roll, and what a
change of either is, a promotion's among them. The cluster is a command of the
test's own that answers one listing after another, and PilotDeploy a clone with
an origin beside."""

import json
import time
from collections.abc import Callable
from pathlib import Path

import pytest

from tests.scripts.support import Command, Repo, ends, git, load, run, says

NEVER = 30
"""Seconds a wait may take where the test expects it to end by itself, and that a
command takes which hangs."""

PODS = "iac kubectl -n pilot-prd get pods -l app.kubernetes.io/name=pilot"
PRD_VALUES = "config/prd/values.yaml"


def _images(build: int) -> list[str]:
    """What the backend's, the MCP server's and the UI's containers run."""
    backend, ui = (
        f"registry:5000/{image}:prd-{build}" for image in ("pilot", "pilot-ui")
    )
    return [backend, backend, ui]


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
    return f"stage: prd\nimages:\n{pins}  collector: ':prd-{build}'\n"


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


def _promote(deploy: Repo, tmp_path: Path, values: str) -> None:
    """Moves `prd` on origin alone, as the promotion job does, whose clone is not
    this one."""
    job = tmp_path / "job"
    git(tmp_path, "clone", "--quiet", "-b", "prd", str(deploy.origin), str(job))
    (job / PRD_VALUES).write_text(values)
    git(job, "commit", "--quiet", "--all", "-m", "Pins")
    git(job, "push", "--quiet", "origin", "prd")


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
    def test_is_the_pods_name_and_images_in_the_file_it_names(
        self, tmp_path: Path, record: Record, capsys: pytest.CaptureFixture[str]
    ) -> None:
        assert record(listings=[_pods(OLD)]) == 0

        file = tmp_path / "delivery" / "production"
        assert file.read_text() == _line("pilot-old")
        printed = capsys.readouterr().out
        assert str(file) in printed
        assert _line("pilot-old") in printed

    def test_is_in_the_checkout_with_no_folder_of_the_drivers(
        self, tmp_path: Path, record: Record, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.delenv("DEV_DELIVERY_DIR")

        assert record(listings=[_pods(OLD)]) == 0

        file = tmp_path / "PilotApp" / "tmp" / "delivery" / "production"
        assert file.read_text() == _line("pilot-old")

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

        recorded = (tmp_path / "delivery" / "production").read_text()
        assert recorded == _line("pilot-new", build=8)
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

        assert (tmp_path / "delivery" / "production").read_text() == _line("pilot-old")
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

        assert (tmp_path / "delivery" / "production").read_text() == recorded

    @pytest.mark.parametrize(
        "listing",
        [
            pytest.param(NO_ANSWER, id="an error"),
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
    def recorded(self, tmp_path: Path) -> str:
        file = tmp_path / "recorded"
        file.write_text(_line("pilot-old"))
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

    def test_with_the_images_a_promotion_pinned_meanwhile_is_0_and_says_so(
        self,
        tmp_path: Path,
        deploy: Repo,
        record: Record,
        recorded: str,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        _promote(deploy, tmp_path, _values(8))
        now = _pods(_pod("pilot-new", build=8))

        assert record("--compare", recorded, listings=[now]) == 0

        printed = capsys.readouterr().out
        assert "promoted" in printed
        assert "registry:5000/pilot-ui:prd-8, registry:5000/pilot:prd-8" in printed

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
        tmp_path: Path,
        deploy: Repo,
        record: Record,
        recorded: str,
        capsys: pytest.CaptureFixture[str],
        pinned: str,
        now: list[dict[str, object]],
        runs: str,
    ) -> None:
        if pinned != _values(7):
            _promote(deploy, tmp_path, pinned)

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
        self, tmp_path: Path, deploy: Repo, record: Record, recorded: str
    ) -> None:
        _promote(deploy, tmp_path, "stage: prd\n")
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
        record("--compare", recorded, listings=[_pods(_pod("pilot-new"))])

        assert Path(recorded).read_text() == _line("pilot-old")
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

    def test_is_above_a_rolls_and_under_what_a_check_has(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        script = load("production-record", monkeypatch)
        argo_rolls, a_check = 600, 900

        assert script.ROLL_WAIT > argo_rolls
        assert script.ROLL_WAIT + script.LIST_INTERVAL + script.LIST_LIMIT < a_check


class TestAsAProcess:
    @pytest.fixture(autouse=True)
    def alone(
        self, tmp_path: Path, record: Record, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """With a `git` of the test's own, since the script's clone of
        PilotDeploy is the one beside this checkout."""
        fetched = Command(tmp_path, "git", monkeypatch)
        fetched.answers("fetch", "exit 0")
        fetched.answers(f"show origin/prd:{PRD_VALUES}", says(_values(7)))

    def test_it_ends_with_its_verdict(self, tmp_path: Path, kubectl: Command) -> None:
        kubectl.answers(PODS, _pods(OLD))
        recorded = str(tmp_path / "delivery" / "production")

        assert ends("production-record").returncode == 0
        assert ends("production-record", "--compare", recorded).returncode == 0

        kubectl.answers(PODS, _pods(_pod("pilot-new", build=8)))
        assert ends("production-record", "--compare", recorded).returncode == 1
