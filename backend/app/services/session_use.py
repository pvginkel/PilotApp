"""A Session's use, and the lookup that finds it (design 7 decisions 1, 2 and
5; F184.1, F184.3, F184.7).

Every Session has a use, found from its row by its Session Kind. The steps
every session shares ask the use what is its own, never the Session's project
or its kind: a use with a project reads it in its own module. The project's
four uses are a project's chat with a draft's definition chat
(`project_chat_use`), a conversation (`conversation_use`), a job (`job_use`)
and a work item (`work_item_use`). A later use is a module of its own, added
to the lookup, with no change to a shared step.

A use answers:

- which of the gate's reasons can hold its start (`gate`), the gate keeping
  their order (`start_gate.held_reason`), and whether a start of it is a
  setup's, which its project's pause lets through (`setup`);
- what its create is boxed to, and the surface Pilot's server hands it
  (`scope`), its Session Kind's surface read through the use (D067).
"""

from abc import ABC, abstractmethod
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from typing import ClassVar

from sqlalchemy.orm import Session

from app.models import Session as AgentSession
from app.models import SessionKind
from app.models.reference import Surface
from app.schemas.timeline import HeldReason


@dataclass(frozen=True)
class Box:
    """A create's box (F50): its cwd read-only, every other mount but `$HOME`,
    `/tmp` and the folders it writes read-only."""

    env: tuple[str, ...]
    """The `env` entries the session runs with."""
    writable: tuple[str, ...] = ()
    """The folders it writes, beside its cwd's none."""


@dataclass(frozen=True)
class Scope:
    """What a use's create is boxed to, and the surface Pilot's server hands
    it."""

    box: Box | None
    """None for a create with its columns alone."""
    surface: Surface | None
    """None for a create Pilot's server hands no token (F5.5)."""


class SessionUse(ABC):
    """A use of a Session: its answers to what the shared steps ask."""

    kind: ClassVar[str]
    """Its Session Kind's code, by which the lookup finds it."""

    gate: ClassVar[frozenset[HeldReason]]
    """The gate's reasons that can hold its start, in no order."""

    def setup(self, db: Session, session: AgentSession) -> bool:
        """Whether the start of `session` is a setup's, which its project's
        pause lets through (D083): never but a job's."""
        return False

    @abstractmethod
    def scope(self, db: Session, session: AgentSession) -> Scope:
        """The box and the surface of every create of `session`, as the
        record stands now."""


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


def kind_surface(db: Session, session: AgentSession) -> Surface:
    """The surface of `session`'s Session Kind, its column: a use with a
    surface reads it here."""
    return Surface(db.get_one(SessionKind, session.kind_code).surface)
