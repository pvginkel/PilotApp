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
from typing import TYPE_CHECKING, Any

import httpx
from pilot_core_client.apps import AppToldSchema
from pilot_core_client.core import Core
from pilot_core_client.people import UserSchema

from app.app_config import AppEnvironment
from app.config import Environment

if TYPE_CHECKING:
    from tests.conftest_infrastructure import RunDatabases

CORE_BACKEND = Path(__file__).resolve().parents[4] / "core" / "backend"

# Invented: Core and the Keycloak that it serves both take them from here.
CLIENT_ID = "pilot-app"
CLIENT_SECRET = "the-secret-of-the-suites-sign-in"
SERVICES_SECRET = "the-secret-of-every-service"
APPS_CLIENT_ID = "pilot-app-projects"
"""The name that this app signs in with, as itself. Every Core here knows it."""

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


def as_the_app_of(core_url: str) -> dict[str, str]:
    """The settings of an app that stands on the Core at an address, which may not be
    there: it signs people in by it, and calls it as itself."""
    return {
        "core_url": core_url,
        "core_client_id": APPS_CLIENT_ID,
        "core_client_secret": SERVICES_SECRET,
    }


def migrate_core(database_url: str) -> None:
    """Has Core make its tables in an empty database, as a deploy does."""
    _run_cores_command(database_url, "upgrade-db")


def seed_core(database_url: str) -> None:
    """Has Core make a database anew, with the people of its dev seed in it."""
    _run_cores_command(database_url, "load-test-data", "--yes-i-am-sure")


