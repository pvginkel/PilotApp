"""The fleet's environments, which the environment picker and the
Environments popup show (F176.3, F177.12; F88 as changed): read once, then
followed by the `fleet_changed` event; Pilot's start of one for a person
(F183.1), whose end comes as `environment_start_ended`; an environment's
folders (F176.6); the popup's acts on one, each answered as the controller
answered it, and Create's repositories (F177.6, F177.7, F177.10, F177.11;
F143.1 as changed); and the facts of Pilot's warnings on an act (F177.9,
F177.13)."""

from typing import Any

from dependency_injector.wiring import Provide, inject
from flask import Blueprint, request
from spectree import Response as SpectreeResponse
from sqlalchemy.orm import Session

from app.agents.environment_acts import EnvironmentActs
from app.agents.environment_folders import EnvironmentFolders
from app.agents.environment_person_start import PersonStart
from app.agents.fleet_view import FleetView
from app.schemas.common import ApiErrorResponseSchema
from app.schemas.environments import (
    EnvironmentActSchema,
    EnvironmentCreatedSchema,
    EnvironmentCreateRequestSchema,
    EnvironmentRenameRequestSchema,
    EnvironmentWarningsSchema,
    FleetSchema,
    LaunchFoldersSchema,
    PersonStartSchema,
    RepositoriesSchema,
    RepositoryQuerySchema,
)
from app.services.container import ServiceContainer
from app.services.environment_copies import EnvironmentCopies
from app.services.environment_warnings import EnvironmentWarnings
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
    environment_copies: EnvironmentCopies = Provide[
        ServiceContainer.environment_copies
    ],
    db: Session = Provide[ServiceContainer.db_session],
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
    started = person_start.ask(env_id)
    environment_copies.follow(db, env_id)
    return started.model_dump(mode="json")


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
    """Read the folders a session of the environment may launch in, whatever
    its status, from the controller now, or the read's failure in the
    controller's words.

    Returns:
        200: The folders, each an absolute path, or the failure
        401: No one is signed in
        403: The caller lacks the editor role
    """
    return environment_folders.read(env_id).model_dump(mode="json")


@environments_bp.route("", methods=["POST"])
@api.validate(
    json=EnvironmentCreateRequestSchema,
    resp=SpectreeResponse(
        HTTP_200=EnvironmentCreatedSchema,
        HTTP_400=ApiErrorResponseSchema,
        HTTP_401=ApiErrorResponseSchema,
        HTTP_403=ApiErrorResponseSchema,
    ),
)
@inject
def create_environment(
    environment_acts: EnvironmentActs = Provide[ServiceContainer.environment_acts],
) -> Any:
    """Create an environment of the repository that no client manages, with
    no name; it arrives in the fleet as KubeCoder reports it.

    Returns:
        200: The created environment's id, or the controller's refusal
        400: No repository
        401: No one is signed in
        403: The caller lacks the editor role
    """
    repo = EnvironmentCreateRequestSchema.model_validate(request.get_json()).repo
    return environment_acts.create(repo).model_dump(mode="json")


@environments_bp.route("/repositories", methods=["GET"])
@api.validate(
    query=RepositoryQuerySchema,
    resp=SpectreeResponse(
        HTTP_200=RepositoriesSchema,
        HTTP_401=ApiErrorResponseSchema,
        HTTP_403=ApiErrorResponseSchema,
    ),
)
@inject
def get_repositories(
    environment_acts: EnvironmentActs = Provide[ServiceContainer.environment_acts],
) -> Any:
    """Read the repositories Create offers from KubeCoder now: with no text,
    the last ten an environment was created for, the latest first; with one,
    those its fuzzy search finds for it, the best first.

    Returns:
        200: The repositories, or the read's failure in the controller's words
        401: No one is signed in
        403: The caller lacks the editor role
    """
    query = RepositoryQuerySchema.model_validate(request.args.to_dict()).q
    return environment_acts.repositories(query).model_dump(mode="json")


@environments_bp.route("/<string:env_id>/stop", methods=["POST"])
@api.validate(
    resp=SpectreeResponse(
        HTTP_200=EnvironmentActSchema,
        HTTP_401=ApiErrorResponseSchema,
        HTTP_403=ApiErrorResponseSchema,
    )
)
@inject
def stop_environment(
    env_id: str,
    environment_acts: EnvironmentActs = Provide[ServiceContainer.environment_acts],
) -> Any:
    """Stop the environment, any environment of the fleet.

    Returns:
        200: Whether the controller took it, or its refusal
        401: No one is signed in
        403: The caller lacks the editor role
    """
    return environment_acts.stop(env_id).model_dump(mode="json")


