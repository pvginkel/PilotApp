#!/usr/bin/env python3
"""The scan for credentials: whether a push would publish one.

Usage, from anywhere in the repository to be pushed:
    scripts/scan-credentials.py [--answers <document or folder>] [<range>]

The run loop's driver runs it before every push (`before` in .aiworkflowrc's
[delivery] table, docs/slice-delivery.md § Before the push), over the range in
DEV_PUSH_RANGE. A session that pushes by hand names the range, or leaves it out
for `origin/main..main`. The driver runs the scan that PilotApp's origin has and
never the working tree's, which the slice itself can write:

    S=$(git -C "$DEV_PROJECT_ROOT" show origin/main:scripts/scan-credentials.py) \\
        && timeout 900 python3 -I -c "$S"

So this is one file, of the standard library alone, that never asks where it is.

It reads what the push adds and nothing the repository holds already: of each
commit of the range its message, the paths it changes and every line it adds, so
that a line a later commit takes out again is read too: the push publishes the
history. In each it looks for:

- the patterns of RULES: what a kind of token or key looks like, whoever's it
  is, and those of LITERALS: a generated value written as the literal of a
  password, a token or a key. A private key is its lines, any of which a commit
  can change alone, so it is looked for in the whole of each file changed;
- the values of the secrets in this environment: the test account's name and
  password, and what every other variable holds that is named a token, a
  password or a secret; as they are, percent-encoded, escaped or in base64.

In PilotApp a commit that changes this scan, or the lines of .aiworkflowrc that
call it, is a hit as well: the next push is scanned with what it made of it.

No pattern finds an excerpt of a real project or chat, which is the slice
review's to find (docs/change-discipline.md).

A hit is printed as `HIT <commit> <where>: <rule> [<id>]`, once with the first
place where it is in several. What was found is never printed: the output reaches
a document and a session. The id stands for what was looked at and no more: that
value, in that file of that repository. A rebase leaves it as it is, and another
value has another.

Only a person clears a hit that is no secret, by answering the document the
driver stopped with: a decision whose section quotes the HIT line and whose `by`
is not Pilot's `agent`. `Accept it`, the driver's option, takes in every hit the
section quotes, and its note is the reason. `Clear it` with a note that begins
with `accept` does too, or takes in the ids that follow the word alone; a reason
may follow behind a comma or a full stop. A reason has to say that the hits are
none, `These are not secrets` or `Invented for the tests`. One that says so of
some of them alone, sets a condition or says something else leaves in doubt what
it accepts: such an answer accepts nothing, and is named. The documents are those in
the slice's `asks/`, which the scan finds from DEV_DELIVERY_DIR, or what
--answers names. Each hit cleared so is printed as ACCEPTED, with the document
and the answer.

Exit status:
    0  nothing found, or every hit accepted
    1  a hit, or several, that no answer accepts
    2  the scan could not be made: no such range or document, git failed, or the
       test account's variables are not set
"""

from __future__ import annotations

import argparse
import base64
import functools
import hashlib
import json
import math
import os
import re
import subprocess
import sys
import textwrap
from collections import Counter
from collections.abc import Collection, Iterable, Iterator
from itertools import chain, zip_longest
from pathlib import Path
from typing import NamedTuple

ACCOUNT = ("PILOT_DEV_TEST_USERNAME", "PILOT_DEV_TEST_PASSWORD")
"""The dev stage's test account, which every environment of the project has."""

SECRET_NAME = re.compile(r"(?:TOKEN|PASSWORD|SECRET)$")
SECRET_LENGTH = 16
"""The variables whose values are looked for beside the account's: those named
so, but for a value this short, which a text can hold by chance."""

START = (
    r"(?:(?<![A-Za-z0-9])|(?<=\\[abefnrtv0])|(?<=\\x[0-9A-Fa-f]{2})"
    r"|(?<=\\u[0-9A-Fa-f]{4})|(?<=%[0-9A-Fa-f]{2})|(?<=\[m)|(?<=\dm))"
)
"""Where a credential starts whose first characters other text has as well, as
`disk-` has `sk-`: not behind a letter or a digit, but for one that ends an
escape (`\\n`), a percent escape (`%3A`) or a colour code (`\\x1b[32m`)."""

KEYS = {
    "a private key": r"-----BEGIN (?:[A-Z0-9]+ )*PRIVATE KEY(?: BLOCK)?-----",
    "a private key in base64": (
        r"(?:LS0tLS1CRUdJTi|0tLS0tQkVHSU4g|tLS0tLUJFR0lOI)[A-Za-z0-9+/]{0,24}?"
        r"(?:UFJJVkFURSBLRV|BSSVZBVEUgS0VZ|QUklWQVRFIEtFW)[A-Za-z0-9+/=]*"
    ),
}
"""The header of a key, which the key's lines follow. In base64, as a Secret of
Kubernetes holds it, both ends of the header read in one of three ways, by where
they start."""

