"""What a push started, followed to its end (`scripts/follow-delivery.py`): the exit
that the run loop's driver reads, the build that says how the push ended, and an end
within the driver's time whatever hangs."""

import re
import shutil
import subprocess
from collections.abc import Generator
from pathlib import Path
from typing import Any

import pytest

from scripts.tests.followed import (
    DEPLOY_MODEL,
    LAMPS_NAME,
    MAIN,
    MODEL,
    NOTHING_HANDED_OVER,
    SKIPPED,
    Build,
    Followed,
    Unanswered,
    breaks_off,
    fails,
    following,
    hangs_up,
    report,
    resets,
)
from scripts.tests.support import GIT_ALONE, ROOT, Repo, ends, git, load, says


@pytest.fixture
def followed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> Generator[Followed]:
    with following(tmp_path, monkeypatch, capsys) as followed:
        yield followed


class TestTheExit:
    @pytest.mark.parametrize(
        ("result", "roll", "end", "said"),
        [
            pytest.param("SUCCESS", 0, 0, "delivered: ", id="delivered"),
            pytest.param("FAILURE", 0, 1, "a build is red: ", id="a red build"),
            pytest.param(
                "SUCCESS", 5, 2, "the roll failed or never came: ", id="a roll"
            ),
            pytest.param("SUCCESS", 3, 3, "it could not tell: ", id="not told"),
        ],
    )
    def test_is_the_commands_own(
        self, followed: Followed, result: str, roll: int, end: int, said: str
    ) -> None:
        followed.has(MAIN, Build(342, followed.commit, result, roll=roll))
        followed.pushes()

        ran = ends("follow-delivery")

        assert ran.returncode == end
        last = ran.stdout.splitlines()[-1]
        assert last.startswith(f"follow-delivery: {said}{MAIN} #342")

    @pytest.mark.parametrize(
        ("tracked", "end"),
        [(0, 0), (1, 3), (3, 3), (4, 3), (5, 2), (6, 2), (7, 2), (8, 0), (97, 3)],
    )
    def test_of_a_green_build_is_its_rolls_by_the_tracker(
        self, followed: Followed, tracked: int, end: int
    ) -> None:
        followed.is_green(roll=tracked, description="dev-342 | 9 passed, 1 skipped")

        assert followed.follow() == end

        assert followed.tracker.calls() == [
            f"{MAIN} --buildnr 342 --log-dir {followed.out}"
        ]

    @pytest.mark.parametrize(
        "said",
        [
            pytest.param(NOTHING_HANDED_OVER, id="no pin"),
            pytest.param("Result: nothing to wait for.", id="no Application"),
        ],
    )
    def test_of_a_green_build_that_rolled_nothing_is_a_roll_that_never_came(
        self, followed: Followed, said: str
    ) -> None:
        followed.is_green()
        followed.tracker.answers(f"{MAIN} --buildnr 342", says(report(MAIN, end=said)))

        assert followed.follow() == 2

    @pytest.mark.parametrize(
        ("main", "model", "end"),
        [
            pytest.param({}, "SUCCESS", 0, id="both green"),
            pytest.param({}, "FAILURE", 1, id="the model red"),
            pytest.param({}, "", 3, id="the model not told"),
            pytest.param({"roll": 5}, "FAILURE", 2, id="the roll failed"),
            pytest.param({"roll": 3}, "FAILURE", 3, id="the roll not told"),
            pytest.param({"result": "FAILURE"}, "", 1, id="the build red"),
        ],
    )
    def test_is_the_builds_and_the_models_where_that_is_well(
        self, followed: Followed, main: dict[str, str], model: str, end: int
    ) -> None:
        followed.has(MAIN, Build(342, followed.commit, **{"result": "SUCCESS"} | main))
        followed.has(MODEL, *([Build(51, followed.commit, model)] if model else []))

        assert followed.follow() == end

    def test_behind_a_red_model_alone_says_that_the_stage_runs_the_push(
        self, followed: Followed
    ) -> None:
        followed.is_green()
        followed.has(MODEL, Build(51, followed.commit))

        assert followed.follow() == 1

        assert followed.last_line == (
            f"follow-delivery: a build is red: {MODEL} #51. It is the architecture"
            " model's job alone, and the stage does run the push:"
            f" {MAIN} #342 is green, and pilot-dev runs it"
        )


