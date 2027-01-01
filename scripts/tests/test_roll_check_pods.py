"""The pods that the roll check watches (`scripts/roll-check.py`), today's app's and
Core's: which of each Deployment it takes, one that ends outside a roll, and the one
gap that the rolls of a push make, of either Deployment or of both. The stage is
that of the check's other tests."""

from collections.abc import Callable, Generator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from scripts.tests.rolled import (
    AGAIN,
    AGAIN_STARTING,
    COMPLETED,
    CRASHING,
    DOWN,
    EVICTED,
    GAP,
    LEAVING,
    READY,
    ROLL,
    SERVING,
    SHELL_ALONE,
    STARTING,
    STUCK,
    UP,
    Stage,
    Step,
    checking,
    core,
)
from scripts.tests.support import git, load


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
    with checking(stage, script, monkeypatch) as check:
        yield check


def _at(clock: str) -> datetime:
    return datetime.fromisoformat(f"2026-12-23T{clock}Z").astimezone(UTC)


def _ago(seconds: int) -> datetime:
    return datetime.now(UTC) - timedelta(seconds=seconds)


either = pytest.mark.parametrize("cores", [False, True], ids=["today's", "Core's"])
"""The pods of either Deployment, with the other's standing beside."""


def _whose(cores: bool, *steps: Step) -> list[Step]:
    return [step.swapped if cores else step for step in steps]


class TestTheTwoPods:
    """Today's app's and Core's, of which a push rolls both or one alone. The site
    needs both."""

    @pytest.mark.parametrize(
        ("roll", "new", "said"),
        [
            pytest.param(
                [
                    step._replace(site=SHELL_ALONE) if step.site == DOWN else step
                    for step in ROLL
                ],
                "pilot-new\n",
                "the old pod pilot-core-old stands: pilot-core did not roll",
                id="today's alone, the shell up",
            ),
            pytest.param(
                _whose(True, *ROLL),
                "pilot-core-new\n",
                "the old pod pilot-old stands: pilot did not roll",
                id="Core's alone",
            ),
            pytest.param(
                [step._replace(core=core(step.pods or "")) for step in ROLL],
                "pilot-new\npilot-core-new\n",
                "the old pod pilot-core-old is gone; the new pod: pilot-core-new",
                id="both",
            ),
        ],
    )
    def test_make_one_gap_whichever_rolls(
        self,
        stage: Stage,
        check: Callable[..., int],
        capsys: pytest.CaptureFixture[str],
        roll: list[Step],
        new: str,
        said: str,
    ) -> None:
        stage.play(*roll)

        assert check() == 0

        assert said in capsys.readouterr().out
        assert (stage.out / "old").read_text() == "pilot-old\npilot-core-old\n"
        assert (stage.out / "new").read_text() == new

    @either
    def test_make_a_gap_from_the_first_that_ends_to_the_last_that_is_ready(
        self,
        stage: Stage,
        check: Callable[..., int],
        capsys: pytest.CaptureFixture[str],
        cores: bool,
    ) -> None:
        # Listed leaving while the site is still up, as in GAP.
        first = [LEAVING, "", STARTING, READY, READY, READY, READY]
        last = [SERVING, SERVING, SERVING, LEAVING, "", STARTING, READY]
        todays, cores_own = (last, first) if cores else (first, last)
        sites = [UP, DOWN, DOWN, DOWN, DOWN, UP, UP]
        stage.play(
            Step(SERVING),
            *(
                Step(pods, site, core(beside))
                for pods, site, beside in zip(todays, sites, cores_own, strict=True)
            ),
        )

        assert check() == 0

        assert "the site was down for" in capsys.readouterr().out

    @pytest.mark.parametrize(
        ("end", "unready"),
        [
            pytest.param(Step(STARTING, UP, core(READY)), "pilot", id="today's"),
            pytest.param(Step(READY, UP, core(STARTING)), "pilot-core", id="Core's"),
            pytest.param(
                Step(STARTING, UP, core(STARTING)), "pilot and pilot-core", id="both"
            ),
        ],
    )
    def test_are_both_ready_where_both_rolled_whatever_the_site_answers(
        self,
        stage: Stage,
        check: Callable[..., int],
        capsys: pytest.CaptureFixture[str],
        end: Step,
        unready: str,
    ) -> None:
        stage.play(
            Step(SERVING), Step(LEAVING, UP, core(LEAVING)), Step("", UP, ""), end
        )

        assert check() == 12

        said = f"the roll did not end: no new pod of {unready} got ready\n"
        assert said in capsys.readouterr().out

    @either
    def test_have_both_ended_where_the_termination_of_one_does_not(
        self,
        stage: Stage,
        check: Callable[..., int],
        capsys: pytest.CaptureFixture[str],
        cores: bool,
    ) -> None:
        ended = Step(READY, DOWN, core(LEAVING))
        if cores:
            ended = Step(LEAVING, DOWN, core(READY))
        stage.play(Step(SERVING), Step(LEAVING, UP, core(LEAVING)), ended)

        assert check() == 2

        printed = capsys.readouterr().out
        stays = "pilot-old" if cores else "pilot-core-old"
        assert f"the old pod {stays} is terminating, and not gone" in printed

    def test_open_the_gap_with_the_first_and_are_gone_with_the_last(
        self, script: ModuleType
    ) -> None:
        def roll(opened: str | None, gone: str | None) -> Any:
            return script.Roll(
                "pilot",
                "pilot-old",
                "5d8f",
                {"pilot-old"},
                _at("11:49:00"),
                opened and _at(opened),
                gone and _at(gone),
            )

        def gap(*rolls: Any) -> tuple[datetime | None, datetime | None]:
            both = script.Rolls(list(rolls))
            return both.opened, both.gone

        early, late = roll("11:50:01", "11:50:20"), roll("11:50:03", "11:50:50")
        stands, leaves = roll(None, None), roll("11:50:02", None)

        assert gap(stands, stands) == (None, None)
        assert gap(stands, late) == (_at("11:50:03"), _at("11:50:50"))
        assert gap(late, early) == (_at("11:50:01"), _at("11:50:50"))
        assert gap(late, leaves) == (_at("11:50:02"), None)

    @pytest.mark.parametrize(
        ("others", "over"),
        [
            pytest.param({"opened": None}, True, id="alone"),
            pytest.param({"ready": True}, True, id="and the other's"),
            pytest.param({"ready": False}, False, id="and the other's to come"),
        ],
    )
    def test_are_watched_until_each_that_rolled_is_ready(
        self, script: ModuleType, others: dict[str, Any], over: bool
    ) -> None:
        def roll(**has: Any) -> Any:
            opened = {"opened": _ago(60)} | has
            return script.Roll("pilot", "pilot-old", "5d8f", set(), _ago(90), **opened)

        back = dict.fromkeys(script.PROBES, _ago(script.SETTLE + 1))
        rolls = script.Rolls([roll(ready=True), roll(**others)])

        assert rolls.over(script.Reads(returns=back)) == over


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
    @either
    def test_opens_no_gap(
        self, stage: Stage, check: Callable[..., int], end: list[str], cores: bool
    ) -> None:
        steps = [Step(SERVING), *(Step(pods, DOWN) for pods in end), Step(AGAIN)]
        stage.play(*_whose(cores, *steps))
        stands = "tail -n 2 pods | grep -q 'again .* True'"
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