KEY_LINES = re.compile(r".*(?:\n[^\w\n]*+\w[\w+/=-]*+[^\w\n]*+$)*", re.M)
"""The lines of a key that has no end marker, as one in base64: the rest of its
header's, and those of one word that follow it."""

RULES = KEYS | {
    "a GitHub token": r"gh[pousr]_[A-Za-z0-9]{36,}|github_pat_[A-Za-z0-9_]{60,}",
    "a GitLab token": r"glpat-[A-Za-z0-9_-]{20,}",
    "an Anthropic key": r"sk-ant-[A-Za-z0-9_-]{24,}",
    "an OpenAI key": START + r"sk-(?:proj-|svcacct-|admin-)?[A-Za-z0-9_-]{40,}",
    "an AWS key id": r"(?:AKIA|ASIA)[A-Z0-9]{16}(?![A-Za-z0-9])",
    "a Google key": r"AIza[A-Za-z0-9_-]{35}(?![A-Za-z0-9])",
    "a Slack token": r"xox[abeoprs]-[A-Za-z0-9-]{20,}",
    "a Telegram bot's token": r"\d{8,10}:AA[A-Za-z0-9_-]{33}(?![A-Za-z0-9])",
    "a Vault token": r"hv[bsr]\.[A-Za-z0-9_-]{24,}",
    "a YouTrack token": r"perm[:-][A-Za-z0-9+/=]{4,}\.[A-Za-z0-9+/=-]{2,}\.[A-Za-z0-9]{20,}",
    "an npm token": r"npm_[A-Za-z0-9]{36}(?![A-Za-z0-9])",
    "a PyPI token": r"pypi-AgE[A-Za-z0-9_-]{40,}",
    "a Docker token": r"dckr_[ops]at_[A-Za-z0-9_-]{24,}",
    "a Jenkins token": START + r"11[0-9a-f]{32}(?![A-Za-z0-9])",
    "a signed JWT": r"eyJ[A-Za-z0-9_-]{16,}\.eyJ[A-Za-z0-9_-]{16,}\.[A-Za-z0-9_-]{32,}",
}
"""What each kind of credential looks like. Their issuers give most a prefix for
exactly this."""

NAMED = r"""(?:passw(?:or)?d|passphrase|\bpwd|_pass\b|secret|token|credentials?
    |(?:api|private|access|account|encryption|signing)[_-]?key)"""
QUOTE = r"""\\*["'`]"""
VALUE = rf"""(?: (?:[bfu@$](?=["']))? (?:{QUOTE}){{1,3}}
      ((?:[^"'`\s\\]|\\+[^"'`\s\\]){{16,}}+) {QUOTE}
    | ([^\s"'`\\,;&(){{}}\[\]<>]{{16,}}+) (?=[\s,;&)}}\]"'`\\<]|$) )"""

LITERAL = "a literal password, token or key"
LITERALS = [
    # `token = "…"`, `token: str = "…"`, `"token": "…"`, `token == "…"`,
    # `${TOKEN:-…}`, `env["TOKEN"] or "…"`, `get("TOKEN", "…")`, `SecretStr("…")`,
    # `tokens = ["…"]`, `<password>…</password>`, `The password is …`,
    # `**Password:** …`, `| password | … |`, and `password: |` or `tokens:` with
    # the value or the list below it.
    (
        LITERAL,
        rf"""(?ix) {NAMED} [\w.-]{{0,24}} (?<!id)
        (?: {QUOTE} \s*+ , | (?:{QUOTE})? [\])*|]{{0,2}} \s*+
            (?: :[\w.|\[\] ]{{1,40}}= | :=|:-|=>|={{2,3}} | [:=(>|]\*{{0,2}}
              | \?\?=?|\|\| | \bor\b|\bis\b ) )
        \s*+ (?: [(\[] | -[ ] | [|>][-+\d]*+ )? \s*+ {VALUE}""",
    ),
    # `--password …`, a Dockerfile's `ENV API_TOKEN …`, `set API_TOKEN …`,
    # `WITH PASSWORD '…'`.
    (
        LITERAL,
        rf"""(?ix) (?: --[\w-]{{0,24}} | \b(?:ENV|setx?(?:[ ]-x)?)[ ]++\w{{0,40}}
            | \bWITH[ ] ) {NAMED} [\w-]{{0,24}} [ ]++ {VALUE}""",
    ),
    # `curl -u name:…`
    (
        LITERAL,
        rf"""(?x) (?<![\w-]) (?:-u|--user) (?:{QUOTE},)? [ =]*+ (?:{QUOTE})?
        [^\s:"'`]{{1,60}} : ([^\s"'`\\]{{12,}})""",
    ),
    # A container's variable, `name: TOKEN` and `value: …`.
    (
        LITERAL,
        rf"""(?ix) \bname (?:{QUOTE})? \s*+ [:=] \s*+ (?:{QUOTE})?
        [\w.-]{{0,40}} {NAMED} [\w.-]{{0,24}} (?<!id) (?:{QUOTE})? ,?
        \s++ (?:{QUOTE})? value (?:{QUOTE})? \s*+ [:=] \s*+ {VALUE}""",
    ),
    ("a password in a URL", r"""://[^\s:/@"'`<>]*:([^\s/@"'`<>]{12,})@"""),
    (
        "a literal Authorization header",
        r"(?i)(?:Bearer|Basic)\s++([A-Za-z0-9+/_=.~-]{20,})",
    ),
    ("an OpenBao token", START + r"[sbr]\.([A-Za-z0-9_-]{24,})"),
]
"""A value where a credential stands, counted only where it is a generated one:
an invented one says what it is (`a-token`), and a reference names a variable.
The id of one, a Jenkins credential's, is none. Each is looked for over a line
and the one above it, which can hold the name."""

