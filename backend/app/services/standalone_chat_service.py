"""A person's message in Chat: a chat's first Send, which makes it, and each
later message; and a person's Stop (DB decision 93, assertions 671 to 678,
681, 682; F179.5, F180.1, F180.3, F182.3, F182.11).

The first Send makes a chat in an environment in one transaction: the
Standalone Chat, bound to the environment and the folder the pick yielded,
on the model and the effort picked, the brain's where none was
(`BRAIN_MODEL`, `BRAIN_REASONING_EFFORT`); its first run; the run's Session,
of Session Kind `standalone`, on no project, in that environment and folder,
on that model and effort; and its first Turn, which starts the Session
through the gate (`SessionStartService.start_brain`). A model or an effort
off the two lists is refused, and a Send refused writes none of the four. The
chat is titled with the first message's words as KubeCoder titles a prompt:
its lines joined, cut at 200 characters with "…" (DB 681).

A later message is taken under the chat's row's lock, held to the commit, so
of two that meet the first is taken (DB 678): to the chat's open run, through
the relay's send (`RelayService.send`), which resumes a controller session
that is gone; or, once that run has closed, as the first Turn of the chat's
next run, whose Session takes a copy of the chat's folder, model, effort and
conversation (DB 673), resuming the conversation where the chat has one and
starting afresh where it has none. A message while a turn of the chat is in
flight, its start held or under way among them, is refused, "a turn is in
flight", with nothing written or held.

A Turn's message is the person's words, after the line `The message, from
<handle>:` where it is the chat's first message with an author or its author
is not the previous one's, across its runs; the line names no standing, and
the message quotes nothing (DB 677). Every message moves the chat's
`last_message_at` (DB 682). What the browsers are told is Chat's own
(`standalone_chat_use.chat_changed`).

Anyone's Stop ends the chat's turn in flight where it is, whoever sent its
message, under the chat's row's lock, as a project chat's Stop ends it
(`SessionStartService.stop_chat`): a turn running is interrupted once the
Stop commits, a controller that does not answer letting it run out, and the
run stays open, its conversation kept. A Stop before the run's Session came
up, while its start is held, its environment starts or its controller
session is being created, ends the turn unsent and closes the run at that
Turn's end (DB 675), the environment's start carrying on; the chat's next
message starts its next run. A Stop that finds no turn in flight is refused,
changing nothing.

The close timer may close the open run while a message or a Stop waits on its
Session's lock, taking no chat's row: a run found closed under that lock is
none open.
"""

import uuid
from datetime import UTC, datetime
from enum import StrEnum
from typing import TYPE_CHECKING

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.exceptions import InvalidOperationException, RecordNotFoundException
from app.models import Session as AgentSession
from app.models import StandaloneChat, StandaloneChatRun, Turn, User
from app.models.reference import (
    ModelFamily,
    ReasoningEffort,
    RecordKind,
    SessionState,
    StandaloneChatKind,
    TurnCause,
)
from app.services.controller_client import ControllerProblem, ControllerProblemType
from app.services.environment_service import EnvironmentService
from app.services.pilot_server import unheld_token_hash
from app.services.relay_service import RelayService, Words
from app.services.session_record_service import SessionRecordService
from app.services.session_start_service import SessionStartService
from app.services.standalone_chat_use import (
    STANDALONE_KIND,
    chat_changed,
    close_run,
    lock_chat,
)

if TYPE_CHECKING:
    from app.services.container import ServiceContainer

SEND = "send a message"
"""The operation a refused message names."""

IN_FLIGHT = "a turn is in flight"
"""Why a message is refused while a turn of its chat is in flight (F182.11)."""

STOP = "stop Claude's answer"
"""The operation a refused Stop names."""

NOT_IN_FLIGHT = "no turn is in flight"
"""Why a Stop is refused where its chat's answer has ended (F180.1)."""

TITLE_MAX = 200
"""The UTF-16 code units of a prompt's title before it is cut, as KubeCoder
counts them."""


