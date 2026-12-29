"""A testing endpoint that holds the reads of links (POST
/api/projects/ui/permalinks/read) on the running app, so that a spec sees the page
between a link's read and its answer: a landing's, before the address bar
takes the thing's link (F185.6)."""

from typing import Any

from dependency_injector.wiring import Provide, inject
from flask import Blueprint, request
from spectree import Response as SpectreeResponse

from app.schemas.common import ApiErrorResponseSchema
from app.schemas.testing_permalink_reads import PermalinkReadsSchema
from app.services.container import ServiceContainer
from app.utils.read_hold import ReadHold
from app.utils.spectree_config import api

testing_permalink_reads_bp = Blueprint(
    "testing_permalink_reads",
    __name__,
    url_prefix="/api/projects/testing/permalink-reads",
)


@testing_permalink_reads_bp.before_request
def check_testing_mode() -> Any:
    """Reject requests when the server is not running in testing mode."""
    from app.api.testing_guard import reject_if_not_testing

    return reject_if_not_testing()


@testing_permalink_reads_bp.route("", methods=["PUT"])
@api.validate(
    json=PermalinkReadsSchema,
    resp=SpectreeResponse(
        HTTP_200=PermalinkReadsSchema,
        HTTP_400=ApiErrorResponseSchema,
    ),
)
@inject
def put_permalink_reads(
    hold: ReadHold = Provide[ServiceContainer.permalink_read_hold],
) -> Any:
    """Hold the reads of links, or end the hold: held, each read from here
    on waits before it reads until the next PUT ends the hold, which every
    read waiting then goes on from.

    Returns:
        200: The hold as the app now holds it
        400: A hold not true or false
    """
    data = PermalinkReadsSchema.model_validate(request.get_json())
    hold.hold(data.held)
    return PermalinkReadsSchema(held=hold.held).model_dump()
