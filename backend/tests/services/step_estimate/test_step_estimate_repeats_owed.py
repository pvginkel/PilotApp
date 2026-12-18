"""The time a running work item still takes (F156.4 to F156.7): the repeats owed, no estimate,
longer than usual and the run's mark, and the timings of its kind a running step is read
against."""

import uuid
from collections.abc import Sequence

import pytest
from sqlalchemy.orm import Session as DbSession

from app.models.reference import ProgressState
from app.schemas.timeline_work import LongerThanUsual
from tests.services.step_estimate.support import (
    OTHER_REPO,
    _active,
    _done,
    _estimates,
    _list,
    _list_again,
    _minutes,
    _pending,
    _Step,
    _timed,
    _timed_at,
)


class TestWorkEstimatesRepeatsOwed:
    """A `write` is priced at 22.5 minutes, 2.5 of them its repeats' share,
    and a `review` at 9, 1 of it its share."""

    @pytest.fixture(autouse=True)
    def _history(self, session: DbSession, past: uuid.UUID) -> None:
        _timed(session, past, "write", [20] * 8)
        _timed(session, past, "write", [10] * 2, listed=False, age=1.5)
        _timed(session, past, "review", [8] * 8)
        _timed(session, past, "review", [4] * 2, listed=False, age=1.5)
        _timed(session, past, "ship", [5] * 10)

    def _left(
        self, session: DbSession, run: uuid.UUID, steps: Sequence[_Step]
    ) -> float:
        _list(session, run, steps)
        return _minutes(_estimates(session, [run])[run])

    def test_a_listed_step_owes_its_share_while_it_runs(
        self, session: DbSession, run: uuid.UUID
    ) -> None:
        assert self._left(session, run, [_active("write", 10)]) == pytest.approx(
            10 + 2.5
        )

    def test_an_unlisted_step_or_one_of_a_listing_unknown_owes_nothing(
        self, session: DbSession, run: uuid.UUID
    ) -> None:
        left = self._left(
            session,
            run,
            [_active("write", 10, listed=False), _active("write", 10, listed=None)],
        )

        assert left == pytest.approx(10 + 10)

    def test_done_it_owes_until_the_next_listed_step_on_the_list_is_done(
        self, session: DbSession, run: uuid.UUID
    ) -> None:
        """An unlisted step between the two releases nothing: the first
        `write` is released by the done `review`, which owes for the `ship`
        not begun."""
        left = self._left(
            session,
            run,
            [
                _done("write", 60),
                _done("ship", 50, listed=False),
                _done("review", 40),
                _pending("ship"),
            ],
        )

        assert left == pytest.approx(5 + 1)

    def test_done_it_owes_while_the_next_listed_step_runs(
        self, session: DbSession, run: uuid.UUID
    ) -> None:
        left = self._left(session, run, [_done("review", 40), _active("ship", 1)])

        assert left == pytest.approx(4 + 1)

    def test_an_unlisted_step_of_its_kind_begun_after_it_releases_it(
        self, session: DbSession, run: uuid.UUID
    ) -> None:
        """The next listed step, the `ship`, has not begun: the second
        `write` alone releases the first."""
        left = self._left(
            session,
            run,
            [
                _done("write", 60),
                _active("write", 10, listed=False),
                _pending("ship"),
            ],
        )

        assert left == pytest.approx(5 + 10)

    def test_an_unlisted_step_of_another_kind_releases_nothing(
        self, session: DbSession, run: uuid.UUID
    ) -> None:
        """The second `write` began after the `review`, which owes until the
        `ship` is done."""
        left = self._left(
            session,
            run,
            [
                _done("write", 60),
                _done("review", 40),
                _active("write", 10, listed=False),
                _pending("ship"),
            ],
        )

        assert left == pytest.approx(5 + 10 + 1)

    def test_an_unlisted_step_of_its_kind_begun_before_it_releases_nothing(
        self, session: DbSession, run: uuid.UUID
    ) -> None:
        left = self._left(
            session,
            run,
            [_done("write", 70, listed=False), _done("write", 60), _pending("ship")],
        )

        assert left == pytest.approx(5 + 2.5)

    def test_with_no_listed_step_after_it_it_owes_while_a_step_is_left(
        self, session: DbSession, run: uuid.UUID
    ) -> None:
        left = self._left(
            session,
            run,
            [_done("write", 60), _active("ship", 1, listed=False)],
        )

        assert left == pytest.approx(4 + 2.5)

    def test_a_done_step_of_a_listing_unknown_owes_nothing_and_releases_nothing(
        self, session: DbSession, run: uuid.UUID
    ) -> None:
        """A continuation's first list: its done steps and its running one
        are of a listing unknown, and the listed `write` before them owes
        until the `ship` not begun is done."""
        left = self._left(
            session,
            run,
            [
                _done("write", 60),
                _done("review", 40, listed=None),
                _active("ship", 1, listed=None),
                _pending("ship"),
            ],
        )

        assert left == pytest.approx(4 + 5 + 2.5)

    def test_a_begun_step_of_its_kind_of_a_listing_unknown_releases_nothing(
        self, session: DbSession, run: uuid.UUID
    ) -> None:
        """Begun after the listed `write`, the second is no unlisted step:
        the first owes until the `ship` not begun is done."""
        left = self._left(
            session,
            run,
            [
                _done("write", 60),
                _active("write", 10, listed=None),
                _pending("ship"),
            ],
        )

        assert left == pytest.approx(5 + 10 + 2.5)

    def test_a_step_not_begun_is_the_next_listed_step_on_the_list(
        self, session: DbSession, run: uuid.UUID
    ) -> None:
        """A list done out of order: the `ship` not begun stands between the
        `write` and the `review` done after it, so the `write` owes until the
        `ship` is done, and the `review`, with nothing listed after it, while
        a step is left."""
        left = self._left(
            session,
            run,
            [_done("write", 60), _pending("ship"), _done("review", 40)],
        )

        assert left == pytest.approx(5 + 2.5 + 1)

    def test_a_kind_owed_alone_is_a_kind_the_estimate_needs(
        self, session: DbSession, run: uuid.UUID, past: uuid.UUID
    ) -> None:
        _timed(session, past, "sweep", [7] * 4)
        _list(session, run, [_done("sweep", 30), _pending("ship")])

        assert _estimates(session, [run]) == {}

        _timed(session, past, "sweep", [7])

        assert _minutes(_estimates(session, [run])[run]) == pytest.approx(5)


