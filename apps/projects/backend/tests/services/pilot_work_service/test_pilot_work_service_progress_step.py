"""`pilot-work`'s `set_progress_step` (F85.4), the Step Timing of a step that goes done (F156.2), and each change of the steps moving the work item's status alone (F145.4)."""

from typing import Literal

import pytest
from flask import Flask
from sqlalchemy import select
from sqlalchemy import text as sql
from sqlalchemy.orm import Session as DbSession

from app import models
from app.database import scoped_session
from app.engine.bus import EngineEvent, WorkMoved
from app.exceptions import (
    AuthorizationException,
    InvalidOperationException,
    RecordNotFoundException,
)
from app.extensions import db
from app.models import Environment, ProgressStep, Project, Work
from app.models.reference import EnvironmentUse, ProgressState, SessionState
from app.services.container import ServiceContainer
from app.services.pilot_server import token_hash
from app.services.pilot_work_service import Worker
from app.utils.after_commit import clear_after_commit_callbacks
from tests.services.pilot_work_service.support import (
    ACTIVE,
    CODE_WRITER,
    DONE,
    EARLIER,
    ENVIRONMENT_ID,
    PENDING,
    REVIEW,
    THREAD,
    WHY,
    _Clock,
    _committed_work,
    _effect_records,
    _effects,
    _kinds,
    _listed,
    _session,
    _step,
    _stored,
    _timings,
    _turn_in_flight,
    _worker,
)
from tests.support.environments import reported_environment
from tests.support.locks import in_thread, lock_waits
from tests.support.supervisor import wait_until


def _timed(
    session: DbSession, run: models.Session
) -> list[tuple[str | None, str, int, bool | None, bool | None]]:
    """The run's timings: each one's code, kind, duration, listing and mark."""
    return [
        (
            timing.code,
            timing.kind_code,
            timing.duration,
            timing.listed_ahead,
            timing.marked,
        )
        for timing in _timings(session, run)
    ]


