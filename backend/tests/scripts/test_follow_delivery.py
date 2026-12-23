"""What a push started, followed to its end (`scripts/follow-delivery.py`): the exit
that the run loop's driver reads, the green build that takes a red one's place, and
the list of a red build's failed tests, which is whole or not there. Jenkins is a
server of the test's own, `track_build.py` a command that gives the exit and the
summary of its real one, and the repositories are real ones."""

import base64
import json
import shutil
from collections.abc import Callable, Generator, Iterable
from dataclasses import dataclass, field
from functools import cached_property
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from tests.scripts.support import Command, Repo, git, load, run, says
from tests.support.serving import Serving

MAIN = "PilotApp/Build-Main"
MODEL = "AaC/PilotApp"
DEPLOY_MODEL = "AaC/PilotDeployDev"

TREE = {
    "backend/tests/services/test_lamp.py": "",
    "backend/packages/pilot-dsl/tests/test_reader.py": "",
    "frontend/tests/shell/lamp.spec.ts": "",
}
"""The test files of the app's repository."""

LEFT_OUT = 'Stage "Write image pins" skipped due to earlier failure(s)\n'
"""As a console says it of a stage that Jenkins gives as failed."""


def _case(file: str, name: str, status: str = "FAILED") -> dict[str, Any]:
    return {"className": file, "name": name, "status": status}


LAMP = _case("tests.services.test_lamp.TestLamp", "test_it_burns")
"""A failed test of the backend's."""


@dataclass
class Build:
    """A build of a job as Jenkins knows it."""

    number: int
    commit: str
    result: str | None = "FAILURE"
    description: str | None = None
    red: list[str] = field(default_factory=lambda: ["Test backend"])
    """The stages that Jenkins gives as failed, beside the one left out."""
    backend: list[dict[str, Any]] = field(default_factory=lambda: [LAMP])
    frontend: list[dict[str, Any]] = field(default_factory=list)
    console: str = LEFT_OUT

    def answers(self, job: str, repo: str) -> dict[str, Any]:
        """What Jenkins answers of it, by the path behind its own."""
        library = {"lastBuiltRevision": {"SHA1": "0" * 40}} | _remote("Library")
        checkout = {"lastBuiltRevision": {"SHA1": self.commit}} | _remote(repo)
        stages = ["Checkout", "Test backend", "Test frontend", "Test sidecar"]
        files = ["test-results/junit.xml", "validation-summary.log", "validation.log"]
        suites = ["pilot-backend-validation", "pilot-frontend-validation"]
        return {
            "api/json": {
                "number": self.number,
                "result": self.result,
                "description": self.description,
                "actions": [{}, library, {}, checkout],
                "artifacts": [
                    {"relativePath": f"{suite}/{file}"}
                    for suite in suites
                    for file in files
                ],
            },
            "wfapi/describe": {
                "stages": [
                    {
                        "name": stage,
                        "status": "FAILED" if stage in self.red else "SUCCESS",
                    }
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
                    for stage, cases in (
                        ("Test backend", self.backend),
                        ("Test frontend", self.frontend),
                    )
                ]
            },
        } | {
            f"artifact/{suite}/validation.log": f"What {suite} said.\n"
            for suite in suites
        }


def _remote(repo: str) -> dict[str, list[str]]:
    return {"remoteUrls": [f"https://git.invalid/ada/{repo}.git"]}


