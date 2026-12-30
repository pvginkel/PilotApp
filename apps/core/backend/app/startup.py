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

import logging

import click
from flask import Blueprint, Flask, g
from flask.wrappers import Response
from sqlalchemy import Engine

from app.app import App
from app.database import scoped_session
from app.exceptions import SignInUnavailableException, TokenRefusedException
from app.services.container import ServiceContainer
from app.utils.flask_error_handlers import build_error_response

logger = logging.getLogger(__name__)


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
    # api_bp is the process's one; a second app (the tests build several)
    # finds it registered already, with these on it.
    if not api_bp._got_registered_once:
        from app.api import ui_bp
        from app.api.apps import apps_bp
        from app.api.badges import badges_bp, ui_badges_bp
        from app.api.channels import channels_bp
        from app.api.conditions import conditions_bp, ui_conditions_bp
        from app.api.events import events_bp
        from app.api.people import people_bp
        from app.api.people_self import people_self_bp
        from app.api.sse import sse_bp
        from app.api.testing_people import testing_people_bp

        ui_bp.register_blueprint(ui_badges_bp)
        ui_bp.register_blueprint(ui_conditions_bp)
        ui_bp.register_blueprint(people_self_bp)
        ui_bp.register_blueprint(sse_bp)

        api_bp.register_blueprint(apps_bp)
        api_bp.register_blueprint(badges_bp)
        api_bp.register_blueprint(channels_bp)
        api_bp.register_blueprint(conditions_bp)
        api_bp.register_blueprint(events_bp)
        api_bp.register_blueprint(people_bp)

        # Under /api/core/testing, with a rule of its own on who may call it
        api_bp.register_blueprint(testing_people_bp)


def register_error_handlers(app: Flask) -> None:
    """Register app-specific error handlers."""

    @app.errorhandler(SignInUnavailableException)
    def handle_sign_in_unavailable(
        error: SignInUnavailableException,
    ) -> tuple[Response, int]:
        # A request that is refused writes nothing (close_session, app/__init__.py).
        g.needs_rollback = True
        logger.warning("Sign-in unavailable: %s", error.message)
        return build_error_response(
            error.message,
            {"message": "The sign-in cannot be used at this moment"},
            code=error.error_code,
            status_code=503,
        )

    @app.errorhandler(TokenRefusedException)
    def handle_token_refused(
        error: TokenRefusedException,
    ) -> tuple[dict[str, str], int]:
        g.needs_rollback = True
        logger.warning("Token refused: %s", error.message)
        return error.refusal.model_dump(), error.status_code


def register_root_blueprints(app: Flask) -> None:
    """Register app-specific blueprints directly on the app (not under /api prefix).

    Use this for internal endpoints, WebSocket handlers, or other routes
    that should not be nested under the /api URL prefix.
    """
    pass


def register_cli_commands(cli: click.Group) -> None:
    """Register app-specific CLI commands: `create-service-user`."""
    from app.service_user_cli import create_service_user

    cli.add_command(create_service_user)


def post_migration_hook(app: Flask) -> None:
    """Run after database migrations (e.g., sync master data)."""
    pass


def load_test_data_hook(app: App) -> None:
    """Load the seed's people after database recreation."""
    with scoped_session(app.container):
        people = app.container.test_data_service().load_all()
    print(f"Test data loaded: {people} people")
