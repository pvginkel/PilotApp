"""A person's message in Chat: a chat's first Send, which makes it, and each
later message; and a person's Stop (DB decision 93, assertions 671 to 678,
681, 682; F179.5, F180.1, F180.3, F182.3, F182.11).

The first Send makes a chat in one transaction: the Standalone Chat, a chat
in an environment bound to the environment and the folder the pick yielded,
or a Pilot chat, bound to none (DB 670), on the model and the effort picked,
the brain's where none was (`BRAIN_MODEL`, `BRAIN_REASONING_EFFORT`); its
first run; the run's Session, of Session Kind `standalone`, on no project, in
that environment and folder, or for a Pilot chat in the store repo's root,
the store its start takes (DB 673, 674); and its first Turn, which starts the
Session through the gate (`SessionStartService.start_brain`). A model or an
effort off the two lists is refused, as is a Pilot chat's with no store
configured, and a Send refused writes none of the four. The chat is titled
with the first message's words as KubeCoder titles a prompt: its lines
joined, cut at 200 characters with "…" (DB 681).

Under a Store Update unlifted, the hold on the store's work, no message to a
chat in the store is taken, a first Send included, and nothing is written
(F181.6, F183.10; DB 282): a Pilot chat's, "Pilot is updating", or one bound
to the store's environment, "Pilot is updating its store". Chats in every
other environment go on. One whose send began before the update was made
lands its run's start held at the gate.

A later message is taken under the chat's row's lock, held to the commit, so
of two that meet the first is taken (DB 678): to the chat's open run, through
the relay's send (`RelayService.send`), which resumes a controller session
that is gone; or, once that run has closed, as the first Turn of the chat's
next run, whose Session takes a copy of the chat's folder, model, effort and
conversation (DB 673), resuming the conversation where the chat has one and
starting afresh where it has none. A message while a turn of the chat is in
flight, its start held or under way among them, is refused, "a turn is in
flight", with nothing written or held.

A message to the open run goes to KubeCoder before a row says that Claude is
answering, so the chat's lease on its environment comes first (`leases_ahead`):
its registration is saved ahead of the message and Agents has answered it before
the send begins, with the chat's row let go meanwhile and all of it checked again
under it. In the store, whose own lease stands, it needs none. With no answer the
message fails as with a silent controller, and one that is refused leaves no lease.
A next run's first message has its lease from its start (`SessionStartService.run`).

A Turn's message is the person's words, after the line `The message, from
<handle>:` where the chat has no conversation to resume, so that a session
that starts afresh names its sender whoever sent the message before (D333),
or where its author is not the previous one's, across its runs; the line
names no standing, and the message quotes nothing (DB 677). The first Turn
of a Pilot chat's run that starts its conversation afresh, its first run's
or one after runs that never came up, carries the Pilot chat's brief before
it (`BriefService.pilot_chat`; F181.3); a run that resumes the conversation
sends none (F181.4). Every message moves the chat's `last_message_at` (DB
682). What the browsers are told is Chat's own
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

Every open view of a chat's live frames takes a run made for it once the
run's transaction commits, before the browsers hear of the turn it began
(`StandaloneChatStreams.follow`; F182.10). A chat's open run is closed on
demand as the close timer closes one (`close`), for the dev stage's checks,
which cannot wait out the timer.

A chat names its environment as KubeCoder names it now while it exists, which
the fleet stream keeps on its row; once KubeCoder no longer has it, by its
last name, keeping its repository; and by its id where no report of it
reached Pilot (`chat_environment`; F182.7). A pick binds a stopped chat whose
environment is gone to another environment of the same repository, in its
own folder, for everyone, under the chat's row's lock (F180.5; DB 663, 670,
674); any other pick is refused, a Pilot chat having no binding. The next
message resumes the chat there, and a start that fails for its folder missing
there binds it back (`standalone_chat_use`; DB 676).
"""

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum
from typing import TYPE_CHECKING

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.calls import GONE, LEAVING, EnvironmentAnswer
from app.core_exceptions import ExternalServiceException
from app.database import scoped_session
from app.exceptions import InvalidOperationException, RecordNotFoundException
from app.models import Environment, StandaloneChat, StandaloneChatRun, Turn, User
from app.models import Session as AgentSession
from app.models.reference import (
    ModelFamily,
    ReasoningEffort,
    RecordKind,
    SessionState,
    StandaloneChatKind,
    TurnCause,
)
from app.services.controller_problems import ControllerProblem, ControllerProblemType
from app.services.environment_copies import EnvironmentCopies
from app.services.environment_store import NO_STORE
from app.services.lease_sender import LeaseSender
from app.services.leases_ahead import stands_ahead, take_off
from app.services.pilot_server import unheld_token_hash
from app.services.relay_send import Words
from app.services.relay_service import RelayService
from app.services.session_record_service import SessionRecordService
from app.services.session_scope import STORE_REPO
from app.services.session_start_service import SessionStartService
from app.services.standalone_chat_use import (
    STANDALONE_KIND,
    chat_changed,
    close_run,
    lock_chat,
)
from app.services.store_update_service import unlifted
from app.utils.after_commit import after_commit

