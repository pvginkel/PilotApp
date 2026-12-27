"""Whether a build of `main` skips its work (`scripts/skip-build.py`), judged in
a repository of the test's own: a push does where only docs or environment
configuration changed since the last green build, however many pushes ago; any
other push, and any other build, runs everything. Every stage of the
`Jenkinsfile` after its checkout is skipped with it."""

import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

from scripts.tests.support import GIT_ALONE, ROOT, git

PUSH = "com.cloudbees.jenkins.GitHubPushCause"
PERSON = "hudson.model.Cause$UserIdCause"
"""A person's start of a build, and the version poller's, which starts one with
an account's token."""

GREEN = 325
"""The last green build, of the repository's first commit."""


class Checkout:
    """A build's checkout: the repository, and the script run at its root."""

    def __init__(self, root: Path) -> None:
        self.root = root
        git(root, "init", "--quiet", "-b", "main")
        self.green = self.push(
            "README.md",
            "apps/projects/backend/app.py",
            "apps/projects/backend/notes.md",
        )

    def push(self, *paths: str) -> str:
        """Commit a change of each path; the commit."""
        for path in paths:
            file = self.root / path
            file.parent.mkdir(parents=True, exist_ok=True)
            with file.open("a") as text:
                text.write(f"Another line of {path}.\n")
        return self._commit()

    def move(self, path: str, to: str) -> str:
        (self.root / to).parent.mkdir(parents=True, exist_ok=True)
        (self.root / path).rename(self.root / to)
        return self._commit()

    def _commit(self) -> str:
        git(self.root, "add", "--all")
        git(self.root, "commit", "--quiet", "-m", "A change")
        return git(self.root, "rev-parse", "HEAD")

    def judge(
        self, builds: list[dict[str, Any]], commit: str | None
    ) -> tuple[str, str]:
        """What the script prints for the first of the builds: the line of one
        that skips, and the reason of one that does not."""
        judged = self.root.parent / "builds.json"
        judged.write_text(json.dumps({"commit": commit, "builds": builds}))
        ran = subprocess.run(
            [sys.executable, str(ROOT / "scripts" / "skip-build.py"), str(judged)],
            cwd=self.root,
            capture_output=True,
            check=True,
            text=True,
            env=GIT_ALONE,
        )
        return ran.stdout.strip(), ran.stderr.strip()


@pytest.fixture
def checkout(tmp_path: Path) -> Checkout:
    root = tmp_path / "checkout"
    root.mkdir()
    return Checkout(root)


def _build(number: int, result: str | None, *causes: str) -> dict[str, Any]:
    return {"number": number, "result": result, "causes": list(causes or (PUSH,))}


def _pushed() -> list[dict[str, Any]]:
    """The build of a push, right after the last green one."""
    return [_build(326, None), _build(GREEN, "SUCCESS")]


class TestAPushOfDocsAlone:
    @pytest.mark.parametrize(
        "path",
        [
            "docs/suites.md",
            "apps/projects/docs/timeline.md",
            "docs/architecture/model.yaml",
            "README.md",
            ".kubecoder/config.yaml",
            ".vscode/settings.json",
            "PilotApp.code-workspace",
            ".aiworkflowrc",
        ],
    )
    def test_it_skips_and_says_since_which_green_build(
        self, checkout: Checkout, path: str
    ) -> None:
        checkout.push(path)

        assert checkout.judge(_pushed(), checkout.green) == (
            "Skipped: only docs or environment configuration changed since #325"
            f" ({checkout.green[:10]}), the last green build. This build tested"
            " nothing, built no image and wrote no pin.",
            "",
        )

    @pytest.mark.parametrize("result", ["FAILURE", "NOT_BUILT", "ABORTED"])
    def test_after_a_build_of_docs_that_did_not_end_green_it_skips(
        self, checkout: Checkout, result: str
    ) -> None:
        checkout.push("docs/suites.md")
        checkout.push("README.md")
        builds = [_build(327, None), _build(326, result), _build(GREEN, "SUCCESS")]

        skipped, _ = checkout.judge(builds, checkout.green)

        assert "since #325" in skipped


class TestAnyOtherPath:
    @pytest.mark.parametrize(
        "path",
        [
            "apps/projects/backend/app.py",
            "apps/projects/backend/packages/pilot-dsl/tests/corpus/document.md",
            "apps/projects/frontend/docs/page.md",
            "documents/page.txt",
            "Jenkinsfile",
            "pyproject.toml",
            ".dockerignore",
        ],
    )
    def test_one_among_the_docs_runs_everything(
        self, checkout: Checkout, path: str
    ) -> None:
        checkout.push("docs/suites.md", "apps/projects/docs/timeline.md", path)

        assert checkout.judge(_pushed(), checkout.green) == (
            "",
            f"This build runs everything: {path} changed since #325, the last green"
            " build.",
        )

    def test_a_file_moved_into_the_docs_runs_everything(
        self, checkout: Checkout
    ) -> None:
        checkout.move("apps/projects/backend/notes.md", "docs/notes.md")

        skipped, reason = checkout.judge(_pushed(), checkout.green)

        assert skipped == ""
        assert "apps/projects/backend/notes.md changed" in reason


