"""What the line guard finds, taken under /api/projects/testing/line-guard, as each
Playwright spec's teardown takes its backend's, and one made there for a spec of the
guard."""

from collections.abc import Generator

import pytest
from dependency_injector import providers
from flask import Flask

from app.app_config import AppSettings
from app.config import Settings, Stage
from app.utils.line_guard import LineGuard
from tests.conftest_infrastructure import _create_test_app, _dispose_app

PREFIX = "/api/projects/testing/line-guard"


def _backends_guard(app: Flask) -> Generator[LineGuard]:
    guard = LineGuard(watched=None)
    app.container.line_guard.override(providers.Object(guard))
    guard.install()
    try:
        yield guard
    finally:
        guard.uninstall()


@pytest.fixture
def guard(app: Flask) -> Generator[LineGuard]:
    """A backend's guard, installed, the one the endpoint takes from."""
    yield from _backends_guard(app)


class TestTestingLineGuardApi:
    def test_it_hands_each_crossing_over_once_with_its_statements(
        self, committed_app: Flask, line_guard: LineGuard
    ) -> None:
        client = committed_app.test_client()
        for _ in _backends_guard(committed_app):
            crossed = client.post(f"{PREFIX}/cross")
            taken = client.post(f"{PREFIX}/take")
            again = client.post(f"{PREFIX}/take")

        assert crossed.status_code == 204
        assert taken.status_code == 200
        [crossing] = taken.get_json()["crossings"]
        assert crossing.startswith("One transaction has touched tables of both sides")
        assert "in app/api/testing_line_guard.py:cross_the_line" in crossing
        assert "FROM agents.app_events" in crossing
        assert again.get_json() == {"crossings": []}
        # The app's, to the suite's guard as well.
        assert len(line_guard.drain()) == 1

    def test_a_backend_without_the_guard_installed_refuses_the_take(
        self, app: Flask
    ) -> None:
        response = app.test_client().post(f"{PREFIX}/take")

        assert response.status_code == 409
        assert response.get_json()["code"] == "INVALID_OPERATION"

    @pytest.mark.parametrize("route", ["take", "cross"])
    @pytest.mark.parametrize(
        "update",
        [{"flask_env": "development"}, {"stage": Stage("prd")}],
        ids=["outside-testing-mode", "testing-on-prd"],
    )
    def test_it_is_refused_outside_testing_mode(
        self,
        app: Flask,
        guard: LineGuard,
        test_settings: Settings,
        update: dict[str, object],
        route: str,
    ) -> None:
        app.container.config.override(test_settings.model_copy(update=update))

        response = app.test_client().post(f"{PREFIX}/{route}")

        assert response.status_code == 400
        assert response.get_json()["code"] == "ROUTE_NOT_AVAILABLE"
        assert guard.drain() == []

    def test_a_production_app_refuses_it(self, test_settings: Settings) -> None:
        production = _create_test_app(
            test_settings.model_copy(
                update={"flask_env": "production", "stage": Stage("prd")}
            ),
            AppSettings(),
        )
        try:
            response = production.test_client().post(f"{PREFIX}/take")
        finally:
            _dispose_app(production)

        assert response.status_code == 400
