"""The session start's environment: what a start asks of Agents to have one that runs, and
what it writes of it (`SessionStartService`).

**A start in a tree made afresh is given its environment by its lease,** one of the pool: it
asks for that, saves it with the Session, and asks for it to be brought up. Each call can be
made again, and goes on from what Agents has saved. So a start that was cut, by the app's
end or since something had no answer, asks the same again, and gets the same environment,
reset no second time.

**What is asked for again and what is wished anew is told apart by the try** (`_try`), which
is worked out from the record. A wish of its own is each fresh Resume, each start that goes
on from a pause or a usage halt, and each that lost its controller session before its first
turn: what was left in the environment by then, or done to it, is not to be there.

**Any other start has its environment already,** and has it brought up as it stands: one
that a conversation goes on in, one placed in by name (DB 344), and the store, which it
takes first. One in the store goes under the store's own lease, which stands as long as the
store does.

Where the Session moves on meanwhile, nothing is saved. Its lease goes with the next list,
or is the Resume's, and an environment that was created for it is left to Agents.
"""

import logging
import uuid
from dataclasses import dataclass

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.agents.calls import EnvironmentAnswer, GivenEnvironment, LeaseUnknown
from app.core_exceptions import ExternalServiceException
from app.database import scoped_session
from app.models import Environment, Hold, LeaseRegistration
from app.models import Session as AgentSession
from app.models.reference import RecordKind, SessionState
from app.services.environment_store import NO_STORE
from app.services.holds import KEEPS_NOTHING_UP
from app.services.relay_send import SESSION_GONE
from app.services.session_record_service import read_records
from app.services.session_scope import ScopedCreate, scoped_create
from app.services.session_start_held import (
    HeldLayer,
    _afresh,
    _latest_phase,
    _latest_turn,
    _preparing,
    _sends,
    _starting,
)
from app.services.session_use import SessionUses

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class _Pending:
    """A `starting` Session, as its start loop's run reads it."""

    env_id: str | None
    """None until its start provides its environment."""
    afresh_for: str | None
    """The try its environment's tree is made afresh for (`_try`); None for a
    start that goes on in one as it stands."""
    for_person: bool
    """Its use's start brings the environment it was placed in by name up
    for a person (`SessionUse.for_person`)."""
    checked_folder: str | None
    """The cwd its start lists before its create (`SessionUse.checks_folder`);
    None for none."""
    controller_session: str | None
    token_hash: str
    """The hash of the token its controller session's create minted."""
    conversation_id: str | None
    create: ScopedCreate
    turn_id: int
    """The Turn the start sends: the brief, or a Resume's."""
    resuming: bool
    """The Turn is a Resume's: the Session's controller session may be gone,
    or its environment stopped, since it last ran."""

    @property
    def environment(self) -> str:
        # A start past its environment's bring-up has its Environment.
        assert self.env_id is not None
        return self.env_id


class _MovedOn(Exception):
    """The Session is no longer `starting` to send the Turn of this run, or
    another process has given it its Environment."""