class StandaloneChatService:
    """Takes a person's messages in Chat."""

    def __init__(
        self,
        db: Session,
        container: "ServiceContainer",
        relay_service: RelayService,
        session_start_service: SessionStartService,
        session_record_service: SessionRecordService,
        environment_service: EnvironmentService,
        controller_configured: bool,
        brain_model: str,
        brain_reasoning_effort: str,
    ) -> None:
        """Take messages, a chat's default model and effort the brain's
        (`brain_model`, `brain_reasoning_effort`), its events told through
        `container`.

        Args:
            controller_configured: False refuses every first Send, which
                asks the controller of its environment
        """
        self.db = db
        self.container = container
        self.relay_service = relay_service
        self.session_start_service = session_start_service
        self.records = session_record_service
        self.environment_service = environment_service
        self.controller_configured = controller_configured
        self.brain_model = brain_model
        self.brain_reasoning_effort = brain_reasoning_effort

    def first_send(
        self,
        person: User,
        words: str,
        environment_id: str,
        cwd: str,
        *,
        model: str | None = None,
        reasoning_effort: str | None = None,
    ) -> Turn:
        """`person`'s first Send in Chat, `words` verbatim, in the caller's
        transaction: a chat in the environment `environment_id`, in its
        folder `cwd`, as the pick yielded them, on `model` and
        `reasoning_effort`, the brain's where None, made with its first run
        and that run's first Turn, which starts once this commits (DB 671).
        The environment's row is made from the controller's report on Pilot's
        first touch of it, before anything is written; no other controller
        call is made.

        Returns:
            The chat's first Turn, its run's Session's

        Raises:
            InvalidOperationException: The model or the effort is off its
                list; no controller is configured
            RecordNotFoundException: The controller has no such environment
            ControllerUnreachable: The controller did not answer the first
                touch of the environment
            ExternalServiceException: The controller failed otherwise
        """
        model_code = _picked(ModelFamily, model or self.brain_model, "model")
        effort_code = _picked(
            ReasoningEffort, reasoning_effort or self.brain_reasoning_effort, "effort"
        )
        if not self.controller_configured:
            raise InvalidOperationException(SEND, "no controller is configured")
        try:
            self.environment_service.ensure_environment(self.db, environment_id)
        except ControllerProblem as problem:
            if problem.problem_type is not ControllerProblemType.NOT_FOUND:
                raise
            raise RecordNotFoundException("Environment", environment_id) from problem
        now = datetime.now(UTC)
        chat = StandaloneChat(
            kind_code=StandaloneChatKind.ENVIRONMENT,
            environment_id=environment_id,
            cwd=cwd,
            model_code=model_code,
            reasoning_effort_code=effort_code,
            title=prompt_title(words),
            created_at=now,
            last_message_at=now,
        )
        self.db.add(chat)
        self.db.flush()
        turn = self._run(chat, person, words, now)
        chat_changed(self.container, chat.id, "made")
        return turn

    def send(self, chat_id: uuid.UUID, person: User, words: str) -> Turn:
        """`person`'s message to the chat, `words` verbatim, in the caller's
        transaction, under the chat's row's lock: a Turn of its open run, its
        send made now as `RelayService.send` makes it; or, with none open, the
        first Turn of its next run, which starts once this commits.

        Returns:
            The Turn; one whose send failed has its `error`

        Raises:
            RecordNotFoundException: No chat has the id
            InvalidOperationException: A turn of the chat is in flight, its
                start held or under way among them; no controller is
                configured
        """
        chat = self._lock(chat_id)
        session = self._open_run(chat)
        now = datetime.now(UTC)
        if session is None:
            turn = self._run(chat, person, words, now)
        else:
            if in_flight(session):
                raise InvalidOperationException(SEND, IN_FLIGHT)
            turn = self.relay_service.send(
                self.db,
                session.id,
                self._message(chat, person, words),
                TurnCause.PERSON,
                words=Words(person.id, words),
            )
        chat.last_message_at = turn.started_at
        chat_changed(self.container, chat.id, "turn_began")
        return turn

    def stop(self, chat_id: uuid.UUID, person: User) -> StandaloneChat:
        """`person`'s Stop of the chat's turn in flight, whoever sent its
        message, in the caller's transaction, under the chat's row's lock
        (F180.1): its run's Session `stopped` where it is
        (`SessionStartService.stop_chat`), a turn running interrupted once
        this commits and its run left open; one stopped before its Session
        came up, with no controller session, has its run closed at its
        stopped Turn's end (DB 675).

        Returns:
            The chat

        Raises:
            RecordNotFoundException: No chat has the id
            InvalidOperationException: No turn of the chat is in flight, or
                the one in flight was stopped already
        """
        chat = self._lock(chat_id)
        session = self._open_run(chat)
        if session is None or not in_flight(session):
            raise InvalidOperationException(STOP, NOT_IN_FLIGHT)
        came_up = session.controller_session is not None
        session = self.session_start_service.stop_chat(
            self.db, session.id, person, STOP
        )
        if not came_up:
            # A Stop of a start ends its Turn.
            assert session.turn_ended_at is not None
            close_run(self.container, self.db, session.id, session.turn_ended_at)
        return chat

    def _lock(self, chat_id: uuid.UUID) -> StandaloneChat:
        """The chat's row, locked (`lock_chat`).

        Raises:
            RecordNotFoundException: No chat has the id
        """
        chat = lock_chat(self.db, chat_id)
        if chat is None:
            raise RecordNotFoundException("Standalone chat", str(chat_id))
        return chat

    def _open_run(self, chat: StandaloneChat) -> AgentSession | None:
        """The Session of the chat's open run, locked after the chat's row,
        which the caller holds; None where none is open, a run the close
        timer closed while its lock was awaited among them."""
        run_id = self.db.scalar(
            select(StandaloneChatRun.id).where(
                StandaloneChatRun.standalone_chat_id == chat.id,
                StandaloneChatRun.closed_at.is_(None),
            )
        )
        if run_id is None:
            return None
        session = self.records.lock_session(run_id)
        run = self.db.get_one(StandaloneChatRun, run_id, populate_existing=True)
        return None if run.closed_at is not None else session

    def _run(
        self, chat: StandaloneChat, person: User, words: str, now: datetime
    ) -> Turn:
        """A new run of the chat, its row written or locked, started at `now`
        with `person`'s `words` as its first Turn, its `send` record in its
        place, through the gate. Its Session is in the chat's environment and
        folder, on its model and effort, resuming its conversation where it
        has one (DB 673), its token none holds until its create mints one."""
        session = AgentSession(
            environment_id=chat.environment_id,
            kind_code=STANDALONE_KIND,
            cwd=chat.cwd,
            model=chat.model_code.value,
            reasoning_effort=chat.reasoning_effort_code.value,
            conversation_id=chat.conversation_id,
            token_hash=unheld_token_hash(),
            state_code=SessionState.STARTING,
        )
        self.db.add(session)
        self.db.flush()
        self.db.add(
            StandaloneChatRun(
                id=session.id,
                session_kind_code=STANDALONE_KIND,
                standalone_chat_id=chat.id,
            )
        )
        self.db.flush()
        turn = Turn(
            session_id=session.id,
            seq=1,
            author_user_id=person.id,
            message=self._message(chat, person, words),
            words=words,
            started_at=now,
            cause_code=TurnCause.PERSON,
        )
        self.db.add(turn)
        self.db.flush()
        self.records.append(session.id, RecordKind.SEND, turn_id=turn.id)
        session.turns = turn.seq
        session.turn_started_at = now
        self.session_start_service.start_brain(self.db, session, SEND)
        return turn

    def _message(self, chat: StandaloneChat, person: User, words: str) -> str:
        """`person`'s `words`, after the line naming them where the chat's
        latest Turn with an author, across its runs, is another's or there is
        none (DB 677)."""
        previous = self.db.scalar(
            select(Turn.author_user_id)
            .join(StandaloneChatRun, StandaloneChatRun.id == Turn.session_id)
            .where(
                StandaloneChatRun.standalone_chat_id == chat.id,
                Turn.author_user_id.is_not(None),
            )
            .order_by(Turn.id.desc())
            .limit(1)
        )
        if previous == person.id:
            return words
        return f"{message_from(person)}\n{words}"


