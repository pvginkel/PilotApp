"""The running step's and the run's figures (F156.13, F156.14)."""

import uuid

import pytest
from sqlalchemy.orm import Session as DbSession

from app import models
from app.models import Project, StepTiming, Turn
from app.models.reference import SessionState, TurnCause
from app.schemas.timeline_work import LongerThanUsual
from app.services.step_estimate import RunFigures, StepFigures
from tests.services.step_estimate.support import (
    MINUTE,
    REPO,
    _active,
    _ago,
    _done,
    _estimates,
    _list,
    _list_again,
    _pending,
    _run,
    _timed,
    _timed_at,
)


class TestWorkEstimatesStepFigures:
    """A running step's row of the figures on hover or press (F156.13), of
    the timings it is read against."""

    def test_its_row_is_its_time_run_and_the_median_the_90th_percentile_and_the_longest(
        self, session: DbSession, run: uuid.UUID, past: uuid.UUID
    ) -> None:
        """The 90th percentile between the ninth and the tenth of ten: 26
        and a tenth of the 34 minutes to 60."""
        _timed(session, past, "write", [10, 12, 14, 16, 18, 20, 22, 24, 26, 60])
        _list(session, run, [_active("write", 7), _pending("write")])

        [row] = _estimates(session, [run])[run].step_figures

        assert (
            row.kind,
            row.label,
            row.so_far_seconds,
            row.longest_seconds,
            row.timings,
        ) == (
            "write",
            "Step 1",
            7 * MINUTE,
            60 * MINUTE,
            10,
        )
        assert row.normal_seconds == pytest.approx(19 * MINUTE)
        assert row.slow_seconds == pytest.approx(29.4 * MINUTE)
        assert (
            row.so_far_minutes,
            row.normal_minutes,
            row.slow_minutes,
            row.longest_minutes,
        ) == (7, 19, 29, 60)

    def test_it_reads_the_timings_the_time_left_reads(
        self, session: DbSession, run: uuid.UUID, past: uuid.UUID
    ) -> None:
        """Those that began as it did where five did, under the running
        step's setting."""
        _timed(session, past, "write", [20] * 6)
        _timed(session, past, "write", [40, 60, 80, 100, 120], listed=False, age=1.5)
        _list(session, run, [_active("write", 10, listed=False)])

        [row] = _estimates(session, [run])[run].step_figures
        [fewer] = _estimates(session, [run], running=3)[run].step_figures

        assert (row.normal_seconds, row.longest_seconds, row.timings) == (
            80 * MINUTE,
            120 * MINUTE,
            5,
        )
        assert (fewer.normal_seconds, fewer.longest_seconds, fewer.timings) == (
            60 * MINUTE,
            80 * MINUTE,
            3,
        )

    def test_several_running_steps_have_a_row_each_in_the_lists_order_by_its_label(
        self, session: DbSession, run: uuid.UUID, past: uuid.UUID
    ) -> None:
        _timed(session, past, "write", [30] * 10)
        _timed(session, past, "review", [8] * 10)
        _list(
            session,
            run,
            [_done("write", 30), _active("review", 2), _active("write", 10)],
        )

        rows = _estimates(session, [run])[run].step_figures

        assert [
            (row.kind, row.label, row.so_far_minutes, row.normal_minutes)
            for row in rows
        ] == [
            ("review", "Step 2", 2, 8),
            ("write", "Step 3", 10, 30),
        ]

    def test_a_step_with_no_kind_or_too_few_timings_has_no_row_and_the_rest_stand(
        self, session: DbSession, run: uuid.UUID, past: uuid.UUID
    ) -> None:
        """A work item with no estimate whose marked step's alert stands
        alone keeps that step's row."""
        _timed(session, past, "write", [20] * 10)
        _timed(session, past, "sweep", [5] * 4)
        _list(
            session,
            run,
            [
                _active("sweep", 3),
                _active("write", 5, marked=True),
                _active(None, 2),
            ],
        )

        estimate = _estimates(session, [run])[run]

        assert (estimate.seconds, estimate.longer_than_usual) == (
            None,
            LongerThanUsual.MARKED,
        )
        assert [row.kind for row in estimate.step_figures] == ["write"]

    def test_a_step_that_outran_its_60_keeps_its_row(
        self, session: DbSession, run: uuid.UUID, past: uuid.UUID
    ) -> None:
        _timed(session, past, "write", [20] * 9 + [45])
        _list(session, run, [_active("write", 46)])

        estimate = _estimates(session, [run])[run]

        assert estimate.longer_than_usual is LongerThanUsual.OUTRUN
        assert [
            (row.so_far_minutes, row.longest_minutes) for row in estimate.step_figures
        ] == [(46, 45)]

    def test_its_time_run_counts_from_the_later_of_its_start_and_the_turns(
        self,
        session: DbSession,
        project: Project,
        project_session: models.Session,
        past: uuid.UUID,
    ) -> None:
        resumed = _run(session, project, project_session, turn=4)
        _timed(session, past, "write", [30] * 10)
        _list(session, resumed, [_active("write", 10)])

        [row] = _estimates(session, [resumed])[resumed].step_figures

        assert row.so_far_seconds == 4 * MINUTE


