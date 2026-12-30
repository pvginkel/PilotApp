"""The badges, which are the dots at the entries of the navigation: the list that an app
sends of them, and those of whoever is signed in, for the page."""

from typing import Any

from dependency_injector.wiring import Provide, inject
from flask import Blueprint, request
from pilot_core_client.lists import BadgesSchema
from spectree import Response as SpectreeResponse

from app.api.caller import caller
from app.schemas.common import ApiErrorResponseSchema
from app.schemas.standing_schema import DotsSchema
from app.services.badges_service import BadgesService
from app.services.container import ServiceContainer
from app.utils.spectree_config import api

badges_bp = Blueprint("badges", __name__, url_prefix="/apps/<name>/badges")
ui_badges_bp = Blueprint("ui_badges", __name__, url_prefix="/badges")


@badges_bp.route("", methods=["PUT"])
@api.validate(
    json=BadgesSchema,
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
def send_badges(
    name: str,
    badges_service: BadgesService = Provide[ServiceContainer.badges_service],
) -> Any:
    """Send all the badges that a source of the app's has now, or all that it has for one
    person.

    They take the place of those that Core had of the source, or of those for that person,
    and of nothing else. A list may be empty. It is taken whole or not at all, and lists of
    one source are taken one after the other. The app sends it after every change, at its
    start and every few minutes.

    Returns:
        204: Core has them, and tells the pages of those whose badges changed
        400: The source isn't the app's, or the list has the same badge twice, one for
            somebody else than the person it is about, or somebody whom Core doesn't know
            or who is no person. It says whom
        401: There is no good token
        403: The token is a person's, or of another app, or lacks the role editor
        404: No app has the name
        503: No token can be checked yet
    """
    given = BadgesSchema.model_validate(request.get_json())
    badges_service.take(given, name, caller())
    return "", 204


@ui_badges_bp.route("", methods=["GET"])
@api.validate(
    resp=SpectreeResponse(
        HTTP_200=DotsSchema,
        HTTP_401=ApiErrorResponseSchema,
        HTTP_403=ApiErrorResponseSchema,
        HTTP_503=ApiErrorResponseSchema,
    )
)
@inject
def get_badges(
    badges_service: BadgesService = Provide[ServiceContainer.badges_service],
) -> Any:
    """Where whoever is signed in has a dot now.

    The page hears of a change on the channel `core/badges/<handle>`, with their own handle,
    by the event `badges_changed`. It says nothing of what changed: the page reads again.
    Somebody who hasn't chosen a handle yet has no dot.
    """
    return DotsSchema(entries=badges_service.entries(caller()))
