#!/usr/bin/env python3
"""Which parts of a PilotApp/Build-Main build run: those that the changes since the
last green build ask for. The pipeline has a part for each group of components in
.kubecoder/project.yaml, by the word before the colon in their names: an app's is all
its suites and its images, and that of an app's libraries their own tests. The root's
is the tests of every component with no colon in its name. The docs are a group with no
part.

Usage:
    scripts/build-parts.py <judged.json>

The Jenkinsfile's Checkout stage runs it at the root of the build's checkout, on the
Python and the PyYAML of its container's image, and writes the file, what it and
Jenkins know:

    {"commit": the last green build's commit, or null,
     "builds": [{"number": n, "result": "SUCCESS", or another, or null,
                 "description": what its page says, or null,
                 "causes": [the class of each of its causes]}, ...],
     "parts": {each part but the root's, by its group: [its images, or none]},
     "missing": [each image that the registry has not of the last of the builds],
                or null for a build that makes no image}

The builds are newest first: the one that asks, then those before it, back to the
last green one that did its work, or to the oldest where there is none.

The tree is judged against the last green build's commit, whatever pushes lie
between, so a push after a red or a superseded build runs what that build still
owed too. What changed asks for:

    docs, by their group, and what configures the    no part
    development environment
    a file of a component's, by the innermost of     the part of the component's group
    the components' folders that it is in
    any other in an app's folder                     the app's part
    a library, in the top-level libs/ or an app's    the part that it is in by the
                                                     lines above, and that of each app
                                                     and each group of libraries that
                                                     uses it
    anything else, what is of a group or an app      the root's part
    that has no part among it

So a library in an app's folder, a component of another group, runs the app's part
only where the app uses it. `scripts/app_libraries.py` reads who uses which library.
Where that cannot be told, for a file of a libs/ that is in no library or a project's
file that cannot be read, the part runs. The root's suite is red for a group that has
no part.

Everything runs for a build that a push alone did not start: one that a person
started, or the version poller, which starts one on a commit that has not changed.
So it does for the one after it where it did not end green, for one with no
difference to judge, and for one without the last green build's commit.

A build with no part to run skips its work. Any other gives every image its number,
and a part that does not run has its images of the last green build that did its
work tagged again. That is not the last green one where that one skipped, and
has no images. Where the registry has not got them, the part runs.

On stdout is one JSON object:

    {"parts": [each part that runs: a group, or "root"],
     "again": [each image to be tagged again],
     "of": the number of the build whose images those are, or null,
     "said": the line that the build's page shows: what runs and why, or that the
             build skipped its work, which alone opens with "Skipped:"}
"""

import json
import posixpath
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

import yaml
from app_libraries import LIBS, Repository, is_in

PUSH = "com.cloudbees.jenkins.GitHubPushCause"

ROOT = "root"
"""The root's part, beside those of the groups, and the group of every component with
no other in its name."""

DOCS = "docs"
"""The group that has no part, since a change of it leaves nothing to build."""

COMPONENTS = Path(".kubecoder/project.yaml")

FOLDERS = re.compile(r"\.kubecoder/|\.vscode/")
FILES = (".aiworkflowrc", "PilotApp.code-workspace")
"""What leaves nothing to build beside the docs: what configures the development
environment, and the Markdown at the repository's root. Markdown elsewhere can be a
test's data."""

Build = dict[str, Any]


def group_of(component: str) -> str:
    """The group of a component, by its name."""
    group, colon, _ = component.partition(":")
    return group if colon else ROOT


class Checkout:
    """The build's checkout, each file of it in a part."""

    def __init__(self, parts: list[str]) -> None:
        self.parts = parts
        self.repository = Repository(Path.cwd())
        components = yaml.safe_load(COMPONENTS.read_text())["projects"]
        self.groups = {
            posixpath.normpath(made["cwd"]): group_of(name)
            for name, made in components.items()
            # One that runs from the root has no folder of its own.
            if posixpath.normpath(made.get("cwd", ".")) != "."
        }
        """The components' folders, each with its group."""

    def part_of(self, path: str) -> str | None:
        """The part that a file is in, one that is gone too, and None for docs."""
        inside = [folder for folder in self.groups if is_in(path, folder)]
        if inside:
            group = self.groups[max(inside, key=len)]
        else:
            app = re.match("apps/([^/]+)/", path)
            group = app[1] if app else ROOT
        if group == DOCS:
            return None
        return group if group in self.parts else ROOT

    def uses(self, part: str, library: str) -> bool:
        """Whether a project in the part uses the library, by itself or through
        another one."""
        manifests = [
            each for each in self.repository.manifests if self.part_of(each) == part
        ]
        try:
            return library in self.repository.libraries_used_by(manifests)
        except ValueError:
            # A file of a project in the part, or of one it uses, is no TOML or no JSON.
            return True