class TestThePodToWatch:
    """The first listing, in each state that a Deployment of one replica under
    `Recreate` can be in, either of the two."""

    @either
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
        self,
        stage: Stage,
        check: Callable[..., int],
        pods: str,
        watched: str,
        cores: bool,
    ) -> None:
        stage.play(*_whose(cores, Step(pods)))

        check(stage.tracker(1, "FAILURE"))

        assert git(stage.origin, "rev-parse", "main") == stage.pushed
        both = ["pilot-old", core(watched)] if cores else [watched, "pilot-core-old"]
        assert (stage.out / "old").read_text().split() == both

    @either
    @pytest.mark.parametrize(
        "pods",
        [
            pytest.param("", id="no pod"),
            pytest.param(EVICTED, id="an evicted one"),
            pytest.param(COMPLETED, id="a completed one"),
            pytest.param(STUCK + STARTING, id="one that terminates and its successor"),
        ],
    )
    def test_is_missing_and_nothing_is_pushed(
        self,
        stage: Stage,
        check: Callable[..., int],
        capsys: pytest.CaptureFixture[str],
        pods: str,
        cores: bool,
    ) -> None:
        stage.play(*_whose(cores, Step(pods)))

        assert check() == 4

        lacks = "pilot-core" if cores else "pilot"
        assert f"no pod of {lacks} to watch\n" in capsys.readouterr().out
        assert git(stage.origin, "rev-parse", "main") != stage.pushed

    def test_is_missing_where_the_listing_failed(
        self, stage: Stage, check: Callable[..., int]
    ) -> None:
        stage.play(Step(None))

        assert check() == 4

        assert git(stage.origin, "rev-parse", "main") != stage.pushed

    def test_gives_way_to_a_new_one_that_no_pod_beside_it_is_taken_for(
        self, stage: Stage, check: Callable[..., int]
    ) -> None:
        beside = EVICTED + STUCK
        stage.play(*(Step(beside + (step.pods or ""), step.site) for step in GAP))

        assert check() == 12

        assert (stage.out / "new").read_text() == "pilot-new\n"