class EnvironmentLayer(HeldLayer):
    """Has the environment of a `starting` Session up."""

    def _bring_up(
        self, session_id: uuid.UUID, pending: _Pending
    ) -> EnvironmentAnswer | None:
        """The Session's environment brought up, its settle awaited, as it then
        is: one it was placed in by name started for a person where its use says
        so, joining a start under way, with no claim and under no lease (DB
        683); else one of the pool in a tree made afresh, its own one as it
        stands, or the store, each under its lease. None when the Session moved
        on first.

        Raises:
            ControllerProblem: The controller refused the create or the name,
                or has no such environment
            EnvironmentStartFailed: It refused the start or the reset, or the
                environment settled other than `stopped` after its stop or
                other than `running` after its bring-up
            PersonStartFailed: A start for a person failed, in the
                controller's words (F183.4)
            ControllerUnreachable: The controller did not answer a call, which
                is the outage's in a start for a person too, and never a
                failure of its own (F183.2)
            ExternalServiceException: There is no store, or the controller
                failed otherwise
        """
        if pending.for_person:
            return self._container.agents().bring_up_for_person(pending.environment)
        try:
            if pending.afresh_for is not None:
                env_id = self._given(session_id, pending)
            elif pending.env_id is None:
                env_id = self._in_store(session_id)
            else:
                env_id = pending.env_id
            return self._under_its_lease(session_id, pending, env_id)
        except _MovedOn:
            return None

    def _given(self, session_id: uuid.UUID, pending: _Pending) -> str:
        """The environment that the start's lease has, saved as the Session's
        under its lock, with the phase that prepares it, which is said once a
        bring-up. One that was created is left to Agents where the Session
        moved on.

        Raises:
            _MovedOn: The Session moved on, and nothing was saved
        """
        try:
            given = self._asked_for(session_id, pending.turn_id)
        except LeaseUnknown as unknown:
            if unknown.made is not None:
                self._leave(session_id, unknown.made)
                raise _MovedOn from unknown
            self._leases.send()
            given = self._asked_for(session_id, pending.turn_id)
        env_id = given.answer.environment.id
        with scoped_session(self._container) as db:
            session = self._records(db).lock_session(session_id)
            goes_on = (
                _sends(db, session, pending.turn_id)
                and session.environment_id == pending.env_id
            )
            has_it = session.environment_id == env_id
            if goes_on:
                self._copies.take(db, given.answer)
                self._runs_in(db, session, env_id, is_fresh=given.is_fresh)
        if goes_on:
            return env_id
        if given.is_fresh and not has_it:
            self._leave(session_id, env_id)
        raise _MovedOn

    def _asked_for(self, session_id: uuid.UUID, turn_id: int) -> GivenEnvironment:
        with scoped_session(self._container) as db:
            if not _sends(db, db.get_one(AgentSession, session_id), turn_id):
                raise _MovedOn
            lease_id = _own_lease(db, session_id)
            # It had its list for as long as it is that start (`_leased`).
            assert lease_id is not None
            afresh_for = _try(db, session_id)
        return self._container.agents().give_environment(
            lease_id, afresh_for=afresh_for
        )

    def _runs_in(
        self, db: Session, session: AgentSession, env_id: str, *, is_fresh: bool
    ) -> None:
        """Under the Session's lock: its Environment is `env_id`, and its phase the
        one that prepares that, unless it says so already."""
        phase = _preparing(db.get_one(Environment, env_id, populate_existing=True))
        if session.environment_id != env_id:
            session.environment_id = env_id
            self._run_moved(db, session)
            if not is_fresh:
                logger.info("Session %s took environment %s", session.id, env_id)
        elif is_fresh or _latest_phase(db, session.id) == phase:
            return
        self._phase(db, session.id, phase)

    def _leave(self, session_id: uuid.UUID, env_id: str) -> None:
        """The environment `env_id`, which was created for the start of a Session
        that moved on before it was the Session's, left to Agents: it is the
        lease's of a Resume that came meanwhile, whose own run asks for it, and
        else it is stopped, unless a start that waits will get it. Agents has
        the leases as they are now first."""
        logger.info(
            "Session %s moved on while environment %s was created for it",
            session_id,
            env_id,
        )
        self._leases.send()
        with scoped_session(self._container) as db:
            session = db.get_one(AgentSession, session_id)
            lease_id = afresh_for = None
            if (
                session.state_code == SessionState.STARTING
                and session.environment_id is None
            ):
                lease_id = _own_lease(db, session_id)
                afresh_for = _try(db, session_id)
        self._container.agents().leave_environment(
            env_id, lease_id, afresh_for=afresh_for
        )

    def _in_store(self, session_id: uuid.UUID) -> str:
        """The environment of a Session whose use's start takes the store
        (`SessionUse.in_store`), the store as it stands now (design 3 §12;
        F81, F170.2): its copy made on Pilot's first touch
        (`EnvironmentCopies`), for which the controller is asked, and the
        Session's under its lock while it is still `starting` with none, with
        the phase that starts it. No timer of Pilot's stops the store.

        Raises:
            _MovedOn: The Session moved on first
            ControllerProblem: The controller has no such environment
            ControllerUnreachable: The controller did not answer
            ExternalServiceException: There is no store, or the controller
                failed otherwise
        """
        with scoped_session(self._container) as db:
            store = self._stores.store_id(db)
        if store is None:
            raise ExternalServiceException("start the store", NO_STORE)
        self._copies.touch(store)
        with scoped_session(self._container) as db:
            session = self._records(db).lock_session(session_id)
            if (
                session.state_code != SessionState.STARTING
                or session.environment_id is not None
            ):
                raise _MovedOn
            session.environment_id = store
            self._run_moved(db, session)
            self._phase(db, session_id, _starting(db.get_one(Environment, store)))
        return store

    def _under_its_lease(
        self, session_id: uuid.UUID, pending: _Pending, env_id: str
    ) -> EnvironmentAnswer:
        """The Session's environment brought up under the lease that its start
        has. Where there is none of it here or at Agents, the list goes out
        first, once; one in what was the store once has none then either, and
        goes on without.

        Raises:
            _MovedOn: The Session moved on first
        """
        agents = self._container.agents()
        lease_id = self._lease_there(session_id, pending.turn_id, env_id)
        if lease_id is not None:
            try:
                return agents.bring_up_environment(
                    env_id, lease_id, afresh_for=pending.afresh_for
                )
            except LeaseUnknown:
                # A list leaves out a lease on an environment that Agents has none
                # of. Asked for, it has that from here on, and where the controller
                # has none either, its refusal is the end.
                agents.environment(env_id)
        self._leases.send()
        return agents.bring_up_environment(
            env_id,
            self._lease_there(session_id, pending.turn_id, env_id),
            afresh_for=pending.afresh_for,
        )

    def _lease_there(
        self, session_id: uuid.UUID, turn_id: int, env_id: str
    ) -> uuid.UUID | None:
        """The lease under which the start goes in the environment: the store's
        where that is the store, whoever's start it is, and else its own."""
        with scoped_session(self._container) as db:
            if not _sends(db, db.get_one(AgentSession, session_id), turn_id):
                raise _MovedOn
            the_stores = db.scalar(
                select(LeaseRegistration.id).where(
                    LeaseRegistration.environment_id == env_id,
                    LeaseRegistration.work_id.is_(None),
                    LeaseRegistration.standalone_chat_id.is_(None),
                )
            )
            return the_stores or _own_lease(db, session_id)


