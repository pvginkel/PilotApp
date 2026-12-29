"""Core, for the tests that need somebody signed in: the real one, in its test mode, in
which the Keycloak that it signs people in by is a fake that it serves itself
(apps/core/backend/app/services/fake_keycloak.py). It is a process in an environment of
its own, and nothing of it is imported. Its tokens are real ones, which Pilot checks as
it does on a stage."""

import base64
import os
import signal
import socket
import subprocess
import tempfile
import time
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import httpx
from pilot_core_client.core import Core

from app.app_config import AppEnvironment
from app.config import Environment

CORE_BACKEND = Path(__file__).resolve().parents[4] / "core" / "backend"

# Invented: Core and the Keycloak that it serves both take them from here.
CLIENT_ID = "pilot-app"
CLIENT_SECRET = "the-secret-of-the-suites-sign-in"
SERVICES_SECRET = "the-secret-of-every-service"

# Generous: the processes of a run start theirs side by side.
_START_SECONDS = 120.0
_STOP_SECONDS = 10.0

# How often a Core is started on another port than one that was taken meanwhile.
_PORTS = 5

# Runs its arguments until its input ends, which it does when the process that started
# it is gone, however that ended.
_WHILE_WE_LIVE = """
exec 3<&0
"$@" &
server=$!
{ cat <&3; kill "$server"; } &
wait "$server"
"""


def keycloak_of(core_url: str) -> str:
    """Where a Core in test mode serves its Keycloak."""
    return f"{core_url}/api/core/testing/keycloak"


def migrate_core(database_url: str) -> None:
    """Has Core make its tables in an empty database, as a deploy does."""
    done = subprocess.run(
        ["uv", "run", "cli", "upgrade-db"],
        cwd=CORE_BACKEND,
        env={**_environment(), "DATABASE_URL": database_url},
        capture_output=True,
        text=True,
        timeout=_START_SECONDS,
    )
    assert done.returncode == 0, f"Core made no tables:\n{done.stdout}{done.stderr}"


@contextmanager
def a_port_where_nobody_answers() -> Iterator[int]:
    """A free port, which nobody else gets for the block: whoever calls it is refused."""
    with socket.socket() as held:
        # Bound and not listening.
        held.bind(("127.0.0.1", 0))
        yield held.getsockname()[1]


class PortTakenError(Exception):
    """Somebody else has the port that a Core was to answer at."""


def start_core(database_url: str, folder: Path) -> "RunningCore":
    """A Core on a free port."""
    for _ in range(_PORTS):
        with a_port_where_nobody_answers() as port:
            pass
        try:
            return RunningCore(database_url, folder, port)
        except PortTakenError:
            continue
    raise RuntimeError(f"Each of {_PORTS} free ports was taken before Core had it")


