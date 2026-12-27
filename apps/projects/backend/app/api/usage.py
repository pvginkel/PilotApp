"""The week's usage, which the usage ring, its popover and its buttons show (F196):
read once, then followed by the `usage_changed` event."""

from typing import Any

from dependency_injector.wiring import Provide, inject
from flask import Blueprint
from spectree import Response as SpectreeResponse

from app.schemas.common import ApiErrorResponseSchema
from app.schemas.usage import UsageSchema
from app.services.container import ServiceContainer
from app.services.week_usage_service import WeekUsageService
from app.utils.spectree_config import api

usage_bp = Blueprint("usage", __name__, url_prefix="/usage")


@usage_bp.route("", methods=["GET"])
@api.validate(
    resp=SpectreeResponse(
        HTTP_200=UsageSchema,
        HTTP_401=ApiErrorResponseSchema,
        HTTP_403=ApiErrorResponseSchema,
    )
)
@inject
def get_usage(
    week_usage_service: WeekUsageService = Provide[ServiceContainer.week_usage_service],
) -> Any:
    """Read the week's usage of the subscription: its share, where the work next
    stops, the plan's limits, the week by product, and what may be made ahead of
    the next halt.

    Returns:
        200: The week's usage, its parts null or empty before the first reading
        401: No one is signed in
        403: The caller lacks the editor role
    """
    return week_usage_service.usage().model_dump(mode="json")
