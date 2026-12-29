"""A push made for the run loop's driver (`scripts/push-delivery.py`): which go
through the roll check, what it is given, which are plain, and that each ends
whatever hangs. The pushes are real ones, to a repository beside. The cluster and
helm are a command of the test's own, whose render is the chart's templates with
the image of the dev stage's values; the roll check is one of the test's own too,
but for what it makes of the pods."""

import json
import re
import shutil
import sys
import tempfile
import time
from functools import cached_property
from pathlib import Path
from types import ModuleType

import pytest

from scripts.tests.rolled import (
    CRASHING,
    EVICTED,
    LEAVING,
    READY,
    SERVING,
    STARTING,
    core,
)
from scripts.tests.support import ROOT, Command, Repo, ends, git, load, run, says

PODS = (
    "iac kubectl -n pilot-dev get pods"
    " -l app.kubernetes.io/name in (pilot,pilot-core) --no-headers"
)
DEPLOYMENTS = "iac kubectl -n pilot-dev get deployments --no-headers"
STAGE = (
    "iac kubectl -n argocd-prd get application pilot-dev --request-timeout=10s -o json"
)
CHART_DEPS = "aac-tools chart-deps --repo"
HELM = "iac helm template"
"""What the script asks of the tool containers."""

NEVER = 30
"""Seconds the wait for a pod may take where the test expects it to end by
itself, and that a command takes which hangs."""
HANGS = f"exec sleep {NEVER}"

DEPLOYMENT = """\
---
kind: Deployment
metadata: {name: pilot}
spec:
  replicas: 1
  template:
    spec: {containers: [{name: pilot, image: "IMAGE"}]}
"""
CORE = """\
---
kind: Deployment
metadata: {name: pilot-core}
spec:
  replicas: 1
  template:
    spec: {containers: [{name: ui, image: "pilot-core-ui:1"}]}
"""
HELD_DOWN = {
    "chart/templates/deployment.yaml": DEPLOYMENT.replace("replicas: 1", "replicas: 0"),
    "chart/templates/core.yaml": CORE.replace("replicas: 1", "replicas: 0"),
}
"""The chart of a stage whose values hold it down for a move of data."""
OTHER = """\
---
kind: Deployment
metadata: {name: lamp}
spec:
  template:
    spec: {containers: [{name: lamp, image: "lamp:1"}]}
"""
CHART = {
    "chart/templates/deployment.yaml": DEPLOYMENT,
    "chart/templates/core.yaml": CORE,
    "chart/templates/absent.yaml": "---\n# Nothing on this stage.\n",
    "chart/templates/other.yaml": OTHER,
    "config/dev/values.yaml": "image: pilot:dev-1\n",
    "config/prd/values.yaml": "image: pilot:dev-1\n",
}

RUNNING = "lamp         1\npilot        1\npilot-core   1\n"
"""The stage's Deployments as `kubectl` lists them, each with how many pods it is to
have."""

FILL = """\
for folder; do :; done
case $folder in
    /tmp/pilot-render.*) mkdir "$folder/chart/charts" ;;
    *) echo "no folder the containers share: $folder" >&2; exit 1 ;;
esac
exit 0
"""
"""`chart-deps`, which gives the chart in the folder its dependencies. The tool
containers share /tmp with this one."""

RENDER = f"""\
for chart; do :; done
folder=${{chart%/chart}}
asked="iac helm template pilot-dev --namespace pilot-dev\\
 --set hook.repo=https://github.com/pvginkel/PilotDeploy.git\\
 --set hook.revision={"0" * 40} --set hook.stage=dev\\
 --set hook.namespace=pilot-dev --values $folder/config/dev/values.yaml $chart"
if [ "$*" != "$asked" ]; then echo "not Argo CD's render: $*" >&2; exit 1; fi
if [ ! -d "$chart/charts" ]; then echo "no dependencies in charts/" >&2; exit 1; fi
image=$(sed -n 's/^image: //p' "$folder/config/dev/values.yaml")
sed "s/IMAGE/$image/" "$chart"/templates/*.yaml
exit 0
"""
"""`helm`, which renders with what the stage's Application passes and no other
parameters, and as the real one only a chart whose dependencies are there."""

