"""Room made at the node's cap: one environment stopped for a bring-up the
cap refused, and the bring-up made once more (design 6; F171.5, F143.5,
F170.3; DB 649's second case).

The rules that protect the most: one of Pilot's pool someone is in now is
never stopped (F171.4; `test_one_of_the_pool_someone_is_in_now_is_passed_over`),
nor one the claim's stop may not stop; one of the operator's that KubeCoder's
timer pick would not take is never stopped
(`test_one_the_timer_pick_would_not_take_is_never_stopped`); a session working
there passes either over; and one refused bring-up stops one environment,
bring-ups refused at once each a different one
(`test_two_bring_ups_refused_at_once_each_stop_a_different_one`)."""

from collections.abc import Callable
from datetime import UTC, datetime, timedelta

import pytest
from flask import Flask
from sqlalchemy.orm import Session
from werkzeug.wrappers import Request, Response

from app.agents.controller_shapes import ControllerEnvironment, EnvironmentStatus
from app.agents.environment_room import EnvironmentRoom
from app.agents.environment_service import ClaimedStart
from app.database import scoped_session
from app.models.reference import SessionState
from app.services.container import ServiceContainer
from app.services.controller_problems import ControllerProblem, ControllerProblemType
from app.services.controller_session_shapes import HeadlessCreateRequest
from app.services.fake_controller import FakeController
from tests.support.environments import (
    NO_CLAIM,
    REPO,
    UnclaimedUse,
    agent_session,
    chat_run,
    claim_of,
    environment_row,
    idle_pool_environment,
    invented_project,
    names_the_store,
    reported_environment,
)
from tests.support.fake_controller import (
    ControllerClient,
    ServedFakeController,
    SlowStop,
    client_of,
)
from tests.support.locks import Outcome, in_thread, lock_waits
from tests.support.supervisor import listening, wait_until

ROOM_LOGGER = "app.agents.environment_room"
WAIT = "?wait=settled&waitMs=3600000"
CREATE = "POST /environments"
LISTED = "GET /environments"
TIMERS = "GET /timers"
SOONER = "pool-sooner"
LATER = "pool-later"
"""Two environments of Pilot's pool idle under the claim, due in that order."""
OLDER = "yours-older"
NEWER = "yours-newer"
"""Two environments of the operator's, last used in that order."""


def _room(container: ServiceContainer) -> EnvironmentRoom:
    """The room made over the container's services as they stand now, the
    store among them."""
    return EnvironmentRoom(
        container=container,
        environment_service=container.environment_service(),
        environment_store=container.environment_store(),
    )


def _create(
    container: ServiceContainer, client: ControllerClient
) -> ControllerEnvironment:
    """A create of Pilot's, admitted through the room made by the claim's
    use's rule."""
    return _room(container).admitted(
        lambda: client.environments.create_environment(REPO),
        ClaimedStart(container.environment_service()),
    )


def _yours(
    fake: FakeController,
    env_id: str,
    used: datetime | None = None,
    *,
    managed_by: str | None = None,
    exempt: bool = False,
) -> None:
    """A running environment of the operator's, last used by KubeCoder's count
    at `used`: managed by no client, unless `managed_by` names one."""
    fake.add_environment(env_id, status="running", managed_by=managed_by, exempt=exempt)
    fake.last_use(env_id, at=used)


def _for_person(db: Session, env_id: str, at: datetime) -> None:
    """Pilot started the environment for a person last at `at`, holding no
    claim on it."""
    reported_environment(db, env_id, started=False, for_person=at)


_now: list[datetime] = []


@pytest.fixture(autouse=True)
def _one_moment_per_test() -> None:
    """A test reads one moment, so a stamp and the line expected of it never
    straddle a second."""
    _now.clear()


def _hours_ago(hours: float) -> datetime:
    if not _now:
        _now.append(datetime.now(UTC).replace(microsecond=0))
    return _now[0] - timedelta(hours=hours)


