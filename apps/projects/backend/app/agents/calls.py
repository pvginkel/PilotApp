"""The calls that the rest of `app/` makes of Agents' side, and their shapes: all
of it that a module outside may import, and what Agents' client package holds once
Agents is an app of its own."""

import uuid
from collections.abc import Collection, Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from typing import TYPE_CHECKING

from pilot_platform.events.stream import EventStream
from sqlalchemy.orm import Session

from app.agents.controller_shapes import (
    ControllerEnvironment,
    EnvironmentStatus,
    FileContent,
)
from app.agents.environment_answers import (
    DELETED,
    ENVIRONMENT_CHANGED,
    FAILED,
    GONE,
    LEAVING,
    UNANSWERED,
    EnvironmentAnswer,
    EnvironmentClosed,
    EnvironmentStartFailed,
    FleetAnswer,
    GivenEnvironment,
    LeaseUnknown,
    PersonStartAnswer,
    PersonStarted,
    PersonStartFailed,
    PersonStartState,
    StreamedEnvironment,
    StreamedSession,
    ToldEnvironment,
)
from app.agents.environment_rows import as_it_is, put, report_first
from app.agents.fleet_shapes import (
    EditorState,
    EnvironmentMode,
    Fleet,
    FleetEnvironment,
    IssueSeverity,
    SetupOverall,
    SetupStepStatus,
)
from app.agents.lease_answers import (
    EnvironmentLease,
    LeasesAnswer,
    LeaseStrength,
    ListedLease,
)
from app.agents.lease_rows import leases_on, take_list
from app.agents.models import EVENTS
from app.agents.repository_index_service import RepositoryIndex, RepositoryIndexService
from app.services.controller_problems import ControllerUnreachable

if TYPE_CHECKING:
    from app.agents.controller_environments import ControllerEnvironments
    from app.agents.environment_acts import EnvironmentActs
    from app.agents.environment_folders import EnvironmentFolders
    from app.agents.environment_person_start import PersonStart
    from app.agents.environment_service import EnvironmentService
    from app.agents.events import AgentsEventStream
    from app.agents.fleet_consumer import FleetConsumer
    from app.agents.fleet_view import FleetView
    from app.agents.lease_acts import LeaseActs
    from app.agents.lease_starts import LeaseStarts
    from app.services.container import ServiceContainer

__all__ = [
    "DELETED",
    "ENVIRONMENT_CHANGED",
    "FAILED",
    "GONE",
    "LEAVING",
    "UNANSWERED",
    "Agents",
    "EditorState",
    "EnvironmentAnswer",
    "EnvironmentClosed",
    "EnvironmentLease",
    "EnvironmentMode",
    "EnvironmentStartFailed",
    "EnvironmentStatus",
    "FileContent",
    "Fleet",
    "FleetAnswer",
    "FleetEnvironment",
    "GivenEnvironment",
    "IssueSeverity",
    "LeaseStrength",
    "LeaseUnknown",
    "LeasesAnswer",
    "ListedLease",
    "PersonStartAnswer",
    "PersonStartFailed",
    "PersonStartState",
    "PersonStarted",
    "RepositoryIndex",
    "SetupOverall",
    "SetupStepStatus",
    "StreamedEnvironment",
    "StreamedSession",
    "ToldEnvironment",
]


