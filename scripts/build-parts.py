#!/usr/bin/env python3
"""Which parts of a PilotApp/Build-Main build run: those that the changes since the
last green build ask for. The pipeline has a part for each app, which is all its
suites and its images, and the root's, which is the tests of every component with
no app in its name.

Usage:
    scripts/build-parts.py <judged.json>

The Jenkinsfile's Checkout stage runs it at the root of the build's checkout and
writes the file, what it and Jenkins know:

    {"commit": the last green build's commit, or null,
     "builds": [{"number": n, "result": "SUCCESS", or another, or null,
                 "description": what its page says, or null,
                 "causes": [the class of each of its causes]}, ...],
     "apps": {an app that has a part, by its folder in apps/: [its images]},
     "missing": [each image that the registry has not of the last of the builds],
                or null for a build that makes no image}

The builds are newest first: the one that asks, then those before it, back to the
last green one that did its work, or to the oldest where there is none.

The tree is judged against the last green build's commit, whatever pushes lie
between, so a push after a red or a superseded build runs what that build still
owed too. What changed asks for:

    docs, an app's own among them, and what          no part
    configures the development environment
    anything else in an app's folder                 the app's part
    a library, in the top-level libs/ or an app's    the part that it is in, and that
                                                     of each app that uses it
    anything else, an app's folder in apps/ that     the root's part
    has no part among it

`scripts/app_libraries.py` reads who uses which library. Where that cannot be told,
for a file of a libs/ that is in no library or a project's file that cannot be
read, the app's part runs.

Everything runs for a build that a push alone did not start: one that a person
started, or the version poller, which starts one on a commit that has not changed.
So it does for the one after it where it did not end green, for one with no
difference to judge, and for one without the last green build's commit.

A build with no part to run skips its work. Any other gives every image its number,
and an app whose part does not run has its images of the last green build that did
its work tagged again. That is not the last green one where that one skipped, and
has no images. Where the registry has not got them, the app's part runs.

On stdout is one JSON object:

    {"parts": [each part that runs: an app's folder, or "root"],
     "again": [each image to be tagged again],
     "of": the number of the build whose images those are, or null,
     "said": the line that the build's page shows: what runs and why, or that the
             build skipped its work, which alone opens with "Skipped:"}
"""

import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

from app_libraries import LIBS, Repository

PUSH = "com.cloudbees.jenkins.GitHubPushCause"

ROOT = "root"
"""The root's part, beside those of the apps."""

FOLDERS = re.compile(r"(?:apps/[^/]+/)?docs/|\.kubecoder/|\.vscode/")
FILES = (".aiworkflowrc", "PilotApp.code-workspace")
"""What leaves nothing to build, beside the Markdown at the repository's root: the
docs, and what configures the development environment. Markdown elsewhere can be a
test's data."""

Build = dict[str, Any]


def _is_docs_or_environment(path: str) -> bool:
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


def _uses(repository: Repository, app: str, library: str) -> bool:
    try:
        return library in repository.libraries_used(app)
    except ValueError:
        # A file of a project that the app has, or uses, is no TOML or no JSON.
        return True


def _asked_for(paths: list[str], apps: list[str]) -> dict[str, list[str]]:
    """The parts that a change of these paths asks for, each with what changed for
    it: a path of its own, or a library that it uses."""
    repository = Repository(Path.cwd())
    asked: dict[str, dict[str, None]] = {}
    for path in paths:
        folder = re.match("apps/([^/]+)/", path)
        own = folder[1] if folder and folder[1] in apps else ROOT
        asked.setdefault(own, {})[path] = None
        if not LIBS.match(path):
            continue
        library = repository.library_of(path)
        for app in apps:
            if app == own:
                continue
            if library is None:
                asked.setdefault(app, {})[path] = None
            elif _uses(repository, app, library):
                asked.setdefault(app, {})[f"the library {library}"] = None
    return {part: list(whys) for part, whys in asked.items()}


def _changes(whys: list[str]) -> str:
    more = f" and {len(whys) - 1} more" if len(whys) > 1 else ""
    return f"{whys[0]}{more} changed"


def _listed(words: list[str]) -> str:
    *before, last = words
    return f"{', '.join(before)} and {last}" if before else last


def judge(given: dict[str, Any]) -> dict[str, Any]:
    builds, commit, missing = given["builds"], given["commit"], given["missing"]
    apps: dict[str, list[str]] = given["apps"]
    reason = _why_everything(builds, commit)
    if reason is not None:
        said = f"Runs everything: {reason}."
        return {"parts": [*apps, ROOT], "again": [], "of": None, "said": said}

    before = builds[1:]
    last = _last_green(before)
    assert last is not None
    green = f"#{last['number']}"
    work = [path for path in _changed(commit) if not _is_docs_or_environment(path)]
    if not work:
        said = (
            "Skipped: only docs or environment configuration changed since"
            f" {green} ({commit[:10]}), the last green build. This build tested"
            " nothing, built no image and wrote no pin."
        )
        return {"parts": [], "again": [], "of": None, "said": said}

    asked = _asked_for(work, list(apps))
    whys = {part: _changes(each) for part, each in asked.items()}
    of = _with_images(before)
    if missing is not None:
        for app, images in apps.items():
            gone = [image for image in images if image in missing]
            if app not in whys and of is None:
                whys[app] = "no build is known whose images could be tagged again"
            elif app not in whys and gone:
                whys[app] = f"the registry has no {gone[0]}:dev-{of}"

    parts = [part for part in (*apps, ROOT) if part in whys]
    runs = _listed([f"{part} ({whys[part]})" for part in parts])
    said = f"Runs {runs}, compared with {green}, the last green build."
    left = [app for app in apps if app not in whys]
    again = [] if missing is None else [image for app in left for image in apps[app]]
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
