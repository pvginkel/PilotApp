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
  password, a token or a key;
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
driver stopped with: a decision's section that quotes the HIT line, whose `by`
is not Pilot's `agent`, and whose `answer` begins with `accept`, as the driver's
option `Accept it` does, or whose `note` does. Alone, or as `accept it`, `accept
them` or `accept all`, that takes in every hit its section quotes; followed by ids,
those alone. A reason may follow, behind a comma or a full stop. Where both speak of
accepting, the note says what. An answer that leaves in doubt what it accepts accepts nothing, and
is named. The documents are those in the slice's `asks/`, which the scan finds from
DEV_DELIVERY_DIR, or what --answers names. Each hit cleared so is printed as
ACCEPTED, with the document and the answer.

Exit status:
    0  nothing found, or every hit accepted
    1  a hit, or several, that no answer accepts
    2  the scan could not be made: no such range or document, git failed, or the
       test account's variables are not set
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
import math
import os
import re
import subprocess
import sys
import textwrap
from collections import Counter
from collections.abc import Iterable, Iterator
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
        r"LS0tLS1CRUdJTi[A-Za-z0-9+/]{0,24}?"
        r"(?:UFJJVkFURSBLRV|BSSVZBVEUgS0VZ|QUklWQVRFIEtFW)[A-Za-z0-9+/=]*"
    ),
}
"""The header of a key, which the key's lines follow. In base64, as a Secret of
Kubernetes holds it, `PRIVATE KEY` reads in one of three ways, by where it
starts."""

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

NAMED = r"""(?:passw(?:or)?d|secret|token|api[_-]?key|private[_-]?key
    |access[_-]?key|credentials?)"""
QUOTE = r"""\\*["'`]"""
VALUE = rf"""(?: {QUOTE} ([^"'`\s\\]{{16,}}) {QUOTE}
    | ([A-Za-z0-9+/_=-]{{16,}}) (?=[\s,;&)}}\]"'`\\<]|$) )"""

