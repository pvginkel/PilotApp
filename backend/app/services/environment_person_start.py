"""Pilot's start of an environment for a person: the picker's pick and the
Environments popup's Start and Retry, of any environment of the fleet, the
operator's and the managed ones alike (F183.1, F183.3 to F183.5, F183.7; DB
683).

One start per environment is under way at a time in the process: a start
asked while one is joins it, and every asker learns the same end. It runs on a
thread of its own, never the asker's, so it carries on once the screen that
asked for it is left. A start a restart cut short is under way nowhere: the
next ask starts it anew. An environment the fleet has coming up already, from
anyone's start, is waited on and never started again, since KubeCoder's start
of one coming up supersedes its bring-up. The asker learns what it needs:
that KubeCoder accepted the start (`StartUnderWay.accepted`), for the popup's
Start (F177.6), or the start's end (`StartUnderWay.ended`), for a pick
(F176.7). A request asks (`PersonStart.ask`) and is answered once KubeCoder
has accepted the start, at once for one found running; every start's end is
told to every person's connections, as `environment_start_ended`, since a
pick waits on it longer than a request is held (F183.1: "every screen
showing the environment showing the same start at the same point").

Each ask stamps the environment's `started_for_person_at` with its moment,
whether the environment was stopped or found running, a join's ask included,
in a transaction of its own committed before the start goes on; the row is
made on Pilot's first touch of the environment (DB 683; decision 95, "Every
pick counts"). The start is the core's (`EnvironmentService`), for a use of
its own (`ForPerson`). It takes no claim, so it sets none of
`server_started_at`, `stop_due_at` and `started_pod_at` (DB 233), and it takes
no slot and passes no gate (F183.2). The room it makes at the node's cap is
every room's, but it also passes over an environment a person is in now and
one a Session of Pilot's holds, `running`, `starting` or `held` there: a turn
in flight or a held start (F183.5).

A start fails in the controller's words alone (F183.4):

- one that settles in error, the title of its newest error issue;
- one refused at the node's cap once room has been tried, the refusal's
  title, as any other refusal;
- one deleted meanwhile, "It was deleted";
- while the controller does not answer, "the controller does not answer", at
  once where the outage already holds (F183.2);
- "Failed" where the controller gives none, one stopped meanwhile among them.

The failure waits on nobody, and the environment's error stays KubeCoder's.
"""

import logging
import threading
from concurrent.futures import Future
from datetime import UTC, datetime
from typing import TYPE_CHECKING

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core_exceptions import ExternalServiceException
from app.models import Environment
from app.schemas.environments import PersonStartSchema, PersonStartState
from app.services.controller_client import ControllerClient
from app.services.controller_outage import ControllerOutage
from app.services.controller_shapes import (
    ControllerEnvironment,
    ControllerProblem,
    ControllerProblemType,
    ControllerUnreachable,
    EnvironmentStatus,
    ReportedEnvironment,
)
from app.services.environment_service import (
    EnvironmentService,
    StartUse,
    holding_there,
    in_use_now,
)
from app.services.every_person import tell_every_person
from app.services.sse_connection_manager import SSEConnectionManager

if TYPE_CHECKING:
    from app.services.container import ServiceContainer

logger = logging.getLogger(__name__)

UNANSWERED = "the controller does not answer"
DELETED = "It was deleted"
FAILED = "Failed"

EVENT_NAME = "environment_start_ended"
"""The SSE event a start's end travels as, `PersonStartSchema`'s shape,
`running` or `failed`."""

ACCEPTANCE_WAIT_SECONDS = 10.0
"""How long an ask waits for KubeCoder to accept the start, which waits out
the room made at the node's cap, before it answers `waiting`."""

_COMING_UP = ("provisioning", "starting")
_DELETED_PROBLEMS = (ControllerProblemType.NOT_FOUND, ControllerProblemType.CONFLICT)
"""The refusals of a start's calls for an environment deleted meanwhile:
`404`, and the start's `409 conflict`, which KubeCoder answers for a
`deleting` one alone."""


class PersonStartFailed(ExternalServiceException):
    """A start for a person failed, its reason the controller's (F183.4)."""

    def __init__(
        self,
        env_id: str,
        reason: str,
        *,
        status: EnvironmentStatus | None = None,
        problem: ControllerProblem | None = None,
    ) -> None:
        """Keep what a screen says of the failure.

        Args:
            env_id: The environment
            reason: The failure's words
            status: The status the environment came to rest in, where it
                did; `stopped` for one stopped meanwhile, which takes a
                pick's screen back to its list (F176.7)
            problem: The controller's refusal, where one failed the start;
                its title and detail are a toast's cause (F177.12)
        """
        self.env_id = env_id
        self.reason = reason
        self.status = status
        self.problem = problem
        super().__init__(f"start environment {env_id} for a person", reason)

    @property
    def unanswered(self) -> bool:
        """Whether it failed because the controller did not answer, which a
        pick fails on at once and a Session's start is held on (F183.2)."""
        return self.reason == UNANSWERED


