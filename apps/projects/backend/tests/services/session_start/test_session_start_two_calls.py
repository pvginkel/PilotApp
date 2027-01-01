"""The two calls that a start makes of Agents for its environment: what becomes of it where
one gets no answer, where the Session moves on before it has one, and where a list of the
leases comes in between. On real commits: what Agents has and what the Session has are two
transactions."""

import uuid
from collections.abc import Callable
from datetime import UTC, datetime, timedelta

import pytest
from flask import Flask
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app.agents.models import Lease
from app.database import scoped_session
from app.models import Hold, Project, User
from app.models.reference import HoldKind, SessionState
from app.services.session_start_environment import _try
from tests.services.session_start.support import (
    CREATING,
    FREE,
    NAMED,
    PREPARING,
    _committed,
    _committed_env,
    _Recording,
    _release,
    _row,
    _server,
    _start_work,
)
from tests.services.session_start.support_ways import (
    _goes_on,
    _has_one_made,
    _in_the_store,
    _placed_by_name,
    _Starts,
    _takes_a_free_one,
)
from tests.support.agents import behind, no_answer, unanswered
from tests.support.environments import store_environment
from tests.support.fake_sidecar import STORE_ENVIRONMENT_ID
from tests.support.leases import KEPT_RUNNING, lease_of, leased_as, send_leases
from tests.support.supervisor import Supervise

type Way = Callable[[_Starts, DbSession, Project], uuid.UUID]


@pytest.fixture
def starts(
    committed_app: Flask, committed_fake: _Recording, supervise: Supervise
) -> _Starts:
    return _Starts(committed_app.container, committed_fake, supervise)


def _resumed_afresh(starts: _Starts, db: DbSession, project: Project) -> uuid.UUID:
    """A fresh Resume, in the environment that its first start was given and had up."""
    run_id = _start_work(starts.starts, db, project).id
    db.commit()
    starts.fake.during_create = starts.fake.outage
    starts.run(run_id)
    starts.fake.outage(on=False)
    starts.container.controller_outage().probe_answered()
    starts.starts.stop(db, run_id, db.get_one(User, project.created_by_user_id))
    return starts.starts.resume(db, run_id).id


AFRESH = pytest.mark.parametrize(
    ("write", "created", "resets"),
    [
        pytest.param(_takes_a_free_one, 0, 1, id="takes-a-free-one"),
        pytest.param(_has_one_made, 1, 0, id="has-one-made"),
        pytest.param(_resumed_afresh, 1, 1, id="resumed-afresh"),
    ],
)
"""How a start comes to a tree made afresh, with how many environments are created for it
in all and how often its own is reset."""


def _goes_on_behind_it(starts: _Starts, run_id: uuid.UUID) -> None:
    """The start, held for the outage, goes on once there is an answer again."""
    assert starts.state(run_id) == SessionState.HELD
    with scoped_session(starts.container) as db:
        hold = db.scalars(select(Hold).where(Hold.session_id == run_id)).all()[-1]
        assert (hold.kind_code, hold.ended_at) == (HoldKind.OUTAGE, None)
    starts.container.controller_outage().probe_answered()
    _release(starts.starts)
    starts.run(run_id)
    assert starts.state(run_id) == SessionState.RUNNING


def _stopped(starts: _Starts, run_id: uuid.UUID) -> None:
    with scoped_session(starts.container) as db:
        ada = db.scalars(select(User).where(User.handle == "ada")).one()
        starts.starts.stop(db, run_id, ada)


def _resumed(starts: _Starts, run_id: uuid.UUID) -> None:
    with scoped_session(starts.container) as db:
        starts.starts.resume(db, run_id)


