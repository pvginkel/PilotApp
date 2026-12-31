"""App-specific startup hooks.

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
from sqlalchemy import Connection, Engine, event

from app.app import App
from app.database import scoped_session
from app.exceptions import SignInUnavailableException
from app.services.container import ServiceContainer
from app.services.price_service import read_price_file
from app.utils.flask_error_handlers import build_error_response

logger = logging.getLogger(__name__)


def configure_engine(engine: Engine) -> None:
    """Configure the app's engine, before anything opens a connection on it:
    PostgreSQL's JIT off in every transaction.

    No read of the app gains from JIT, and once a plan passes
    `jit_above_cost` its compile alone takes seconds where the query runs in
    milliseconds. It is set per transaction, as the transaction's first
    statement: the stages reach PostgreSQL through a pooler in transaction
    mode, which drops a connection's startup `options` and hands each
    transaction whichever server connection is free, so a setting made once
    per connection holds nothing there."""
    event.listen(engine, "begin", _jit_off)


def _jit_off(connection: Connection) -> None:
    connection.exec_driver_sql("SET LOCAL jit = off")


def create_container() -> ServiceContainer:
    """Create and configure the application's service container."""
    return ServiceContainer()


def register_blueprints(api_bp: Blueprint, app: Flask) -> None:
    """Register all app-specific blueprints on the API (`app/api/__init__.py`),
    by who calls them: another program's on api_bp (under /api/projects), the
    screen's on ui_bp, which is nested in it (under /api/projects/ui)."""
    # api_bp is the process's one; a second app (the tests build several)
    # finds it registered already, with these on it.
    if not api_bp._got_registered_once:
        from app.api import ui_bp
        from app.api.app_pages import app_pages_bp
        from app.api.attachments import attachments_bp
        from app.api.chats import chats_bp
        from app.api.conditions import conditions_bp
        from app.api.conversations import conversations_bp
        from app.api.dashboard import dashboard_bp
        from app.api.dashboard_charts import dashboard_charts_bp
        from app.api.dashboard_data import dashboard_data_bp
        from app.api.dashboard_items import dashboard_items_bp
        from app.api.dashboard_store import (
            dashboard_store_bp,
            external_dashboard_store_bp,
        )
        from app.api.environments import environments_bp
        from app.api.items import items_bp
        from app.api.links import links_bp
        from app.api.people import people_bp
        from app.api.permalinks import permalinks_bp
        from app.api.project_conversations import project_conversations_bp
        from app.api.projects import external_projects_bp, projects_bp
        from app.api.quota_overrules import quota_overrules_bp
        from app.api.repositories import repositories_bp
        from app.api.sessions import sessions_bp
        from app.api.standalone_chats import standalone_chats_bp
        from app.api.testing_record import testing_record_bp
        from app.api.testing_record_pilot import testing_record_pilot_bp
        from app.api.tree import tree_bp
        from app.api.usage import usage_bp
        from app.api.web_push import web_push_bp

        ui_bp.register_blueprint(app_pages_bp)
        ui_bp.register_blueprint(attachments_bp)
        ui_bp.register_blueprint(chats_bp)
        ui_bp.register_blueprint(conditions_bp)
        ui_bp.register_blueprint(dashboard_bp)
        ui_bp.register_blueprint(dashboard_charts_bp)
        ui_bp.register_blueprint(dashboard_items_bp)
        ui_bp.register_blueprint(dashboard_store_bp)
        ui_bp.register_blueprint(environments_bp)
        ui_bp.register_blueprint(items_bp)
        ui_bp.register_blueprint(links_bp)
        ui_bp.register_blueprint(people_bp)
        ui_bp.register_blueprint(permalinks_bp)
        ui_bp.register_blueprint(project_conversations_bp)
        ui_bp.register_blueprint(projects_bp)
        ui_bp.register_blueprint(quota_overrules_bp)
        ui_bp.register_blueprint(sessions_bp)
        ui_bp.register_blueprint(standalone_chats_bp)
        ui_bp.register_blueprint(usage_bp)
        ui_bp.register_blueprint(web_push_bp)

        api_bp.register_blueprint(conversations_bp)
        api_bp.register_blueprint(dashboard_data_bp)
        api_bp.register_blueprint(external_dashboard_store_bp)
        api_bp.register_blueprint(external_projects_bp)
        api_bp.register_blueprint(repositories_bp)
        api_bp.register_blueprint(tree_bp)

        testing_record_bp.register_blueprint(testing_record_pilot_bp)
        api_bp.register_blueprint(testing_record_bp)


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
            {"message": "The sign-in cannot be checked at this moment"},
            code=error.error_code,
            status_code=503,
        )


