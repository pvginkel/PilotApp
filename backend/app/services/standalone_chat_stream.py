"""A chat's live frames across its runs (F182.10; design 7 §3; DB decision
93's planning, 8): a view of a chat on a browser's SSE connection follows the
chat into each new run, with no reload.

A chat's view is a view of its runs' Sessions on the hub
(`SessionStreamService`), under a key of the chat's own, so that its frames
travel as every Session's do: the SSE event `session`, its `session` the
run's id, a record's position being its run and its `seq`. The view takes the
chat's latest run and every run of it with a Turn in flight when it opens,
and each run made while it is open once the transaction that made it commits
(`follow`), before the browsers hear of the turn that run began. A browser
reads what came before by REST, the chat's records from its position, again
when it hears of a new run, and a record it gets both ways is the same run
and `seq`.

Only the process that holds a connection delivers to it, so each process
keeps its own connections' chat views. A connection that goes, or is
replaced, drops them. A view's close and a follow of a new run exclude each
other: the close drops the view and reads its runs in one step, and a follow
that took the run before it looks again once it has subscribed, leaving the
run's hub where the view went meanwhile, so that a closed view follows
nothing.
"""

import logging
import threading
import uuid
from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.exceptions import StreamNotConnectedException
from app.models import Session as AgentSession
from app.models import StandaloneChatRun, Turn
from app.services.session_stream_service import SessionStreamService
from app.services.sse_connection_manager import SSEConnectionManager

logger = logging.getLogger(__name__)


def _key(chat_id: uuid.UUID, view: str) -> str:
    """The key a chat's view has on its runs' hubs, apart from a view of a
    run's Session itself."""
    return f"standalone-chat:{chat_id}:{view}"


@dataclass
class _Chat:
    """One chat's views on this process's connections, each with the subject
    that opened it, and the runs they took."""

    views: dict[tuple[str, str], str | None] = field(default_factory=dict)
    runs: set[uuid.UUID] = field(default_factory=set)


class StandaloneChatStreams:
    """The chat views of this process's connections."""

    def __init__(
        self,
        session_stream_service: SessionStreamService,
        sse_connection_manager: SSEConnectionManager,
    ) -> None:
        """Drop a connection's chat views when it goes, or is replaced.

        Args:
            session_stream_service: The hubs a chat's views are views on
            sse_connection_manager: The browsers' connections
        """
        self._streams = session_stream_service
        self._lock = threading.Lock()
        self._chats: dict[uuid.UUID, _Chat] = {}
        sse_connection_manager.register_on_connect(self._drop_connection)
        sse_connection_manager.register_on_disconnect(self._drop_connection)

    def subscribe(
        self,
        db: Session,
        chat_id: uuid.UUID,
        request_id: str,
        view: str,
        subject: str | None,
    ) -> None:
        """Add the view of the chat, which exists, on the caller's
        connection: each run made from now on (`follow`), then the chat's
        latest run and every run of it with a Turn in flight, read on `db`.

        Args:
            subject: The caller's subject

        Raises:
            StreamNotConnectedException: This process holds no connection under
                `request_id`
            AuthorizationException: The connection is another user's (SSE-6)
        """
        self._streams.check_connection(request_id, subject)
        with self._lock:
            self._chats.setdefault(chat_id, _Chat()).views[(request_id, view)] = subject
        # A chat is made with its first run (DB 671).
        latest = db.scalars(
            select(StandaloneChatRun.id)
            .join(AgentSession, AgentSession.id == StandaloneChatRun.id)
            .where(StandaloneChatRun.standalone_chat_id == chat_id)
            .order_by(AgentSession.created_at.desc(), AgentSession.id.desc())
            .limit(1)
        ).one()
        in_flight = db.scalars(
            select(Turn.session_id)
            .join(StandaloneChatRun, StandaloneChatRun.id == Turn.session_id)
            .where(
                StandaloneChatRun.standalone_chat_id == chat_id,
                Turn.ended_at.is_(None),
            )
        ).all()
        try:
            for run_id in {latest, *in_flight}:
                self._take(chat_id, run_id, request_id, view, subject)
        except StreamNotConnectedException:
            self._forget(chat_id, request_id, view)
            raise

    def unsubscribe(
        self, chat_id: uuid.UUID, request_id: str, view: str, subject: str | None
    ) -> None:
        """Drop the view of the chat, its runs read as it goes: the
        connection leaves each of its runs' channels where it holds no other
        view of the run. Idempotent.

        Args:
            subject: The caller's subject

        Raises:
            AuthorizationException: The connection is another user's (SSE-6)
        """
        self._streams.check_owner(request_id, subject)
        for run_id in self._forget(chat_id, request_id, view):
            self._streams.unsubscribe(run_id, request_id, _key(chat_id, view), subject)

    def follow(self, chat_id: uuid.UUID, run_id: uuid.UUID) -> None:
        """Every open view of the chat takes its run `run_id`, made by a
        transaction that has committed; a view whose connection went
        meanwhile goes with it."""
        with self._lock:
            chat = self._chats.get(chat_id)
            views = {} if chat is None else dict(chat.views)
        for (request_id, view), subject in views.items():
            try:
                self._take(chat_id, run_id, request_id, view, subject)
            except StreamNotConnectedException:
                logger.info("Chat %s's view on %s went", chat_id, request_id)
                self._forget(chat_id, request_id, view)

    def _take(
        self,
        chat_id: uuid.UUID,
        run_id: uuid.UUID,
        request_id: str,
        view: str,
        subject: str | None,
    ) -> None:
        """The view takes the run, a view of its Session on its hub, while
        it is open: its connection may go meanwhile, and the view may close
        between the two. A close that read the view's runs before the hub's
        subscribe has left it there, so the hub's view is let go again once
        the view is found gone; one still open keeps the run among its
        chat's, which its close reads."""
        with self._lock:
            if not self._takes(chat_id, run_id, request_id, view):
                return
        self._streams.subscribe(run_id, request_id, _key(chat_id, view), subject)
        with self._lock:
            kept = self._takes(chat_id, run_id, request_id, view)
        if not kept:
            self._streams.unsubscribe(run_id, request_id, _key(chat_id, view), subject)

    def _takes(
        self, chat_id: uuid.UUID, run_id: uuid.UUID, request_id: str, view: str
    ) -> bool:
        """Whether the view is open, the run then among its chat's. Under the
        lock."""
        chat = self._chats.get(chat_id)
        if chat is None or (request_id, view) not in chat.views:
            return False
        chat.runs.add(run_id)
        return True

    def _forget(
        self, chat_id: uuid.UUID, request_id: str, view: str
    ) -> set[uuid.UUID]:
        """Drop the view; the runs its chat's views took, as they stood
        then."""
        with self._lock:
            chat = self._chats.get(chat_id)
            if chat is None:
                return set()
            chat.views.pop((request_id, view), None)
            if not chat.views:
                del self._chats[chat_id]
            return set(chat.runs)

    def _drop_connection(self, request_id: str) -> None:
        with self._lock:
            for chat_id in list(self._chats):
                chat = self._chats[chat_id]
                for key in [key for key in chat.views if key[0] == request_id]:
                    del chat.views[key]
                if not chat.views:
                    del self._chats[chat_id]
