"""A push made for the run loop's driver (`scripts/push-delivery.py`): which go
through the roll check, what it is given and what is kept of it, and which are
plain. The pushes are real ones, to a repository beside. The cluster and helm are
a command of the test's own, whose render is the chart's templates with the image
of the values it is given; the roll check is one of the test's own too, but for
its listing of the pods."""

import json
import sys
from functools import cached_property
from pathlib import Path
from types import ModuleType

import pytest

from tests.scripts.support import ROOT, Command, Repo, git, load, run, says

SERVING = "pilot-old   Running   true,true,true   True   <none>   <none>\n"
LEAVING = "pilot-old   Running   true,true,true   True   2026-12-23T11:51:19Z   70\n"
STARTING = "pilot-new   Pending   false,false,false   False   <none>   <none>\n"
READY = "pilot-new   Running   true,true,true   True   <none>   <none>\n"
"""The pods as `kubectl` lists them for the roll check."""

NEVER = 30
"""Seconds the wait for a pod may take where the test expects it to end by
itself."""

DEPLOYMENT = """\
---
kind: Deployment
metadata: {name: pilot}
spec:
  replicas: 1
  template:
    spec: {containers: [{name: pilot, image: "IMAGE"}]}
"""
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
    "chart/templates/other.yaml": OTHER,
    "config/dev/values.yaml": "image: pilot:dev-1\n",
    "config/prd/values.yaml": "image: pilot:dev-1\n",
}

RENDER = """\
while [ $# -gt 1 ]; do
    if [ "$1" = --values ]; then values=$2; fi
    shift
done
image=$(sed -n 's/^image: //p' "$values")
sed "s/IMAGE/$image/" "$1"/templates/*.yaml
exit 0
"""

_CHECK = """\
#!/usr/bin/env python3
import subprocess
import sys
from pathlib import Path

if __name__ != "__main__":
    exec(compile(Path({real!r}).read_text(), {real!r}, "exec"))
else:
    rolled = Path({rolled!r})
    rolled.mkdir(parents=True)
    (rolled / "asked").write_text(" ".join(sys.argv[1:]))
    subprocess.run(sys.argv[sys.argv.index("--") + 1 :], check=True)
    sys.exit({end})
"""
"""The real check's listing as a module. Run, it notes what it was asked in its
folder, makes the push and ends as it is told."""


