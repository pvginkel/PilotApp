#!/usr/bin/env python3
"""Which libraries each group of components uses, for the dev plugin: the command that
`[apps] libraries` in `.aiworkflowrc` names. After a merge a slice's run tests again
only those of its groups that the merge touched, by a file of their own or by a library
in this answer.

Usage, at the repository's root:
    python3 scripts/group-libraries.py

On stdout is one JSON object and nothing else: each group of `.kubecoder/project.yaml`,
with the folders of the libraries that its projects use and that are another group's. A
library that another one uses is among them, and so is one in an app's own `libs/`,
which is no file of the app's group:

    {"root": [], "core": ["apps/core/libs/client", "libs/python/pilot-platform"], ...}

`scripts/app_libraries.py` reads who uses what from the projects' own files, as it does
for the build, and `scripts/component_groups.py` whose a file is. An app that only runs
in a group's tests is none that the group uses.

It changes nothing and needs no setup. Where a project's file cannot be read, or a path
in one leads to another group and to no library there, nobody can tell what the group
uses: it says so on stderr and exits 1, and the plugin then spares no group. A path to a
library that a merge has moved is such a one.
"""

import json
import sys
from pathlib import Path

from app_libraries import Repository
from component_groups import Groups


def _check(repository: Repository, groups: Groups) -> None:
    """Ends the script where a project takes what would be missing from the answer."""
    folders = {str(Path(each).parent) for each in repository.projects}
    for manifest in repository.projects:
        try:
            taken = repository.taken_by_path(manifest)
        except ValueError as broken:
            sys.exit(f"{manifest} cannot be read: {broken}")
        for folder in sorted(taken):
            own = folder in folders and groups.of(folder) == groups.of(manifest)
            if not own and repository.library_of(folder) is None:
                sys.exit(f"{manifest} leads to {folder}, where there is no library")


def main() -> None:
    repository, groups = Repository(Path.cwd()), Groups(Path.cwd())
    _check(repository, groups)
    projects: dict[str, list[str]] = {group: [] for group in groups.names}
    for manifest in repository.projects:
        projects[groups.of(manifest)].append(manifest)
    answer = {
        group: sorted(
            library
            for library in repository.libraries_used_by(manifests)
            if groups.of(library) != group
        )
        for group, manifests in projects.items()
    }
    print(json.dumps(answer, indent=2))


if __name__ == "__main__":
    main()