if TYPE_CHECKING:
    from app.services.container import ServiceContainer
    from app.services.environment_store import EnvironmentStore

SEND = "send a message"
"""The operation a refused message names in a chat in an environment."""

SEND_TO_PILOT = "send a message to Pilot"
"""The operation a refused message names in a Pilot chat."""

UPDATING = "Pilot is updating"
"""Why a Pilot chat's message is refused under a Store Update unlifted
(F181.6), as a project chat's is."""

UPDATING_STORE = "Pilot is updating its store"
"""Why the message of a chat in the store's environment is refused under a
Store Update unlifted (F183.10)."""

NO_CONTROLLER = "no controller is configured"

IN_FLIGHT = "a turn is in flight"
"""Why a message is refused while a turn of its chat is in flight (F182.11)."""

CLOSE = "close the chat"
"""The operation a refused close names."""

STOPPED = "it is stopped"
"""Why a close of a chat with no open run is refused."""

STOP = "stop Claude's answer"
"""The operation a refused Stop names."""

NOT_IN_FLIGHT = "no turn is in flight"
"""Why a Stop is refused where its chat's answer has ended (F180.1)."""

PICK = "pick an environment"
"""The operation a refused pick names."""

PILOT_UNBOUND = "a chat with Pilot is bound to no environment"
"""Why a pick on a Pilot chat is refused (F181.4)."""

NOT_GONE = "its environment is not gone"
"""Why a pick on a chat whose environment KubeCoder still has is refused
(F180.5)."""

STILL_RUNNING = "it is still running"
"""Why a pick on a chat with an open run is refused: its run's Session stays
in the environment it was created in (DB 674)."""

TITLE_MAX = 200
"""The UTF-16 code units of a prompt's title before it is cut, as KubeCoder
counts them."""


@dataclass(frozen=True)
class Offer:
    """What a new chat offers to pick (F178.6)."""

    models: list[ModelFamily]
    reasoning_efforts: list[ReasoningEffort]
    model: str
    """The default: the brain's `BRAIN_MODEL`."""
    reasoning_effort: str
    """The default: the brain's `BRAIN_REASONING_EFFORT`."""


