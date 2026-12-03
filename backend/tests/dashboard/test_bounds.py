"""The bounds every statement of the dashboard's engine runs under (F154.5):
a read-only transaction of its own under the timeout, which bounds the read
whole, its wait for a slot and its statements together, the reads of one
answer sharing one deadline, a holdable read waiting while a spec holds it,
`work_mem` never raised, a view's read at the cluster's own parallel workers
and a count's serial, a statement past the timeout or the limit on temporary
files refused with a reason told apart by PostgreSQL's code, one whose read
got its slot late refused as the engine busy, and the statements at once
bounded below the app's pool, the count tasks' one fewer."""

import re
import threading
from collections.abc import Iterator

import pytest
from sqlalchemy import Engine, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session as DbSession

from app.dashboard.bounds import Bounds
from app.exceptions import ConfigurationError, QueryRefusedException
from app.models import Project, User
from app.services.container import ServiceContainer
from tests.support.dashboard import held, sent


def _setting(session: DbSession, name: str) -> str:
    return str(session.execute(text(f"SHOW {name}")).scalar_one())


@pytest.fixture
def bounds() -> Bounds:
    return Bounds(timeout_seconds=0.2, at_once=2, pool=5)


@pytest.fixture
def other(session: DbSession) -> Iterator[DbSession]:
    """A session on a connection of its own, beside the test's."""
    bind = session.get_bind()
    assert not isinstance(bind, Engine)
    opened = DbSession(bind=bind.engine)
    try:
        yield opened
    finally:
        opened.close()