class TestWithoutAnAnswer:
    """The start is held with today's reason, the outage, and goes on behind it in the same
    environment, with nothing made a second time."""

    @no_answer
    @AFRESH
    def test_to_which_environment_it_has(
        self,
        starts: _Starts,
        write: Way,
        created: int,
        resets: int,
        arrived: bool,
    ) -> None:
        run_id = starts.written(write)

        with unanswered(starts.container, "give_environment", arrived=arrived) as lost:
            starts.run(run_id)
        assert len(lost) == 1
        _goes_on_behind_it(starts, run_id)

        env_id = _committed_env(starts.container, run_id)
        assert len(starts.fake.created) == created
        assert starts.fake.environment(env_id).resets == resets

    @no_answer
    @AFRESH
    def test_to_whether_that_is_up(
        self,
        starts: _Starts,
        write: Way,
        created: int,
        resets: int,
        arrived: bool,
    ) -> None:
        run_id = starts.written(write)

        with unanswered(
            starts.container, "bring_up_environment", arrived=arrived
        ) as lost:
            starts.run(run_id)
        assert len(lost) == 1
        env_id = _committed_env(starts.container, run_id)
        _goes_on_behind_it(starts, run_id)

        assert _committed_env(starts.container, run_id) == env_id
        assert len(starts.fake.created) == created
        assert starts.fake.environment(env_id).resets == resets

    @no_answer
    @pytest.mark.parametrize(
        ("write", "env_id"),
        [
            pytest.param(_placed_by_name, NAMED, id="placed-by-name"),
            pytest.param(_goes_on, NAMED, id="goes-on"),
            pytest.param(_in_the_store, STORE_ENVIRONMENT_ID, id="in-the-store"),
        ],
    )
    def test_where_it_goes_on_in_one_as_it_stands(
        self, starts: _Starts, write: Way, env_id: str, arrived: bool
    ) -> None:
        run_id = starts.written(write)

        with unanswered(
            starts.container, "bring_up_environment", arrived=arrived
        ) as lost:
            starts.run(run_id)
        assert [args[0] for args in lost] == [env_id]
        _goes_on_behind_it(starts, run_id)

        assert _committed_env(starts.container, run_id) == env_id
        assert starts.fake.environment(env_id).resets == 0


