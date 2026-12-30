"""A stage as far as a move is concerned: today's app's database and Core's, made by each
app's own migrations, and the Job, run as `job.yaml` has it."""

import os
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any, NamedTuple

import yaml

from tests.databases import Database, host

MOVES = Path(__file__).resolve().parents[1]
_APPS = MOVES.parent / "apps"
CORE = _APPS / "core" / "backend"
PROJECTS = _APPS / "projects" / "backend"

JOB: dict[str, Any] = yaml.safe_load((MOVES / "job.yaml").read_text())
_POD = JOB["spec"]["template"]["spec"]
TABLES: dict[str, Any] = _POD["initContainers"][0]
MOVE: dict[str, Any] = _POD["containers"][0]
"""The Job's two containers, in the order in which they run."""

_FOLDER = "/move"
"""Where the Job has the files of its ConfigMap."""

_LONGEST = 120
"""How many seconds a command has."""


class Ended(NamedTuple):
    exit: int
    said: str


def _run(app: Path, *command: str, **settings: str) -> Ended:
    """A command in an app's own environment, with these settings and none of the
    suite's but uv's. Quiet, so that what it says is the command's alone: uv first
    brings the environment up to date where its project has changed, and would tell
    of that in the same output."""
    ours = {
        name: value
        for name, value in os.environ.items()
        if name in ("PATH", "HOME", "LANG") or name.startswith("UV_")
    }
    ended = subprocess.run(
        ["uv", "run", "--quiet", *command],
        cwd=app,
        env=ours | settings,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        timeout=_LONGEST,
    )
    return Ended(ended.returncode, ended.stdout)


def migrate_projects(database: Database, revision: str) -> None:
    """Has today's app's migrations bring its database to a revision."""
    login = f"{database.role}:{database.role}@{host()}/{database.name}"
    ended = _run(
        PROJECTS,
        *("python", "-m", "alembic", "upgrade", revision),
        DATABASE_URL=f"postgresql+psycopg://{login}",
    )
    assert ended.exit == 0, ended.said


class Stage(NamedTuple):
    projects: Database
    core: Database

    def _settings(self, container: dict[str, Any]) -> dict[str, str]:
        """What the Job sets for a container, with this stage's Secrets."""
        secrets = {"pilot-db": self.projects.secret, "pilot-core-db": self.core.secret}
        settings: dict[str, str] = {}
        for each in container["env"]:
            if "valueFrom" in each:
                named = each["valueFrom"]["secretKeyRef"]
                value = secrets[named["name"]][named["key"]]
            elif each["name"] == "DB_HOST":
                value = host()
            else:
                value = re.sub(
                    r"\$\((\w+)\)", lambda name: settings[name[1]], each["value"]
                )
            settings[each["name"]] = value
        return settings

    def make_cores_tables(self) -> Ended:
        """What the Job does first, in production mode, as Core's image has it."""
        settings = self._settings(TABLES)
        return _run(CORE, *TABLES["args"], FLASK_ENV="production", **settings)

    def move(self, script: Path, into: Path) -> Ended:
        """What the Job does then, on Core's environment, as it has Core's image. The
        files of its ConfigMap are put into the folder."""
        for file in (MOVES / "move.py", *script.iterdir()):
            shutil.copy(file, into)
        command = [
            re.sub(rf"^{_FOLDER}(?=/|$)", str(into), each) for each in MOVE["args"]
        ]
        return _run(CORE, *command, **self._settings(MOVE))
