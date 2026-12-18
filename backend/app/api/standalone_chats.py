"""Chat's chats, on no project (F175.4, F178, F179.1, F180.1, F180.5, F182;
DB decisions 93 and 94): the list and a chat, as a person reads them; a
chat's first Send, which makes it, a person's message in it and their Stop of
its answer; the pick on a chat whose environment is gone; each person's read
mark, and whether any chat is unread for them; what a new chat offers to
pick; and a chat's records and live frames across its runs.

A chat is addressed by its own id, never by a run's Session or KubeCoder's
session (F182.5). Every chat is everyone's (F182.1): access is the API's
`editor` gate, and a caller who has not chosen a handle reads but neither
sends nor stops, a message needing its sender. A chat's message goes through
these routes alone; no route sends to a Session (design 7 decision 5). The
stream routes subscribe only the caller's own connection (SSE-6).
"""

import uuid
from typing import Any

from dependency_injector.wiring import Provide, inject
from flask import Blueprint, request
from spectree import Response as SpectreeResponse
from sqlalchemy.orm import Session

from app.api.caller import caller
from app.models import User
from app.models.reference import StandaloneChatKind
from app.schemas.common import ApiErrorResponseSchema
from app.schemas.projects import MemberSchema
from app.schemas.session_schema import SessionStreamViewSchema
from app.schemas.standalone_chats import (
    StandaloneChatBindRequestSchema,
    StandaloneChatEnvironmentSchema,
    StandaloneChatListQuerySchema,
    StandaloneChatListSchema,
    StandaloneChatMessageRequestSchema,
    StandaloneChatOfferSchema,
    StandaloneChatReadSchema,
    StandaloneChatRecordPageSchema,
    StandaloneChatRecordSchema,
    StandaloneChatRecordsQuerySchema,
    StandaloneChatRunSchema,
    StandaloneChatSchema,
    StandaloneChatSendRequestSchema,
    StandaloneChatTurnSchema,
    StandaloneChatUnreadSchema,
)
from app.services.container import ServiceContainer
from app.services.people_service import PeopleService, initials
from app.services.session_record_service import to_record_schema
from app.services.standalone_chat_read_service import (
    ListedChat,
    StandaloneChatReadService,
)
from app.services.standalone_chat_service import StandaloneChatService
from app.services.standalone_chat_stream import StandaloneChatStreams
from app.services.standalone_chat_use import run_chat_id
from app.utils.auth import get_auth_context
from app.utils.spectree_config import api

standalone_chats_bp = Blueprint(
    "standalone_chats", __name__, url_prefix="/standalone-chats"
)


def _caller_subject() -> str | None:
    auth_context = get_auth_context()
    return None if auth_context is None else auth_context.subject


@standalone_chats_bp.route("", methods=["GET"])
@api.validate(
    query=StandaloneChatListQuerySchema,
    resp=SpectreeResponse(
        HTTP_200=StandaloneChatListSchema,
        HTTP_400=ApiErrorResponseSchema,
        HTTP_401=ApiErrorResponseSchema,
        HTTP_403=ApiErrorResponseSchema,
    ),
)
@inject
def list_standalone_chats(
    read_service: StandaloneChatReadService = Provide[
        ServiceContainer.standalone_chat_read_service
    ],
    people_service: PeopleService = Provide[ServiceContainer.people_service],
) -> Any:
    """List the chats Chat's first Send made, everyone's, by their last
    message, newest first, a page at a time; with `find`, those whose title,
    environment's repository or name match it, case-blind, or, for `pilot`'s
    letters, a chat with Pilot. No project's chat, conversation or session
    and no session started elsewhere is one of them.

    Returns:
        200: The page, and how many chats the list holds after it
        400: The query is invalid
        401: No one is signed in
        403: The caller lacks the editor role
    """
    query = StandaloneChatListQuerySchema.model_validate(request.args.to_dict())
    page = read_service.chats(
        people_service.find(caller()), query.find, query.offset, query.limit
    )
    return StandaloneChatListSchema(
        chats=[_chat(listed) for listed in page.chats], more=page.more
    ).model_dump(mode="json")


