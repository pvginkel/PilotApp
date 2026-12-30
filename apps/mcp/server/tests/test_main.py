"""The server as a process, `python -m pilot_tools`, as its image runs it."""

import os
import re
import signal
import subprocess
import sys

from tests.support.agent import Agent
from tests.support.pair import SECRET, SERVICE, Pair


def _started(**settings: str) -> subprocess.Popen[str]:
    """The process under these settings, and no other of the server's."""
    ours = {
        name: value
        for name, value in os.environ.items()
        if not name.startswith("PILOT_TOOLS_")
    }
    return subprocess.Popen(
        [sys.executable, "-m", "pilot_tools"],
        env=ours | settings,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )


def test_it_serves_its_tools_until_it_is_told_to_stop(pair: Pair) -> None:
    process = _started(
        PILOT_TOOLS_TOKEN=Agent.token,
        PILOT_TOOLS_CORE_URL=pair.core.url,
        PILOT_TOOLS_PROJECTS_URL=pair.projects.url,
        PILOT_TOOLS_CLIENT_ID=SERVICE,
        PILOT_TOOLS_CLIENT_SECRET=SECRET,
        PILOT_TOOLS_HOST="127.0.0.1",
        # One that is free, which it says.
        PILOT_TOOLS_PORT="0",
    )
    assert process.stdout is not None
    log = ""
    try:
        while (up := re.search(r"Uvicorn running on (\S+)", log)) is None:
            line = process.stdout.readline()
            assert line, f"it ended before it was up:\n{log}"
            log += line
        answer = Agent(up[1]).answer("list_projects")
    finally:
        process.send_signal(signal.SIGTERM)
        process.wait(timeout=30)
        log += process.stdout.read()

    assert "projects" in answer
    assert "Application shutdown complete." in log
    # uvicorn ends, and then by the signal that it was sent.
    assert process.returncode == -signal.SIGTERM
    assert Agent.token not in log
    assert SECRET not in log


def test_it_does_not_start_without_a_setting_and_names_it() -> None:
    process = _started(
        PILOT_TOOLS_TOKEN=Agent.token,
        PILOT_TOOLS_CORE_URL="http://core.example",
        PILOT_TOOLS_PROJECTS_URL="http://projects.example",
        PILOT_TOOLS_CLIENT_SECRET=SECRET,
    )
    log, _ = process.communicate(timeout=30)

    assert process.returncode == 1
    assert "PILOT_TOOLS_CLIENT_ID\n  Field required" in log
    assert Agent.token not in log
    assert SECRET not in log
