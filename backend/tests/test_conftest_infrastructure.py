"""The suite's infrastructure, conftest_infrastructure.py: app.api is wired once
in the process, whichever app it serves.

Template-owned. What one test leaves to the next is shown by two tests of a
pytester run inside this one, which runs them on this run's app.
"""

from collections.abc import Callable, Generator
from types import ModuleType
from unittest.mock import Mock

import pytest
from dependency_injector import containers
from flask import Flask

from app import create_app
from app.app_config import AppSettings
from app.config import Settings
from app.services.container import ServiceContainer
from app.services.health_service import CheckResult, CheckStatus
from tests.conftest_infrastructure import (
    _clear_prometheus_registry,
    _dispose_app,
)

pytest_plugins = ["pytester"]

_CONFTEST = """
from tests.conftest_infrastructure import (  # noqa: F401
    session_app_isolation,
)
from tests.test_conftest_infrastructure import second_app  # noqa: F401
"""

_APPS = """
from tests.test_conftest_infrastructure import checks


def test_a_builds_an_app_of_its_own(app, second_app) -> None:
    # app.api serves every app of the process from one container.
    assert "second" in checks(app)


def test_b_finds_the_session_app(app) -> None:
    served_by = checks(app)

    assert "database" in served_by
    assert "second" not in served_by
"""


def checks(app: Flask) -> set[str]:
    """The readiness checks an app's request reports: those registered in the
    container that serves it."""
    return set(app.test_client().get("/health/readyz").get_json()["checks"])


@pytest.fixture
def second_app(
    app: Flask, test_settings: Settings, test_app_settings: AppSettings
) -> Generator[Flask]:
    """An app a test builds itself, whose container has a check of its own."""
    _clear_prometheus_registry()
    application = create_app(
        test_settings.model_copy(
            update={"database_url": app.config["SQLALCHEMY_DATABASE_URI"]}
        ),
        app_settings=test_app_settings,
        skip_background_services=True,
    )
    application.container.health_service().register_check(
        "second", lambda: CheckResult(CheckStatus.OK), critical=False
    )
    try:
        yield application
    finally:
        _dispose_app(application)


@pytest.fixture
def run_two(
    app: Flask,
    test_settings: Settings,
    test_app_settings: AppSettings,
    pytester: pytest.Pytester,
) -> Callable[[str], None]:
    """Runs a module's two tests, one after the other, with this run's session
    fixtures for theirs; both pass."""
    outer_run = ModuleType("outer_run")
    for name, value in {
        "app": app,
        "test_settings": test_settings,
        "test_app_settings": test_app_settings,
    }.items():
        fixture = pytest.fixture(scope="session", name=name)
        setattr(outer_run, name, fixture(lambda value=value: value))
    pytester.makeconftest(_CONFTEST)

    def run(tests: str) -> None:
        pytester.makepyfile(test_two=tests)
        result = pytester.inline_run("-p", "no:cacheprovider", plugins=[outer_run])
        result.assertoutcome(passed=2)

    return run


class TestApiWiring:
    def test_a_second_app_costs_no_second_wiring(
        self, monkeypatch: pytest.MonkeyPatch, request: pytest.FixtureRequest
    ) -> None:
        wire = Mock(wraps=containers.wire)
        monkeypatch.setattr(containers, "wire", wire)

        second = request.getfixturevalue("second_app")

        wire.assert_not_called()
        assert "second" in checks(second)
        # A wiring is seen here: of a module with nothing to wire.
        ServiceContainer().wire(modules=["app.extensions"])
        wire.assert_called_once()

    def test_the_next_test_has_the_session_app_again(
        self, run_two: Callable[[str], None]
    ) -> None:
        run_two(_APPS)