def _stops(fake: FakeController) -> list[str]:
    return [call for call in fake.calls if call.endswith("/stop")]


def _working(client: ControllerClient, fake: FakeController, env_id: str) -> str:
    """A session working in the environment: a turn in flight there; its
    name."""
    name = client.sessions.create_headless_session(env_id, HeadlessCreateRequest()).name
    fake.busy(env_id, name)
    return name


def _stopped_for_room(env_id: str, used: datetime | None) -> str:
    return (
        f"Stopped environment {env_id} to make room at the node's cap, last used "
        f"{'never' if used is None else used.isoformat()}"
    )


class TestAdmitted:
    def test_a_bring_up_admitted_makes_no_room(
        self,
        container: ServiceContainer,
        controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        session: Session,
    ) -> None:
        idle_pool_environment(session, fake_controller, SOONER)

        _create(container, controller_client)

        assert fake_controller.calls == [CREATE]
        assert fake_controller.environment(SOONER).status == "running"

    def test_a_refusal_other_than_the_caps_is_raised_unretried(
        self,
        container: ServiceContainer,
        controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        session: Session,
    ) -> None:
        idle_pool_environment(session, fake_controller, SOONER)
        fake_controller.not_whitelisted("example")

        with pytest.raises(ControllerProblem) as raised:
            _create(container, controller_client)

        assert (
            raised.value.problem_type is ControllerProblemType.NAMESPACE_NOT_WHITELISTED
        )
        assert fake_controller.calls == [CREATE]

    def test_nothing_to_stop_leaves_the_refusal_as_it_came(
        self,
        container: ServiceContainer,
        controller_client: ControllerClient,
        fake_controller: ServedFakeController,
    ) -> None:
        fake_controller.capped()

        with listening(ROOM_LOGGER) as log:
            with pytest.raises(ControllerProblem) as raised:
                _create(container, controller_client)

        assert raised.value.problem_type is ControllerProblemType.ADMISSION_BLOCKED
        assert fake_controller.calls == [CREATE, LISTED]
        assert log.matching(r"Nothing to stop .*") == [
            "Nothing to stop to make room at the node's cap"
        ]

    def test_a_second_refusal_is_raised_and_one_environment_stopped(
        self,
        container: ServiceContainer,
        controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        session: Session,
    ) -> None:
        idle_pool_environment(
            session, fake_controller, SOONER, due_in=timedelta(minutes=10)
        )
        idle_pool_environment(session, fake_controller, LATER)
        fake_controller.capped(max_environments=0)

        with pytest.raises(ControllerProblem) as raised:
            _create(container, controller_client)

        assert raised.value.problem_type is ControllerProblemType.ADMISSION_BLOCKED
        assert _stops(fake_controller) == [f"POST /environments/{SOONER}/stop"]
        assert fake_controller.calls.count(CREATE) == 2

    def test_the_bring_up_is_made_again_once_the_one_stopped_reads_stopped(
        self, container: ServiceContainer, session: Session
    ) -> None:
        # The stop answers `stopping`, its pod holding its slot until the
        # settled read finds it `stopped`.
        fake = SlowStop()
        try:
            client = client_of(container, fake)
            idle_pool_environment(session, fake, SOONER)
            fake.capped()

            created = _create(container, client)
        finally:
            fake.close()

        assert created.status == "provisioning"
        assert fake.calls[-3:] == [
            f"POST /environments/{SOONER}/stop",
            f"GET /environments/{SOONER}{WAIT}",
            CREATE,
        ]

    @pytest.mark.parametrize("settles", ["running", "error"])
    def test_one_that_comes_to_rest_other_than_stopped_leaves_the_refusal(
        self, container: ServiceContainer, session: Session, settles: EnvironmentStatus
    ) -> None:
        fake = SlowStop(stop_settles_to=settles)
        try:
            client = client_of(container, fake)
            idle_pool_environment(session, fake, SOONER)
            fake.capped()

            with listening(ROOM_LOGGER) as log:
                with pytest.raises(ControllerProblem) as raised:
                    _create(container, client)
        finally:
            fake.close()

        assert raised.value.problem_type is ControllerProblemType.ADMISSION_BLOCKED
        assert fake.calls.count(CREATE) == 1
        assert log.matching(r"Environment .* is not made again") == [
            f"Environment {SOONER}, stopped to make room at the node's cap, is "
            f"{settles}: the refused bring-up is not made again"
        ]

    def test_two_bring_ups_refused_at_once_each_stop_a_different_one(
        self, committed_app: Flask
    ) -> None:
        container = committed_app.container
        fake = _StopHook()
        try:
            client = client_of(container, fake)
            with scoped_session(container) as db:
                idle_pool_environment(db, fake, SOONER, due_in=timedelta(minutes=10))
                idle_pool_environment(db, fake, LATER)
            fake.capped()
            other: list[Outcome] = []

            def other_refused() -> None:
                # Another process's create, refused while this one's pick
                # holds its turn, waits for it.
                other.append(in_thread(lambda: _create(container, client)))
                wait_until(lambda: lock_waits(container) >= 1, "the other pick's wait")

            fake.during_stop = other_refused
            _create(container, client)
            other[0].result()
        finally:
            fake.close()

        assert _stops(fake) == [
            f"POST /environments/{SOONER}/stop",
            f"POST /environments/{LATER}/stop",
        ]
        assert fake.calls.count(CREATE) == 4