@environments_bp.route("/<string:env_id>/kill", methods=["POST"])
@api.validate(
    resp=SpectreeResponse(
        HTTP_200=EnvironmentActSchema,
        HTTP_401=ApiErrorResponseSchema,
        HTTP_403=ApiErrorResponseSchema,
    )
)
@inject
def kill_environment(
    env_id: str,
    environment_acts: EnvironmentActs = Provide[ServiceContainer.environment_acts],
) -> Any:
    """Kill the environment, its pod removed at once with no grace, from any
    status.

    Returns:
        200: Whether the controller took it, or its refusal
        401: No one is signed in
        403: The caller lacks the editor role
    """
    return environment_acts.kill(env_id).model_dump(mode="json")


@environments_bp.route("/<string:env_id>/restart", methods=["POST"])
@api.validate(
    resp=SpectreeResponse(
        HTTP_200=EnvironmentActSchema,
        HTTP_401=ApiErrorResponseSchema,
        HTTP_403=ApiErrorResponseSchema,
    )
)
@inject
def restart_environment(
    env_id: str,
    environment_acts: EnvironmentActs = Provide[ServiceContainer.environment_acts],
) -> Any:
    """Restart the running environment onto a new pod, waiting for nothing:
    answered once the controller took it.

    Returns:
        200: Whether the controller took it, or its refusal
        401: No one is signed in
        403: The caller lacks the editor role
    """
    return environment_acts.restart(env_id).model_dump(mode="json")


@environments_bp.route("/<string:env_id>/reset", methods=["POST"])
@api.validate(
    resp=SpectreeResponse(
        HTTP_200=EnvironmentActSchema,
        HTTP_401=ApiErrorResponseSchema,
        HTTP_403=ApiErrorResponseSchema,
    )
)
@inject
def reset_environment(
    env_id: str,
    environment_acts: EnvironmentActs = Provide[ServiceContainer.environment_acts],
) -> Any:
    """Reset the stopped environment: its storage wiped and its bring-up run
    again, waiting for nothing.

    Returns:
        200: Whether the controller took it, or its refusal
        401: No one is signed in
        403: The caller lacks the editor role
    """
    return environment_acts.reset(env_id).model_dump(mode="json")


@environments_bp.route("/<string:env_id>", methods=["DELETE"])
@api.validate(
    resp=SpectreeResponse(
        HTTP_200=EnvironmentActSchema,
        HTTP_401=ApiErrorResponseSchema,
        HTTP_403=ApiErrorResponseSchema,
    )
)
@inject
def delete_environment(
    env_id: str,
    environment_acts: EnvironmentActs = Provide[ServiceContainer.environment_acts],
) -> Any:
    """Delete the environment; one the controller answers already gone is
    deleted.

    Returns:
        200: Whether the controller took it, or its refusal
        401: No one is signed in
        403: The caller lacks the editor role
    """
    return environment_acts.delete(env_id).model_dump(mode="json")


@environments_bp.route("/<string:env_id>/rename", methods=["POST"])
@api.validate(
    json=EnvironmentRenameRequestSchema,
    resp=SpectreeResponse(
        HTTP_200=EnvironmentActSchema,
        HTTP_400=ApiErrorResponseSchema,
        HTTP_401=ApiErrorResponseSchema,
        HTTP_403=ApiErrorResponseSchema,
    ),
)
@inject
def rename_environment(
    env_id: str,
    environment_acts: EnvironmentActs = Provide[ServiceContainer.environment_acts],
) -> Any:
    """Rename the environment to the name as typed, under the controller's
    rules; a blank one clears its name, the id standing for it.

    Returns:
        200: Whether the controller took it, or its refusal
        400: No name
        401: No one is signed in
        403: The caller lacks the editor role
    """
    name = EnvironmentRenameRequestSchema.model_validate(request.get_json()).name
    return environment_acts.rename(env_id, name).model_dump(mode="json")


@environments_bp.route("/<string:env_id>/warnings", methods=["GET"])
@api.validate(
    resp=SpectreeResponse(
        HTTP_200=EnvironmentWarningsSchema,
        HTTP_401=ApiErrorResponseSchema,
        HTTP_403=ApiErrorResponseSchema,
    )
)
@inject
def get_environment_warnings(
    env_id: str,
    environment_warnings: EnvironmentWarnings = Provide[
        ServiceContainer.environment_warnings
    ],
) -> Any:
    """Read from Pilot's record what its warnings on an act on the
    environment say: the work items running there, those waiting there, and
    whether it is the store Pilot's brain runs in.

    Returns:
        200: The warnings' facts
        401: No one is signed in
        403: The caller lacks the editor role
    """
    return environment_warnings.read(env_id).model_dump(mode="json")