class Agents:
    """Agents, as the rest of `app/` calls it. It may be called from any thread.

    What KubeCoder refuses reaches the caller as KubeCoder worded it, a
    ControllerProblem where its callers switch on it. A call with no answer at
    all raises ControllerUnreachable, the outage on, whether it is KubeCoder that
    is silent or Agents: a caller takes the two for one silence. It may make any
    call again.

    A call on an environment has a transaction of its own, so it comes before its
    caller's or behind the commit of that. Its answer has the environment as it is,
    with its leases, and the number of the newest event, and a copy that is newer than
    that number keeps what it has.

    A file's path is absolute, under the environment's `/work`. A call on a file
    goes to KubeCoder alone, which reads and writes a stopped environment's files
    too, and touches no table, so it may stand in the caller's transaction.
    """

    def __init__(self, container: "ServiceContainer") -> None:
        """
        Args:
            container: Gives each call the service that answers it, at the call, so
                that Agents is built without a controller, and its transactions
        """
        self._container = container

    @property
    def event_stream(self) -> EventStream:
        """Agents' events, for whoever follows them: the stream itself, while Agents
        is a part of this app and has no address of its own."""
        stream: AgentsEventStream = self._container.agents_event_stream()
        return stream.stream

    def environment(self, env_id: str, *, afresh: bool = False) -> EnvironmentAnswer:
        """The environment as it is, asked of KubeCoder where Agents has none of it, and
        with `afresh` in any case. One that Agents has as gone is asked for too, and
        KubeCoder's refusal is the answer.

        Raises:
            ControllerProblem: `not-found` where KubeCoder has none
        """
        if not afresh:
            known = self.known_environment(env_id)
            if known is not None and known.environment.state != GONE:
                return known
        return self._reported(self._client().get_environment(env_id))

    def known_environment(self, env_id: str) -> EnvironmentAnswer | None:
        """The environment as Agents has it, KubeCoder not asked; None where Agents
        has none of it."""
        with self._transaction() as db:
            return as_it_is(db, env_id)

    def settling_environment(self, env_id: str, wait_ms: int) -> EnvironmentAnswer:
        """The environment as KubeCoder has it once it has come to rest, or once
        `wait_ms` ran out, whichever is first; with 0, as it has it now. Its state is
        KubeCoder's, which the fleet's stream may not have told Agents of yet.

        Raises:
            ControllerProblem: `not-found` where KubeCoder has none
        """
        with self._transaction() as db:
            # Read before the wait: KubeCoder's word at its end is newer than every
            # event up to here, and one that comes during the wait is still to be taken.
            as_of = EVENTS.up_to(db)
        report = self._client().get_environment(
            env_id, wait="settled" if wait_ms else None, wait_ms=wait_ms
        )
        with self._transaction() as db:
            leases = leases_on(db, env_id)
        return EnvironmentAnswer(
            ToldEnvironment(
                id=report.env_id,
                name=report.name or report.env_id,
                repo=report.repo,
                state=report.status,
            ),
            as_of,
            leases,
        )

    def stale_images(self, env_id: str) -> tuple[str, ...]:
        """The images of the environment's pod that there is a newer one of by now, each by
        the name of what carries it there; none where it has no pod. One that the registry
        said nothing of is none of them. Read from KubeCoder now, and it touches no table,
        so it may stand in the caller's transaction.

        Raises:
            ControllerProblem: `not-found` where KubeCoder has none
        """
        return tuple(image.name for image in self._client().image_drift(env_id).stale)

    def last_said(self, env_id: str) -> StreamedEnvironment:
        """What KubeCoder's stream of the fleet last said of the environment, from
        memory: it touches no table, so it may stand in the caller's transaction."""
        fleet: FleetConsumer = self._container.fleet_consumer()
        environment = fleet.environment(env_id)
        sessions = fleet.sessions(env_id)
        pod = None if environment is None else environment.pod
        return StreamedEnvironment(
            status=None if environment is None else environment.status,
            restart_count=None if pod is None else pod.restart_count,
            sessions=None
            if sessions is None
            else tuple(StreamedSession(view.name, view.working) for view in sessions),
        )

    def fleet(self) -> Fleet:
        """The fleet as a page shows it, from memory, as `last_said`."""
        view: FleetView = self._container.fleet_view()
        return view.fleet()

    def folders(self, env_id: str) -> list[str]:
        """The folders a session of the environment may launch in, whatever its
        status, each an absolute path, the configured one first where KubeCoder leaves
        it out. Read from KubeCoder now."""
        folders: EnvironmentFolders = self._container.environment_folders()
        return folders.read(env_id)

    def repository_index(self, text: str | None = None) -> RepositoryIndex:
        """Where each repository of the fleet sits, read from KubeCoder now; with
        `text`, of the repositories whose name holds it, case-blind.

        Raises:
            InvalidOperationException: No controller is configured
        """
        index: RepositoryIndexService = self._container.repository_index_service()
        return index.index(text)

    def recent_repositories(self) -> list[str]:
        """The last ten repositories that KubeCoder made an environment of,
        `owner/Name`, the latest first."""
        return self._client().recent_repositories()

    def search_repositories(self, query: str) -> list[str]:
        """The repositories that KubeCoder's fuzzy search finds for `query`,
        `owner/Name`, the best first."""
        return self._client().search_repositories(query)

    def start_for_person(self, env_id: str) -> PersonStartAnswer:
        """Start the environment for a person, or join its start under way, its use
        stamped either way, and answer once KubeCoder has accepted it, it has failed, or
        KubeCoder has taken too long to say. The start carries on behind the answer, and
        its end is told to the pages. It takes no claim. One that failed is an answer,
        KubeCoder's silence too."""
        starts: PersonStart = self._container.environment_person_start()
        start = starts.ask(env_id)
        return PersonStartAnswer(start, self.known_environment(env_id))

    def bring_up_for_person(self, env_id: str) -> EnvironmentAnswer:
        """`start_for_person`, for a caller that waits until the environment is up, an
        hour at the most.

        Raises:
            ControllerUnreachable: The controller did not answer, before the start was
                asked, during its bring-up or in a start it joined
            PersonStartFailed: The start failed otherwise, in the controller's words
        """
        starts: PersonStart = self._container.environment_person_start()
        try:
            return self._reported(starts.start(env_id).ended())
        except PersonStartFailed as failure:
            if failure.unanswered:
                raise ControllerUnreachable(
                    f"start environment {env_id}", failure.reason
                ) from failure
            raise

    def stop_environment(self, env_id: str) -> EnvironmentAnswer:
        """Stop the environment for a person, any environment of the fleet, whoever
        needs it. This and each act below is answered once KubeCoder has taken it, and
        waits for nothing that follows: what it does to the environment, the events
        tell."""
        return self._reported(self._acts().stop(env_id))

    def kill_environment(self, env_id: str) -> EnvironmentAnswer:
        """Stop the environment from any status, its pod removed at once."""
        return self._reported(self._acts().kill(env_id))

    def restart_environment(self, env_id: str) -> EnvironmentAnswer:
        """Restart the running environment onto a new pod."""
        return self._reported(self._acts().restart(env_id))

    def reset_environment(self, env_id: str) -> EnvironmentAnswer:
        """Wipe the stopped environment's storage and bring it up again."""
        return self._reported(self._acts().reset(env_id))

    def rename_environment(self, env_id: str, name: str) -> EnvironmentAnswer:
        """Rename the environment to `name` as typed, under KubeCoder's rules; a blank
        one clears its name, its id standing for it."""
        return self._reported(self._acts().rename(env_id, name))

    def delete_environment(self, env_id: str) -> EnvironmentAnswer | None:
        """Delete the environment; one already gone is deleted. None where Agents has
        none of it."""
        self._acts().delete(env_id)
        return self.known_environment(env_id)

    def create_environment(self, repo: str) -> EnvironmentAnswer:
        """Create an environment of `repo`, `owner/Name`, that no client manages, with no
        name. A second call makes a second one."""
        return self._reported(self._acts().create(repo))

    def take_leases(
        self, holder: str, number: int, leases: Collection[ListedLease]
    ) -> LeasesAnswer:
        """These are all the leases of the app `holder`: each that it had and that isn't
        among them is released, all of them where there are none. There is no other call
        for a lease.

        `number` is above that of each earlier list of the holder's. One that isn't
        changes nothing, and the answer says so: a newer one was taken meanwhile.

        A lease of the pool's keeps the environment that Agents gave it, whatever the
        list says of that."""
        environments: EnvironmentService = self._container.environment_service()
        with self._transaction() as db:
            return take_list(db, holder, number, leases, environments.arm)

    def give_environment(
        self, lease_id: uuid.UUID, *, afresh_for: str
    ) -> GivenEnvironment:
        """Give a lease from the pool its environment, for a start in a tree made afresh,
        and answer once it has its name: the one that the lease has, else a free one, else
        one that is created. One that is being deleted or gone is replaced. Only
        `bring_up_environment` waits for it to run.

        `afresh_for` is the holder's id of this try, the same one however often the call is
        made for it. Which try a tree was last made for stays with the lease.

        Raises:
            LeaseUnknown: Agents has no such lease: a list with it comes first
            ControllerProblem: The controller refused the create or the name
        """
        starts: LeaseStarts = self._container.lease_starts()
        given = starts.give(lease_id, afresh_for)
        return GivenEnvironment(self._as_it_now_is(given.env_id), given.is_fresh)

    def bring_up_environment(
        self, env_id: str, lease_id: uuid.UUID | None, *, afresh_for: str | None = None
    ) -> EnvironmentAnswer:
        """Bring up the environment that a lease is on, and answer once it runs, an hour
        later at the most. With `afresh_for`, one from the pool whose tree was not made for
        that try yet is reset for it, which ends whatever runs there. Any other is started
        as it stands, and is asked for nothing where it runs or is coming up.

        `lease_id` is None for a start that no lease is for: a session's in an environment
        that the app ran itself once.

        Raises:
            LeaseUnknown: Agents has no such lease there: a list with it comes first
            EnvironmentClosed: The app that runs it has closed it for starts, in its words.
                A start that no lease is for is not refused
            EnvironmentStartFailed: The controller refused the start or the reset, or the
                environment came to rest otherwise than running
        """
        starts: LeaseStarts = self._container.lease_starts()
        starts.bring_up(env_id, lease_id, afresh_for)
        return self._as_it_now_is(env_id)

    def leave_environment(
        self,
        env_id: str,
        next_lease_id: uuid.UUID | None = None,
        *,
        afresh_for: str | None = None,
    ) -> None:
        """An environment that was created for a start which moved on before it was the
        start's. The lease `next_lease_id` has it where that one waits for one, or has it
        already, as if it had been made for its try `afresh_for`. Else it is stopped at
        once, unless somebody has it or a lease that waits will get it."""
        starts: LeaseStarts = self._container.lease_starts()
        starts.leave(env_id, next_lease_id, afresh_for)

    def create_for_holder(
        self, lease_id: uuid.UUID, repo: str, name: str
    ) -> EnvironmentAnswer:
        """Create an environment of `repo`, `owner/Name`, under a lease that names neither
        an environment nor a repository, for the app that holds it to run by itself, and
        answer once KubeCoder has taken it, before its bring-up is over (`wait_until_up`).
        It is the lease's from then on, so a second call gives the same one and creates
        nothing; one that is being deleted or gone by then is replaced.

        This and the five calls below are what an app does with an environment that it runs.
        They go whatever leases there are, and while it is closed for starts.

        Raises:
            LeaseUnknown: Agents has no such lease: a list with it comes first
            ControllerProblem: The controller refused it, `name-conflict` where the fleet
                holds the name
        """
        return self._as_it_now_is(self._holders_acts().create(lease_id, repo, name))

    def wait_until_up(self, env_id: str) -> EnvironmentAnswer:
        """The environment once the bring-up that Pilot asked for there is over, an hour
        later at the most.

        Raises:
            EnvironmentStartFailed: It came to rest otherwise than running
        """
        self._holders_acts().wait_until_up(env_id)
        return self._as_it_now_is(env_id)

    def reset_for_holder(self, env_id: str) -> EnvironmentAnswer:
        """Wipe the environment's storage and bring it up again, stopped first whatever runs
        there, and answer once it is up, an hour later at the most. A second call does all
        of it once more.

        Raises:
            EnvironmentStartFailed: The controller refused the reset, or the environment
                came to rest otherwise than running
        """
        self._holders_acts().reset(env_id)
        return self._as_it_now_is(env_id)

    def restart_for_holder(self, env_id: str) -> EnvironmentAnswer:
        """Restart the running environment onto a new pod, whose images are read afresh, and
        answer once that is up, an hour later at the most. A second call restarts it once
        more.

        Raises:
            ControllerProblem: The controller refused it, `conflict` for one that does not
                run
        """
        self._holders_acts().restart(env_id)
        return self._as_it_now_is(env_id)

    def stop_for_holder(self, env_id: str) -> EnvironmentAnswer | None:
        """Stop an environment that another takes the place of, so that nothing of Pilot's
        stops it again. None where KubeCoder has none of it."""
        stopped = self._holders_acts().stop(env_id)
        return None if stopped is None else self._reported(stopped)

    def move_everything(self, env_id: str, to_env_id: str) -> EnvironmentAnswer:
        """Move everything that is bound to one environment to another, which is the answer.
        What Agents has bound to one is the leases on it, whoever holds them. Where its own
        are to be is the word of each holder's next list."""
        self._holders_acts().move(env_id, to_env_id)
        return self._as_it_now_is(to_env_id)

    def close_for_starts(self, env_id: str, words: str) -> EnvironmentAnswer | None:
        """Have every start under a lease there refused from here on, with these words of the
        app that runs it, until that opens it again. What it asks for itself goes on, and so
        does a start for a person. None where Agents has none of the environment."""
        self._holders_acts().close(env_id, words)
        return self.known_environment(env_id)

    def open_for_starts(self, env_id: str) -> EnvironmentAnswer | None:
        """Let starts under a lease in again. None where Agents has none of the
        environment."""
        self._holders_acts().open(env_id)
        return self.known_environment(env_id)

    def put_environment(
        self, env_id: str, name: str, *, own_from: str | None = None
    ) -> EnvironmentAnswer:
        """Have an environment that KubeCoder was never asked for, for the testing
        endpoints and the dev seed: as a report of KubeCoder's would leave it, in no
        state. With `own_from`, one of Pilot's own that was created from that repository
        and is exempt from the node's cap, as one that an app runs itself is."""
        with self._transaction() as db:
            exempt = own_from is not None
            put(db, env_id, name, own_from, exempt, datetime.now(UTC))
        return self._as_it_now_is(env_id)

    def _reported(self, report: ControllerEnvironment) -> EnvironmentAnswer:
        """The environment as Agents has it, its row made from KubeCoder's report where
        there is none. One that is there may have a newer report than this one, which
        came beside the fleet's stream, and is left as it is."""
        with self._transaction() as db:
            report_first(db, report, datetime.now(UTC))
        # Behind the commit, so that the number has the event of a first row.
        return self._as_it_now_is(report.env_id)

    def _as_it_now_is(self, env_id: str) -> EnvironmentAnswer:
        """An environment that Agents has."""
        answer = self.known_environment(env_id)
        assert answer is not None
        return answer

    def _client(self) -> "ControllerEnvironments":
        client: ControllerEnvironments = self._container.controller_environments()
        return client

    def _holders_acts(self) -> "LeaseActs":
        acts: LeaseActs = self._container.lease_acts()
        return acts

    def _acts(self) -> "EnvironmentActs":
        acts: EnvironmentActs = self._container.environment_acts()
        return acts

    @contextmanager
    def _transaction(self) -> Iterator[Session]:
        db: Session = self._container.session_maker()()
        try:
            yield db
            db.commit()
        finally:
            db.close()

    def read_file(self, env_id: str, path: str) -> FileContent:
        """The file at `path`, whole."""
        return self._client().read_file(env_id, path)

    def write_file(self, env_id: str, path: str, data: bytes) -> str:
        """The file at `path` overwritten whole with `data`, or made, with the
        folders it needs. The SHA-256 of what was written."""
        return self._client().write_file(env_id, path, data)

    def delete_file(self, env_id: str, path: str) -> None:
        """The file at `path` deleted; one that is not there, or whose
        environment is not, is deleted already."""
        self._client().delete_file(env_id, path)

    def list_folder_files(self, env_id: str, path: str) -> list[str]:
        """The path of every file under the folder at `path`, its subfolders'
        too, in path order, each named through the folder."""
        return self._client().list_folder_files(env_id, path)

    def check_folder(self, env_id: str, path: str) -> None:
        """Returns where a folder is at `path`, and is refused where none is:
        `not-found`, or `not-a-directory` for a file."""
        self._client().check_folder(env_id, path)