_NO_ESTIMATE = [
    pytest.param(_pending("sweep"), id="a-kind-with-no-timing"),
    pytest.param(_pending(None), id="a-step-with-no-kind"),
    pytest.param(_active("sweep", 2), id="a-running-step-read-against-nothing"),
]


"""A step that leaves the work item no estimate, beside a running `write`."""


class TestWorkEstimatesLongerThanUsual:
    @pytest.fixture(autouse=True)
    def _history(self, session: DbSession, past: uuid.UUID) -> None:
        _timed(session, past, "write", [20] * 9 + [45])
        _timed(session, past, "review", [8] * 10)

    def test_a_step_that_outran_every_one_of_its_60_gives_no_time_left(
        self, session: DbSession, run: uuid.UUID
    ) -> None:
        _list(session, run, [_active("write", 46), _pending("review")])

        estimate = _estimates(session, [run])[run]

        assert (estimate.seconds, estimate.minutes) == (None, None)
        assert (estimate.longer_than_usual, estimate.marked) == (
            LongerThanUsual.OUTRUN,
            False,
        )
        assert estimate.kind == "write"

    def test_a_step_one_of_its_60_ran_as_long_as_keeps_its_estimate(
        self, session: DbSession, run: uuid.UUID
    ) -> None:
        _list(session, run, [_active("write", 45), _pending("review")])

        estimate = _estimates(session, [run])[run]

        assert estimate.longer_than_usual is None
        assert _minutes(estimate) == pytest.approx(8)

    def test_a_timing_before_its_60_does_not_keep_the_estimate(
        self, session: DbSession, run: uuid.UUID
    ) -> None:
        _list(session, run, [_active("write", 30)])

        assert _estimates(session, [run], running=9)[run].longer_than_usual is (
            LongerThanUsual.OUTRUN
        )
        assert _estimates(session, [run], running=10)[run].longer_than_usual is None

    def test_one_of_several_running_steps_outrun_gives_no_time_left(
        self, session: DbSession, run: uuid.UUID
    ) -> None:
        _list(session, run, [_active("review", 2), _active("write", 46)])

        estimate = _estimates(session, [run])[run]

        assert (estimate.seconds, estimate.longer_than_usual, estimate.kind) == (
            None,
            LongerThanUsual.OUTRUN,
            "review",
        )

    def test_a_marked_step_within_its_60_keeps_the_time_left(
        self, session: DbSession, run: uuid.UUID
    ) -> None:
        _list(session, run, [_active("write", 5, marked=True), _pending("review")])

        estimate = _estimates(session, [run])[run]

        assert (estimate.longer_than_usual, estimate.marked) == (
            LongerThanUsual.MARKED,
            True,
        )
        assert _minutes(estimate) == pytest.approx(15 + 8)
        assert estimate.minutes == 25

    def test_a_marked_step_that_outran_its_60_gives_no_time_left_and_keeps_its_mark(
        self, session: DbSession, run: uuid.UUID
    ) -> None:
        """The badge's em dash, and the sentence that its run marks it: a
        step its run marks keeps the marked sentence once it has outrun too
        (F156.14)."""
        _list(session, run, [_active("write", 46, marked=True)])

        estimate = _estimates(session, [run])[run]

        assert (estimate.seconds, estimate.longer_than_usual, estimate.marked) == (
            None,
            LongerThanUsual.OUTRUN,
            True,
        )

    def test_a_mark_on_one_running_step_with_another_outrun_is_the_runs_mark(
        self, session: DbSession, run: uuid.UUID
    ) -> None:
        _list(session, run, [_active("review", 2, marked=True), _active("write", 46)])

        estimate = _estimates(session, [run])[run]

        assert (estimate.longer_than_usual, estimate.marked) == (
            LongerThanUsual.OUTRUN,
            True,
        )

    @pytest.mark.parametrize("kind", ["sweep", None])
    def test_a_marked_step_on_a_work_item_with_no_estimate_stands_alone(
        self, session: DbSession, run: uuid.UUID, kind: str | None
    ) -> None:
        """A kind with no timing, or a step with no kind."""
        _list(session, run, [_active("write", 5, marked=True), _pending(kind)])

        estimate = _estimates(session, [run])[run]

        assert (
            estimate.seconds,
            estimate.longer_than_usual,
            estimate.marked,
            estimate.kind,
        ) == (None, LongerThanUsual.MARKED, True, "write")

    @pytest.mark.parametrize("none", _NO_ESTIMATE)
    def test_a_step_outrun_on_a_work_item_with_no_estimate_shows_nothing(
        self, session: DbSession, run: uuid.UUID, none: _Step
    ) -> None:
        _list(session, run, [_active("write", 46), none])

        assert _estimates(session, [run]) == {}

    @pytest.mark.parametrize("none", _NO_ESTIMATE)
    def test_a_marked_step_outrun_on_a_work_item_with_no_estimate_shows_its_outrun(
        self, session: DbSession, run: uuid.UUID, none: _Step
    ) -> None:
        """The badge's em dash and the marked sentence, its row standing,
        whatever leaves the work item no estimate."""
        _list(session, run, [_active("write", 46, marked=True), none])

        estimate = _estimates(session, [run])[run]

        assert (
            estimate.seconds,
            estimate.longer_than_usual,
            estimate.marked,
            estimate.kind,
        ) == (None, LongerThanUsual.OUTRUN, True, "write")
        assert [
            (row.kind, row.so_far_minutes, row.longest_minutes)
            for row in estimate.step_figures
        ] == [("write", 46, 45)]

    def test_with_no_estimate_a_mark_beside_an_unmarked_step_outrun_stays_marked(
        self, session: DbSession, run: uuid.UUID
    ) -> None:
        """The outrun step's run is marked, by the step within its 60, but
        it is not, so it shows nothing."""
        _list(
            session,
            run,
            [
                _active("review", 2, marked=True),
                _active("write", 46),
                _pending("sweep"),
            ],
        )

        estimate = _estimates(session, [run])[run]

        assert (estimate.seconds, estimate.longer_than_usual, estimate.marked) == (
            None,
            LongerThanUsual.MARKED,
            True,
        )

    def test_a_mark_on_a_step_that_does_not_run_is_no_alert(
        self, session: DbSession, run: uuid.UUID
    ) -> None:
        _list(
            session,
            run,
            [
                _done("write", 30, marked=True),
                _active("write", 5, marked=False),
                _Step("review", ProgressState.PENDING, marked=True),
            ],
        )

        estimate = _estimates(session, [run])[run]

        assert (estimate.longer_than_usual, estimate.marked) == (None, False)


