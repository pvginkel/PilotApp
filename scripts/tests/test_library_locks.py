"""That the lock file of each TypeScript project has what the React libraries that it
takes name. pnpm doesn't say when one lags: where a library has gained a package and the
lock was not written anew, `pnpm install --frozen-lockfile` ends green and leaves the
package out. Of a Python library `uv sync --locked` is red there by itself."""

import json
from pathlib import Path
from typing import Any

import pytest
import yaml

from scripts.app_libraries import TYPESCRIPT, Repository
from scripts.tests.planted import plant, typescript
from scripts.tests.support import ROOT

REPOSITORY = Repository(ROOT)

LOCK = "pnpm-lock.yaml"


def _parts(version: str) -> tuple[int, ...]:
    return tuple(int(part) for part in version.split("."))


def _takes(wanted: str, version: str) -> bool:
    """Whether a range of a `package.json`, `^1.2.3`, `~1.2.3` or `1.2.3`, has the
    version in it. A library of the repository's is locked by its path, whichever way
    the range names it, and has no version to hold to one."""
    if version.startswith("file:"):
        return True
    low = _parts(wanted.lstrip("^~"))
    first = next(at for at, part in enumerate(low) if part)
    kept = {"^": first + 1, "~": 2}.get(wanted[0], len(low))
    return _parts(version)[:kept] == low[:kept] and _parts(version) >= low


def _lacking(repository: Repository, manifest: str) -> list[str]:
    """What the lock file of a project hasn't of the packages that its libraries name,
    their peers among them, or has at a version that they don't take."""
    folder = (repository.root / manifest).parent
    found = []
    for library in repository.dependencies(manifest):
        lock: dict[str, Any] = yaml.safe_load((folder / LOCK).read_text())
        given = lock["importers"]["."]
        own = given.get("dependencies", {}) | given.get("devDependencies", {})
        locked = lock["snapshots"][f"{library.name}@{own[library.name]['version']}"]
        has = locked.get("dependencies", {}) | locked.get("optionalDependencies", {})
        made = json.loads((repository.root / library.folder / TYPESCRIPT).read_text())
        optional = made.get("peerDependenciesMeta", {})
        named = made.get("dependencies", {}) | {
            peer: wanted
            for peer, wanted in made.get("peerDependencies", {}).items()
            # One that is optional is the project's to have or not.
            if peer in own or peer not in optional
        }
        found += [
            f"{package} {wanted}, which {library.folder} names"
            for package, wanted in named.items()
            # In the lock a version has the peers that it stands beside behind it.
            if package not in has or not _takes(wanted, has[package].partition("(")[0])
        ]
    return found


@pytest.mark.parametrize(
    "manifest",
    [
        each
        for each in REPOSITORY.manifests
        if each.endswith(TYPESCRIPT) and REPOSITORY.dependencies(each)
    ],
)
def test_a_projects_lock_has_what_its_react_libraries_name(manifest: str) -> None:
    folder = Path(manifest).parent.as_posix()

    lacking = _lacking(REPOSITORY, manifest)

    assert not lacking, (
        f"{folder}/{LOCK} lags: it hasn't {'; '.join(lacking)}. Write it anew: "
        f"cexec modern-app sh -c 'cd {folder} && pnpm install --no-frozen-lockfile'"
    )


@pytest.mark.parametrize(
    ("library", "lacking"),
    [
        ({"dependencies": {"twine": "^1.2.0"}}, []),
        ({"dependencies": {"twine": "^1.2.0", "wax": "^2.0.0"}}, ["wax ^2.0.0"]),
        ({"dependencies": {"twine": "^1.4.0"}}, ["twine ^1.4.0"]),
        ({"dependencies": {"twine": "^2.0.0"}}, ["twine ^2.0.0"]),
        ({"dependencies": {"twine": "~1.2.0"}}, ["twine ~1.2.0"]),
        ({"dependencies": {"twine": "1.3.0"}}, ["twine 1.3.0"]),
        ({"dependencies": {"twine": "1.3.1"}}, []),
        ({"dependencies": {"tar": "^0.4.2"}}, []),
        ({"dependencies": {"tar": "^0.3.0"}}, ["tar ^0.3.0"]),
        ({"peerDependencies": {"react": "^19.1.1", "wax": "^2.0.0"}}, ["wax ^2.0.0"]),
        # Another library of the repository's, as a peer and by its path.
        ({"peerDependencies": {"canvas": "*"}}, []),
        ({"dependencies": {"canvas": "file:../canvas"}}, []),
        ({"peerDependencies": {"buoys": "*"}}, ["buoys *"]),
    ],
)
def test_a_lock_that_lags_behind_a_library_lacks_what_it_has_gained(
    tmp_path: Path, library: dict[str, dict[str, str]], lacking: list[str]
) -> None:
    sails = "file:../../../libs/react/sails"
    peer = {"dependencies": {}, "peerDependencies": {"react": "^19.1.1"}}
    root = plant(
        tmp_path,
        {
            "libs/react/sails/package.json": typescript("sails", **peer | library),
            "apps/harbour/frontend/package.json": typescript(
                "harbour", {"sails": sails}
            ),
            f"apps/harbour/frontend/{LOCK}": f"""\
importers:
  .:
    dependencies:
      react: {{specifier: ^19.1.1, version: 19.3.0}}
      sails: {{specifier: '{sails}', version: '{sails}(react@19.3.0)'}}
snapshots:
  sails@{sails}(react@19.3.0):
    dependencies:
      canvas: file:../../../libs/react/canvas(react@19.3.0)
      react: 19.3.0
      tar: 0.4.9
      twine: 1.3.1(react@19.3.0)
""",
        },
    )

    found = _lacking(Repository(root), "apps/harbour/frontend/package.json")

    assert found == [f"{each}, which libs/react/sails names" for each in lacking]


def test_an_optional_peer_is_lacking_only_where_the_project_has_it(
    tmp_path: Path,
) -> None:
    sails = "file:../../../libs/react/sails"
    root = plant(
        tmp_path,
        {
            "libs/react/sails/package.json": typescript(
                "sails",
                dependencies={},
                peerDependencies={"vite": "^7.1.2", "wax": "^2.0.0"},
                peerDependenciesMeta={
                    "vite": {"optional": True},
                    "wax": {"optional": True},
                },
            ),
            "apps/harbour/frontend/package.json": typescript(
                "harbour", {"sails": sails}
            ),
            f"apps/harbour/frontend/{LOCK}": f"""\
importers:
  .:
    dependencies:
      sails: {{specifier: '{sails}', version: '{sails}'}}
    devDependencies:
      vite: {{specifier: ^7.1.2, version: 7.3.7}}
snapshots:
  sails@{sails}: {{}}
""",
        },
    )

    found = _lacking(Repository(root), "apps/harbour/frontend/package.json")

    assert found == ["vite ^7.1.2, which libs/react/sails names"]
