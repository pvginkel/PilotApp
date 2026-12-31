"""A Session's use, and the lookup that finds it (design 7 decisions 1, 2 and
5; F184.1, F184.3, F184.7).

Every Session has a use, found from its row by its Session Kind. The steps
every session shares ask the use what is its own, never the Session's project
or its kind: a use with a project reads it in its own module. The project's
four uses are a project's chat with a draft's definition chat
(`project_chat_use`), a conversation (`conversation_use`), a job (`job_use`)
and a work item (`work_item_use`). A later use is a module of its own, added
to the lookup, with no change to a shared step.

A use answers, of each of its Sessions:

- which of the gate's reasons can hold its start (`gate`), the gate keeping
  their order (`start_gate.held_reason`), and the facts of its own the gate
  reads: whether a pause holds it (`paused`), but one its project's pause
  lets through (`let_through`), and the slot's count that leaves it none
  (`filled`);
- where its start goes: the store (`in_store`), which is also where the
  store's acts find a Session of it that holds no Environment
  (`takes_store`, `EnvironmentStore.in_store`), or the environment its
  placing named or the pool's (`pool`); and whether the environment it was
  placed in by name is started for a person (`for_person`), with no claim,
  or under Pilot's; and whether its start lists its cwd before each create
  (`checks_folder`);
- the brief its start sends, where it is placed with none (`brief`), and the
  rows the release locks before its Session's (`lock_release`);
- the Blocks a move of it may hand to a person (`sides`), and what a failed
  start of it writes and what follows it, given the controller's refusal
  that failed it (`start_failed`);
- what its create is boxed to, and the surface Pilot's server hands it
  (`scope`), its Session Kind's surface read through the use (D067);
- the rows a send, a resume, a stop, a failed start and a tool call lock
  before its Session's (`lock`), and those its turn's end locks
  (`lock_turn_end`);
- what the browsers are told when what it shows moves (`moved`), when its
  run's row does (`run_moved`), when a record of it is written (`recorded`)
  and when a send to it fails (`send_failed`);
- who reads its records, its Turns and its stream (`admit_reader`);
- which of its Sessions the close timer closes (`timed_close`), the cause
  one closed with (`closed`), and what its close writes and tells the
  browsers (`close`), the close's record the core's;
- what the store's acts owe it beyond its Sessions' stops: the store's
  update's `stopped_at` (`store_stopped`), and the switch to a new store,
  before its Sessions move (`follow_store`) and once they have
  (`switched`);
- what its environment stopped or gone under it owes (`environment_stopped`):
  at the end of the turn in flight the stop ended, and, for the Sessions the
  fleet stream's report of the stop reaches with none in flight
  (`stop_reaches`), at that report;
- what follows a turn of it, however it ends: what it was writing let go
  (`let_go`); what the end with its `result` does to it (`ended`) and the
  server's next Turn once that left it `idle` (`next_turn`); what a stop
  made elsewhere owes (`stopped`) and what follows the end of the turn a
  stop left it under (`stopped_turn_ended`); and the message that carries
  it on after its controller session was created anew (`carry_on`).
"""

import uuid
from abc import ABC, abstractmethod
from collections.abc import Callable, Iterable, Iterator, Sequence
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import TYPE_CHECKING, Any, ClassVar

from sqlalchemy import ColumnElement
from sqlalchemy.orm import Session

from app.models import Session as AgentSession
from app.models import SessionKind, Turn
from app.models.reference import CloseCause, RecordKind, Surface, TurnCause
from app.schemas.timeline_work import HeldReason, StopCause
from app.services.controller_problems import ControllerProblem

if TYPE_CHECKING:
    from app.services.handing import Sides
    from app.services.start_gate import WorkSlots

type FollowUp = Callable[[Session, uuid.UUID], None]
"""What a use has follow an act on a Session once the act's transaction
commits, given the Session's id: run on a loop of its own, in a transaction
of its own, which takes its own locks."""


class RunCloseCause(StrEnum):
    """A cause a close's `server` record names beside Close Cause's, which
    classifies a Chat and a Conversation alone: a run of Chat's has no Close
    Cause, and its close's record keeps its cause (DB decision 93.9)."""

    STORE_UPDATE = "store_update"
    """The store's update of act `reset` or `create`, at its `stopped_at`
    (DB 280)."""
    ENVIRONMENT_STOPPED = "environment_stopped"
    """Its Environment stopped or gone, a Turn in flight there ended (DB 675;
    F183.9)."""


type ClosedWith = CloseCause | RunCloseCause
"""The cause a close's `server` record names."""


