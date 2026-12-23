#!/usr/bin/env python3
"""The scan for credentials: whether a push would publish one.

Usage, from anywhere in the repository to be pushed:
    scripts/scan-credentials.py [<range>]

The run loop's driver runs it before every push (`before` in .aiworkflowrc's
[delivery] table, docs/slice-delivery.md § Before the push), over the range in
DEV_PUSH_RANGE. A session that pushes by hand names the range, or leaves it out
for `origin/main..main`.

It reads what the push adds and nothing the repository holds already: of each
commit of the range its message, the paths it changes and every line it adds, as
`git log -p` shows them, so that a line a later commit takes out again is read
too: the push publishes the history. In each it looks for:

- the patterns of RULES: what a kind of token or key looks like, whoever's it
  is, and a generated value written as the literal of a password, a token or a
  key;
- the values of the secrets in this environment: the test account's name and
  password, and what every other variable holds that is named a token, a
  password or a secret.

A hit is named by its commit, its file and line, and its rule or variable. What
was found is never printed: the output reaches a document and a session.

A hit that is no secret, a test's invented key say, gets an entry in ACCEPTED
with its reason. No pattern finds an excerpt of a real project or chat, which is
the slice review's to find (docs/change-discipline.md).

Exit status:
    0  nothing found
    1  a hit, or several
    2  the scan could not be made: no such range, git failed, or the test
       account's variables are not set
"""

from __future__ import annotations

import math
import os
import re
import subprocess
import sys
from collections import Counter
from collections.abc import Iterator
from pathlib import Path
from typing import NamedTuple

ACCOUNT = ("PILOT_DEV_TEST_USERNAME", "PILOT_DEV_TEST_PASSWORD")
"""The dev stage's test account, which every environment of the project has."""

SECRET_NAME = re.compile(r"(?:TOKEN|PASSWORD|SECRET)$")
SECRET_LENGTH = 16
"""The variables whose values are looked for beside the account's: those named
so, but for a value this short, which a text can hold by chance."""

RULES = {
    "a private key": r"-----BEGIN (?:[A-Z0-9]+ )*PRIVATE KEY(?: BLOCK)?-----",
    "a GitHub token": r"\b(?:gh[pousr]_[A-Za-z0-9]{36,}|github_pat_[A-Za-z0-9_]{60,})",
    "a GitLab token": r"\bglpat-[A-Za-z0-9_-]{20,}",
    "an Anthropic key": r"\bsk-ant-[A-Za-z0-9_-]{24,}",
    "an OpenAI key": r"\bsk-(?:proj-|svcacct-|admin-)?[A-Za-z0-9_-]{40,}",
    "an AWS key id": r"\b(?:AKIA|ASIA)[A-Z0-9]{16}\b",
    "a Google key": r"\bAIza[A-Za-z0-9_-]{35}\b",
    "a Slack token": r"\bxox[abeoprs]-[A-Za-z0-9-]{20,}",
    "a Telegram bot's token": r"\b\d{8,10}:AA[A-Za-z0-9_-]{33}\b",
    "an OpenBao or Vault token": r"\bhv[bsr]\.[A-Za-z0-9_-]{24,}",
    "a YouTrack token": r"\bperm[:-][A-Za-z0-9+/=]{4,}\.[A-Za-z0-9+/=-]{2,}\.[A-Za-z0-9]{20,}",
    "an npm token": r"\bnpm_[A-Za-z0-9]{36}\b",
    "a PyPI token": r"\bpypi-AgE[A-Za-z0-9_-]{40,}",
    "a Docker token": r"\bdckr_[ps]at_[A-Za-z0-9_-]{24,}",
    "a Jenkins token": r"\b11[0-9a-f]{32}\b",
    "a signed JWT": r"\beyJ[A-Za-z0-9_-]{16,}\.eyJ[A-Za-z0-9_-]{16,}\.[A-Za-z0-9_-]{32,}",
}
"""What each kind of credential looks like. Their issuers give most a prefix for
exactly this."""

