"""The two apps that the tools call, each the real one: Core and Projects, once for the
whole run. Both are in their test mode, in which they serve what is outside Pilot as a fake
of their own: Core the Keycloak that it signs in by, and Projects its KubeCoder and its
collector. Nothing here answers in the place of either app."""

import time
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path
from typing import NamedTuple

import httpx

from tests.support import processes
from tests.support.processes import CORE, PROJECTS, Server

SERVICE = "the-fleets-tools"
"""The name that the server under test signs in to Core with."""

SECRET = "the-secret-of-every-service"
"""What each service signs in with."""

CONTROLLER_TOKEN = "the-suites-controller"
"""What the KubeCoder that Projects serves itself is called with."""

PEOPLE = ("ada", "ben")
"""The people by their handles, who are those of the invented fleet."""

_PROJECTS_OWN = "projects-itself"
"""The name that Projects signs in to Core with."""

_KEYCLOAK = "/api/core/testing/keycloak"

_A_DAY = 86_400
"""How many seconds a person stays signed in here, which is longer than any run."""

# Generous: a busy host is slow.
_SECONDS = 60.0


class RunningCore(NamedTuple):
    url: str

    def add_service(self, name: str, *roles: str) -> None:
        """Has Keycloak know a service of this name, which signs in with `SECRET`."""
        with self._client() as core:
            core.post(
                f"{_KEYCLOAK}/services",
                json={"client_id": name, "client_secret": SECRET, "roles": list(roles)},
            ).raise_for_status()

    def token_of(self, service: str) -> str:
        """The token that a service gets for its name and its secret."""
        with self._client() as core:
            answer = core.post(
                "/api/core/token",
                data={
                    "grant_type": "client_credentials",
                    "client_id": service,
                    "client_secret": SECRET,
                },
            ).raise_for_status()
        token: str = answer.json()["access_token"]
        return token

    def signed_in(self, handle: str) -> str:
        """The token of a person who signs in."""
        with self._client() as core:
            answer = core.post(
                "/api/core/testing/auth/session",
                json={
                    "subject": f"subject-{handle}",
                    "name": f"{handle.capitalize()} Example",
                    "roles": ["editor"],
                    "expires_in": _A_DAY,
                },
            ).raise_for_status()
        token: str = answer.json()["access_token"]
        return token

    def make_users(self) -> None:
        """Has the people choose their handles, and makes the User that stands for the
        server under test, which a service has to have where it writes."""
        for handle in PEOPLE:
            with self._client(self.signed_in(handle)) as core:
                core.post(
                    "/api/core/ui/people/self/handle", json={"handle": handle}
                ).raise_for_status()
        with self._client(self.signed_in(PEOPLE[0])) as core:
            core.post(
                "/api/core/testing/service-users",
                json={"handle": "fleet", "name": "The fleet", "subject": SERVICE},
            ).raise_for_status()

    def _client(self, token: str | None = None) -> httpx.Client:
        return _client(self.url, token)


class RunningProjects(NamedTuple):
    url: str
    core: RunningCore

    def as_person(self, handle: str) -> httpx.Client:
        """It, as a person calls it from their browser."""
        return _client(self.url, self.core.signed_in(handle))


class Pair(NamedTuple):
    core: RunningCore
    projects: RunningProjects


@contextmanager
def a_pair(make_database: Callable[[str], str]) -> Iterator[Pair]:
    """Both apps on new databases, with the people and with the User for the server under
    test, and with no project."""
    apps = (CORE, PROJECTS)
    databases = [make_database(app.parent.name) for app in apps]
    with ThreadPoolExecutor() as at_once:
        list(at_once.map(_make_tables, apps, databases))
    with _a_core(databases[0]) as core, _a_projects(databases[1], core) as projects:
        yield Pair(core, projects)


def _make_tables(app: Path, database: str) -> None:
    processes.run(app, "cli", "upgrade-db", DATABASE_URL=database)


@contextmanager
def _a_core(database: str) -> Iterator[RunningCore]:
    def server(port: int) -> Server:
        return _testing_server(
            port,
            database,
            OIDC_ENABLED="true",
            OIDC_ISSUER_URL=f"http://127.0.0.1:{port}{_KEYCLOAK}",
            # Invented: Core and the Keycloak that it serves both take them from here.
            OIDC_CLIENT_ID="pilot-app",
            OIDC_CLIENT_SECRET="the-secret-of-the-suites-sign-in",
            PROJECTS_CLIENT_ID=_PROJECTS_OWN,
        )

    with processes.running(CORE, server, says=" * Running on ") as url:
        with _client(url) as asked:
            # It answers this once it has read the keys of its Keycloak, for which it
            # first has to be up itself.
            _wait_until(
                lambda: asked.get("/api/core/public/sign-in").is_success,
                "Core signs people in",
            )
        core = RunningCore(url)
        for service in (_PROJECTS_OWN, SERVICE):
            core.add_service(service, "editor")
        core.make_users()
        yield core


@contextmanager
def _a_projects(database: str, core: RunningCore) -> Iterator[RunningProjects]:
    def server(port: int) -> Server:
        fakes = f"http://127.0.0.1:{port}/api/projects/testing"
        return _testing_server(
            port,
            database,
            BASEURL="https://pilot.example.com",
            STAGE="local-tst",
            CORE_URL=core.url,
            CORE_CLIENT_ID=_PROJECTS_OWN,
            CORE_CLIENT_SECRET=SECRET,
            # Invented: Projects and the fakes that it serves both take them from here.
            CONTROLLER_URL=f"{fakes}/controller",
            CONTROLLER_TOKEN=CONTROLLER_TOKEN,
            COLLECTOR_URL=f"{fakes}/collector",
            COLLECTOR_TOKEN="the-suites-collector",
            # The tests share it and leave work running, each in projects of its own.
            WORK_PARALLELISM_MAX="10000",
            PROJECT_PARALLELISM_MAX="3",
        )

    with processes.running(PROJECTS, server, says=" * Running on ") as url:
        projects = RunningProjects(url, core)
        with projects.as_person(PEOPLE[0]) as asked:

            def it_has_the_users() -> bool:
                answer = asked.get("/api/projects/testing/people")
                return answer.is_success and {*PEOPLE, "fleet"} <= {
                    *answer.json()["handles"]
                }

            # Its health is good a moment before it lets anybody in.
            _wait_until(it_has_the_users, "Projects has Core's Users")
        yield projects


def _testing_server(port: int, database: str, **settings: str) -> Server:
    command = ["scripts/testing-server.sh", "--host", "127.0.0.1", "--port", str(port)]
    return Server([*command, "--database-url", database], settings)


def _client(url: str, token: str | None = None) -> httpx.Client:
    cookies = {} if token is None else {"access_token": token}
    return httpx.Client(base_url=url, cookies=cookies, timeout=_SECONDS)


def _wait_until(holds: Callable[[], bool], what: str) -> None:
    deadline = time.monotonic() + _SECONDS
    while not holds():
        assert time.monotonic() < deadline, f"not within {_SECONDS:.0f} s: {what}"
        time.sleep(0.05)
