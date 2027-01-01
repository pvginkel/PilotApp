"""What sends Agents the whole list of this app's leases: at the app's start, behind every
change of what they are worked out from, and every few minutes.

A list is one step of the registrations (`LeaseRegistrations.bring_in_line`) and one call
behind its commit. Where the record can't be read nothing goes out, and Agents goes by the
last list that it took: an empty one would release every lease. That, and an Agents that
doesn't answer, is made good by the next try, which the supervisor makes a little later each
time.

A change only asks for a list, and never waits for it. **What needs its lease before it goes
on sends the list by itself** and has the answer: the start of a Session (`have_lease_on`),
a message to a chat's open run (`have_lease_ahead`), and the create of a store
(`have_lease_for_a_store`). So does what tells a person what the leases are for
(`EnvironmentWarnings`). Two lists can then be on their way at once, and Agents takes no older
one behind a newer.

**A lease that Agents left out**, since it has none of the environment, ends the wait too.
The environment is then asked for, and where KubeCoder has it, it is Agents' from there on
and the list goes out once more. Where KubeCoder has none, what needed the lease goes on and
meets that itself.
"""

import threading
import time
import uuid
from collections.abc import Callable

from sqlalchemy.orm import Session, sessionmaker

from app.agents.calls import Agents, LeasesAnswer, ListedLease
from app.services.controller_problems import ControllerProblem, ControllerProblemType
from app.services.lease_changes import notice_changes
from app.services.lease_registrations import (
    STORE,
    LeaseList,
    LeaseRegistrations,
    for_a_chat,
)
from app.services.supervisor import LoopHandle, Supervisor

LEASES = "leases"
"""The job, and its timer."""

HOLDER = "projects"
"""What this app is called among those that hold leases."""

EVERY_SECONDS = 180.0
"""How long after the start the timer asks for a list, and after each for the next."""


class LeaseSender:
    """Sends the list, on a loop of its own or for whoever waits for the answer."""

    def __init__(
        self,
        supervisor: Supervisor,
        lease_registrations: LeaseRegistrations,
        agents: Agents,
        every: float = EVERY_SECONDS,
        clock: Callable[[], float] = time.perf_counter,
    ) -> None:
        """Register the job, whose reconcile asks for the first list, and its timer.

        Args:
            supervisor: Runs the loop and the timer from STARTUP
            lease_registrations: Gives each list
            agents: Takes it
            every: Seconds from the start to the timer's first list, and from each to the
                next
            clock: Seconds on a clock that only moves forward
        """
        self._supervisor = supervisor
        self._registrations = lease_registrations
        self._agents = agents
        self._every = every
        self._clock = clock
        # Set while the loop's next list is to look for what an app that ended left.
        self._looks_for_left_marks = threading.Event()
        # The start has a list of its own, the reconcile's.
        self._due_at = clock() + every
        supervisor.register_job(
            LEASES, needs_controller=False, reconcile=lambda db: self._ask_and_look()
        )
        supervisor.register_timer(LEASES, self._on_the_tick, needs_controller=False)

    def follow(self, session_maker: sessionmaker[Session]) -> None:
        """Have a list go out behind each commit, of a session of `session_maker`'s, that
        changed what the leases are worked out from."""
        notice_changes(session_maker, self.ask)

    def ask(self) -> None:
        """Have a list that is read after this go out, and wait for nothing. Several asks
        may get one list."""
        self._supervisor.start_loop(LEASES, self._send, again=True, quiet=True)

    def send(self) -> LeasesAnswer:
        """Send the list as the record is now, and give the answer. Whoever calls it has no
        transaction open, and is no request (`send_on`).

        Raises:
            ControllerUnreachable: Agents did not answer
        """
        return self._sent(self._registrations.bring_in_line())

    def send_on(self, db: Session) -> LeasesAnswer:
        """`send` for a request, whose session `db` is, with no transaction open: the step
        is a transaction of that.

        Raises:
            ControllerUnreachable: Agents did not answer
        """
        _, answer = self._stepped(db)
        return answer

    def have_lease_on(self, env_id: str | None) -> None:
        """Return once Agents has answered a list with what the record has now, for the
        start of a Session in the environment `env_id`, or in none yet. Whoever calls it has
        committed what needs the lease, and has no transaction open.

        Raises:
            ControllerUnreachable: Agents did not answer
            ExternalServiceException: Agents left the lease out, and the controller failed
                as it was asked for the environment
        """
        if self._is_there_now(self.send(), env_id):
            self.send()

    def have_lease_ahead(self, db: Session, chat_id: uuid.UUID) -> uuid.UUID | None:
        """Return once Agents has answered a list with a lease for a message to the chat,
        which stands ahead of it (`leases_ahead`): its id, or None where the chat has no
        open run. The registration is saved in a transaction of `db`'s, which has none open.

        Raises:
            ControllerUnreachable: Agents did not answer
            ExternalServiceException: As `have_lease_on`
        """
        lease, answer = self._sent_ahead(db, chat_id)
        if lease is not None and self._is_there_now(answer, lease.environment_id):
            lease, _ = self._sent_ahead(db, chat_id)
        return None if lease is None else lease.id

    def have_lease_for_a_store(self) -> uuid.UUID | None:
        """Return once Agents has answered a list with the lease that a store is to be
        created under: its id, or None where no update is to create one. Whoever calls it has
        no transaction open.

        Raises:
            ControllerUnreachable: Agents did not answer
        """
        listed = self._registrations.bring_in_line()
        self._sent(listed)
        return next(
            (
                lease.id
                for lease in listed.leases
                if lease.held_for == STORE and lease.environment_id is None
            ),
            None,
        )

    def _sent_ahead(
        self, db: Session, chat_id: uuid.UUID
    ) -> tuple[ListedLease | None, LeasesAnswer]:
        listed, answer = self._stepped(db, ahead_for=chat_id)
        leases = {lease.held_for: lease for lease in listed.leases}
        return leases.get(for_a_chat(chat_id)), answer

    def _stepped(
        self, db: Session, ahead_for: uuid.UUID | None = None
    ) -> tuple[LeaseList, LeasesAnswer]:
        listed = self._registrations.step(db, ahead_for=ahead_for)
        db.commit()
        return listed, self._sent(listed)

    def _is_there_now(self, answer: LeasesAnswer, env_id: str | None) -> bool:
        """Whether Agents had none of the environment, so that a lease on it isn't among
        the answer's, and has it now."""
        if env_id is None or env_id in answer.leases.values():
            return False
        try:
            self._agents.environment(env_id)
        except ControllerProblem as problem:
            if problem.problem_type is not ControllerProblemType.NOT_FOUND:
                raise
            return False
        return True

    def _sent(self, listed: LeaseList) -> LeasesAnswer:
        return self._agents.take_leases(HOLDER, listed.number, listed.leases)

    def _send(self, handle: LoopHandle) -> None:
        looks = self._looks_for_left_marks.is_set()
        if looks:
            self._looks_for_left_marks.clear()
        try:
            listed = self._registrations.bring_in_line(looks_for_left_marks=looks)
        except Exception:
            if looks:
                self._looks_for_left_marks.set()
            raise
        self._sent(listed)

    def _ask_and_look(self) -> None:
        self._looks_for_left_marks.set()
        self.ask()

    def _on_the_tick(self, db: Session) -> None:
        now = self._clock()
        if now >= self._due_at:
            self._due_at = now + self._every
            self._ask_and_look()