def _pending(db: Session, uses: SessionUses, session_id: uuid.UUID) -> _Pending | None:
    """The Session's start as its rows have it, its create scoped by its use
    among `uses`; None when it is not `starting`."""
    session = db.get_one(AgentSession, session_id)
    if session.state_code != SessionState.STARTING:
        return None
    use = uses.of(session)
    turn = _latest_turn(db, session_id)
    return _Pending(
        env_id=session.environment_id,
        afresh_for=_try(db, session_id) if _afresh(db, use, session) else None,
        for_person=use.for_person(db, session),
        checked_folder=session.cwd if use.checks_folder(db, session) else None,
        controller_session=session.controller_session,
        token_hash=session.token_hash,
        conversation_id=session.conversation_id,
        create=scoped_create(db, session, use),
        turn_id=turn.id,
        resuming=turn.seq > 1,
    )


def _own_lease(db: Session, session_id: uuid.UUID) -> uuid.UUID | None:
    """The lease of a work item or a job, as this app has it now; None for one that needs
    none, and for any other Session."""
    return db.scalar(
        select(LeaseRegistration.id).where(LeaseRegistration.work_id == session_id)
    )


def _try(db: Session, session_id: uuid.UUID) -> str:
    """Which try of a start in a tree made afresh this is, by what made it one: the Turn
    that it sends, the last pause or usage halt that held the Session, and the last
    controller session that was gone. Revision 0084 works it out the same way."""
    let_go = db.scalar(
        select(func.max(Hold.id)).where(
            Hold.session_id == session_id, Hold.kind_code.in_(KEEPS_NOTHING_UP)
        )
    )
    gone = read_records(
        db,
        session_id,
        kind=RecordKind.SERVER,
        payload_type=SESSION_GONE,
        limit=1,
        newest_first=True,
    )
    return ".".join(
        str(part or 0)
        for part in (
            _latest_turn(db, session_id).id,
            let_go,
            gone[0].record.seq if gone else None,
        )
    )
