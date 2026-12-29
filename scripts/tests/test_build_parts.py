"""Which parts a build of `main` runs (`scripts/build-parts.py`), judged in an invented
repository of three apps with the lock files that uv makes of it: a push runs those of
what changed since the last green build, however many pushes ago, and any other build
runs everything. And which images a part gets that does not run."""

import json
import shutil
import subprocess
from pathlib import Path
from typing import Any

import pytest
import yaml

from scripts.tests.planted import LIST, lock, plant, python, typescript
from scripts.tests.support import GIT_ALONE, ROOT, git

PUSH = "com.cloudbees.jenkins.GitHubPushCause"
PERSON = "hudson.model.Cause$UserIdCause"
"""A person's start of a build, and the version poller's, which starts one with
an account's token."""

GREEN = 325
"""The last green build, of the repository's first commit."""

PARTS = {
    "harbour": ["harbour", "harbour-ui"],
    "harbour-libs": [],
    "lighthouse": ["lighthouse"],
    "market": ["market"],
}
"""The parts but the root's, with their images. The market uses libraries of the
harbour's, which the harbour itself does not, and the top-level ones, through those and
by itself. The lighthouse uses none, and the ferry has no part."""

EVERYTHING = [*PARTS, "root"]

COMPONENTS = {
    "harbour:backend": "apps/harbour/backend",
    "harbour:frontend": "apps/harbour/frontend",
    "harbour:watch": "apps/harbour/watch",
    "harbour-libs:tides": "apps/harbour/libs/python/tides",
    "harbour-libs:gulls": "apps/harbour/libs/python/gulls",
    "harbour-libs:flags": "apps/harbour/libs/react/flags",
    "lighthouse:backend": "apps/lighthouse/backend",
    "market:backend": "apps/market/backend",
    "market:frontend": "apps/market/frontend",
    "market:watch": "apps/market/watch",
    "ferry:backend": "apps/ferry/backend",
    "ropes": "libs/python/ropes",
    "docs:root": "docs",
    "docs:harbour": "apps/harbour/docs",
    "docs:keepers": "apps/lighthouse/backend/handbook",
    "docs:market": "apps/market/docs",
}
"""The components that have a folder of their own. Not every folder is one's."""

PROJECT = ".kubecoder/project.yaml"


def _project(components: dict[str, str]) -> str:
    made = {name: {"cwd": folder} for name, folder in components.items()}
    return yaml.safe_dump({"projects": {"root": {"test": "pytest"}, **made}})


FILES = {
    PROJECT: _project(COMPONENTS),
    LIST: 'harbour = []\nmarket = ["harbour"]\nlighthouse = []\nferry = []\n',
    "README.md": "A page.\n",
    "Jenkinsfile": "pipeline {}\n",
    "apps/lighthouse/backend/pyproject.toml": python("lighthouse"),
    "apps/lighthouse/backend/app/lamp.py": "",
    "apps/lighthouse/backend/notes.md": "",
    "apps/ferry/backend/app/deck.py": "",
    # What the market alone uses.
    "apps/market/watch/pyproject.toml": python(
        "market-watch", {"bells": "../../../libs/python/bells"}
    ),
    "libs/python/bells/pyproject.toml": python("bells"),
    "libs/python/bells/src/bells/__init__.py": "",
    # A library of the harbour's that no app uses, and one that it alone does.
    "apps/harbour/libs/python/gulls/pyproject.toml": python(
        "gulls", {"twine": "../../../../../libs/python/twine"}
    ),
    "apps/harbour/libs/python/gulls/src/gulls/__init__.py": "",
    "libs/python/twine/pyproject.toml": python("twine"),
}


