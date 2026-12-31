"""What sends Agents the whole list of this app's leases: at the app's start, behind every
change of what they are worked out from, and every few minutes.

A list is one step of the registrations (`LeaseRegistrations.bring_in_line`) and one call
behind its commit. Where the record can't be read nothing goes out, and Agents goes by the
last list that it took: an empty one would release every lease. That, and an Agents that
doesn't answer, is made good by the next try, which the supervisor makes a little later each
time.

A change only asks for a list, and never waits for it. What needs its lease before it goes
on sends the list by itself (`send`) and has the answer. Two lists can then be on their way
at once, and Agents takes no older one behind a newer.
"""

import time
from collections.abc import Callable

from sqlalchemy.orm import Session, sessionmaker

from app.agents.calls import Agents, LeasesAnswer
from app.services.lease_changes import notice_changes
from app.services.lease_registrations import LeaseRegistrations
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
        # The start has a list of its own, the reconcile's.
        self._due_at = clock() + every
        supervisor.register_job(
            LEASES, needs_controller=False, reconcile=lambda db: self.ask()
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
        transaction open.

        Raises:
            ControllerUnreachable: Agents did not answer
        """
        listed = self._registrations.bring_in_line()
        return self._agents.take_leases(HOLDER, listed.number, listed.leases)

    def _send(self, handle: LoopHandle) -> None:
        self.send()

    def _on_the_tick(self, db: Session) -> None:
        now = self._clock()
        if now >= self._due_at:
            self._due_at = now + self._every
            self.ask()