class Jenkins:
    """Its answers, by their path: a text as it is, and anything else as JSON."""

    def __init__(self) -> None:
        self.answers: dict[str, Any] = {}

    def has(self, job: str, *builds: Build) -> None:
        """Gives the job these builds and no other."""
        path = "".join(f"/job/{part}" for part in job.split("/"))
        repo = "PilotDeploy" if job == DEPLOY_MODEL else "PilotApp"
        known = {build.number: build.answers(job, repo) for build in builds}
        self.answers[f"{path}/api/json"] = {
            "builds": [answers["api/json"] for answers in known.values()]
        }
        for number, answers in known.items():
            for behind, answer in answers.items():
                self.answers[f"{path}/{number}/{behind}"] = answer

    def forgets(self, behind: str) -> None:
        """Fails every read of a path that ends so."""
        self.answers = {
            path: answer
            for path, answer in self.answers.items()
            if not path.endswith(behind)
        }

    def __call__(
        self, environ: dict[str, Any], start_response: Callable[..., Any]
    ) -> Iterable[bytes]:
        account = base64.b64encode(b"ada:a-token").decode()
        if environ.get("HTTP_AUTHORIZATION") != f"Basic {account}":
            start_response("403 FORBIDDEN", [])
            return []
        answer = self.answers.get(environ["PATH_INFO"])
        if answer is None:
            start_response("503 SERVICE UNAVAILABLE", [])
            return []
        start_response("200 OK", [])
        return [(answer if isinstance(answer, str) else json.dumps(answer)).encode()]


def _summary(*rows: tuple[str, int, str]) -> str:
    """The tracker's, of builds by their job, number and result."""
    lines = [
        f"{job}  #{number}  {result:<8}   39m53s  https://jenkins.invalid/{number}/\n"
        "                      ↳ queued ?  started ?  ended ?\n"
        for job, number, result in rows
    ]
    return f"=== Build tracking summary ===\n{''.join(lines)}\nResult: its words.\n"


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
        self.tracks(MODEL, 0, (MODEL, 51, "SUCCESS"))

    @cached_property
    def deploy(self) -> Repo:
        return Repo(self.folder, "PilotDeploy")

    def tracks(
        self, asked: str, end: int, *rows: tuple[str, int, str], of: str = "--hash"
    ) -> None:
        """How the tracker ends on a job's build of the commit, or on another
        build of its by number."""
        self.tracker.answers(f"{asked} {of}", says(_summary(*rows), end))

    def is_red(self, *others: Build, **what: Any) -> None:
        """The commit's build, #342, is red, beside other builds of the job."""
        self.tracks(MAIN, 1, (MAIN, 342, "FAILURE"))
        self.jenkins.has(MAIN, Build(342, self.commit, **what), *others)

    def is_green(self, description: str | None = None) -> None:
        self.tracks(MAIN, 0, (MAIN, 342, "SUCCESS"))
        self.jenkins.has(MAIN, Build(342, self.commit, "SUCCESS", description))

    def follow(self, repo: Repo | None = None, pushed: str | None = None) -> int:
        """The exit, as the driver runs it for a push of the commit, or of a range
        in another repository."""
        root = (repo or self.app).root
        pushed = pushed or f"{self.app.first}..{self.commit}"
        self._monkeypatch.setenv("DEV_PUSH_REPO", str(root))
        self._monkeypatch.setenv("DEV_PUSH_RANGE", pushed)
        self._monkeypatch.setenv("DEV_PUSH_COMMIT", pushed.partition("..")[2])
        self._monkeypatch.setenv("DEV_DELIVERY_DIR", str(self.out))
        self._monkeypatch.setenv("DEV_FAILED_TESTS", str(self.list))
        return self.by_hand(root=root)

    def by_hand(self, *arguments: str, root: Path | None = None) -> int:
        self._monkeypatch.chdir(root or self.app.root)
        end = run(self.script, self._monkeypatch, *arguments)
        self.printed = self._capsys.readouterr().out
        return end


@pytest.fixture
def followed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> Generator[Followed]:
    script = load("follow-delivery", monkeypatch)
    followed = Followed(tmp_path, script, monkeypatch, capsys)
    served = Serving(followed.jenkins)
    monkeypatch.setenv("JENKINS_URL", f"{served.url}/")
    monkeypatch.setenv("JENKINS_USER", "ada")
    monkeypatch.setenv("JENKINS_TOKEN", "a-token")
    yield followed
    served.close()


