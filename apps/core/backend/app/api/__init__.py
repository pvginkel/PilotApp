"""API blueprints.

An app's API is at three addresses, by who calls a route: another service at
`/api/core`, the app's own screen at `/api/core/ui`, and anyone, with no
credential, at `/api/core/public`. The endpoints of the tests are under
`/api/core/testing`, refused outside testing mode, but for the two that make
people, which have a rule of their own (`app/api/testing_people.py`). The address
also says how a route's caller is checked (`app/api/oidc_hooks.py`), and which of
the app's two descriptions it is in (`app/utils/spectree_config.py`).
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

# The suites' endpoints (under /api/core/testing)
from app.api.testing_auth import testing_auth_bp  # noqa: E402
from app.api.testing_guard import reject_if_not_testing  # noqa: E402
from app.api.testing_keycloak import testing_keycloak_bp  # noqa: E402
from app.api.testing_sse import testing_sse_bp  # noqa: E402

testing_bp = Blueprint("testing", __name__, url_prefix="/testing")
testing_bp.before_request(reject_if_not_testing)
testing_bp.register_blueprint(testing_auth_bp)
testing_bp.register_blueprint(testing_keycloak_bp)
testing_bp.register_blueprint(testing_sse_bp)
api_bp.register_blueprint(testing_bp)

# Who may call a route
from app.api.oidc_hooks import register_oidc_hooks  # noqa: E402

register_oidc_hooks(api_bp, ui_bp, public_bp, testing_bp)

# The sign-in: the screen's part (under /api/core/ui/auth), Keycloak's way back (under
# /api/core/public/auth) and what another app checks one with (/api/core/public/sign-in)
from app.api.auth import auth_bp, public_auth_bp, sign_in_bp  # noqa: E402

ui_bp.register_blueprint(auth_bp)
public_bp.register_blueprint(public_auth_bp)
public_bp.register_blueprint(sign_in_bp)

# How an app signs in as itself (under /api/core/token)
from app.api.app_token import app_token_bp  # noqa: E402

api_bp.register_blueprint(app_token_bp)

# Register task management sub-blueprint (under /api/core/ui/tasks)
from app.api.tasks import tasks_bp  # noqa: E402

ui_bp.register_blueprint(tasks_bp)

# Deployment facts for the frontend (under /api/core/ui/ui-setup)
from app.api.ui_setup import ui_setup_bp  # noqa: E402

ui_bp.register_blueprint(ui_setup_bp)

# App-specific blueprints are registered in app/startup.py:register_blueprints()