class TestThePoolsPick:
    """First, one of Pilot's pool idle under the claim, the one due soonest
    (F88.1, F171.4)."""

    def test_the_one_due_soonest_is_stopped_its_claim_ended(
        self,
        container: ServiceContainer,
        controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        session: Session,
    ) -> None:
        idle_pool_environment(session, fake_controller, LATER)
        idle_pool_environment(
            session, fake_controller, SOONER, due_in=timedelta(minutes=10)
        )
        used = _hours_ago(1)
        fake_controller.last_use(SOONER, at=used)
        fake_controller.capped()

        with listening(ROOM_LOGGER) as log:
            created = _create(container, controller_client)

        assert created.status == "provisioning"
        assert fake_controller.calls == [
            CREATE,
            f"GET /environments/{SOONER}",
            f"GET /environments/{SOONER}/sessions",
            f"POST /environments/{SOONER}/stop",
            f"GET /environments/{SOONER}{WAIT}",
            CREATE,
        ]
        assert fake_controller.environment(SOONER).status == "stopped"
        assert fake_controller.environment(LATER).status == "running"
        assert claim_of(environment_row(session, SOONER)) == NO_CLAIM
        assert claim_of(environment_row(session, LATER))[2] is not None
        assert log.matching(r"Stopped environment .*") == [
            _stopped_for_room(SOONER, used)
        ]

    @pytest.mark.parametrize(("used", "for_person", "counted"), [(3, 1, 1), (1, 3, 1)])
    def test_its_stop_is_logged_with_its_last_use(
        self,
        container: ServiceContainer,
        controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        session: Session,
        used: float,
        for_person: float,
        counted: float,
    ) -> None:
        """The later of KubeCoder's last use and Pilot's latest start of it
        for a person (F171.2; DB 649)."""
        row = idle_pool_environment(session, fake_controller, SOONER)
        row.started_for_person_at = _hours_ago(for_person)
        session.flush()
        fake_controller.last_use(SOONER, at=_hours_ago(used))
        fake_controller.capped()

        with listening(ROOM_LOGGER) as log:
            _create(container, controller_client)

        assert log.matching(r"Stopped environment .*") == [
            _stopped_for_room(SOONER, _hours_ago(counted))
        ]

    def test_it_comes_before_the_operators(
        self,
        container: ServiceContainer,
        controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        session: Session,
    ) -> None:
        _yours(fake_controller, OLDER)
        idle_pool_environment(session, fake_controller, SOONER)
        fake_controller.capped()

        _create(container, controller_client)

        assert _stops(fake_controller) == [f"POST /environments/{SOONER}/stop"]
        assert LISTED not in fake_controller.calls

    def test_one_of_the_pool_someone_is_in_now_is_passed_over(
        self,
        container: ServiceContainer,
        controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        session: Session,
    ) -> None:
        idle_pool_environment(
            session, fake_controller, SOONER, due_in=timedelta(minutes=10)
        )
        idle_pool_environment(session, fake_controller, LATER)
        # A window, an SSH session or a Claude turn there.
        fake_controller.last_use(SOONER, in_use=True)
        fake_controller.capped()

        _create(container, controller_client)

        assert _stops(fake_controller) == [f"POST /environments/{LATER}/stop"]
        assert fake_controller.environment(SOONER).status == "running"
        assert claim_of(environment_row(session, SOONER))[2] is not None

    def test_one_where_a_session_works_is_passed_over(
        self,
        container: ServiceContainer,
        controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        session: Session,
    ) -> None:
        idle_pool_environment(
            session, fake_controller, SOONER, due_in=timedelta(minutes=10)
        )
        idle_pool_environment(session, fake_controller, LATER)
        name = _working(controller_client, fake_controller, SOONER)
        fake_controller.capped()

        with listening(ROOM_LOGGER) as log:
            _create(container, controller_client)

        assert _stops(fake_controller) == [f"POST /environments/{LATER}/stop"]
        assert log.matching(r"Environment .* is passed over: .*") == [
            f"Environment {SOONER} is passed over: {name} working"
        ]

    @pytest.mark.parametrize("held", ["busy", "exempt", "store"])
    def test_one_that_cannot_make_room_is_passed_over(
        self,
        container: ServiceContainer,
        controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        session: Session,
        held: str,
    ) -> None:
        """A Session `running` there and the store, whatever their claim and
        deadline (`claim_stoppable`), and one KubeCoder exempts, which the
        claim's stop does stop, and whose stop frees no place on the node."""
        row = idle_pool_environment(session, fake_controller, SOONER)
        if held == "busy":
            agent_session(
                session, invented_project(session), SessionState.RUNNING, SOONER
            )
        elif held == "exempt":
            row.exempt = True
            session.flush()
        else:
            names_the_store(container, SOONER)
        fake_controller.capped()

        with pytest.raises(ControllerProblem):
            _create(container, controller_client)

        assert fake_controller.calls == [CREATE, LISTED]
        assert fake_controller.environment(SOONER).status == "running"

    def test_one_not_running_is_passed_over(
        self,
        container: ServiceContainer,
        controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        session: Session,
    ) -> None:
        idle_pool_environment(session, fake_controller, SOONER)
        fake_controller.set_status(SOONER, "stopped")
        fake_controller.capped(max_environments=0)

        with pytest.raises(ControllerProblem):
            _create(container, controller_client)

        assert fake_controller.calls == [CREATE, f"GET /environments/{SOONER}", LISTED]

    def test_one_the_controller_cannot_read_is_passed_over(
        self,
        container: ServiceContainer,
        controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        session: Session,
    ) -> None:
        idle_pool_environment(
            session, fake_controller, SOONER, due_in=timedelta(minutes=10)
        )
        idle_pool_environment(session, fake_controller, LATER)
        fake_controller.capped()
        fake_controller.unreadable(SOONER)

        with listening(ROOM_LOGGER) as log:
            _create(container, controller_client)

        assert _stops(fake_controller) == [f"POST /environments/{LATER}/stop"]
        assert log.matching(r"Environment .* could not be read: .*")


