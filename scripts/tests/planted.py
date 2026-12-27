"""An invented repository of two apps for the tests on which library an app uses and
on what it may import: a market that depends on a harbour, each with a backend and a
frontend, two libraries that the harbour offers and those of the top-level `libs/`."""

import json
import subprocess
from pathlib import Path

from scripts.tests.support import GIT_ALONE, git

LIST = "apps/dependencies.toml"


def python(
    name: str,
    needs: dict[str, str] | None = None,
    development: dict[str, str] | None = None,
    more: str = "",
) -> str:
    """A `pyproject.toml`. What the project needs is given with the path to it, an
    empty one for what has no source in the file."""
    needs, development = needs or {}, development or {}
    sources = "".join(
        f'{each} = {{ path = "{path}", editable = true }}\n'
        for each, path in (needs | development).items()
        if path
    )
    return (
        f'[project]\nname = "{name}"\nversion = "0.1.0"\n'
        f'requires-python = ">=3.13"\ndependencies = {json.dumps(list(needs))}\n'
        f"[dependency-groups]\ndev = {json.dumps(list(development))}\n"
        '[build-system]\nrequires = ["hatchling"]\n'
        f'build-backend = "hatchling.build"\n[tool.uv.sources]\n{sources}{more}'
    )


def typescript(
    name: str,
    needs: dict[str, str] | None = None,
    development: dict[str, str] | None = None,
    **more: object,
) -> str:
    """A `package.json`."""
    made = {
        "name": name,
        "scripts": {"api": "python3 ../../../scripts/regenerate-openapi.py"},
        "dependencies": {"react": "^19.1.1"} | (needs or {}),
        "devDependencies": {"vite": "^7.1.2"} | (development or {}),
    }
    return json.dumps(made | more, indent=2)


FILES = {
    LIST: 'harbour = []\nmarket = ["harbour"]\n',
    # The harbour, whose libs/ are what it offers the market.
    "apps/harbour/backend/pyproject.toml": python(
        "harbour",
        {"ropes": "../../../libs/python/ropes", "knots": "packages/knots"},
        {"harbour-watch": "../watch"},
    ),
    "apps/harbour/backend/app/__init__.py": "",
    "apps/harbour/backend/app/berths.py": "from ropes import coil\n",
    "apps/harbour/backend/pilots/__init__.py": "",
    "apps/harbour/backend/packages/knots/pyproject.toml": python("knots"),
    "apps/harbour/backend/packages/knots/src/knots/__init__.py": "",
    "apps/harbour/watch/pyproject.toml": python("harbour-watch"),
    "apps/harbour/watch/src/harbour_watch/__init__.py": "",
    "apps/harbour/frontend/package.json": typescript(
        "harbour", {"sails": "file:../../../libs/react/sails"}
    ),
    "apps/harbour/frontend/src/main.ts": "import { hoist } from 'sails'\n",
    "apps/harbour/libs/python/tides/pyproject.toml": python(
        "tides", {"ropes": "../../../../../libs/python/ropes"}
    ),
    "apps/harbour/libs/python/tides/src/tides/__init__.py": "import ropes\n",
    "apps/harbour/libs/react/flags/package.json": typescript(
        "@harbour/flags", {"sails": "file:../../../../../libs/react/sails"}
    ),
    "apps/harbour/libs/react/flags/src/index.ts": "export * from 'sails'\n",
    # The market.
    "apps/market/backend/pyproject.toml": python(
        "market", {"tides": "../../harbour/libs/python/tides"}
    ),
    "apps/market/backend/app/__init__.py": "",
    "apps/market/backend/app/stalls.py": "from tides import high\n",
    "apps/market/backend/scales/__init__.py": "",
    "apps/market/frontend/package.json": typescript(
        "market", {"@harbour/flags": "file:../../harbour/libs/react/flags"}
    ),
    "apps/market/frontend/src/main.ts": "import { raise } from '@harbour/flags'\n",
    # The top-level libraries: threads is used through ropes alone, canvas through
    # sails alone, and lanterns by nobody but the tests of ropes.
    "libs/python/ropes/pyproject.toml": python(
        "ropes", {"threads": "../threads"}, {"lanterns": "../lanterns"}
    ),
    "libs/python/ropes/src/ropes/__init__.py": "import threads\n",
    "libs/python/threads/pyproject.toml": python("threads"),
    "libs/python/threads/src/threads/__init__.py": "",
    "libs/python/lanterns/pyproject.toml": python("lanterns"),
    "libs/python/lanterns/src/lanterns/__init__.py": "",
    "libs/react/sails/package.json": typescript(
        "sails", {"canvas": "file:../canvas"}, {"buoys": "file:../buoys"}
    ),
    "libs/react/sails/src/index.ts": "export { weave } from 'canvas'\n",
    "libs/react/canvas/package.json": typescript("canvas"),
    "libs/react/canvas/src/index.ts": "export const weave = 1\n",
    "libs/react/buoys/package.json": typescript("buoys"),
    "libs/react/buoys/src/index.ts": "export const bell = 1\n",
}


def plant(root: Path, files: dict[str, str] | None = None) -> Path:
    """The repository at `root`, with these files in place of its own or beside
    them. Nothing of it is committed."""
    for path, text in (FILES | (files or {})).items():
        file = root / path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(text)
    git(root, "init", "--quiet")
    return root


def lock(root: Path, project: str) -> None:
    """Gives a Python project the lock file that uv makes of it."""
    subprocess.run(
        ["uv", "lock", "--offline", "--quiet", "--project", str(root / project)],
        check=True,
        env=GIT_ALONE,
        timeout=60,
    )
