"""Which of the repository's libraries an app uses, read from the files of its
projects: a Python project's `pyproject.toml` with its `uv.lock`, a TypeScript
one's `package.json`. No list of it is kept.

A project is a folder with a `pyproject.toml` or a `package.json`. An app is a
folder of `apps/`, with every project in it. A library is a project in the
top-level `libs/`, or in the `libs/` of an app, `apps/<app>/libs/`, and what is in
its folder is part of it. A project of an app's outside its `libs/`, as a backend
or a package in it, is that app's own and no library.

Each folder and file here is a path from the repository's root.
"""

import json
import os
import posixpath
import re
import subprocess
import tomllib
from pathlib import Path
from typing import Any, NamedTuple

PYTHON = "pyproject.toml"
TYPESCRIPT = "package.json"

LIBS = re.compile(r"(?:apps/[^/]+/)?libs/")

REQUIREMENT = re.compile(r"[A-Za-z0-9][\w.-]*")
"""The name that a Python requirement begins with."""

BY_PATH = re.compile(r"(?:(?:file|link|portal):|(?=\.{1,2}/))(?P<path>.+)")
"""A dependency of a `package.json` that goes by a path."""


class Dependency(NamedTuple):
    name: str
    """What the project calls it: the package that a TypeScript one imports."""
    folder: str
    """Where it leads. One out of the repository begins with `..` or `/`."""


def is_in(path: str, folder: str) -> bool:
    return path == folder or path.startswith(f"{folder}/")


def _normal(name: str) -> str:
    """A Python package's name as its lock file has it."""
    return re.sub(r"[-_.]+", "-", name).lower()


class Repository:
    """The apps, the projects and the libraries that git has in the tree at `root`,
    a file not committed yet among them."""

    def __init__(self, root: Path) -> None:
        self.root = root
        listed = subprocess.run(
            ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
            cwd=root,
            stdout=subprocess.PIPE,
            text=True,
            check=True,
        ).stdout.split("\0")
        # One that is deleted and not committed yet is listed still.
        self.files = sorted(
            {file for file in listed if file and os.path.lexists(root / file)}
        )
        self.apps = sorted(
            {file.split("/")[1] for file in self.files if re.match("apps/.+/", file)}
        )
        self.projects = [
            file
            for file in self.files
            if posixpath.basename(file) in (PYTHON, TYPESCRIPT)
        ]
        """The manifest of every project, those of the repository's own among them."""
        self.manifests = [
            file for file in self.projects if re.match("(?:apps|libs)/", file)
        ]
        """Those of the apps' projects and of the libraries."""
        self.libraries: list[str] = []
        # An outer folder comes before those in it.
        for folder in sorted({posixpath.dirname(each) for each in self.manifests}):
            if LIBS.match(folder) and self.library_of(folder) is None:
                self.libraries.append(folder)

    def library_of(self, path: str) -> str | None:
        """The library that a path is in, by its folder."""
        return next((each for each in self.libraries if is_in(path, each)), None)

    def app_of(self, path: str) -> str | None:
        """The app whose folder a path is in, its `libs/` among it."""
        return next((each for each in self.apps if is_in(path, f"apps/{each}")), None)

    def dependencies(
        self, manifest: str, *, development: bool = True
    ) -> list[Dependency]:
        """What a project names in its own files and takes by a path, whatever it is
        that the path leads to. Without `development` it is what a project that uses
        this one gets with it."""
        folder = posixpath.dirname(manifest)
        read = _python if posixpath.basename(manifest) == PYTHON else _typescript
        return [
            Dependency(name, posixpath.normpath(posixpath.join(folder, path)))
            for name, path in read(self.root / manifest, development)
        ]

    def taken_by_path(self, manifest: str) -> set[str]:
        """Each folder that a project takes by a path, one that its lock file alone
        has among them."""
        taken = {each.folder for each in self.dependencies(manifest)}
        if posixpath.basename(manifest) == PYTHON:
            folder = posixpath.dirname(manifest)
            taken |= {
                posixpath.normpath(posixpath.join(folder, path))
                for path in _locked(self.root / manifest).values()
            }
        return taken

    def libraries_used(self, app: str) -> set[str]:
        """The libraries, by their folders, that the projects of an app use, a
        library's own libraries among them. The app's own libraries are projects of
        the app's here."""
        return self.libraries_used_by(
            [each for each in self.manifests if is_in(each, f"apps/{app}")]
        )

    def libraries_used_by(self, manifests: list[str]) -> set[str]:
        """The libraries, by their folders, that the projects with these manifests
        use, a library's own libraries among them."""
        used: set[str] = set()
        folders = [
            folder for manifest in manifests for folder in self.taken_by_path(manifest)
        ]
        while folders:
            library = self.library_of(folders.pop())
            if library is None or library in used:
                continue
            used.add(library)
            folders += [
                each.folder
                for manifest in self.manifests
                if is_in(manifest, library)
                for each in self.dependencies(manifest, development=False)
            ]
        return used


def _locked(manifest: Path) -> dict[str, str]:
    """Each package of a project's `uv.lock` that is in a folder and in no registry,
    with the path to it. A library in it may be there through another."""
    lock = manifest.with_name("uv.lock")
    if not lock.exists():
        return {}
    packages: list[dict[str, Any]] = tomllib.loads(lock.read_text()).get("package", [])
    return {
        _normal(package["name"]): path
        for package in packages
        for kind, path in package["source"].items()
        if kind in ("editable", "directory", "virtual", "path") and path != "."
    }


def _typescript(manifest: Path, development: bool) -> list[tuple[str, str]]:
    made = json.loads(manifest.read_text())
    tables = ["dependencies", "optionalDependencies", "peerDependencies"]
    if development:
        tables.append("devDependencies")
    return [
        (name, by_path["path"])
        for table in tables
        for name, given in made.get(table, {}).items()
        if (by_path := BY_PATH.fullmatch(given))
    ]


def _python(manifest: Path, development: bool) -> list[tuple[str, str]]:
    made = tomllib.loads(manifest.read_text())
    project = made.get("project", {})
    required = [
        *project.get("dependencies", []),
        *sum(project.get("optional-dependencies", {}).values(), []),
    ]
    if development:
        required += sum(made.get("dependency-groups", {}).values(), [])
    names = {
        _normal(named[0])
        for each in required
        # A group's other entry, {include-group = "…"}, is a group's here too.
        if isinstance(each, str) and (named := REQUIREMENT.match(each))
    }
    sources = [
        (_normal(name), source["path"])
        for name, given in made.get("tool", {}).get("uv", {}).get("sources", {}).items()
        for source in (given if isinstance(given, list) else [given])
        if "path" in source
    ]
    by_path = {name for name, _ in sources}
    # One with no source of its own, which the lock has from another library's.
    locked = [
        (name, path)
        for name, path in _locked(manifest).items()
        if name in names - by_path
    ]
    return [each for each in sources if development or each[0] in names] + locked
