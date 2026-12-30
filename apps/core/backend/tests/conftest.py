"""Pytest configuration and fixtures.

Infrastructure fixtures (app, client, session, OIDC, SSE) are defined in
conftest_infrastructure.py. This file re-exports them and adds app-specific
domain fixtures.

A fixture defined here after the import replaces the template's fixture of
the same name. To change the settings the test apps are built from, replace
``test_settings`` or ``test_app_settings``. With a database they are
session-scoped, because the app is, and a replacement keeps that scope.

A process the suite starts builds its app from the environment and ``.env``
alone, not from these fixtures (``tests/test_openapi_cache.py`` builds one
for the OpenAPI document). A setting the app cannot start without, which
only a fixture here gives, gets a default for those processes at the top of
this file, after the imports: ``os.environ.setdefault("MY_SETTING", "value")``.
Without one the suite passes where ``.env`` sets it, and fails in CI.
"""

from collections.abc import Callable, Iterator
from typing import Any

import pytest
from flask import Flask

from app.app_config import AppEnvironment, AppSettings
from app.config import Settings

# Import all infrastructure fixtures
from tests.conftest_infrastructure import *  # noqa: F403
from tests.conftest_infrastructure import _app_on, _create_test_app, _dispose_app
from tests.support.channels import Site
from tests.support.servers import on_flasks_own_server, on_the_stages_server
from tests.support.signing_core import PROJECTS, SigningCore
from tests.support.tiny_app import ItsCore, TinyApp


@pytest.fixture(scope="session")
def test_app_settings() -> AppSettings:
    """The settings of a stage that knows each app's client."""
    return AppSettings.load(AppEnvironment(PROJECTS_CLIENT_ID=PROJECTS))


@pytest.fixture
def make_signing_core(
    app: Flask, test_settings: Settings, test_app_settings: AppSettings
) -> Iterator[Callable[..., SigningCore]]:
    """Makes a Core with sign-in on, by settings of the test's own where it gives any.
    It has read nothing of its Keycloak yet. The last one made is the one that answers:
    a process has one app's routes at a time (`_ApiWiring`)."""
    made: list[SigningCore] = []

    def make(apps: AppSettings = test_app_settings, **other: Any) -> SigningCore:
        def build(update: dict[str, Any]) -> Flask:
            # The session app's database, on which the sign-in keeps nothing.
            database = {"database_url": app.config["SQLALCHEMY_DATABASE_URI"]}
            settings = test_settings.model_copy(update={**database, **update})
            return _create_test_app(settings, apps)

        core = SigningCore(build, **other)
        made.append(core)
        return core

    yield make
    for core in made:
        core.keycloak.end_outage()
        core.stop()
        _dispose_app(core.app)


@pytest.fixture
def signing_core(make_signing_core: Callable[..., SigningCore]) -> SigningCore:
    """A Core with sign-in on, which knows its Keycloak."""
    core = make_signing_core()
    core.container.auth_service().read_at_first()
    return core


@pytest.fixture
def signed_site(signing_core: SigningCore) -> Site:
    """`signing_core` for an app on its web socket and pages on their streams."""
    return Site(signing_core.url, signing_core.app, signing_core)


@pytest.fixture(params=["signed in", "signed in, on the stage's server", "sign-in off"])
def every_site(request: pytest.FixtureRequest) -> Iterator[Site]:
    """`signed_site`, the same on the server that a stage runs, and one whose sign-in is
    off, as in the dev stack."""
    if request.param == "signed in":
        yield request.getfixturevalue("signed_site")
    elif request.param == "sign-in off":
        app = request.getfixturevalue("unsigned_app")
        with on_flasks_own_server(app) as url:
            yield Site(url, app)
    else:
        core = request.getfixturevalue("signing_core")
        with on_the_stages_server(core.app) as url:
            yield Site(url, core.app, core)


@pytest.fixture
def unsigned_app(
    app: Flask, test_settings: Settings, test_app_settings: AppSettings
) -> Iterator[Flask]:
    """An app of the test's own whose sign-in is off, on the session app's database."""
    database_url = app.config["SQLALCHEMY_DATABASE_URI"]
    with _app_on(database_url, test_settings, test_app_settings) as own_app:
        yield own_app


@pytest.fixture
def committed_core(
    committed_app: Flask, make_signing_core: Callable[..., SigningCore]
) -> SigningCore:
    """`signing_core` on the database of `committed_app`, which is the test's own: what
    one request commits, a stream that is open sees."""
    core = make_signing_core(
        database_url=committed_app.config["SQLALCHEMY_DATABASE_URI"]
    )
    core.container.auth_service().read_at_first()
    return core


@pytest.fixture
def committed_site(committed_core: SigningCore) -> Site:
    """`signed_site` on `committed_core`, where a test can save something."""
    return Site(committed_core.url, committed_core.app, committed_core)


@pytest.fixture
def its_core(
    committed_app: Flask, make_signing_core: Callable[..., SigningCore]
) -> ItsCore:
    """The tiny app's Core, on a database that is the test's own."""
    database_url: str = committed_app.config["SQLALCHEMY_DATABASE_URI"]
    return ItsCore(make_signing_core, database_url)


@pytest.fixture
def make_tiny_app(its_core: ItsCore) -> Iterator[Callable[..., TinyApp]]:
    """Makes a backend of the tiny app's for the test to start, at `its_core` or at the
    address that it gives. The test's end stops it."""
    made: list[TinyApp] = []

    def make(url: str | None = None, **other: Any) -> TinyApp:
        tiny = TinyApp(url or its_core.core.url, **other)
        made.append(tiny)
        return tiny

    yield make
    for tiny in made:
        tiny.stop()
