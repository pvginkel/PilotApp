"""Where each repository of the fleet sits (F173.3): the index of every
repository an environment holds, with the environments that hold it, read
from the controller at each call. A read, for any signed-in caller, the
projects surface's service user among them."""

from typing import Any

from dependency_injector.wiring import Provide, inject
from flask import Blueprint, request
from spectree import Response as SpectreeResponse

from app.schemas.common import ApiErrorResponseSchema
from app.schemas.repository_index import (
    RepositoryIndexQuerySchema,
    RepositoryIndexSchema,
)
from app.services.container import ServiceContainer
from app.services.repository_index_service import RepositoryIndexService
from app.utils.spectree_config import api

repositories_bp = Blueprint("repositories", __name__, url_prefix="/repositories")


@repositories_bp.route("", methods=["GET"])
@api.validate(
    query=RepositoryIndexQuerySchema,
    resp=SpectreeResponse(
        HTTP_200=RepositoryIndexSchema,
        HTTP_401=ApiErrorResponseSchema,
        HTTP_403=ApiErrorResponseSchema,
        HTTP_409=ApiErrorResponseSchema,
        HTTP_502=ApiErrorResponseSchema,
    ),
)
@inject
def get_repository_index(
    repository_index_service: RepositoryIndexService = Provide[
        ServiceContainer.repository_index_service
    ],
) -> Any:
    """Read the index of the fleet's repositories, or with `q` the
    repositories whose `owner/Name` holds it, case-blind, each with the
    environments that hold it, and the environments KubeCoder could not read.

    Returns:
        200: The index, read from the controller now
        401: No one is signed in
        403: The caller lacks the editor role
        409: No controller is configured
        502: The controller did not answer, or failed
    """
    query = RepositoryIndexQuerySchema.model_validate(request.args.to_dict())
    index = repository_index_service.index(query.q)
    return RepositoryIndexSchema.model_validate(index).model_dump(mode="json")