def _row(seconds: float) -> StepFigures:
    return StepFigures(
        kind="write",
        label="Write",
        so_far_seconds=seconds,
        normal_seconds=seconds,
        slow_seconds=seconds,
        longest_seconds=round(seconds),
        timings=60,
    )


class TestStepFiguresMinutes:
    @pytest.mark.parametrize(
        ("seconds", "words"),
        [
            (0, 0),
            (29, 0),
            (30, 1),
            (18 * MINUTE + 29, 18),
            (18 * MINUTE + 30, 19),
            (59 * MINUTE + 40, 60),
            (130 * MINUTE + 20, 130),
            (132 * MINUTE + 31, 133),
        ],
    )
    def test_a_time_run_and_the_longest_are_to_the_nearest_minute(
        self, seconds: float, words: int
    ) -> None:
        row = _row(seconds)

        assert (row.so_far_minutes, row.longest_minutes) == (words, words)

    @pytest.mark.parametrize(
        ("minutes", "words"),
        [
            (0.4, 0),
            (19.4, 19),
            (19.5, 20),
            (59.4, 59),
            (59.5, 60),
            (62.4, 60),
            (62.5, 65),
            (130.4, 130),
            (132.4, 130),
            (132.5, 135),
            (627, 625),
        ],
    )
    def test_normal_and_slow_are_to_the_nearest_minute_under_an_hour_and_five_from_one(
        self, minutes: float, words: int
    ) -> None:
        row = _row(minutes * MINUTE)

        assert (row.normal_minutes, row.slow_minutes) == (words, words)


