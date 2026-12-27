"""A view's items and a conversation's calls (F165), and a conversation's
reading in the reader under the size rule (F154.7), each a route of its own."""

import uuid
from typing import Any

from dependency_injector.wiring import Provide, inject
from flask import Blueprint
from spectree import Response as SpectreeResponse

from app.api.dashboard import _detail, _detail_fields, _dimension, _window
from app.dashboard.catalogue import Grain
from app.dashboard.items import Calls, Column, Items, ItemsService, Listed
from app.dashboard.reader import (
    Batch,
    BlockShown,
    CallBlocks,
    Head,
    Opened,
    Placed,
    ReaderService,
    Texts,
)
from app.schemas.common import ApiErrorResponseSchema
from app.schemas.dashboard import EventDetailSchema, GrainSchema, StateQuerySchema
from app.schemas.dashboard_items import (
    CallEventSchema,
    CallSchema,
    CallsResponseSchema,
    ItemColumnSchema,
    ItemSchema,
    ItemsResponseSchema,
    OpenedSchema,
    PlacedBlockSchema,
    ReaderBlockSchema,
    ReaderCallSchema,
    ReadingBlockQuerySchema,
    ReadingBlockResponseSchema,
    ReadingQuerySchema,
    ReadingResponseSchema,
    ReadingTextsResponseSchema,
    SelectedSchema,
    ShownSchema,
    StartedBySchema,
)
from app.services.container import ServiceContainer
from app.utils.spectree_config import api

dashboard_items_bp = Blueprint("dashboard_items", __name__, url_prefix="/dashboard")


@dashboard_items_bp.route("/items", methods=["GET"])
@api.validate(
    query=StateQuerySchema,
    resp=SpectreeResponse(
        HTTP_200=ItemsResponseSchema,
        HTTP_400=ApiErrorResponseSchema,
        HTTP_401=ApiErrorResponseSchema,
        HTTP_403=ApiErrorResponseSchema,
        HTTP_409=ApiErrorResponseSchema,
    ),
)
@inject
def get_items(
    query: StateQuerySchema,
    items_service: ItemsService = Provide[ServiceContainer.items_service],
) -> Any:
    """Answer a view's items from the record at the query: those of the row
    selected, else of every row, at the view's grain of items, or an opened
    item's calls, each with the columns the catalogue gives its grain, the
    earliest first; under a threshold on the By's rows those of the rows it
    keeps; its time as instants, with the zone its days are in.

    Returns:
        200: The view's items, with its address, its look-only parts and a
            note for each part dropped
        400: The state has faults: the error names every one, and ends on a
            correct example of each kind of part refused
        401: No one is signed in
        403: The caller lacks the editor role
        409: The view passed the engine's bounds: a statement past its
            timeout (`QUERY_TIMEOUT`), one past the database's limit on
            temporary files (`QUERY_TEMP_FILE_LIMIT`), or no slot among its
            statements at once freed in time (`QUERY_BUSY`)
    """
    return _items(items_service.items(query.state)).model_dump(mode="json")


@dashboard_items_bp.route("/conversations/<uuid:transcript_id>/calls", methods=["GET"])
@api.validate(
    query=StateQuerySchema,
    resp=SpectreeResponse(
        HTTP_200=CallsResponseSchema,
        HTTP_400=ApiErrorResponseSchema,
        HTTP_401=ApiErrorResponseSchema,
        HTTP_403=ApiErrorResponseSchema,
        HTTP_404=ApiErrorResponseSchema,
        HTTP_409=ApiErrorResponseSchema,
    ),
)
@inject
def get_conversation_calls(
    transcript_id: uuid.UUID,
    query: StateQuerySchema,
    items_service: ItemsService = Provide[ServiceContainer.items_service],
) -> Any:
    """Answer a conversation's calls from the record at the query: every
    Call of the thread over all time with no chips, in its file's order,
    each with the call's columns, its events with their details and whether
    the view's window and scope hold it.

    Returns:
        200: The calls, with the view's address, its look-only parts and a
            note for each part dropped
        400: The state has faults: the error names every one, and ends on a
            correct example of each kind of part refused
        401: No one is signed in
        403: The caller lacks the editor role
        404: The record holds no such thread
        409: The read passed the engine's bounds: a statement past its
            timeout (`QUERY_TIMEOUT`), one past the database's limit on
            temporary files (`QUERY_TEMP_FILE_LIMIT`), or no slot among its
            statements at once freed in time (`QUERY_BUSY`)
    """
    return _calls(items_service.calls(query.state, transcript_id)).model_dump(
        mode="json"
    )