@dataclass(frozen=True)
class Box:
    """A create's box (F50): its cwd read-only, every other mount but `$HOME`,
    `/tmp` and the folders it writes read-only."""

    env: tuple[str, ...]
    """The `env` entries the session runs with."""
    writable: tuple[str, ...] = ()
    """The folders it writes, beside its cwd's none."""


@dataclass(frozen=True)
class Pooled:
    """Where the pool places a start (design 2 §13.5)."""

    repo: str
    """The repository, `owner/Name`, its environment is made from."""
    slug: str | None
    """What its environment is named after; None leaves it no name."""


@dataclass(frozen=True)
class Scope:
    """What a use's create is boxed to, and the surface Pilot's server hands
    it."""

    box: Box | None
    """None for a create with its columns alone."""
    surface: Surface | None
    """None for a create Pilot's server hands no token (F5.5)."""


@dataclass(frozen=True)
class TurnEnd:
    """The end of a Session's turn with its `result` (§9.2), as the relay
    read it."""

    turn: Turn
    """The Turn it ended, its `error` written where it ended in one."""
    at: datetime
    """When it ended."""
    result: str | None
    """The `result`'s text."""
    error: bool
    """Whether it ended in an error."""
    interrupted: bool
    """Whether it ended interrupted."""
    held: tuple[str, ...]
    """The paths of the documents the Session was writing whose latest save
    is still held, from the tree's root (`SessionUse.let_go`)."""


@dataclass(frozen=True)
class ServerTurn:
    """A Turn the server sends a Session next, with no author."""

    message: str
    cause: TurnCause


class MissingFolder(ControllerProblem):
    """The cwd a start lists before its create is no folder on its
    environment's share (`SessionUse.checks_folder`): the listing's refusal,
    `404 not-found` or `409 not-a-directory`."""

    def __init__(self, refusal: ControllerProblem) -> None:
        super().__init__(
            refusal.operation, refusal.problem_type, refusal.title, refusal.detail
        )