class TestBetweenItsAnswerAndItsSave:
    """Agents has given the environment, and the Session hasn't got it yet."""

    @AFRESH
    def test_a_list_takes_nothing_away(
        self, starts: _Starts, write: Way, created: int, resets: int
    ) -> None:
        """A list of another process's, which says that the lease has none yet."""
        run_id = starts.written(write)

        with behind(
            starts.container, "give_environment", lambda: _sent(starts, run_id)
        ):
            starts.run(run_id)

        env_id = _committed_env(starts.container, run_id)
        assert starts.state(run_id) == SessionState.RUNNING
        with scoped_session(starts.container) as db:
            assert leased_as(db, env_id) == [KEPT_RUNNING]
        assert len(starts.fake.created) == created

    def test_a_stop_leaves_one_that_was_taken_free_and_to_the_timer(
        self, starts: _Starts
    ) -> None:
        run_id = starts.written(_takes_a_free_one)

        with behind(
            starts.container, "give_environment", lambda: _stopped(starts, run_id)
        ):
            starts.run(run_id)
        send_leases(starts.container)

        assert _committed(starts.container, run_id).environment_id is None
        with scoped_session(starts.container) as db:
            assert leased_as(db, FREE) == []
            row = _row(db, FREE)
            assert row.server_started_at is not None and row.stop_due_at is not None
        assert starts.fake.environment(FREE).resets == 0

    def test_a_stop_has_one_that_was_created_stopped_at_once(
        self, starts: _Starts
    ) -> None:
        run_id = starts.written(_has_one_made)

        with behind(
            starts.container, "give_environment", lambda: _stopped(starts, run_id)
        ):
            starts.run(run_id)

        [env_id] = starts.fake.created
        assert _committed(starts.container, run_id).environment_id is None
        assert starts.fake.environment(env_id).status == "stopped"
        with scoped_session(starts.container) as db:
            assert _row(db, env_id).server_started_at is None

    def test_one_that_was_created_stays_up_for_a_start_that_waits(
        self, starts: _Starts
    ) -> None:
        run_id = starts.written(_has_one_made)
        starts.written(_has_one_made)

        with behind(
            starts.container, "give_environment", lambda: _stopped(starts, run_id)
        ):
            starts.run(run_id)

        [env_id] = starts.fake.created
        assert starts.fake.environment(env_id).status == "running"

    @pytest.mark.parametrize("listed", [True, False])
    def test_a_stop_and_a_resume_have_the_one_that_was_created(
        self, starts: _Starts, listed: bool
    ) -> None:
        """Whether Agents has heard of the Stop or not, and with no reset: nobody was in
        it."""
        run_id = starts.written(_has_one_made)

        def stopped_and_resumed() -> None:
            _stopped(starts, run_id)
            if listed:
                send_leases(starts.container)
            _resumed(starts, run_id)

        with behind(starts.container, "give_environment", stopped_and_resumed):
            starts.run(run_id)
        assert _committed(starts.container, run_id).environment_id is None
        starts.run(run_id)

        assert starts.state(run_id) == SessionState.RUNNING
        env_id = _committed_env(starts.container, run_id)
        assert starts.fake.created == [env_id]
        assert starts.fake.environment(env_id).resets == 0

    @no_answer
    def test_where_agents_does_not_answer_the_timer_has_the_one_that_was_created(
        self, starts: _Starts, arrived: bool
    ) -> None:
        run_id = starts.written(_has_one_made)

        with (
            behind(
                starts.container, "give_environment", lambda: _stopped(starts, run_id)
            ),
            unanswered(starts.container, "leave_environment", arrived=arrived) as lost,
        ):
            starts.run(run_id)

        [env_id] = starts.fake.created
        assert lost == [(env_id, None)]
        assert starts.state(run_id) == SessionState.STOPPED
        with scoped_session(starts.container) as db:
            is_due = _row(db, env_id).stop_due_at is not None
        assert is_due is not arrived
        assert (starts.fake.environment(env_id).status == "stopped") is arrived


class TestTwoAtOnce:
    def test_each_start_gets_an_environment_of_its_own(self, starts: _Starts) -> None:
        """The second asks while the first one's is being named."""
        first = starts.written(_takes_a_free_one)
        second = starts.written(_has_one_made)
        starts.fake.during_rename = lambda: starts.run(second)

        starts.run(first)

        assert _committed_env(starts.container, first) == FREE
        assert starts.fake.created == [_committed_env(starts.container, second)]
        assert {starts.state(first), starts.state(second)} == {SessionState.RUNNING}


class TestItsTry:
    """What tells a repetition from a new wish."""

    def test_it_is_the_same_until_the_start_is_wished_anew(
        self, starts: _Starts
    ) -> None:
        run_id = starts.written(_takes_a_free_one)
        first = self._try_of(starts, run_id)

        starts.fake.during_create = starts.fake.outage
        starts.run(run_id)
        starts.fake.outage(on=False)
        starts.container.controller_outage().probe_answered()
        _release(starts.starts)
        assert self._try_of(starts, run_id) == first

        _stopped(starts, run_id)
        _resumed(starts, run_id)
        resumed = self._try_of(starts, run_id)
        with scoped_session(starts.container) as db:
            db.add(
                Hold(
                    session_id=run_id,
                    kind_code=HoldKind.PAUSE,
                    started_at=datetime.now(UTC),
                )
            )
        paused = self._try_of(starts, run_id)
        assert len({first, resumed, paused}) == 3

    def test_one_that_lost_its_session_before_its_first_turn_is_reset_again(
        self, starts: _Starts
    ) -> None:
        run_id = starts.written(_takes_a_free_one)
        starts.fake.during_snapshot = starts.fake.outage
        starts.run(run_id)
        assert _committed(starts.container, run_id).controller_session is not None
        starts.fake.outage(on=False)
        # Somebody stopped it, and its session went with it.
        starts.fake.set_status(FREE, "stopped")

        _goes_on_behind_it(starts, run_id)

        assert _committed_env(starts.container, run_id) == FREE
        assert starts.fake.environment(FREE).resets == 2

    @staticmethod
    def _try_of(starts: _Starts, run_id: uuid.UUID) -> str:
        with scoped_session(starts.container) as db:
            return _try(db, run_id)