class TestTheOperatorsPick:
    """Else one of the operator's that KubeCoder's timer pick would find
    available, the one used longest ago first."""

    def test_the_one_used_longest_ago_is_stopped_and_recorded_nowhere(
        self,
        container: ServiceContainer,
        controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        session: Session,
    ) -> None:
        _yours(fake_controller, NEWER, _hours_ago(3))
        older = _hours_ago(5)
        _yours(fake_controller, OLDER, older)
        fake_controller.capped()

        with listening(ROOM_LOGGER) as log:
            _create(container, controller_client)

        assert fake_controller.calls == [
            CREATE,
            LISTED,
            TIMERS,
            f"GET /environments/{OLDER}/sessions",
            f"POST /environments/{OLDER}/stop",
            f"GET /environments/{OLDER}{WAIT}",
            CREATE,
        ]
        assert fake_controller.environment(NEWER).status == "running"
        assert log.matching(r"Stopped environment .*") == [
            _stopped_for_room(OLDER, older)
        ]
        # The stop is recorded nowhere (DB 649).
        assert environment_row(session, OLDER) is None

    @pytest.mark.parametrize("recorded", [False, True])
    def test_one_with_neither_use_known_is_first(
        self,
        container: ServiceContainer,
        controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        session: Session,
        recorded: bool,
    ) -> None:
        """Never used by KubeCoder's count, and never started by Pilot for a
        person, on a row of Pilot's or none."""
        _yours(fake_controller, OLDER, _hours_ago(5))
        _yours(fake_controller, NEWER)
        if recorded:
            reported_environment(session, NEWER, started=False)
        fake_controller.capped()

        with listening(ROOM_LOGGER) as log:
            _create(container, controller_client)

        assert _stops(fake_controller) == [f"POST /environments/{NEWER}/stop"]
        assert log.matching(r"Stopped environment .*") == [
            _stopped_for_room(NEWER, None)
        ]

    @pytest.mark.parametrize(
        ("older", "newer", "stopped", "counted"),
        [
            # Pilot's later start for a person makes the older one the newer.
            ((5, 1), (3, None), NEWER, 3),
            # KubeCoder's later use stands over Pilot's earlier start.
            ((5, 6), (3, 4), OLDER, 5),
            # Pilot's start alone counts where KubeCoder never saw a use.
            ((None, 4), (3, None), OLDER, 4),
            ((None, 1), (3, None), NEWER, 3),
            # Pilot's start alone does not count as never used.
            ((None, 4), (None, None), NEWER, None),
        ],
    )
    def test_its_last_use_counts_pilots_start_for_a_person(
        self,
        container: ServiceContainer,
        controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        session: Session,
        older: tuple[float | None, float | None],
        newer: tuple[float | None, float | None],
        stopped: str,
        counted: float | None,
    ) -> None:
        """Each by the later of KubeCoder's last use and Pilot's latest start
        of it for a person, `(used, for_person)` hours ago, of the two that
        are known (F171.2, F171.5; DB 649); logged with that last use."""
        for env_id, (used, for_person) in ((OLDER, older), (NEWER, newer)):
            _yours(fake_controller, env_id, None if used is None else _hours_ago(used))
            if for_person is not None:
                _for_person(session, env_id, _hours_ago(for_person))
        fake_controller.capped()

        with listening(ROOM_LOGGER) as log:
            _create(container, controller_client)

        assert _stops(fake_controller) == [f"POST /environments/{stopped}/stop"]
        assert log.matching(r"Stopped environment .*") == [
            _stopped_for_room(stopped, None if counted is None else _hours_ago(counted))
        ]

    def test_one_with_a_window_connected_is_the_last_in_the_order(
        self,
        container: ServiceContainer,
        controller_client: ControllerClient,
        fake_controller: ServedFakeController,
    ) -> None:
        _yours(fake_controller, OLDER)
        fake_controller.last_use(OLDER, in_use=True)
        _yours(fake_controller, NEWER, _hours_ago(0.1))
        fake_controller.capped()

        _create(container, controller_client)

        assert _stops(fake_controller) == [f"POST /environments/{NEWER}/stop"]

    def test_one_with_a_window_connected_is_stopped_where_it_is_the_only_one(
        self,
        container: ServiceContainer,
        controller_client: ControllerClient,
        fake_controller: ServedFakeController,
    ) -> None:
        _yours(fake_controller, OLDER)
        fake_controller.last_use(OLDER, in_use=True)
        fake_controller.capped()

        _create(container, controller_client)

        assert _stops(fake_controller) == [f"POST /environments/{OLDER}/stop"]

    @pytest.mark.parametrize(
        "condition",
        [
            "managed",
            "exempt",
            "recovery",
            "setup",
            "timer",
            "stopped",
            "store",
            "claimed",
            "held",
        ],
    )
    def test_one_the_timer_pick_would_not_take_is_never_stopped(
        self,
        container: ServiceContainer,
        controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        session: Session,
        condition: str,
    ) -> None:
        """Managed by a client, exempt, in recovery mode, with a setup under
        way, a timer's run on it, not running, the store, or held by Pilot: a
        claim of Pilot's there, or a Session `held` there."""
        _yours(
            fake_controller,
            OLDER,
            _hours_ago(5),
            managed_by="other-client" if condition == "managed" else None,
            exempt=condition == "exempt",
        )
        if condition == "recovery":
            fake_controller.set_mode(OLDER, "recovery")
        elif condition == "setup":
            fake_controller.setup_running(OLDER)
        elif condition == "timer":
            fake_controller.timer_run("timer-1", OLDER)
        elif condition == "stopped":
            fake_controller.set_status(OLDER, "stopped")
        elif condition == "store":
            names_the_store(container, OLDER)
        elif condition == "claimed":
            reported_environment(session, OLDER)
        elif condition == "held":
            reported_environment(session, OLDER, started=False)
            agent_session(session, invented_project(session), SessionState.HELD, OLDER)
        fake_controller.capped(max_environments=0)

        with pytest.raises(ControllerProblem) as raised:
            _create(container, controller_client)

        assert raised.value.problem_type is ControllerProblemType.ADMISSION_BLOCKED
        assert _stops(fake_controller) == []
        assert fake_controller.calls.count(CREATE) == 1

    @pytest.mark.parametrize("state", [SessionState.RUNNING, SessionState.STARTING])
    def test_one_where_a_chats_turn_is_in_flight_is_never_stopped(
        self,
        container: ServiceContainer,
        controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        session: Session,
        state: SessionState,
    ) -> None:
        """F183.6: a chat's run there holds it as any Session of Pilot's."""
        _yours(fake_controller, OLDER, _hours_ago(5))
        reported_environment(session, OLDER, started=False)
        chat_run(session, state, OLDER)
        fake_controller.capped(max_environments=0)

        with pytest.raises(ControllerProblem):
            _create(container, controller_client)

        assert _stops(fake_controller) == []

    def test_one_whose_chat_is_between_its_turns_is_stopped(
        self,
        container: ServiceContainer,
        controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        session: Session,
    ) -> None:
        """F183.7: nothing holds it between a chat's turns."""
        _yours(fake_controller, OLDER, _hours_ago(5))
        reported_environment(session, OLDER, started=False)
        chat_run(session, SessionState.IDLE, OLDER)
        fake_controller.capped()

        _create(container, controller_client)

        assert _stops(fake_controller) == [f"POST /environments/{OLDER}/stop"]

    def test_one_where_a_session_works_is_passed_over_for_the_next(
        self,
        container: ServiceContainer,
        controller_client: ControllerClient,
        fake_controller: ServedFakeController,
    ) -> None:
        # A turn the list's last use does not show yet: the read just before
        # the stop does.
        _yours(fake_controller, OLDER, _hours_ago(5))
        _yours(fake_controller, NEWER, _hours_ago(3))
        name = _working(controller_client, fake_controller, OLDER)
        fake_controller.capped()

        with listening(ROOM_LOGGER) as log:
            _create(container, controller_client)

        assert _stops(fake_controller) == [f"POST /environments/{NEWER}/stop"]
        assert log.matching(r"Environment .* is passed over: .*") == [
            f"Environment {OLDER} is passed over: {name} working"
        ]

    def test_one_whose_sessions_cannot_be_read_is_passed_over(
        self,
        container: ServiceContainer,
        controller_client: ControllerClient,
        fake_controller: ServedFakeController,
    ) -> None:
        _yours(fake_controller, OLDER, _hours_ago(5))
        _yours(fake_controller, NEWER, _hours_ago(3))
        fake_controller.unreachable(OLDER)
        fake_controller.capped()

        with listening(ROOM_LOGGER) as log:
            _create(container, controller_client)

        assert _stops(fake_controller) == [f"POST /environments/{NEWER}/stop"]
        assert log.matching(r"Environment .* sessions could not be read: .*")


