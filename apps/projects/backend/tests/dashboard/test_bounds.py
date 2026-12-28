"""The bounds every statement of the dashboard's engine runs under (F154.5):
a read-only transaction of its own under the timeout, which bounds the read
whole, its wait for a slot and its statements together, the reads of one
answer sharing one deadline, a holdable read waiting while a spec holds it,
`work_mem` never raised, a view's read at the cluster's own parallel workers
and a count's serial, as a view's read asked serial is, a statement past the timeout or the limit on temporary
files refused with a reason told apart by PostgreSQL's code, one whose read
got its slot late refused as the engine busy, the statements at once
bounded below the app's pool, the count tasks' one fewer, a slot that ends
handed to the read that waited longest, and a read stopped, its running
statement with it, once whoever asked for it is gone."""

import re
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import ExitStack, contextmanager

import pytest
from sqlalchemy import Engine, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session as DbSession

from app.dashboard.bounds import Bounds, _Slots
from app.exceptions import (
    ConfigurationError,
    QueryRefusedException,
    ReadStoppedException,
)
from app.models import Project, User
from app.services.container import ServiceContainer
from tests.support.dashboard import clock_stopped, held, sent
from tests.support.supervisor import WAIT_SECONDS, wait_until


def _setting(session: DbSession, name: str) -> str:
    return str(session.execute(text(f"SHOW {name}")).scalar_one())


@pytest.fixture
def bounds() -> Bounds:
    """Bounds whose timeout a test waits out."""
    return Bounds(timeout_seconds=0.2, at_once=2, pool=5)


@pytest.fixture
def ample() -> Bounds:
    """Bounds whose timeout no read of a test reaches, however busy the host,
    but one the test moves the clock on for."""
    return Bounds(timeout_seconds=WAIT_SECONDS, at_once=2, pool=5)


@contextmanager
def _own(session: DbSession) -> Iterator[DbSession]:
    """A session on a connection of its own, beside the test's."""
    bind = session.get_bind()
    assert not isinstance(bind, Engine)
    opened = DbSession(bind=bind.engine)
    try:
        yield opened
    finally:
        opened.close()


@pytest.fixture
def other(session: DbSession) -> Iterator[DbSession]:
    with _own(session) as opened:
        yield opened


def _ample_deadline() -> float:
    """A deadline no read of a test reaches, however busy the host."""
    return time.monotonic() + WAIT_SECONDS


def _until_waiting(slots: _Slots, reads: int) -> None:
    """Wait until `reads` reads wait for one of `slots`."""
    wait_until(lambda: len(slots._waiting) == reads, f"{reads} waiting for a slot")


@contextmanager
def _freed_after(
    bounds: Bounds, session: DbSession, waited: float
) -> Iterator[Callable[[float], None]]:
    """Every slot of `bounds` held until a read has waited `waited` seconds for
    one, on a clock that stands still but for those and what the block moves
    it on by."""
    with clock_stopped() as move_on, ExitStack() as holding:
        holding.enter_context(held(bounds, session))

        def free() -> None:
            try:
                _until_waiting(bounds._slots, 1)
                move_on(waited)
            finally:
                holding.close()

        freeing = threading.Thread(target=free)
        freeing.start()
        try:
            yield move_on
        finally:
            freeing.join()


