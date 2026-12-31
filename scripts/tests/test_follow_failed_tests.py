"""The list of a red build's failed tests that `scripts/follow-delivery.py` leaves for
the run loop's driver: it is the whole of what is red, or it is not there."""

import re
from collections.abc import Generator
from pathlib import Path
from typing import Any

import pytest

from scripts.tests.followed import (
    LAMP,
    LAMPS_NAME,
    LEFT_OUT,
    MODEL,
    Build,
    Followed,
    case,
    following,
)
from scripts.tests.pipeline import STAGES
from scripts.tests.support import git, load


@pytest.fixture
def followed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> Generator[Followed]:
    with following(tmp_path, monkeypatch, capsys) as followed:
        yield followed


def _red(*stages: str) -> dict[str, str]:
    return dict.fromkeys(stages, "FAILED")


class TestTheList:
    def test_has_every_suite_by_the_names_a_rerun_takes_sorted_and_once_each(
        self, followed: Followed
    ) -> None:
        unit = "tests.services.test_lamp"
        followed.is_red(
            red=_red(
                "Test backend (1 of 2)",
                "Test backend (2 of 2)",
                "Test frontend",
                "Test frontend-unit",
            ),
            backend=[
                case(f"{unit}.TestLamp.TestWick", "test_burns[a/b.c::d › e-[1]]"),
                case(unit, "test_is_dim", "REGRESSION"),
                case(unit, "test_is_lit"),
                case(unit, "test_is_lit"),
                case(unit, "test_is_out", "PASSED"),
                case(unit, "test_is_blown", "FIXED"),
                case(unit, "test_is_sold", "SKIPPED"),
            ],
            backend_too=[
                case(
                    "packages.pilot-collection.tests.test_package.TestIt", "test_a_file"
                ),
            ],
            frontend=[
                case("shell/lamp.spec.ts", "A lamp › “On › off” › is read, live"),
                case("shell/lamp.spec.ts", "A lamp › is dark", "PASSED"),
            ],
            unit=[
                case("src/lib/lamp.test.ts", "A lamp > “On > off” > is read, dim"),
                case("src/lib/lamp.test.ts", "A lamp > is dark", "PASSED"),
                case("tests/support/lamps.test.ts", "every lamp is counted"),
            ],
        )

        assert followed.follow() == 1

        assert followed.list.read_text().splitlines() == [
            *(
                f"apps/projects/backend/{name}"
                for name in [
                    "packages/pilot-collection/tests/test_package.py::TestIt::test_a_file",
                    "tests/services/test_lamp.py::TestLamp::TestWick"
                    "::test_burns[a/b.c::d › e-[1]]",
                    "tests/services/test_lamp.py::test_is_dim",
                    "tests/services/test_lamp.py::test_is_lit",
                ]
            ),
            *(
                f"apps/projects/frontend/{name}"
                for name in [
                    "src/lib/lamp.test.ts > A lamp > “On > off” > is read, dim",
                    "tests/shell/lamp.spec.ts › A lamp › “On › off” › is read, live",
                    "tests/support/lamps.test.ts > every lamp is counted",
                ]
            ),
        ]

    def test_goes_by_the_files_of_the_commit_that_was_built(
        self, followed: Followed
    ) -> None:
        followed.is_red()
        git(
            followed.app.root,
            "rm",
            "--quiet",
            "apps/projects/backend/tests/services/test_lamp.py",
        )
        followed.app.commit()

        assert followed.follow() == 1

        assert followed.list.read_text() == f"{LAMPS_NAME}\n"

    @pytest.mark.parametrize("clock", ["", "[2026-12-22T19:55:14.021Z] "])
    def test_does_not_mind_a_stage_left_out_after_the_red_one(
        self, followed: Followed, clock: str
    ) -> None:
        followed.is_red(console=f"{clock}{LEFT_OUT}")

        assert followed.follow() == 1

        assert followed.list.read_text() == f"{LAMPS_NAME}\n"

    def test_does_not_mind_a_part_that_the_build_did_not_run(
        self, followed: Followed
    ) -> None:
        left_out = dict.fromkeys(("Test core", "Test sidecar"), "NOT_EXECUTED")
        followed.is_red(red=_red("Test backend (1 of 2)") | left_out)

        assert followed.follow() == 1

        assert followed.list.read_text() == f"{LAMPS_NAME}\n"
        kept = {file.name for file in followed.out.iterdir()}
        assert "pilot-backend-validation.log" in kept
        assert "pilot-core-validation.log" not in kept

    def test_does_not_mind_a_byte_that_is_no_text(self, followed: Followed) -> None:
        followed.is_red(console=f"\udcff\n{LEFT_OUT}", said="\udcff\n1 failed\n")

        assert followed.follow() == 1

        assert followed.list.read_text() == f"{LAMPS_NAME}\n"

    @pytest.mark.parametrize(
        ("what", "reason"),
        [
            pytest.param(
                {"red": _red("Test backend (1 of 2)", "Test sidecar")},
                "Test sidecar is red and lists no tests",
                id="a red stage that is no suite",
            ),
            pytest.param(
                {"red": _red("Test backend (1 of 2)", "Test core")},
                "Test core is red and lists no tests",
                id="Core's suites beside another",
            ),
            pytest.param(
                {"console": ""},
                "Write image pins is red and lists no tests",
                id="a last stage red by itself",
            ),
            pytest.param(
                {"console": f"It printed: {LEFT_OUT}"},
                "Write image pins is red and lists no tests",
                id="one that another's output calls left out",
            ),
            pytest.param(
                {"red": _red("Test backend (1 of 2)", "Test frontend")},
                "Test frontend is red and reported no failed test",
                id="a suite that was killed",
            ),
            pytest.param(
                {"red": _red("Test backend (1 of 2)") | {"Test frontend": "ABORTED"}},
                "Test frontend is red and reported no failed test",
                id="a suite that was aborted",
            ),
            pytest.param(
                {
                    "said": "  1 failed\n  1 error was not a part of any test, see above\n"
                },
                "a suite met an error that belongs to no test",
                id="an error of no test",
            ),
            pytest.param(
                {"said": "  2 errors were not a part of any test, see above\n"},
                "a suite met an error that belongs to no test",
                id="errors of no test",
            ),
            pytest.param(
                {"said": "⎯⎯⎯ Failed Suites 1 ⎯⎯⎯\n"},
                "a suite met an error that belongs to no test",
                id="a unit test file that does not load",
            ),
            pytest.param(
                {"said": "Vitest caught 2 unhandled errors during the test run.\n"},
                "a suite met an error that belongs to no test",
                id="errors of the unit suite's that nothing caught",
            ),
            pytest.param(
                {"backend": [LAMP, case("", "tests.services.test_lamp")]},
                "no test file of the backend's has the case",
                id="a file that does not load",
            ),
            pytest.param(
                {
                    "red": _red("Test frontend"),
                    "frontend": [case("gone.spec.ts", "A lamp › is lit")],
                },
                "no spec has the case",
                id="a spec that is not there",
            ),
            pytest.param(
                {
                    "red": _red("Test frontend-unit"),
                    "unit": [case("src/lib/gone.test.ts", "A lamp > is lit")],
                },
                "no test file of the unit suite's has the case",
                id="a unit test file that is not there",
            ),
            pytest.param({"red": {}}, "no stage of it is red", id="no red stage"),
        ],
    )
    def test_is_not_written_where_it_would_not_be_whole(
        self, followed: Followed, what: dict[str, Any], reason: str
    ) -> None:
        followed.list.write_text("An earlier run's\n")
        followed.is_red(**what)

        assert followed.follow() == 1

        assert not followed.list.exists()
        assert f"no list of #342's failed tests: {reason}" in followed.printed

    def test_is_not_written_where_the_model_is_red_too(
        self, followed: Followed
    ) -> None:
        followed.is_red()
        followed.has(MODEL, Build(51, followed.commit))

        assert followed.follow() == 1

        assert not followed.list.exists()
        reason = "no list of #342's failed tests: AaC/PilotApp is red too"
        assert reason in followed.printed
        assert (followed.out / "pilot-backend-validation.log").exists()

    @pytest.mark.parametrize("model", ["not there", "not answering", "no JSON"])
    def test_is_written_where_the_model_is_not_known_to_be_red(
        self, followed: Followed, model: str
    ) -> None:
        followed.is_red()
        read = "/job/AaC/job/PilotApp/api/json"
        if model == "not there":
            followed.has(MODEL)
        elif model == "not answering":
            followed.jenkins.forgets(read)
        else:
            followed.jenkins.answers[read] = "<html>"

        assert followed.follow() == 1

        assert followed.list.read_text() == f"{LAMPS_NAME}\n"
        assert followed.last_line.endswith("a build is red: PilotApp/Build-Main #342")

    @pytest.mark.parametrize(
        "read", ["wfapi/describe", "consoleText", "testReport/api/json"]
    )
    def test_is_not_written_where_jenkins_does_not_answer(
        self, followed: Followed, read: str
    ) -> None:
        followed.is_red()
        followed.jenkins.forgets(read)

        assert followed.follow() == 1

        assert not followed.list.exists()
        assert "no list of #342's failed tests: HTTP Error 503" in followed.printed