class TestWhereItsLeaseIsNotThere:
    def test_the_stores_is_sent_first_once(self, starts: _Starts) -> None:
        """An app's first start, before its first list."""
        run_id = starts.written(_in_the_store)

        starts.run(run_id)

        assert starts.state(run_id) == SessionState.RUNNING
        with scoped_session(starts.container) as db:
            assert leased_as(db, STORE_ENVIRONMENT_ID) == [KEPT_RUNNING]

    def test_one_that_agents_has_lost_is_sent_again(self, starts: _Starts) -> None:
        run_id = starts.written(_takes_a_free_one)

        def lost() -> None:
            with scoped_session(starts.container) as db:
                db.delete(db.get_one(Lease, lease_of(db, run_id)))

        with behind(starts.container, "take_leases", lost):
            starts.run(run_id)

        assert starts.state(run_id) == SessionState.RUNNING
        assert _committed_env(starts.container, run_id) == FREE


class TestInWhatWasTheStoreOnce:
    """A chat that its store's successor left where it was has no lease of any kind."""

    @pytest.fixture
    def run_id(self, starts: _Starts) -> uuid.UUID:
        run_id = starts.written(_in_the_store)
        with scoped_session(starts.container) as db:
            store_environment(db, "example-new-store", ago=timedelta(0))
        return run_id

    def test_it_is_brought_up_as_before(
        self, starts: _Starts, run_id: uuid.UUID
    ) -> None:
        starts.fake.set_status(STORE_ENVIRONMENT_ID, "stopped")

        starts.run(run_id)

        assert starts.state(run_id) == SessionState.RUNNING
        assert _committed_env(starts.container, run_id) == STORE_ENVIRONMENT_ID
        with scoped_session(starts.container) as db:
            assert leased_as(db, STORE_ENVIRONMENT_ID) == []

    def test_one_that_is_gone_fails_in_kubecoders_words(
        self, starts: _Starts, run_id: uuid.UUID
    ) -> None:
        starts.fake.remove_environment(STORE_ENVIRONMENT_ID)

        starts.run(run_id)

        assert starts.state(run_id) == SessionState.FAILED
        assert _committed(starts.container, run_id).error == (
            f"Cannot start environment {STORE_ENVIRONMENT_ID} because external service"
            " failed: the controller answered 404 not-found: no environment"
            f" {STORE_ENVIRONMENT_ID}"
        )


class TestWhatItSays:
    def test_its_phases_are_said_once_whoever_goes_on_with_it(
        self, starts: _Starts
    ) -> None:
        """Run again from where its rows left it, as behind an app's end."""
        run_id = starts.written(_takes_a_free_one)
        with unanswered(starts.container, "bring_up_environment", arrived=True):
            starts.run(run_id)
        _goes_on_behind_it(starts, run_id)

        with scoped_session(starts.container) as db:
            assert [payload for _, payload in _server(db, run_id)] == [
                PREPARING,
                # As it goes on from held.
                PREPARING,
                CREATING,
            ]


def _sent(starts: _Starts, run_id: uuid.UUID) -> None:
    listed = starts.container.lease_registrations().bring_in_line()
    assert [
        lease.environment_id for lease in listed.leases if lease.repo is not None
    ] == [_committed(starts.container, run_id).environment_id]
    starts.container.agents().take_leases("projects", listed.number, listed.leases)
