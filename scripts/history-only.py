#!/usr/bin/env python3
"""The lines that a push publishes in its history alone: a commit of a range adds
them, and the range's net diff does not have them, since a later commit took them
out again.

Usage, from anywhere in the repository to be read:
    scripts/history-only.py <base>..<head> [<base>..<head> ...]

The slice review is handed each phase's net diff, and reads here what that leaves
out, for an excerpt of a real project (docs/change-discipline.md § Public code,
private specs). In a sibling repository it is `../PilotApp/scripts/history-only.py`.

Each line is printed as `<commit> <path>:<line>: <text>`, the oldest commit first,
its number the one it had in that commit. A line is known by its text within the
range: one that a later commit moved, to another file as well, is in the net diff
and is left out, and so is one with neither a letter nor a digit. What a merge adds
is what it holds beside each of its parents. What the scan for credentials finds in
a line is printed as `***`, since the scan names it itself.

The messages of the commits, which no diff has either, are not printed: read them
with `git log <range>`.

Exit status:
    0  the ranges are read, the last line saying how many lines there are
    2  a range could not be read, or the test account's variables are not set, which
       the scan looks for its name and password by
"""

import importlib.util
import re
import sys
from pathlib import Path
from types import ModuleType

SCAN = Path(__file__).resolve().parent / "scan-credentials.py"


def _scan() -> ModuleType:
    """The scan for credentials as a module, for its reading of what a commit adds."""
    spec = importlib.util.spec_from_file_location("scan_credentials", SCAN)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["scan_credentials"] = module
    spec.loader.exec_module(module)
    return module


def _history_only(scan: ModuleType, span: str) -> list[str]:
    base, dots, head = span.partition("..")
    if not (base and dots and head):
        raise scan.Failed(f"{span} is no range, <base>..<head>")
    secrets = scan.environment()
    net = {text.text for text in scan.added_between(base, head).values()}
    lines = []
    for commit in scan.commits(span):
        for text in scan.added(commit):
            if text.text in net or not re.search(r"[^\W_]", text.text):
                continue
            found = [
                *scan.found_in(text.text, secrets, text.above),
                *scan.found_in(text.path, secrets),
            ]
            line = scan.masked(f"{text.where}: {text.text}", found)
            lines.append(f"{commit.id[:12]} {line}")
    return lines


def main() -> int:
    spans = sys.argv[1:]
    if not spans or any(span.startswith("-") for span in spans):
        print(__doc__)
        return 2
    scan = _scan()
    listed = 0
    try:
        for span in spans:
            lines = _history_only(scan, span)
            print(*lines, sep="\n", end="\n" if lines else "")
            listed += len(lines)
    except scan.Failed as failed:
        print(f"history-only: {failed}")
        return 2
    print(f"history-only: {listed} lines in the history of {' '.join(spans)} alone")
    return 0


if __name__ == "__main__":
    sys.exit(main())