class TestWorkEstimatesAsTheStepBegan:
    """A running step is read against the timings of its kind that had
    ended when it began, so that they hold still while it runs (F156.5); a
    step not begun and the repeats owed read the window as it stands
    (F156.4)."""

    def test_a_timing_ended_since_it_began_moves_neither_its_time_left_nor_its_row(
        self, session: DbSession, run: uuid.UUID, past: uuid.UUID
    ) -> None:
        _timed(session, past, "write", [20] * 9 + [45])
        _list(session, run, [_active("write", 30)])
        before = _estimates(session, [run])[run]

        _timed_at(session, past, "write", [100] * 10, ended=10)
        after = _estimates(session, [run])[run]

        assert after == before
        assert _minutes(after) == pytest.approx(15)

    def test_a_timing_ended_since_it_began_does_not_keep_its_estimate(
        self, session: DbSession, run: uuid.UUID, past: uuid.UUID
    ) -> None:
        _timed(session, past, "write", [20] * 9 + [45])
        _list(session, run, [_active("write", 46)])
        _timed_at(session, past, "write", [100], ended=1)

        estimate = _estimates(session, [run])[run]

        assert (estimate.seconds, estimate.longer_than_usual) == (
            None,
            LongerThanUsual.OUTRUN,
        )

    def test_a_timing_ended_at_the_instant_it_began_had_ended_when_it_began(
        self, session: DbSession, run: uuid.UUID, past: uuid.UUID
    ) -> None:
        """One publication ends a step and begins the next at one instant."""
        _timed(session, past, "write", [20] * 9)
        _timed_at(session, past, "write", [45], ended=30)
        _list(session, run, [_active("write", 30)])

        estimate = _estimates(session, [run])[run]

        assert estimate.longer_than_usual is None
        assert _minutes(estimate) == pytest.approx(15)
        assert [row.timings for row in estimate.step_figures] == [10]

    def test_the_repos_ten_are_counted_among_the_timings_ended_when_it_began(
        self, session: DbSession, run: uuid.UUID, past: uuid.UUID
    ) -> None:
        """Nine of the repo's own when it began, and ten in another repo: it
        is read against all repos', 35 more, though the repo's tenth has
        ended since and its own would leave 5."""
        _timed(session, past, "write", [10] * 9)
        _timed(session, past, "write", [40] * 10, repo=OTHER_REPO)
        _list(session, run, [_active("write", 5)])
        _timed_at(session, past, "write", [10], ended=1)

        estimate = _estimates(session, [run])[run]

        assert _minutes(estimate) == pytest.approx(35)
        assert [row.timings for row in estimate.step_figures] == [19]

    def test_the_five_that_began_as_it_did_are_counted_among_those_ended_when_it_began(
        self, session: DbSession, run: uuid.UUID, past: uuid.UUID
    ) -> None:
        """Four unlisted when it began: the kind's last taken whole, 10
        more, though a fifth has ended since and they alone would leave 90."""
        _timed(session, past, "write", [20] * 6)
        _timed(session, past, "write", [100] * 4, listed=False, age=1.5)
        _list(session, run, [_active("write", 10, listed=False)])
        _timed_at(session, past, "write", [100], listed=False, ended=1)

        assert _minutes(_estimates(session, [run])[run]) == pytest.approx(10)

    def test_a_kind_with_fewer_than_five_timings_when_it_began_leaves_none(
        self, session: DbSession, run: uuid.UUID, past: uuid.UUID
    ) -> None:
        """However many have ended since; a mark stands alone, with no
        row."""
        _timed(session, past, "write", [20] * 4)
        _list(session, run, [_active("write", 5)])
        _timed_at(session, past, "write", [20] * 6, ended=1)

        assert _estimates(session, [run]) == {}

        _list_again(session, run, [_active("write", 5, marked=True)])
        estimate = _estimates(session, [run])[run]

        assert (
            estimate.seconds,
            estimate.longer_than_usual,
            estimate.step_figures,
        ) == (None, LongerThanUsual.MARKED, ())

    @pytest.mark.parametrize(
        ("marked", "shown"), [(False, []), (True, [LongerThanUsual.OUTRUN])]
    )
    def test_a_step_outrun_beside_one_whose_kind_had_fewer_than_five_shows_as_with_none(
        self,
        session: DbSession,
        run: uuid.UUID,
        past: uuid.UUID,
        marked: bool,
        shown: list[LongerThanUsual],
    ) -> None:
        """A `review` that began with four, priced now, leaves the work item
        no estimate: the outrun `write` before it on the list shows on a
        marked step alone."""
        _timed(session, past, "write", [20] * 9 + [45])
        _timed(session, past, "review", [8] * 4)
        _list(session, run, [_active("write", 46, marked=marked), _active("review", 5)])
        _timed_at(session, past, "review", [8] * 6, ended=1)

        estimates = _estimates(session, [run]).values()

        assert [estimate.longer_than_usual for estimate in estimates] == shown

    def test_a_step_not_begun_and_the_repeats_owed_read_the_window_as_it_stands(
        self, session: DbSession, run: uuid.UUID, past: uuid.UUID
    ) -> None:
        """Ten listed and five unlisted of 40 minutes ended since the step
        began, before five of the ten listed of 20 that had ended then: the
        window prices a `write` at 700 / 15 minutes, 200 / 15 of them its
        repeats' share; the running step is read against the ten of 20, 15
        more."""
        _timed(session, past, "write", [20] * 10)
        _list(session, run, [_active("write", 5), _pending("write")])
        _timed_at(session, past, "write", [40] * 10, ended=1)
        _timed_at(session, past, "write", [40] * 5, listed=False, ended=1)

        assert _minutes(_estimates(session, [run])[run]) == pytest.approx(
            15 + 700 / 15 + 200 / 15
        )