def _numbers(followed: Followed) -> list[str]:
    """What the tracker was asked of PilotApp/Build-Main, each wait by its number."""
    asked = [call.split()[1:3] for call in followed.tracker.calls(MAIN)]
    return [what if how == "--buildnr" else how for how, what in asked]


class TestTheBuildThatSaysHowThePushEnded:
    @pytest.mark.parametrize(("roll", "end"), [(0, 0), (5, 2)])
    def test_is_the_green_one_that_did_its_work_not_a_later_one_that_skipped(
        self, followed: Followed, roll: int, end: int
    ) -> None:
        followed.has(
            MAIN,
            Build(342, followed.commit),
            Build(343, followed.commit, "SUCCESS", roll=roll),
            Build(344, followed.later, "SUCCESS", SKIPPED),
        )

        assert followed.follow() == end

        assert _numbers(followed) == ["343"]
        assert "no deployed check is owed" not in followed.printed

    def test_is_found_among_all_that_jenkins_holds(self, followed: Followed) -> None:
        later = [Build(number, followed.later) for number in range(343, 384)]
        followed.has(MAIN, Build(342, followed.commit, "SUCCESS"), *later)

        assert followed.follow() == 0

        assert _numbers(followed) == ["342"]

    @pytest.mark.parametrize("carries", ["the very commit", "a later one"])
    def test_is_the_newest_green_one(self, followed: Followed, carries: str) -> None:
        commit = followed.commit if carries == "the very commit" else followed.later
        followed.has(
            MAIN,
            Build(341, followed.app.first, "SUCCESS"),
            Build(342, followed.commit),
            Build(343, commit, "SUCCESS"),
            Build(344, commit, "SUCCESS"),
        )

        assert followed.follow() == 0

        assert _numbers(followed) == ["344"]
        assert not followed.list.exists()

    @pytest.mark.parametrize("result", ["FAILURE", None], ids=["red", "running"])
    def test_is_a_green_one_whatever_came_after_it(
        self, followed: Followed, result: str | None
    ) -> None:
        followed.has(
            MAIN,
            Build(342, followed.commit, "SUCCESS"),
            Build(343, followed.commit, result),
        )

        assert followed.follow() == 0

        assert _numbers(followed) == ["342"]

    def test_is_found_with_no_origin_where_the_clone_has_its_commit(
        self, followed: Followed
    ) -> None:
        followed.is_green()
        shutil.rmtree(followed.app.origin)

        assert followed.follow() == 0

    @pytest.mark.parametrize("number", [341, 343])
    def test_is_none_that_lacks_the_commit(
        self, followed: Followed, number: int
    ) -> None:
        followed.has(
            MAIN,
            Build(342, followed.commit),
            Build(number, followed.app.first, "SUCCESS"),
        )

        assert followed.follow() == 1

    def test_of_the_model_is_found_the_same_way(self, followed: Followed) -> None:
        followed.is_green()
        followed.has(
            MODEL,
            Build(51, followed.commit),
            Build(52, followed.commit, "SUCCESS"),
        )

        assert followed.follow() == 0