class Checkout:
    """A build's checkout: the repository, and the script run at its root."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self.green = git(root, "rev-parse", "HEAD")

    def push(self, *paths: str) -> str:
        """Commit a change of each path; the commit."""
        for path in paths:
            file = self.root / path
            file.parent.mkdir(parents=True, exist_ok=True)
            with file.open("a") as text:
                text.write("\n")
        return self.commit()

    def move(self, path: str, to: str) -> None:
        (self.root / to).parent.mkdir(parents=True, exist_ok=True)
        (self.root / path).rename(self.root / to)
        self.commit()

    def commit(self) -> str:
        git(self.root, "add", "--all")
        git(self.root, "commit", "--quiet", "-m", "A change")
        return git(self.root, "rev-parse", "HEAD")

    def judge(
        self,
        builds: list[dict[str, Any]] | None = None,
        *,
        commit: str | None = "",
        missing: list[str] | None = None,
        images: bool = True,
    ) -> dict[str, Any]:
        """What the script says of the first of the builds, by default that of a push
        right after the last green one: with every image there but the `missing`, or
        for a build that makes no image."""
        judged = self.root.parent / "judged.json"
        judged.write_text(
            json.dumps(
                {
                    "commit": self.green if commit == "" else commit,
                    "builds": builds or [_build(326, None), _build(GREEN, "SUCCESS")],
                    "parts": PARTS,
                    "missing": (missing or []) if images else None,
                }
            )
        )
        # As the Checkout stage runs it: by itself, on the image's Python and not on
        # that of the environment that these tests are in.
        ran = subprocess.run(
            [str(ROOT / "scripts" / "build-parts.py"), str(judged)],
            cwd=self.root,
            stdout=subprocess.PIPE,
            check=True,
            text=True,
            env=GIT_ALONE | {"PATH": "/usr/local/bin:/usr/bin:/bin"},
        )
        plan: dict[str, Any] = json.loads(ran.stdout)
        return plan


@pytest.fixture(scope="module")
def planted(tmp_path_factory: pytest.TempPathFactory) -> Path:
    root = plant(tmp_path_factory.mktemp("planted"), FILES)
    for app in ("harbour", "market", "lighthouse"):
        lock(root, f"apps/{app}/backend")
    git(root, "add", "--all")
    git(root, "commit", "--quiet", "-m", "The first")
    return root


@pytest.fixture
def checkout(planted: Path, tmp_path: Path) -> Checkout:
    shutil.copytree(planted, tmp_path / "checkout")
    return Checkout(tmp_path / "checkout")


def _build(
    number: int, result: str | None, *causes: str, said: str | None = None
) -> dict[str, Any]:
    return {
        "number": number,
        "result": result,
        "description": said,
        "causes": list(causes or (PUSH,)),
    }


SKIPPED = _build(326, "SUCCESS", said="Skipped: only docs changed.")


class TestAPushOfDocsAlone:
    @pytest.mark.parametrize(
        "path",
        [
            "docs/suites.md",
            "docs/architecture/model.yaml",
            "apps/market/docs/stalls.md",
            "apps/market/docs/map/stalls.svg",
            # In the folder of an app's component too.
            "apps/lighthouse/backend/handbook/lamp.md",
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

        # Whatever the registry has, since nothing is tagged.
        assert checkout.judge(missing=["market"]) == {
            "parts": [],
            "again": [],
            "of": None,
            "said": "Skipped: only docs or environment configuration changed since #325"
            f" ({checkout.green[:10]}), the last green build. This build tested"
            " nothing, built no image and wrote no pin.",
        }

    @pytest.mark.parametrize("result", ["FAILURE", "NOT_BUILT", "ABORTED"])
    def test_after_a_build_of_docs_that_did_not_end_green_it_skips(
        self, checkout: Checkout, result: str
    ) -> None:
        checkout.push("docs/suites.md")
        checkout.push("README.md")
        builds = [_build(327, None), _build(326, result), _build(GREEN, "SUCCESS")]

        plan = checkout.judge(builds)

        assert plan["parts"] == []
        assert "since #325" in plan["said"]


class TestWhatChanged:
    @pytest.mark.parametrize(
        ("path", "parts"),
        [
            # Something in a component of an app's.
            ("apps/market/backend/app/stalls.py", ["market"]),
            ("apps/market/frontend/src/main.ts", ["market"]),
            ("apps/market/frontend/docs/page.md", ["market"]),
            ("apps/harbour/backend/packages/knots/src/knots/a.py", ["harbour"]),
            ("apps/lighthouse/backend/notes.md", ["lighthouse"]),
            # In no component, but in an app's folder.
            ("apps/market/README.md", ["market"]),
            ("apps/market/backend-notes.txt", ["market"]),
            ("apps/lighthouse/docs/lamp.svg", ["lighthouse"]),
            # A library of an app's: its group's part, and that of the app that uses it,
            # which the one that it is in does not.
            (
                "apps/harbour/libs/python/tides/src/tides/__init__.py",
                ["harbour-libs", "market"],
            ),
            ("apps/harbour/libs/react/flags/src/index.ts", ["harbour-libs", "market"]),
            ("apps/harbour/libs/python/gulls/pyproject.toml", ["harbour-libs"]),
            # A top-level one, used by itself and through an app's library, whose tests
            # run on it too.
            (
                "libs/python/ropes/src/ropes/__init__.py",
                ["harbour", "harbour-libs", "market", "root"],
            ),
            (
                "libs/react/sails/README.md",
                ["harbour", "harbour-libs", "market", "root"],
            ),
            # One that ropes uses, and one that sails does.
            (
                "libs/python/threads/pyproject.toml",
                ["harbour", "harbour-libs", "market", "root"],
            ),
            (
                "libs/react/canvas/src/index.ts",
                ["harbour", "harbour-libs", "market", "root"],
            ),
            # One of a single app's, one of a library's that no app uses, and two that
            # nothing gets but the libraries' own tests.
            ("libs/python/bells/src/bells/__init__.py", ["market", "root"]),
            ("libs/python/twine/pyproject.toml", ["harbour-libs", "root"]),
            ("libs/python/lanterns/src/lanterns/__init__.py", ["root"]),
            ("libs/react/buoys/src/index.ts", ["root"]),
            # Anything else.
            ("Jenkinsfile", ["root"]),
            ("pyproject.toml", ["root"]),
            ("scripts/build-parts.py", ["root"]),
            ("documents/page.txt", ["root"]),
            (LIST, ["root"]),
            # Of a group, and of an app, that has no part.
            ("apps/ferry/backend/app/deck.py", ["root"]),
            ("apps/ferry/README.md", ["root"]),
        ],
    )
    def test_runs_the_parts_that_it_asks_for_and_no_other(
        self, checkout: Checkout, path: str, parts: list[str]
    ) -> None:
        checkout.push(path)

        plan = checkout.judge()

        assert plan["parts"] == parts
        left = [part for part in PARTS if part not in parts]
        assert plan["again"] == [image for part in left for image in PARTS[part]]
        assert plan["of"] == GREEN

    def test_docs_and_settings_beside_it_start_no_part(
        self, checkout: Checkout
    ) -> None:
        checkout.push(
            "docs/suites.md",
            "apps/harbour/docs/berths.md",
            PROJECT,
            "apps/lighthouse/backend/app/lamp.py",
        )

        assert checkout.judge()["parts"] == ["lighthouse"]

    def test_every_change_counts_and_the_page_says_the_first_for_each_part(
        self, checkout: Checkout
    ) -> None:
        checkout.push("Jenkinsfile", "apps/harbour/backend/app/berths.py")
        checkout.push("apps/harbour/backend/app/quays.py")
        checkout.push("apps/harbour/libs/python/tides/src/tides/__init__.py")

        assert checkout.judge() == {
            "parts": ["harbour", "harbour-libs", "market", "root"],
            "again": ["lighthouse"],
            "of": GREEN,
            "said": "Runs harbour (apps/harbour/backend/app/berths.py and 1 more changed)"
            ", harbour-libs (apps/harbour/libs/python/tides/src/tides/__init__.py"
            " changed), market (the library apps/harbour/libs/python/tides changed)"
            " and root (Jenkinsfile changed), compared with #325, the last green"
            " build. The images of lighthouse are those of #325.",
        }

    def test_a_file_moved_out_of_an_app_runs_its_part(self, checkout: Checkout) -> None:
        checkout.move("apps/lighthouse/backend/notes.md", "docs/notes.md")
        assert checkout.judge()["parts"] == ["lighthouse"]

        checkout.move("apps/market/backend/app/stalls.py", "apps/harbour/stalls.py")
        assert checkout.judge()["parts"] == ["harbour", "lighthouse", "market"]

    def test_an_app_that_begins_to_use_a_library_has_it_from_then_on(
        self, checkout: Checkout
    ) -> None:
        manifest = checkout.root / "apps/lighthouse/frontend/package.json"
        manifest.parent.mkdir()
        manifest.write_text(
            typescript("lighthouse", {"buoys": "file:../../../libs/react/buoys"})
        )
        checkout.green = checkout.commit()
        checkout.push("libs/react/buoys/src/index.ts")

        assert checkout.judge()["parts"] == ["lighthouse", "root"]

    @pytest.mark.parametrize("development", [False, True])
    def test_a_library_of_the_app_that_it_is_in_runs_its_part_once_that_uses_it(
        self, checkout: Checkout, development: bool
    ) -> None:
        tides = {"tides": "../libs/python/tides"}
        needs = ({}, tides) if development else (tides, {})
        manifest = checkout.root / "apps/harbour/watch/pyproject.toml"
        manifest.write_text(python("harbour-watch", *needs))
        checkout.green = checkout.commit()
        checkout.push("apps/harbour/libs/python/tides/src/tides/__init__.py")

        assert checkout.judge()["parts"] == ["harbour", "harbour-libs", "market"]

    def test_a_library_that_is_no_component_is_its_apps_as_any_other_file(
        self, checkout: Checkout
    ) -> None:
        without = {
            name: folder for name, folder in COMPONENTS.items() if "tides" not in name
        }
        (checkout.root / PROJECT).write_text(_project(without))
        checkout.green = checkout.commit()
        checkout.push("apps/harbour/libs/python/tides/src/tides/__init__.py")

        assert checkout.judge()["parts"] == ["harbour", "market"]


class TestWhereItCannotTellThePartRuns:
    def test_for_a_file_of_a_libs_folder_that_is_in_no_library(
        self, checkout: Checkout
    ) -> None:
        checkout.push("libs/python/ruff.toml")

        plan = checkout.judge()

        assert plan["parts"] == EVERYTHING
        assert "lighthouse (libs/python/ruff.toml changed)" in plan["said"]

        # The same in an app's libs/, but that it is none of the root's.
        checkout.green = git(checkout.root, "rev-parse", "HEAD")
        checkout.push("apps/harbour/libs/python/ruff.toml")

        assert checkout.judge()["parts"] == list(PARTS)

    @pytest.mark.parametrize("component", ["left behind", "gone too"])
    def test_for_a_library_that_is_gone(
        self, checkout: Checkout, component: str
    ) -> None:
        flags = "apps/harbour/libs/react/flags"
        shutil.rmtree(checkout.root / flags)
        if component == "gone too":
            left = {
                name: folder for name, folder in COMPONENTS.items() if folder != flags
            }
            (checkout.root / PROJECT).write_text(_project(left))
        checkout.commit()

        # No change of the root's: the library was the harbour's.
        assert checkout.judge()["parts"] == list(PARTS)

    @pytest.mark.parametrize(
        ("broken", "parts"),
        [
            (
                "libs/python/ropes/pyproject.toml",
                ["harbour", "harbour-libs", "market", "root"],
            ),
            ("apps/harbour/libs/react/flags/package.json", ["harbour-libs", "market"]),
        ],
    )
    def test_for_a_library_whose_file_cannot_be_read(
        self, checkout: Checkout, broken: str, parts: list[str]
    ) -> None:
        (checkout.root / broken).write_text("[{")
        checkout.commit()

        assert checkout.judge()["parts"] == parts


class TestTheImagesOfAPartThatDoesNotRun:
    def test_are_of_the_last_green_build_that_did_its_work(
        self, checkout: Checkout
    ) -> None:
        checkout.green = checkout.push("docs/suites.md")
        checkout.push("apps/market/backend/app/stalls.py")
        builds = [_build(327, None), SKIPPED, _build(GREEN, "SUCCESS")]

        plan = checkout.judge(builds)

        assert plan["parts"] == ["market"]
        assert (plan["again"], plan["of"]) == (
            ["harbour", "harbour-ui", "lighthouse"],
            GREEN,
        )
        assert plan["said"].endswith(
            ", compared with #326, the last green build. The images of harbour and"
            " lighthouse are those of #325."
        )

    @pytest.mark.parametrize("result", ["FAILURE", "ABORTED"])
    def test_are_never_of_one_that_did_not_end_green(
        self, checkout: Checkout, result: str
    ) -> None:
        # It may have moved a dev-latest, or written its pins, before it ended, and
        # what it changed is taken back.
        checkout.push("apps/harbour/backend/app/berths.py")
        git(checkout.root, "revert", "--no-edit", "HEAD")
        checkout.push("apps/market/backend/app/stalls.py")
        builds = [_build(328, None), _build(327, result), _build(326, result)]

        plan = checkout.judge([*builds, _build(GREEN, "SUCCESS")])

        assert plan["parts"] == ["market"]
        assert plan["of"] == GREEN

    def test_are_built_where_the_registry_has_not_got_them(
        self, checkout: Checkout
    ) -> None:
        checkout.push("apps/market/backend/app/stalls.py")

        # The market's are built in any case.
        assert checkout.judge(missing=["harbour-ui", "market"]) == {
            "parts": ["harbour", "market"],
            "again": ["lighthouse"],
            "of": GREEN,
            "said": "Runs harbour (the registry has no harbour-ui:dev-325) and market"
            " (apps/market/backend/app/stalls.py changed), compared with #325, the"
            " last green build. The images of lighthouse are those of #325.",
        }

    def test_are_built_where_no_build_that_made_some_is_known(
        self, checkout: Checkout
    ) -> None:
        checkout.push("Jenkinsfile")

        plan = checkout.judge([_build(327, None), SKIPPED])

        # Those that have images: there is nothing to build again of the others.
        assert plan["parts"] == ["harbour", "lighthouse", "market", "root"]
        assert (plan["again"], plan["of"]) == ([], None)

    def test_are_none_for_a_build_that_makes_none(self, checkout: Checkout) -> None:
        checkout.push("apps/market/backend/app/stalls.py")

        assert checkout.judge(images=False) == {
            "parts": ["market"],
            "again": [],
            "of": None,
            "said": "Runs market (apps/market/backend/app/stalls.py changed), compared"
            " with #325, the last green build.",
        }


def _everything(why: str) -> dict[str, Any]:
    return {
        "parts": EVERYTHING,
        "again": [],
        "of": None,
        "said": f"Runs everything: {why}.",
    }


class TestWhatABuildBeforeStillOwes:
    @pytest.mark.parametrize("result", ["FAILURE", "NOT_BUILT", "ABORTED"])
    def test_docs_after_a_red_or_superseded_build_run_the_parts_that_it_ran(
        self, checkout: Checkout, result: str
    ) -> None:
        checkout.push("apps/market/backend/app/stalls.py", "Jenkinsfile")
        checkout.push("docs/suites.md")
        builds = [_build(327, None), _build(326, result), _build(GREEN, "SUCCESS")]

        assert checkout.judge(builds)["parts"] == ["market", "root"]

    @pytest.mark.parametrize(
        "causes",
        [
            pytest.param([PERSON], id="a person or the poller"),
            pytest.param([PUSH, PERSON], id="a push and a person"),
        ],
    )
    @pytest.mark.parametrize(
        "path", ["docs/suites.md", "apps/market/backend/app/stalls.py"]
    )
    def test_a_push_after_a_started_build_that_did_not_end_green_runs_everything(
        self, checkout: Checkout, causes: list[str], path: str
    ) -> None:
        checkout.push(path)
        builds = [
            _build(328, None),
            _build(327, "FAILURE"),
            _build(326, "NOT_BUILT", *causes),
            _build(GREEN, "SUCCESS"),
        ]

        assert checkout.judge(builds) == _everything(
            "#326, which was not started by a push alone, still owes everything since"
            " #325, the last green build"
        )

    def test_a_started_build_that_ended_green_owes_nothing(
        self, checkout: Checkout
    ) -> None:
        checkout.push("docs/suites.md")
        builds = [_build(326, None), _build(GREEN, "SUCCESS", PERSON)]

        assert checkout.judge(builds)["parts"] == []

    def test_one_before_the_last_green_build_owes_nothing(
        self, checkout: Checkout
    ) -> None:
        # The green one skipped its work, so those before it are looked through for
        # the images.
        checkout.push("Jenkinsfile")
        before = [_build(325, "SUCCESS", PERSON, said="Skipped: no more."), SKIPPED]
        builds = [_build(327, None), *reversed(before), _build(324, "SUCCESS")]

        plan = checkout.judge(builds)

        assert (plan["parts"], plan["of"]) == (["root"], 324)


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
    @pytest.mark.parametrize(
        "path", ["docs/suites.md", "apps/market/backend/app/stalls.py"]
    )
    def test_it_runs_everything(
        self, checkout: Checkout, causes: list[str], path: str
    ) -> None:
        checkout.push(path)
        builds = [_build(326, None, *causes), _build(GREEN, "SUCCESS")]

        assert checkout.judge(builds) == _everything(
            "it was not started by a push alone"
        )


class TestNothingToJudge:
    def test_no_difference_runs_everything(self, checkout: Checkout) -> None:
        assert checkout.judge() == _everything(
            "nothing changed since #325, the last green build"
        )

    @pytest.mark.parametrize("commit", [None, "0123456789" * 4])
    def test_a_green_commit_that_cannot_be_found_runs_everything(
        self, checkout: Checkout, commit: str | None
    ) -> None:
        checkout.push("docs/suites.md")

        assert checkout.judge(commit=commit) == _everything(
            "the commit of #325, the last green build, is not in this checkout"
        )

    @pytest.mark.parametrize("before", [[], [_build(325, "FAILURE")]])
    def test_no_green_build_runs_everything(
        self, checkout: Checkout, before: list[dict[str, Any]]
    ) -> None:
        checkout.push("docs/suites.md")

        assert checkout.judge([_build(326, None), *before], commit=None) == (
            _everything("no build before it is green")
        )
