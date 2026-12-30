"""A project's items, for a service."""

from datetime import datetime
from typing import Any, get_args

from dependency_injector.wiring import Provide, inject
from flask import Blueprint
from pilot_projects_client.items import (
    ItemsQuerySchema,
    ItemsSchema,
    ListedItemSchema,
)
from spectree import Response as SpectreeResponse

from app.exceptions import ValidationException
from app.schemas.common import ApiErrorResponseSchema
from app.schemas.timeline import ItemKindCode
from app.services.container import ServiceContainer
from app.services.project_service import ProjectService
from app.services.tree_read_service import TreeReadService
from app.utils.spectree_config import external_api

items_bp = Blueprint("items", __name__)

_KINDS = get_args(ItemKindCode)


@items_bp.route("/project-items", methods=["GET"])
@external_api.validate(
    resp=SpectreeResponse(
        HTTP_200=ItemsSchema,
        HTTP_400=ApiErrorResponseSchema,
        HTTP_401=ApiErrorResponseSchema,
        HTTP_403=ApiErrorResponseSchema,
        HTTP_404=ApiErrorResponseSchema,
        HTTP_503=ApiErrorResponseSchema,
    )
)
@inject
def list_items(
    query: ItemsQuerySchema,
    project_service: ProjectService = Provide[ServiceContainer.project_service],
    tree_read_service: TreeReadService = Provide[ServiceContainer.tree_read_service],
) -> Any:
    """List a project's items: the open ones or every one, and those of one kind alone
    where one is given.

    The list is whole, and the same for every caller.
    """
    if query.kind is not None and query.kind not in _KINDS:
        raise ValidationException(
            f"kind: {query.kind!r} is no kind of item. There are {', '.join(_KINDS)}"
        )
    project = project_service.at_address(query.project)
    return ItemsSchema(
        items=[
            ListedItemSchema(
                id=item.id,
                link=item.link,
                number=item.seq,
                kind=item.kind,
                title=item.title,
                path=item.path,
                created_at=datetime.fromisoformat(item.created_at),
                done_cause=item.done_cause,
                person=item.for_handle,
                urgent=item.urgent,
            )
            for item in tree_read_service.items(project, query.open_only, query.kind)
        ]
    )