class StandaloneChatService:
    """Takes a person's messages in Chat."""

    def __init__(
        self,
        db: Session,
        container: "ServiceContainer",
        relay_service: RelayService,
        session_start_service: SessionStartService,
        session_record_service: SessionRecordService,
        environment_copies: EnvironmentCopies,
        lease_sender: LeaseSender,
        controller_configured: bool,
        brain_model: str,
        brain_reasoning_effort: str,
    ) -> None:
        """Take messages, a chat's default model and effort the brain's
        (`brain_model`, `brain_reasoning_effort`), its events told through
        `container`.

        Args:
            lease_sender: Has Agents answer a list with the lease for a message
                to the open run, before that goes out
            controller_configured: False refuses every first Send, which
                asks the controller of its environment
        """
        self.db = db
        self.container = container
        self.relay_service = relay_service
        self.session_start_service = session_start_service
        self.records = session_record_service
        self.environment_copies = environment_copies
        self.leases = lease_sender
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
        first touch of it, which is asked for before anything is written,
        between two transactions of the caller's; no other controller
        call is made.

        Returns:
            The chat's first Turn, its run's Session's

        Raises:
            InvalidOperationException: The model or the effort is off its
                list; no controller is configured; the environment is or was
                the store, and Pilot is updating its store
            RecordNotFoundException: The controller has no such environment
            ControllerUnreachable: The controller did not answer the first
                touch of the environment
            ExternalServiceException: The controller failed otherwise
        """
        model_code, effort_code = self._picks(SEND, model, reasoning_effort)
        if unlifted(self.db) is not None and (
            self.container.environment_store().was_a_store(self.db, environment_id)
        ):
            raise InvalidOperationException(SEND, UPDATING_STORE)
        answer = self._first_told(environment_id)
        if answer is not None:
            self.environment_copies.take(self.db, answer)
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
        return self._made(chat, person, words, now)

    def first_send_to_pilot(
        self,
        person: User,
        words: str,
        *,
        model: str | None = None,
        reasoning_effort: str | None = None,
    ) -> Turn:
        """`person`'s first Send in Chat with Pilot, `words` verbatim, in the
        caller's transaction: a Pilot chat on `model` and `reasoning_effort`,
        the brain's where None, made with its first run and that run's first
        Turn, its brief, which starts once this commits in the store as the
        record names it then (DB 671, 674; F181.4). No controller call is
        made.

        Returns:
            The chat's first Turn, its run's Session's

        Raises:
            InvalidOperationException: The model or the effort is off its
                list; no controller or no store is configured; Pilot is
                updating
        """
        model_code, effort_code = self._picks(SEND_TO_PILOT, model, reasoning_effort)
        if self.container.environment_store().store_id(self.db) is None:
            raise InvalidOperationException(SEND_TO_PILOT, NO_STORE)
        if unlifted(self.db) is not None:
            raise InvalidOperationException(SEND_TO_PILOT, UPDATING)
        now = datetime.now(UTC)
        chat = StandaloneChat(
            kind_code=StandaloneChatKind.PILOT,
            model_code=model_code,
            reasoning_effort_code=effort_code,
            title=prompt_title(words),
            created_at=now,
            last_message_at=now,
        )
        return self._made(chat, person, words, now)

    def send(self, chat_id: uuid.UUID, person: User, words: str) -> Turn:
        """`person`'s message to the chat, `words` verbatim, in the caller's
        transaction, under the chat's row's lock: a Turn of its open run, its
        send made now as `RelayService.send` makes it, once Agents has the
        lease for it; or, with none open, the first Turn of its next run, which
        starts once this commits. The caller has written nothing yet: its
        transaction ends before the lease is asked for, and the message is in the
        next.

        Returns:
            The Turn; one whose send failed has its `error`

        Raises:
            RecordNotFoundException: No chat has the id
            InvalidOperationException: Pilot is updating its store, for a
                chat in the store; a turn of the chat is in flight, its start
                held or under way among them; no controller is configured, or
                no store for a Pilot chat
        """
        chat, session = self._taking(chat_id)
        if session is None or self._in_the_store(session):
            turn = self._sent(chat, session, person, words)
        else:
            self.db.commit()
            try:
                chat, session, failure = self._leased(chat_id)
                turn = self._sent(chat, session, person, words, failure)
            except Exception:
                self._let_go(chat_id)
                raise
            take_off(self.db, chat_id)
        chat.last_message_at = turn.started_at
        self.db.flush()
        chat_changed(self.container, chat.id, "turn_began", run_id=turn.session_id)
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

    def close(self, chat_id: uuid.UUID) -> StandaloneChat:
        """The chat's open run closed now, `timeout`, in the caller's
        transaction, under the chat's row's lock, as the close timer closes
        one: its controller session ended and its close's record written
        (`ChatCloseService.close_timeout`; DB 675). The chat keeps everything
        it holds, and its next message resumes it (F180.2).

        Returns:
            The chat

        Raises:
            RecordNotFoundException: No chat has the id
            InvalidOperationException: The chat is stopped, or a turn of it
                is in flight
            ControllerUnreachable: The controller did not answer the end
            ExternalServiceException: The controller failed otherwise
        """
        chat = self._lock(chat_id)
        session = self._open_run(chat)
        if session is None:
            raise InvalidOperationException(CLOSE, STOPPED)
        if in_flight(session):
            raise InvalidOperationException(CLOSE, IN_FLIGHT)
        self.container.chat_close_service().close_timeout(self.db, session)
        return chat

    def offer(self) -> Offer:
        """What a new chat offers to pick before its first Send: the two
        lists, in their order, and the brain's model and effort, as deployed,
        which a first Send that names none takes (F178.6, F181.5)."""
        return Offer(
            list(ModelFamily),
            list(ReasoningEffort),
            self.brain_model,
            self.brain_reasoning_effort,
        )

    def bind(self, chat_id: uuid.UUID, environment_id: str) -> StandaloneChat:
        """A pick on the chat whose environment is gone, in the caller's
        transaction, under the chat's row's lock: the chat bound to the
        environment `environment_id`, running or not, of its repository, in
        its own folder, for everyone, and told so (F180.5; DB 663, 670, 674).
        The environment's row is made from the controller's report on
        Pilot's first touch of it, as a first Send makes it. The report is
        asked for with the chat's row let go, and what the pick is refused
        for is then checked again under it; nothing is started.

        Returns:
            The chat

        Raises:
            RecordNotFoundException: No chat has the id, or the controller
                has no such environment
            InvalidOperationException: The chat is a Pilot chat; its
                environment is not gone; it is still running; the
                environment picked is deleting or gone, or of another
                repository
            ControllerUnreachable: The controller did not answer the first
                touch of the environment
            ExternalServiceException: The controller failed otherwise
        """
        chat, bound = self._unbound(chat_id)
        answer = self._first_told(environment_id)
        if answer is not None:
            chat, bound = self._unbound(chat_id)
            self.environment_copies.take(self.db, answer)
        picked = self.db.get_one(Environment, environment_id, populate_existing=True)
        if picked.last_state in LEAVING:
            raise InvalidOperationException(
                PICK, f"{picked.name} is {picked.last_state}"
            )
        if picked.repo is None or picked.repo != bound.repo:
            raise InvalidOperationException(
                PICK, f"{picked.name} is not of the chat's repository"
            )
        chat.environment_id = environment_id
        chat_changed(self.container, chat.id, "bound", run_id=None)
        return chat

    def _unbound(self, chat_id: uuid.UUID) -> tuple[StandaloneChat, Environment]:
        """The chat, its row locked, and the environment it is bound to, which is
        gone.

        Raises:
            RecordNotFoundException: No chat has the id
            InvalidOperationException: The chat is a Pilot chat; its
                environment is not gone; it is still running
        """
        chat = self._lock(chat_id)
        if chat.kind_code is StandaloneChatKind.PILOT:
            raise InvalidOperationException(PICK, PILOT_UNBOUND)
        # A chat in an environment is bound to one (DB 670).
        assert chat.environment_id is not None
        bound = self.db.get_one(
            Environment, chat.environment_id, populate_existing=True
        )
        if bound.last_state != GONE:
            raise InvalidOperationException(PICK, NOT_GONE)
        if self._open_run(chat) is not None:
            raise InvalidOperationException(PICK, STILL_RUNNING)
        return chat, bound

    def _first_told(self, environment_id: str) -> EnvironmentAnswer | None:
        """What Agents says of the environment on Pilot's first touch of it, for the
        copy, and None where there is one (`EnvironmentCopies.first_told`): where it
        asks, the transaction ends first, and with it every lock.

        Raises:
            RecordNotFoundException: The controller has no such environment
            ControllerUnreachable: The controller did not answer
            ExternalServiceException: The controller failed otherwise
        """
        try:
            return self.environment_copies.first_told(self.db, environment_id)
        except ControllerProblem as problem:
            if problem.problem_type is not ControllerProblemType.NOT_FOUND:
                raise
            raise RecordNotFoundException("Environment", environment_id) from problem

    def _picks(
        self, operation: str, model: str | None, reasoning_effort: str | None
    ) -> tuple[ModelFamily, ReasoningEffort]:
        """A first Send's model and effort, the brain's where None, from the
        two lists.

        Raises:
            InvalidOperationException: One is off its list, or no controller
                is configured, refused as `operation`
        """
        model_code = _picked(ModelFamily, model or self.brain_model, "model", operation)
        effort_code = _picked(
            ReasoningEffort,
            reasoning_effort or self.brain_reasoning_effort,
            "effort",
            operation,
        )
        if not self.controller_configured:
            raise InvalidOperationException(operation, NO_CONTROLLER)
        return model_code, effort_code

    def _made(
        self, chat: StandaloneChat, person: User, words: str, now: datetime
    ) -> Turn:
        """The chat, written, with its first run, which `person`'s `words`
        start at `now`, and told made."""
        self.db.add(chat)
        self.db.flush()
        turn = self._run(chat, person, words, now)
        chat_changed(self.container, chat.id, "made", run_id=turn.session_id)
        return turn

    def _taking(self, chat_id: uuid.UUID) -> tuple[StandaloneChat, AgentSession | None]:
        """The chat, its row locked, and the Session of its open run, at rest, for a
        message that is to go to it.

        Raises:
            RecordNotFoundException: No chat has the id
            InvalidOperationException: The chat takes no message now
        """
        chat = self._lock(chat_id)
        self._refuse_updating(chat)
        session = self._open_run(chat)
        if session is not None and in_flight(session):
            raise InvalidOperationException(_operation(chat), IN_FLIGHT)
        return chat, session

    def _leased(
        self, chat_id: uuid.UUID
    ) -> tuple[StandaloneChat, AgentSession | None, ExternalServiceException | None]:
        """What `_taking` gives once Agents has the lease for the message, which stands
        ahead of it from here to the commit; or, with the failure, once Agents gave no
        answer. A lease that was let go before the chat's row was locked is asked for
        again. The caller has no transaction open.

        Raises:
            RecordNotFoundException: No chat has the id
            InvalidOperationException: The chat takes no message now
        """
        while True:
            lease, failure = None, None
            try:
                lease = self.leases.have_lease_ahead(self.db, chat_id)
            except ExternalServiceException as error:
                failure = error
            chat, session = self._taking(chat_id)
            if (
                session is None
                or failure is not None
                or (lease is not None and stands_ahead(self.db, lease))
            ):
                return chat, session, failure
            self.db.commit()

    def _in_the_store(self, session: AgentSession) -> bool:
        """Whether a run that came up is in an environment that has the store's lease,
        which is never released."""
        assert session.environment_id is not None
        store: EnvironmentStore = self.container.environment_store()
        return store.is_a_store(self.db, session.environment_id)

    def _sent(
        self,
        chat: StandaloneChat,
        session: AgentSession | None,
        person: User,
        words: str,
        failure: ExternalServiceException | None = None,
    ) -> Turn:
        """`person`'s message taken, under the chat's row's lock: to the chat's open
        run `session`, or as the first Turn of its next run. One that Agents gave no
        lease for, which `failure` says, does not go out."""
        if session is None:
            return self._run(chat, person, words, datetime.now(UTC))
        message = self._message(chat, person, words)
        by = Words(person.id, words)
        if failure is not None:
            return self.relay_service.unsent(
                self.db, session.id, message, TurnCause.PERSON, failure, words=by
            )
        return self.relay_service.send(
            self.db, session.id, message, TurnCause.PERSON, words=by
        )

    def _let_go(self, chat_id: uuid.UUID) -> None:
        """The lease for a message that was refused let go, in a transaction of its
        own, since what the refused one wrote is rolled back."""
        self.db.rollback()
        lock_chat(self.db, chat_id)
        taken = take_off(self.db, chat_id)
        self.db.commit()
        if taken:
            self.leases.ask()

    def _refuse_updating(self, chat: StandaloneChat) -> None:
        """Under a Store Update unlifted, refuse a message to a chat in the
        store: a Pilot chat, or one bound to an Environment that is or was the
        store (F181.6, F183.10).

        Raises:
            InvalidOperationException: Pilot is updating its store
        """
        if unlifted(self.db) is None:
            return
        if chat.kind_code is StandaloneChatKind.PILOT:
            raise InvalidOperationException(SEND_TO_PILOT, UPDATING)
        # A chat in an environment is bound to one (DB 670).
        assert chat.environment_id is not None
        if self.container.environment_store().was_a_store(self.db, chat.environment_id):
            raise InvalidOperationException(SEND, UPDATING_STORE)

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
        folder, or for a Pilot chat in the store repo's root with no
        Environment until its start takes the store; on its model and effort,
        resuming its conversation where it has one (DB 673, 674), else a
        Pilot chat's Turn carrying its brief (F181.3); its token none holds
        until its create mints one."""
        message = self._message(chat, person, words)
        if chat.kind_code is StandaloneChatKind.PILOT:
            cwd = STORE_REPO
            if chat.conversation_id is None:
                message = self.container.brief_service().pilot_chat(message, now)
        else:
            # A chat in an environment has a folder (DB 670).
            assert chat.cwd is not None
            cwd = chat.cwd
        session = AgentSession(
            environment_id=chat.environment_id,
            kind_code=STANDALONE_KIND,
            cwd=cwd,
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
            message=message,
            words=words,
            started_at=now,
            cause_code=TurnCause.PERSON,
        )
        self.db.add(turn)
        self.db.flush()
        self.records.append(session.id, RecordKind.SEND, turn_id=turn.id)
        session.turns = turn.seq
        session.turn_started_at = now
        after_commit(_Followed(self.container, chat.id, session.id))
        self.session_start_service.start_brain(self.db, session, _operation(chat))
        return turn

    def _message(self, chat: StandaloneChat, person: User, words: str) -> str:
        """`person`'s `words`, after the line naming them where the chat has
        no conversation to resume, or where its latest Turn with an author,
        across its runs, is another's or there is none (DB 677; D333)."""
        if chat.conversation_id is None:
            return f"{message_from(person)}\n{words}"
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


