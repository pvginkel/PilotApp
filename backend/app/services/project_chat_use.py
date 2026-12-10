"""The use of a project's chat and of a draft's definition chat, Sessions of
Session Kind `chat` (design 7 decision 2; F130; DB 229).

Its start is held for the store's update and the controller, never for its
project's pause (F141.4), a usage halt, the slot or the queue, and takes the
store, its Turn written by its caller (`ChatService`). Its create is boxed
to its project's folder, with Pilot's store surface, which a finished
project's goes without (F5.5). Its turns hold no Block.
"""

from sqlalchemy.orm import Session

from app.models import Session as AgentSession
from app.schemas.timeline import HeldReason
from app.services.project_uses import project_scope
from app.services.session_use import Scope, SessionUse
from app.services.start_gate import CHAT_KIND


class ProjectChatUse(SessionUse):
    """A project's chat, and a draft's definition chat."""

    kind = CHAT_KIND
    gate = frozenset({HeldReason.STORE_UPDATE, HeldReason.CONTROLLER_UNREACHABLE})
    in_store = True

    def scope(self, db: Session, session: AgentSession) -> Scope:
        """Its project's box (`project_scope`)."""
        return project_scope(db, session)
