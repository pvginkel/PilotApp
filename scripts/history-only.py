#!/usr/bin/env python3
"""The lines that a push publishes in its history alone: a commit of a range adds
them, and the range's net diff does not have them, since a later commit took them
out again.

Usage, from anywhere in the repository to be read:
    scripts/history-only.py <base>..<head> [<base>..<head> ...]

The slice review is handed each phase's net diff, and reads here what that leaves
out, for an excerpt of a real project (docs/change-discipline.md § Public code,
private specs). From another repository's checkout, wherever that is, it is
`/work/PilotApp/scripts/history-only.py`.

A commit that origin has already is left out, so that a phase which merged `origin`
has its own commits alone read. The diff file's section of such a phase starts at a
tree, which has no history: name in its place the `<base>` of the section's note,
"git's own merge of <base> and <origin's>".

Each line is printed as `<commit> <path>:<line>: <text>`, the oldest commit first,
its number the one it had in that commit. A line is known by its text within the
range: one that a later commit moved, to another file as well, is in the net diff
and is left out, and so is one with neither a letter nor a digit. What a merge adds
is what it holds beside each of its parents. What the scan for credentials finds in
a line is printed as `***`, since the scan names it itself. Of a manifest that has a
`kind: Secret`, whose data the diff files withhold, a line is its place alone.

The messages of the commits, which no diff has either, are not printed: read them
with `git log <range> --not --remotes=origin`.

Exit status:
    0  the ranges are read, the last line saying how many lines there are
    2  a range could not be read or starts at a tree, or the test account's variables
       are not set, which the scan looks for its name and password by
"""

import importlib.util
import re
import sys
from pathlib import Path
from types import ModuleType

SCAN = Path(__file__).resolve().parent / "scan-credentials.py"

MANIFEST = re.compile(r"\.(?:ya?ml|json|tpl|j2|jinja2?)(?:\.|$)", re.IGNORECASE)
SECRET = re.compile(r"""\bkind["']?\s*:\s*["']?Secret\b""", re.IGNORECASE)
"""What tells the run loop's driver that a file may hold a Secret's data."""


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
    if scan._git("cat-file", "-t", base).strip() == "tree":
        raise scan.Failed(
            f"{base} is a tree and no commit: name <base>..{head}, the <base> of the "
            "section's note, \"git's own merge of <base> and <origin's>\""
        )
    own = scan._git("rev-list", span, "--not", "--remotes=origin", "--").split()
    secrets = scan.environment()
    net = {text.text for text in scan.added_between(base, head).values()}
    lines = []
    for commit in scan.commits(span):
        if commit.id not in own:
            continue
        for text in scan.added(commit):
            if text.text in net or not re.search(r"[^\W_]", text.text):
                continue
            found = [
                *scan.found_in(text.text, secrets, text.above),
                *scan.found_in(text.path, secrets),
            ]
            withheld = MANIFEST.search(text.path) and SECRET.search(
                scan._git("cat-file", "blob", f"{commit.id}:{text.path}")
            )
            said = "(withheld: the file has a Secret)" if withheld else text.text
            line = scan.masked(f"{text.where}: {said}", found)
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