class TestWhatABuildBeforeStillOwes:
    @pytest.mark.parametrize("result", ["FAILURE", "NOT_BUILT", "ABORTED"])
    def test_docs_after_a_red_or_superseded_build_run_everything(
        self, checkout: Checkout, result: str
    ) -> None:
        checkout.push("apps/projects/backend/app.py", "apps/projects/backend/run.py")
        checkout.push("docs/suites.md")
        builds = [_build(327, None), _build(326, result), _build(GREEN, "SUCCESS")]

        assert checkout.judge(builds, checkout.green) == (
            "",
            "This build runs everything: apps/projects/backend/app.py and 1 more changed since"
            " #325, the last green build.",
        )

    @pytest.mark.parametrize(
        "causes",
        [
            pytest.param([PERSON], id="a person or the poller"),
            pytest.param([PUSH, PERSON], id="a push and a person"),
        ],
    )
    def test_docs_after_a_started_build_that_did_not_end_green_run_everything(
        self, checkout: Checkout, causes: list[str]
    ) -> None:
        checkout.push("docs/suites.md")
        builds = [
            _build(327, None),
            _build(326, "NOT_BUILT", *causes),
            _build(GREEN, "SUCCESS"),
        ]

        assert checkout.judge(builds, checkout.green) == (
            "",
            "This build runs everything: #326, which was not started by a push"
            " alone, still owes everything since #325, the last green build.",
        )

    def test_a_started_build_that_ended_green_owes_nothing(
        self, checkout: Checkout
    ) -> None:
        checkout.push("docs/suites.md")
        builds = [_build(326, None), _build(GREEN, "SUCCESS", PERSON)]

        skipped, _ = checkout.judge(builds, checkout.green)

        assert "since #325" in skipped


class TestABuildThatIsNoPush:
    @pytest.mark.parametrize(
        "causes",
        [
            pytest.param([PERSON], id="a person or the poller"),
            pytest.param([PUSH, PERSON], id="a push and a person"),
            pytest.param(
                ["hudson.triggers.TimerTrigger$TimerTriggerCause"], id="timer"
            ),
        ],
    )
    def test_it_runs_everything(self, checkout: Checkout, causes: list[str]) -> None:
        checkout.push("docs/suites.md")
        builds = [_build(326, None, *causes), _build(GREEN, "SUCCESS")]

        assert checkout.judge(builds, checkout.green) == (
            "",
            "This build runs everything: it was not started by a push alone.",
        )


class TestNothingToJudge:
    def test_no_difference_runs_everything(self, checkout: Checkout) -> None:
        assert checkout.judge(_pushed(), checkout.green) == (
            "",
            "This build runs everything: nothing changed since #325, the last green"
            " build.",
        )

    @pytest.mark.parametrize("commit", [None, "0123456789" * 4])
    def test_a_green_commit_that_cannot_be_found_runs_everything(
        self, checkout: Checkout, commit: str | None
    ) -> None:
        checkout.push("docs/suites.md")

        assert checkout.judge(_pushed(), commit) == (
            "",
            "This build runs everything: the commit of #325, the last green build,"
            " is not in this checkout.",
        )

    @pytest.mark.parametrize("before", [[], [_build(325, "FAILURE")]])
    def test_no_green_build_runs_everything(
        self, checkout: Checkout, before: list[dict[str, Any]]
    ) -> None:
        checkout.push("docs/suites.md")

        assert checkout.judge([_build(326, None), *before], None) == (
            "",
            "This build runs everything: no build before it is green.",
        )


def test_every_stage_after_the_checkout_is_skipped() -> None:
    pipeline = (ROOT / "Jenkinsfile").read_text()
    stage = r"^ {8}stage\('([^']+)'\) \{\n"
    skips = r" {12}when \{\n {16}expression \{ (?:ofMain && )?!skipped \}\n {12}\}\n"

    stages = re.findall(stage, pipeline, re.MULTILINE)

    assert stages[0] == "Checkout"
    assert re.findall(stage + skips, pipeline, re.MULTILINE) == stages[1:]


def test_only_a_build_of_main_builds_images_and_goes_on_to_deploy_them() -> None:
    pipeline = (ROOT / "Jenkinsfile").read_text()

    held = re.findall(
        r"stage\('([^']+)'\) \{\n +when \{\n +expression \{ ofMain\b", pipeline
    )

    assert held == ["Build images", "Move dev-latest tags", "Write image pins"]
    images, after = pipeline.split("stage('Build images')")[1].split(
        "stage('Move dev-latest tags')"
    )
    assert images.count("helmCharts.kaniko2(") == pipeline.count("helmCharts.kaniko2(")
    assert after.count("writeVersionPins(") == pipeline.count("writeVersionPins(") == 1