class TestBounds:
    def test_a_read_is_read_only_under_the_timeout(
        self, session: DbSession, bounds: Bounds
    ) -> None:
        with bounds.read(session) as db:
            assert _setting(db, "transaction_read_only") == "on"
            assert 0 < int(_setting(db, "statement_timeout").removesuffix("ms")) <= 200

    def test_its_statements_share_the_timeout(self, session: DbSession) -> None:
        bounds = Bounds(timeout_seconds=1, at_once=2, pool=5)

        with (
            pytest.raises(QueryRefusedException) as refused,
            bounds.read(session) as db,
        ):
            db.execute(text("SELECT pg_sleep(0.6)"))
            db.execute(text("SELECT pg_sleep(0.6)"))

        assert refused.value.reason == "timeout"

    def test_reads_given_one_deadline_share_it(self, session: DbSession) -> None:
        bounds = Bounds(timeout_seconds=1, at_once=2, pool=5)
        deadline = bounds.deadline()

        with bounds.read(session, deadline) as db:
            db.execute(text("SELECT pg_sleep(0.6)"))
        with (
            pytest.raises(QueryRefusedException) as refused,
            bounds.read(session, deadline) as db,
        ):
            db.execute(text("SELECT pg_sleep(0.6)"))

        assert refused.value.reason == "timeout"

    def test_a_read_that_got_its_slot_late_is_refused_as_busy(
        self, session: DbSession
    ) -> None:
        bounds = Bounds(timeout_seconds=1.5, at_once=2, pool=5)
        holding = held(bounds, session)
        holding.__enter__()
        freed = threading.Timer(1.0, holding.__exit__, (None, None, None))
        freed.start()
        try:
            with (
                pytest.raises(QueryRefusedException) as refused,
                bounds.read(session) as db,
            ):
                db.execute(text("SELECT pg_sleep(1)"))
        finally:
            freed.join()

        assert refused.value.reason == "busy"
        assert refused.value.error_code == "QUERY_BUSY"
        assert re.fullmatch(
            r"Cannot answer the dashboard's view because its read waited "
            r"1\.\d s for one of the engine's 2 statements at once, which left "
            r"its statements too little of the timeout of 1\.5 s",
            refused.value.message,
        )

    def test_its_wait_for_a_slot_counts_against_its_statements(
        self, session: DbSession
    ) -> None:
        bounds = Bounds(timeout_seconds=1.5, at_once=2, pool=5)
        holding = held(bounds, session)
        holding.__enter__()
        freed = threading.Timer(0.2, holding.__exit__, (None, None, None))
        freed.start()
        try:
            with (
                pytest.raises(QueryRefusedException) as refused,
                bounds.read(session) as db,
            ):
                db.execute(text("SELECT pg_sleep(1.5)"))
        finally:
            freed.join()

        assert refused.value.reason == "timeout"

    def test_a_write_in_it_is_refused_as_the_database_refuses_it(
        self, session: DbSession, bounds: Bounds, person: User
    ) -> None:
        with pytest.raises(DBAPIError) as refused, bounds.read(session) as db:
            db.execute(text("UPDATE users SET name = 'Someone else'"))

        assert getattr(refused.value.orig, "sqlstate", None) == "25006"

    def test_it_leaves_the_callers_settings_as_they_were(
        self, session: DbSession, bounds: Bounds, person: User
    ) -> None:
        before = _setting(session, "statement_timeout")

        with bounds.read(session):
            pass

        assert _setting(session, "transaction_read_only") == "off"
        assert _setting(session, "statement_timeout") == before
        session.add(Project(created_by_user_id=person.id))
        session.flush()

    def test_it_reads_what_the_caller_wrote_before_it(
        self, session: DbSession, bounds: Bounds, project: Project
    ) -> None:
        with bounds.read(session) as db:
            found = db.execute(
                text("SELECT count(*) FROM projects WHERE id = :id"),
                {"id": project.id},
            ).scalar_one()

        assert found == 1

    def test_a_views_read_runs_at_the_clusters_workers_and_a_counts_serial(
        self, session: DbSession, bounds: Bounds
    ) -> None:
        cluster = _setting(session, "max_parallel_workers_per_gather")

        with bounds.read(session) as db:
            viewed = _setting(db, "max_parallel_workers_per_gather")
        with bounds.read(session, count=True) as db:
            counted = _setting(db, "max_parallel_workers_per_gather")

        assert cluster != "0"
        assert (viewed, counted) == (cluster, "0")
        assert _setting(session, "max_parallel_workers_per_gather") == cluster

    def test_it_never_raises_work_mem(self, session: DbSession, bounds: Bounds) -> None:
        cluster = _setting(session, "work_mem")

        with sent(session) as statements, bounds.read(session) as db:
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
        self, session: DbSession, bounds: Bounds
    ) -> None:
        session.execute(text("SET LOCAL work_mem = '64kB'"))
        session.execute(text("SET LOCAL temp_file_limit = '64kB'"))

        with (
            pytest.raises(QueryRefusedException) as refused,
            bounds.read(session) as db,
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
        self, session: DbSession, bounds: Bounds
    ) -> None:
        with pytest.raises(DBAPIError) as raised, bounds.read(session) as db:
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
            with bounds.read(session) as db:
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

            with bounds.read(session, count=count) as db:
                assert db.execute(text("SELECT 1")).scalar_one() == 1

    def test_held_a_holdable_read_waits_for_the_hold_to_end_and_another_goes_on(
        self, session: DbSession, other: DbSession
    ) -> None:
        bounds = Bounds(timeout_seconds=5, at_once=2, pool=5)
        bounds.hold(True)
        with bounds.read(session) as db:
            assert db.execute(text("SELECT 1")).scalar_one() == 1
        entered = threading.Event()

        def held() -> None:
            with bounds.read(other, holdable=True):
                entered.set()

        waiting = threading.Thread(target=held)
        waiting.start()
        try:
            assert not entered.wait(0.3)
            bounds.hold(False)
            assert entered.wait(2)
        finally:
            bounds.hold(False)
            waiting.join()

    def test_a_held_read_past_its_deadline_is_refused_as_one(
        self, session: DbSession, bounds: Bounds
    ) -> None:
        bounds.hold(True)

        with (
            pytest.raises(QueryRefusedException) as refused,
            bounds.read(session, holdable=True),
        ):
            pass

        assert refused.value.reason == "timeout"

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