_CHECK = """\
#!/usr/bin/env python3
import subprocess
import sys
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

if __name__ != "__main__":
    exec(compile(Path({real!r}).read_text(), {real!r}, "exec"))
else:
    spec = spec_from_file_location("roll_check", {real!r})
    check = sys.modules["roll_check"] = module_from_spec(spec)
    spec.loader.exec_module(check)
    if len(check._old_pods(check._first_listing())) < len(check.WATCHED):
        sys.exit(4)
    Path({asked!r}).write_text(" ".join(sys.argv[1:]))
    subprocess.run(sys.argv[sys.argv.index("--") + 1 :], check=True)
    sys.exit({end})
"""
"""The real check as a module. Run, it takes a pod to watch as the real one does,
notes what it was asked, makes the push and ends as it is told."""


class Delivery:
    """The two repositories, the cluster, and a push of either."""

    def __init__(
        self, folder: Path, script: ModuleType, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        self.folder = folder
        self.script = script
        self._monkeypatch = monkeypatch
        self._asked = folder / "asked"
        self._check = folder / "roll-check.py"
        self.check_ends(0)
        monkeypatch.setattr(script, "ROLL_CHECK", self._check)
        monkeypatch.setattr(script, "POD_INTERVAL", 0)
        monkeypatch.setenv("DEV_DELIVERY_DIR", str(folder / "delivery"))
        self.cexec = Command(folder, "cexec", monkeypatch)
        self.cexec.answers(PODS, says(SERVING + core(SERVING)))
        self.cexec.answers(DEPLOYMENTS, says(RUNNING))
        self.cexec.answers(CHART_DEPS, FILL)
        self.cexec.answers(HELM, RENDER)

    @cached_property
    def app(self) -> Repo:
        return Repo(self.folder, "PilotApp")

    @cached_property
    def deploy(self) -> Repo:
        """Whose first commit is the one the stage last synced."""
        deploy = Repo(self.folder, "PilotDeploy", CHART)
        self.cexec.answers(STAGE, says(self.synced(deploy.first)))
        return deploy

    def synced(self, commit: str) -> str:
        """What the stage's Application says once it synced the commit."""
        history = [{"revision": "0" * 40}, {"revision": commit}]
        return json.dumps({"status": {"history": history}})

    def check_ends(self, end: int) -> None:
        """Has the roll check end so."""
        real = str(ROOT / "scripts" / "roll-check.py")
        text = _CHECK.format(real=real, asked=str(self._asked), end=end)
        self._check.write_text(text)
        self._check.chmod(0o755)

    def asks_for(self, repo: Repo, commit: str) -> None:
        """Sets the push the driver asks for."""
        self._monkeypatch.setenv("DEV_PUSH_REPO", str(repo.root))
        self._monkeypatch.setenv("DEV_PUSH_BRANCH", "main")
        self._monkeypatch.setenv("DEV_PUSH_COMMIT", commit)
        self._monkeypatch.chdir(self.folder)

    def push(self, repo: Repo, commit: str, *listings: str, within: int = NEVER) -> int:
        """The exit of a push as the driver asks for it, with what the listings
        of the pods give in turn, the last one ever after."""
        if listings:
            self.cexec.answers(PODS, *listings)
        self._monkeypatch.setattr(self.script, "STANDS_WITHIN", within)
        self.asks_for(repo, commit)
        return run(self.script, self._monkeypatch)

    @property
    def checked(self) -> str | None:
        """What the roll check was asked, or None where it was not run."""
        return self._asked.read_text() if self._asked.exists() else None


@pytest.fixture
def delivery(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Delivery:
    script = load("push-delivery", monkeypatch)
    # The script puts the check there itself, for good.
    monkeypatch.setitem(sys.modules, "roll_check", ModuleType("roll_check"))
    return Delivery(tmp_path, script, monkeypatch)


class TestAPushOfPilotApp:
    def test_goes_through_the_roll_check_as_the_commit_gated_alone(
        self, delivery: Delivery
    ) -> None:
        gated = delivery.app.commit()
        delivery.app.commit(message="Gained since")

        assert delivery.push(delivery.app, gated) == 0

        assert delivery.app.on_origin() == gated
        assert delivery.checked == (
            f"-- git -C {delivery.app.root} push origin {gated}:refs/heads/main"
        )

    def test_goes_to_the_branch_the_driver_names(
        self, delivery: Delivery, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        commit = delivery.app.commit()
        delivery.asks_for(delivery.app, commit)
        monkeypatch.setenv("DEV_PUSH_BRANCH", "aside")

        assert run(delivery.script, monkeypatch) == 0

        assert git(delivery.app.origin, "rev-parse", "aside") == commit
        assert delivery.app.on_origin() == delivery.app.first

    def test_by_hand_is_of_the_head_of_main(
        self, delivery: Delivery, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        head = delivery.app.commit()
        git(delivery.app.root, "checkout", "--quiet", "-b", "aside")
        delivery.app.commit()
        monkeypatch.chdir(delivery.app.root)

        assert run(delivery.script, monkeypatch) == 0

        assert delivery.app.on_origin() == head

    @pytest.mark.parametrize("end", [0, 3, 12])
    def test_ends_as_the_roll_check_does(self, delivery: Delivery, end: int) -> None:
        delivery.check_ends(end)

        assert delivery.push(delivery.app, delivery.app.commit()) == end


class TestAPushOfPilotDeploy:
    @pytest.mark.parametrize(
        "change",
        [
            pytest.param(
                {"config/dev/values.yaml": "image: pilot:dev-2\n"}, id="value"
            ),
            pytest.param(
                {
                    "chart/templates/deployment.yaml": DEPLOYMENT.replace(
                        "name: pilot,", "name: pilot, tty: true,"
                    )
                },
                id="template",
            ),
            pytest.param(
                {"chart/templates/core.yaml": CORE.replace("ui:1", "ui:2")},
                id="Core's alone",
            ),
        ],
    )
    def test_that_changes_a_pod_goes_through_the_roll_check_for_a_rolls_time(
        self, delivery: Delivery, change: dict[str, str]
    ) -> None:
        commit = delivery.deploy.commit(change)

        assert delivery.push(delivery.deploy, commit) == 0

        assert delivery.deploy.on_origin() == commit
        assert delivery.checked == (
            f"--timeout 900 -- git -C {delivery.deploy.root}"
            f" push origin {commit}:refs/heads/main"
        )

    @pytest.mark.parametrize(
        "change",
        [
            pytest.param({"README.md": "Another page.\n"}, id="a page"),
            pytest.param(
                {"config/prd/values.yaml": "image: pilot:dev-2\n"}, id="production's"
            ),
            pytest.param(
                {"chart/templates/other.yaml": OTHER.replace("lamp:1", "lamp:2")},
                id="another Deployment",
            ),
            pytest.param(
                {
                    "chart/templates/deployment.yaml": DEPLOYMENT.replace(
                        "replicas: 1", "replicas: 2"
                    )
                },
                id="this one outside its pod",
            ),
            pytest.param(
                {
                    "chart/templates/core.yaml": CORE.replace(
                        "replicas: 1", "replicas: 2"
                    )
                },
                id="Core's outside its pod",
            ),
        ],
    )
    def test_that_leaves_both_pods_is_a_plain_push(
        self,
        delivery: Delivery,
        monkeypatch: pytest.MonkeyPatch,
        change: dict[str, str],
    ) -> None:
        # A folder the tool containers do not have.
        monkeypatch.setattr(tempfile, "tempdir", str(delivery.folder))
        commit = delivery.deploy.commit(change)
        delivery.deploy.commit(message="Gained since")

        assert delivery.push(delivery.deploy, commit) == 0

        assert delivery.deploy.on_origin() == commit
        assert delivery.checked is None

    @pytest.mark.parametrize(
        ("change", "down"),
        [
            pytest.param(HELD_DOWN, "pilot and pilot-core", id="the stage held down"),
            pytest.param(
                HELD_DOWN | {"config/dev/values.yaml": "image: pilot:dev-2\n"},
                "pilot and pilot-core",
                id="with another image",
            ),
            pytest.param(
                {"chart/templates/core.yaml": HELD_DOWN["chart/templates/core.yaml"]},
                "pilot-core",
                id="Core alone held down",
            ),
            pytest.param(
                {"chart/templates/core.yaml": "---\n# No image of it is pinned.\n"},
                "pilot-core",
                id="Core taken off",
            ),
        ],
    )
    def test_that_takes_the_pods_of_one_away_is_plain_and_at_once(
        self,
        delivery: Delivery,
        capsys: pytest.CaptureFixture[str],
        change: dict[str, str],
        down: str,
    ) -> None:
        commit = delivery.deploy.commit(change)

        # A roll is under way, which nobody waits for.
        rolling = says(LEAVING + core(READY))
        assert delivery.push(delivery.deploy, commit, rolling) == 0

        assert delivery.deploy.on_origin() == commit
        assert delivery.checked is None
        assert delivery.cexec.calls(PODS) == []
        said = capsys.readouterr().out
        assert f"{commit[:12]} gives {down} no pod on pilot-dev: a plain push" in said

    def test_by_hand_is_judged_from_any_folder_of_it(
        self, delivery: Delivery, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        commit = delivery.deploy.commit({"README.md": "Another page.\n"})
        monkeypatch.chdir(delivery.deploy.root / "chart")

        assert run(delivery.script, monkeypatch) == 0

        assert delivery.deploy.on_origin() == commit
        assert delivery.checked is None

    def test_is_judged_from_the_commit_the_stage_last_synced(
        self, delivery: Delivery
    ) -> None:
        delivery.deploy.commit({"config/dev/values.yaml": "image: pilot:dev-2\n"})
        git(delivery.deploy.root, "push", "--quiet", "origin", "main")
        commit = delivery.deploy.commit({"README.md": "Another page.\n"})

        assert delivery.push(delivery.deploy, commit) == 0

        assert delivery.checked is not None

    def test_is_judged_once_the_roll_under_way_has_ended(
        self, delivery: Delivery
    ) -> None:
        theirs = {"config/dev/values.yaml": "image: pilot:dev-2\n"}
        synced = delivery.deploy.commit(theirs)
        git(delivery.deploy.root, "push", "--quiet", "origin", "main")
        commit = delivery.deploy.commit({"README.md": "Another page.\n"})
        stage = delivery.folder / "stage"
        stage.write_text(delivery.synced(delivery.deploy.first))
        delivery.cexec.answers(STAGE, f"cat {stage}; exit 0")
        (delivery.folder / "then").write_text(delivery.synced(synced))
        lands = f"cp {delivery.folder}/then {stage}; {says(READY + core(READY))}"
        under_way = says(LEAVING + core(READY))

        assert delivery.push(delivery.deploy, commit, under_way, lands) == 0

        assert delivery.deploy.on_origin() == commit
        assert delivery.checked is None

    def test_refused_by_origin_gives_gits_exit(self, delivery: Delivery) -> None:
        theirs = delivery.deploy.commit({"README.md": "Theirs.\n"})
        git(delivery.deploy.root, "push", "--quiet", "origin", "main")
        git(delivery.deploy.root, "reset", "--quiet", "--hard", delivery.deploy.first)
        commit = delivery.deploy.commit({"README.md": "Ours.\n"})

        assert delivery.push(delivery.deploy, commit) == 1

        assert delivery.deploy.on_origin() == theirs

    @pytest.mark.parametrize(
        ("fails", "answer", "change"),
        [
            pytest.param(STAGE, "exit 1", {}, id="the stage"),
            pytest.param(STAGE, says("Sorry\n"), {}, id="the stage, with no JSON"),
            pytest.param(STAGE, says('{"status": {}}'), {}, id="one never synced"),
            pytest.param(CHART_DEPS, "exit 1", {}, id="its dependencies"),
            pytest.param(HELM, "exit 1", {}, id="helm"),
            pytest.param(HELM, f"({RENDER}); exit 1", {}, id="helm, part of it"),
            pytest.param(HELM, says("a: b: c"), {}, id="helm, with no YAML"),
            pytest.param(
                None,
                "",
                {"chart/templates/deployment.yaml": OTHER},
                id="no Deployment",
            ),
        ],
    )
    def test_that_cannot_be_judged_is_not_made(
        self,
        delivery: Delivery,
        capsys: pytest.CaptureFixture[str],
        fails: str | None,
        answer: str,
        change: dict[str, str],
    ) -> None:
        commit = delivery.deploy.commit(change)
        if fails:
            delivery.cexec.answers(fails, answer)

        assert delivery.push(delivery.deploy, commit) == 4

        assert delivery.deploy.on_origin() == delivery.deploy.first
        assert "nothing is pushed" in capsys.readouterr().out


either = pytest.mark.parametrize("cores", [False, True], ids=["today's", "Core's"])


def _listing(pods: str, cores: bool) -> str:
    """The pods as those of either Deployment, with the other's serving beside."""
    return says(SERVING + core(pods) if cores else pods + core(SERVING))


class TestThePodsToWatch:
    """Each state that a Deployment of one replica under `Recreate` can be in,
    either of the two. A push may be what mends it, so each lets one out at the
    first try."""

    @either
    @pytest.mark.parametrize(
        "beside",
        [
            pytest.param("", id="alone"),
            pytest.param(EVICTED, id="beside an evicted one"),
            pytest.param(LEAVING, id="beside one that terminates"),
        ],
    )
    def test_that_are_ready_are_watched_at_once(
        self, delivery: Delivery, beside: str, cores: bool
    ) -> None:
        commit = delivery.app.commit()
        listing = _listing(beside + READY, cores)

        assert delivery.push(delivery.app, commit, listing) == 0

        assert delivery.app.on_origin() == commit
        assert delivery.checked is not None

    @either
    def test_are_waited_for_while_a_roll_is_under_way(
        self, delivery: Delivery, cores: bool
    ) -> None:
        roll = [LEAVING, "", STARTING, LEAVING + STARTING, READY]
        listings = [says("", 1), *(_listing(pods, cores) for pods in roll)]
        commit = delivery.app.commit()

        assert delivery.push(delivery.app, commit, *listings) == 0

        # The roll check's own listing follows them.
        assert len(delivery.cexec.calls(PODS)) == len(listings) + 1
        assert delivery.checked is not None

    @either
    @pytest.mark.parametrize("evicted", ["", EVICTED], ids=["alone", "evicted beside"])
    @pytest.mark.parametrize(
        ("pods", "watched"),
        [
            pytest.param("", False, id="no pod"),
            pytest.param(STARTING, True, id="one that does not start"),
            pytest.param(CRASHING, True, id="one that crashes"),
            pytest.param(LEAVING, True, id="one that does not end"),
            pytest.param(LEAVING + STARTING, False, id="that one and its successor"),
        ],
    )
    def test_of_which_one_never_gets_ready_hold_no_push(
        self, delivery: Delivery, pods: str, watched: bool, evicted: str, cores: bool
    ) -> None:
        commit = delivery.app.commit()
        listing = _listing(evicted + pods, cores)

        assert delivery.push(delivery.app, commit, listing, within=0) == 0

        assert delivery.app.on_origin() == commit
        assert (delivery.checked is not None) == watched

    def test_that_no_listing_told_of_hold_the_push(
        self, delivery: Delivery, capsys: pytest.CaptureFixture[str]
    ) -> None:
        commit = delivery.app.commit()

        assert delivery.push(delivery.app, commit, says("", 1), within=0) == 4

        assert delivery.app.on_origin() == delivery.app.first
        assert "nothing is pushed" in capsys.readouterr().out

    @pytest.mark.parametrize(("pods", "end"), [("", 0), (CRASHING + core(SERVING), 4)])
    def test_are_told_by_the_last_listing_that_answered(
        self, delivery: Delivery, pods: str, end: int
    ) -> None:
        commit = delivery.app.commit()
        listings = [says(pods), says("", 1)]

        # The roll check's own listing does not answer.
        assert delivery.push(delivery.app, commit, *listings, within=1) == end

        assert (delivery.app.on_origin() == commit) == (end == 0)

    def test_cannot_be_asked_for_without_cexec(
        self,
        delivery: Delivery,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        commit = delivery.app.commit()
        found = delivery.folder / "git-alone"
        found.mkdir()
        (found / "git").symlink_to(str(shutil.which("git")))
        monkeypatch.setenv("PATH", str(found))
        began = time.monotonic()

        assert delivery.push(delivery.app, commit) == 4

        assert time.monotonic() - began < NEVER

        assert delivery.app.on_origin() == delivery.app.first
        assert "nothing is pushed" in capsys.readouterr().out


class TestAStageThatIsHeldDown:
    """Neither Deployment is to have a pod, so nobody waits for one."""

    @pytest.fixture(params=["held down", "Core alone held down", "with no Core yet"])
    def held(self, request: pytest.FixtureRequest, delivery: Delivery) -> Delivery:
        deployments = {
            "held down": RUNNING.replace("pilot        1", "pilot        0").replace(
                "pilot-core   1", "pilot-core   0"
            ),
            "Core alone held down": RUNNING.replace("core   1", "core   0"),
            "with no Core yet": RUNNING.replace("pilot-core   1\n", ""),
        }
        delivery.cexec.answers(DEPLOYMENTS, says(deployments[request.param]))
        return delivery

    def test_takes_a_push_of_pilotapp_plainly_and_at_once(
        self, held: Delivery, capsys: pytest.CaptureFixture[str]
    ) -> None:
        commit = held.app.commit()

        assert held.push(held.app, commit, says("")) == 0

        assert held.app.on_origin() == commit
        assert held.checked is None
        assert held.cexec.calls(PODS) == []
        said = capsys.readouterr().out
        assert "pilot-core no pod, as a stage that is held down" in said

    def test_takes_the_push_that_starts_it_plainly_and_at_once(
        self, held: Delivery
    ) -> None:
        held.deploy.commit(HELD_DOWN)
        git(held.deploy.root, "push", "--quiet", "origin", "main")
        commit = held.deploy.commit(CHART)

        assert held.push(held.deploy, commit, says("")) == 0

        assert held.deploy.on_origin() == commit
        assert held.checked is None
        assert held.cexec.calls(PODS) == []

    def test_is_known_once_the_cluster_answers(self, delivery: Delivery) -> None:
        commit = delivery.app.commit()
        none = RUNNING.replace("1", "0")
        delivery.cexec.answers(DEPLOYMENTS, says("", 1), says(RUNNING), says(none))

        assert delivery.push(delivery.app, commit, says("")) == 0

        assert delivery.app.on_origin() == commit
        assert len(delivery.cexec.calls(DEPLOYMENTS)) == 3


class TestWhateverHangs:
    @pytest.mark.parametrize("asked", [STAGE, CHART_DEPS, HELM])
    def test_before_the_push_holds_it(self, delivery: Delivery, asked: str) -> None:
        commit = delivery.deploy.commit()
        delivery.cexec.answers(asked, HANGS)
        vars(delivery.script).update(LIMIT=2)
        began = time.monotonic()

        assert delivery.push(delivery.deploy, commit) == 4

        assert time.monotonic() - began < NEVER
        assert delivery.deploy.on_origin() == delivery.deploy.first

    def test_in_a_plain_push_ends_it(
        self, delivery: Delivery, capsys: pytest.CaptureFixture[str]
    ) -> None:
        commit = delivery.deploy.commit()
        hook = delivery.deploy.root / ".git" / "hooks" / "pre-push"
        hook.parent.mkdir(exist_ok=True)
        hook.write_text(f"#!/bin/sh\n{HANGS}\n")
        hook.chmod(0o755)
        vars(delivery.script).update(LIMIT=4)

        assert delivery.push(delivery.deploy, commit) == 5

        assert "the push was cut off after 4 s" in capsys.readouterr().out

    def test_it_all_ends_before_the_drivers_three_hours(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        script = load("push-delivery", monkeypatch)
        check = load("roll-check", monkeypatch)
        listing = check.LIST_LIMIT + check.LIST_INTERVAL
        # Each look is two listings, the Deployments' and that of the pods.
        look = 2 * check.LIST_LIMIT
        waits = script.STANDS_WITHIN + look + script.POD_INTERVAL + look
        first = check.FIRST_LISTING_TRIES * check.LIST_LIMIT + check.MEASURING_WITHIN
        pushes = 3 * check.LIMIT
        # The gap opens in the window's last listing, and the site comes back in the
        # last one that waits for it.
        opens = check.WINDOW + check.LIST_LIMIT + (check.SERVES - check.CLOCKS).seconds
        ends = check.BACK_WITHIN + listing + check.SETTLE + listing
        reads_end = len(check.PROBES) * (check.PROBE_TIMEOUT + 1)

        by_hand = 2 * script.LIMIT
        in_all = by_hand + waits + first + pushes + opens + ends + reads_end

        assert script.POD_INTERVAL == check.LIST_INTERVAL
        assert in_all == ((2 * 60) + 54) * 60 + 55

    def test_no_wait_is_shorter_than_what_it_waits_for(
        self, delivery: Delivery
    ) -> None:
        check = delivery.script._roll_check()
        argo_sees, argo_rolls = 120, 600
        roll = argo_sees + argo_rolls + check.SETTLE

        assert delivery.script.STANDS_WITHIN > argo_rolls
        assert roll < check.ROLL_WINDOW
        assert check.APPEARS_WITHIN + 2 * check.BUILD_LONGEST + roll < check.WINDOW


def test_arguments_push_nothing(
    delivery: Delivery, monkeypatch: pytest.MonkeyPatch
) -> None:
    delivery.app.commit()
    monkeypatch.chdir(delivery.app.root)

    assert run(delivery.script, monkeypatch, "main") == 2

    assert delivery.app.on_origin() == delivery.app.first


class TestAsAProcess:
    """With the real roll check, which ends before it reads a site where it has no
    pod to watch."""

    def test_it_ends_as_a_plain_push_does(self, delivery: Delivery) -> None:
        delivery.asks_for(delivery.deploy, delivery.deploy.commit())

        assert ends("push-delivery").returncode == 0

        git(delivery.deploy.root, "reset", "--quiet", "--hard", delivery.deploy.first)
        delivery.asks_for(delivery.deploy, delivery.deploy.commit(message="Late"))

        assert ends("push-delivery").returncode == 1

    def test_it_ends_as_the_roll_check_does(self, delivery: Delivery) -> None:
        delivery.asks_for(delivery.app, delivery.app.commit())
        delivery.cexec.answers(PODS, says(SERVING + core(SERVING)), says(""))

        ended = ends("push-delivery")

        assert ended.returncode == 4
        assert re.search(r"^roll-check: no check", ended.stdout, re.M)
        assert delivery.app.on_origin() == delivery.app.first
