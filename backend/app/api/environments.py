"""The fleet's environments, which the environment picker and the
Environments popup show (F176.3, F177.12; F88 as changed): read once, then
followed by the `fleet_changed` event; Pilot's start of one for a person
(F183.1), whose end comes as `environment_start_ended`; and an environment's
folders (F176.6)."""

from typing import Any

from dependency_injector.wiring import Provide, inject
from flask import Blueprint
from spectree import Response as SpectreeResponse

from app.schemas.common import ApiErrorResponseSchema
from app.schemas.environments import (
    FleetSchema,
    LaunchFoldersSchema,
    PersonStartSchema,
)
from app.services.container import ServiceContainer
from app.services.environment_folders import EnvironmentFolders
from app.services.environment_person_start import PersonStart
from app.services.fleet_view import FleetView
from app.utils.spectree_config import api

environments_bp = Blueprint("environments", __name__, url_prefix="/environments")


@environments_bp.route("", methods=["GET"])
@api.validate(
    resp=SpectreeResponse(
        HTTP_200=FleetSchema,
        HTTP_401=ApiErrorResponseSchema,
        HTTP_403=ApiErrorResponseSchema,
    )
)
@inject
def get_environments(
    fleet_view: FleetView = Provide[ServiceContainer.fleet_view],
) -> Any:
    """Read the fleet's environments as Pilot last read them from the
    controller's fleet stream, kept while the controller does not answer.

    Returns:
        200: The fleet
        401: No one is signed in
        403: The caller lacks the editor role
    """
    return fleet_view.fleet().model_dump(mode="json")


@environments_bp.route("/<string:env_id>/start", methods=["POST"])
@api.validate(
    resp=SpectreeResponse(
        HTTP_200=PersonStartSchema,
        HTTP_401=ApiErrorResponseSchema,
        HTTP_403=ApiErrorResponseSchema,
    )
)
@inject
def start_environment(
    env_id: str,
    person_start: PersonStart = Provide[ServiceContainer.environment_person_start],
) -> Any:
    """Start the environment for a person, any environment of the fleet, or
    join its start under way, its use stamped either way; it takes no claim.
    Answered once KubeCoder has accepted the start, at once for one found
    running; the start carries on when the caller has gone.

    Returns:
        200: The start as it stands: `running`, `failed` with the
            controller's reason, `accepted`, or `waiting` on KubeCoder's
            acceptance; the end of one `accepted` or `waiting` comes as
            `environment_start_ended`
        401: No one is signed in
        403: The caller lacks the editor role
    """
    return person_start.ask(env_id).model_dump(mode="json")


@environments_bp.route("/<string:env_id>/folders", methods=["GET"])
@api.validate(
    resp=SpectreeResponse(
        HTTP_200=LaunchFoldersSchema,
        HTTP_401=ApiErrorResponseSchema,
        HTTP_403=ApiErrorResponseSchema,
    )
)
@inject
def get_environment_folders(
    env_id: str,
    environment_folders: EnvironmentFolders = Provide[
        ServiceContainer.environment_folders
    ],
) -> Any:
    """Read the folders a session of the running environment may launch in,
    from its worker now, or the read's failure in the controller's words.

    Returns:
        200: The folders, each an absolute path, or the failure
        401: No one is signed in
        403: The caller lacks the editor role
    """
    return environment_folders.read(env_id).model_dump(mode="json")