def register_root_blueprints(app: Flask) -> None:
    """Register app-specific blueprints directly on the app, outside api_bp's
    OIDC gate: the external API, under a service's own token, with a gate of
    its own; the store sidecar's sync routes, under the store's bearer; the
    collector's routes, under the collector's bearer; the tracker-events
    endpoint, under the tracker's token; the tool routes of the
    worker's and the brain's sessions, under each session's bearer, outside
    `/api/`; and the testing endpoints refused outside testing mode, the pool
    guard's nestings, the statement cap's statements and what the line guard
    finds among them."""
    from app.api.collector import collector_bp
    from app.api.external import external_bp
    from app.api.pilot_store import pilot_store_bp
    from app.api.pilot_work import pilot_work_bp
    from app.api.sync import sync_bp
    from app.api.testing_collector import testing_collector_bp
    from app.api.testing_controller import testing_controller_bp
    from app.api.testing_dashboard_bounds import testing_dashboard_bounds_bp
    from app.api.testing_halt_settings import testing_halt_settings_bp
    from app.api.testing_line_guard import testing_line_guard_bp
    from app.api.testing_links import testing_links_bp
    from app.api.testing_permalink_reads import testing_permalink_reads_bp
    from app.api.testing_pool_guard import testing_pool_guard_bp
    from app.api.testing_push_service import testing_push_service_bp
    from app.api.testing_statement_cap import testing_statement_cap_bp
    from app.api.testing_sync import testing_sync_bp
    from app.api.tracker_events import tracker_events_bp

    app.register_blueprint(external_bp)
    app.register_blueprint(sync_bp)
    app.register_blueprint(collector_bp)
    app.register_blueprint(tracker_events_bp)
    app.register_blueprint(pilot_work_bp)
    app.register_blueprint(pilot_store_bp)
    app.register_blueprint(testing_sync_bp)
    app.register_blueprint(testing_links_bp)
    app.register_blueprint(testing_halt_settings_bp)
    app.register_blueprint(testing_dashboard_bounds_bp)
    app.register_blueprint(testing_controller_bp)
    app.register_blueprint(testing_collector_bp)
    app.register_blueprint(testing_push_service_bp)
    app.register_blueprint(testing_pool_guard_bp)
    app.register_blueprint(testing_statement_cap_bp)
    app.register_blueprint(testing_line_guard_bp)
    app.register_blueprint(testing_permalink_reads_bp)


def register_cli_commands(cli: click.Group) -> None:
    """Register app-specific CLI commands: `update-store`, the operator's
    update of the store while Pilot runs (F144.1)."""
    from app.store_update_cli import update_store

    cli.add_command(update_store)


def post_migration_hook(app: App) -> None:
    """Load the price file after the database's revisions, at every deploy:
    the Prices it gained, and the cost of each Call they change
    (`PriceService.load`); give each stored Call with none its other caches
    (`CallCacheService.derive`); and make Pilot's own system views what this
    release holds (`DashboardStoreService.ship`)."""
    with scoped_session(app.container):
        _load_prices(app)
        derived = app.container.call_cache_service().derive()
        print(
            f"Call caches derived: {derived.calls} calls of {derived.transcripts}"
            " transcripts"
        )
        _ship_views(app)


def _ship_views(app: App) -> None:
    shipped = app.container.dashboard_store_service().ship()
    print(
        f"Pilot's system views: {shipped.added} added, {shipped.changed} changed,"
        f" {shipped.removed} removed"
    )


def _load_prices(app: App) -> None:
    loaded = app.container.price_service().load(read_price_file())
    print(
        f"Prices loaded: {loaded.prices} added, {loaded.models} models priced as"
        f" another or no longer, {loaded.calls} calls priced"
    )


def load_test_data_hook(app: App) -> None:
    """Load the price file, Pilot's own system views, the invented record and
    its history (`TestDataService`) after database recreation."""
    print("Loading the invented record...")
    with scoped_session(app.container):
        _load_prices(app)
        _ship_views(app)
    with scoped_session(app.container):
        counts = app.container.test_data_service().load_all()
        calls = app.container.test_data_service().load_history()
    print("Test data loaded:")
    for entity, count in counts.items():
        print(f"   - {count} {entity}")
    print(f"   - {calls} calls of the history")