class StartUnderWay:
    """One start of an environment for a person, which every asker meanwhile
    joins."""

    def __init__(self, env_id: str) -> None:
        self.env_id = env_id
        self._accepted: Future[None] = Future()
        self._ended: Future[ControllerEnvironment] = Future()

    def accepted(self, timeout: float | None = None) -> None:
        """Return once KubeCoder has accepted the start, found the environment
        running, or the start found it coming up already.

        Raises:
            PersonStartFailed: The start failed first
            TimeoutError: `timeout` seconds ran out first
        """
        self._accepted.result(timeout)

    def ended(self, timeout: float | None = None) -> ControllerEnvironment:
        """The environment as the start left it, `running`.

        Raises:
            PersonStartFailed: The start failed
            TimeoutError: `timeout` seconds ran out first
        """
        return self._ended.result(timeout)

    def came_up(self) -> bool:
        """Whether the start has ended with the environment running."""
        return self._ended.done() and self._ended.exception() is None

    def accept(self) -> None:
        """KubeCoder accepted the start, or it needs none; once is enough."""
        if not self._accepted.done():
            self._accepted.set_result(None)

    def end(self, outcome: ControllerEnvironment | Exception) -> None:
        """The start ended: the environment it left running, or its failure,
        which also fails an acceptance not yet learned. The end is set before
        the acceptance, so that an asker the acceptance wakes finds it."""
        if isinstance(outcome, Exception):
            self._ended.set_exception(outcome)
            if not self._accepted.done():
                self._accepted.set_exception(outcome)
            return
        self._ended.set_result(outcome)
        self.accept()


class ForPerson(StartUse):
    """The use of a start for a person: its bring-up accepts the start under
    way and takes no claim; its room keeps an environment a person is in now
    and one a Session of Pilot's holds; its failure is worded as the
    controller's (F183.4)."""

    def __init__(self, start: StartUnderWay) -> None:
        """Keep the start the use's bring-up tells.

        Args:
            start: Learns that KubeCoder accepted the bring-up
        """
        self._start = start

    def scheduled(self, env_id: str) -> None:
        self._start.accept()

    def settled(self, env_id: str, environment: ControllerEnvironment) -> None:
        # A start found running is accepted by its end, which follows at once,
        # so that its asker learns it running.
        return

    def keeps(
        self, db: Session, environment: ReportedEnvironment, read_at: datetime
    ) -> bool:
        return in_use_now(environment, read_at) or bool(
            db.scalar(select(holding_there(environment.env_id)))
        )

    def refused(self, env_id: str, problem: ControllerProblem) -> Exception:
        return PersonStartFailed(env_id, problem.title, problem=problem)

    def reset_refused(self, env_id: str, problem: ControllerProblem) -> Exception:
        return self.refused(env_id, problem)

    def stop_failed(self, env_id: str, stopped: ControllerEnvironment) -> Exception:
        return _came_to_rest(env_id, stopped)

    def failed(self, env_id: str, settled: ControllerEnvironment) -> Exception:
        return _came_to_rest(env_id, settled)


