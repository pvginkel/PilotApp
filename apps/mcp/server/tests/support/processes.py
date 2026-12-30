"""The processes of other apps that the suite runs, each in its app's own environment.
Nothing of them is imported."""

import os
import signal
import socket
import subprocess
import tempfile
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager, suppress
from pathlib import Path
from typing import NamedTuple

import pytest

_APPS = Path(__file__).resolve().parents[4]
CORE = _APPS / "core" / "backend"
PROJECTS = _APPS / "projects" / "backend"

# Generous: a busy host starts them slowly.
_START_SECONDS = 120.0

# How often a process is started on another port than one that was taken meanwhile.
_PORTS = 5

_TAKEN = ("is in use by another program", "address already in use")
"""What Werkzeug says of a port that somebody else has, and what uvicorn does."""

# Runs its arguments until its input ends, which it does when the process that started
# it is gone, however that ended.
_WHILE_WE_LIVE = """
exec 3<&0
"$@" &
process=$!
{ cat <&3; kill "$process"; } &
wait "$process"
"""


def _component(app: Path) -> str:
    return f"{app.parent.name}:{app.name}"


def need_the_environments() -> None:
    """Ends the run where the environment of an app isn't made."""
    for app in (CORE, PROJECTS):
        if not (app / ".venv").is_dir():
            pytest.exit(
                f"The suite runs {_component(app)}, whose environment isn't there. Make"
                f" it with `kc project setup --project {_component(app)}`, from the"
                " repository's root.",
                returncode=1,
            )


def _environment(settings: dict[str, str]) -> dict[str, str]:
    """These settings, and none of the suite's own but uv's. Those have not the folder
    of an environment, since each app has its own."""
    ours = {
        name: value
        for name, value in os.environ.items()
        if name in ("PATH", "HOME", "LANG")
        or (name.startswith("UV_") and name != "UV_PROJECT_ENVIRONMENT")
    }
    return ours | settings


def run(app: Path, *command: str, **settings: str) -> None:
    """Runs a command in an app's environment to its end."""
    done = subprocess.run(
        ["uv", "run", *command],
        cwd=app,
        env=_environment(settings),
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        timeout=_START_SECONDS,
    )
    assert done.returncode == 0, f"{command} failed in {app}:\n{done.stdout}"


@contextmanager
def a_port_where_nobody_answers() -> Iterator[int]:
    """A free port, which nobody else gets for the block: whoever calls it is refused."""
    with socket.socket() as held:
        # Bound and not listening.
        held.bind(("127.0.0.1", 0))
        yield held.getsockname()[1]


class _PortTakenError(Exception):
    """Somebody else has the port that a process was to answer at."""


class Server(NamedTuple):
    """How a server is started that is to answer at a port."""

    command: list[str]
    settings: dict[str, str]


@contextmanager
def running(app: Path, server: Callable[[int], Server], *, says: str) -> Iterator[str]:
    """Runs a server in an app's environment for the block, and gives its address once it
    has it, by which time it has logged `says` with the address behind it."""
    with tempfile.TemporaryDirectory(prefix="pilot-tools-test-") as folder:
        log = Path(folder) / "log"
        for _ in range(_PORTS):
            with a_port_where_nobody_answers() as port:
                pass
            url = f"http://127.0.0.1:{port}"
            command, settings = server(port)
            with log.open("w") as output:
                process = subprocess.Popen(
                    ["sh", "-c", _WHILE_WE_LIVE, "server", *command],
                    cwd=app,
                    env=_environment(settings),
                    stdin=subprocess.PIPE,
                    stdout=output,
                    stderr=subprocess.STDOUT,
                    start_new_session=True,
                )
            try:
                _wait_until_it_answers(app, process, log, f"{says}{url}")
                yield url
                return
            except _PortTakenError:
                continue
            finally:
                # Nothing that they have outlives the run, so they have nothing to end.
                with suppress(ProcessLookupError):
                    os.killpg(process.pid, signal.SIGKILL)
                process.communicate()
        raise RuntimeError(f"Each of {_PORTS} free ports was taken before {app} had it")


def _wait_until_it_answers(
    app: Path, process: subprocess.Popen[bytes], log: Path, says: str
) -> None:
    deadline = time.monotonic() + _START_SECONDS
    said = ""
    while process.poll() is None and time.monotonic() < deadline:
        said = log.read_text(errors="replace")
        # What answers at a port that it hasn't may be another run's.
        if says in said:
            return
        time.sleep(0.05)
    said = log.read_text(errors="replace")
    if any(taken in said for taken in _TAKEN):
        raise _PortTakenError
    raise RuntimeError(
        f"{_component(app)} does not come up. `kc project setup --project"
        f" {_component(app)}` makes its environment anew. The end of its log:\n"
        f"{said[-4000:]}"
    )