class TestBounds:
    def test_a_read_is_read_only_under_the_timeout(
        self, session: DbSession, ample: Bounds
    ) -> None:
        with clock_stopped(), ample.read(session) as db:
            assert _setting(db, "transaction_read_only") == "on"
            assert _setting(db, "statement_timeout") == f"{WAIT_SECONDS:g}s"

    def test_its_statements_share_the_timeout(
        self, session: DbSession, ample: Bounds
    ) -> None:
        with (
            clock_stopped() as move_on,
            pytest.raises(QueryRefusedException) as refused,
            ample.read(session) as db,
        ):
            db.execute(text("SELECT 1"))
            move_on(WAIT_SECONDS - 0.4)
            # Longer than what is left, and far within a timeout of its own.
            db.execute(text("SELECT pg_sleep(1)"))

        assert refused.value.reason == "timeout"

    def test_reads_given_one_deadline_share_it(
        self, session: DbSession, ample: Bounds
    ) -> None:
        with clock_stopped() as move_on:
            deadline = ample.deadline()

            with ample.read(session, deadline) as db:
                db.execute(text("SELECT 1"))
            move_on(WAIT_SECONDS - 0.4)
            with (
                pytest.raises(QueryRefusedException) as refused,
                ample.read(session, deadline) as db,
            ):
                # Longer than what is left, and far within a timeout of its own.
                db.execute(text("SELECT pg_sleep(1)"))

        assert refused.value.reason == "timeout"

    def test_a_read_that_got_its_slot_late_is_refused_as_busy(
        self, session: DbSession
    ) -> None:
        bounds = Bounds(timeout_seconds=1.5, at_once=2, pool=5)

        with (
            _freed_after(bounds, session, 1.0) as move_on,
            pytest.raises(QueryRefusedException) as refused,
            bounds.read(session) as db,
        ):
            # Its statements run for less than it waited.
            move_on(0.3)
            db.execute(text("SELECT pg_sleep(1)"))

        assert refused.value.reason == "busy"
        assert refused.value.error_code == "QUERY_BUSY"
        assert re.fullmatch(
            r"Cannot answer the dashboard's view because its read waited "
            r"1\.\d s for one of the engine's 2 statements at once, which left "
            r"its statements too little of the timeout of 1\.5 s",
            refused.value.message,
        )

    def test_after_a_short_wait_for_a_slot_a_statement_past_the_timeout_is_refused_as_one(
        self, session: DbSession
    ) -> None:
        bounds = Bounds(timeout_seconds=1.5, at_once=2, pool=5)

        with (
            _freed_after(bounds, session, 0.2) as move_on,
            pytest.raises(QueryRefusedException) as refused,
            bounds.read(session) as db,
        ):
            # Its statements run for longer than it waited.
            move_on(1.0)
            db.execute(text("SELECT pg_sleep(1.5)"))

        assert refused.value.reason == "timeout"

    def test_a_write_in_it_is_refused_as_the_database_refuses_it(
        self, session: DbSession, ample: Bounds, person: User
    ) -> None:
        with pytest.raises(DBAPIError) as refused, ample.read(session) as db:
            db.execute(text("UPDATE users SET name = 'Someone else'"))

        assert getattr(refused.value.orig, "sqlstate", None) == "25006"

    def test_it_leaves_the_callers_settings_as_they_were(
        self, session: DbSession, ample: Bounds, person: User
    ) -> None:
        before = _setting(session, "statement_timeout")

        with ample.read(session):
            pass

        assert _setting(session, "transaction_read_only") == "off"
        assert _setting(session, "statement_timeout") == before
        session.add(Project(created_by_user_id=person.id))
        session.flush()

    def test_it_reads_what_the_caller_wrote_before_it(
        self, session: DbSession, ample: Bounds, project: Project
    ) -> None:
        with ample.read(session) as db:
            found = db.execute(
                text("SELECT count(*) FROM projects WHERE id = :id"),
                {"id": project.id},
            ).scalar_one()

        assert found == 1

    def test_a_views_read_runs_at_the_clusters_workers_and_a_counts_serial(
        self, session: DbSession, ample: Bounds
    ) -> None:
        cluster = _setting(session, "max_parallel_workers_per_gather")

        with ample.read(session) as db:
            viewed = _setting(db, "max_parallel_workers_per_gather")
        with ample.read(session, count=True) as db:
            counted = _setting(db, "max_parallel_workers_per_gather")
        with ample.read(session, serial=True) as db:
            asked = _setting(db, "max_parallel_workers_per_gather")

        assert cluster != "0"
        assert (viewed, counted, asked) == (cluster, "0", "0")
        assert _setting(session, "max_parallel_workers_per_gather") == cluster

    def test_it_never_raises_work_mem(self, session: DbSession, ample: Bounds) -> None:
        cluster = _setting(session, "work_mem")

        with sent(session) as statements, ample.read(session) as db:
            assert _setting(db, "work_mem") == cluster

        assert [one for one in statements if "work_mem" in one.lower()] == [
            "SHOW work_mem"
        ]

    def test_a_statement_past_the_timeout_is_refused_as_one(
        self, session: DbSession, bounds: Bounds
    ) -> None:
        with (
            pytest.raises(QueryRefusedException) as refused,
            bounds.read(session) as db,
        ):
            db.execute(text("SELECT pg_sleep(2)"))

        assert refused.value.reason == "timeout"
        assert refused.value.error_code == "QUERY_TIMEOUT"
        assert refused.value.message == (
            "Cannot answer the dashboard's view because its read ran past the "
            "engine's timeout of 0.2 s: a shorter time range or a narrower scope "
            "reads less"
        )
        assert _setting(session, "transaction_read_only") == "off"

    def test_one_past_the_limit_on_temporary_files_is_refused_as_one(
        self, session: DbSession, ample: Bounds
    ) -> None:
        session.execute(text("SET LOCAL work_mem = '64kB'"))
        session.execute(text("SET LOCAL temp_file_limit = '64kB'"))

        with (
            pytest.raises(QueryRefusedException) as refused,
            ample.read(session) as db,
        ):
            db.execute(
                text(
                    "SELECT count(*) FROM (SELECT g FROM generate_series(1, 100000) "
                    "AS g ORDER BY g DESC) AS sorted"
                )
            )

        assert refused.value.reason == "temp_file_limit"
        assert refused.value.error_code == "QUERY_TEMP_FILE_LIMIT"
        assert refused.value.message == (
            "Cannot answer the dashboard's view because a statement needed more "
            "temporary disk than the database allows one: a shorter time range or "
            "a narrower scope reads less"
        )

    def test_another_error_of_the_database_is_raised_as_it_is(
        self, session: DbSession, ample: Bounds
    ) -> None:
        with pytest.raises(DBAPIError) as raised, ample.read(session) as db:
            db.execute(text("SELECT 1 / 0"))

        assert getattr(raised.value.orig, "sqlstate", None) == "22012"

    def test_a_read_waits_no_longer_than_the_timeout_for_a_slot(
        self, session: DbSession, bounds: Bounds
    ) -> None:
        with held(bounds, session):
            with pytest.raises(QueryRefusedException) as refused:
                with bounds.read(session):
                    pass

        assert refused.value.reason == "busy"
        assert refused.value.error_code == "QUERY_BUSY"
        assert refused.value.message == (
            "Cannot answer the dashboard's view because the engine already runs "
            "its 2 statements at once and none ended within 0.2 s"
        )

    @pytest.mark.parametrize("at_once", [2, 3])
    def test_the_count_tasks_reads_leave_a_views_read_a_slot(
        self, session: DbSession, at_once: int
    ) -> None:
        bounds = Bounds(timeout_seconds=0.2, at_once=at_once, pool=5)

        with held(bounds, session, at_once - 1, count=True):
            with bounds.read(session, _ample_deadline()) as db:
                assert db.execute(text("SELECT 1")).scalar_one() == 1
            with bounds.read(session, _ample_deadline(), serial=True) as db:
                assert db.execute(text("SELECT 1")).scalar_one() == 1
            with (
                pytest.raises(QueryRefusedException) as refused,
                bounds.read(session, count=True),
            ):
                pass

        assert refused.value.reason == "busy"
        assert refused.value.message == (
            "Cannot answer the dashboard's view because the engine already runs "
            f"the counts' {at_once - 1} statements at once and none ended within "
            "0.2 s"
        )

    def test_a_counts_read_waits_for_a_slot_the_views_hold(
        self, session: DbSession, bounds: Bounds
    ) -> None:
        with (
            held(bounds, session),
            pytest.raises(QueryRefusedException) as refused,
            bounds.read(session, count=True),
        ):
            pass

        assert refused.value.message == (
            "Cannot answer the dashboard's view because the engine already runs "
            "its 2 statements at once and none ended within 0.2 s"
        )

    @pytest.mark.parametrize("count", [False, True])
    def test_a_read_ended_frees_its_slot_refused_or_not(
        self, session: DbSession, bounds: Bounds, count: bool
    ) -> None:
        with held(bounds, session, 1):
            with (
                pytest.raises(QueryRefusedException),
                bounds.read(session, count=count) as db,
            ):
                db.execute(text("SELECT pg_sleep(2)"))

            with bounds.read(session, _ample_deadline(), count=count) as db:
                assert db.execute(text("SELECT 1")).scalar_one() == 1

    def test_held_a_read_waits_for_the_hold_to_end_and_every_other_goes_on(
        self, session: DbSession, other: DbSession
    ) -> None:
        bounds = Bounds(timeout_seconds=2 * WAIT_SECONDS, at_once=2, pool=5)
        bounds.hold("strip")
        with bounds.read(session) as db:
            assert db.execute(text("SELECT 1")).scalar_one() == 1
        with bounds.read(session, holdable="counts") as db:
            assert db.execute(text("SELECT 1")).scalar_one() == 1
        entered = threading.Event()

        def held() -> None:
            with bounds.read(other, holdable="strip"):
                entered.set()

        waiting = threading.Thread(target=held)
        waiting.start()
        try:
            assert not entered.wait(0.3)
            bounds.hold()
            assert entered.wait(WAIT_SECONDS)
        finally:
            bounds.hold()
            waiting.join()

    def test_a_held_read_past_its_deadline_is_refused_as_one(
        self, session: DbSession, bounds: Bounds
    ) -> None:
        bounds.hold("strip")

        with (
            pytest.raises(QueryRefusedException) as refused,
            bounds.read(session, holdable="strip"),
        ):
            pass

        assert refused.value.reason == "timeout"

    def test_a_read_refused_by_name_is_refused_at_once_and_every_other_goes_on(
        self, session: DbSession, ample: Bounds
    ) -> None:
        ample.refuse("strip")
        deadline = ample.deadline()

        with (
            pytest.raises(QueryRefusedException) as refused,
            ample.read(session, deadline, holdable="strip"),
        ):
            pass

        assert time.monotonic() < deadline
        assert refused.value.reason == "timeout"
        with ample.read(session) as db:
            assert db.execute(text("SELECT 1")).scalar_one() == 1
        with ample.read(session, holdable="counts") as db:
            assert db.execute(text("SELECT 1")).scalar_one() == 1
        ample.refuse()
        with ample.read(session, holdable="strip") as db:
            assert db.execute(text("SELECT 1")).scalar_one() == 1

    def test_a_read_let_go_of_its_hold_meets_a_refusal_set_meanwhile(
        self, other: DbSession
    ) -> None:
        bounds = Bounds(timeout_seconds=2 * WAIT_SECONDS, at_once=2, pool=5)
        bounds.hold("strip")
        reasons: list[str] = []

        def held() -> None:
            try:
                with bounds.read(other, holdable="strip"):
                    reasons.append("answered")
            except QueryRefusedException as refused:
                reasons.append(refused.reason)

        waiting = threading.Thread(target=held)
        waiting.start()
        try:
            waiting.join(0.2)
            assert reasons == []
            bounds.refuse("strip")
        finally:
            bounds.hold()
            waiting.join(WAIT_SECONDS)

        assert reasons == ["timeout"]

    def test_a_slot_that_ends_goes_to_the_read_that_waited_longest(
        self, session: DbSession, ample: Bounds
    ) -> None:
        first = threading.Event()
        ran: list[int] = []

        def looping() -> None:
            with _own(session) as db:
                for done in range(19):
                    with ample.read(db, count=True) as read:
                        if done == 0:
                            first.set()
                            _until_waiting(ample._counts, 1)
                        read.execute(text("SELECT pg_sleep(0.1)"))
                        ran.append(done)

        loop = threading.Thread(target=looping)
        loop.start()
        try:
            assert first.wait(WAIT_SECONDS)
            with _own(session) as db, ample.read(db, count=True):
                given_after = len(ran)
        finally:
            loop.join()

        assert given_after == 1

    def test_a_read_refused_after_the_slots_that_ended_went_to_reads_that_waited_longer_says_so(
        self, session: DbSession
    ) -> None:
        bounds = Bounds(timeout_seconds=1, at_once=2, pool=5)
        holds, over = threading.Event(), threading.Event()

        def first() -> None:
            with _own(session) as db, bounds.read(db, count=True):
                holds.set()
                _until_waiting(bounds._counts, 2)

        def longer() -> None:
            with _own(session) as db, bounds.read(db, count=True):
                move_on(1)
                over.wait(WAIT_SECONDS)

        with clock_stopped() as move_on:
            reads = [threading.Thread(target=first), threading.Thread(target=longer)]
            reads[0].start()
            assert holds.wait(WAIT_SECONDS)
            reads[1].start()
            try:
                _until_waiting(bounds._counts, 1)
                with (
                    pytest.raises(QueryRefusedException) as refused,
                    bounds.read(session, count=True),
                ):
                    pass
            finally:
                over.set()
                for read in reads:
                    read.join()

        assert refused.value.reason == "busy"
        assert refused.value.message == (
            "Cannot answer the dashboard's view because the engine already runs "
            "the counts' 1 statements at once and the one that ended within 1 s "
            "went to a read that had waited longer"
        )

    def test_a_read_stops_its_running_statement_once_its_asker_is_gone(
        self, session: DbSession
    ) -> None:
        bounds = Bounds(timeout_seconds=2 * WAIT_SECONDS, at_once=2, pool=5)
        gone = threading.Event()
        leaving = threading.Timer(0.3, gone.set)

        with held(bounds, session, 1):
            started = time.monotonic()
            with (
                pytest.raises(ReadStoppedException) as stopped,
                bounds.read(session, gone=gone.is_set) as db,
            ):
                leaving.start()
                db.execute(text(f"SELECT pg_sleep({2 * WAIT_SECONDS})"))
            took = time.monotonic() - started

            with bounds.read(session, _ample_deadline()) as db:
                assert db.execute(text("SELECT 1")).scalar_one() == 1

        assert took < WAIT_SECONDS
        assert stopped.value.error_code == "READ_STOPPED"
        assert stopped.value.message == (
            "Cannot answer the dashboard's view because whoever asked for it is gone"
        )
        assert _setting(session, "transaction_read_only") == "off"

    def test_a_read_whose_asker_is_gone_runs_no_statement(
        self, session: DbSession, ample: Bounds
    ) -> None:
        with (
            sent(session) as statements,
            pytest.raises(ReadStoppedException),
            ample.read(session, gone=lambda: True),
        ):
            pass

        assert statements == []

    def test_once_its_asker_is_gone_a_read_sends_no_further_statement(
        self, session: DbSession, ample: Bounds
    ) -> None:
        gone = threading.Event()

        with ample.read(session, gone=gone.is_set) as db:
            assert db.execute(text("SELECT 1")).scalar_one() == 1
            gone.set()
            # Listening after the read's own check, it hears what is sent.
            with sent(session) as statements, pytest.raises(ReadStoppedException):
                db.execute(text("SELECT 2"))

        assert statements == []

    def test_a_read_waiting_for_a_slot_stops_once_its_asker_is_gone(
        self, session: DbSession
    ) -> None:
        bounds = Bounds(timeout_seconds=2 * WAIT_SECONDS, at_once=2, pool=5)
        gone = threading.Event()
        leaving = threading.Timer(0.3, gone.set)

        with held(bounds, session):
            started = time.monotonic()
            leaving.start()
            with (
                pytest.raises(ReadStoppedException),
                bounds.read(session, gone=gone.is_set),
            ):
                pass

        assert time.monotonic() - started < WAIT_SECONDS

    @pytest.mark.parametrize("at_once", [5, 6])
    def test_as_many_at_once_as_the_pool_holds_is_refused(self, at_once: int) -> None:
        with pytest.raises(ConfigurationError, match="must leave the pool some"):
            Bounds(timeout_seconds=1, at_once=at_once, pool=5)

    def test_the_processs_are_the_settings_below_the_pool(
        self, container: ServiceContainer
    ) -> None:
        held = container.dashboard_bounds()
        config = container.config()

        assert held is container.dashboard_bounds()
        assert held.timeout_seconds == 45
        assert held.at_once == 2
        assert held.at_once < config.db_pool_size + config.db_pool_max_overflow