@standalone_chats_bp.route("", methods=["POST"])
@api.validate(
    json=StandaloneChatSendRequestSchema,
    resp=SpectreeResponse(
        HTTP_201=StandaloneChatSchema,
        HTTP_400=ApiErrorResponseSchema,
        HTTP_401=ApiErrorResponseSchema,
        HTTP_403=ApiErrorResponseSchema,
        HTTP_404=ApiErrorResponseSchema,
        HTTP_409=ApiErrorResponseSchema,
        HTTP_502=ApiErrorResponseSchema,
    ),
)
@inject
def start_standalone_chat(
    chat_service: StandaloneChatService = Provide[
        ServiceContainer.standalone_chat_service
    ],
    read_service: StandaloneChatReadService = Provide[
        ServiceContainer.standalone_chat_read_service
    ],
    people_service: PeopleService = Provide[ServiceContainer.people_service],
    db: Session = Provide[ServiceContainer.db_session],
) -> Any:
    """Make a chat with the signed-in person's first Send, the words
    verbatim: a chat in an environment, in the folder the pick yielded, or a
    chat with Pilot, in the store; on the model and the effort picked, the
    brain's where none is. Its first turn goes out once its session is up,
    held while the controller is unreachable. A Send refused makes nothing.

    Returns:
        201: The chat made, its first turn in flight
        400: The body is invalid: no words, or a chat in an environment that
            names no environment or folder, or a chat with Pilot that names
            one
        401: No one is signed in
        403: The caller lacks the editor role
        404: The controller has no such environment
        409: The caller has not chosen a handle; the model or the effort is
            off its list; Pilot is updating its store, for a chat with Pilot
            or one in the store's environment; no store is configured, for a
            chat with Pilot; or no controller is configured
        502: The controller did not answer, or failed, the first touch of
            the environment
    """
    body = StandaloneChatSendRequestSchema.model_validate(request.get_json())
    if body.kind is StandaloneChatKind.PILOT:
        person = people_service.require_person(caller(), "send a message to Pilot")
        turn = chat_service.first_send_to_pilot(
            person,
            body.words,
            model=body.model,
            reasoning_effort=body.reasoning_effort,
        )
    else:
        person = people_service.require_person(caller(), "send a message")
        # A chat in an environment's body names both (its validator).
        assert body.environment_id is not None and body.cwd is not None
        turn = chat_service.first_send(
            person,
            body.words,
            body.environment_id,
            body.cwd,
            model=body.model,
            reasoning_effort=body.reasoning_effort,
        )
    listed = read_service.chat(run_chat_id(db, turn.session_id), person)
    return _chat(listed).model_dump(mode="json"), 201


@standalone_chats_bp.route("/unread", methods=["GET"])
@api.validate(
    resp=SpectreeResponse(
        HTTP_200=StandaloneChatUnreadSchema,
        HTTP_401=ApiErrorResponseSchema,
        HTTP_403=ApiErrorResponseSchema,
    ),
)
@inject
def get_standalone_chats_unread(
    read_service: StandaloneChatReadService = Provide[
        ServiceContainer.standalone_chat_read_service
    ],
    people_service: PeopleService = Provide[ServiceContainer.people_service],
) -> Any:
    """Whether any chat is unread for the signed-in person, read over every
    chat by the rule of a chat's `unread`, for Chat's tab from the page's
    load. A turn's end and a chat made, told to every person, and the
    caller's read mark moved, told to their own connections, move it, as
    `standalone_chat_changed`.

    Returns:
        200: Whether any chat is unread for the caller
        401: No one is signed in
        403: The caller lacks the editor role
    """
    unread = read_service.any_unread(people_service.find(caller()))
    return StandaloneChatUnreadSchema(unread=unread).model_dump(mode="json")


@standalone_chats_bp.route("/offer", methods=["GET"])
@api.validate(
    resp=SpectreeResponse(
        HTTP_200=StandaloneChatOfferSchema,
        HTTP_401=ApiErrorResponseSchema,
        HTTP_403=ApiErrorResponseSchema,
    ),
)
@inject
def get_standalone_chat_offer(
    chat_service: StandaloneChatService = Provide[
        ServiceContainer.standalone_chat_service
    ],
) -> Any:
    """What a new chat offers to pick before its first Send: the models and
    the efforts, in their menus' order, and the default of each, the brain's
    as deployed, for both kinds of chat.

    Returns:
        200: The two lists and their defaults
        401: No one is signed in
        403: The caller lacks the editor role
    """
    offer = chat_service.offer()
    return StandaloneChatOfferSchema(
        models=offer.models,
        reasoning_efforts=offer.reasoning_efforts,
        default_model=offer.model,
        default_reasoning_effort=offer.reasoning_effort,
    ).model_dump(mode="json")