class SessionUse(ABC):
    """A use of a Session: its answers to what the shared steps ask."""

    kind: ClassVar[str]
    """Its Session Kind's code, by which the lookup finds it."""

    @abstractmethod
    def gate(self, db: Session, session: AgentSession) -> frozenset[HeldReason]:
        """The gate's reasons that can hold the start of `session`, in no
        order."""

    def in_store(self, db: Session, session: AgentSession) -> bool:
        """Whether the start of `session` takes the store as it stands, its
        Session holding no Environment until then (design 3 §12), which the
        store's acts read in `takes_store`; else it is placed in an
        environment of its own (`pool`), or in one by name. Never by
        default."""
        return False

    def takes_store(self) -> ColumnElement[bool] | None:
        """The condition a Session of its meets whose start takes the store
        (`in_store`), for the store's acts, which take such a Session while
        it holds no Environment (design 7 decision 8); None for a use none
        of whose starts takes it."""
        return None

    def for_person(self, db: Session, session: AgentSession) -> bool:
        """Whether the environment `session` was placed in by name is
        brought up by Pilot's start for a person (`Agents.bring_up_for_person`;
        F183.1, DB 683), which takes no claim; else under Pilot's claim (D12).
        Never by default."""
        return False

    def checks_folder(self, db: Session, session: AgentSession) -> bool:
        """Whether the start of `session` lists its cwd off its environment's
        share before each create of its controller session, a cwd that is no
        folder there failing the start (`MissingFolder`): KubeCoder checks
        the cwd of a boxed create alone, and fails an unboxed one's first
        turn at its spawn instead. Never by default."""
        return False

    def paused(self, db: Session, session: AgentSession) -> bool:
        """Whether a pause holds the start of `session` now, read where its
        gate takes the pause: never but its project's, for a use on one."""
        return False

    def let_through(self, db: Session, session: AgentSession) -> bool:
        """Whether its project's pause lets the start of `session` through
        (`start_gate.pause_lets_through`): never but a job's."""
        return False

    def filled(
        self, db: Session, session: AgentSession, slots: "WorkSlots"
    ) -> int | None:
        """The running work items of `slots` that leave the start of
        `session` no slot, read under the slot's lock where its gate takes the
        slot; None while it has one, and for a use the slot counts not."""
        return None

    def pool(self, db: Session, session: AgentSession) -> Pooled | None:
        """Where the pool places the start of `session`; None for a start
        that takes the store (`in_store`), and for one placed in an
        environment by name, which its start never takes, names or resets
        (DB 344)."""
        return None

    def lock_release(self, db: Session, session: AgentSession) -> None:
        """The rows the release of `session` from `held` locks before its
        Session's (the start's lock order): none but a job's."""
        return None

    def brief(self, db: Session, session: AgentSession, at: datetime) -> None:
        """The first Turn of `session`, in the transaction that moves its
        start on, composed as the record stands at `at`, for a Session placed
        with none: none but a job's, whose callers write the other uses'
        Turns."""
        return None

    def sides(self, db: Session, session: AgentSession) -> "Sides | None":
        """The Blocks that are Pilot's which a move of `session` may hand to
        a person, read before its writes (`handing.sides`) and compared once
        they are written (`handing.hand_over`); None for a use whose Sessions
        hold no Block."""
        return None

    def start_reason(self, reason: str, words: str) -> str:
        """What the record of the failed start of a Session of the use says,
        of the session start's own sentence, `reason`, and the controller's
        words alone, `words` (F183.4): the environment start's reason or a
        refusal's title, empty where the controller gave none. The sentence
        by default."""
        return reason

    def start_failed(
        self,
        db: Session,
        session: AgentSession,
        reason: str,
        refusal: ControllerProblem | None,
    ) -> FollowUp | None:
        """What the failed start of `session` writes, in the failure's
        transaction, its Session locked after the rows its use locks before
        it, its Turn ended; and what follows it once the failure commits,
        None for nothing. `reason` is what its record of the failure says
        (`start_reason`), or its failed send's error where the send wrote
        its own; `refusal` is the controller's refusal that failed it, of
        its environment's bring-up, of the listing of its cwd
        (`MissingFolder`) or of its controller session's create; None for a
        start that failed otherwise. Nothing by default."""
        return None

    @abstractmethod
    def scope(self, db: Session, session: AgentSession) -> Scope:
        """The box and the surface of every create of `session`, as the
        record stands now."""

    def lock(
        self, db: Session, session: AgentSession, *, exclusive: bool = False
    ) -> None:
        """The rows a send, a resume, a stop, a failed start and a tool call
        of `session` lock before its Session's (the lock order), held until
        the transaction ends, `exclusive` for one that may place an Item:
        none for a use on no project, whose lock order starts at its
        Session's row."""
        return None

    def lock_turn_end(self, db: Session, session: AgentSession) -> None:
        """The rows the end of a turn of `session` locks before its
        Session's: its `lock`'s, shared."""
        self.lock(db, session)

    def moved(self, db: Session, session: AgentSession, *, state: bool = False) -> None:
        """Tell the browsers, once the transaction commits, that what
        `session` shows moved: its current line, its `started_at`, its
        `error` or its work item's steps; with `state`, its state. Nothing
        for a use the browsers are told nothing of."""
        return None

    def run_moved(self, db: Session, session: AgentSession) -> None:
        """Tell the browsers, once the transaction commits, that the row
        its run shows moved: its state, its environment or its controller
        session, read after the write. Nothing for a use with no such row."""
        return None

    def recorded(
        self, db: Session, session: AgentSession, kind: RecordKind, payload: Any
    ) -> None:
        """Tell the browsers, once the transaction commits, what a record of
        `kind` carrying `payload` written for `session` moved. Nothing for a
        use whose records nothing shows but their stream."""
        return None

    def send_failed(self, db: Session, session: AgentSession) -> None:
        """Tell the browsers, once the transaction commits, that a send to
        `session` failed: its Turn written, ended with its error, its state
        left as it was. Nothing for a use that shows no Turn's words."""
        return None

    def admit_reader(
        self, db: Session, session: AgentSession, subject: str | None
    ) -> None:
        """Admit the caller signed in as `subject`, None with no sign-in,
        to the records, the Turns and the stream of `session` (design 7
        decision 3): every caller the API's `editor` gate admitted. A use
        that admits fewer refuses by raising, with the status its routes
        document."""
        return None

    def timed_close(self) -> ColumnElement[bool] | None:
        """The condition a Session of its meets while the close timer closes
        it once its last turn ended long enough ago: open, and of a kind
        that closes so. None for a use the timer never closes."""
        return None

    def closed(self, db: Session, session: AgentSession) -> ClosedWith | None:
        """The cause `session` closed with, read afresh; None while it is
        open, for a use that never closes, and for a close that leaves no
        Turn in flight and writes no close's record."""
        return None

    def close(
        self, db: Session, session: AgentSession, cause: CloseCause, at: datetime
    ) -> None:
        """`session` closed with `cause` at `at`, under its lock, after the
        close's record, which the caller writes: its close written and told to
        the browsers once the transaction commits. Nothing for a use that
        never closes."""
        return None

    def store_stopped(
        self, db: Session, in_store: ColumnElement[bool], at: datetime
    ) -> None:
        """What the store's update of act `reset` or `create` owes its
        Sessions in the store, `in_store` (`EnvironmentStore.in_store`), as it
        writes its `stopped_at` `at`, in that transaction, which holds the
        update's row: none of them `running` or `starting` then. Nothing by
        default: a project's chat and a conversation stay open (DB 280)."""
        return None

    def stop_reaches(self) -> ColumnElement[bool] | None:
        """The condition a Session of its meets that the fleet stream's
        report of its environment stopped or gone reaches while no Turn of it
        is in flight (`environment_stopped`); None for a use it never
        reaches, whose Sessions owe nothing until their next turn."""
        return None

    def environment_stopped(
        self,
        db: Session,
        session: AgentSession,
        cause: StopCause,
        at: datetime,
        turn: Turn | None,
    ) -> None:
        """What `session` owes, its environment stopped or gone under it for
        `cause` at `at`, under its lock and the rows its use locks before it,
        no Turn of it in flight: `turn`, the one the stop ended there, a stop
        made elsewhere that nothing of the server's retries (the relay); or
        None, the fleet stream having reported the stop with none in flight,
        for a Session `stop_reaches` takes. Nothing by default."""
        return None

    def follow_store(self, db: Session, replaced: str, created: str) -> None:
        """What of its own follows the store's switch from the store
        `replaced` to the store `created` (DB 647), in the switch's
        transaction, before its Sessions there move: its rows locked in their
        order, before those Sessions' rows, and told to the browsers once the
        transaction commits. Nothing by default."""
        return None

    def switched(self, db: Session, moved: Sequence[AgentSession]) -> None:
        """Tell the browsers, once the transaction commits, that its Sessions
        `moved`, which the store's switch moved to the new store, moved: their
        Environment and their controller session, read after the write;
        together, so that what they share is told once. Nothing for a use the
        browsers are told nothing of."""
        return None

    def let_go(self, db: Session, session: AgentSession) -> tuple[str, ...]:
        """At the end of a turn of `session`, however it ended, under its
        lock: what it was writing let go, and the paths of the documents
        whose latest save is still held, from the tree's root. None for a use
        that writes no document."""
        return ()

    def ended(self, db: Session, session: AgentSession, end: TurnEnd) -> None:
        """What the `end` of a turn of `session` with its `result` does to
        it, under its lock and the rows `lock_turn_end` took, no later Turn
        in flight and the Session not stopped before it: the relay wrote it
        `idle`, or `stopped` when `end` was interrupted, by no one, and the
        use may write it `failed` instead. Nothing more by default."""
        return None

    def next_turn(
        self, db: Session, session: AgentSession, end: TurnEnd
    ) -> ServerTurn | None:
        """The server's next Turn of `session`, whose turn's `end` left it
        `idle`, under the same locks: the relay sends it. None for none."""
        return None

    def stopped(self, db: Session, session: AgentSession) -> None:
        """What `session` owes, stopped under its turn by a stop made
        elsewhere, its environment stopped or gone under it, which nothing of
        the server's retries; under its lock. Nothing by default."""
        return None

    def stopped_turn_ended(self, db: Session, session: AgentSession) -> None:
        """What follows the end of the turn a stop left `session` under,
        under its lock. Nothing by default."""
        return None

    def carry_on(self, db: Session, session: AgentSession) -> str | None:
        """The message that carries `session` on once its controller session
        was created anew after a Turn of it went out (§9.6, F71); None for the
        relay's "continue"."""
        return None


class SessionUses:
    """The lookup: every Session's use, by its Session Kind."""

    def __init__(self, uses: Iterable[SessionUse]) -> None:
        """The lookup of `uses`, one to each Session Kind."""
        self._uses = {use.kind: use for use in uses}

    def __iter__(self) -> Iterator[SessionUse]:
        return iter(self._uses.values())

    def of(self, session: AgentSession) -> SessionUse:
        """The use of `session`."""
        return self._uses[session.kind_code]

    def kind(self, code: str) -> SessionUse:
        """The use of the Sessions of the Session Kind `code`."""
        return self._uses[code]


def kind_surface(db: Session, session: AgentSession) -> Surface | None:
    """The surface of `session`'s Session Kind, its column, None for a kind
    with none: a use with a surface reads it here."""
    surface = db.get_one(SessionKind, session.kind_code).surface
    return None if surface is None else Surface(surface)
