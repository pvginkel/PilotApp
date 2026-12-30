"""Projects' API for Pilot's other apps and for the tools: what a service calls, at an
address of its own directly under `/api/projects`, which it keeps for good. The gate over
all of it (`app/api/external/gate.py`) lets a service's token in and nothing else, and its
OpenAPI description is its own, by `external_api` (`app/utils/spectree_config.py`). The
shapes of what is asked and answered are the client package's, `pilot-projects-client`.

It is registered on the app and not on `api_bp`, whose gate lets a person in too. What
other programs call there is the API's old form.
"""

from flask import Blueprint

from app.api.external.conversations import conversations_bp
from app.api.external.files import files_bp
from app.api.external.gate import admit_a_service
from app.api.external.items import items_bp
from app.api.external.projects import projects_bp
from app.api.external.work_items import work_items_bp

external_bp = Blueprint("external", __name__, url_prefix="/api/projects")
external_bp.before_request(admit_a_service)
external_bp.register_blueprint(projects_bp)
external_bp.register_blueprint(items_bp)
external_bp.register_blueprint(work_items_bp)
external_bp.register_blueprint(files_bp)
external_bp.register_blueprint(conversations_bp)