@standalone_chats_bp.route("/<uuid:chat_id>", methods=["GET"])
@api.validate(
    resp=SpectreeResponse(
        HTTP_200=StandaloneChatSchema,
        HTTP_401=ApiErrorResponseSchema,
        HTTP_403=ApiErrorResponseSchema,
        HTTP_404=ApiErrorResponseSchema,
    ),
)
@inject
def get_standalone_chat(
    chat_id: uuid.UUID,
    read_service: StandaloneChatReadService = Provide[
        ServiceContainer.standalone_chat_read_service
    ],
    people_service: PeopleService = Provide[ServiceContainer.people_service],
) -> Any:
    """Read the chat, as its head draws it, whoever started it.

    Returns:
        200: The chat
        401: No one is signed in
        403: The caller lacks the editor role
        404: No chat has the id
    """
    listed = read_service.chat(chat_id, people_service.find(caller()))
    return _chat(listed).model_dump(mode="json")


@standalone_chats_bp.route("/<uuid:chat_id>/messages", methods=["POST"])
@api.validate(
    json=StandaloneChatMessageRequestSchema,
    resp=SpectreeResponse(
        HTTP_201=StandaloneChatTurnSchema,
        HTTP_400=ApiErrorResponseSchema,
        HTTP_401=ApiErrorResponseSchema,
        HTTP_403=ApiErrorResponseSchema,
        HTTP_404=ApiErrorResponseSchema,
        HTTP_409=ApiErrorResponseSchema,
    ),
)
@inject
def send_standalone_chat_message(
    chat_id: uuid.UUID,
    chat_service: StandaloneChatService = Provide[
        ServiceContainer.standalone_chat_service
    ],
    people_service: PeopleService = Provide[ServiceContainer.people_service],
    db: Session = Provide[ServiceContainer.db_session],
) -> Any:
    """Send a message in the chat, as the signed-in person, whoever started
    it, the words verbatim: a turn of its open run, its send made now; or,
    once that run has closed, the first turn of its next run, which resumes
    its conversation in its environment and folder, on its model and effort,
    once its session is up.

    A send the controller fails is the turn's `error` (F125).

    Returns:
        201: The message's turn
        400: The message has no words
        401: No one is signed in
        403: The caller lacks the editor role
        404: No chat has the id
        409: The caller has not chosen a handle; a turn of the chat is in
            flight; Pilot is updating its store, for a chat in the store; or
            no controller, or no store for a chat with Pilot, is configured
    """
    words = StandaloneChatMessageRequestSchema.model_validate(request.get_json()).words
    person = people_service.require_person(caller(), "send a message")
    turn = chat_service.send(chat_id, person, words)
    return StandaloneChatTurnSchema(
        chat=chat_id, run=turn.session_id, turn=turn.seq, error=turn.error
    ).model_dump(mode="json"), 201


@standalone_chats_bp.route("/<uuid:chat_id>/stop", methods=["POST"])
@api.validate(
    resp=SpectreeResponse(
        HTTP_200=StandaloneChatSchema,
        HTTP_401=ApiErrorResponseSchema,
        HTTP_403=ApiErrorResponseSchema,
        HTTP_404=ApiErrorResponseSchema,
        HTTP_409=ApiErrorResponseSchema,
    ),
)
@inject
def stop_standalone_chat(
    chat_id: uuid.UUID,
    chat_service: StandaloneChatService = Provide[
        ServiceContainer.standalone_chat_service
    ],
    read_service: StandaloneChatReadService = Provide[
        ServiceContainer.standalone_chat_read_service
    ],
    people_service: PeopleService = Provide[ServiceContainer.people_service],
) -> Any:
    """Stop Claude's answer in the chat where it is, as the signed-in person,
    whoever sent the message: a turn running is interrupted once the request
    commits, the conversation kept and the chat left running; one stopped
    before its session came up ends unsent and stops the chat, its next
    message starting the session afresh. A controller that does not answer
    lets the turn run out.

    Returns:
        200: The chat, Claude no longer answering in it
        401: No one is signed in
        403: The caller lacks the editor role
        404: No chat has the id
        409: The caller has not chosen a handle; no turn of the chat is in
            flight, or the one in flight was stopped already
    """
    person = people_service.require_person(caller(), "stop Claude's answer")
    chat_service.stop(chat_id, person)
    return _chat(read_service.chat(chat_id, person)).model_dump(mode="json")