def message_from(person: User) -> str:
    """The line before `person`'s words naming them, with no standing: a
    chat on no project has no members (F179.5)."""
    return f"The message, from {person.handle}:"


def in_flight(session: AgentSession) -> bool:
    """Whether a turn of a run's Session is in flight, as its row reads: its
    start held or under way, a turn running, or one stopped and still being
    relayed to its end. A message is refused on it read under the row's
    lock."""
    match session.state_code:
        case SessionState.HELD | SessionState.STARTING | SessionState.RUNNING:
            return True
        case SessionState.STOPPED:
            return session.turn_ended_at is None
        case _:
            return False


def prompt_title(words: str) -> str:
    """A chat's title from its first message, as KubeCoder titles a prompt:
    its lines joined with spaces and trimmed, then, past `TITLE_MAX` UTF-16
    code units, cut there, a character that would straddle the bound
    dropped, trimmed and ended with "…" (DB 681)."""
    text = words.replace("\n", " ").strip()
    units = 0
    for index, character in enumerate(text):
        units += 2 if ord(character) > 0xFFFF else 1
        if units > TITLE_MAX:
            return f"{text[:index].strip()}…"
    return text


def _picked[Picked: StrEnum](listed: type[Picked], value: str, what: str) -> Picked:
    """`value` as a value of the list `listed`.

    Raises:
        InvalidOperationException: `value` is not on it
    """
    try:
        return listed(value)
    except ValueError as error:
        raise InvalidOperationException(
            SEND, f"{value!r} is no {what} on the list"
        ) from error
