"""What a session outside Pilot asks about its conversations with Pilot
(F150.10, F150.11), whichever of the API's addresses the call came to: one
opened with its first message, its next message, its interrupt and its end,
and where it stands, Pilot's reply and the list read. Each answers at once, a
turn in flight or not.

A conversation answers to the service and the environment that opened it
(`ConversationReadService`): a call about another's is answered as for an id
that never was, and changes nothing of it.
"""

import uuid
from collections.abc import Callable
from dataclasses import dataclass

from app.exceptions import ValidationException
from app.models import Turn, User
from app.services.conversation_read_service import (
    ConversationReadService,
    ListedConversation,
    Reply,
)
from app.services.conversation_service import ConversationService
from app.services.project_service import ProjectService


@dataclass(frozen=True)
class CallingSession:
    """The session that a call comes from, as the call has it."""

    service_user: Callable[[str], User]
    """The User that stands for the service that calls. It is asked with what
    the call is to do, and refuses a caller for whom there is none in words
    that say so."""
    environment_id: str | None
    """Its environment's; none where the call names none."""
    name: str | None
    """Its name there; none where the call names none."""


class ConversationCallService:
    """Every method raises what `CallingSession.service_user` does, and those
    about one conversation a RecordNotFoundException where no conversation has
    the id or another caller opened it."""

    def __init__(
        self,
        project_service: ProjectService,
        conversation_service: ConversationService,
        conversation_read_service: ConversationReadService,
    ) -> None:
        self.project_service = project_service
        self.conversation_service = conversation_service
        self.reads = conversation_read_service

    def open(
        self, calling: CallingSession, address: str, words: str
    ) -> ListedConversation:
        """A conversation about the project at `address`, opened with `words`
        (`ConversationService.open`), its first turn in flight.

        Raises:
            ValidationException: the call names no environment.
            RecordNotFoundException: no project is at the address.
            InvalidOperationException: the project is a draft or archived;
                Pilot is updating its store; or no controller or store
                environment is configured.
        """
        operation = "open a conversation with Pilot"
        user = calling.service_user(operation)
        environment_id = calling.environment_id
        if environment_id is None:
            raise ValidationException(
                f"Cannot {operation} because the call names no environment, and a"
                " conversation is its calling environment's"
            )
        project = self.project_service.at_address(address)
        turn = self.conversation_service.open(
            project.id, user, environment_id, calling.name, words
        )
        return self.reads.owned(turn.session_id, user, environment_id)

    def opened(
        self, calling: CallingSession, address: str | None
    ) -> list[ListedConversation]:
        """The conversations that the calling environment opened, whatever
        session there opened each, open and closed, in the order they opened;
        those about the project at `address` alone where one is given. A call
        that names no environment has none.

        Raises:
            RecordNotFoundException: no project is at the address.
        """
        user = calling.service_user("list the conversations with Pilot")
        project_id = (
            None if address is None else self.project_service.at_address(address).id
        )
        return self.reads.opened(user, calling.environment_id, project_id)

    def one(
        self, calling: CallingSession, conversation_id: uuid.UUID
    ) -> ListedConversation:
        """Where the conversation stands."""
        user = calling.service_user(
            f"read the conversation {conversation_id} with Pilot"
        )
        return self.reads.owned(conversation_id, user, calling.environment_id)

    def send(
        self, calling: CallingSession, conversation_id: uuid.UUID, words: str
    ) -> Turn:
        """The next message of the conversation, sent (`ConversationService.send`):
        its Turn, which has its `error` where the send failed.

        Raises:
            InvalidOperationException: the conversation is closed, or its
                project archived; Pilot is updating its store; a turn of it is
                in flight; or no controller or store environment is configured.
        """
        user = calling.service_user(
            f"send a message to Pilot in the conversation {conversation_id}"
        )
        self.reads.owned(conversation_id, user, calling.environment_id)
        return self.conversation_service.send(conversation_id, user, words)

    def reply(self, calling: CallingSession, conversation_id: uuid.UUID) -> Reply:
        """Pilot's reply to the latest message of the conversation, as it
        stands."""
        user = calling.service_user(
            f"read Pilot's reply in the conversation {conversation_id}"
        )
        return self.reads.reply(conversation_id, user, calling.environment_id)

    def interrupt(
        self, calling: CallingSession, conversation_id: uuid.UUID
    ) -> ListedConversation:
        """The conversation, its turn in flight stopped and itself kept open
        (`ConversationService.interrupt`)."""
        user = calling.service_user(
            f"interrupt the conversation {conversation_id} with Pilot"
        )
        self.reads.owned(conversation_id, user, calling.environment_id)
        self.conversation_service.interrupt(conversation_id, user)
        return self.reads.owned(conversation_id, user, calling.environment_id)

    def end(
        self, calling: CallingSession, conversation_id: uuid.UUID
    ) -> ListedConversation:
        """The conversation, closed, a turn of it in flight stopped first
        (`ConversationService.end`)."""
        user = calling.service_user(
            f"end the conversation {conversation_id} with Pilot"
        )
        self.reads.owned(conversation_id, user, calling.environment_id)
        self.conversation_service.end(conversation_id, user)
        return self.reads.owned(conversation_id, user, calling.environment_id)