@standalone_chats_bp.route("/<uuid:chat_id>/environment", methods=["PUT"])
@api.validate(
    json=StandaloneChatBindRequestSchema,
    resp=SpectreeResponse(
        HTTP_200=StandaloneChatSchema,
        HTTP_400=ApiErrorResponseSchema,
        HTTP_401=ApiErrorResponseSchema,
        HTTP_403=ApiErrorResponseSchema,
        HTTP_404=ApiErrorResponseSchema,
        HTTP_409=ApiErrorResponseSchema,
        HTTP_502=ApiErrorResponseSchema,
    ),
)
@inject
def bind_standalone_chat(
    chat_id: uuid.UUID,
    chat_service: StandaloneChatService = Provide[
        ServiceContainer.standalone_chat_service
    ],
    read_service: StandaloneChatReadService = Provide[
        ServiceContainer.standalone_chat_read_service
    ],
    people_service: PeopleService = Provide[ServiceContainer.people_service],
) -> Any:
    """Bind the chat whose environment is gone to an environment of its
    repository, in its own folder, for everyone: its next message resumes it
    there. Nothing is started.

    Returns:
        200: The chat, bound to the environment picked
        400: The body is invalid
        401: No one is signed in
        403: The caller lacks the editor role
        404: No chat has the id, or the controller has no such environment
        409: The chat is a chat with Pilot, bound to none; its environment
            is not gone; it is still running; or the environment picked is
            deleting, gone, or of another repository
        502: The controller did not answer, or failed, the first touch of
            the environment
    """
    body = StandaloneChatBindRequestSchema.model_validate(request.get_json())
    chat_service.bind(chat_id, body.environment_id)
    listed = read_service.chat(chat_id, people_service.find(caller()))
    return _chat(listed).model_dump(mode="json")


@standalone_chats_bp.route("/<uuid:chat_id>/read", methods=["PUT"])
@api.validate(
    resp=SpectreeResponse(
        HTTP_200=StandaloneChatReadSchema,
        HTTP_401=ApiErrorResponseSchema,
        HTTP_403=ApiErrorResponseSchema,
        HTTP_404=ApiErrorResponseSchema,
        HTTP_409=ApiErrorResponseSchema,
    ),
)
@inject
def read_standalone_chat(
    chat_id: uuid.UUID,
    read_service: StandaloneChatReadService = Provide[
        ServiceContainer.standalone_chat_read_service
    ],
    people_service: PeopleService = Provide[ServiceContainer.people_service],
) -> Any:
    """Say the signed-in person has seen the chat to its end now, on
    whichever device: their read mark in it, one per person and chat. Their
    other devices hear of it at once, as `standalone_chat_changed`, `read`,
    to their own connections alone.

    Returns:
        200: The caller's read mark in the chat
        401: No one is signed in
        403: The caller lacks the editor role
        404: No chat has the id
        409: The caller has not chosen a handle
    """
    person = people_service.require_person(caller(), "mark the chat read")
    mark = read_service.read(chat_id, person)
    return StandaloneChatReadSchema(
        read_at=mark.read_at, unread=mark.unread
    ).model_dump(mode="json")


@standalone_chats_bp.route("/<uuid:chat_id>/records", methods=["GET"])
@api.validate(
    query=StandaloneChatRecordsQuerySchema,
    resp=SpectreeResponse(
        HTTP_200=StandaloneChatRecordPageSchema,
        HTTP_400=ApiErrorResponseSchema,
        HTTP_401=ApiErrorResponseSchema,
        HTTP_403=ApiErrorResponseSchema,
        HTTP_404=ApiErrorResponseSchema,
    ),
)
@inject
def get_standalone_chat_records(
    chat_id: uuid.UUID,
    read_service: StandaloneChatReadService = Provide[
        ServiceContainer.standalone_chat_read_service
    ],
) -> Any:
    """A page of the chat's records after a position, a run and a record
    number in it, across its runs in order, each record in a Session's
    record shape with its run; and every run of the chat. A `send` record's
    `message` is the person's words alone, never the sender's line or a
    brief Pilot put before them.

    Returns:
        200: The page, and whether records after it were there
        400: The query is invalid
        401: No one is signed in
        403: The caller lacks the editor role
        404: No chat has the id, or no run of it has the position's
    """
    query = StandaloneChatRecordsQuerySchema.model_validate(request.args.to_dict())
    page = read_service.transcript(chat_id, query.run, query.after, query.limit)
    return StandaloneChatRecordPageSchema(
        runs=[
            StandaloneChatRunSchema(
                id=run.id,
                opened_at=run.opened_at,
                closed_at=run.closed_at,
                resumes=run.resumes,
            )
            for run in page.runs
        ],
        records=[
            StandaloneChatRecordSchema(run=run_id, record=to_record_schema(stored))
            for run_id, stored in page.records
        ],
        more=page.more,
    ).model_dump(mode="json")


