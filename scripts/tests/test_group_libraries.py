"""What `scripts/group-libraries.py` answers, the command that `[apps] libraries` in
`.aiworkflowrc` names. On this repository the answer is held to the components' groups,
to what the dev plugin takes for an answer, and to the lock files. Who uses which
library is known on an invented repository alone: no list of it for this one is kept."""

import json
import posixpath
import subprocess
import tomllib
from pathlib import Path
from typing import Any

import pytest
import yaml

from scripts.tests.planted import lock, plant, python, typescript
from scripts.tests.support import ROOT, git, load

PROJECT = ".kubecoder/project.yaml"

Answer = dict[str, list[str]]


@pytest.fixture(scope="module")
def answer() -> Answer:
    """The answer on this repository, by the command as the plugin runs it."""
    named = tomllib.loads((ROOT / ".aiworkflowrc").read_text())["apps"]["libraries"]
    ran = subprocess.run(
        ["sh", "-c", named],
        cwd=ROOT,
        capture_output=True,
        check=False,
        text=True,
        timeout=60,
    )
    assert ran.returncode == 0, ran.stderr
    given: Answer = json.loads(ran.stdout)
    return given


def _group(component: str) -> str:
    return component.partition(":")[0] if ":" in component else "root"


def _components() -> dict[str, dict[str, Any]]:
    made: dict[str, dict[str, Any]] = yaml.safe_load((ROOT / PROJECT).read_text())
    return made["projects"]


def _tracked() -> set[str]:
    """Every file that git tracks here, and every folder that holds one."""
    files = [Path(each) for each in git(ROOT, "ls-files", "-z").split("\0") if each]
    return {at.as_posix() for file in files for at in (file, *file.parents)}


def _locked(folder: str) -> set[str]:
    """What the lock files of the project in a folder have by a path, each from the
    repository's root: all that it uses, by itself or through another."""
    found: list[str] = []
    if (uv := ROOT / folder / "uv.lock").exists():
        sources = [each["source"] for each in tomllib.loads(uv.read_text())["package"]]
        found += [
            path
            for source in sources
            for kind, path in source.items()
            if kind not in ("registry", "git", "url")
        ]
    if (pnpm := ROOT / folder / "pnpm-lock.yaml").exists():
        packages = yaml.safe_load(pnpm.read_text())["packages"].values()
        found += [
            each["resolution"]["directory"]
            for each in packages
            if "directory" in each["resolution"]
        ]
    return {posixpath.normpath(posixpath.join(folder, path)) for path in found}


def test_every_group_of_components_is_in_the_answer(answer: Answer) -> None:
    # One that is missing counts as touched by every change.
    assert set(answer) == {_group(component) for component in _components()}


def test_git_tracks_every_path_in_the_answer(answer: Answer) -> None:
    tracked = _tracked()

    # One that it does not track has the plugin take the whole answer for none.
    assert [
        (group, path)
        for group, paths in answer.items()
        for path in paths
        if path not in tracked
    ] == []


def test_a_group_has_what_its_lock_files_have_of_the_other_groups(
    answer: Answer,
) -> None:
    folders = {
        posixpath.normpath(made.get("cwd", ".")): _group(name)
        for name, made in _components().items()
    }
    expected: dict[str, set[str]] = {group: set() for group in folders.values()}
    for folder, group in folders.items():
        # Another component's folder holds it where it is no component's own, as a
        # package in a backend.
        others = {at for at, of in folders.items() if of != group}
        expected[group] |= _locked(folder) & others

    assert {group: set(paths) for group, paths in answer.items()} == expected


# -- on an invented repository --------------------------------------------------------

COMPONENTS = {
    "harbour:backend": "apps/harbour/backend",
    "harbour:frontend": "apps/harbour/frontend",
    "harbour-libs:tides": "apps/harbour/libs/python/tides",
    "harbour-libs:flags": "apps/harbour/libs/react/flags",
    "market:backend": "apps/market/backend",
    "market:frontend": "apps/market/frontend",
    "moves": "moves",
    "docs:root": "docs",
}

ROPES_AND_THREADS = ["libs/python/ropes", "libs/python/threads"]
CANVAS_AND_SAILS = ["libs/react/canvas", "libs/react/sails"]


def _project(components: dict[str, str]) -> str:
    made = {name: {"cwd": folder} for name, folder in components.items()}
    return yaml.safe_dump({"projects": {"root": {}, **made}}, sort_keys=False)


@pytest.fixture
def asked(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
) -> Any:
    """The answer on the invented repository, with these files in it."""

    def ask(files: dict[str, str] | None = None, *locks: str) -> Answer:
        root = plant(tmp_path, {PROJECT: _project(COMPONENTS)} | (files or {}))
        for project in locks:
            lock(root, project)
        monkeypatch.chdir(root)
        load("group-libraries", monkeypatch).main()
        given: Answer = json.loads(capsys.readouterr().out)
        return given

    return ask


def test_a_group_has_the_libraries_of_others_that_it_uses_through_others_too(
    asked: Any,
) -> None:
    given = asked({}, "apps/market/backend")

    assert given == {
        # The top-level ones are the root's own, which they use among themselves.
        "root": [],
        "harbour": [*ROPES_AND_THREADS, *CANVAS_AND_SAILS],
        "harbour-libs": [*ROPES_AND_THREADS, *CANVAS_AND_SAILS],
        "market": [
            "apps/harbour/libs/python/tides",
            "apps/harbour/libs/react/flags",
            *ROPES_AND_THREADS,
            *CANVAS_AND_SAILS,
        ],
        "docs": [],
    }


def test_an_app_has_the_libraries_of_its_own_that_it_uses(asked: Any) -> None:
    manifest = "apps/harbour/frontend/package.json"

    given = asked(
        {manifest: typescript("harbour", {"flags": "file:../libs/react/flags"})}
    )

    assert "apps/harbour/libs/react/flags" in given["harbour"]
    assert "apps/harbour/libs/python/tides" not in given["harbour"]


def test_the_root_has_what_its_own_projects_use_of_an_apps(asked: Any) -> None:
    tides = "../apps/harbour/libs/python/tides"

    given = asked({"moves/pyproject.toml": python("moves", {"tides": tides})})

    assert given["root"] == ["apps/harbour/libs/python/tides"]


def test_a_new_group_is_in_the_answer(asked: Any) -> None:
    components = COMPONENTS | {"ferry:sidecar": "apps/ferry/sidecar"}

    given = asked({PROJECT: _project(components), "apps/ferry/sidecar/go.mod": ""})

    assert given["ferry"] == []


@pytest.mark.parametrize(
    ("manifest", "text", "why"),
    [
        (
            "apps/market/backend/pyproject.toml",
            python("market", {"bells": "../../../libs/python/bells"}),
            "leads to libs/python/bells, where there is no library",
        ),
        (
            "moves/pyproject.toml",
            python("moves", {"harbour": "../apps/harbour/backend"}),
            "leads to apps/harbour/backend, where there is no library",
        ),
        ("apps/market/frontend/package.json", "{", "cannot be read"),
    ],
)
def test_there_is_no_answer_where_a_use_would_be_missing_from_it(
    asked: Any,
    capsys: pytest.CaptureFixture[str],
    manifest: str,
    text: str,
    why: str,
) -> None:
    with pytest.raises(SystemExit) as ended:
        asked({manifest: text})

    assert str(ended.value.code).startswith(f"{manifest} {why}")
    assert capsys.readouterr().out == ""