def _run_cores_command(database_url: str, *command: str) -> None:
    done = subprocess.run(
        ["uv", "run", "cli", *command],
        cwd=CORE_BACKEND,
        env={**_environment(), "DATABASE_URL": database_url},
        capture_output=True,
        text=True,
        timeout=_START_SECONDS,
    )
    assert done.returncode == 0, f"{command} failed:\n{done.stdout}{done.stderr}"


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
    """A Core that answers at `url`, from its construction to `stop`."""

    def __init__(
        self, database_url: str, folder: Path, port: int, signs_in: bool = True
    ) -> None:
        """Its log is in `folder`. With `signs_in` off everybody is its local admin, as
        in the dev stack."""
        self.url = f"http://127.0.0.1:{port}"
        self._signs_in = signs_in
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
                "OIDC_ENABLED": "true" if signs_in else "false",
                "OIDC_ISSUER_URL": keycloak_of(self.url),
                "OIDC_CLIENT_ID": CLIENT_ID,
                "OIDC_CLIENT_SECRET": CLIENT_SECRET,
                "PROJECTS_CLIENT_ID": APPS_CLIENT_ID,
            },
            stdin=subprocess.PIPE,
            stdout=output,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )
        os.close(output)
        try:
            self._wait_until_it_answers(port)
            if signs_in:
                # Its Keycloak begins with a new key, and what this app got of a Core that
                # was here before is no good. So its tokens are too short to be kept.
                self.add_service(APPS_CLIENT_ID, expires_in=20)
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

    def add_service(
        self, subject: str, roles: Sequence[str] = ("editor",), expires_in: int = 300
    ) -> None:
        """Gives Keycloak a service that signs in as itself with `SERVICES_SECRET`, for
        tokens with `expires_in` seconds to live."""
        self._post(
            "/api/core/testing/keycloak/services",
            {
                "client_id": subject,
                "client_secret": SERVICES_SECRET,
                "roles": list(roles),
                "expires_in": expires_in,
            },
        )

    def users(self) -> list[UserSchema]:
        """Every User of its own, as the apps get them."""
        return Core(self.url).users(self._apps_token()).users

    def told(self) -> AppToldSchema | None:
        """What this app last told Core of itself, as the apps get it."""
        apps = Core(self.url).apps(self._apps_token())
        return {app.name: app.told for app in apps}["projects"]

    def _apps_token(self) -> str | None:
        if not self._signs_in:
            return None
        return Core(self.url).app_token(APPS_CLIENT_ID, SERVICES_SECRET).access_token

    def choose_handle(self, handle: str, **person: Any) -> None:
        """Somebody who signs in, by what `sign_in` is given, chooses their handle on
        their page."""
        self._from_the_page("POST", "/handle", {"handle": handle}, person)

    def open_the_page(self, **person: Any) -> None:
        """Their page reads who they are, by which Core takes their name and email from
        the sign-in."""
        self._from_the_page("GET", "", None, person)

    def switch_alarms(self, on: bool, **person: Any) -> None:
        self._from_the_page("PUT", "/alarms", {"alarms": on}, person)

    def make_service_user(self, handle: str, name: str, subject: str) -> None:
        self._as_a_person(
            "POST",
            "/api/core/testing/service-users",
            {"handle": handle, "name": name, "subject": subject},
            {},
        )

    def _from_the_page(
        self, method: str, path: str, body: Any, person: dict[str, Any]
    ) -> None:
        self._as_a_person(method, f"/api/core/ui/people/self{path}", body, person)

    def _as_a_person(
        self, method: str, address: str, body: Any, person: dict[str, Any]
    ) -> None:
        headers = {}
        if self._signs_in:
            headers["Cookie"] = f"access_token={self.token(**person)}"
        self._http.cookies.clear()
        self._http.request(
            method, address, json=body, headers=headers
        ).raise_for_status()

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

    def _wait_until_it_answers(self, port: int) -> None:
        """It says what a sign-in is checked with once it has read its Keycloak's keys,
        for which it first has to be up itself. One that signs nobody in never says it."""
        asked = "/api/core/public/sign-in" if self._signs_in else "/health/healthz"
        deadline = time.perf_counter() + _START_SECONDS
        said = ""
        while self._process.poll() is None and time.perf_counter() < deadline:
            # Werkzeug's words. Another Core may be what answers at a port it has not.
            said = self._log.read_text(errors="replace")
            if f"Port {port} is in use by another program" in said:
                raise PortTakenError
            if f" * Running on {self.url}" in said:
                if self._http.get(asked).is_success:
                    return
            time.sleep(0.05)
        raise RuntimeError(
            f"Core does not come up at {self.url}. Its environment is made by"
            " `kc project setup --project core:backend`. The end of its log:\n"
            f"{said[-4000:]}"
        )


class OwnCore:
    """Core as one test has it for itself: at one address, where it can stop and come
    back, on databases of the test's own. It doesn't run before the test starts it."""

    def __init__(self, run_databases: "RunDatabases", new: str, folder: Path) -> None:
        """`new` is a database of Core's as it is when it is new."""
        self._run_databases = run_databases
        self._new = new
        self._folder = folder
        self._running: RunningCore | None = None
        self._held = socket.socket()
        self._hold(0)
        self._port: int = self._held.getsockname()[1]
        self.url = f"http://127.0.0.1:{self._port}"

    @property
    def running(self) -> RunningCore:
        assert self._running is not None, "the test's Core doesn't run"
        return self._running

    def database(self, copy_of: str | None = None) -> str:
        """A database for it, a new one or the copy of one that it doesn't run on."""
        return self._run_databases.copy(copy_of or self._new)

    def start(self, database: str, signs_in: bool = True) -> RunningCore:
        self._held.close()
        self._running = RunningCore(database, self._folder, self._port, signs_in)
        return self._running

    def stop(self) -> None:
        """Whoever calls it is refused from here on."""
        self.running.stop()
        self._running = None
        self._held = socket.socket()
        self._hold(self._port)

    def end(self) -> None:
        if self._running is not None:
            self._running.stop()
        self._held.close()

    def _hold(self, port: int) -> None:
        """Keeps the port from everybody else while no Core has it."""
        # Its last connections may still be closing.
        self._held.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self._held.bind(("127.0.0.1", port))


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