class TestTheExit:
    @pytest.mark.parametrize(
        ("tracked", "end"),
        [(0, 0), (1, 1), (3, 3), (4, 3), (5, 2), (6, 2), (7, 2), (8, 0), (97, 3)],
    )
    def test_is_the_trackers_in_the_drivers_terms(
        self, followed: Followed, tracked: int, end: int
    ) -> None:
        result = "FAILURE" if tracked == 1 else "SUCCESS"
        followed.jenkins.has(MAIN, Build(342, followed.commit, result))
        followed.tracks(MAIN, tracked, (MAIN, 342, result))

        assert followed.follow() == end

        asked = f"--hash {followed.commit} --appear-timeout 120 --diagnose"
        assert followed.tracker.calls() == [
            f"{job} {asked} --log-dir {followed.out}" for job in (MAIN, MODEL)
        ]

    @pytest.mark.parametrize(
        ("main", "model", "end"),
        [
            pytest.param(0, 0, 0, id="both green"),
            pytest.param(0, 1, 1, id="the model red"),
            pytest.param(0, 3, 3, id="the model not told"),
            pytest.param(5, 1, 2, id="the roll failed, the model red"),
            pytest.param(3, 1, 3, id="the build not told, the model red"),
            pytest.param(1, 3, 1, id="the build red, the model not told"),
        ],
    )
    def test_is_the_builds_and_the_models_where_that_is_green(
        self, followed: Followed, main: int, model: int, end: int
    ) -> None:
        results = {1: "FAILURE"}
        followed.jenkins.has(MAIN, Build(342, followed.commit, results.get(main)))
        followed.jenkins.has(MODEL, Build(51, followed.commit, results.get(model)))
        followed.tracks(MAIN, main, (MAIN, 342, results.get(main, "SUCCESS")))
        followed.tracks(MODEL, model, (MODEL, 51, results.get(model, "SUCCESS")))

        assert followed.follow() == end

    @pytest.mark.parametrize(
        ("description", "said"),
        [
            pytest.param("Skipped: only docs changed since #341.", True, id="skipped"),
            pytest.param("exit=0; backend 9 passed", False, id="ran"),
            pytest.param(None, False, id="no description"),
        ],
    )
    def test_of_a_build_that_skipped_its_work_is_green_and_says_so(
        self, followed: Followed, description: str | None, said: bool
    ) -> None:
        followed.is_green(description)

        assert followed.follow() == 0

        assert ("#342 skipped its work: nothing rolled" in followed.printed) == said