@standalone_chats_bp.route("/<uuid:chat_id>/stream", methods=["POST"])
@api.validate(
    json=SessionStreamViewSchema,
    resp=SpectreeResponse(
        HTTP_204=None,
        HTTP_400=ApiErrorResponseSchema,
        HTTP_403=ApiErrorResponseSchema,
        HTTP_404=ApiErrorResponseSchema,
        HTTP_409=ApiErrorResponseSchema,
    ),
)
@inject
def subscribe_standalone_chat_stream(
    chat_id: uuid.UUID,
    read_service: StandaloneChatReadService = Provide[
        ServiceContainer.standalone_chat_read_service
    ],
    streams: StandaloneChatStreams = Provide[ServiceContainer.standalone_chat_streams],
    db: Session = Provide[ServiceContainer.db_session],
) -> tuple[str, int]:
    """Open a view of the chat's live frames on the caller's SSE connection,
    across its runs: its latest run's and its runs' with a turn in flight
    from now on, then each new run's, with no reload. They travel as every
    Session's frames do, `session` naming the run. What came before, a view
    reads by the records route; it reads on from its position again when it
    hears of a new run, `made` or `turn_began`, and a record it gets both
    ways is the same run and `seq`.

    Returns:
        204: The connection receives the frames written from now on
        403: The connection is another user's
        404: No chat has the id
        409: This process holds no connection under `request_id`
    """
    body = SessionStreamViewSchema.model_validate(request.get_json())
    read_service.require(chat_id)
    streams.subscribe(db, chat_id, body.request_id, body.view, _caller_subject())
    return "", 204


@standalone_chats_bp.route("/<uuid:chat_id>/stream", methods=["DELETE"])
@api.validate(
    json=SessionStreamViewSchema,
    resp=SpectreeResponse(
        HTTP_204=None,
        HTTP_400=ApiErrorResponseSchema,
        HTTP_403=ApiErrorResponseSchema,
    ),
)
@inject
def unsubscribe_standalone_chat_stream(
    chat_id: uuid.UUID,
    streams: StandaloneChatStreams = Provide[ServiceContainer.standalone_chat_streams],
) -> tuple[str, int]:
    """Close a view of the chat; the connection's other views stay.
    Idempotent.

    Returns:
        204: The view is gone
        403: The connection is another user's
    """
    body = SessionStreamViewSchema.model_validate(request.get_json())
    streams.unsubscribe(chat_id, body.request_id, body.view, _caller_subject())
    return "", 204


def _chat(listed: ListedChat) -> StandaloneChatSchema:
    chat = listed.chat
    environment = listed.environment
    return StandaloneChatSchema(
        id=chat.id,
        kind=chat.kind_code,
        title=chat.title,
        running=listed.running,
        answering=listed.answering,
        unread=listed.unread,
        people=[_member(person) for person in listed.people],
        environment=None
        if environment is None
        else StandaloneChatEnvironmentSchema(
            id=environment.id,
            name=environment.name,
            repo=environment.repo,
            gone=environment.gone,
        ),
        cwd=chat.cwd,
        model=chat.model_code,
        reasoning_effort=chat.reasoning_effort_code,
        last_message_at=chat.last_message_at,
    )


def _member(person: User) -> MemberSchema:
    # A chat's people are persons (DB 677), and a person's row has a slot
    # (`ck_users_person`).
    assert person.avatar_slot is not None
    return MemberSchema(
        handle=person.handle,
        name=person.name,
        initials=initials(person.name),
        avatar_slot=person.avatar_slot,
    )