SCAN = "scripts/scan-credentials.py"
CONTRACT = ".aiworkflowrc"
SCAN_CHANGED = "a change of this scan"


class Failed(Exception):
    """The scan could not be made."""


# What the push adds.


def _git(*arguments: str) -> str:
    """Git's answer about what the commits hold themselves: what a user's or a
    repository's configuration, a `git replace` or a graft makes of them is left
    out, here and by asking the commands whose output no configuration changes."""
    result = subprocess.run(
        ["git", "--no-replace-objects", "-c", "core.quotePath=false", *arguments],
        capture_output=True,
        check=False,
        env={**os.environ, "GIT_GRAFT_FILE": os.devnull},
    )
    if result.returncode != 0:
        said = result.stderr.decode("utf-8", "replace").strip()
        raise Failed(f"git {arguments[0]} failed: {said}")
    return result.stdout.decode("utf-8", "replace")


class Text(NamedTuple):
    """One line a commit adds, a line of its message, or a path it changes."""

    path: str | None
    """The file's path, or None for the message."""
    line: int
    """Its number, 0 for the path itself."""
    text: str
    above: str = ""
    """The line before it, whoever wrote that."""

    @property
    def where(self) -> str:
        if self.path is None:
            return f"line {self.line} of its message"
        return f"{self.path}:{self.line}" if self.line else f"{self.path}, the path"


class Commit(NamedTuple):
    id: str
    parents: list[str]
    """What it is read against: the first commit of all, against an empty tree."""


EMPTY_TREE = "4b825dc642cb6eb9a060e54bf8d69288fbee4904"


def commits(scanned: str) -> list[Commit]:
    """The commits of the range, the oldest first."""
    listed = _git("rev-list", "--reverse", "--parents", scanned, "--").splitlines()
    return [
        Commit(commit, parents or [EMPTY_TREE])
        for commit, *parents in map(str.split, listed)
    ]


HUNK = re.compile(r"^@@ -\S+ \+(\d+)(?:,\d+)? @@")


def added_between(old: str, new: str) -> dict[tuple[str, int], Text]:
    """The lines that the second of two trees has beside the first, by their path
    and number. A binary file is read as text."""
    diff = _git(
        "diff-tree", "-r", "--patch", "--unified=1", "--text", "--find-renames", old, new
    )  # fmt: skip
    lines = {}
    path, number, above = "", 0, ""
    for line in diff.split("\n"):
        if line.startswith("diff "):
            number = 0
        elif hunk := HUNK.match(line):
            number, above = int(hunk[1]), ""
        elif number == 0:
            if line.startswith("+++ "):
                path = line.removeprefix("+++ ").removeprefix("b/").rstrip("\t")
        elif line[:1] not in ("-", "\\"):
            if line.startswith("+"):
                lines[path, number] = Text(path, number, line[1:], above)
            above = line[1:]
            number += 1
    return lines


def added(commit: Commit) -> list[Text]:
    """The lines the commit adds. Of a merge that is what it holds beside each of
    its parents: a line one of them has came with that parent."""
    first, *others = [added_between(parent, commit.id) for parent in commit.parents]
    return [
        text for place, text in first.items() if all(place in other for other in others)
    ]


