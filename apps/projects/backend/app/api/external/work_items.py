"""Pilot's work items, for a service."""

from typing import Any

from dependency_injector.wiring import Provide, inject
from flask import Blueprint
from pilot_projects_client.work import (
    WorkDocumentSchema,
    WorkEnvironmentSchema,
    WorkItemQuerySchema,
    WorkItemSchema,
    WorkProjectSchema,
    WorkSchema,
    WorkStepSchema,
    WorkTimeLeftSchema,
    WorkUntilSchema,
    WorkWhySchema,
)
from spectree import Response as SpectreeResponse

from app.schemas.common import ApiErrorResponseSchema
from app.services.container import ServiceContainer
from app.services.work_item_service import WorkItemService
from app.services.work_now import WorkNow
from app.utils.spectree_config import external_api

work_items_bp = Blueprint("work_items", __name__)


@work_items_bp.route("/work-item", methods=["GET"])
@external_api.validate(
    resp=SpectreeResponse(
        HTTP_200=WorkItemSchema,
        HTTP_400=ApiErrorResponseSchema,
        HTTP_401=ApiErrorResponseSchema,
        HTTP_403=ApiErrorResponseSchema,
        HTTP_404=ApiErrorResponseSchema,
        HTTP_409=ApiErrorResponseSchema,
        HTTP_503=ApiErrorResponseSchema,
    )
)
@inject
def get_work_item(
    query: WorkItemQuerySchema,
    work_item_service: WorkItemService = Provide[ServiceContainer.work_item_service],
) -> Any:
    """Read one work item as it stands now: whether it waits for its turn, is held,
    runs, waits on a person, was stopped, failed or is done, since when and why, with
    its steps, the time left, and its open documents with their asks.

    It is read from the record at each call, and the same for every caller. A link or a
    number that names something else is refused with a `409`, which says what it names.
    """
    if query.link is not None:
        found = work_item_service.linked(query.link)
    else:
        # The shape takes a link alone or these two.
        assert query.project is not None and query.number is not None
        found = work_item_service.numbered(query.project, query.number)
    return WorkItemSchema(
        **dict(work_schema(found.now)),
        documents=[
            WorkDocumentSchema.model_validate(document, from_attributes=True)
            for document in found.documents
        ],
    )


def work_schema(now: WorkNow) -> WorkSchema:
    """A work item as it stands now, but for its documents."""
    status = now.status
    # A work item has the title it was placed with.
    assert now.item.title is not None
    return WorkSchema(
        id=now.item.id,
        link=now.link,
        number=now.item.seq,
        title=now.item.title,
        project=WorkProjectSchema(
            id=now.project.id, link=now.project_link, name=now.project.name
        ),
        environment=(
            None
            if status.environment is None
            else WorkEnvironmentSchema(
                id=status.environment.id, name=status.environment.name
            )
        ),
        pilots_own=status.pilots_own,
        state=now.state,
        since=now.since,
        why=(
            None
            if now.why is None
            else WorkWhySchema.model_validate(now.why, from_attributes=True)
        ),
        until=(
            None
            if status.limit_wait is None
            else WorkUntilSchema.model_validate(status.limit_wait, from_attributes=True)
        ),
        carried_on=now.carried_on,
        steps=[
            WorkStepSchema.model_validate(step, from_attributes=True)
            for step in status.progress
        ],
        time_left=(
            None
            if status.estimate is None
            else WorkTimeLeftSchema.model_validate(
                status.estimate, from_attributes=True
            )
        ),
    )