class TestTheUsesRule:
    """Of either pick, one the use keeps is passed over (`StartUse.keeps`):
    the room's candidates are its caller's, asked in the pick's order."""

    def test_one_of_the_pool_it_keeps_is_passed_over_for_the_next(
        self,
        container: ServiceContainer,
        controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        session: Session,
    ) -> None:
        idle_pool_environment(session, fake_controller, LATER)
        idle_pool_environment(
            session, fake_controller, SOONER, due_in=timedelta(minutes=10)
        )
        fake_controller.capped()
        use = UnclaimedUse(kept=[SOONER])

        _room(container).admitted(
            lambda: controller_client.environments.create_environment(REPO), use
        )

        assert use.asked == [(SOONER, "running"), (LATER, "running")]
        assert _stops(fake_controller) == [f"POST /environments/{LATER}/stop"]
        assert claim_of(environment_row(session, SOONER))[2] is not None

    def test_one_of_the_operators_it_keeps_is_passed_over_for_the_next(
        self,
        container: ServiceContainer,
        controller_client: ControllerClient,
        fake_controller: ServedFakeController,
    ) -> None:
        _yours(fake_controller, NEWER, _hours_ago(3))
        _yours(fake_controller, OLDER, _hours_ago(5))
        fake_controller.capped()
        use = UnclaimedUse(kept=[OLDER])

        _room(container).admitted(
            lambda: controller_client.environments.create_environment(REPO), use
        )

        assert use.asked == [(OLDER, "running"), (NEWER, "running")]
        assert _stops(fake_controller) == [f"POST /environments/{NEWER}/stop"]

    def test_every_one_kept_leaves_the_refusal_as_it_came(
        self,
        container: ServiceContainer,
        controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        session: Session,
    ) -> None:
        idle_pool_environment(session, fake_controller, SOONER)
        _yours(fake_controller, OLDER, _hours_ago(5))
        fake_controller.capped()
        use = UnclaimedUse(kept=[SOONER, OLDER])

        with pytest.raises(ControllerProblem) as raised:
            _room(container).admitted(
                lambda: controller_client.environments.create_environment(REPO), use
            )

        assert raised.value.problem_type is ControllerProblemType.ADMISSION_BLOCKED
        assert use.asked == [(SOONER, "running"), (OLDER, "running")]
        assert _stops(fake_controller) == []


class _StopHook(ServedFakeController):
    """The fake, running `during_stop` once while it answers a stop, before
    the stop."""

    def __init__(self) -> None:
        super().__init__(keepalive_seconds=0.2)
        self.during_stop: Callable[[], None] | None = None

    def _stop(self, request: Request, env_id: str) -> Response:
        hook, self.during_stop = self.during_stop, None
        if hook is not None:
            hook()
        return super()._stop(request, env_id)
