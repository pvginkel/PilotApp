#!/usr/bin/env python3
"""Whether a PilotApp/Build-Main build skips its work: a push that changed only
docs or environment configuration since the last green build has nothing to
test, build or pin.

Usage:
    scripts/skip-build.py <builds.json>

The Jenkinsfile's Checkout stage runs it at the root of the build's checkout and
writes the file, what Jenkins knows of the job's builds:

    {"commit": the last green build's commit, or null,
     "builds": [{"number": n, "result": "SUCCESS", or another, or null,
                 "causes": [the class of each of its causes]}, ...]}

The builds are newest first: the one that asks, then those before it, back to the
last green one, or to the oldest where none is green.

The tree is judged against the last green build's commit, whatever pushes lie
between, so a push of docs after a red or a superseded build runs everything that
build still owed. Only a push skips. A build a person started, or the version
poller, which starts one on a commit that has not changed, is to run everything,
and so is the one after it where it did not end green. So is a build with no
difference to judge, or without the last green build's commit.

A build that skips gets one line on stdout, which its page and its console show.
One that runs everything gets none, and the reason on stderr. The exit is 0 for
both.
"""

import json
import subprocess
import sys
from pathlib import Path
from typing import Any

PUSH = "com.cloudbees.jenkins.GitHubPushCause"

FOLDERS = ("docs/", "apps/projects/docs/", ".kubecoder/", ".vscode/")
FILES = (".aiworkflowrc", "PilotApp.code-workspace")
"""What a change to alone leaves nothing to build, beside the Markdown at the
repository's root: the docs, and what configures the development environment.
Markdown elsewhere can be a test's data."""


def _is_docs_or_environment(path: str) -> bool:
    at_the_root = "/" not in path
    return (
        path.startswith(FOLDERS)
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


def _reason_to_run(builds: list[dict[str, Any]], commit: str | None) -> str | None:
    """Why the build runs everything, or None for one that skips."""
    this, *before = builds
    if set(this["causes"]) != {PUSH}:
        return "it was not started by a push alone"
    if not before or before[-1]["result"] != "SUCCESS":
        return "no build before it is green"
    green = f"#{before[-1]['number']}, the last green build"
    for build in before[:-1]:
        if set(build["causes"]) != {PUSH}:
            return (
                f"#{build['number']}, which was not started by a push alone, still"
                f" owes everything since {green}"
            )
    if commit is None or not _is_in_the_checkout(commit):
        return f"the commit of {green}, is not in this checkout"
    changed = _changed(commit)
    if not changed:
        return f"nothing changed since {green}"
    work = [path for path in changed if not _is_docs_or_environment(path)]
    if work:
        others = f" and {len(work) - 1} more" if len(work) > 1 else ""
        return f"{work[0]}{others} changed since {green}"
    return None


def main() -> None:
    judged = json.loads(Path(sys.argv[1]).read_text())
    builds, commit = judged["builds"], judged["commit"]
    reason = _reason_to_run(builds, commit)
    if reason is not None:
        print(f"This build runs everything: {reason}.", file=sys.stderr)
        return
    print(
        "Skipped: only docs or environment configuration changed since"
        f" #{builds[-1]['number']} ({commit[:10]}), the last green build. This build"
        " tested nothing, built no image and wrote no pin."
    )


if __name__ == "__main__":
    main()