LITERAL = "a literal password, token or key"
LITERALS = {
    LITERAL: re.compile(
        r"""(?ix)
        (?:passw(?:or)?d|secret|token|api[_-]?key|private[_-]?key|access[_-]?key|credentials?)
        [\w.-]{0,24} (?<!id) ["'`]? \s* (?:=>|:=|[:=]) \s* (?:str\s*=\s*)?
        (?: ["'`] ([^"'`\s]{16,}) ["'`] | ([A-Za-z0-9+/_=-]{24,}) (?=\s|$) )
        """
    ),
    "a password in a URL": re.compile(
        r"\b[a-z][a-z0-9+.-]*://[^\s:/@\"'`<>]+:([^\s/@\"'`<>]{12,})@", re.I
    ),
    "a literal Authorization header": re.compile(
        r"\b(?:Bearer|Basic)\s+([A-Za-z0-9+/_=.~-]{20,})", re.I
    ),
}
"""A value where a credential stands, counted only where it is a generated one:
an invented one says what it is (`a-token`), and a reference names a variable.
The id of one, a Jenkins credential's, is none."""

RFC_8291 = "the keys RFC 8291 prints as its example"
ROLE = "a private repository, whose Terraform gives the account its role by name"

ACCEPTED = {
    ("PilotApp", "backend/tests/services/test_fake_push_service.py", LITERAL): RFC_8291,
    ("PilotApp", "backend/tests/services/test_web_push.py", LITERAL): RFC_8291,
    ("PilotDeploy", "config/dev/terraform.tfvars", f"the value of {ACCOUNT[0]}"): ROLE,
    ("PilotDeploy", "terraform/tests/stage_tfvars.tftest.hcl", f"the value of {ACCOUNT[0]}"): ROLE,
    ("PilotDeploy", "tests/terraform-test.py", f"the value of {ACCOUNT[0]}"): ROLE,
}  # fmt: skip
"""The hits that are no secret: the repository's name, the file's path and the
rule, with the reason. An entry holds for the rule in the whole file."""


class Text(NamedTuple):
    """One line a commit adds, a line of its message, or a path it changes."""

    commit: str
    path: str | None
    """The file's path, or None for the message."""
    line: int
    """Its number, 0 for the path itself."""
    text: str

    @property
    def where(self) -> str:
        if self.path is None:
            return f"line {self.line} of its message"
        return f"{self.path}:{self.line}" if self.line else f"{self.path}, the path"


class Failed(Exception):
    """The scan could not be made."""


def _git(*arguments: str) -> str:
    command = ["git", "-c", "core.quotePath=false", *arguments]
    result = subprocess.run(command, capture_output=True, check=False)
    if result.returncode != 0:
        said = result.stderr.decode("utf-8", "replace").strip()
        raise Failed(f"git {arguments[0]} failed: {said}")
    return result.stdout.decode("utf-8", "replace")


HUNK = re.compile(r"^(@{2,})(?: -\S+)+ \+(\d+)(?:,\d+)? @{2,}")


def _paths(commit: str) -> Iterator[Text]:
    """The paths the commit changes, an empty file's among them, which has no
    line in a diff."""
    names = _git(
        "show", "--format=", "--cc", "--name-only", "--diff-filter=d", "-z", commit
    )
    for path in names.split("\0"):
        if path:
            yield Text(commit, path, 0, path)


def _added(commit: str) -> Iterator[Text]:
    """The lines the commit adds. Of a merge that is what it holds beside both
    its parents: a line one of them has came with that parent. A binary file is
    read as text."""
    diff = _git(
        "show", "--format=", "--cc", "--unified=0", "--text", "--no-color",
        "--no-ext-diff", "--no-textconv", commit,
    )  # fmt: skip
    path, number, columns = "", 0, 0
    for line in diff.split("\n"):
        if line.startswith("diff "):
            columns = 0
        elif hunk := HUNK.match(line):
            columns, number = len(hunk[1]) - 1, int(hunk[2])
        elif columns == 0:
            if line.startswith("+++ "):
                path = line.removeprefix("+++ ").removeprefix("b/").rstrip("\t")
        elif "-" not in line[:columns] and not line.startswith("\\"):
            if line[:columns] == "+" * columns:
                yield Text(commit, path, number, line[columns:])
            number += 1


