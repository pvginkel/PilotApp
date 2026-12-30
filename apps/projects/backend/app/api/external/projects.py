"""The projects, for a service."""

from typing import Any

from dependency_injector.wiring import Provide, inject
from flask import Blueprint
from pilot_projects_client.projects import (
    ListedProjectSchema,
    ProjectsQuerySchema,
    ProjectsSchema,
)
from spectree import Response as SpectreeResponse

from app.engine.paths import folder
from app.schemas.common import ApiErrorResponseSchema
from app.services.container import ServiceContainer
from app.services.project_service import ProjectService
from app.utils.spectree_config import external_api

projects_bp = Blueprint("projects", __name__)


@projects_bp.route("/list", methods=["GET"])
@external_api.validate(
    resp=SpectreeResponse(
        HTTP_200=ProjectsSchema,
        HTTP_400=ApiErrorResponseSchema,
        HTTP_401=ApiErrorResponseSchema,
        HTTP_403=ApiErrorResponseSchema,
        HTTP_503=ApiErrorResponseSchema,
    )
)
@inject
def list_projects(
    query: ProjectsQuerySchema,
    project_service: ProjectService = Provide[ServiceContainer.project_service],
) -> Any:
    """List the projects that Pilot manages: every one but the archived, or those alone.

    The list is whole, and the same for every caller.
    """
    return ProjectsSchema(
        projects=[
            ListedProjectSchema(
                id=listed.project.id,
                link=listed.url,
                folder=folder(listed.project),
                name=listed.project.name,
                state=listed.project.state_code,
                status=listed.status,
            )
            for listed in project_service.listed(query.archived)
        ]
    )
