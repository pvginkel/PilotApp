"""How Pilot's apps are, for each app that has a backend."""

from typing import Any

from dependency_injector.wiring import Provide, inject
from flask import Blueprint, request
from pilot_core_client.apps import AppsSchema, AppTellingSchema
from spectree import Response as SpectreeResponse

from app.api.caller import caller
from app.schemas.common import ApiErrorResponseSchema
from app.services.apps_service import AppsService
from app.services.container import ServiceContainer
from app.utils.spectree_config import api

apps_bp = Blueprint("apps", __name__, url_prefix="/apps")


@apps_bp.route("", methods=["GET"])
@api.validate(
    resp=SpectreeResponse(
        HTTP_200=AppsSchema,
        HTTP_401=ApiErrorResponseSchema,
        HTTP_403=ApiErrorResponseSchema,
        HTTP_503=ApiErrorResponseSchema,
    )
)
@inject
def get_apps(
    apps_service: AppsService = Provide[ServiceContainer.apps_service],
) -> Any:
    """For how long each app has been without trouble, by what it last told.

    An app that gives out events asks for it, and deletes its old ones by it: they may go
    once every app has been without trouble for an hour. An app that has trouble, or is
    away, tells nothing meanwhile, so what stands here is then of before. One that never
    told anything is in the answer too.
    """
    return AppsSchema(apps=apps_service.apps())


@apps_bp.route("/<name>", methods=["PUT"])
@api.validate(
    json=AppTellingSchema,
    resp=SpectreeResponse(
        HTTP_204=None,
        HTTP_400=ApiErrorResponseSchema,
        HTTP_401=ApiErrorResponseSchema,
        HTTP_403=ApiErrorResponseSchema,
        HTTP_404=ApiErrorResponseSchema,
        HTTP_503=ApiErrorResponseSchema,
    ),
)
@inject
def tell(
    name: str,
    apps_service: AppsService = Provide[ServiceContainer.apps_service],
) -> Any:
    """Tell for how long an app has been without trouble, once a minute.

    It is the app itself that tells it, by its own client, and nobody else may. While it
    has any trouble, and once it is about to stop, it tells nothing.

    Returns:
        204: It is kept, with this moment
        400: It says no length of time
        401: There is no good token
        403: The token is a person's, or of another app, or lacks the role editor
        404: No app has the name
        503: No token can be checked yet
    """
    telling = AppTellingSchema.model_validate(request.get_json())
    apps_service.tell(name, telling.without_trouble_seconds, caller())
    return "", 204