LITERAL = "a literal password, token or key"
LITERALS = [
    # `token = "…"`, `token: str = "…"`, `"token": "…"`, `${TOKEN:-…}`,
    # `env["TOKEN"] or "…"`, `get("TOKEN", "…")`.
    (
        LITERAL,
        rf"""(?ix) {NAMED} [\w.-]{{0,24}} (?<!id)
        (?: {QUOTE} \s*+ , | (?:{QUOTE})? [\])]? \s*+
            (?: :[\w.|\[\] ]{{1,40}}= | :=|:-|=>|[:=] | \?\?=?|\|\||\bor\b ) )
        \s*+ \(? \s*+ {VALUE}""",
    ),
    # `--password …`
    (LITERAL, rf"(?ix) --[\w-]{{0,24}} {NAMED} [\w-]{{0,24}} [ ]++ {VALUE}"),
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


def _changed(commit: Commit) -> dict[str, bool]:
    """The paths the commit changes, a merge's beside each of its parents, and
    whether it still has a file there."""
    sides = []
    for parent in commit.parents:
        listed = _git(
            "diff-tree", "-r", "--name-status", "--no-renames", "-z", parent, commit.id
        ).split("\0")
        sides.append(dict(zip(listed[1::2], listed[::2], strict=False)))
    return {
        path: status != "D"
        for path, status in sides[0].items()
        if all(path in side for side in sides[1:])
    }


# What is looked for.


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


def found_in(line: str, secrets: Secrets, above: str = "") -> list[tuple[str, str]]:
    """The rules and the variables a line has a hit of, each with what was found.
    A value in a literal that is a credential of a known kind is that one alone."""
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


def _whole_key(texts: list[Text], at: int, header: str) -> str:
    """The key behind a header: up to its end marker, or without one to the last
    of the lines added with it."""
    first = texts[at]
    lines = []
    for number, text in enumerate(texts[at:], first.line):
        if (text.path, text.line) != (first.path, number):
            break
        lines.append(text.text)
    whole = "\n".join(lines).replace("\0", "")
    return whole[whole.index(header) :].partition("-----END ")[0]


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


def masked(text: str, found: Iterable[tuple[str, str]]) -> str:
    for _, value in found:
        text = text.replace(value, "***")
    return text


def _hits(
    repo: str, commit: Commit, texts: list[Text], secrets: Secrets
) -> Iterator[Hit]:
    """The hits in the texts of a commit. A value of the environment's goes into no
    id, where a short one could be guessed from it: its variable does."""
    for at, text in enumerate(texts):
        found = found_in(text.text, secrets, text.above)
        if not found:
            continue
        path = text.path
        if path is not None:
            path = masked(path, [*found, *found_in(path, secrets)])
        for rule, value in found:
            if rule in KEYS:
                value = _whole_key(texts, at, value)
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
    quoted: set[str]
    """The ids of the hits its section quotes."""

    def told(self, secrets: Secrets) -> str:
        words = masked(self.words, found_in(self.words, secrets))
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


QUOTED = re.compile(r"^(?:> ?)?HIT .* \[([0-9a-f]{12})\](?: and \d+ more)?$", re.M)
ID = re.compile(r"\b[0-9a-f]{12}\b", re.I)
ACCEPT = re.compile(
    r"""(?isx) accept :?
    (?: [ \t]+ (?:it|them|all) \b
      | (?P<ids> (?: (?: [\s,`\[\]] | \band\b )+ [0-9a-f]{12} \b )+ [`\]]* ) )?
    (?P<reason> [ \t]* (?: [-\n.,;:!(–—] .* )? )"""
)
RESERVE = re.compile(r"\b(?:but|except|not|only|without|unless)\b", re.I)


def _accepted(words: str, quoted: set[str]) -> set[str]:
    """The hits that an answer accepts, of those its section quotes. An answer that
    leaves in doubt which it means accepts none: one with an id in its reason or
    one its section has not, and one over several hits whose reason holds back."""
    said = ACCEPT.fullmatch(words)
    if said is None or ID.search(said["reason"]):
        return set()
    if said["ids"]:
        named = set(ID.findall(said["ids"].lower()))
        return named if named <= quoted else set()
    if len(quoted) > 1 and RESERVE.search(said["reason"]):
        return set()
    return quoted


def _answers(documents: list[Path]) -> Iterator[Answer]:
    """What persons answered about hits: by the note, or by an answer that is an
    acceptance itself, with a note that does not say of what as its reason."""
    for document in documents:
        name = f"{document.parent.name}/{document.name}"
        for section, keys in _blocks(document.read_text("utf-8", "replace")):
            answer, note = keys.get("answer", ""), keys.get("note", "")
            if "accept" in answer.lower() and "accept" not in note.lower():
                words = f"{answer}\n{note}".strip()
            else:
                words = note
            by = keys.get("by", "agent")
            quoted = set(QUOTED.findall(section))
            if answer and by != "agent" and quoted and "accept" in words.lower():
                yield Answer(name, by, words, _accepted(words, quoted), quoted)


def _documents(named: str | None) -> list[Path]:
    """The documents that can hold an answer: those named, or the slice's own, whose
    folder the driver's DEV_DELIVERY_DIR, `<slice>/delivery/r<N>/<name>`, tells."""
    if named is None and (own := os.environ.get("DEV_DELIVERY_DIR")):
        return sorted((Path(own).parents[2] / "asks").glob("*.md"))
    if named is None:
        return []
    if not Path(named).exists():
        raise Failed(f"no document {named}")
    return sorted(Path(named).glob("*.md")) if Path(named).is_dir() else [Path(named)]


ADVICE = """\
Each HIT looks like a password, a token or a key that this push would publish, or \
changes this check itself. A real one has to come out of the commit that has it, and \
has to be revoked if it ever was anywhere else.
If none of them is a secret, answer `Accept it`. If only some are none, answer `Clear \
it` with the note `accept <id>` for those: the id is what stands in brackets.
Only you can clear one."""


def _say(line: str) -> None:
    print(f"scan-credentials: {line}")


def _scan(repo: str, pushed: list[Commit], secrets: Secrets) -> tuple[int, Hits]:
    """How many lines the commits have to read, and what is found in them."""
    read = 0
    hits: Hits = {}
    for commit in pushed:
        paths = [Text(path, 0, path) for path, held in _changed(commit).items() if held]
        texts = [*_message(commit), *paths, *added(commit)]
        read += len(texts)
        for hit in _hits(repo, commit, texts, secrets):
            hits.setdefault(hit.id, {})[hit] = None
        for hit in _changes_of_the_scan(repo, commit):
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
        if not answer.accepts and not answer.quoted.isdisjoint(held):
            _say(
                f"not understood, so it accepts nothing: {answer.told(secrets)}. Write"
                " `accept` alone, or `accept` and the ids of those it is about."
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