def _message(commit: Commit) -> list[Text]:
    _, _, message = _git("cat-file", "commit", commit.id).partition("\n\n")
    lines = message.rstrip("\n").split("\n")
    return [
        Text(None, number, line, above)
        for number, (above, line) in enumerate(
            zip(["", *lines], lines, strict=False), 1
        )
    ]


class File(NamedTuple):
    """What a tree has at a path, as git lists it."""

    mode: str
    blob: str

    @property
    def there(self) -> bool:
        return self.mode != "000000"


def _changed(commit: Commit) -> dict[str, list[File]]:
    """The paths the commit changes, a merge's beside each of its parents: each with
    the file it has there, and after it the one it had in each parent, under its
    old name where it moved."""
    sides: list[dict[str, list[File]]] = []
    for parent in commit.parents:
        raw = ("diff-tree", "-r", "--raw", "--find-renames", "-z", parent, commit.id)
        listed = iter(_git(*raw).split("\0"))
        sides.append({})
        for entry in filter(None, listed):
            old_mode, new_mode, old, new, how = entry.removeprefix(":").split()
            path = next(listed)
            if how.startswith("R"):
                path = next(listed)
            sides[-1][path] = [File(new_mode, new), File(old_mode, old)]
    return {
        path: [files[0], *(side[path][1] for side in sides)]
        for path, files in sides[0].items()
        if all(path in side for side in sides[1:])
    }


# What is looked for.


REFERENCE = re.compile(
    r"""(?x) ^\$ | \$[{(] | \$[A-Z_]{3} | \{\w*\} | <[\w-]+> | ^[\w.]+\(.*\)$
    | \.\.\. | :// | ^[/.~] | ^\w{1,20}(?:\.\w{1,20})+$"""
)
"""What stands for a value: a variable, a placeholder, a call, an address, a path or
a dotted name."""


def _generated(value: str) -> bool:
    """Whether a value looks made by a machine and not written: letters and
    digits mixed throughout, with none of the words and separators of a name, a
    path or a placeholder."""
    if REFERENCE.search(value):
        return False
    runs = re.findall(r"[a-z]+|[A-Z]+|\d+", value)
    if not any(run.isdigit() for run in runs) or len(value) / len(runs) > 3.5:
        return False
    counts = Counter(value)
    entropy = -sum(n / len(value) * math.log2(n / len(value)) for n in counts.values())
    return entropy >= 3.3


BASE64_LENGTH = 6
"""What of a value in base64 is enough to know it by."""


