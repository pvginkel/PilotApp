"""Core with the apps of another list than its own, as `python -m tests.support.listed_core
<list>`, for the browser suite, whose shell has that list too. The clients that they sign in
with are by the environment, as on a stage."""

import sys
from pathlib import Path

import run
from app.app_config import AppSettings, apps_with_a_backend

if __name__ == "__main__":
    run.main(AppSettings.load(apps=apps_with_a_backend(Path(sys.argv[1]))))
