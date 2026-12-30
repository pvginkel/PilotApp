"""The conditions that the gold bar shows to everyone: the list that an app sends of them,
and all that stand, for the page."""

from typing import Any

from dependency_injector.wiring import Provide, inject
from flask import Blueprint, request
from pilot_core_client.lists import ConditionsSchema
from spectree import Response as SpectreeResponse

from app.api.caller import caller
from app.models import Condition
from app.schemas.common import ApiErrorResponseSchema
from app.schemas.standing_schema import ShownConditionSchema, ShownConditionsSchema
from app.services.conditions_service import ConditionsService, as_given
from app.services.container import ServiceContainer
from app.utils.spectree_config import api

conditions_bp = Blueprint("conditions", __name__, url_prefix="/apps/<name>/conditions")
ui_conditions_bp = Blueprint("ui_conditions", __name__, url_prefix="/conditions")


def _as_shown(condition: Condition) -> ShownConditionSchema:
    return ShownConditionSchema(id=condition.id, **dict(as_given(condition)))


@conditions_bp.route("", methods=["PUT"])
@api.validate(
    json=ConditionsSchema,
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
def send_conditions(
    name: str,
    conditions_service: ConditionsService = Provide[
        ServiceContainer.conditions_service
    ],
) -> Any:
    """Send all the conditions that a source of the app's has now.

    They take the place of those that Core had of the source, and of nothing else. One whose
    key was in the list before stays the same one, with what differs written over. A list
    may be empty. It is taken whole or not at all, and lists of one source are taken one
    after the other. The app sends it after every change, at its start and every few
    minutes.

    Returns:
        204: Core has them, and tells the pages where something changed
        400: The source isn't the app's, or the list has the same condition twice, one with
            an icon that Core doesn't have, or a button whose address isn't in the app's own
            API
        401: There is no good token
        403: The token is a person's, or of another app, or lacks the role editor
        404: No app has the name
        503: No token can be checked yet
    """
    given = ConditionsSchema.model_validate(request.get_json())
    conditions_service.take(given, name, caller())
    return "", 204


@ui_conditions_bp.route("", methods=["GET"])
@api.validate(
    resp=SpectreeResponse(
        HTTP_200=ShownConditionsSchema,
        HTTP_401=ApiErrorResponseSchema,
        HTTP_403=ApiErrorResponseSchema,
        HTTP_503=ApiErrorResponseSchema,
    )
)
@inject
def get_conditions(
    conditions_service: ConditionsService = Provide[
        ServiceContainer.conditions_service
    ],
) -> Any:
    """What everyone in Pilot is told of now, of every app.

    The page hears of a change on the channel `core/conditions`, by the event
    `conditions_changed`. It says nothing of what changed: the page reads again.
    """
    return ShownConditionsSchema(
        conditions=[
            _as_shown(condition) for condition in conditions_service.conditions()
        ]
    )
