"""The conversations with Pilot about a project, for a service. Each answers the service
and the environment that opened it, by the call's `X-Pilot-Environment` header, and nobody
else: to any other caller it is one that isn't there. The record names the service as who
wrote in it, so one that no User stands for has none of these calls."""

import uuid
from typing import Any

from dependency_injector.wiring import Provide, inject
from flask import Blueprint
from pilot_projects_client.conversations import (
    ConversationSchema,
    ConversationsQuerySchema,
    ConversationsSchema,
    ReplySchema,
    SendMessageSchema,
    SentMessageSchema,
    StartConversationSchema,
)
from spectree import Response as SpectreeResponse

from app.api.calling_session import calling_session
from app.schemas.common import ApiErrorResponseSchema
from app.services.container import ServiceContainer
from app.services.conversation_call_service import (
    CallingSession,
    ConversationCallService,
)
from app.services.conversation_read_service import ListedConversation
from app.services.people_service import PeopleService
from app.utils.spectree_config import external_api

conversations_bp = Blueprint("conversations", __name__)

_CONVERSATIONS = "/pilot-conversations"
_CONVERSATION = f"{_CONVERSATIONS}/<uuid:conversation_id>"


def _answers(status: int, shape: type) -> SpectreeResponse:
    """A good answer in its shape, and what each of these calls can be refused with."""
    refusals = {
        f"HTTP_{refusal}": ApiErrorResponseSchema
        for refusal in (400, 401, 403, 404, 409, 503)
    }
    return SpectreeResponse(**{f"HTTP_{status}": shape}, **refusals)


@inject
def _calling(
    people_service: PeopleService = Provide[ServiceContainer.people_service],
) -> CallingSession:
    return calling_session(people_service.require_calling_service)


def _conversation_schema(listed: ListedConversation) -> ConversationSchema:
    conversation = listed.conversation
    return ConversationSchema(
        id=conversation.id,
        link=listed.link,
        project_id=conversation.project_id,
        environment=conversation.caller_environment_id,
        session=conversation.caller_session,
        opened_at=listed.opened_at,
        closed_at=conversation.closed_at,
        close_cause=conversation.close_cause_code,
        turns=listed.turns,
        running=listed.in_flight,
    )


@conversations_bp.route(_CONVERSATIONS, methods=["POST"])
@external_api.validate(resp=_answers(201, ConversationSchema))
@inject
def start_conversation(
    json: StartConversationSchema,
    conversation_call_service: ConversationCallService = Provide[
        ServiceContainer.conversation_call_service
    ],
) -> Any:
    """Start a conversation with Pilot about a project, with its first message.

    The answer is there at once, with the first turn under way. The conversation is that
    of the environment which the call names, and a call that names none is refused with a
    `400`. A draft and an archived project take none. Each call starts one, one with the
    same words as the last too.
    """
    opened = conversation_call_service.open(_calling(), json.project, json.message)
    return _conversation_schema(opened), 201


@conversations_bp.route(_CONVERSATIONS, methods=["GET"])
@external_api.validate(resp=_answers(200, ConversationsSchema))
@inject
def list_conversations(
    query: ConversationsQuerySchema,
    conversation_call_service: ConversationCallService = Provide[
        ServiceContainer.conversation_call_service
    ],
) -> Any:
    """List the conversations that the calling environment opened, whichever session of it
    did, open and closed: those about one project, or about any.

    The list is whole. A call that names no environment has none.
    """
    opened = conversation_call_service.opened(_calling(), query.project)
    return ConversationsSchema(conversations=list(map(_conversation_schema, opened)))


@conversations_bp.route(_CONVERSATION, methods=["GET"])
@external_api.validate(resp=_answers(200, ConversationSchema))
@inject
def get_conversation(
    conversation_id: uuid.UUID,
    conversation_call_service: ConversationCallService = Provide[
        ServiceContainer.conversation_call_service
    ],
) -> Any:
    """Read where a conversation stands: open or closed, how many turns it has, and
    whether one is under way."""
    return _conversation_schema(
        conversation_call_service.one(_calling(), conversation_id)
    )


@conversations_bp.route(f"{_CONVERSATION}/messages", methods=["POST"])
@external_api.validate(resp=_answers(201, SentMessageSchema))
@inject
def send_message(
    conversation_id: uuid.UUID,
    json: SendMessageSchema,
    conversation_call_service: ConversationCallService = Provide[
        ServiceContainer.conversation_call_service
    ],
) -> Any:
    """Send Pilot the next message in a conversation.

    The answer is there as soon as the message is sent. One whose send failed is in the
    conversation all the same, so that is a `201` too, with the error in it. A closed
    conversation, and one with a turn under way, take no message.
    """
    turn = conversation_call_service.send(_calling(), conversation_id, json.message)
    return SentMessageSchema(
        conversation=turn.session_id, turn=turn.seq, error=turn.error
    ), 201


@conversations_bp.route(f"{_CONVERSATION}/response", methods=["GET"])
@external_api.validate(resp=_answers(200, ReplySchema))
@inject
def get_response(
    conversation_id: uuid.UUID,
    conversation_call_service: ConversationCallService = Provide[
        ServiceContainer.conversation_call_service
    ],
) -> Any:
    """Read what Pilot said to the last message of a conversation.

    It is answered at once, with the text so far while the turn runs. So whoever waits for
    the whole reply asks again. A closed conversation answers its last one.
    """
    reply = conversation_call_service.reply(_calling(), conversation_id)
    return ReplySchema(turn=reply.turn, state=reply.state, text=reply.text)


@conversations_bp.route(f"{_CONVERSATION}/interrupt", methods=["POST"])
@external_api.validate(resp=_answers(200, ConversationSchema))
@inject
def interrupt_conversation(
    conversation_id: uuid.UUID,
    conversation_call_service: ConversationCallService = Provide[
        ServiceContainer.conversation_call_service
    ],
) -> Any:
    """Stop the turn of a conversation that is under way, and keep the conversation for
    the next message.

    A turn that runs is still under way in the answer, until it has ended. Where there is
    no turn to stop, nothing changes.
    """
    return _conversation_schema(
        conversation_call_service.interrupt(_calling(), conversation_id)
    )


@conversations_bp.route(f"{_CONVERSATION}/end", methods=["POST"])
@external_api.validate(resp=_answers(200, ConversationSchema))
@inject
def end_conversation(
    conversation_id: uuid.UUID,
    conversation_call_service: ConversationCallService = Provide[
        ServiceContainer.conversation_call_service
    ],
) -> Any:
    """Close a conversation, a turn of it that is under way stopped first. One that is
    closed already stays as it was closed."""
    return _conversation_schema(
        conversation_call_service.end(_calling(), conversation_id)
    )
