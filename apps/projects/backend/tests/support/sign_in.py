"""Somebody signed in at one of the suite's apps, by the real Core of the test process.

Most of its apps have sign-in off, so that a call is the local admin's. `sign_in()` turns
it on at the app of the client that it is given, for the rest of the test: whoever calls
that app without a token is a 401 from then on."""

from collections.abc import Callable, Sequence
from dataclasses import dataclass

from dependency_injector import providers
from flask.testing import FlaskClient

from app.database import scoped_session
from app.services.auth_service import AuthService
from tests.support.core import RunningCore


@dataclass(frozen=True)
class Gate:
    """A Core, and the check of a sign-in by what it gives."""

    core: RunningCore
    check: AuthService


class _TheTests:
    """The gate of the test that runs, had once it signs somebody in
    (conftest_infrastructure.py)."""

    gate: Callable[[], Gate]


the_tests = _TheTests()


def sign_in(
    client: FlaskClient,
    subject: str = "subject-ada",
    roles: Sequence[str] = ("editor",),
    name: str | None = None,
    email: str | None = None,
) -> None:
    """Has the client be somebody's browser, with the access cookie of their sign-in, in
    place of whoever's it was. What the test made so far is committed, so that the
    rollback of a call that is refused keeps it."""
    gate = the_tests.gate()
    container = client.application.container
    with scoped_session(container):
        pass
    auth_service = container.auth_service
    if not auth_service().enabled:
        auth_service.override(providers.Object(gate.check))
    client.set_cookie(
        "access_token", gate.core.token(subject, roles, name, email), path="/"
    )
