"""A chat's title as KubeCoder reports it (DB 681; F179.6, F182.6).

From its first Send a chat is titled with its first message's words, as
KubeCoder titles a prompt (`prompt_title`). Once its first run's first Turn
has ended with no `error`, each turn's end of its runs has the title read
that KubeCoder's worker derives for the run's controller session, in Claude
Code's own order: on a loop of its own, `chat-title:<chat id>`, once the end
commits, so that no read holds a turn's end on the controller. The read
takes the chat's latest run's controller session while its name still holds
the run's conversation (`ControllerSessions.get_session_holding`).

KubeCoder reports a title as a string alone, never its source, so Pilot tells
what it is from what it holds itself. The session's name, the worker's
fallback where nothing resolves, keeps the title shown. A message Pilot sent
in the chat, whole, as the worker takes the last prompt, or cut as it titles a
prompt, is a prompt; so is one that opens with a slash command, a Pilot
chat's brief, as Claude Code records it: the command, a space and the rest,
whole or so cut. The title is then the words of the person who sent it, by
the prompt rule, never the sender's line or a Pilot chat's brief before them,
and a message of the server's own keeps the title shown. So does the command
a message opens with, which the worker takes for a slash command's prompt: a
Pilot chat's brief's `/chat` (F179.6). Anything else, a title set or
generated or a summary, is the title as it reads. A read that fails keeps the
title shown. A title changed is told as Chat's event.
"""

import logging
import uuid
from dataclasses import dataclass
from functools import partial
from typing import TYPE_CHECKING

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core_exceptions import ExternalServiceException
from app.database import scoped_session
from app.models import Session as AgentSession
from app.models import StandaloneChatRun, Turn
from app.services.controller_sessions import ControllerSessions
from app.services.standalone_chat_service import prompt_title
from app.services.standalone_chat_use import chat_changed, lock_chat
from app.services.supervisor import LoopHandle, Supervisor

if TYPE_CHECKING:
    from app.services.container import ServiceContainer

logger = logging.getLogger(__name__)

TITLE_JOB = "chat-title"


@dataclass(frozen=True)
class TitledSession:
    """The controller session whose title a chat takes."""

    env_id: str
    name: str
    conversation_id: str | None


class StandaloneChatTitles:
    """Reads a chat's title from KubeCoder at its turns' ends."""

    def __init__(self, container: "ServiceContainer", supervisor: Supervisor) -> None:
        """Register the read's job, its loops started by `ask`.

        Args:
            container: Gives the client and the bus
            supervisor: Runs the read's loops
        """
        self._container = container
        self._supervisor = supervisor
        supervisor.register_job(TITLE_JOB, needs_controller=True)

    def ask(self, chat_id: uuid.UUID) -> None:
        """Read the chat's title on a loop of its own; a call while that loop
        runs has it read once more."""
        self._supervisor.start_loop(
            TITLE_JOB, partial(self.read, chat_id), key=str(chat_id), again=True
        )

    def read(self, chat_id: uuid.UUID, handle: LoopHandle) -> None:
        """The read's run: the title KubeCoder reports for the chat's latest
        run's controller session, the chat's once its first Turn has ended
        with no `error` (`titled_session`), as Pilot tells it from what it
        holds (`reported_title`), written under the chat's row and told
        where it changed. A read that fails, the controller's outage among
        them, keeps the title shown."""
        with scoped_session(self._container) as db:
            titled = titled_session(db, chat_id)
        if titled is None:
            return
        try:
            snapshot = self._client().get_session_holding(
                titled.env_id, titled.name, titled.conversation_id
            )
        except ExternalServiceException as error:
            logger.info("Chat %s keeps its title, unread: %s", chat_id, error)
            return
        with scoped_session(self._container) as db:
            chat = lock_chat(db, chat_id)
            # A chat is never deleted.
            assert chat is not None
            title = reported_title(db, chat_id, titled.name, snapshot.title)
            if title is None or title == chat.title:
                return
            chat.title = title
            chat_changed(self._container, chat_id, "titled", run_id=None)
            logger.info("Chat %s titled from its session %s", chat_id, titled.name)

    def _client(self) -> ControllerSessions:
        client: ControllerSessions = self._container.controller_sessions()
        return client


def titled_session(db: Session, chat_id: uuid.UUID) -> TitledSession | None:
    """The controller session of the chat's latest run, whose title the chat
    takes; None while the chat's first Turn has not ended with no `error`
    (DB 681), and while its latest run has no controller session."""
    first = db.scalars(
        select(Turn)
        .join(StandaloneChatRun, StandaloneChatRun.id == Turn.session_id)
        .where(StandaloneChatRun.standalone_chat_id == chat_id)
        .order_by(Turn.id)
        .limit(1)
    ).one()
    if first.ended_at is None or first.error is not None:
        return None
    latest = db.scalars(
        select(AgentSession)
        .join(StandaloneChatRun, StandaloneChatRun.id == AgentSession.id)
        .where(StandaloneChatRun.standalone_chat_id == chat_id)
        .order_by(AgentSession.created_at.desc(), AgentSession.id.desc())
        .limit(1)
    ).one()
    if latest.controller_session is None:
        return None
    # A controller session is created in its Session's Environment.
    assert latest.environment_id is not None
    return TitledSession(
        latest.environment_id, latest.controller_session, latest.conversation_id
    )


def reported_title(
    db: Session, chat_id: uuid.UUID, name: str, reported: str
) -> str | None:
    """The chat's title from the one KubeCoder `reported` for its controller
    session `name`: None to keep the title shown, for the name, for a message
    of the server's own and for the command a message sent in the chat opens
    with, as KubeCoder titles a slash command, a Pilot chat's brief's; for a
    message sent in the chat as KubeCoder reports a prompt (`_as_reported`),
    its person's words by the prompt rule, the latest such message first;
    else `reported` as it reads."""
    if reported == name:
        return None
    sent = db.execute(
        select(Turn.message, Turn.words)
        .join(StandaloneChatRun, StandaloneChatRun.id == Turn.session_id)
        .where(StandaloneChatRun.standalone_chat_id == chat_id)
        .order_by(Turn.id.desc())
    )
    for message, words in sent:
        if reported in _as_reported(message):
            return None if words is None else prompt_title(words)
        if reported.startswith("/") and message.startswith(f"{reported}\n"):
            # The command a brief opens with, a Pilot chat's `/chat`.
            return None
    return reported


def _as_reported(message: str) -> set[str]:
    """What KubeCoder may report for `message` sent as a prompt: the message
    whole, as the worker takes the last prompt, or as it titles a prompt
    (`prompt_title`); for one that opens with a slash command, a Pilot chat's
    brief, also as Claude Code records the command, its name, a space and the
    rest trimmed, whole or so titled."""
    forms = {message}
    if message.startswith("/"):
        command = message.split(maxsplit=1)
        if len(command) == 2:
            forms.add(f"{command[0]} {command[1].strip()}")
    return forms | {prompt_title(form) for form in forms}
