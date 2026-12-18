"""The read a work item's estimate makes, in one statement: each running work item's run with its
list, and the last timings of each kind its estimate can read."""

import uuid
from collections.abc import Generator, Iterator
from typing import Any

import pytest
from flask import Flask
from sqlalchemy import Connection, Engine, event, insert, update
from sqlalchemy.orm import Session as DbSession

from app import models
from app.extensions import db
from app.models import ProgressStep, Project, StepTiming
from app.models.reference import ProgressState, SessionState
from tests.services.step_estimate.support import (
    MINUTE,
    NOW,
    OTHER_REPO,
    REPO,
    _active,
    _done,
    _estimates,
    _list,
    _pending,
    _run,
    _timed,
    _timed_at,
)
from tests.support.statements import sent


class TestWorkEstimatesRead:
    def test_the_estimates_stand_in_the_order_asked_with_the_time_each_has_run(
        self,
        session: DbSession,
        project: Project,
        project_session: models.Session,
        past: uuid.UUID,
    ) -> None:
        first = _run(session, project, project_session)
        second = _run(session, project, project_session)
        _timed(session, past, "write", [30] * 10)
        _list(session, first, [_active("write", 12.5)])
        _list(session, second, [_active("write", 20)])

        estimates = _estimates(session, [second, uuid.uuid4(), first])

        assert [
            (estimate.work_id, estimate.ran_seconds) for estimate in estimates.values()
        ] == [(second, 20 * MINUTE), (first, 750)]
        assert list(estimates) == [second, first]

    def test_no_work_item_asked_reads_nothing(self, session: DbSession) -> None:
        with sent(session) as statements:
            assert _estimates(session, []) == {}

        assert statements.texts == []

    def test_any_number_of_work_items_and_kinds_is_one_statement(
        self,
        session: DbSession,
        project: Project,
        project_session: models.Session,
        past: uuid.UUID,
    ) -> None:
        """The running Sessions with their runs' starts and timings, their
        lists with their runs' other listings, their repos' own timings and
        all repos', as they stand, as they stood when each running step
        began and as they stood when each run began, in one snapshot of the
        record; the runs here on a conversation of two, three and none."""
        works = []
        for number, repo in enumerate((REPO, OTHER_REPO, None)):
            conversation = None if repo is None else f"conversation-{number}"
            for _earlier in range(number + 1):
                earlier = _run(
                    session,
                    project,
                    project_session,
                    repo=repo,
                    state=SessionState.ENDED,
                    began=300,
                    conversation=conversation,
                )
                _list(session, earlier, [_done("write", 290), _pending("review")])
                _timed_at(session, earlier, "sweep", [10], ended=280, repo=repo)
            works.append(
                _run(
                    session,
                    project,
                    project_session,
                    repo=repo,
                    conversation=conversation,
                )
            )
        for kind in ("write", "review", "ship"):
            _timed(session, past, kind, [20] * 10)
        for began, work_id in enumerate(works, start=5):
            _list(
                session,
                work_id,
                [
                    _done("write", 290, listed=None),
                    _active("write", began),
                    _active("review", 2),
                    _pending("ship"),
                ],
            )

        with sent(session) as statements:
            estimates = _estimates(session, works)

        assert list(estimates) == works
        assert [len(each.step_figures) for each in estimates.values()] == [2, 2, 2]
        assert [
            (each.run_figures.normal_minutes, each.ran_seconds // MINUTE)
            for each in estimates.values()
            if each.run_figures is not None
        ] == [(80, 10 + 5 + 2), (80, 20 + 6 + 2), (80, 7 + 2)]
        assert len(statements.texts) == 1


class TestWorkEstimatesPlans:
    """The plans of the estimates' reads, on a database of their own: at this
    size the planner weighs a repo's read of a kind's last timings on the
    repo's index and on the kind's alike, and breaks the tie on their files'
    sizes and the table's, which the rows a test before rolled back on the
    worker's database leave grown."""

    @pytest.fixture
    def session(self, committed_app: Flask) -> Generator[DbSession]:
        """The test's session, on a clone of the run's template, rolled back
        at teardown."""
        with committed_app.app_context():
            engine = db.engine
        with DbSession(engine, expire_on_commit=False) as fresh:
            yield fresh

    def test_each_read_of_a_kinds_last_timings_ends_on_an_index(
        self,
        session: DbSession,
        project: Project,
        project_session: models.Session,
        past: uuid.UUID,
    ) -> None:
        """In a repo's own and in all repos', as they stand and as they
        stood when a step began, with no sort and no walk of the kind's other
        listing, another repo's timings or those ended since: the plan the
        planner has once a table this small is not read whole, on statistics
        in which a repo holds an eighth of its kind's timings."""
        works = [
            _run(session, project, project_session, repo=repo)
            for repo in (REPO, OTHER_REPO)
        ]
        for repo in (REPO, *(f"example/Repo{number}" for number in range(7))):
            _timed(session, past, "write", [20] * 10, repo=repo)
        for work_id in works:
            _list(session, work_id, [_active("write", 5), _pending("write")])
        connection = session.connection()
        # The pick between the kind's index and the repo's reads the table's
        # statistics, which are otherwise whatever autovacuum last left; on
        # statistics of a single repo the kind's index with a filter costs less.
        connection.exec_driver_sql("ANALYZE step_timings")
        with sent(session) as statements:
            _estimates(session, works)
        for path in ("seqscan", "bitmapscan", "sort"):
            connection.exec_driver_sql(f"SET LOCAL enable_{path} = off")

        (statement,) = statements.built
        compiled = statement.compile(
            connection, compile_kwargs={"render_postcompile": True}
        )
        plan = connection.exec_driver_sql(
            f"EXPLAIN (FORMAT JSON) {compiled.string}", compiled.params
        ).scalar_one()[0]["Plan"]

        scans = [
            scan
            for node in _nodes(plan)
            if node["Node Type"] == "Limit"
            for scan in node["Plans"]
        ]
        assert sorted(scan.get("Index Name") for scan in scans) == [
            "ix_step_timings_kind_code_listed_ahead_ended_at",
            "ix_step_timings_repo_kind_code_listed_ahead_ended_at",
        ]
        for scan in scans:
            assert (scan["Node Type"], scan["Scan Direction"]) == (
                "Index Scan",
                "Backward",
            )
            assert "Filter" not in scan


def _nodes(node: dict[str, Any]) -> Iterator[dict[str, Any]]:
    """`node` of a plan and every node under it."""
    yield node
    for child in node.get("Plans", ()):
        yield from _nodes(child)


class TestWorkEstimatesAcrossAWrite:
    """An estimate read while a progress write commits, on a database of its
    own, the write on a connection of its own."""

    @pytest.fixture
    def engine(self, committed_app: Flask) -> Engine:
        with committed_app.app_context():
            return db.engine

    @pytest.fixture
    def writer(self, engine: Engine) -> Generator[Connection]:
        """The write's connection, taken before the test's session takes
        one."""
        with engine.connect() as connection:
            yield connection

    @pytest.fixture
    def session(self, engine: Engine, writer: Connection) -> Generator[DbSession]:
        """The test's session, on a clone of the run's template; what it
        commits stays until the clone is dropped."""
        with DbSession(engine, expire_on_commit=False) as fresh:
            yield fresh

    def test_a_write_committed_while_it_reads_is_read_whole_or_not_at_all(
        self,
        session: DbSession,
        writer: Connection,
        project: Project,
        project_session: models.Session,
        past: uuid.UUID,
    ) -> None:
        """The run's `write` done in 20 minutes, its `review` running for 10
        and its `ship` not begun; a progress write ends the review and begins
        the ship, its Step Timing with them, committed once the estimate's
        first statement has run: the estimate answers the run as it stood
        before the write, read after it as it stands after, 30 minutes so far
        either way."""
        run = _run(session, project, project_session)
        for kind in ("write", "review", "ship"):
            _timed(session, past, kind, [20] * 10)
        _list(
            session,
            run,
            [_done("write", 40), _active("review", 10), _pending("ship")],
        )
        _timed_at(session, run, "write", [20], ended=39)
        session.commit()
        connection = session.connection()
        before = _estimates(session, [run])[run]

        def publish(*_: object) -> None:
            of_run = ProgressStep.work_id == run
            writer.execute(
                update(ProgressStep)
                .where(of_run, ProgressStep.position == 2)
                .values(state_code=ProgressState.DONE, ended_at=NOW)
            )
            writer.execute(
                update(ProgressStep)
                .where(of_run, ProgressStep.position == 3)
                .values(
                    state_code=ProgressState.ACTIVE, started_at=NOW, listed_ahead=True
                )
            )
            writer.execute(
                insert(StepTiming).values(
                    work_id=run,
                    kind_code="review",
                    ended_at=NOW,
                    duration=10 * MINUTE,
                    listed_ahead=True,
                    code="step-2",
                    repo=REPO,
                )
            )
            writer.commit()

        event.listen(connection, "after_cursor_execute", publish, once=True)
        across = _estimates(session, [run])[run]
        after = _estimates(session, [run])[run]

        assert across == before
        assert before.ran_seconds == after.ran_seconds == 30 * MINUTE
        assert after.seconds != before.seconds