class TestABuildThatRuns:
    @pytest.mark.parametrize("result", [None, "FAILURE"], ids=["", "a stage red"])
    @pytest.mark.parametrize(
        "runs", ["the very commit", "a later one", "nothing yet", "the queue"]
    )
    def test_is_waited_for_before_an_earlier_red_one_is_told(
        self, followed: Followed, runs: str, result: str | None
    ) -> None:
        red = Build(342, followed.commit)
        commits = {"the very commit": followed.commit, "a later one": followed.later}
        if runs == "the queue":
            followed.has(MAIN, red, queued=343)
        else:
            running = Build(343, commits.get(runs, ""), result, building=True)
            followed.has(MAIN, red, running)
        commit = commits.get(runs, followed.later)
        followed.then(f"{MAIN} --buildnr 343", MAIN, red, Build(343, commit, "SUCCESS"))

        assert followed.follow() == 0

        assert followed.tracker.calls() == [
            f"{MAIN} --buildnr 343 --no-follow-argocd --log-dir {followed.out}",
            f"{MAIN} --buildnr 343 --log-dir {followed.out}",
        ]
        assert not followed.list.exists()

    def test_and_is_superseded_is_followed_into_the_newer_one(
        self, followed: Followed
    ) -> None:
        followed.has(MAIN, Build(342, followed.commit, None))
        followed.then(
            f"{MAIN} --buildnr 342",
            MAIN,
            Build(342, followed.commit, "NOT_BUILT", superseded_by=343),
            Build(343, followed.later, None),
        )
        followed.then(
            f"{MAIN} --buildnr 343",
            MAIN,
            Build(342, followed.commit, "NOT_BUILT", superseded_by=343),
            Build(343, followed.later, "SUCCESS"),
        )

        assert followed.follow() == 0

        assert _numbers(followed) == ["342", "343", "343"]

    @pytest.mark.parametrize("appears", [True, False], ids=["", "to appear"])
    def test_is_waited_for_again_where_the_tracker_broke_off(
        self, followed: Followed, monkeypatch: pytest.MonkeyPatch, appears: bool
    ) -> None:
        red = Build(342, followed.commit)
        if appears:
            followed.has(MAIN, red, Build(343, followed.later, None))
        else:
            followed.has(MAIN)
            monkeypatch.setattr(followed.script, "APPEAR_WAIT", 120)
        followed.jenkins.changes.append(
            (
                lambda: len(followed.tracker.calls(MAIN)) == 3,
                lambda: followed.has(MAIN, red, Build(343, followed.later, "SUCCESS")),
            )
        )

        assert followed.follow() == 0

        assert _numbers(followed) == ["343" if appears else "--hash"] * 3 + ["343"]

    def test_and_does_not_end_in_its_time_leaves_the_push_untold(
        self, followed: Followed, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        followed.has(
            MAIN, Build(342, followed.commit), Build(343, followed.later, None)
        )
        monkeypatch.setattr(followed.script, "BUILD_WAIT", 0.1)

        assert followed.follow() == 3

        assert set(_numbers(followed)) == {"343"}
        assert followed.last_line == (
            f"follow-delivery: it could not tell: {MAIN} #343 still runs"
        )
        assert not followed.list.exists()
        assert "before its checkout" not in followed.printed

    def test_has_two_minutes_to_appear(self, followed: Followed) -> None:
        followed.has(MAIN, Build(341, followed.app.first, "SUCCESS"))
        search = f"{MAIN} --hash {followed.commit} --appear-timeout 120"
        followed.then(search, MAIN, Build(342, followed.commit, "SUCCESS"))
        followed.pushes()

        assert ends("follow-delivery").returncode == 0

        assert followed.tracker.calls() == [
            f"{search} --no-follow-argocd --log-dir {followed.out}",
            f"{MAIN} --buildnr 342 --log-dir {followed.out}",
        ]

    def test_and_never_appears_leaves_the_push_untold(self, followed: Followed) -> None:
        followed.has(MAIN, Build(341, followed.app.first, "SUCCESS"))

        assert followed.follow() == 3

        assert _numbers(followed) == ["--hash"]


class TestALostBuild:
    @pytest.mark.parametrize(
        ("main", "model"),
        [
            pytest.param([], [("own", 51)], id="that never came"),
            pytest.param([("lost", 342)], [("own", 51)], id="before its checkout"),
            pytest.param(
                [("superseded", 342), ("lost", 343)],
                [("own", 51)],
                id="that superseded the commit's own",
            ),
            pytest.param([("own", 342)], [("lost", 51)], id="of the model's alone"),
        ],
    )
    def test_is_made_again_by_what_the_last_line_says(
        self,
        followed: Followed,
        main: list[tuple[str, int]],
        model: list[tuple[str, int]],
    ) -> None:
        kinds: dict[str, dict[str, Any]] = {
            "own": {"commit": followed.commit, "result": "SUCCESS"},
            "lost": {"commit": ""},
            "superseded": {
                "commit": followed.commit,
                "result": "NOT_BUILT",
                "superseded_by": 343,
            },
        }
        followed.has(MAIN, *(Build(number, **kinds[kind]) for kind, number in main))
        followed.has(MODEL, *(Build(number, **kinds[kind]) for kind, number in model))
        assert followed.follow() == 3
        [again] = re.findall(r'git -C .+ commit .+ -m ".+?"', followed.last_line)
        assert "docs/slice-delivery.md, A build made again" in followed.last_line

        subprocess.run(["sh", "-c", again], check=True, env=GIT_ALONE)

        pushed = git(followed.app.root, "rev-parse", "HEAD")
        assert git(followed.app.root, "rev-parse", "HEAD^") == followed.commit
        followed.has(MAIN, Build(344, pushed, "SUCCESS"))
        followed.has(MODEL, Build(52, pushed, "SUCCESS"))
        assert followed.follow(pushed=f"{followed.commit}..{pushed}") == 0


class TestABuildThatSkippedItsWork:
    def test_leaves_nothing_to_roll(self, followed: Followed) -> None:
        followed.has(
            MAIN,
            Build(342, followed.commit, "SUCCESS", SKIPPED),
            Build(343, followed.later, "SUCCESS", SKIPPED),
        )

        assert followed.follow() == 0

        assert followed.last_line == (
            f"follow-delivery: delivered: {MAIN} #342 skipped its work: nothing"
            " rolled, no deployed check is owed"
        )

    @pytest.mark.parametrize(
        "later",
        [
            pytest.param({"result": None}, id="runs"),
            pytest.param({"result": "SUCCESS", "roll": 5}, id="did not roll"),
        ],
    )
    @pytest.mark.parametrize("first", [True, False], ids=["", "after a superseded one"])
    def test_and_is_the_first_one_says_it_whatever_a_later_pushs_does(
        self, followed: Followed, first: bool, later: dict[str, Any]
    ) -> None:
        superseded = Build(341, followed.commit, "NOT_BUILT", superseded_by=342)
        followed.has(
            MAIN,
            *([] if first else [superseded]),
            Build(
                342, followed.commit if first else followed.later, "SUCCESS", SKIPPED
            ),
            Build(343, followed.later, **later),
        )

        assert followed.follow() == 0

        assert _numbers(followed) == []
        assert f"{MAIN} #342 skipped its work" in followed.last_line

    def test_after_a_red_one_says_nothing_while_a_later_one_runs(
        self, followed: Followed
    ) -> None:
        ended = (
            Build(342, followed.later),
            Build(343, followed.later, "SUCCESS", SKIPPED),
        )
        followed.has(MAIN, *ended, Build(344, followed.later, None))
        rolled_not = Build(344, followed.later, "SUCCESS", roll=5)
        followed.then(f"{MAIN} --buildnr 344", MAIN, *ended, rolled_not)

        assert followed.follow() == 2

    @pytest.mark.parametrize(
        "other",
        [
            pytest.param({"result": "NOT_BUILT", "superseded_by": 343}, id="own"),
            pytest.param({"commit": "later"}, id="a red one of a later commit"),
            pytest.param({"number": 344}, id="a red one of the commit after it"),
            pytest.param(
                {"number": 344, "commit": "later"}, id="a red one of a later push"
            ),
        ],
    )
    def test_counts_whatever_is_red_beside_it(
        self, followed: Followed, other: dict[str, str]
    ) -> None:
        commits = {"later": followed.later}
        what = {"number": 342, "commit": "", "result": "FAILURE"} | other
        what["commit"] = commits.get(what["commit"], followed.commit)
        followed.has(
            MAIN, Build(343, followed.later, "SUCCESS", SKIPPED), Build(**what)
        )

        assert followed.follow() == 0

    def test_and_was_red_all_the_same_is_red(self, followed: Followed) -> None:
        followed.is_red(description=SKIPPED)

        assert followed.follow() == 1

    def test_does_not_count_after_a_red_one_of_the_very_commit(
        self, followed: Followed
    ) -> None:
        followed.has(
            MAIN,
            Build(342, followed.commit),
            Build(343, followed.later, "SUCCESS", SKIPPED),
        )

        assert followed.follow() == 1

        assert followed.list.read_text() == f"{LAMPS_NAME}\n"


class TestTheRedBuildThatIsTold:
    @pytest.mark.parametrize(
        ("builds", "told", "said"),
        [
            pytest.param([("own", 342), ("own", 343)], 343, "", id="the newest"),
            pytest.param([("aborted", 342)], 342, "", id="one that ran out of time"),
            pytest.param(
                [("own", 342), ("later", 343), ("later", 344)],
                342,
                "; #344, of a later commit, is red too",
                id="the commit's own before a later one's",
            ),
            pytest.param(
                [("superseded", 342), ("later", 343), ("later", 344)],
                343,
                ", the first one that carries {commit} and went red; #344, of a"
                " later commit, is red too",
                id="the first one after a superseded one",
            ),
        ],
    )
    def test_is(
        self,
        followed: Followed,
        builds: list[tuple[str, int]],
        told: int,
        said: str,
    ) -> None:
        kinds = {
            "own": {"commit": followed.commit},
            "aborted": {"commit": followed.commit, "result": "ABORTED"},
            "later": {"commit": followed.later},
            "superseded": {
                "commit": followed.commit,
                "result": "NOT_BUILT",
                "superseded_by": 343,
            },
        }
        followed.has(MAIN, *(Build(number, **kinds[kind]) for kind, number in builds))

        assert followed.follow() == 1

        said = said.format(commit=followed.commit[:12])
        assert (
            followed.last_line
            == f"follow-delivery: a build is red: {MAIN} #{told}{said}"
        )
        assert f"follow-delivery: #{told}'s 1 failed tests, in " in followed.printed
        assert followed.tracker.calls(MAIN) == [
            f"{MAIN} --buildnr {told} --diagnose --log-dir {followed.out}"
        ]


class TestABuildThatEndedBeforeItsCheckout:
    def test_leaves_the_push_untold_and_is_named_with_its_console(
        self, followed: Followed
    ) -> None:
        followed.has(
            MAIN,
            Build(339, ""),
            Build(340, followed.app.first, "SUCCESS"),
            Build(341, "", "NOT_BUILT", superseded_by=342),
            Build(342, "", console="No such DSL method.\n"),
        )

        assert followed.follow() == 3

        log = followed.out / "PilotApp_Build-Main_342.log"
        assert re.findall(
            r"#(\d+) ended (\w+) before its checkout", followed.printed
        ) == [("342", "FAILURE")]
        assert str(log) in followed.printed
        assert log.read_text() == "Started by GitHub push\nNo such DSL method.\n"
        assert [file.name for file in followed.out.iterdir()] == [log.name]

    def test_does_not_hide_one_that_carries_the_commit(
        self, followed: Followed
    ) -> None:
        followed.has(MAIN, Build(342, followed.commit), Build(343, ""))

        assert followed.follow() == 1


class TestItCouldNotTell:
    """What is not known is exit 3: 1 and 2 say that a build is red and that the
    roll failed, and Python ends a crash with 1."""

    def test_where_jenkins_stays_away(self, followed: Followed) -> None:
        followed.is_red()
        followed.jenkins.forgets("/job/Build-Main/api/json")

        assert followed.follow() == 3

        assert not followed.list.exists()

    @pytest.mark.parametrize(
        ("roll", "end"),
        [
            pytest.param(0, 3, id="that rolled"),
            pytest.param(5, 2, id="that did not roll"),
        ],
    )
    def test_where_the_models_job_cannot_be_read_behind_a_green_build(
        self, followed: Followed, roll: int, end: int
    ) -> None:
        followed.is_green(roll=roll)
        followed.jenkins.forgets("/job/AaC/job/PilotApp/api/json")

        assert followed.follow() == end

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
        followed.is_green()
        (tmp_path / "bin" / "track_build.py").unlink()
        (tmp_path / "bin" / "git").symlink_to(str(shutil.which("git")))
        monkeypatch.setenv("PATH", str(tmp_path / "bin"))

        assert followed.follow() == 3

        assert "it could not tell: FileNotFoundError" in followed.last_line

    @pytest.mark.parametrize(
        "arguments",
        [
            ["--build"],
            ["--build", "9"],
            ["--latest"],
            ["HEAD", "HEAD"],
            pytest.param(["gone"], id="no such commit"),
            pytest.param(["HEAD..HEAD"], id="an empty range"),
        ],
    )
    def test_with_arguments_that_name_no_push(
        self, followed: Followed, arguments: list[str]
    ) -> None:
        followed.is_green()

        assert followed.by_hand(*arguments) == 3

        assert followed.tracker.calls() == []

    def test_of_another_repositorys_push(
        self, followed: Followed, tmp_path: Path
    ) -> None:
        other = Repo(tmp_path, "PilotProjects")

        assert followed.by_hand(root=other.root) == 3

        assert "nothing here follows a push of PilotProjects" in followed.last_line


class TestAReadOfJenkins:
    @pytest.mark.parametrize(
        "unanswered",
        [
            pytest.param(fails("503 SERVICE UNAVAILABLE"), id="503"),
            pytest.param(fails("500 INTERNAL SERVER ERROR"), id="500"),
            hangs_up,
            resets,
            breaks_off,
        ],
    )
    def test_that_is_not_answered_is_made_again(
        self,
        followed: Followed,
        monkeypatch: pytest.MonkeyPatch,
        unanswered: Unanswered,
    ) -> None:
        # Longer than any host takes over the four reads: it is not what ends them.
        monkeypatch.setattr(followed.script, "PATIENCE", 30)
        followed.is_red()
        followed.jenkins.away = 3
        followed.jenkins.unanswered = unanswered

        assert followed.follow() == 1

        assert followed.list.exists()

    def test_that_is_refused_is_not(
        self, followed: Followed, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        followed.is_red()
        monkeypatch.setenv("JENKINS_TOKEN", "another")

        assert followed.follow() == 3

        assert len(followed.jenkins.asked) == 1


class TestTheTimeItTakes:
    @pytest.mark.parametrize(
        ("limit", "result"), [("BUILD_WAIT", None), ("ROLL_WAIT", "SUCCESS")]
    )
    def test_of_one_wait_is_limited(
        self,
        followed: Followed,
        monkeypatch: pytest.MonkeyPatch,
        limit: str,
        result: str | None,
    ) -> None:
        followed.has(MAIN, Build(342, followed.commit, result))
        followed.tracker.answers(f"{MAIN} --buildnr 342", "exec sleep 30")
        monkeypatch.setattr(followed.script, limit, 0.1)

        assert followed.follow() == 3

        assert "the tracker did not end within 0.1 s" in followed.printed

    def test_of_a_read_of_jenkins_is_limited(
        self, followed: Followed, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        followed.is_green()
        followed.jenkins.slow = 0.5
        monkeypatch.setattr(followed.script, "JENKINS_WAIT", 0.05)
        monkeypatch.setattr(followed.script, "PATIENCE", 0)

        assert followed.follow() == 3

        assert "it could not tell: TimeoutError" in followed.last_line

    def test_of_a_question_to_git_is_limited(
        self, followed: Followed, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        followed.has(MAIN, Build(343, followed.later, "SUCCESS"))
        hangs = tmp_path / "bin" / "git"
        hangs.write_text(
            '#!/bin/sh\ncase " $* " in *" fetch "*) exec sleep 30 ;; esac\n'
            f'exec {shutil.which("git")} "$@"\n'
        )
        hangs.chmod(0o755)
        monkeypatch.setattr(followed.script, "GIT_WAIT", 0.5)

        assert followed.follow() == 3

        assert "it could not tell: TimeoutExpired" in followed.last_line

    def test_in_all_is_limited_whatever_hangs(
        self, followed: Followed, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        followed.is_green()
        followed.tracker.answers(f"{MAIN} --buildnr 342", "exec sleep 30")
        monkeypatch.setattr(followed.script, "WHOLE", 0.5)

        assert followed.follow() == 3

        assert "it was not over within 0.5 s" in followed.last_line

    def test_has_room_for_a_build_superseded_in_its_last_minute_and_its_roll(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        script = load("follow-delivery", monkeypatch)
        cap = re.search(
            r"timeout\(time: (\d+), unit: 'MINUTES'\)",
            (ROOT / "Jenkinsfile").read_text(),
        )
        assert cap is not None
        appears, sees, rolls = 120, 120, 600
        assert appears + 2 * int(cap[1]) * 60 < script.BUILD_WAIT
        assert sees + rolls < script.ROLL_WAIT
        assert script.BUILD_WAIT + 2 * script.ROLL_WAIT < script.WHOLE
        assert script.WHOLE < 3 * 3600

    def test_has_two_minutes_for_a_jenkins_that_is_away(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        assert load("follow-delivery", monkeypatch).PATIENCE == 120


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
        followed.has(MAIN)
        for name, value in variables.items():
            monkeypatch.setenv(name, value.format(**commits))

        named = [argument.format(**commits) for argument in arguments]
        followed.by_hand(*named)

        assert f"--hash {commits[followed_one]} " in followed.tracker.calls(MAIN)[0]

    def test_is_one_of_the_repository_that_the_driver_names(
        self, followed: Followed, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        followed.is_green()
        monkeypatch.setenv("DEV_PUSH_REPO", str(followed.app.root))

        assert followed.by_hand(root=Repo(tmp_path, "PilotProjects").root) == 0


class TestAPushOfPilotDeploy:
    @pytest.fixture
    def commits(self, followed: Followed) -> list[str]:
        """The commits pushed, the newest first, each rolled, and their model."""
        values = "config/dev/values.yaml"
        commits = [followed.deploy.commit({values: tag}) for tag in "abc"][::-1]
        for commit in commits:
            followed.tracker.answers(f"--deploy PilotDeploy main {commit}", says(""))
        followed.has(DEPLOY_MODEL, Build(9, commits[0], "SUCCESS"))
        return commits

    def _follow(self, followed: Followed, commits: list[str]) -> int:
        return followed.follow(
            followed.deploy, f"{followed.deploy.first}..{commits[0]}"
        )

    def _asked(self, followed: Followed) -> list[str]:
        """The commits the tracker was asked for, in their order."""
        return [call.split()[3] for call in followed.tracker.calls("--deploy")]

    def test_is_followed_commit_by_commit_the_newest_first_and_then_its_model(
        self, followed: Followed, commits: list[str]
    ) -> None:
        assert self._follow(followed, commits) == 0

        assert followed.tracker.calls() == [
            f"--deploy PilotDeploy main {commit} --log-dir {followed.out}"
            for commit in commits
        ]
        assert followed.jenkins.asked == ["/job/AaC/job/PilotDeployDev/api/json"]

    @pytest.mark.parametrize(("tracked", "end"), [(6, 2), (3, 3), (1, 3)])
    def test_stops_at_the_first_commit_that_is_not_delivered(
        self, followed: Followed, commits: list[str], tracked: int, end: int
    ) -> None:
        followed.tracker.answers(
            f"--deploy PilotDeploy main {commits[1]}", says("", tracked)
        )

        assert self._follow(followed, commits) == end

        assert self._asked(followed) == commits[:2]
        assert followed.jenkins.asked == []

    def test_with_a_red_model_is_red_on_a_stage_that_has_it(
        self, followed: Followed, commits: list[str]
    ) -> None:
        followed.has(DEPLOY_MODEL, Build(9, commits[0]))

        assert self._follow(followed, commits) == 1

        assert "the architecture model's job alone" in followed.last_line
        assert not followed.list.exists()

    @pytest.mark.parametrize(
        ("syncs", "end"),
        [
            pytest.param([5, 5, 0], 0, id="that ends well"),
            pytest.param([5], 2, id="that fails again"),
            pytest.param([3], 3, id="that cannot be read"),
        ],
    )
    def test_that_changes_nothing_is_followed_as_the_sync_it_runs_again(
        self,
        followed: Followed,
        monkeypatch: pytest.MonkeyPatch,
        commits: list[str],
        syncs: list[int],
        end: int,
    ) -> None:
        monkeypatch.setattr(followed.script, "SYNC_PAUSE", 0.01)
        monkeypatch.setattr(followed.script, "ROLL_WAIT", 1)
        followed.tracker.answers(
            f"--deploy PilotDeploy main {commits[0]}", *(says("", s) for s in syncs)
        )
        docs = followed.deploy.commit({"README.md": "Another page.\n"})
        pushed = followed.deploy.commit()
        followed.has(DEPLOY_MODEL, Build(9, pushed, "SUCCESS"))

        assert followed.follow(followed.deploy, f"{docs}..{pushed}") == end

        assert set(self._asked(followed)) == {commits[0]}
        assert (len(self._asked(followed)) > 1) == (syncs[0] == 5)

    def test_that_changes_nothing_is_followed_once_with_what_it_stands_on(
        self, followed: Followed, commits: list[str]
    ) -> None:
        pushed = followed.deploy.commit()
        followed.has(DEPLOY_MODEL, Build(9, pushed, "SUCCESS"))

        assert self._follow(followed, [pushed, *commits]) == 0

        assert self._asked(followed) == commits


class TestABuildByItsNumber:
    @pytest.mark.parametrize(
        ("number", "end", "told"),
        [
            pytest.param(340, 1, 340, id="red"),
            pytest.param(341, 0, 341, id="green"),
            pytest.param(342, 0, None, id="skipped"),
            pytest.param(343, 1, 344, id="superseded"),
            pytest.param(339, 1, 344, id="superseded by one that was too"),
            pytest.param(338, 3, None, id="ended before its checkout"),
        ],
    )
    def test_is_read_alone(
        self, followed: Followed, number: int, end: int, told: int | None
    ) -> None:
        followed.has(
            MAIN,
            Build(338, ""),
            Build(339, followed.app.first, "NOT_BUILT", superseded_by=343),
            Build(340, followed.commit),
            Build(341, followed.commit, "SUCCESS"),
            Build(342, followed.later, "SUCCESS", SKIPPED),
            Build(343, followed.commit, "NOT_BUILT", superseded_by=344),
            Build(344, followed.later),
        )

        assert followed.by_hand("--build", str(number)) == end

        assert _numbers(followed) == ([str(told)] if told else [])
        assert followed.tracker.calls(MODEL) == []
        listed = followed.app.root / "tmp" / "delivery" / "failed-tests"
        assert listed.exists() == (end == 1)