@dashboard_items_bp.route(
    "/conversations/<uuid:transcript_id>/reading", methods=["GET"]
)
@api.validate(
    query=ReadingQuerySchema,
    resp=SpectreeResponse(
        HTTP_200=ReadingResponseSchema,
        HTTP_400=ApiErrorResponseSchema,
        HTTP_401=ApiErrorResponseSchema,
        HTTP_403=ApiErrorResponseSchema,
        HTTP_404=ApiErrorResponseSchema,
        HTTP_409=ApiErrorResponseSchema,
    ),
)
@inject
def get_conversation_reading(
    transcript_id: uuid.UUID,
    query: ReadingQuerySchema,
    reader_service: ReaderService = Provide[ServiceContainer.reader_service],
) -> Any:
    """Answer a batch of a conversation's calls with their blocks, from its
    reading as the collector serves it now: 200 calls of those a
    conversation's calls answer, in their order, the batch holding the call
    the state selects where none is asked; each of a block's texts cut to its
    first 1,500 characters, a cut block with its full length. A message says
    who sent it, one a person sent in one of Pilot's chats that person, in
    their own words alone, and a tool call the sub-agent's conversation it
    started. The head says the conversation's name and, of a sub-agent's,
    what started it; whether the reading was served, the transcript is gone
    or the read was refused, with why; the batches in the order to take them; whether the
    reader stopped at 2,000 calls; and whether the full texts come in one
    answer.

    Returns:
        200: The batch, with the view's address, its look-only parts and a
            note for each part dropped
        400: The state has faults: the error names every one, and ends on a
            correct example of each kind of part refused
        401: No one is signed in
        403: The caller lacks the editor role
        404: The record holds no such thread
        409: The read passed the engine's bounds: a statement past its
            timeout (`QUERY_TIMEOUT`), one past the database's limit on
            temporary files (`QUERY_TEMP_FILE_LIMIT`), or no slot among its
            statements at once freed in time (`QUERY_BUSY`)
    """
    found = reader_service.batch(query.state, transcript_id, query.batch)
    return _reading(found).model_dump(mode="json")


@dashboard_items_bp.route(
    "/conversations/<uuid:transcript_id>/reading/texts", methods=["GET"]
)
@api.validate(
    query=StateQuerySchema,
    resp=SpectreeResponse(
        HTTP_200=ReadingTextsResponseSchema,
        HTTP_400=ApiErrorResponseSchema,
        HTTP_401=ApiErrorResponseSchema,
        HTTP_403=ApiErrorResponseSchema,
        HTTP_404=ApiErrorResponseSchema,
        HTTP_409=ApiErrorResponseSchema,
    ),
)
@inject
def get_conversation_texts(
    transcript_id: uuid.UUID,
    query: StateQuerySchema,
    reader_service: ReaderService = Provide[ServiceContainer.reader_service],
) -> Any:
    """Answer every block of a conversation that a batch cuts, whole, in one
    answer, where its full texts add up to 2,000,000 characters or less;
    none where they add up to more, a block's whole coming as it opens.

    Returns:
        200: The blocks whole, with the view's address, its look-only parts
            and a note for each part dropped
        400: The state has faults: the error names every one, and ends on a
            correct example of each kind of part refused
        401: No one is signed in
        403: The caller lacks the editor role
        404: The record holds no such thread
        409: The read passed the engine's bounds: a statement past its
            timeout (`QUERY_TIMEOUT`), one past the database's limit on
            temporary files (`QUERY_TEMP_FILE_LIMIT`), or no slot among its
            statements at once freed in time (`QUERY_BUSY`)
    """
    found = reader_service.texts(query.state, transcript_id)
    return _texts(found).model_dump(mode="json")


@dashboard_items_bp.route(
    "/conversations/<uuid:transcript_id>/reading/block", methods=["GET"]
)
@api.validate(
    query=ReadingBlockQuerySchema,
    resp=SpectreeResponse(
        HTTP_200=ReadingBlockResponseSchema,
        HTTP_400=ApiErrorResponseSchema,
        HTTP_401=ApiErrorResponseSchema,
        HTTP_403=ApiErrorResponseSchema,
        HTTP_404=ApiErrorResponseSchema,
        HTTP_409=ApiErrorResponseSchema,
    ),
)
@inject
def get_conversation_block(
    transcript_id: uuid.UUID,
    query: ReadingBlockQuerySchema,
    reader_service: ReaderService = Provide[ServiceContainer.reader_service],
) -> Any:
    """Answer one block of a conversation whole, as it opens, by its call,
    its part and its place in it.

    Returns:
        200: The block whole, with the view's address, its look-only parts
            and a note for each part dropped
        400: The state has faults: the error names every one, and ends on a
            correct example of each kind of part refused
        401: No one is signed in
        403: The caller lacks the editor role
        404: The record holds no such thread, or its reading no such block
            on a call the reader holds
        409: The read passed the engine's bounds: a statement past its
            timeout (`QUERY_TIMEOUT`), one past the database's limit on
            temporary files (`QUERY_TEMP_FILE_LIMIT`), or no slot among its
            statements at once freed in time (`QUERY_BUSY`)
    """
    found = reader_service.block(
        query.state, transcript_id, query.call, query.part, query.index
    )
    return _opened(found).model_dump(mode="json")


