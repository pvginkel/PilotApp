"""A repository of a test's own, for the scripts that ask git."""

import os
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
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