class TestWorkEstimatesRunFigures:
    """The run's row of the figures on hover or press (F156.13): its time so
    far, which the alert's sentence says too (F156.14), its list at its
    kinds' prices as the timings stood at its start, and its slow, its
    normal times the factor."""

    @pytest.fixture(autouse=True)
    def _history(self, session: DbSession, past: uuid.UUID) -> None:
        _timed(session, past, "write", [20] * 10)
        _timed(session, past, "review", [8] * 10)

    def test_its_row_is_its_so_far_its_list_at_its_kinds_prices_and_its_slow(
        self, session: DbSession, run: uuid.UUID
    ) -> None:
        """A done step's 30 minutes and the running one's 6 so far; 20, 8
        and 20 normal; and 1.6 times that slow, 76.8 minutes, to the nearest
        five."""
        _timed_at(session, run, "write", [30], ended=49)
        _list(
            session,
            run,
            [_done("write", 50), _active("review", 6), _pending("write")],
        )

        estimate = _estimates(session, [run])[run]

        figures = estimate.run_figures
        assert figures is not None
        assert figures.so_far_seconds == 36 * MINUTE
        assert figures.normal_seconds == pytest.approx(48 * MINUTE)
        assert figures.slow_seconds == pytest.approx(76.8 * MINUTE)
        assert (
            figures.so_far_minutes,
            figures.normal_minutes,
            figures.slow_minutes,
        ) == (36, 48, 75)
        assert estimate.ran_seconds == 36 * MINUTE

    def test_a_list_of_one_step_has_none_and_its_so_far_still_stands(
        self, session: DbSession, run: uuid.UUID
    ) -> None:
        """A timing of a step its list no longer holds counts in it."""
        _timed_at(session, run, "review", [8], ended=20)
        _list(session, run, [_active("write", 12)])

        estimate = _estimates(session, [run])[run]

        assert (estimate.run_figures, estimate.ran_seconds) == (None, 20 * MINUTE)

    def test_a_step_not_listed_ahead_adds_nothing_to_its_normal(
        self, session: DbSession, run: uuid.UUID
    ) -> None:
        _list(
            session,
            run,
            [
                _done("review", 50, listed=False),
                _active("write", 5),
                _pending("review"),
            ],
        )

        figures = _estimates(session, [run])[run].run_figures

        assert figures is not None
        assert figures.normal_seconds == pytest.approx((20 + 8) * MINUTE)

    def test_a_list_with_no_step_listed_ahead_has_none_and_its_so_far_still_stands(
        self, session: DbSession, run: uuid.UUID
    ) -> None:
        """Every step first seen as it began: its normal would price nothing,
        a row of zeros beside its time so far."""
        _timed_at(session, run, "review", [8], ended=20)
        _list(
            session,
            run,
            [_done("review", 20, listed=False), _active("write", 12, listed=False)],
        )

        estimate = _estimates(session, [run])[run]

        assert (estimate.run_figures, estimate.ran_seconds) == (None, 20 * MINUTE)

    def test_its_prices_are_the_timings_as_they_stood_at_its_start(
        self, session: DbSession, run: uuid.UUID, past: uuid.UUID
    ) -> None:
        """A `write` ended since the run began is not among them, a `review`
        ended at the instant it began is: 20 and 110 over 11."""
        _timed_at(session, past, "write", [200], ended=239)
        _timed_at(session, past, "review", [30], ended=240)
        _list(session, run, [_active("review", 5), _pending("write")])

        figures = _estimates(session, [run])[run].run_figures

        assert figures is not None
        assert figures.normal_seconds == pytest.approx((10 + 20) * MINUTE)

    def test_its_normal_grows_only_as_its_list_gains_a_step(
        self, session: DbSession, run: uuid.UUID, past: uuid.UUID
    ) -> None:
        _list(session, run, [_active("write", 5), _pending("review")])
        before = _estimates(session, [run])[run].run_figures
        _timed_at(session, past, "write", [200], ended=2)
        moved = _estimates(session, [run])[run].run_figures
        _list_again(
            session,
            run,
            [_active("write", 5), _pending("review"), _pending("write")],
        )
        grown = _estimates(session, [run])[run].run_figures

        assert before is not None and moved is not None and grown is not None
        assert [each.normal_seconds for each in (before, moved, grown)] == [
            pytest.approx(28 * MINUTE),
            pytest.approx(28 * MINUTE),
            pytest.approx(48 * MINUTE),
        ]

    def test_a_kind_with_no_price_at_its_start_leaves_no_row(
        self, session: DbSession, run: uuid.UUID, past: uuid.UUID
    ) -> None:
        """Ten timings of a kind, every one ended since the run began: the
        time left prices it, the run's normal could not."""
        _timed_at(session, past, "ship", [10] * 10, ended=60)
        _list(session, run, [_active("write", 5), _pending("ship")])

        estimate = _estimates(session, [run])[run]

        assert estimate.seconds is not None
        assert estimate.run_figures is None

    @pytest.mark.parametrize(("listed", "stands"), [(True, False), (False, True)])
    def test_a_step_with_no_kind_listed_ahead_leaves_no_row(
        self, session: DbSession, run: uuid.UUID, listed: bool, stands: bool
    ) -> None:
        """A done step with no kind is no matter to the time left; to the
        run's normal it is unless it was not listed ahead."""
        _list(
            session,
            run,
            [_done(None, 30, listed=listed), _active("write", 5), _pending("write")],
        )

        estimate = _estimates(session, [run])[run]

        assert estimate.seconds is not None
        assert (estimate.run_figures is not None) is stands

    def test_its_slow_factor_is_a_setting(
        self, session: DbSession, run: uuid.UUID
    ) -> None:
        _list(session, run, [_active("write", 5), _pending("write")])

        figures = _estimates(session, [run], slow_factor=2.5)[run].run_figures

        assert figures is not None
        assert (figures.normal_seconds, figures.slow_seconds) == (
            pytest.approx(40 * MINUTE),
            pytest.approx(100 * MINUTE),
        )


