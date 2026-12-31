"""The copies of the environments, which are Agents': the name, the repository and the
state of each that Pilot has touched, as Agents last told of it.

**This app has a copy of an environment from its own first touch of it on, and of no
other,** though Agents tells of the whole fleet: a text's names are read from every copy
(`LinkService`). A work item placed there by name, a chat's folder there, a person's
start, a call from there or a transcript of it is such a touch, and so is the lease on the
store that the deployment names.

**A copy only goes forward.** Each event of Agents' has its number, and so has each
answer, that of the newest event when it was read. The copy has the number of the last
that it took, `as_of`, and takes none that isn't above it. So an answer is in it at once,
and an older event that comes in behind it changes nothing.

A copy with no such number is of an environment that Agents never told of, one that a
transcript or a conversation names. It goes by its id, until a list of the fleet has the
environment or doesn't: it is `gone` then. Pilot's first touch asks KubeCoder for it as
for one that there is no copy of.

**Agents is asked between two transactions, never within one.** Whoever needs the answer
for what it writes asks first (`first_told`, `asked`), and takes the answer (`take`) in the
transaction that writes, so that a copy is there only where what named its environment is.
Whoever only names one asks behind its commit (`mention`).

Where a copy comes to say that its environment stopped or went, what that does to the
Sessions there follows behind the commit (`EnvironmentStops`). And where it comes to say
what a page shows otherwise, the pages read again (`EnvironmentPages.read_again`): they
are told of the fleet's change as KubeCoder reports it, which is before the copy has it.
"""

from dataclasses import dataclass
from typing import TYPE_CHECKING

from pilot_platform.events.saved import Event
from sqlalchemy import or_, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.agents.calls import (
    GONE,
    Agents,
    EnvironmentAnswer,
    FleetAnswer,
    ToldEnvironment,
)
from app.database import scoped_session
from app.models import Environment
from app.services.environment_stops import CAUSES, EnvironmentStops
from app.utils.after_commit import after_commit

if TYPE_CHECKING:
    from app.services.container import ServiceContainer


@dataclass(frozen=True)
class _Stopped:
    # `after_commit()` runs a callback equal to one it holds once.
    container: "ServiceContainer"
    env_id: str

    def __call__(self) -> None:
        stops: EnvironmentStops = self.container.environment_stops()
        stops.stopped(self.env_id)


@dataclass(frozen=True)
class _ShownOtherwise:
    # `after_commit()` runs a callback equal to one it holds once.
    container: "ServiceContainer"

    def __call__(self) -> None:
        self.container.environment_pages().read_again()


@dataclass(frozen=True)
class _Mentioned:
    # `after_commit()` runs a callback equal to one it holds once.
    container: "ServiceContainer"
    env_id: str

    def __call__(self) -> None:
        self.container.environment_copies().learn(self.env_id)


