"""What links of Pilot's name (F185, F186): the app reads every link of what
it draws in one read."""

from typing import Any, cast

from dependency_injector.wiring import Provide, inject
from flask import Blueprint, request
from spectree import Response as SpectreeResponse

from app.engine.paths import folder
from app.engine.permalinks import project_link
from app.schemas.common import ApiErrorResponseSchema
from app.schemas.permalinks import (
    PermalinkAttachmentSchema,
    PermalinkBlockSchema,
    PermalinkItemSchema,
    PermalinkNoteSchema,
    PermalinkProjectSchema,
    PermalinkSchema,
    PermalinksReadRequestSchema,
    PermalinksSchema,
    PermalinkTaskSchema,
    PermalinkThingSchema,
)
from app.schemas.timeline import ItemKindCode
from app.services.container import ServiceContainer
from app.services.permalink_service import Named, PermalinkService, Thing
from app.utils.read_hold import ReadHold
from app.utils.spectree_config import api

permalinks_bp = Blueprint("permalinks", __name__, url_prefix="/permalinks")


@permalinks_bp.route("/read", methods=["POST"])
@api.validate(
    json=PermalinksReadRequestSchema,
    resp=SpectreeResponse(
        HTTP_200=PermalinksSchema,
        HTTP_400=ApiErrorResponseSchema,
        HTTP_401=ApiErrorResponseSchema,
        HTTP_403=ApiErrorResponseSchema,
    ),
)
@inject
def read_permalinks(
    permalink_service: PermalinkService = Provide[ServiceContainer.permalink_service],
    hold: ReadHold = Provide[ServiceContainer.permalink_read_hold],
) -> Any:
    """Read what each link names, as the record stands: the project its
    folder names, of any project, and the thing its path names there, its
    ids deciding and its words read for nothing (F185.2). A read, though a
    POST: a text's links are too many for a query string.

    Returns:
        200: Each link as read, in the order asked
        400: The body is no list of links
        401: No one is signed in
        403: The caller lacks the editor role
    """
    body = PermalinksReadRequestSchema.model_validate(request.get_json())
    # A spec's hold, in testing mode alone (app/api/testing_permalink_reads.py).
    hold.wait()
    return PermalinksSchema(
        links=[
            _named(named, permalink_service.base_url)
            for named in permalink_service.named(body.links)
        ]
    ).model_dump(mode="json")


def _named(named: Named, base_url: str) -> PermalinkSchema:
    project = named.project
    return PermalinkSchema(
        link=named.link,
        own=named.own,
        project=(
            None
            if project is None
            else PermalinkProjectSchema(
                id=project.id,
                address=folder(project),
                name=project.name,
                link=project_link(base_url, project),
            )
        ),
        thing=None if named.thing is None else _thing(named.thing),
    )


def _thing(thing: Thing) -> PermalinkThingSchema:
    item, block, task, note, attachment = (
        thing.item,
        thing.block,
        thing.task,
        thing.note,
        thing.attachment,
    )
    return PermalinkThingSchema(
        kind=thing.kind,
        link=thing.link,
        name=thing.name,
        title=thing.title,
        excerpt=thing.excerpt,
        gone=thing.gone,
        item=(
            None
            if item is None
            else PermalinkItemSchema(
                id=item.id,
                seq=item.seq,
                kind=cast(ItemKindCode, item.kind_code),
                icon_kind=cast(ItemKindCode, thing.item_icon),
            )
        ),
        block=(
            None
            if block is None
            else PermalinkBlockSchema(
                id=block.local_id, kind=block.kind, confirmation=block.confirmation
            )
        ),
        task=(
            None
            if task is None
            else PermalinkTaskSchema(id=task.task_id, status=task.status_code)
        ),
        note=(
            None
            if note is None
            else PermalinkNoteSchema(id=note.note_id, step=note.plan_task_id)
        ),
        role=thing.role,
        attachment=(
            None
            if attachment is None
            else PermalinkAttachmentSchema(
                id=attachment.id,
                content_type=attachment.content_type,
                size=attachment.size,
            )
        ),
    )
