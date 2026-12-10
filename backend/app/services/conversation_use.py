"""The use of a Conversation, a session outside Pilot's with Pilot, Sessions
of Session Kind `conversation` (design 7 decision 2; DB decision 77; DB 335).

Its start is held as a project's chat's is: for the store's update and the
controller, never for its project's pause, a usage halt, the slot or the
queue, and takes the store, its Turn written by its caller
(`ConversationService`). Its create is boxed to its project's folder, with
Pilot's store surface, which a finished project's goes without (F5.5). Its
turns hold no Block.
"""

from sqlalchemy.orm import Session

from app.models import Session as AgentSession
from app.schemas.timeline import HeldReason
from app.services.project_uses import project_scope
from app.services.session_use import Scope, SessionUse
from app.services.start_gate import CONVERSATION_KIND


class ConversationUse(SessionUse):
    """A Conversation with Pilot."""

    kind = CONVERSATION_KIND
    gate = frozenset({HeldReason.STORE_UPDATE, HeldReason.CONTROLLER_UNREACHABLE})
    in_store = True

    def scope(self, db: Session, session: AgentSession) -> Scope:
        """Its project's box (`project_scope`)."""
        return project_scope(db, session)
