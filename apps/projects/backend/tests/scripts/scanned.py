"""What the tests of `scripts/scan-credentials.py` and `scripts/history-only.py`
share: a repository with commits to push and the scan of them, and values that look
like credentials.

The scan reads this file too, before every push, so each credential here is
invented and put together when a test runs."""

import re
from pathlib import Path
from types import ModuleType

import pytest

from tests.scripts.support import Repo, git, load, run

MIXED = "Ab1"
"""Letters and digits, repeated to the length a kind of token has."""

GENERATED = "".join(
    map("".join, zip("qwertyuiop", "ASDFGHJKLM", "1234567890", strict=True))
)
"""A value of 30 characters that looks made by a machine."""

GITHUB = "ghp_" + MIXED * 12
JENKINS = "11" + "0a" * 16

KEY = "-----BEGIN {}" + "PRIVATE KEY-----"
"""The header of a private key of a kind, `RSA ` say, or of none."""


def key(*body: str, end: bool = True) -> str:
    """A private key of these lines."""
    start = KEY.format("")
    lines = [start, *body, *([start.replace("BEGIN", "END")] if end else [])]
    return "".join(f"{line}\n" for line in lines)


class Pushed:
    """A repository with commits to push, and the scan of them."""

    def __init__(
        self,
        repo: Repo,
        script: ModuleType,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        self.repo = repo
        self.commit = repo.commit
        self.script = script
        self._monkeypatch = monkeypatch
        self._capsys = capsys

    def scan(self, *arguments: str) -> tuple[int, str]:
        """The exit, and what was printed."""
        status = run(self.script, self._monkeypatch, *arguments)
        return status, self._capsys.readouterr().out

    def found(self, *arguments: str) -> dict[str, str]:
        """The hits, each by its id; the exit says whether there are any."""
        status, printed = self.scan(*arguments)
        found = re.findall(r"^HIT (.+) \[([0-9a-f]{12})\](.*)$", printed, re.MULTILINE)
        assert len(found) == printed.count("HIT ") - printed.count("Each HIT ")
        assert status == (1 if found else 0)
        assert ("nothing found" in printed) == (not found and "ACCEPTED" not in printed)
        return {id: hit + more for hit, id, more in found}

    def hits(self) -> list[str]:
        """The hits without their ids."""
        return list(self.found().values())

    def id_of(self, files: dict[str, str]) -> str:
        """The id of the one hit there is in a commit of these files, made on the
        repository's first."""
        git(self.repo.root, "reset", "--quiet", "--hard", self.repo.first)
        commit = self.commit(files)
        [id] = self.found(f"{commit}~1..{commit}")
        return id


def pushed_to(
    folder: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> Pushed:
    """A checkout of PilotApp under the folder, in an environment that has the test
    account's variables."""
    script = load("scan-credentials", monkeypatch)
    monkeypatch.setenv("PILOT_DEV_TEST_USERNAME", "an-invented-editor")
    monkeypatch.setenv("PILOT_DEV_TEST_PASSWORD", "words of a pass phrase")
    repo = Repo(folder, "PilotApp")
    monkeypatch.chdir(repo.root)
    return Pushed(repo, script, monkeypatch, capsys)


def merge(pushed: Pushed, theirs: str, own: str, mine: str = "Mine\n") -> str:
    """A merge into what is to be pushed of what origin has gained, both of which
    wrote `page.txt`, with a line of its own between the two."""
    root = pushed.repo.root
    pushed.commit({"page.txt": f"{theirs}\n"})
    git(root, "push", "--quiet", "origin", "main")
    git(root, "reset", "--quiet", "--hard", pushed.repo.first)
    pushed.commit({"page.txt": mine})
    git(root, "merge", "--quiet", "--strategy=ours", "--no-commit", "origin/main")
    return pushed.commit({"page.txt": f"Mine\n{own}\n{theirs}\n"})
