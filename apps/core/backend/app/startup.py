"""Core's startup hooks: what this app adds to the start that the template gives it.

Hook points called by create_app():
  - configure_engine()
  - create_container()
  - register_blueprints()
  - register_error_handlers()
  - register_root_blueprints()

Hook points called by CLI command handlers:
  - register_cli_commands()
  - post_migration_hook()
  - load_test_data_hook()
"""

from __future__ import annotations

import click
from flask import Blueprint, Flask
from sqlalchemy import Engine

from app.services.container import ServiceContainer


def configure_engine(engine: Engine) -> None:
    """Add listeners to the app's engine, before anything opens a connection
    on it."""
    pass


def create_container() -> ServiceContainer:
    """Create and configure the application's service container."""
    return ServiceContainer()


def register_blueprints(api_bp: Blueprint, app: Flask) -> None:
    """Register all app-specific blueprints on the API (`app/api/__init__.py`),
    by who calls them: another service's on api_bp (under /api/core), the
    screen's on ui_bp and what asks for no credential on public_bp, both nested
    in it (under /api/core/ui and /api/core/public)."""
    pass


def register_error_handlers(app: Flask) -> None:
    """Register app-specific error handlers."""
    pass


def register_root_blueprints(app: Flask) -> None:
    """Register app-specific blueprints directly on the app (not under /api prefix).

    Use this for internal endpoints, WebSocket handlers, or other routes
    that should not be nested under the /api URL prefix.
    """
    pass


def register_cli_commands(cli: click.Group) -> None:
    """Register app-specific CLI commands."""
    pass


def post_migration_hook(app: Flask) -> None:
    """Run after database migrations (e.g., sync master data)."""
    pass


def load_test_data_hook(app: Flask) -> None:
    """Load test fixtures after database recreation."""
    pass