class TestWorkEstimatesTheRun:
    """The run is the work items on the running one's conversation, the
    running one alone where it has none; its start its first work item's
    first turn (F156.13)."""

    @pytest.fixture(autouse=True)
    def _history(self, session: DbSession, past: uuid.UUID) -> None:
        _timed(session, past, "write", [20] * 10)

    def _on(
        self,
        session: DbSession,
        project: Project,
        project_session: models.Session,
        conversation: str | None,
        *,
        began: float,
        state: SessionState = SessionState.ENDED,
    ) -> uuid.UUID:
        return _run(
            session,
            project,
            project_session,
            state=state,
            began=began,
            turn=began,
            conversation=conversation,
        )

    def test_its_so_far_counts_every_work_item_on_its_conversation_and_no_other(
        self, session: DbSession, project: Project, project_session: models.Session
    ) -> None:
        """Not another conversation's, nor one with none, `past`."""
        earlier = self._on(session, project, project_session, "run-1", began=300)
        _timed_at(session, earlier, "write", [25], ended=280)
        other = self._on(session, project, project_session, "run-2", began=200)
        _timed_at(session, other, "write", [50], ended=100)
        current = self._on(
            session,
            project,
            project_session,
            "run-1",
            began=100,
            state=SessionState.RUNNING,
        )
        _timed_at(session, current, "write", [15], ended=60)
        _list(
            session,
            current,
            [_done("write", 75, listed=None), _active("write", 10)],
        )

        estimate = _estimates(session, [current])[current]

        assert estimate.ran_seconds == (25 + 15 + 10) * MINUTE
        assert estimate.run_figures is not None
        assert estimate.run_figures.so_far_seconds == (25 + 15 + 10) * MINUTE

    def test_its_start_is_its_first_work_items_first_turn(
        self,
        session: DbSession,
        project: Project,
        project_session: models.Session,
        past: uuid.UUID,
    ) -> None:
        """A timing ended after the first work item's first turn and before
        the running one's is not among its prices."""
        self._on(session, project, project_session, "run-1", began=300)
        current = self._on(
            session,
            project,
            project_session,
            "run-1",
            began=100,
            state=SessionState.RUNNING,
        )
        _timed_at(session, past, "write", [200], ended=200)
        _list(session, current, [_active("write", 10), _pending("write")])

        figures = _estimates(session, [current])[current].run_figures

        assert figures is not None
        assert figures.normal_seconds == pytest.approx(40 * MINUTE)

    def test_a_resume_restarts_neither_its_start_nor_its_so_far(
        self, session: DbSession, run: uuid.UUID, past: uuid.UUID
    ) -> None:
        """The Session's clock, which a Resume restarts, is not the run's:
        its done step's timing stays in its so far, its running step counts
        from the resumed turn, and its prices stay its first turn's."""
        _timed_at(session, run, "write", [40], ended=60)
        _timed_at(session, past, "write", [200], ended=10)
        resumed = session.get_one(models.Session, run)
        resumed.started_at = resumed.turn_started_at = _ago(2)
        session.add(
            Turn(
                session_id=run,
                seq=2,
                message="Go on.",
                started_at=_ago(2),
                cause_code=TurnCause.RESUME,
            )
        )
        _list(
            session,
            run,
            [_done("write", 61), _active("write", 30), _pending("write")],
        )

        estimate = _estimates(session, [run])[run]

        assert estimate.ran_seconds == (40 + 2) * MINUTE
        assert estimate.run_figures is not None
        assert estimate.run_figures.normal_seconds == pytest.approx(60 * MINUTE)

    @pytest.mark.parametrize(("known", "normal"), [(True, 60), (False, 40), (None, 60)])
    def test_a_step_its_list_brings_begun_counts_as_the_run_listed_it(
        self,
        session: DbSession,
        project: Project,
        project_session: models.Session,
        known: bool | None,
        normal: float,
    ) -> None:
        """A continuation's first list brings the run's done steps begun,
        their listing unknown: as the work item that ran them listed them,
        listed where none knows."""
        earlier = self._on(session, project, project_session, "run-1", began=300)
        _list(session, earlier, [_done("write", 290, listed=known), _pending("write")])
        current = self._on(
            session,
            project,
            project_session,
            "run-1",
            began=100,
            state=SessionState.RUNNING,
        )
        _list(
            session,
            current,
            [
                _done("write", 290, listed=None),
                _active("write", 10, listed=None),
                _pending("write"),
            ],
        )

        figures = _estimates(session, [current])[current].run_figures

        assert figures is not None
        assert figures.normal_seconds == pytest.approx(normal * MINUTE)

    def test_another_conversations_listing_is_not_the_runs(
        self, session: DbSession, project: Project, project_session: models.Session
    ) -> None:
        other = self._on(session, project, project_session, "run-2", began=300)
        _list(session, other, [_done("write", 290, listed=False)])
        current = self._on(
            session,
            project,
            project_session,
            "run-1",
            began=100,
            state=SessionState.RUNNING,
        )
        _list(
            session,
            current,
            [_done("write", 90, listed=None), _active("write", 10)],
        )

        figures = _estimates(session, [current])[current].run_figures

        assert figures is not None
        assert figures.normal_seconds == pytest.approx(40 * MINUTE)

    def test_a_work_item_with_no_conversation_is_a_run_of_its_own(
        self,
        session: DbSession,
        project: Project,
        project_session: models.Session,
        past: uuid.UUID,
    ) -> None:
        """Another with none counts in neither its so far nor its start: a
        `write` of 200 ended between the other's first turn and its own is
        among its prices, with the other's of 50."""
        other = self._on(session, project, project_session, None, began=600)
        _timed_at(session, other, "write", [50], ended=500)
        _timed_at(session, past, "write", [200], ended=300)
        current = self._on(
            session,
            project,
            project_session,
            None,
            began=240,
            state=SessionState.RUNNING,
        )
        _list(session, current, [_active("write", 10), _pending("write")])

        estimate = _estimates(session, [current])[current]

        assert estimate.ran_seconds == 10 * MINUTE
        assert estimate.run_figures is not None
        assert estimate.run_figures.normal_seconds == pytest.approx(
            2 * (200 + 200 + 50) / 12 * MINUTE
        )

    def test_a_seeded_timing_on_its_work_item_is_not_the_runs(
        self, session: DbSession, run: uuid.UUID
    ) -> None:
        """A seed's timings hang on the work item that ran the seed."""
        session.add(
            StepTiming(
                work_id=run,
                kind_code="write",
                ended_at=_ago(60),
                duration=30 * MINUTE,
                listed_ahead=True,
                key="seeded-1",
                repo=REPO,
            )
        )
        session.flush()
        _list(session, run, [_active("write", 10)])

        assert _estimates(session, [run])[run].ran_seconds == 10 * MINUTE


def _run_row(seconds: float) -> RunFigures:
    return RunFigures(
        so_far_seconds=seconds, normal_seconds=seconds, slow_seconds=seconds
    )


class TestRunFiguresMinutes:
    @pytest.mark.parametrize(
        ("seconds", "words"),
        [(29, 0), (30, 1), (18 * MINUTE + 30, 19), (132 * MINUTE + 31, 133)],
    )
    def test_its_so_far_is_to_the_nearest_minute(
        self, seconds: float, words: int
    ) -> None:
        assert _run_row(seconds).so_far_minutes == words

    @pytest.mark.parametrize(
        ("minutes", "words"),
        [(19.4, 19), (59.5, 60), (62.4, 60), (62.5, 65), (132.5, 135)],
    )
    def test_its_normal_and_slow_are_to_the_nearest_minute_under_an_hour_and_five_from_one(
        self, minutes: float, words: int
    ) -> None:
        row = _run_row(minutes * MINUTE)

        assert (row.normal_minutes, row.slow_minutes) == (words, words)
