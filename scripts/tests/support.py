"""What the tests of `scripts/` share: a repository of a test's own for the
scripts that ask git, a script run as a module, and a command of the test's own in
place of one a script calls."""

import importlib.util
import os
import re
import shlex
import subprocess
import sys
from pathlib import Path
from types import ModuleType

import pytest

ROOT = Path(__file__).resolve().parents[2]
"""The repository's root, which holds `scripts/` and the `Jenkinsfile`."""

GIT_ALONE = os.environ | {
    "GIT_CONFIG_GLOBAL": os.devnull,
    "GIT_CONFIG_SYSTEM": os.devnull,
    "GIT_AUTHOR_NAME": "Ada",
    "GIT_AUTHOR_EMAIL": "ada@example.com",
    "GIT_COMMITTER_NAME": "Ada",
    "GIT_COMMITTER_EMAIL": "ada@example.com",
}
"""The environment of a git that reads no configuration but the repository's."""


def git(tree: Path, *arguments: str) -> str:
    return subprocess.run(
        ["git", "-C", str(tree), *arguments],
        capture_output=True,
        check=True,
        text=True,
        env=GIT_ALONE,
    ).stdout.strip()


class Repo:
    """A checkout of `main` under `folder`, and its origin, which has the first
    commit alone."""

    def __init__(
        self, folder: Path, name: str, files: dict[str, str] | None = None
    ) -> None:
        self.origin = folder / "origin" / f"{name}.git"
        self.origin.mkdir(parents=True)
        git(self.origin, "init", "--quiet", "--bare", "-b", "main")
        self.root = folder / name
        self.root.mkdir()
        git(self.root, "init", "--quiet", "-b", "main")
        git(self.root, "remote", "add", "origin", str(self.origin))
        self.first = self.commit(files or {"README.md": "A page.\n"})
        git(self.root, "push", "--quiet", "origin", "main")

    def commit(
        self, files: dict[str, str] | None = None, message: str = "A change"
    ) -> str:
        """Commits the files as given, beside those there are; the commit."""
        for path, text in (files or {}).items():
            file = self.root / path
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_text(text)
        git(self.root, "add", "--all")
        git(self.root, "commit", "--quiet", "--allow-empty", "-m", message)
        return git(self.root, "rev-parse", "HEAD")

    def on_origin(self) -> str:
        return git(self.origin, "rev-parse", "main")


def load(name: str, monkeypatch: pytest.MonkeyPatch) -> ModuleType:
    """A script of `scripts/` as a module, in an environment with no secret and
    none of the run loop's variables: a gate runs these tests with some set."""
    for variable in list(os.environ):
        if re.search(r"^DEV_|(?:TOKEN|PASSWORD|SECRET)$", variable):
            monkeypatch.delenv(variable)
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", os.devnull)
    monkeypatch.setenv("GIT_CONFIG_SYSTEM", os.devnull)
    # Where a script that is run finds the modules beside it.
    monkeypatch.syspath_prepend(ROOT / "scripts")
    module_name = name.replace("-", "_")
    spec = importlib.util.spec_from_file_location(
        module_name, ROOT / "scripts" / f"{name}.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, module_name, module)
    spec.loader.exec_module(module)
    return module


def run(script: ModuleType, monkeypatch: pytest.MonkeyPatch, *arguments: str) -> int:
    """The script's exit, run with the arguments."""
    monkeypatch.setattr(sys, "argv", [str(script.__file__), *arguments])
    status: int = script.main()
    return status


def ends(name: str, *arguments: str) -> subprocess.CompletedProcess[str]:
    """A script of `scripts/` run as the run loop's driver runs it, a process of
    its own to its exit, in the environment the test has set (`load`)."""
    return subprocess.run(
        [str(ROOT / "scripts" / f"{name}.py"), *arguments],
        capture_output=True,
        check=False,
        text=True,
        timeout=60,
    )


def says(text: str, end: int = 0) -> str:
    """An answer of a `Command`: what it prints, and its exit."""
    return f"printf %s {shlex.quote(text)}; exit {end}"


_COMMAND = """\
#!/bin/sh
echo "$*" >> '{home}/calls'
for of in '{home}'/*/; do
    case " $* " in *" $(cat "$of/asked") "*) ;; *) continue ;; esac
    n=1
    while [ ! -e "$of/$n" ]; do n=$((n + 1)); done
    answer=$(cat "$of/$n")
    if [ -e "$of/$((n + 1))" ]; then mv "$of/$n" "$of/given"; fi
    eval "$answer"
done
echo "no answer to $*" >&2
exit 97
"""


class Command:
    """A command that a script finds under its name in place of the real one."""

    def __init__(
        self, folder: Path, name: str, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        self.home = folder / f"{name}.answers"
        self.home.mkdir()
        (self.home / "calls").touch()
        found = folder / "bin"
        found.mkdir(exist_ok=True)
        (found / name).write_text(_COMMAND.format(home=self.home))
        (found / name).chmod(0o755)
        monkeypatch.setenv("PATH", f"{found}:{os.environ['PATH']}")

    def answers(self, asked: str, *scripts: str) -> None:
        """Has a call with `asked` among its arguments run the scripts, each one
        time and the last ever after, in place of those it ran before."""
        of = self.home / re.sub(r"[^\w.-]+", "_", asked)
        of.mkdir(exist_ok=True)
        for before in of.iterdir():
            before.unlink()
        (of / "asked").write_text(asked)
        for number, script in enumerate(scripts, 1):
            (of / str(number)).write_text(script)

    def calls(self, asked: str = "") -> list[str]:
        """The arguments of each call so far that had `asked` among them."""
        called = (self.home / "calls").read_text().splitlines()
        return [call for call in called if asked in call]