class PersonStart:
    """Starts environments for people, one start under way per
    environment."""

    def __init__(
        self,
        container: "ServiceContainer",
        environment_service: EnvironmentService,
        outage: ControllerOutage,
        sse_connection_manager: SSEConnectionManager,
    ) -> None:
        """Keep the core and the outage.

        Args:
            container: Gives the stamp its session and the start the client
            environment_service: Brings the environment up
            outage: Fails a start at once while the controller does not
                answer
            sse_connection_manager: Every person's connections, told of each
                start's end
        """
        self._container = container
        self._environments = environment_service
        self._outage = outage
        self._manager = sse_connection_manager
        self._lock = threading.Lock()
        self._under_way: dict[str, StartUnderWay] = {}

    def ask(
        self, env_id: str, timeout: float = ACCEPTANCE_WAIT_SECONDS
    ) -> PersonStartSchema:
        """Start the environment for a person, or join its start under way,
        and answer once KubeCoder has accepted it, the start has failed, or
        `timeout` seconds ran out.

        Returns:
            The start as it stands: `running` where it has ended with the
            environment running, at once for one found running; `failed`
            where it failed before KubeCoder accepted it; `accepted` once
            KubeCoder has; `waiting` where it has not yet. The end of one
            `accepted` or `waiting` is told as `environment_start_ended`
        """
        start = self.start(env_id)
        try:
            start.accepted(timeout)
        except PersonStartFailed as failure:
            return _answer(env_id, "failed", failure)
        except TimeoutError:
            return _answer(env_id, "waiting")
        return _answer(env_id, "running" if start.came_up() else "accepted")

    def start(self, env_id: str) -> StartUnderWay:
        """Start the environment for a person, or join its start under way,
        its use stamped either way.

        Returns:
            The start, under way on a thread of its own; one that failed at
            the ask, while the controller does not answer or for an
            environment it does not have, has ended
        """
        with self._lock:
            joined = self._under_way.get(env_id)
        if joined is None and self._outage.holds:
            return _ended(env_id, PersonStartFailed(env_id, UNANSWERED))
        try:
            self._stamp(env_id)
        except ExternalServiceException as error:
            return _ended(env_id, _worded(env_id, error))
        with self._lock:
            start = self._under_way.get(env_id)
            if start is not None:
                return start
            start = self._under_way[env_id] = StartUnderWay(env_id)
        threading.Thread(
            target=self._run,
            args=(start,),
            name=f"person-start-{env_id}",
            daemon=True,
        ).start()
        return start

    def _stamp(self, env_id: str) -> None:
        """`started_for_person_at` set to now, committed in a transaction of
        its own: a request asks, whose session is the container's."""
        db: Session = self._container.session_maker()()
        try:
            self._environments.ensure_environment(db, env_id)
            db.execute(
                update(Environment)
                .where(Environment.id == env_id)
                .values(started_for_person_at=datetime.now(UTC))
            )
            db.commit()
        finally:
            db.close()

    def _run(self, start: StartUnderWay) -> None:
        env_id = start.env_id
        outcome: ControllerEnvironment | Exception
        try:
            outcome = self._bring_up(start)
        except ExternalServiceException as error:
            outcome = _worded(env_id, error)
            logger.info(
                "The start of environment %s for a person failed: %s",
                env_id,
                outcome.reason,
            )
        except Exception as error:
            logger.exception("The start of environment %s for a person raised", env_id)
            outcome = error
        # Off the list before its askers learn the end: an ask after that
        # starts the environment anew. The end is told before they learn it,
        # so that nothing of the start runs once they have.
        with self._lock:
            del self._under_way[env_id]
        try:
            self._tell(env_id, outcome)
        finally:
            start.end(outcome)

    def _tell(self, env_id: str, outcome: ControllerEnvironment | Exception) -> None:
        """The start's end, told to every person's connections."""
        if isinstance(outcome, ControllerEnvironment):
            told = _answer(env_id, "running")
        elif isinstance(outcome, PersonStartFailed):
            told = _answer(env_id, "failed", outcome)
        else:
            told = _answer(env_id, "failed", PersonStartFailed(env_id, FAILED))
        tell_every_person(
            self._container,
            self._manager,
            told.model_dump(mode="json"),
            EVENT_NAME,
            "environment",
        )

    def _bring_up(self, start: StartUnderWay) -> ControllerEnvironment:
        env_id = start.env_id
        use = ForPerson(start)
        if self._client().get_environment(env_id).status in _COMING_UP:
            logger.info(
                "Environment %s is coming up already: its start for a person "
                "waits on it",
                env_id,
            )
            start.accept()
            return self._environments.settle(env_id, use)
        return self._environments.start(env_id, use)

    def _client(self) -> ControllerClient:
        client: ControllerClient = self._container.controller_client()
        return client


def _came_to_rest(env_id: str, environment: ControllerEnvironment) -> PersonStartFailed:
    """The failure of a bring-up that came to rest other than `running`."""
    if environment.status == "deleting":
        return PersonStartFailed(env_id, DELETED, status=environment.status)
    errors = [issue for issue in environment.issues if issue.severity == "error"]
    # The list is in the order KubeCoder recorded each: the last is the newest.
    reason = errors[-1].title if errors else FAILED
    return PersonStartFailed(env_id, reason, status=environment.status)


def _worded(env_id: str, error: ExternalServiceException) -> PersonStartFailed:
    """The failure of a start a call of the controller's failed."""
    if isinstance(error, PersonStartFailed):
        return error
    if isinstance(error, ControllerUnreachable):
        return PersonStartFailed(env_id, UNANSWERED)
    if isinstance(error, ControllerProblem):
        if error.problem_type in _DELETED_PROBLEMS:
            return PersonStartFailed(env_id, DELETED, problem=error)
        return PersonStartFailed(env_id, error.title, problem=error)
    return PersonStartFailed(env_id, FAILED)


def _answer(
    env_id: str, state: PersonStartState, failure: PersonStartFailed | None = None
) -> PersonStartSchema:
    """The start as it stands, in the browser's shape: a failure the
    controller gives no reason for has none."""
    problem = None if failure is None else failure.problem
    return PersonStartSchema(
        env_id=env_id,
        state=state,
        reason=None if failure is None or failure.reason == FAILED else failure.reason,
        status=None if failure is None else failure.status,
        title=None if problem is None else problem.title,
        detail=None if problem is None else problem.detail,
    )


def _ended(env_id: str, failure: PersonStartFailed) -> StartUnderWay:
    """A start that failed at the ask."""
    start = StartUnderWay(env_id)
    start.end(failure)
    return start