class Delivery:
    """The two repositories, the cluster, and a push of either."""

    def __init__(
        self, folder: Path, script: ModuleType, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        self.folder = folder
        self.kept = folder / "delivery" / "roll"
        self.script = script
        self._monkeypatch = monkeypatch
        self._rolled = folder / "tmp" / "roll"
        self._check = folder / "roll-check.py"
        self.check_ends(0)
        monkeypatch.setattr(script, "ROLL_CHECK", self._check)
        monkeypatch.setattr(script, "ROLLED", self._rolled)
        monkeypatch.setattr(script, "POD_INTERVAL", 0)
        monkeypatch.setenv("DEV_DELIVERY_DIR", str(folder / "delivery"))
        self.cexec = Command(folder, "cexec", monkeypatch)
        self.cexec.answers("chart-deps", "exit 0")
        self.cexec.answers("helm template", RENDER)

    @cached_property
    def app(self) -> Repo:
        return Repo(self.folder, "PilotApp")

    @cached_property
    def deploy(self) -> Repo:
        """Whose first commit is the one the stage last synced."""
        deploy = Repo(self.folder, "PilotDeploy", CHART)
        history = [{"revision": "0" * 40}, {"revision": deploy.first}]
        synced = json.dumps({"status": {"history": history}})
        self.cexec.answers("get application pilot-dev", says(synced))
        return deploy

    def check_ends(self, end: int) -> None:
        """Has the roll check end so."""
        real = str(ROOT / "scripts" / "roll-check.py")
        text = _CHECK.format(real=real, rolled=str(self._rolled), end=end)
        self._check.write_text(text)
        self._check.chmod(0o755)

    def push(self, repo: Repo, commit: str, *listings: str, within: int = NEVER) -> int:
        """The exit of a push as the driver asks for it, with what the listings
        of the pods give in turn, the last one ever after."""
        self.cexec.answers("-n pilot-dev get pods", *(listings or [says(SERVING)]))
        self._monkeypatch.setattr(self.script, "STANDS_WITHIN", within)
        self._monkeypatch.setenv("DEV_PUSH_REPO", str(repo.root))
        self._monkeypatch.setenv("DEV_PUSH_BRANCH", "main")
        self._monkeypatch.setenv("DEV_PUSH_COMMIT", commit)
        self._monkeypatch.chdir(repo.root)
        return run(self.script, self._monkeypatch)

    @property
    def checked(self) -> str | None:
        """What the roll check was asked, or None where it was not run."""
        asked = self._rolled / "asked"
        return asked.read_text() if asked.exists() else None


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

    def test_by_hand_is_of_the_head_of_main(
        self, delivery: Delivery, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        head = delivery.app.commit()
        git(delivery.app.root, "checkout", "--quiet", "-b", "aside")
        delivery.app.commit()
        monkeypatch.delenv("DEV_DELIVERY_DIR")
        delivery.cexec.answers("-n pilot-dev get pods", says(SERVING))
        monkeypatch.chdir(delivery.app.root)

        assert run(delivery.script, monkeypatch) == 0

        assert delivery.app.on_origin() == head
        assert not delivery.kept.exists()

    @pytest.mark.parametrize("end", [0, 3, 12])
    def test_ends_as_the_roll_check_does_whose_files_are_kept(
        self, delivery: Delivery, end: int
    ) -> None:
        delivery.check_ends(end)

        assert delivery.push(delivery.app, delivery.app.commit()) == end

        assert (delivery.kept / "asked").read_text() == delivery.checked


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
        ],
    )
    def test_that_changes_the_pod_goes_through_the_roll_check_for_a_shorter_while(
        self, delivery: Delivery, change: dict[str, str]
    ) -> None:
        commit = delivery.deploy.commit(change)

        assert delivery.push(delivery.deploy, commit) == 0

        assert delivery.deploy.on_origin() == commit
        assert delivery.checked == (
            f"--timeout {delivery.script.DEPLOY_WINDOW} --"
            f" git -C {delivery.deploy.root} push origin {commit}:refs/heads/main"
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
        ],
    )
    def test_that_leaves_the_pod_is_a_plain_push(
        self, delivery: Delivery, change: dict[str, str]
    ) -> None:
        commit = delivery.deploy.commit(change)
        delivery.deploy.commit(message="Gained since")

        assert delivery.push(delivery.deploy, commit) == 0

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

    def test_refused_by_origin_gives_gits_exit(self, delivery: Delivery) -> None:
        theirs = delivery.deploy.commit({"README.md": "Theirs.\n"})
        git(delivery.deploy.root, "push", "--quiet", "origin", "main")
        git(delivery.deploy.root, "reset", "--quiet", "--hard", delivery.deploy.first)
        commit = delivery.deploy.commit({"README.md": "Ours.\n"})

        assert delivery.push(delivery.deploy, commit) == 1

        assert delivery.deploy.on_origin() == theirs

    @pytest.mark.parametrize(
        ("fails", "change"),
        [
            pytest.param("chart-deps", {}, id="its dependencies"),
            pytest.param("helm template", {}, id="helm"),
            pytest.param(
                None, {"chart/templates/deployment.yaml": OTHER}, id="no Deployment"
            ),
        ],
    )
    def test_whose_render_fails_is_not_made(
        self, delivery: Delivery, fails: str | None, change: dict[str, str]
    ) -> None:
        commit = delivery.deploy.commit(change)
        if fails:
            delivery.cexec.answers(fails, "exit 1")

        assert delivery.push(delivery.deploy, commit) == 4

        assert delivery.deploy.on_origin() == delivery.deploy.first


class TestAPodToWatch:
    def test_is_waited_for_while_a_roll_is_under_way(self, delivery: Delivery) -> None:
        roll = [LEAVING, "", STARTING, READY + LEAVING, READY]
        commit = delivery.app.commit()

        assert delivery.push(delivery.app, commit, *map(says, roll)) == 0

        assert len(delivery.cexec.calls("get pods")) == len(roll)
        assert delivery.checked is not None

    def test_that_never_comes_leaves_a_plain_push(self, delivery: Delivery) -> None:
        commit = delivery.app.commit()

        assert delivery.push(delivery.app, commit, says(""), within=0) == 0

        assert delivery.app.on_origin() == commit
        assert delivery.checked is None

    @pytest.mark.parametrize(
        "listing",
        [
            pytest.param(says("", 1), id="no answer"),
            pytest.param(says(SERVING + READY), id="two pods"),
            pytest.param(says(STARTING), id="one that is not ready"),
        ],
    )
    def test_not_told_by_the_end_is_the_checks_to_say(
        self, delivery: Delivery, listing: str
    ) -> None:
        commit = delivery.app.commit()

        delivery.push(delivery.app, commit, listing, within=0)

        assert delivery.checked is not None


def test_arguments_push_nothing(
    delivery: Delivery, monkeypatch: pytest.MonkeyPatch
) -> None:
    delivery.app.commit()
    monkeypatch.chdir(delivery.app.root)

    assert run(delivery.script, monkeypatch, "main") == 2

    assert delivery.app.on_origin() == delivery.app.first