def _forms(value: str) -> re.Pattern[str]:
    """A value as a text can hold it: each character as it is, behind a backslash,
    percent-encoded or as a `\\u` escape; or in base64, where it reads in one of
    three ways, by where it starts in what was encoded. What stands before and
    after it there shares its first and last characters, which are left out."""
    plain = ""
    for char in value:
        if char.isascii() and char.isalnum():
            plain += char
            continue
        percent = "".join(f"%{byte:02X}" for byte in char.encode())
        space = r"|\+" if char == " " else ""
        plain += rf"(?:\\?{re.escape(char)}|(?i:{percent}|\\u{ord(char):04x}){space})"
    forms = [plain]
    held = value.encode()
    for before in range(3):
        encoded = base64.b64encode(b"\0" * before + held).decode()
        own = encoded[(before * 8 + 5) // 6 : (before + len(held)) * 8 // 6]
        if len(own) >= BASE64_LENGTH:
            forms.append(own.replace("+", "[+-]").replace("/", "[/_]"))
    return re.compile("|".join(forms))


Secrets = dict[str, re.Pattern[str]]


def environment() -> Secrets:
    """The environment's secrets, by their variable."""
    missing = [name for name in ACCOUNT if not os.environ.get(name, "").strip()]
    if missing:
        raise Failed(f"{' and '.join(missing)} not set: nothing to look for them by")
    return {
        name: _forms(value.strip())
        for name, value in os.environ.items()
        if name in ACCOUNT or (SECRET_NAME.search(name) and len(value) >= SECRET_LENGTH)
    }


def _literals(line: str, above: str) -> Iterator[tuple[str, str]]:
    """The generated values that stand in a line where a credential does, by that
    line alone, or where that has none with the one above it."""
    for rule, literal in LITERALS:
        for before in ("", f"{above}\n"):
            values = [
                next(filter(None, match.groups()))
                for match in re.finditer(literal, before + line)
                if match.end() > len(before)
            ]
            if generated := [value for value in values if _generated(value)]:
                yield from ((rule, value) for value in generated)
                break


Found = tuple[str, str]
"""A rule or a variable, and what was found by it."""


def found_in(line: str, secrets: Secrets, above: str = "") -> list[Found]:
    """The rules and the variables a line has a hit of, each with what was found:
    of a private key its header alone. A value in a literal that is a credential of
    a known kind is that one alone."""
    found = [
        (f"the value of {name}", match[0])
        for name, forms in secrets.items()
        for match in forms.finditer(line)
    ]
    found += [
        (rule, match[0])
        for rule, pattern in RULES.items()
        for match in re.finditer(pattern, line)
    ]
    for rule, value in _literals(line, above):
        if not any(value in known for _, known in found):
            found.append((rule, value))
    if "\0" in line:
        # Text in UTF-16 has one behind or before each of its characters.
        found += found_in(line.replace("\0", ""), secrets, above.replace("\0", ""))
    return found


Keys = dict[tuple[str, str], int]
"""Private keys, each by its rule and the whole of it, with its header's line."""


def _keys_in(text: str) -> Keys:
    """The private keys of a text, each up to its end marker."""
    text = text.replace("\0", "")
    keys: Keys = {}
    for rule, header in KEYS.items():
        headers = list(re.finditer(header, text))
        for begun, following in zip_longest(headers, headers[1:]):
            after = text[begun.end() : following.start() if following else None]
            body, marker, _ = after.partition("-----BEGIN ")[0].partition("-----END ")
            if not marker:
                body = KEY_LINES.match(after)[0]  # type: ignore[index]
            line = text.count("\n", 0, begun.start()) + 1
            keys.setdefault((rule, begun[0] + body), line)
    return keys


@functools.cache
def _keys_of(file: File) -> Keys:
    """Those of a file, of which a submodule is none."""
    if file.mode in ("000000", "160000"):
        return {}
    return _keys_in(_git("cat-file", "blob", file.blob))


def _new_keys(
    message: list[Text], changed: dict[str, list[File]]
) -> Iterator[tuple[Text, Found]]:
    """The private keys of a commit's message, and those of a file that it had in no
    parent."""
    for key, line in _keys_in("\n".join(text.text for text in message)).items():
        yield Text(None, line, ""), key
    for path, (file, *before) in changed.items():
        for key, line in _keys_of(file).items():
            if not any(key in _keys_of(old) for old in before):
                yield Text(path, line, ""), key


class Hit(NamedTuple):
    commit: str
    where: str
    rule: str
    id: str

    def __str__(self) -> str:
        return f"{self.commit[:12]} {self.where}: {self.rule} [{self.id}]"


Hits = dict[str, dict[Hit, None]]
"""The places of each hit by its id, in the order they were found."""


def _id(repo: str, path: str | None, rule: str, value: str) -> str:
    said = "\0".join((repo, path or "", rule, value))
    return hashlib.sha256(said.encode()).hexdigest()[:12]


def masked(text: str, found: Iterable[Found]) -> str:
    for _, value in sorted(found, key=lambda one: -len(one[1])):
        text = text.replace(value, "***")
    return text


def _hits(
    repo: str,
    commit: Commit,
    found: Iterable[tuple[Text, list[Found]]],
    secrets: Secrets,
) -> Iterator[Hit]:
    """The hits of a commit, of what was found in each of its texts. A value of the
    environment's goes into no id, where a short one could be guessed from it: its
    variable does."""
    for text, values in found:
        path = text.path
        if values and path is not None:
            path = masked(path, [*values, *found_in(path, secrets)])
        for rule, value in values:
            for name, forms in secrets.items():
                value = forms.sub(name, value)
            where = text._replace(path=path).where
            yield Hit(commit.id, where, rule, _id(repo, path, rule, value))


def _file(tree: str, path: str) -> str:
    """A file of a tree, empty where it has none."""
    blob = _git("ls-tree", "--full-tree", "--format=%(objectname)", tree, path).strip()
    return _git("cat-file", "blob", blob) if blob else ""


def _scan_of(tree: str) -> dict[str, str]:
    """What decides in a tree of PilotApp which scan the next push gets."""
    calls = [
        line for line in _file(tree, CONTRACT).split("\n") if Path(SCAN).stem in line
    ]
    return {SCAN: _file(tree, SCAN), CONTRACT: "\n".join(calls)}


def _changes_of_the_scan(repo: str, commit: Commit) -> Iterator[Hit]:
    if repo != "PilotApp":
        return
    before = [_scan_of(parent) for parent in commit.parents]
    for path, now in _scan_of(commit.id).items():
        if all(scan[path] != now for scan in before):
            yield Hit(commit.id, path, SCAN_CHANGED, _id(repo, path, SCAN_CHANGED, now))


# What the operator answered.


class Answer(NamedTuple):
    """A person's answer about hits, in a document of the slice's."""

    document: str
    by: str
    words: str
    accepts: set[str]
    """The ids it covers, none of them where it is not understood."""
    named: set[str]
    """The ids its section has."""

    def told(self, secrets: Secrets) -> str:
        """The answer, without what looks like a credential in it, by itself too."""
        found = found_in(self.words, secrets)
        for word in re.findall(r"[\w+=-]+", self.words):
            if _generated(word) and not ID.fullmatch(word):
                found.append((LITERAL, word))
        words = masked(self.words, found)
        return f'{self.document}, {self.by}: "{textwrap.shorten(words, 160)}"'


FENCE = re.compile(r" {0,3}(`{3,}(?=[^`]*$)|~{3,})(.*)")
BLOCK = re.compile(r"\s*(?:decision|question|action)\s+id=\S+\s*")
KEY = re.compile(r"( *)(\w+):(?: +(.*))?")


def _blocks(text: str) -> Iterator[tuple[str, dict[str, str]]]:
    """The blocks of a document (docs/block-dsl.md), each as the text of its own
    section, that since the block before it, and its keys."""
    section: list[str] = []
    block: list[str] | None = None
    fence = ""
    for line in map(str.rstrip, text.split("\n")):
        if fence and re.fullmatch(rf" {{0,3}}{fence}{fence[0]}*", line):
            fence = ""
            if block is not None:
                yield "\n".join(section), _keys(block)
                section, block = [], None
        elif block is not None:
            block.append(line)
        else:
            section.append(line)
            if not fence and (opened := FENCE.fullmatch(line)):
                fence = opened[1]
                block = [] if BLOCK.fullmatch(opened[2]) else None


def _keys(block: list[str]) -> dict[str, str]:
    """The keys of a block with a value of their own, which the lines indented
    under one belong to."""
    values: dict[str, list[str]] = {}
    key, indent = "", None
    for line in block:
        named = KEY.fullmatch(line)
        if named and indent in (None, named[1]):
            key, indent = named[2], named[1]
            values[key] = [named[3] or ""]
        elif key:
            values[key].append(line)
    return {key: _value(first.strip(), rest) for key, (first, *rest) in values.items()}


def _value(first: str, rest: list[str]) -> str:
    """A value as it was written, in a literal block, plain or quoted. One whose
    quotes cannot be read stays as it stands, which is no answer to accept by."""
    if re.fullmatch(r"\|[-+0-9]*", first):
        return textwrap.dedent("\n".join(rest)).strip()
    value = " ".join([first, *map(str.strip, rest)]).strip()
    if value.startswith("'"):
        return value[1:-1].replace("''", "'").strip()
    if value.startswith('"'):
        try:
            return str(json.loads(value.replace("\\x", "\\u00"))).strip()
        except ValueError:
            return value
    return value


QUOTED = re.compile(
    r"^[ \t>*+`\d.)-]*HIT \S+ (.*) \[([0-9a-f]{12})\](?: and \d+ more)?[ \t`]*$", re.M
)
"""A hit as it is printed, its place and its id, in a quote, a list or as code."""
ID = re.compile(r"\b[0-9a-f]{12}\b", re.I)
ACCEPT = re.compile(
    r"""(?isx) accept :?
    (?: [ \t]+ (?:it|them|all) \b
      | (?P<ids> (?: (?: [\s,`\[\]] | \band\b )+ [0-9a-f]{12} \b )+ [`\]]* ) )?
    (?P<reason> [ \t]* (?: [-\n.,;:!(–—] .* )? )"""
)

NONE = (
    r"(?:invented|made\s+(?:(?:\w+\s+)?up|by|for|of|when|while)|fakes?|dummy|dummies|examples?"
    r"|samples?|tests?|fixtures?|placeholders?|defaults?|random|generated|repeated"
    r"|noise|false\s+(?:alarm|positive)s?|hash(?:es)?|digests?|checksums?|ids?|uuids?"
    r"|local|harmless|scan)"
)
SAYS_NONE = re.compile(
    rf"""(?ix) \b {NONE} \b
    | (?: \b (?: no | not | none | nothing | never | neither | nobody | cannot )
        | n['’]t ) \b [^,.;:!?]* \b (?: real | live | secrets? | credentials? | keys?
        | passwords? | tokens? | sensitive | works? | worked | used? | open | sign
        | exist(?:s|ed)? | needed | anything | anywhere ) \b
    | \b (?: used | open | belongs? | belong\s+to ) \s+ (?: nowhere | nothing ) \b
    | \b (?: none | nothing ) \s+ works \b
    | \b but\s+(?:they\s+)?are (?: \s+not | n['’]t ) \b"""
)
"""What a reason says of a hit that is no secret. Of the scan's own change that is
`scan`."""

AGREES = re.compile(r"\W*(?:yes|ok|okay|fine|all good|expected|approved)?\W*", re.I)

TAKES_BACK = re.compile(
    rf"""(?isx) \? | \b (?: if | unless | until | till | assum\w+ | provid(?:ed|ing)
        | long\s+as | might | may | maybe | perhaps | probably | guess | hope\w* | doubt\w*
        | but\s+(?:check|ask|look) ) \b
    | (?: \b not | n['’]t ) \s+ (?: an?\s+ )? (?: {NONE} | ok | fine | yet | sure
        | certain | push | accept | know | look | check | open\s+the ) \b
    | (?<! but\sare ) (?<! but\sthey\sare ) (?: \s+not | n['’]t ) \s* (?: $ | [.,;] )
    | \A (?! .* (?: \b (?: no | not | none | nothing | never | neither ) | n['’]t ) \b )
        .* \b (?: real | live | mine | ours ) \b"""
)
"""A condition, a doubt, or that a hit is a secret after all."""

PART = re.compile(
    r"""(?ix) \b (?: \d | first | second | third | fourth | fifth | last | two | three
        | ones | one (?=\s+\w) | others? | another | (?<!nowhere\s) else | rest | some | most
        | mostly | nearly | almost | half | upper | lower | top | bottom | former
        | latter | except\w* | exclud\w+ | without | besides | apart | bar ) \b
    | (?: \b (?: but | not ) | n['’]t ) (?: \s+ (?: not | for | in | from | with ) )*
        \s+ (?: the | that | this | those | these | all | both | every\w* | each | one
        | mine | what ) \b
    | \b (?: only | just ) \s+ (?: the | those ) \b (?! \s+ (?: scan | tests? ) \b )"""
)
"""A word for a part of several hits."""

ONLY_TESTS = re.compile(r"\b(?:but|only|just)\s+(?:the\s+)?tests?\b", re.I)
CLAUSE = re.compile(r"[,;:!\n]|\.(?=\s|$)|\bbut\b|\band(?=\s+the\b)", re.I)
COMMON = set("the thi it and line message change value secret credential".split())
"""The words of a hit's place and rule, without a last `s`, that a reason has without
pointing at it."""


def _words(text: str) -> set[str]:
    found = re.findall(r"\d+|[^\W\d_]{3,}", text.lower())
    return {word.removesuffix("s") for word in found} - COMMON


def _is_plain(reason: str, places: Collection[str]) -> bool:
    """Whether a reason beside an acceptance leaves it whole. It says that the hits
    are no secrets, and sets no condition. Over several it speaks of no part of them:
    where it names a file or a kind that the places of some have and others have not,
    it says of that one, in the same clause, that it is none."""
    if AGREES.fullmatch(reason):
        return True
    if TAKES_BACK.search(reason) or not SAYS_NONE.search(reason):
        return False
    of = [_words(place) for place in places]
    named = set.union(*of) - set.intersection(*of)
    if len(of) > 1 and PART.search(reason):
        return False
    if "test" in named and ONLY_TESTS.search(reason):
        return False
    return all(
        SAYS_NONE.search(clause)
        for clause in CLAUSE.split(reason)
        if named & _words(clause)
    )


def _accepted(words: str, quoted: dict[str, str]) -> set[str]:
    """The hits that an answer accepts, of those its section quotes, given by their
    ids and places. An answer that leaves in doubt which it means accepts none: one
    with an id in its reason or one its section has not, and one whose reason does
    not say of all of them that they are none."""
    said = ACCEPT.fullmatch(words)
    if said is None or not quoted or ID.search(said["reason"]):
        return set()
    if said["ids"]:
        named = set(ID.findall(said["ids"].lower()))
        return named if named <= quoted.keys() else set()
    return set(quoted) if _is_plain(said["reason"], quoted.values()) else set()


def _answers(documents: list[Path]) -> Iterator[Answer]:
    """What persons answered about hits: by an answer that is an acceptance itself,
    whose note is its reason, or by a note that begins with one, beside that or
    beside `Clear it`."""
    for document in documents:
        name = f"{document.parent.name}/{document.name}"
        for section, keys in _blocks(document.read_text("utf-8", "replace")):
            answer, note = keys.get("answer", ""), keys.get("note", "")
            if "accept" in answer.lower() and not note.lower().startswith("accept"):
                words = f"{answer}\n{note}".strip()
            else:
                words = note
            by = keys.get("by") or "agent"
            named = set(ID.findall(section))
            if answer and by != "agent" and named and "accept" in words.lower():
                clears = answer.lower().startswith(("accept", "clear"))
                quoted = {id: place for place, id in QUOTED.findall(section)}
                accepts = _accepted(words, quoted) if clears else set()
                yield Answer(name, by, words, accepts, named)


def _documents(named: str | None) -> list[Path]:
    """The documents that can hold an answer: those named, or the slice's own, whose
    folder the driver's DEV_DELIVERY_DIR, `<slice>/delivery/r<N>/<name>`, tells."""
    if named is None and (own := os.environ.get("DEV_DELIVERY_DIR")):
        return sorted((Path(own).parents[2] / "asks").glob("*.md"))
    if named is None:
        return []
    if not named.endswith(".md"):  # A slice that asked nothing has no such folder.
        return sorted(Path(named).glob("*.md"))
    if not Path(named).exists():
        raise Failed(f"no document {named}")
    return [Path(named)]


ADVICE = """\
Each HIT looks like a password, a token or a key that this push would publish, or \
changes this check itself. A real one has to come out of the commit that has it, and \
has to be revoked if it ever was anywhere else.
If none of them is a secret, answer `Accept it`: it needs no note. If only some are \
none, answer `Clear it` with the note `accept <id>` for those: the id is what stands \
in brackets.
Only you can clear one."""


def _say(line: str) -> None:
    print(f"scan-credentials: {line}")


def _in_line(text: Text, secrets: Secrets) -> list[Found]:
    """What a text has by itself: a private key's header is none, the key is."""
    found = found_in(text.text, secrets, text.above)
    return [(rule, value) for rule, value in found if rule not in KEYS]


def _scan(repo: str, pushed: list[Commit], secrets: Secrets) -> tuple[int, Hits]:
    """How many lines the commits have to read, and what is found in them."""
    read = 0
    hits: Hits = {}
    for commit in pushed:
        message, changed = _message(commit), _changed(commit)
        paths = [
            Text(path, 0, path) for path, (file, *_) in changed.items() if file.there
        ]
        texts = [*message, *paths, *added(commit)]
        read += len(texts)
        found = [(text, _in_line(text, secrets)) for text in texts]
        found += [(text, [key]) for text, key in _new_keys(message, changed)]
        for hit in chain(
            _hits(repo, commit, found, secrets), _changes_of_the_scan(repo, commit)
        ):
            hits.setdefault(hit.id, {})[hit] = None
    return read, hits


def _report(hits: Hits, answers: list[Answer], secrets: Secrets) -> tuple[int, int]:
    """Prints each hit with the answer that accepts it, the open ones last, where
    the driver's document quotes them; how many are open and how many accepted."""
    accepted = {id: answer for answer in answers for id in answer.accepts if id in hits}
    told = {}
    for id, places in hits.items():
        first, *others = places
        told[id] = f"{first} and {len(others)} more" if others else str(first)
    for id, answer in accepted.items():
        print(f"ACCEPTED {told[id]}: {answer.told(secrets)}")
    held = [id for id in hits if id not in accepted]
    for id in held:
        print(f"HIT {told[id]}")
    for answer in answers:
        if not answer.accepts and not answer.named.isdisjoint(held):
            _say(
                f"not understood, so it accepts nothing: {answer.told(secrets)}. Under"
                " the hits as they are printed, answer `Accept it` with no note,"
                " or `Clear it` with the note `accept` and the ids of those it is about."
            )
    return len(held), len(accepted)


def main() -> int:
    parser = argparse.ArgumentParser(
        prog="scan-credentials",
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--answers", metavar="<document or folder>")
    parser.add_argument("range", nargs="?", metavar="<range>")
    given = parser.parse_args()
    scanned = given.range or os.environ.get("DEV_PUSH_RANGE", "origin/main..main")
    try:
        repo = Path(_git("rev-parse", "--show-toplevel").strip()).name
        secrets = environment()
        pushed = commits(scanned)
        read, hits = _scan(repo, pushed, secrets)
        answers = list(_answers(_documents(given.answers)))
    except Failed as failed:
        _say(f"no scan: {failed}")
        return 2
    held, accepted = _report(hits, answers, secrets)
    _say(
        f"{repo} {scanned}: {len(pushed)} commits, {read} lines read for"
        f" {len(RULES) + len(LITERALS)} patterns and {len(secrets)} values of this"
        f" environment: {f'hits {held}, accepted {accepted}' if hits else 'nothing found'}"
    )
    if held:
        print(ADVICE)
    return 1 if held else 0


if __name__ == "__main__":
    sys.exit(main())