def _items(found: Items) -> ItemsResponseSchema:
    return ItemsResponseSchema(
        address=found.address.address,
        look=list(found.address.look),
        notes=list(found.address.notes),
        zone=found.zone,
        window=_window(found.window),
        grain=_grain(found.grain),
        by=_dimension(found.by),
        selected=None
        if found.selected is None
        else SelectedSchema(key=found.selected.value),
        opened=None
        if found.opened is None
        else OpenedSchema(grain=found.opened.grain, key=found.opened.key),
        figures=_columns(found.figures),
        shows=[_dimension(dimension) for dimension in found.shows],
        items=[ItemSchema(**_item(item)) for item in found.items],
        total=found.total,
    )


def _calls(found: Calls) -> CallsResponseSchema:
    return CallsResponseSchema(
        address=found.address.address,
        look=list(found.address.look),
        notes=list(found.address.notes),
        zone=found.zone,
        window=_window(found.window),
        conversation=found.conversation,
        figures=_columns(found.figures),
        shows=[_dimension(dimension) for dimension in found.shows],
        calls=[
            CallSchema(
                **_item(call),
                position=call.position,
                in_scope=call.in_scope,
                events=[
                    CallEventSchema(
                        key=event.key,
                        kind=event.kind,
                        label=event.label,
                        is_error=event.is_error,
                        at=event.at,
                        detail=EventDetailSchema(**_detail_fields(event.detail)),
                    )
                    for event in call.events
                ],
            )
            for call in found.calls
        ],
        total=found.total,
    )


def _head(head: Head) -> dict[str, Any]:
    return {
        "address": head.address.address,
        "look": list(head.address.look),
        "notes": list(head.address.notes),
        "conversation": head.conversation,
        "label": head.label,
        "started_by": None
        if head.started_by is None
        else StartedBySchema(
            conversation=head.started_by.conversation,
            label=head.started_by.label,
            call=head.started_by.call,
        ),
        "status": head.status,
        "why": head.why,
        "total": head.total,
        "held": head.held,
        "stopped": head.stopped,
        "batches": list(head.batches),
        "characters": head.characters,
        "whole": head.whole,
    }


def _reading(found: Batch) -> ReadingResponseSchema:
    return ReadingResponseSchema(
        **_head(found.head),
        batch=found.batch,
        calls=[_reader_call(call) for call in found.calls],
    )


def _reader_call(call: CallBlocks) -> ReaderCallSchema:
    return ReaderCallSchema(
        call=call.call,
        held=call.held,
        received=[_shown(block) for block in call.received],
        sent=[_shown(block) for block in call.sent],
        after=[_shown(block) for block in call.after],
    )


def _shown(shown: BlockShown) -> ReaderBlockSchema:
    return ReaderBlockSchema(block=shown.block, length=shown.length)


def _placed(placed: Placed) -> PlacedBlockSchema:
    return PlacedBlockSchema(
        call=placed.call, part=placed.part, index=placed.index, block=placed.block
    )


def _texts(found: Texts) -> ReadingTextsResponseSchema:
    return ReadingTextsResponseSchema(
        **_head(found.head), texts=[_placed(placed) for placed in found.texts]
    )


def _opened(found: Opened) -> ReadingBlockResponseSchema:
    return ReadingBlockResponseSchema(
        **_head(found.head),
        block=None if found.block is None else _placed(found.block),
    )


def _item(item: Listed) -> dict[str, Any]:
    return {
        "key": item.key,
        "label": item.label,
        "first": item.first,
        "last": item.last,
        "values": list(item.values),
        "kinds": [None if one is None else list(one) for one in item.kinds],
        "shown": [ShownSchema(key=one.key, label=one.label) for one in item.shown],
        "focus": item.focus,
        "conversation": item.conversation,
        "session": item.session,
        "turn_seq": item.turn_seq,
        "call": item.call,
        "detail": _detail(item.detail),
    }


def _columns(columns: tuple[Column, ...]) -> list[ItemColumnSchema]:
    return [
        ItemColumnSchema(
            key=column.key,
            label=column.label,
            format=column.format,
            kinds=None if column.kinds is None else list(column.kinds),
        )
        for column in columns
    ]


def _grain(grain: Grain) -> GrainSchema:
    return GrainSchema(
        key=grain.key,
        one=grain.one,
        many=grain.many,
        figures=list(grain.figures),
        shows=list(grain.shows),
    )