def _leaves_nothing_to_build(path: str) -> bool:
    at_the_root = "/" not in path
    return (
        FOLDERS.match(path) is not None
        or path in FILES
        or (at_the_root and path.endswith(".md"))
    )


def _is_in_the_checkout(commit: str) -> bool:
    command = ["git", "cat-file", "-e", f"{commit}^{{commit}}"]
    return subprocess.run(command, capture_output=True, check=False).returncode == 0


def _changed(commit: str) -> list[str]:
    """Each path that differs between the commit's tree and the checkout's, a
    renamed file's old one too."""
    command = ["git", "diff", "--name-only", "--no-renames", "-z", commit, "HEAD"]
    result = subprocess.run(command, stdout=subprocess.PIPE, text=True, check=True)
    return [path for path in result.stdout.split("\0") if path]


def _last_green(before: list[Build]) -> Build | None:
    return next((build for build in before if build["result"] == "SUCCESS"), None)


def _with_images(before: list[Build]) -> int | None:
    """The number of the last green build that did its work."""
    for build in before:
        skipped = (build["description"] or "").startswith("Skipped:")
        if build["result"] == "SUCCESS" and not skipped:
            number: int = build["number"]
            return number
    return None


def _why_everything(builds: list[Build], commit: str | None) -> str | None:
    """Why the build runs everything, or None for one that is judged by what
    changed."""
    this, *before = builds
    if set(this["causes"]) != {PUSH}:
        return "it was not started by a push alone"
    last = _last_green(before)
    if last is None:
        return "no build before it is green"
    green = f"#{last['number']}, the last green build"
    for build in before[: before.index(last)]:
        if set(build["causes"]) != {PUSH}:
            return (
                f"#{build['number']}, which was not started by a push alone, still"
                f" owes everything since {green}"
            )
    if commit is None or not _is_in_the_checkout(commit):
        return f"the commit of {green}, is not in this checkout"
    if not _changed(commit):
        return f"nothing changed since {green}"
    return None


def _asked_for(paths: list[str], parts: list[str]) -> dict[str, list[str]]:
    """The parts that a change of these paths asks for, each with what changed for
    it: a path of its own, or a library that it uses."""
    checkout = Checkout(parts)
    asked: dict[str, dict[str, None]] = {}
    for path in paths:
        own = checkout.part_of(path)
        if own is None or _leaves_nothing_to_build(path):
            continue
        asked.setdefault(own, {})[path] = None
        if not LIBS.match(path):
            continue
        library = checkout.repository.library_of(path)
        for part in parts:
            if part == own:
                continue
            if library is None:
                asked.setdefault(part, {})[path] = None
            elif checkout.uses(part, library):
                asked.setdefault(part, {})[f"the library {library}"] = None
    return {part: list(whys) for part, whys in asked.items()}


def _changes(whys: list[str]) -> str:
    more = f" and {len(whys) - 1} more" if len(whys) > 1 else ""
    return f"{whys[0]}{more} changed"


def _listed(words: list[str]) -> str:
    *before, last = words
    return f"{', '.join(before)} and {last}" if before else last


def judge(given: dict[str, Any]) -> dict[str, Any]:
    builds, commit, missing = given["builds"], given["commit"], given["missing"]
    images_of: dict[str, list[str]] = given["parts"]
    reason = _why_everything(builds, commit)
    if reason is not None:
        said = f"Runs everything: {reason}."
        return {"parts": [*images_of, ROOT], "again": [], "of": None, "said": said}

    before = builds[1:]
    last = _last_green(before)
    assert last is not None
    green = f"#{last['number']}"
    asked = _asked_for(_changed(commit), list(images_of))
    if not asked:
        said = (
            "Skipped: only docs or environment configuration changed since"
            f" {green} ({commit[:10]}), the last green build. This build tested"
            " nothing, built no image and wrote no pin."
        )
        return {"parts": [], "again": [], "of": None, "said": said}

    whys = {part: _changes(each) for part, each in asked.items()}
    of = _with_images(before)
    if missing is not None:
        for part, images in images_of.items():
            gone = [image for image in images if image in missing]
            if part not in whys and images and of is None:
                whys[part] = "no build is known whose images could be tagged again"
            elif part not in whys and gone:
                whys[part] = f"the registry has no {gone[0]}:dev-{of}"

    parts = [part for part in (*images_of, ROOT) if part in whys]
    runs = _listed([f"{part} ({whys[part]})" for part in parts])
    said = f"Runs {runs}, compared with {green}, the last green build."
    left = [part for part, images in images_of.items() if images and part not in whys]
    again = [] if missing is None else [each for one in left for each in images_of[one]]
    if again:
        said += f" The images of {_listed(left)} are those of #{of}."
    return {
        "parts": parts,
        "again": again,
        "of": of if again else None,
        "said": said,
    }


def main() -> None:
    print(json.dumps(judge(json.loads(Path(sys.argv[1]).read_text()))))


if __name__ == "__main__":
    main()
