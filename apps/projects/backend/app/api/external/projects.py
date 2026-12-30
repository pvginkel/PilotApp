"""The projects, for a service: the list of them, one by itself, and the start of
one."""

from typing import Any

from dependency_injector.wiring import Provide, inject
from flask import Blueprint, request
from pilot_projects_client.projects import (
    ListedProjectSchema,
    PlanSchema,
    ProjectQuerySchema,
    ProjectSchema,
    ProjectsQuerySchema,
    ProjectsSchema,
    StartedProjectSchema,
    StartProjectSchema,
)
from spectree import Response as SpectreeResponse

from app.api.caller import caller
from app.api.external.work_items import work_schema
from app.engine.paths import folder
from app.schemas.common import ApiErrorResponseSchema
from app.services.caller_environment_service import CALLER_ENVIRONMENT_HEADER
from app.services.container import ServiceContainer
from app.services.people_service import PeopleService
from app.services.project_call_service import ProjectCallService
from app.services.project_read_service import ProjectReadService
from app.services.project_service import ListedProject, ProjectService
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
            _listed_schema(listed) for listed in project_service.listed(query.archived)
        ]
    )


def _listed_schema(listed: ListedProject) -> ListedProjectSchema:
    project = listed.project
    return ListedProjectSchema(
        id=project.id,
        link=listed.url,
        folder=folder(project),
        name=project.name,
        state=project.state_code,
        status=listed.status,
    )


@projects_bp.route("/project", methods=["GET"])
@external_api.validate(
    resp=SpectreeResponse(
        HTTP_200=ProjectSchema,
        HTTP_400=ApiErrorResponseSchema,
        HTTP_401=ApiErrorResponseSchema,
        HTTP_403=ApiErrorResponseSchema,
        HTTP_404=ApiErrorResponseSchema,
        HTTP_503=ApiErrorResponseSchema,
    )
)
@inject
def get_project(
    query: ProjectQuerySchema,
    project_read_service: ProjectReadService = Provide[
        ServiceContainer.project_read_service
    ],
) -> Any:
    """Read one project as it stands now: its state and its status, its switches, its
    members, how far its plan is, and every open work item of it, one that was stopped,
    failed or was cut off by a usage limit too.

    It is read from the record at each call, and the same for every caller.
    """
    read = project_read_service.at(query.project)
    one = read.one
    return ProjectSchema(
        **dict(_listed_schema(one)),
        archived=one.project.archived,
        autopilot=one.autopilot,
        unattended=one.unattended,
        members=[member.handle for member in one.members],
        plan=PlanSchema.model_validate(one.progress, from_attributes=True),
        work=[work_schema(now) for now in read.work],
        open_items=one.open_items,
    )


@projects_bp.route("/start", methods=["POST"])
@external_api.validate(
    resp=SpectreeResponse(
        HTTP_201=StartedProjectSchema,
        HTTP_400=ApiErrorResponseSchema,
        HTTP_401=ApiErrorResponseSchema,
        HTTP_403=ApiErrorResponseSchema,
        HTTP_404=ApiErrorResponseSchema,
        HTTP_409=ApiErrorResponseSchema,
        HTTP_503=ApiErrorResponseSchema,
    )
)
@inject
def start_project(
    json: StartProjectSchema,
    people_service: PeopleService = Provide[ServiceContainer.people_service],
    project_call_service: ProjectCallService = Provide[
        ServiceContainer.project_call_service
    ],
    project_service: ProjectService = Provide[ServiceContainer.project_service],
) -> Any:
    """Start a project with its first message to Pilot, who drafts it with whoever is a
    member: the person it is for, and everybody who joins the projects that a service
    starts.

    The record names the service that calls as who started it, and as no member. It says
    too which environment the call came from, by the `X-Pilot-Environment` header, where
    the call has it. Each call starts a project, one with the same words as the last too.
    """
    service_user = people_service.require_calling_service(caller(), "start a project")
    project = project_call_service.start(
        service_user,
        json.brief,
        environment_id=request.headers.get(CALLER_ENVIRONMENT_HEADER),
        title=json.title,
        for_handle=json.person,
        autopilot=json.autopilot,
        unattended=json.unattended,
    )
    return (
        StartedProjectSchema(
            id=project.id, link=project_service.link(project), folder=folder(project)
        ),
        201,
    )