@pytest.mark.parametrize(
    ("stage", "job"),
    [
        ("Test backend (1 of 2)", "pilot-backend-validation"),
        # It lists no tests, so its output alone says what failed.
        ("Test core", "pilot-core-validation"),
    ],
)
def test_a_red_suites_output_is_kept(followed: Followed, stage: str, job: str) -> None:
    followed.is_red(red=_red(stage))

    followed.follow()

    assert [file.name for file in followed.out.iterdir()] == [f"{job}.log"]
    said = (followed.out / f"{job}.log").read_text()
    assert said == f"What {job} said.\n1 failed\n"


def test_every_suite_of_the_build_is_one_it_keeps_the_output_of(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    script = load("follow-delivery", monkeypatch)
    suites = {
        name: job
        for name, stage in STAGES.items()
        if stage.part
        for job in re.findall(
            r"(?:testBackend\(|modernApp\.testSuites\(\n +job: )'([^']+)'", stage.text
        )
    }

    assert suites == script.SUITES
    # Core's suites, the MCP server's, the libraries' and the moves' take no list of
    # tests, so a red one of theirs gives none.
    assert script.SUITES.keys() - script.NAMES.keys() == {
        "Test core",
        "Test mcp",
        "Test pilot-platform",
        "Test pilot-ui",
        "Test pilot-core-frame",
        "Test pilot-agents-ui",
        "Test moves",
    }
