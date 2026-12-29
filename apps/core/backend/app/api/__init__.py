"""API blueprints.

An app's API is at three addresses, by who calls a route: another service at
`/api/core`, the app's own screen at `/api/core/ui`, and anyone, with no
credential, at `/api/core/public`. The endpoints of the tests are under
`/api/core/testing`, refused outside testing mode. The address also says which
of the app's two descriptions a route is in (`app/utils/spectree_config.py`).
"""

from flask import Blueprint

# The whole API, and what another service calls: the two nested in it are
# behind its hooks as well.
api_bp = Blueprint("api", __name__, url_prefix="/api/core")

# What the screen calls (under /api/core/ui)
ui_bp = Blueprint("ui", __name__, url_prefix="/ui")
api_bp.register_blueprint(ui_bp)

# What asks for no credential (under /api/core/public)
public_bp = Blueprint("public", __name__, url_prefix="/public")
api_bp.register_blueprint(public_bp)

# Register task management sub-blueprint (under /api/core/ui/tasks)
from app.api.tasks import tasks_bp  # noqa: E402

ui_bp.register_blueprint(tasks_bp)

# Deployment facts for the frontend (under /api/core/ui/ui-setup)
from app.api.ui_setup import ui_setup_bp  # noqa: E402

ui_bp.register_blueprint(ui_setup_bp)

# App-specific blueprints are registered in app/startup.py:register_blueprints()
