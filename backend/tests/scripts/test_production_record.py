"""Production's pod and images recorded before a push and compared after it
(`scripts/production-record.py`), the wait for a promotion's roll among them. The
cluster is a command of the test's own that answers one listing after another."""

import json
from collections.abc import Callable
from pathlib import Path

import pytest

from tests.scripts.support import Command, load, run, says

NEVER = 30
"""Seconds a wait may take where the test expects it to end by itself."""


def _pods(*names: str, build: int = 7, leaving: str = "") -> str:
    """A listing as kubectl gives it, of pods that run a build's two images;
    `leaving` is one that is terminating."""
    pods = [
        {
            "metadata": {"name": name}
            | (
                {"deletionTimestamp": "2026-12-23T11:51:19Z"} if name == leaving else {}
            ),
            "spec": {
                "containers": [
                    {"name": image, "image": f"registry.invalid/{image}:{build}"}
                    for image in ("pilot", "pilot-ui")
                ]
            },
        }
        for name in names
    ]
    return says(json.dumps({"items": pods}))


def _line(name: str, build: int = 7) -> str:
    images = [f"registry.invalid/{image}:{build}" for image in ("pilot", "pilot-ui")]
    return f"{' '.join([name, *images])}\n"


NO_ANSWER = says("", 1)

Record = Callable[..., int]


@pytest.fixture
def kubectl(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Command:
    return Command(tmp_path, "cexec", monkeypatch)


@pytest.fixture
def record(tmp_path: Path, kubectl: Command, monkeypatch: pytest.MonkeyPatch) -> Record:
    """The script's exit, with the listings it gets in turn, the last one ever
    after."""
    script = load("production-record", monkeypatch)
    monkeypatch.setattr(script, "__file__", str(tmp_path / "scripts" / "record.py"))
    monkeypatch.setattr(script, "LIST_INTERVAL", 0)
    monkeypatch.setenv("DEV_DELIVERY_DIR", str(tmp_path / "delivery"))

    def record(*arguments: str, listings: list[str], wait: int = NEVER) -> int:
        monkeypatch.setattr(script, "ROLL_WAIT", wait)
        kubectl.answers("-n pilot-prd get pods", *listings)
        return run(script, monkeypatch, *arguments)

    return record


class TestARecord:
    def test_is_the_pods_name_and_images_in_the_file_it_names(
        self, tmp_path: Path, record: Record, capsys: pytest.CaptureFixture[str]
    ) -> None:
        assert record(listings=[_pods("pilot-old")]) == 0

        file = tmp_path / "delivery" / "production"
        assert file.read_text() == _line("pilot-old")
        printed = capsys.readouterr().out
        assert str(file) in printed
        assert _line("pilot-old") in printed

    def test_is_in_the_checkout_with_no_folder_of_the_drivers(
        self, tmp_path: Path, record: Record, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.delenv("DEV_DELIVERY_DIR")

        assert record(listings=[_pods("pilot-old")]) == 0

        file = tmp_path / "tmp" / "delivery" / "production"
        assert file.read_text() == _line("pilot-old")

    @pytest.mark.parametrize(
        "before",
        [
            pytest.param(
                _pods("pilot-old", leaving="pilot-old"), id="the old pod terminates"
            ),
            pytest.param(_pods(), id="no pod is there"),
            pytest.param(_pods("pilot-old", "pilot-new"), id="two are"),
            pytest.param(NO_ANSWER, id="the listing fails"),
        ],
    )
    def test_waits_for_one_pod_that_stays(
        self, tmp_path: Path, kubectl: Command, record: Record, before: str
    ) -> None:
        assert record(listings=[before, before, _pods("pilot-new", build=8)]) == 0

        recorded = (tmp_path / "delivery" / "production").read_text()
        assert recorded == _line("pilot-new", build=8)
        assert len(kubectl.calls()) == 3

    @pytest.mark.parametrize(
        ("listing", "recorded"),
        [
            pytest.param(_pods(), "", id="no pod"),
            pytest.param(
                _pods("pilot-old", "pilot-new"),
                _line("pilot-new") + _line("pilot-old"),
                id="two pods",
            ),
            pytest.param(
                _pods("pilot-old", leaving="pilot-old"),
                _line("pilot-old"),
                id="one that terminates",
            ),
        ],
    )
    def test_takes_what_is_there_once_the_wait_is_over(
        self, tmp_path: Path, record: Record, listing: str, recorded: str
    ) -> None:
        assert record(listings=[listing], wait=0) == 0

        assert (tmp_path / "delivery" / "production").read_text() == recorded

    def test_is_not_written_where_no_listing_ever_answers(
        self, tmp_path: Path, record: Record
    ) -> None:
        assert record(listings=[NO_ANSWER], wait=0) == 2

        assert not (tmp_path / "delivery" / "production").exists()


class TestAComparison:
    @pytest.fixture
    def recorded(self, tmp_path: Path) -> str:
        file = tmp_path / "recorded"
        file.write_text(_line("pilot-old"))
        return str(file)

    def test_with_the_same_pod_and_images_is_0(
        self, record: Record, recorded: str
    ) -> None:
        assert record("--compare", recorded, listings=[_pods("pilot-old")]) == 0

    @pytest.mark.parametrize(
        ("name", "build"),
        [
            pytest.param("pilot-new", 7, id="another pod"),
            pytest.param("pilot-old", 8, id="another image"),
        ],
    )
    def test_with_a_change_is_1_and_prints_both(
        self,
        record: Record,
        recorded: str,
        capsys: pytest.CaptureFixture[str],
        name: str,
        build: int,
    ) -> None:
        now = _pods(name, build=build)

        assert record("--compare", recorded, listings=[now]) == 1

        both = f"was:\n{_line('pilot-old')}and is:\n{_line(name, build)}"
        assert both in capsys.readouterr().out

    def test_with_no_record_is_2(self, tmp_path: Path, record: Record) -> None:
        gone = str(tmp_path / "gone")

        assert record("--compare", gone, listings=[_pods("pilot-old")]) == 2

    @pytest.mark.parametrize(
        "listing",
        [
            pytest.param(NO_ANSWER, id="an error"),
            pytest.param(says("Unable to connect\n"), id="no JSON"),
        ],
    )
    def test_where_no_listing_ever_answers_is_2(
        self, record: Record, recorded: str, listing: str
    ) -> None:
        assert record("--compare", recorded, listings=[listing], wait=0) == 2


@pytest.mark.parametrize("arguments", [["--compare"], ["production"]])
def test_arguments_it_does_not_know_record_nothing(
    tmp_path: Path, record: Record, arguments: list[str]
) -> None:
    assert record(*arguments, listings=[_pods("pilot-old")]) == 2

    assert not (tmp_path / "delivery").exists()