class RunningCore:
    """A Core that answers at `url`, from its construction to `stop`, with sign-in on."""

    def __init__(self, database_url: str, folder: Path, port: int) -> None:
        """Its log is in `folder`."""
        self.url = f"http://127.0.0.1:{port}"
        self._http = httpx.Client(base_url=self.url, timeout=_START_SECONDS)
        output, log = tempfile.mkstemp(".log", "core-", folder)
        self._log = Path(log)
        self._process = subprocess.Popen(
            [
                *("sh", "-c", _WHILE_WE_LIVE, "core", "scripts/testing-server.sh"),
                *("--host", "127.0.0.1", "--port", str(port)),
                *("--database-url", database_url),
            ],
            cwd=CORE_BACKEND,
            env={
                **_environment(),
                "OIDC_ENABLED": "true",
                "OIDC_ISSUER_URL": keycloak_of(self.url),
                "OIDC_CLIENT_ID": CLIENT_ID,
                "OIDC_CLIENT_SECRET": CLIENT_SECRET,
            },
            stdin=subprocess.PIPE,
            stdout=output,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )
        os.close(output)
        try:
            self._wait_until_it_signs_in(port)
        except BaseException:
            self.stop()
            raise

    def sign_in(
        self,
        subject: str = "subject-ada",
        roles: Sequence[str] = ("editor",),
        name: str | None = None,
        email: str | None = None,
        expires_in: int = 300,
    ) -> dict[str, str]:
        """The `access_token` and the `refresh_token` of somebody who signed in, the
        first with `expires_in` seconds to live, below zero for one that has run out."""
        return self._post(
            "/api/core/testing/auth/session",
            {
                "subject": subject,
                "name": name,
                "email": email,
                "roles": list(roles),
                "expires_in": expires_in,
            },
        ).json()

    def token(self, *args: Any, **person: Any) -> str:
        """The access token alone, of whoever `sign_in` is given."""
        return self.sign_in(*args, **person)["access_token"]

    def service_token(self, subject: str, roles: Sequence[str] = ("editor",)) -> str:
        """The token of a service that signs in as itself: it has no name and no email,
        and its subject is the service's name, as this Keycloak has it."""
        self.add_service(subject, roles)
        return Core(self.url).app_token(subject, SERVICES_SECRET).access_token

    def add_service(self, subject: str, roles: Sequence[str] = ("editor",)) -> None:
        """Gives Keycloak a service that signs in as itself with `SERVICES_SECRET`."""
        self._post(
            "/api/core/testing/keycloak/services",
            {
                "client_id": subject,
                "client_secret": SERVICES_SECRET,
                "roles": list(roles),
            },
        )

    def change_key(self) -> None:
        """Has Keycloak sign with a new key from here on."""
        self._post("/api/core/testing/keycloak/key")

    @contextmanager
    def without_keycloak(self) -> Iterator[None]:
        """Keycloak answers every call with an error for the block."""
        self._post("/api/core/testing/keycloak/outage", {})
        try:
            yield
        finally:
            self._http.delete("/api/core/testing/keycloak/outage").raise_for_status()

    def stop(self) -> None:
        """Nothing answers at `url` from here on."""
        assert self._process.stdin is not None
        self._process.stdin.close()
        try:
            self._process.wait(_STOP_SECONDS)
        except subprocess.TimeoutExpired:
            os.killpg(self._process.pid, signal.SIGKILL)
            self._process.wait()

    def _post(self, path: str, body: Any = None) -> httpx.Response:
        # No cookie is kept: each person signs in at a browser of their own.
        self._http.cookies.clear()
        return self._http.post(path, json=body).raise_for_status()

    def _wait_until_it_signs_in(self, port: int) -> None:
        """It says what a sign-in is checked with once it has read its Keycloak's keys,
        for which it first has to be up itself."""
        deadline = time.perf_counter() + _START_SECONDS
        said = ""
        while self._process.poll() is None and time.perf_counter() < deadline:
            # Werkzeug's words. Another Core may be what answers at a port it has not.
            said = self._log.read_text(errors="replace")
            if f"Port {port} is in use by another program" in said:
                raise PortTakenError
            if f" * Running on {self.url}" in said:
                if self._http.get("/api/core/public/sign-in").is_success:
                    return
            time.sleep(0.05)
        raise RuntimeError(
            f"Core does not sign anyone in at {self.url}. Its environment is made by"
            " `kc project setup --project core:backend`. The end of its log:\n"
            f"{said[-4000:]}"
        )


def tampered(token: str) -> str:
    """The token with another signature than its own."""
    head, said, signature = token.split(".")
    raw = bytearray(base64.urlsafe_b64decode(signature + "=="))
    raw[0] ^= 1
    return f"{head}.{said}.{base64.urlsafe_b64encode(raw).decode().rstrip('=')}"


def _environment() -> dict[str, str]:
    """This process's, without Pilot's own settings: Core has some by the same names,
    and conftest_infrastructure.py puts what `.env` says among them, which may still
    have the sign-in's."""
    ours = {*Environment.model_fields, *AppEnvironment.model_fields, "VIRTUAL_ENV"}
    return {
        name: value
        for name, value in os.environ.items()
        if name not in ours and not name.startswith("OIDC_")
    }
