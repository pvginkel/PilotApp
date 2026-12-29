"""The app factory (app/__init__.py) and the hooks of app/startup.py."""

from unittest.mock import Mock

import pytest
from flask import Flask
from sqlalchemy import Engine

from app import create_app
from app.app_config import AppSettings
from app.config import Settings
from app.exceptions import ConfigurationError
from app.extensions import db
from tests.conftest_infrastructure import _clear_prometheus_registry, _dispose_app


class TestConfigureEngine:
    def test_it_gets_the_apps_engine_before_a_connection_is_open(
        self,
        app: Flask,
        test_settings: Settings,
        test_app_settings: AppSettings,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        opened: list[int] = []
        hook = Mock(side_effect=lambda engine: opened.append(engine.pool.checkedin()))
        monkeypatch.setattr("app.startup.configure_engine", hook)
        _clear_prometheus_registry()

        second = create_app(
            test_settings.model_copy(
                update={"database_url": app.config["SQLALCHEMY_DATABASE_URI"]}
            ),
            app_settings=test_app_settings,
            skip_background_services=True,
        )

        try:
            with second.app_context():
                hook.assert_called_once_with(db.engine)
                assert isinstance(db.engine, Engine)
            assert opened == [0]
        finally:
            _dispose_app(second)


class TestWithoutASignInInProduction:
    @pytest.fixture
    def settings(self, app: Flask, test_settings: Settings) -> Settings:
        return test_settings.model_copy(
            update={
                "database_url": app.config["SQLALCHEMY_DATABASE_URI"],
                "flask_env": "production",
            }
        )

    def test_no_app_that_serves_is_made(
        self, settings: Settings, test_app_settings: AppSettings
    ) -> None:
        with pytest.raises(ConfigurationError, match="OIDC_ENABLED must be true"):
            create_app(settings, app_settings=test_app_settings)

    def test_a_command_has_its_app(
        self, settings: Settings, test_app_settings: AppSettings
    ) -> None:
        _clear_prometheus_registry()
        made = create_app(
            settings, app_settings=test_app_settings, skip_background_services=True
        )

        _dispose_app(made)