@dataclass(frozen=True)
class _Followed:
    # `after_commit()` runs a callback equal to one it holds once.
    container: "ServiceContainer"
    chat_id: uuid.UUID
    run_id: uuid.UUID

    def __call__(self) -> None:
        # After the commit: a new hub's first read is on a session of its own,
        # which gives its connection back before the next callback takes one.
        with scoped_session(self.container):
            self.container.standalone_chat_streams().follow(self.chat_id, self.run_id)


@dataclass(frozen=True)
class ChatEnvironment:
    """A chat's environment as the chat names it (F182.7)."""

    id: str
    name: str
    """As KubeCoder names it now while it exists, the fleet stream keeping
    its row's; its last name once it is gone; its id where no report of it
    reached Pilot."""
    repo: str | None
    """Its own repository, as KubeCoder last reported it, kept once it is
    gone; None until a report gave one."""
    gone: bool
    """Whether KubeCoder no longer has it: deleted from the popup or
    elsewhere. A stopped environment is not gone."""


def chat_environment(db: Session, chat: StandaloneChat) -> ChatEnvironment | None:
    """The environment the chat is bound to, as the chat names it; None for a
    Pilot chat, which is bound to none (DB 670)."""
    if chat.environment_id is None:
        return None
    row = db.get_one(Environment, chat.environment_id)
    return ChatEnvironment(
        id=row.id, name=row.name, repo=row.repo, gone=row.last_state == GONE
    )


def _operation(chat: StandaloneChat) -> str:
    """The operation a message to the chat is refused as."""
    if chat.kind_code is StandaloneChatKind.PILOT:
        return SEND_TO_PILOT
    return SEND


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


def _picked[Picked: StrEnum](
    listed: type[Picked], value: str, what: str, operation: str
) -> Picked:
    """`value` as a value of the list `listed`.

    Raises:
        InvalidOperationException: `value` is not on it, refused as
            `operation`
    """
    try:
        return listed(value)
    except ValueError as error:
        raise InvalidOperationException(
            operation, f"{value!r} is no {what} on the list"
        ) from error
