"""API blueprints.

The app's API is at two addresses, by who calls a route: another program at
`/api/projects`, and the app's own screen at `/api/projects/ui`. A route that both
call is registered on the blueprints of both. The endpoints of the tests are under
`/api/projects/testing`, refused outside testing mode.
"""

from flask import Blueprint

# The whole API, and what another program calls: the sign-in's gate on it is
# over the screen's, nested in it, as well.
api_bp = Blueprint("api", __name__, url_prefix="/api/projects")

# What the screen calls (under /api/projects/ui)
ui_bp = Blueprint("ui", __name__, url_prefix="/ui")
api_bp.register_blueprint(ui_bp)

# Register the sign-in's gate (before_request)
from app.api.oidc_hooks import register_oidc_hooks  # noqa: E402

register_oidc_hooks(api_bp)

# Register task management sub-blueprint (under /api/projects/ui/tasks)
from app.api.tasks import tasks_bp  # noqa: E402

ui_bp.register_blueprint(tasks_bp)

# Deployment facts for the frontend (under /api/projects/ui/ui-setup)
from app.api.ui_setup import ui_setup_bp  # noqa: E402

ui_bp.register_blueprint(ui_setup_bp)

# The SSE stream: the browser's (under /api/projects/ui/sse), and another
# program's (under /api/projects/sse)
from app.api.sse import external_sse_bp, sse_bp  # noqa: E402

ui_bp.register_blueprint(sse_bp)
api_bp.register_blueprint(external_sse_bp)

# App-specific blueprints are registered in app/startup.py:register_blueprints()