class EnvironmentCopies:
    """Makes the copies and keeps them."""

    def __init__(self, container: "ServiceContainer", agents: Agents) -> None:
        """Keep Agents.

        Args:
            container: Gives a transaction of the service's own its session, and what
                follows on a change
            agents: Answers for an environment
        """
        self._container = container
        self._agents = agents

    def touch(self, env_id: str) -> None:
        """Have a copy of the environment, Agents asked where Pilot touches it for the
        first time. The caller has no transaction open.

        Raises:
            ControllerProblem: `not-found` where KubeCoder has no such environment
            ControllerUnreachable: The controller did not answer
            ExternalServiceException: The controller failed otherwise
        """
        with scoped_session(self._container) as db:
            if _is_told(db, env_id):
                return
        answer = self._agents.environment(env_id)
        with scoped_session(self._container) as db:
            self.take(db, answer)

    def first_told(self, db: Session, env_id: str) -> EnvironmentAnswer | None:
        """What Agents says of an environment that Pilot touches for the first time, for
        the caller to `take`; None where there is a copy that Agents told of, and nothing
        is asked. Where it asks, it asks as `asked` does."""
        return None if _is_told(db, env_id) else self.asked(db, env_id)

    def asked(self, db: Session, env_id: str) -> EnvironmentAnswer:
        """What Agents says of an environment, KubeCoder asked for it whoever has it, for
        the caller to `take`.

        **It ends the transaction of `db` before it asks.** The caller has written nothing
        in that one yet. A lock that it held there is gone, and what the lock kept true
        is checked again in the next.

        Raises:
            ControllerProblem: `not-found` where KubeCoder has no such environment
            ControllerUnreachable: The controller did not answer
            ExternalServiceException: The controller failed otherwise
        """
        db.commit()
        return self._agents.environment(env_id, afresh=True)

    def follow(self, db: Session, env_id: str) -> None:
        """Bring the copy to how Agents has the environment now, and make it where
        there is none: behind a call that may have changed it. Nothing where Agents has
        none of it. The caller has no transaction open yet."""
        answer = self._agents.known_environment(env_id)
        if answer is not None:
            self.take(db, answer)

    def heard(self, db: Session, answer: EnvironmentAnswer) -> None:
        """Bring the copy up to date by an answer, where there is one."""
        self._bring(db, answer.environment, answer.as_of)

    def mention(self, db: Session, env_id: str) -> None:
        """Have a copy of an environment that something names, in the caller's
        transaction: by its id, and as Agents has it once that commits. One that is there
        is left as it is."""
        if self.name_by_its_id(db, env_id):
            after_commit(_Mentioned(self._container, env_id))

    def learn(self, env_id: str) -> None:
        """Bring a copy that goes by its id to how Agents has the environment, KubeCoder
        not asked; it stays as it is where the fleet has none. The caller has no
        transaction open."""
        answer = self._agents.known_environment(env_id)
        if answer is None or answer.environment.state == GONE:
            return
        with scoped_session(self._container) as db:
            self.heard(db, answer)

    def take(self, db: Session, answer: EnvironmentAnswer) -> None:
        """Bring the copy up to date by an answer, and make it where there is none."""
        told = answer.environment
        made = db.scalar(
            insert(Environment)
            .values(id=told.id, as_of=answer.as_of, **_copied(told))
            .on_conflict_do_nothing(index_elements=[Environment.id])
            .returning(Environment.id)
        )
        if made is None:
            self._bring(db, told, answer.as_of)

    def name_by_its_id(self, db: Session, env_id: str) -> bool:
        """Have a copy of an environment that Agents has not told of, by its id, and say
        whether there was none; one that is there is left as it is."""
        made = db.scalar(
            insert(Environment)
            .values(id=env_id, name=env_id)
            .on_conflict_do_nothing(index_elements=[Environment.id])
            .returning(Environment.id)
        )
        return made is not None

    def changed(self, db: Session, event: Event) -> None:
        """Bring the copy up to date by an event of Agents', or by how the environment
        stands as this app begins to follow. One that Pilot never touched has none."""
        self._bring(db, ToldEnvironment.model_validate(event.data), event.id)

    def listed(self, fleet: FleetAnswer) -> None:
        """Bring in, by a list of the fleet, the copies of environments that Agents
        never told of: each as the list has it, and `gone` where it has none."""
        with scoped_session(self._container) as db:
            untold = db.scalars(
                select(Environment.id)
                .where(Environment.as_of.is_(None))
                .order_by(Environment.id)
            ).all()
            for env_id in untold:
                told = fleet.environments.get(env_id)
                if told is not None:
                    self._bring(db, told, fleet.as_of)
                elif env_id not in fleet.unread:
                    db.execute(
                        update(Environment)
                        .where(Environment.id == env_id, Environment.as_of.is_(None))
                        .values(last_state=GONE)
                    )

    def _bring(self, db: Session, told: ToldEnvironment, as_of: int) -> None:
        """The copy, where there is one, brought to what an event or an answer with the
        number `as_of` says, unless it has as much already: one that has is not
        locked."""
        copy = db.scalars(
            select(Environment)
            .where(
                Environment.id == told.id,
                or_(Environment.as_of.is_(None), Environment.as_of < as_of),
            )
            .with_for_update(key_share=True)
            .execution_options(populate_existing=True)
        ).one_or_none()
        if copy is None:
            return
        shown = _shown(copy)
        copy.name, copy.repo, copy.last_state = told.name, told.repo, told.state
        copy.as_of = as_of
        db.flush()
        if told.state in CAUSES:
            after_commit(_Stopped(self._container, told.id))
        if _shown(copy) != shown:
            after_commit(_ShownOtherwise(self._container))


def _is_told(db: Session, env_id: str) -> bool:
    """Whether there is a copy of the environment, and Agents told of it."""
    copy = db.get(Environment, env_id)
    return copy is not None and copy.as_of is not None


def _shown(copy: Environment) -> tuple[str, str | None, bool]:
    """What a page shows of the copy: a chat's environment, by its name and its
    repository, and whether it is gone."""
    return copy.name, copy.repo, copy.last_state == GONE


def _copied(told: ToldEnvironment) -> dict[str, str | None]:
    return {"name": told.name, "repo": told.repo, "last_state": told.state}