class TestItCouldNotTell:
    """What is not known is exit 3: 1 and 2 say that a build is red and that the
    roll failed, and Python ends a crash with 1."""

    @pytest.mark.parametrize(
        "rows",
        [
            pytest.param([], id="no build"),
            pytest.param([(MAIN, 342, "SUCCESS")], id="a green one"),
        ],
    )
    def test_where_a_red_tracker_names_no_red_build(
        self, followed: Followed, rows: list[tuple[str, int, str]]
    ) -> None:
        followed.tracks(MAIN, 1, *rows)

        assert followed.follow() == 3

    def test_where_the_tracker_outlives_its_time(
        self, followed: Followed, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(followed.script, "BUILD_WAIT", 0.05)
        followed.tracker.answers(f"{MAIN} --hash", "exec sleep 5")

        assert followed.follow() == 3

        assert "the tracker did not end within 0.05 s" in followed.printed

    def test_where_jenkins_does_not_say_whether_a_later_build_is_green(
        self, followed: Followed
    ) -> None:
        followed.is_red()
        followed.jenkins.forgets("/job/Build-Main/api/json")

        assert followed.follow() == 3

        assert not followed.list.exists()

    @pytest.mark.parametrize(
        "missing", ["JENKINS_URL", "JENKINS_USER", "JENKINS_TOKEN"]
    )
    def test_with_a_variable_missing(
        self, followed: Followed, monkeypatch: pytest.MonkeyPatch, missing: str
    ) -> None:
        followed.is_red()
        monkeypatch.delenv(missing)

        assert followed.follow() == 3

    def test_with_no_tracker(
        self, followed: Followed, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        (tmp_path / "bin" / "track_build.py").unlink()
        (tmp_path / "bin" / "git").symlink_to(str(shutil.which("git")))
        monkeypatch.setenv("PATH", str(tmp_path / "bin"))

        assert followed.follow() == 3

    @pytest.mark.parametrize(
        "arguments",
        [
            ["--build"],
            ["--latest"],
            ["HEAD", "HEAD"],
            pytest.param(["gone"], id="no such commit"),
            pytest.param(["HEAD..HEAD"], id="an empty range"),
        ],
    )
    def test_with_arguments_that_name_no_push(
        self, followed: Followed, arguments: list[str]
    ) -> None:
        assert followed.by_hand(*arguments) == 3

        assert followed.tracker.calls() == []

    def test_of_another_repositorys_push(
        self, followed: Followed, tmp_path: Path
    ) -> None:
        other = Repo(tmp_path, "PilotProjects")

        assert followed.by_hand(root=other.root) == 3


class TestTheCommitFollowed:
    @pytest.mark.parametrize(
        ("variables", "arguments", "followed_one"),
        [
            pytest.param({}, [], "last", id="the head by default"),
            pytest.param({}, ["{second}"], "second", id="the one named"),
            pytest.param({}, ["{first}..{second}"], "second", id="a range's newest"),
            pytest.param(
                {"DEV_PUSH_RANGE": "{first}..{second}"}, [], "second", id="the driver's"
            ),
            pytest.param(
                {"DEV_PUSH_COMMIT": "{second}"}, [], "second", id="its commit alone"
            ),
            pytest.param(
                {"DEV_PUSH_RANGE": "{first}..{last}"},
                ["{second}"],
                "second",
                id="the one named over the driver's",
            ),
        ],
    )
    def test_is(
        self,
        followed: Followed,
        monkeypatch: pytest.MonkeyPatch,
        variables: dict[str, str],
        arguments: list[str],
        followed_one: str,
    ) -> None:
        commits = {
            "first": followed.app.first,
            "second": followed.commit,
            "last": followed.app.commit(),
        }
        followed.is_green()
        for name, value in variables.items():
            monkeypatch.setenv(name, value.format(**commits))

        named = [argument.format(**commits) for argument in arguments]
        assert followed.by_hand(*named) == 0

        assert f"--hash {commits[followed_one]} " in followed.tracker.calls(MAIN)[0]


class TestAGreenBuildAfterARedOne:
    @pytest.mark.parametrize("builds", ["the commit again", "a later push"])
    def test_that_carries_the_commit_is_followed_in_its_place(
        self, followed: Followed, tmp_path: Path, builds: str
    ) -> None:
        commit = followed.commit
        if builds == "a later push":
            commit = _pushed_by_another(followed.app, tmp_path)
        followed.is_red(
            Build(343, followed.commit, "FAILURE"), Build(344, commit, "SUCCESS")
        )
        followed.tracks(MAIN, 0, (MAIN, 344, "SUCCESS"), of="--buildnr 344")

        assert followed.follow() == 0

        assert not followed.list.exists()

    def test_whose_roll_failed_is_a_failed_roll(self, followed: Followed) -> None:
        followed.is_red(Build(344, followed.commit, "SUCCESS"))
        followed.tracks(MAIN, 6, (MAIN, 344, "SUCCESS"), of="--buildnr 344")

        assert followed.follow() == 2

    def test_of_the_model_takes_its_red_ones_place(self, followed: Followed) -> None:
        followed.is_green()
        followed.tracks(MODEL, 1, (MODEL, 51, "FAILURE"))
        followed.jenkins.has(
            MODEL,
            Build(51, followed.commit),
            Build(52, followed.commit, "SUCCESS"),
        )
        followed.tracks(MODEL, 0, (MODEL, 52, "SUCCESS"), of="--buildnr 52")

        assert followed.follow() == 0

    @pytest.mark.parametrize(
        ("number", "result", "carries"),
        [
            pytest.param(344, "SUCCESS", False, id="without the commit"),
            pytest.param(341, "SUCCESS", True, id="from before"),
            pytest.param(344, None, True, id="still running"),
        ],
    )
    def test_is_the_only_one_that_takes_its_place(
        self, followed: Followed, number: int, result: str | None, carries: bool
    ) -> None:
        commit = followed.commit if carries else followed.app.first
        followed.is_red(Build(number, commit, result))

        assert followed.follow() == 1

        assert followed.tracker.calls("--buildnr") == []


def _pushed_by_another(repo: Repo, folder: Path) -> str:
    """A commit on the repository's own, which its checkout has not fetched."""
    git(repo.root, "push", "--quiet", "origin", "main")
    clone = folder / "clone"
    git(folder, "clone", "--quiet", str(repo.origin), str(clone))
    git(clone, "commit", "--quiet", "--allow-empty", "-m", "Another's change")
    git(clone, "push", "--quiet", "origin", "main")
    return git(clone, "rev-parse", "HEAD")


class TestAPushOfPilotDeploy:
    @pytest.fixture
    def commits(self, followed: Followed) -> list[str]:
        """The commits pushed, the newest first, each rolled, and their model."""
        commits = [followed.deploy.commit() for _ in range(3)][::-1]
        for commit in commits:
            followed.tracker.answers(f"--deploy PilotDeploy main {commit}", says(""))
        followed.tracks(DEPLOY_MODEL, 0, (DEPLOY_MODEL, 9, "SUCCESS"))
        return commits

    def _follow(self, followed: Followed, commits: list[str]) -> int:
        return followed.follow(
            followed.deploy, f"{followed.deploy.first}..{commits[0]}"
        )

    def _asked(self, followed: Followed) -> list[str]:
        """The commits the tracker was asked for, and the job behind them."""
        words = [call.split() for call in followed.tracker.calls()]
        return [asked[3] if asked[0] == "--deploy" else asked[0] for asked in words]

    def test_is_followed_commit_by_commit_the_newest_first_and_then_its_model(
        self, followed: Followed, commits: list[str]
    ) -> None:
        assert self._follow(followed, commits) == 0

        assert self._asked(followed) == [*commits, DEPLOY_MODEL]
        assert f"--hash {commits[0]} " in followed.tracker.calls(DEPLOY_MODEL)[0]

    def test_stops_at_the_first_commit_that_is_not_delivered(
        self, followed: Followed, commits: list[str]
    ) -> None:
        followed.tracker.answers(f"--deploy PilotDeploy main {commits[1]}", says("", 6))

        assert self._follow(followed, commits) == 2

        assert self._asked(followed) == commits[:2]

    def test_with_a_red_model_is_red(
        self, followed: Followed, commits: list[str]
    ) -> None:
        followed.tracks(DEPLOY_MODEL, 1, (DEPLOY_MODEL, 9, "FAILURE"))
        followed.jenkins.has(DEPLOY_MODEL, Build(9, commits[0]))

        assert self._follow(followed, commits) == 1

        assert not followed.list.exists()


class TestTheListOfFailedTests:
    def test_has_both_suites_by_the_names_a_rerun_takes_sorted_and_once_each(
        self, followed: Followed
    ) -> None:
        unit = "tests.services.test_lamp"
        followed.is_red(
            red=["Test backend", "Test frontend"],
            backend=[
                _case(f"{unit}.TestLamp.TestWick", "test_burns[a/b.c::d › e-[1]]"),
                _case(unit, "test_is_lit", "REGRESSION"),
                _case(unit, "test_is_lit"),
                _case(unit, "test_is_out", "PASSED"),
                _case(unit, "test_is_blown", "FIXED"),
                _case(unit, "test_is_sold", "SKIPPED"),
                _case("packages.pilot-dsl.tests.test_reader.TestRead", "test_a_page"),
            ],
            frontend=[
                _case("shell/lamp.spec.ts", "A lamp › “On › off” › is read, live"),
                _case("shell/lamp.spec.ts", "A lamp › is dark", "PASSED"),
            ],
        )

        assert followed.follow() == 1

        assert followed.list.read_text().splitlines() == [
            "packages/pilot-dsl/tests/test_reader.py::TestRead::test_a_page",
            "tests/services/test_lamp.py::TestLamp::TestWick"
            "::test_burns[a/b.c::d › e-[1]]",
            "tests/services/test_lamp.py::test_is_lit",
            "tests/shell/lamp.spec.ts › A lamp › “On › off” › is read, live",
        ]

    @pytest.mark.parametrize("clock", ["", "[2026-12-22T19:55:14.021Z] "])
    def test_does_not_mind_a_stage_left_out_after_the_red_one(
        self, followed: Followed, clock: str
    ) -> None:
        followed.is_red(console=f"{clock}{LEFT_OUT}")

        assert followed.follow() == 1

        listed = "tests/services/test_lamp.py::TestLamp::test_it_burns\n"
        assert followed.list.read_text() == listed

    @pytest.mark.parametrize(
        ("what", "reason"),
        [
            pytest.param(
                {"red": ["Test backend", "Test sidecar"]},
                "red beside a suite: Test sidecar",
                id="a red stage that is no suite",
            ),
            pytest.param(
                {"console": ""},
                "red beside a suite: Write image pins",
                id="a last stage red by itself",
            ),
            pytest.param(
                {"red": ["Test backend", "Test frontend"]},
                "Test frontend is red and reported no failed test",
                id="a suite that was killed",
            ),
            pytest.param(
                {"backend": [LAMP, _case("", "tests.services.test_lamp")]},
                "no test file of the backend's has the case",
                id="a file that does not load",
            ),
            pytest.param(
                {
                    "red": ["Test frontend"],
                    "frontend": [_case("gone.spec.ts", "A lamp › is lit")],
                },
                "no spec has the case",
                id="a spec that is not there",
            ),
            pytest.param({"red": []}, "no stage of it is red", id="no red stage"),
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
        followed.tracks(MODEL, 1, (MODEL, 51, "FAILURE"))
        followed.jenkins.has(MODEL, Build(51, followed.commit))

        assert followed.follow() == 1

        assert not followed.list.exists()
        reason = "no list of #342's failed tests: AaC/PilotApp is red too"
        assert reason in followed.printed
        assert (followed.out / "pilot-backend-validation.log").exists()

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


def test_a_red_suites_output_is_kept(followed: Followed) -> None:
    followed.is_red()

    followed.follow()

    assert [file.name for file in followed.out.iterdir()] == [
        "pilot-backend-validation.log"
    ]
    said = (followed.out / "pilot-backend-validation.log").read_text()
    assert said == "What pilot-backend-validation said.\n"


class TestABuildByItsNumber:
    @pytest.mark.parametrize(("result", "end"), [("SUCCESS", 0), ("FAILURE", 1)])
    def test_is_read_alone(self, followed: Followed, result: str, end: int) -> None:
        followed.jenkins.has(
            MAIN,
            Build(340, followed.commit, result),
            Build(341, followed.commit, "SUCCESS"),
        )
        followed.tracks(MAIN, end, (MAIN, 340, result), of="--buildnr 340")

        assert followed.by_hand("--build", "340") == end

        assert len(followed.tracker.calls()) == 1
        listed = followed.app.root / "tmp" / "delivery" / "failed-tests"
        assert listed.exists() == (result == "FAILURE")