class TestPilotWorkServiceStepTiming:
    """F156.2: a step Pilot holds as not done that goes done with a kind and
    a duration is kept as a Step Timing, once."""

    def test_a_held_step_gone_done_with_a_kind_and_a_duration_is_timed(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        """Its end the server's clock at the move, its mark the step's as it
        went done, its listing the step's, and its repo its Work's."""
        run = _session(session, container, project, environment)
        pilot_work = container.pilot_work_service()
        pilot_work.set_progress(
            _worker(run),
            [
                _step("P1.code", state=ACTIVE, kind=CODE_WRITER, marked=True),
                _step("P1.review", kind=REVIEW, marked=True),
                _step("test", kind="test"),
            ],
        )

        with _Clock() as clock:
            pilot_work.set_progress(
                _worker(run),
                [
                    _step("P1.code", state=DONE, kind=CODE_WRITER, duration=1440),
                    _step(
                        "P1.review",
                        state=DONE,
                        kind=REVIEW,
                        duration=0,
                        marked=True,
                    ),
                    _step("test", state=ACTIVE, kind="test"),
                ],
            )

        assert _timed(session, run) == [
            ("P1.code", CODE_WRITER, 1440, None, None),
            ("P1.review", REVIEW, 0, True, True),
        ]
        code, review = _timings(session, run)
        [stored, *_] = _stored(session, run)
        assert clock.stamped(code.ended_at)
        assert code.ended_at == review.ended_at == stored.ended_at
        assert (code.key, code.repo) == (None, "example/Example")

    def test_a_step_with_no_kind_or_no_duration_leaves_none(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        run = _session(session, container, project, environment)
        pilot_work = container.pilot_work_service()
        pilot_work.set_progress(
            _worker(run), [_step("a"), _step("b", kind=REVIEW), _step("c")]
        )

        pilot_work.set_progress(
            _worker(run),
            [
                _step("a", state=DONE, duration=60),
                _step("b", state=DONE, kind=REVIEW),
                _step("c", state=DONE),
            ],
        )

        assert _timed(session, run) == []

    def test_a_step_first_seen_done_leaves_none(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        """A continuation's done steps arrive done at its Work's first list
        and are not timed again; nor is one a later list brings done."""
        run = _session(session, container, project, environment)
        pilot_work = container.pilot_work_service()

        pilot_work.set_progress(
            _worker(run),
            [
                _step("P1.code", state=DONE, kind=CODE_WRITER, duration=1440),
                _step("P1.review", state=ACTIVE, kind=REVIEW),
            ],
        )
        pilot_work.set_progress(
            _worker(run),
            [
                _step("P1.code", state=DONE, kind=CODE_WRITER, duration=1440),
                _step("P1.review", state=ACTIVE, kind=REVIEW),
                _step("P1.code-2", state=DONE, kind=CODE_WRITER, duration=300),
            ],
        )

        assert _timed(session, run) == []

    def test_a_step_is_timed_once_though_moved_back_and_done_again(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        """DB 572: no two timings of one Work have one code."""
        run = _session(session, container, project, environment)
        pilot_work = container.pilot_work_service()
        pilot_work.set_progress(_worker(run), [_step("a"), _step("b")])
        done = [
            _step("a", state=DONE, kind=CODE_WRITER, duration=600),
            _step("b", state=ACTIVE, kind=REVIEW),
        ]
        pilot_work.set_progress(_worker(run), done)
        [first] = _timings(session, run)
        ended_at = first.ended_at

        pilot_work.set_progress(_worker(run), done)
        pilot_work.set_progress_step(_worker(run), "a", ACTIVE)
        pilot_work.set_progress(
            _worker(run),
            [
                _step("a", state=DONE, kind=REVIEW, duration=900, marked=True),
                _step("b", state=DONE, kind=REVIEW, duration=120),
            ],
        )

        assert _timed(session, run) == [
            ("a", CODE_WRITER, 600, True, None),
            ("b", REVIEW, 120, True, None),
        ]
        assert _timings(session, run)[0].ended_at == ended_at

    def test_a_timing_stays_when_its_step_leaves_the_list(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        """DB 573; and its code, published anew, is not timed again."""
        run = _session(session, container, project, environment)
        pilot_work = container.pilot_work_service()
        pilot_work.set_progress(_worker(run), [_step("a"), _step("b")])
        pilot_work.set_progress(
            _worker(run),
            [_step("a", state=DONE, kind=CODE_WRITER, duration=600), _step("b")],
        )

        pilot_work.set_progress(_worker(run), [_step("b")])
        left = _timed(session, run)
        pilot_work.set_progress(_worker(run), [])
        pilot_work.set_progress(_worker(run), [_step("a")])
        pilot_work.set_progress(
            _worker(run), [_step("a", state=DONE, kind=CODE_WRITER, duration=5)]
        )

        assert left == [("a", CODE_WRITER, 600, True, None)]
        assert _timed(session, run) == left

    def test_a_step_set_progress_step_turns_done_leaves_none(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        """F85.4 takes no duration."""
        run = _session(session, container, project, environment)
        pilot_work = container.pilot_work_service()
        pilot_work.set_progress(
            _worker(run), [_step("a", state=ACTIVE, kind=CODE_WRITER)]
        )

        pilot_work.set_progress_step(_worker(run), "a", DONE)

        assert _timed(session, run) == []

    def test_a_timings_repo_is_its_works_as_it_is_written(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
    ) -> None:
        """DB 572: the Work's label, else its environment's, none with
        neither; stored, so that a later label leaves it."""
        environment = reported_environment(session)
        run = _session(session, container, project, environment)
        work = session.get_one(Work, run.id)
        pilot_work = container.pilot_work_service()
        pilot_work.set_progress(_worker(run), [_step("a"), _step("b"), _step("c")])

        def done(code: str) -> None:
            pilot_work.set_progress(
                _worker(run),
                [
                    _step(code, state=DONE, kind=CODE_WRITER, duration=60),
                    *(_step(other) for other in "abc" if other != code),
                ],
            )

        done("a")
        work.repo = None
        session.flush()
        done("b")
        environment.use_code = EnvironmentUse.POOL
        environment.server_created_at = EARLIER
        environment.repo = "example/Other"
        session.flush()
        done("c")

        assert {timing.code: timing.repo for timing in _timings(session, run)} == {
            "a": "example/Example",
            "b": None,
            "c": "example/Other",
        }

    def test_a_duration_on_a_step_the_call_leaves_not_done_is_refused(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        """Whether the call gives the state, the list holds it or the code is
        new; nothing changed, no kind met."""
        run = _session(session, container, project, environment)
        pilot_work = container.pilot_work_service()
        pilot_work.set_progress(_worker(run), [_step("a", state=ACTIVE), _step("b")])
        refusals = []

        for refused_step in (
            _step("a", state=ACTIVE, kind=REVIEW, duration=60),
            _step("b", state=PENDING, kind=REVIEW, duration=60),
            _step("a", kind=REVIEW, duration=60),
            _step("new", kind=REVIEW, duration=60),
        ):
            with pytest.raises(InvalidOperationException) as refused:
                pilot_work.set_progress(
                    _worker(run), [_step("first", kind=REVIEW), refused_step]
                )
            refusals.append(refused.value.message)

        assert refusals == [
            f"Cannot set the progress of work item {run.id} because step {code} has"
            " a duration and is not done"
            for code in ("a", "b", "a", "new")
        ]
        assert _listed(_stored(session, run)) == [
            ("a", "a", 1, ACTIVE),
            ("b", "b", 2, PENDING),
        ]
        assert _kinds(session) == []
        assert _timed(session, run) == []

    def test_a_duration_on_a_step_the_list_holds_done_is_taken_and_times_none(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        """A step given no state keeps its own, so the call leaves it done;
        Pilot did not hold it as not done."""
        run = _session(session, container, project, environment)
        pilot_work = container.pilot_work_service()
        pilot_work.set_progress(_worker(run), [_step("a", state=ACTIVE)])
        pilot_work.set_progress_step(_worker(run), "a", DONE)

        [kept] = pilot_work.set_progress(
            _worker(run), [_step("a", kind=CODE_WRITER, duration=60)]
        )

        assert (kept.state_code, kept.kind_code) == (DONE, CODE_WRITER)
        assert _timed(session, run) == []


_Stamp = Literal["earlier", "now"] | None


class TestPilotWorkServiceSetProgressStep:
    @pytest.mark.parametrize(
        ("before", "after", "started", "ended"),
        [
            (PENDING, ACTIVE, "now", None),
            (PENDING, DONE, "now", "now"),
            (ACTIVE, DONE, "earlier", "now"),
            (DONE, ACTIVE, "earlier", None),
            (DONE, PENDING, "earlier", None),
            (ACTIVE, PENDING, "earlier", None),
            (DONE, DONE, "earlier", "earlier"),
            (ACTIVE, ACTIVE, "earlier", None),
            (PENDING, PENDING, None, None),
        ],
    )
    def test_the_step_moves_its_start_written_once_its_end_while_done(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        before: ProgressState,
        after: ProgressState,
        started: _Stamp,
        ended: _Stamp,
    ) -> None:
        """DB 287: the start written when the step first goes `active` or
        `done`, never changed after; the end written when it goes `done`,
        cleared when it leaves it."""
        run = _session(session, container, project, environment)
        pilot_work = container.pilot_work_service()
        pilot_work.set_progress(_worker(run), [_step("test", state=before)])
        [test] = _stored(session, run)
        test.started_at = None if before is PENDING else EARLIER
        test.ended_at = EARLIER if before is DONE else None
        session.flush()

        with _Clock() as clock:
            [moved] = pilot_work.set_progress_step(_worker(run), "test", after)

        assert moved.state_code == after
        for stamp, expected in ((moved.started_at, started), (moved.ended_at, ended)):
            if expected == "now":
                assert clock.stamped(stamp)
            else:
                assert stamp == (EARLIER if expected == "earlier" else None)

    def test_every_step_keeps_its_place(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        run = _session(session, container, project, environment)
        pilot_work = container.pilot_work_service()
        pilot_work.set_progress(
            _worker(run), [_step("P1.code", state=DONE), _step("test"), _step("docs")]
        )

        answered = pilot_work.set_progress_step(_worker(run), "docs", ACTIVE)

        assert _listed(answered) == [
            ("P1.code", "P1.code", 1, DONE),
            ("test", "test", 2, PENDING),
            ("docs", "docs", 3, ACTIVE),
        ]
        assert _listed(_stored(session, run)) == _listed(answered)

    def test_a_code_not_on_the_list_is_refused_and_changes_nothing(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        run = _session(session, container, project, environment)
        pilot_work = container.pilot_work_service()
        pilot_work.set_progress(_worker(run), [_step("test")])

        with pytest.raises(RecordNotFoundException) as refused:
            pilot_work.set_progress_step(_worker(run), "docs", DONE)

        assert refused.value.message == "Progress step docs was not found"
        assert _listed(_stored(session, run)) == [("test", "test", 1, PENDING)]

    def test_a_turn_ended_after_the_gate_changes_nothing(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        run = _session(session, container, project, environment)
        pilot_work = container.pilot_work_service()
        pilot_work.set_progress(_worker(run), [_step("test")])
        run.state_code = SessionState.IDLE
        session.flush()

        with pytest.raises(AuthorizationException):
            pilot_work.set_progress_step(_worker(run), "test", ACTIVE)

        assert _listed(_stored(session, run)) == [("test", "test", 1, PENDING)]


class TestPilotWorkServiceProgressRecordsNoEffect:
    def test_neither_call_records_an_effect_or_a_line_of_the_servers(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        """F145.4; DB 289: a change of the list is no Effect, and writes no
        `server` record into the turn the call ran in."""
        run = _session(session, container, project, environment)
        _turn_in_flight(session, run)
        pilot_work = container.pilot_work_service()

        pilot_work.set_progress(_worker(run), [_step("test"), _step("docs")])
        pilot_work.set_progress_step(_worker(run), "test", ACTIVE)
        pilot_work.set_progress(_worker(run), [])

        assert _effect_records(session, run) == []
        assert _effects(session) == []


class TestPilotWorkServiceProgressMovesTheWork:
    """A call that changes the list tells the browsers once it commits, the
    work item's status alone, not the project's tab or head (F145.4)."""

    def test_each_change_moves_the_work_items_status_alone(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        engine_events: list[EngineEvent],
    ) -> None:
        run = _session(session, container, project, environment)
        clear_after_commit_callbacks()
        pilot_work = container.pilot_work_service()
        changes = [
            lambda: pilot_work.set_progress(
                _worker(run), [_step("test", "Test"), _step("docs", "Docs")]
            ),
            lambda: pilot_work.set_progress(
                _worker(run), [_step("test", "Test, again"), _step("docs", "Docs")]
            ),
            lambda: pilot_work.set_progress(
                _worker(run), [_step("docs", "Docs"), _step("test", "Test, again")]
            ),
            lambda: pilot_work.set_progress(
                _worker(run),
                [_step("docs", "Docs", ACTIVE), _step("test", "Test, again")],
            ),
            lambda: pilot_work.set_progress_step(_worker(run), "docs", DONE),
            lambda: pilot_work.set_progress(_worker(run), [_step("docs", "Docs")]),
            lambda: pilot_work.set_progress(
                _worker(run), [_step("docs", "Docs", why=WHY)]
            ),
            lambda: pilot_work.set_progress(_worker(run), [_step("docs", "Docs")]),
            lambda: pilot_work.set_progress(_worker(run), []),
        ]
        moved = []

        for change in changes:
            engine_events.clear()
            with scoped_session(container):
                change()
            moved.append(list(engine_events))

        assert moved == [[WorkMoved(project.id, run.id)]] * len(changes)

    def test_a_call_that_changes_nothing_moves_nothing(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        engine_events: list[EngineEvent],
    ) -> None:
        run = _session(session, container, project, environment)
        pilot_work = container.pilot_work_service()
        with scoped_session(container):
            pilot_work.set_progress(_worker(run), [])
        listed = [_step("test", "Test", ACTIVE), _step("docs", "Docs", why=WHY)]
        with scoped_session(container):
            pilot_work.set_progress(_worker(run), listed)
        engine_events.clear()

        with scoped_session(container):
            pilot_work.set_progress(_worker(run), listed)
            pilot_work.set_progress(
                _worker(run), [_step("test", "Test"), _step("docs", "Docs", why=WHY)]
            )
            pilot_work.set_progress_step(_worker(run), "test", ACTIVE)

        assert engine_events == []

    def test_a_kind_or_a_mark_changed_alone_moves_it(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        engine_events: list[EngineEvent],
    ) -> None:
        """The status carries the estimate, which reads both: a kind prices
        its step and a mark turns the badge red (F156.7)."""
        run = _session(session, container, project, environment)
        clear_after_commit_callbacks()
        pilot_work = container.pilot_work_service()
        with scoped_session(container):
            pilot_work.set_progress(_worker(run), [_step("test", state=ACTIVE)])
        lists = [
            [_step("test", state=ACTIVE, kind="code-writer")],
            [_step("test", state=ACTIVE, kind="code-reviewer")],
            [_step("test", state=ACTIVE, kind="code-reviewer", marked=True)],
            [_step("test", state=ACTIVE, kind="code-reviewer")],
            [_step("test", state=ACTIVE)],
        ]
        moved = []

        for steps in lists:
            engine_events.clear()
            with scoped_session(container):
                pilot_work.set_progress(_worker(run), steps)
            moved.append(list(engine_events))

        assert moved == [[WorkMoved(project.id, run.id)]] * len(lists)

    def test_the_same_kind_and_mark_or_other_conversations_move_nothing(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        engine_events: list[EngineEvent],
    ) -> None:
        run = _session(session, container, project, environment)
        clear_after_commit_callbacks()
        pilot_work = container.pilot_work_service()
        with scoped_session(container):
            pilot_work.set_progress(
                _worker(run),
                [_step("test", state=ACTIVE, kind="code-writer", marked=True)],
            )
        engine_events.clear()

        with scoped_session(container):
            pilot_work.set_progress(
                _worker(run),
                [
                    _step(
                        "test",
                        state=ACTIVE,
                        kind="code-writer",
                        marked=True,
                        conversations=[THREAD],
                    )
                ],
            )

        assert engine_events == []

    def test_a_refused_call_moves_nothing(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        engine_events: list[EngineEvent],
    ) -> None:
        run = _session(session, container, project, environment)
        clear_after_commit_callbacks()
        pilot_work = container.pilot_work_service()

        with pytest.raises(InvalidOperationException):
            pilot_work.set_progress(_worker(run), [_step("test"), _step("test")])
        with pytest.raises(RecordNotFoundException):
            pilot_work.set_progress_step(_worker(run), "docs", DONE)
        with scoped_session(container):
            pass

        assert engine_events == []


_Listed = list[tuple[str, ProgressState]]


class TestPilotWorkServiceProgressAtOnce:
    """A script's call from its loop's `wait` and the agent's own, on one
    work item's list at once, are served one after the other under the
    Session's row (V07)."""

    def test_a_code_added_by_both_lands_once_the_second_reading_the_first(
        self, committed_app: Flask
    ) -> None:
        container = committed_app.container
        worker = _committed_work(committed_app)

        def script() -> _Listed:
            with scoped_session(container):
                steps = container.pilot_work_service().set_progress(
                    worker, [_step("P1.code"), _step("test"), _step("docs")]
                )
                return [(step.code, step.state_code) for step in steps]

        with scoped_session(container):
            agents = container.pilot_work_service().set_progress(
                worker, [_step("P1.code"), _step("test", state=ACTIVE)]
            )
            first = [(step.code, step.state_code) for step in agents]
            second = in_thread(script)
            wait_until(lambda: lock_waits(container) == 1, "the script's call waiting")

        assert first == [("P1.code", PENDING), ("test", ACTIVE)]
        assert second.result() == [
            ("P1.code", PENDING),
            ("test", ACTIVE),
            ("docs", PENDING),
        ]

    def test_a_step_moved_while_the_list_is_published_is_kept(
        self, committed_app: Flask
    ) -> None:
        container = committed_app.container
        worker = _committed_work(committed_app)
        with scoped_session(container):
            container.pilot_work_service().set_progress(
                worker, [_step("P1.code", state=ACTIVE), _step("test")]
            )

        def script() -> _Listed:
            with scoped_session(container):
                steps = container.pilot_work_service().set_progress(
                    worker, [_step("P1.code"), _step("test"), _step("docs")]
                )
                return [(step.code, step.state_code) for step in steps]

        with scoped_session(container):
            container.pilot_work_service().set_progress_step(worker, "P1.code", DONE)
            second = in_thread(script)
            wait_until(lambda: lock_waits(container) == 1, "the script's call waiting")

        assert second.result() == [
            ("P1.code", DONE),
            ("test", PENDING),
            ("docs", PENDING),
        ]

    def test_a_kind_two_works_meet_at_once_stands_once(
        self, committed_app: Flask
    ) -> None:
        """A kind is every Work's, so no Session's row serves the two calls
        one after the other: the second waits on the first's Step Kind."""
        container = committed_app.container
        worker = _committed_work(committed_app)
        with scoped_session(container) as db_session:
            run = models.Session(
                project_id=worker.project_id,
                environment_id=ENVIRONMENT_ID,
                kind_code="work",
                cwd="/work/Example",
                token_hash=token_hash("other"),
                state_code=SessionState.RUNNING,
            )
            db_session.add(run)
            db_session.flush()
            container.record_service().place_work(
                db_session.get_one(Project, worker.project_id),
                run,
                "Reviewing the camp",
                repo="example/Example",
            )
            other = Worker(run.id, worker.project_id, ENVIRONMENT_ID, run.id)

        def others() -> list[str | None]:
            with scoped_session(container):
                steps = container.pilot_work_service().set_progress(
                    other, [_step("P1.code", state=ACTIVE, kind=CODE_WRITER)]
                )
                return [step.kind_code for step in steps]

        with scoped_session(container):
            container.pilot_work_service().set_progress(
                worker, [_step("P1.code", state=ACTIVE, kind=CODE_WRITER)]
            )
            second = in_thread(others)
            wait_until(lambda: lock_waits(container) == 1, "the other's call waiting")

        assert second.result() == [CODE_WRITER]
        with scoped_session(container) as db_session:
            assert _kinds(db_session) == [(CODE_WRITER, CODE_WRITER)]

    def test_a_call_that_waited_out_a_stop_changes_nothing(
        self, committed_app: Flask
    ) -> None:
        """Every change of the Session's state takes its row: a call admitted
        while its turn ran, then waiting on the row, reads the stop there and
        lists nothing (DB 286)."""
        container = committed_app.container
        worker = _committed_work(committed_app)
        with committed_app.app_context():
            engine = db.engine

        def publish() -> object:
            with scoped_session(container):
                return container.pilot_work_service().set_progress(
                    worker, [_step("test", state=ACTIVE)]
                )

        with engine.connect() as stop:
            stop.execute(
                sql("UPDATE sessions SET state_code = 'stopped' WHERE id = :id"),
                {"id": worker.session_id},
            )
            call = in_thread(publish)
            wait_until(lambda: lock_waits(container) == 1, "the call waiting")
            stop.commit()

        with pytest.raises(AuthorizationException):
            call.result()
        with scoped_session(container) as db_session:
            assert db_session.scalars(select(ProgressStep)).all() == []