def _texts(commit: str) -> Iterator[Text]:
    message = _git("show", "--no-patch", "--format=%B", commit).rstrip("\n")
    for number, line in enumerate(message.split("\n"), 1):
        yield Text(commit, None, number, line)
    yield from _paths(commit)
    yield from _added(commit)


def _generated(value: str) -> bool:
    """Whether a value looks made by a machine and not written: letters and
    digits mixed throughout, with none of the words and separators of a name, a
    path or a placeholder."""
    if re.search(r"[${}()<>]|\.\.\.|://|^[/.~]|^\w+(?:\.\w+)+$", value):
        return False
    runs = re.findall(r"[a-z]+|[A-Z]+|\d+", value)
    if not any(run.isdigit() for run in runs) or len(value) / len(runs) > 3.5:
        return False
    counts = Counter(value)
    entropy = -sum(n / len(value) * math.log2(n / len(value)) for n in counts.values())
    return entropy >= 3.3


def _environment() -> dict[str, str]:
    """The environment's secrets, by their variable."""
    missing = [name for name in ACCOUNT if not os.environ.get(name)]
    if missing:
        raise Failed(f"{' and '.join(missing)} not set: nothing to look for them by")
    others = {
        name: value
        for name, value in os.environ.items()
        if SECRET_NAME.search(name) and len(value) >= SECRET_LENGTH
    }
    return others | {name: os.environ[name] for name in ACCOUNT}


def _found(text: str, secrets: dict[str, str]) -> Iterator[tuple[str, str]]:
    """The rules and the variables a line has a hit of, each with what was found."""
    for name, value in secrets.items():
        if value in text:
            yield f"the value of {name}", value
    for rule, pattern in RULES.items():
        for match in re.finditer(pattern, text):
            yield rule, match[0]
    for rule, literal in LITERALS.items():
        for match in literal.finditer(text):
            value = next(group for group in match.groups() if group)
            if _generated(value):
                yield rule, value


def _where(text: Text, secrets: dict[str, str]) -> str:
    """Where a hit is, with `***` for what the path itself has of one."""
    path = text.path
    if path is not None:
        for _, found in _found(path, secrets):
            path = path.replace(found, "***")
    return text._replace(path=path).where


def main() -> int:
    arguments = sys.argv[1:]
    if len(arguments) > 1 or any(argument.startswith("-") for argument in arguments):
        print(__doc__)
        return 2
    scanned = (
        arguments[0]
        if arguments
        else os.environ.get("DEV_PUSH_RANGE", "origin/main..main")
    )
    try:
        repo = Path(_git("rev-parse", "--show-toplevel").strip()).name
        secrets = _environment()
        commits = _git("rev-list", "--reverse", scanned, "--").split()
        read = hits = 0
        for commit in commits:
            for text in _texts(commit):
                read += 1
                for rule in dict.fromkeys(r for r, _ in _found(text.text, secrets)):
                    if (repo, text.path or "", rule) in ACCEPTED:
                        continue
                    hits += 1
                    print(f"HIT {commit[:12]} {_where(text, secrets)}: {rule}")
    except Failed as failed:
        print(f"scan-credentials: no scan: {failed}")
        return 2
    print(
        f"scan-credentials: {repo} {scanned}: {len(commits)} commits, {read} lines"
        f" read for {len(RULES) + len(LITERALS)} patterns and {len(secrets)} values"
        f" of this environment: {f'{hits} hits' if hits else 'nothing found'}"
    )
    if hits:
        print(
            "scan-credentials: what was found is in the history the push publishes,"
            " so the commit that has it has to change; a later one does not take it"
            " back. A hit that is no secret gets an entry in ACCEPTED, in"
            " PilotApp's scripts/scan-credentials.py."
        )
    return 1 if hits else 0


if __name__ == "__main__":
    sys.exit(main())
