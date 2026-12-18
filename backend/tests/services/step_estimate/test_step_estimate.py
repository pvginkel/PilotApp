"""The time a running work item still takes (F156.4 to F156.7): the price, the running step and
the timings it is read against, and the project's pick."""

import uuid
from dataclasses import replace

import pytest
from sqlalchemy.orm import Session as DbSession

from app import models
from app.models import Environment, Item, Project
from app.models.reference import EnvironmentUse, SessionState
from app.schemas.timeline_work import LongerThanUsual
from app.services.container import ServiceContainer
from app.services.step_estimate import (
    RunFigures,
    StepEstimates,
    WorkEstimate,
    project_estimate,
)
from tests.services.step_estimate.support import (
    MINUTE,
    NOW,
    OTHER_REPO,
    _active,
    _done,
    _estimates,
    _list,
    _list_again,
    _minutes,
    _pending,
    _run,
    _timed,
)


class TestWorkEstimates:
    def test_the_records_worked_example_comes_out_at_118_minutes(
        self, session: DbSession, run: uuid.UUID, past: uuid.UUID
    ) -> None:
        """Nine steps listed ahead, the first phase's two done, the second
        phase's `code-writer` running for 10 minutes and six not begun: 100
        minutes of steps not begun, 14 of the running step and 4 of repeats
        owed, the running `code-writer`'s 3 and the first review's 1."""
        # Each kind's window of 20: its listed timings, then its unlisted.
        for kind, listed, unlisted in (
            ("review", [7] * 16, [4] * 4),
            ("sweep", [7] * 12, [7.5] * 8),
            ("consult", [3] * 15, [3] * 5),
            ("test", [33] * 18, [18] * 2),
            ("docs", [16] * 20, []),
            ("wrap-up", [25] * 20, []),
        ):
            _timed(session, past, kind, listed)
            _timed(session, past, kind, unlisted, listed=False, age=1.5)
        _timed(session, past, "code-writer", [22] * 16)
        _timed(session, past, "code-writer", [12] * 4, listed=False, age=1.5)
        # Before the window: with its 16, the last 60 that were listed
        # ahead, 40 of them longer than 10 minutes.
        _timed(session, past, "code-writer", [24] * 8 + [30] * 16 + [8] * 20, age=30)
        _list(
            session,
            run,
            [
                _done("code-writer", 70),
                _done("review", 20),
                _active("code-writer", 10),
                _pending("review"),
                _pending("sweep"),
                _pending("consult"),
                _pending("test"),
                _pending("docs"),
                _pending("wrap-up"),
            ],
        )

        estimate = _estimates(session, [run])[run]

        assert _minutes(estimate) == pytest.approx(118)
        assert estimate.minutes == 120
        assert (estimate.longer_than_usual, estimate.kind) == (None, "code-writer")

    @pytest.mark.parametrize(
        "state",
        [state for state in SessionState if state is not SessionState.RUNNING],
    )
    def test_a_work_item_that_does_not_run_has_none(
        self,
        session: DbSession,
        project: Project,
        project_session: models.Session,
        past: uuid.UUID,
        state: SessionState,
    ) -> None:
        """Its marked step shows nothing either."""
        work_id = _run(session, project, project_session, state=state)
        _timed(session, past, "write", [20] * 10)
        _list(session, work_id, [_active("write", 5, marked=True)])

        assert _estimates(session, [work_id]) == {}

    def test_a_done_work_item_has_none(
        self, session: DbSession, run: uuid.UUID, past: uuid.UUID
    ) -> None:
        """A done line shows nothing, its marked step neither, though its
        Session runs on."""
        _timed(session, past, "write", [20] * 10)
        _list(session, run, [_active("write", 5, marked=True)])
        assert list(_estimates(session, [run])) == [run]
        item = session.get_one(Item, run)
        item.done_at, item.done_cause_code = NOW, "turn_ended"
        session.flush()

        assert _estimates(session, [run]) == {}

    def test_a_list_with_no_step_or_every_step_done_has_none(
        self,
        session: DbSession,
        project: Project,
        project_session: models.Session,
        run: uuid.UUID,
        past: uuid.UUID,
    ) -> None:
        done = _run(session, project, project_session)
        _timed(session, past, "write", [20] * 10)
        _list(session, done, [_done("write", 30), _done("write", 20)])

        assert _estimates(session, [run, done]) == {}

    def test_a_step_left_to_do_with_no_kind_leaves_none(
        self, session: DbSession, run: uuid.UUID, past: uuid.UUID
    ) -> None:
        _timed(session, past, "write", [20] * 10)
        _list(session, run, [_active("write", 5), _pending(None)])

        assert _estimates(session, [run]) == {}

    def test_a_done_step_with_no_kind_is_no_matter(
        self, session: DbSession, run: uuid.UUID, past: uuid.UUID
    ) -> None:
        _timed(session, past, "write", [20] * 10)
        _list(session, run, [_done(None, 30), _pending("write")])

        assert _minutes(_estimates(session, [run])[run]) == pytest.approx(20)

    def test_a_kind_with_fewer_than_five_timings_in_all_repos_leaves_none(
        self, session: DbSession, run: uuid.UUID, past: uuid.UUID
    ) -> None:
        _timed(session, past, "write", [20] * 10)
        _timed(session, past, "review", [8] * 2)
        _timed(session, past, "review", [8] * 2, repo=OTHER_REPO)
        _list(session, run, [_active("write", 5), _pending("review")])

        assert _estimates(session, [run]) == {}

        _timed(session, past, "review", [8], repo=None)

        assert _minutes(_estimates(session, [run])[run]) == pytest.approx(15 + 8)

    def test_a_window_with_no_listed_timing_leaves_none(
        self, session: DbSession, run: uuid.UUID, past: uuid.UUID
    ) -> None:
        """The listed timings before the window do not price the kind."""
        _timed(session, past, "write", [20] * 20, listed=False)
        _timed(session, past, "write", [20] * 20, age=40)
        _list(session, run, [_pending("write")])

        assert _estimates(session, [run]) == {}
        assert _estimates(session, [run], window=21) != {}

    def test_a_timing_whose_listing_is_unknown_counts_in_nothing(
        self, session: DbSession, run: uuid.UUID, past: uuid.UUID
    ) -> None:
        """Not among a kind's five, not in its window and not among those a
        running step is read against."""
        _timed(session, past, "review", [8] * 4)
        _timed(session, past, "review", [90] * 30, listed=None)
        _list(session, run, [_pending("review")])

        assert _estimates(session, [run]) == {}

        _timed(session, past, "review", [8], age=0.5)
        _timed(session, past, "write", [20] * 10)
        _timed(session, past, "write", [300] * 30, listed=None, age=0.5)
        _list_again(session, run, [_active("write", 5), _pending("review")])

        assert _minutes(_estimates(session, [run])[run]) == pytest.approx(15 + 8)

    def test_a_step_not_begun_counts_at_the_windows_total_over_its_listed_timings(
        self, session: DbSession, run: uuid.UUID, past: uuid.UUID
    ) -> None:
        """The mean with the unlisted repeats in it, of the last 20 by their
        end and no timing before them."""
        _timed(session, past, "write", [20] * 16)
        _timed(session, past, "write", [10] * 4, listed=False, age=1.5)
        _timed(session, past, "write", [500] * 10, age=40)
        _timed(session, past, "write", [500] * 10, listed=False, age=40)
        _list(session, run, [_pending("write"), _pending("write")])

        estimate = _estimates(session, [run])[run]

        assert _minutes(estimate) == pytest.approx(2 * (16 * 20 + 4 * 10) / 16)
        assert estimate.kind is None

    def test_the_window_is_a_setting_counted_in_steps(
        self, session: DbSession, run: uuid.UUID, past: uuid.UUID
    ) -> None:
        _timed(session, past, "write", [10] * 5 + [40] * 5)
        _list(session, run, [_pending("write")])

        assert _minutes(_estimates(session, [run], window=5)[run]) == pytest.approx(10)
        assert _minutes(_estimates(session, [run], window=10)[run]) == pytest.approx(25)

    def test_two_timings_of_one_instant_stand_in_the_order_they_were_written(
        self, session: DbSession, run: uuid.UUID, past: uuid.UUID
    ) -> None:
        """The later written is the later of the two."""
        _timed(session, past, "write", [10] * 5 + [40] * 5)
        _timed(session, past, "write", [70])
        _list(session, run, [_pending("write")])

        assert _minutes(_estimates(session, [run], window=1)[run]) == pytest.approx(70)

    @pytest.mark.parametrize("own", [1, 9])
    def test_one_to_nine_of_the_repos_own_price_a_step_while_a_running_one_reads_all_repos(
        self, session: DbSession, run: uuid.UUID, past: uuid.UUID, own: int
    ) -> None:
        """The price, its run's normal with it, reads the repo's own from its
        first listed ahead, 20; the running step is read against all repos'
        until the tenth, 45 more, its row their normal of 50; and the five
        are counted in all repos."""
        _timed(session, past, "write", [20] * own)
        _timed(session, past, "write", [50] * 10, repo=OTHER_REPO)
        _list(session, run, [_active("write", 5), _pending("write")])

        estimate = _estimates(session, [run])[run]

        assert _minutes(estimate) == pytest.approx(45 + 20)
        [row] = estimate.step_figures
        assert (row.normal_seconds, row.timings) == (50 * MINUTE, own + 10)
        assert estimate.run_figures is not None
        assert estimate.run_figures.normal_seconds == pytest.approx(2 * 20 * MINUTE)

    def test_one_to_nine_of_the_repos_own_give_the_repeats_share_with_the_price(
        self, session: DbSession, run: uuid.UUID, past: uuid.UUID
    ) -> None:
        """The repeats' share comes from the timings the price reads: the
        repo's four listed 20s and its unlisted 10 price a `write` at 22.5,
        2.5 of it the share the running `write` owes, which all repos',
        another repo's ten listed 50s among them, would not give; the running
        step is read against all repos', 45 more."""
        _timed(session, past, "write", [20] * 4)
        _timed(session, past, "write", [10], listed=False, age=1.5)
        _timed(session, past, "write", [50] * 10, repo=OTHER_REPO)
        _list(session, run, [_active("write", 5), _pending("write")])

        assert _minutes(_estimates(session, [run])[run]) == pytest.approx(
            45 + 22.5 + 2.5
        )

    @pytest.mark.parametrize(("unlisted", "price"), [(3, 38), (10, 80)])
    def test_a_repo_whose_window_lists_none_of_a_kind_is_priced_from_all_repos(
        self,
        session: DbSession,
        run: uuid.UUID,
        past: uuid.UUID,
        unlisted: int,
        price: float,
    ) -> None:
        """Whatever its count, ten or more included: all repos' window of
        the repo's unlisted 30s and another repo's five listed 20s."""
        _timed(session, past, "write", [30] * unlisted, listed=False)
        _timed(session, past, "write", [20] * 5, repo=OTHER_REPO)
        _list(session, run, [_pending("write")])

        assert _minutes(_estimates(session, [run])[run]) == pytest.approx(price)

    def test_a_running_step_reads_its_repos_own_once_it_has_ten_of_the_kind(
        self, session: DbSession, run: uuid.UUID, past: uuid.UUID
    ) -> None:
        """All repos' until then, a timing of no repo among them, 20 more
        of 18; the tenth of its own leaves every other repo's out, 5 more of
        10. Its price is its own's 10 either way."""
        _timed(session, past, "write", [10] * 9)
        _timed(session, past, "write", [40] * 6, repo=OTHER_REPO, age=20)
        _timed(session, past, "write", [70] * 3, repo=None, age=30)
        _list(session, run, [_active("write", 5)])

        estimate = _estimates(session, [run])[run]

        assert _minutes(estimate) == pytest.approx(20)
        assert [row.timings for row in estimate.step_figures] == [18]

        _timed(session, past, "write", [10], age=0.5)
        estimate = _estimates(session, [run])[run]

        assert _minutes(estimate) == pytest.approx(5)
        assert [row.timings for row in estimate.step_figures] == [10]

    def test_the_repos_ten_and_the_five_are_counted_whatever_the_settings(
        self, session: DbSession, run: uuid.UUID, past: uuid.UUID
    ) -> None:
        """Settings under ten cut neither count: the repo's ten listed ahead
        give an estimate under settings of 4, and its running step is read
        against them alone under settings of 5 though another repo's are
        newer."""
        _timed(session, past, "write", [10] * 10, age=20)
        _list(session, run, [_pending("write")])

        assert _minutes(
            _estimates(session, [run], window=4, running=4)[run]
        ) == pytest.approx(10)

        _timed(session, past, "write", [40] * 12, repo=OTHER_REPO)
        _list_again(session, run, [_active("write", 5)])

        assert _minutes(
            _estimates(session, [run], window=5, running=5)[run]
        ) == pytest.approx(5)

    def test_the_repos_ten_count_no_timing_of_an_unknown_listing(
        self, session: DbSession, run: uuid.UUID, past: uuid.UUID
    ) -> None:
        """Nine listed of its own and five of an unknown listing: its
        running step is read against all repos', 20 more of 18."""
        _timed(session, past, "write", [10] * 9)
        _timed(session, past, "write", [10] * 5, listed=None)
        _timed(session, past, "write", [40] * 9, repo=OTHER_REPO)
        _list(session, run, [_active("write", 5)])

        estimate = _estimates(session, [run])[run]

        assert _minutes(estimate) == pytest.approx(20)
        assert [row.timings for row in estimate.step_figures] == [18]

    def test_a_work_item_in_no_repo_reads_all_repos(
        self,
        session: DbSession,
        project: Project,
        project_session: models.Session,
        past: uuid.UUID,
    ) -> None:
        work_id = _run(session, project, project_session, repo=None)
        _timed(session, past, "write", [10] * 10)
        _timed(session, past, "write", [40] * 10, repo=None)
        _list(session, work_id, [_pending("write")])

        assert _minutes(_estimates(session, [work_id])[work_id]) == pytest.approx(25)

    def test_a_work_item_with_no_repo_label_is_of_its_environments_repo(
        self,
        session: DbSession,
        project: Project,
        project_session: models.Session,
        past: uuid.UUID,
    ) -> None:
        placed = Environment(
            id="example-other-1",
            name="Other-1",
            exempt=False,
            use_code=EnvironmentUse.POOL,
            server_created_at=NOW,
            repo=OTHER_REPO,
        )
        session.add(placed)
        session.flush()
        work_id = _run(session, project, project_session, repo=None, environment=placed)
        _timed(session, past, "write", [10] * 10)
        _timed(session, past, "write", [40] * 10, repo=OTHER_REPO)
        _list(session, work_id, [_pending("write")])

        assert _minutes(_estimates(session, [work_id])[work_id]) == pytest.approx(40)

    def test_a_running_step_counts_at_the_median_of_what_longer_steps_still_took(
        self, session: DbSession, run: uuid.UUID, past: uuid.UUID
    ) -> None:
        """Of those that began as it did, those that ran no longer than it
        has left out, each less the time it has run."""
        _timed(session, past, "write", [5, 10, 14, 20, 30, 50])
        _timed(session, past, "write", [100] * 6, listed=False)
        _list(session, run, [_active("write", 10, listed=False)])

        estimate = _estimates(session, [run])[run]

        assert _minutes(estimate) == pytest.approx(90)
        assert estimate.kind == "write"

        _list_again(session, run, [_active("write", 12)])
        # The price's repeats' share, which a listed running step owes.
        share = (6 * 100 + sum([5, 10, 14, 20, 30, 50])) / 6 - 129 / 6

        estimate = _estimates(session, [run])[run]

        assert _minutes(estimate) == pytest.approx((8 + 18) / 2 + share)

    def test_a_timing_as_long_as_the_step_has_run_still_took_nothing(
        self, session: DbSession, run: uuid.UUID, past: uuid.UUID
    ) -> None:
        _timed(session, past, "write", [10] * 5)
        _list(session, run, [_active("write", 10)])

        estimate = _estimates(session, [run])[run]

        assert (estimate.seconds, estimate.longer_than_usual) == (0, None)
        assert estimate.minutes == 5

    @pytest.mark.parametrize("listed", [False, None])
    def test_fewer_than_five_that_began_as_it_did_or_a_listing_unknown_reads_them_whole(
        self, session: DbSession, run: uuid.UUID, past: uuid.UUID, listed: bool | None
    ) -> None:
        _timed(session, past, "write", [20] * 6)
        _timed(session, past, "write", [100] * 4, listed=False, age=1.5)
        _list(session, run, [_active("write", 10, listed=listed)])

        assert _minutes(_estimates(session, [run])[run]) == pytest.approx(10)

    def test_five_that_began_as_it_did_are_read_alone(
        self, session: DbSession, run: uuid.UUID, past: uuid.UUID
    ) -> None:
        _timed(session, past, "write", [20] * 6)
        _timed(session, past, "write", [100] * 5, listed=False, age=1.5)
        _list(session, run, [_active("write", 10, listed=False)])

        assert _minutes(_estimates(session, [run])[run]) == pytest.approx(90)

    def test_the_time_run_counts_from_the_later_of_the_steps_start_and_the_turns(
        self,
        session: DbSession,
        project: Project,
        project_session: models.Session,
        past: uuid.UUID,
    ) -> None:
        """A step resumed after a stop does not count the time it stood."""
        resumed = _run(session, project, project_session, turn=4)
        straight = _run(session, project, project_session, turn=100)
        _timed(session, past, "write", [30] * 10, listed=False)
        _timed(session, past, "write", [30] * 10, age=1.5)
        for work_id in (resumed, straight):
            _list(session, work_id, [_active("write", 10, listed=False)])

        estimates = _estimates(session, [resumed, straight])

        assert _minutes(estimates[resumed]) == pytest.approx(26)
        assert _minutes(estimates[straight]) == pytest.approx(20)

    def test_several_running_steps_add_up_and_the_first_on_the_list_names_the_kind(
        self, session: DbSession, run: uuid.UUID, past: uuid.UUID
    ) -> None:
        _timed(session, past, "write", [30] * 10, listed=False)
        _timed(session, past, "write", [30] * 10, age=1.5)
        _timed(session, past, "review", [8] * 10, listed=False)
        _timed(session, past, "review", [8] * 10, age=1.5)
        _list(
            session,
            run,
            [
                _active("review", 2, listed=False),
                _active("write", 10, listed=False),
            ],
        )

        estimate = _estimates(session, [run])[run]

        assert _minutes(estimate) == pytest.approx(6 + 20)
        assert estimate.kind == "review"

    def test_the_running_steps_60_are_a_setting_counted_in_steps(
        self, session: DbSession, run: uuid.UUID, past: uuid.UUID
    ) -> None:
        _timed(session, past, "write", [20] * 5 + [50] * 5, listed=False)
        _timed(session, past, "write", [20] * 10, age=20)
        _list(session, run, [_active("write", 10, listed=False)])

        assert _minutes(_estimates(session, [run], running=5)[run]) == pytest.approx(10)
        assert _minutes(_estimates(session, [run], running=10)[run]) == pytest.approx(
            25
        )


class TestStepEstimates:
    def test_it_reads_under_its_settings(
        self, session: DbSession, run: uuid.UUID, past: uuid.UUID
    ) -> None:
        """The window of 2 prices the step not begun at 40 minutes, where 5
        would at 22; the running step's 5 leave it 5 more, where 2 would
        35; the run's slow is twice its normal of 80 minutes."""
        _timed(session, past, "write", [40] * 2 + [10] * 8)
        _list(session, run, [_active("write", 5), _pending("write")])

        estimates = StepEstimates(window=2, running=5, slow_factor=2).of(
            session, [run], NOW
        )

        assert _minutes(estimates[run]) == pytest.approx(40 + 5)
        assert estimates[run].run_figures == RunFigures(
            so_far_seconds=5 * MINUTE,
            normal_seconds=80 * MINUTE,
            slow_seconds=160 * MINUTE,
        )
        assert estimates == _estimates(
            session, [run], window=2, running=5, slow_factor=2
        )

    def test_the_container_hands_it_the_window_the_60_and_the_slow_factor(
        self,
        container: ServiceContainer,
        session: DbSession,
        run: uuid.UUID,
        past: uuid.UUID,
    ) -> None:
        """Twenty timings of 10 minutes, the newest, before forty of 40: the
        window of 20 prices the step not begun at 10 minutes, where 60 would
        at 30; the running step's 60 leave it 35 more, where 20 would 5; the
        run's normal of 20 minutes is 32 slow."""
        _timed(session, past, "write", [10] * 20 + [40] * 40)
        _list(session, run, [_active("write", 5), _pending("write")])

        estimates = container.step_estimates().of(session, [run], NOW)

        assert _minutes(estimates[run]) == pytest.approx(35 + 10)
        run_figures = estimates[run].run_figures
        assert run_figures is not None
        assert run_figures.normal_seconds == pytest.approx(20 * MINUTE)
        assert run_figures.slow_seconds == pytest.approx(32 * MINUTE)


def _shown(
    seconds: float | None, longer: LongerThanUsual | None = None
) -> WorkEstimate:
    return WorkEstimate(
        work_id=uuid.uuid4(),
        seconds=seconds,
        longer_than_usual=longer,
        marked=longer is LongerThanUsual.MARKED,
        kind="write",
        ran_seconds=600,
        step_figures=(),
        run_figures=None,
    )


class TestWorkEstimateMinutes:
    @pytest.mark.parametrize(
        ("minutes", "rounded"),
        [
            (0, 5),
            (2.4, 5),
            (7.4, 5),
            (7.5, 10),
            (12.5, 15),
            (25, 25),
            (52.4, 50),
            (52.5, 55),
            (54.9, 55),
            (55, 60),
            (89.9, 60),
            (90, 120),
            (118, 120),
            (149.9, 120),
            (150, 180),
            (600, 600),
        ],
    )
    def test_the_time_left_is_rounded_as_the_badge_words_it(
        self, minutes: float, rounded: int
    ) -> None:
        assert _shown(minutes * MINUTE).minutes == rounded

    def test_no_time_left_rounds_to_none(self) -> None:
        assert _shown(None, LongerThanUsual.OUTRUN).minutes is None


class TestWorkEstimateLine:
    """The badge in the app's words, which the projects surface hands back
    (F150.23): `estimateLeftLabel` and `estimateAlertSentence` in
    `frontend/src/lib/utils/status-labels.ts`, with no figure."""

    @pytest.mark.parametrize(
        ("minutes", "line"),
        [
            (25, "25 min left"),
            (5, "5 min left"),
            (60, "1 h left"),
            (180, "3 h left"),
        ],
    )
    def test_at_rest_it_is_the_time_left(self, minutes: int, line: str) -> None:
        assert _shown(minutes * MINUTE).line == line

    def test_a_step_outrun_runs_longer_than_such_work_usually_takes(self) -> None:
        assert _shown(None, LongerThanUsual.OUTRUN).line == (
            "It runs longer than such work usually takes: it may be stuck."
        )

    def test_a_marked_step_outrun_is_one_its_run_marks(self) -> None:
        outrun = replace(_shown(None, LongerThanUsual.OUTRUN), marked=True)

        assert outrun.line == "Its run marks this step as in trouble: it may be stuck."

    def test_a_marked_step_keeps_the_time_left_before_its_mark(self) -> None:
        assert _shown(25 * MINUTE, LongerThanUsual.MARKED).line == (
            "25 min left. Its run marks this step as in trouble: it may be stuck."
        )

    def test_a_marked_step_with_no_estimate_is_its_mark_alone(self) -> None:
        assert _shown(None, LongerThanUsual.MARKED).line == (
            "Its run marks this step as in trouble: it may be stuck."
        )


class TestProjectEstimate:
    def test_no_estimate_among_its_work_items_is_none(self) -> None:
        assert project_estimate([]) is None

    def test_it_is_the_work_item_with_the_most_time_left(self) -> None:
        most = _shown(3000)

        assert project_estimate([_shown(600), most, _shown(2999)]) is most

    def test_of_two_alike_it_is_the_first(self) -> None:
        first = _shown(600)

        assert project_estimate([first, _shown(600)]) is first

    def test_one_longer_than_usual_stands_before_any_time_left(self) -> None:
        marked = _shown(300, LongerThanUsual.MARKED)

        assert project_estimate([_shown(9000), marked]) is marked

    def test_a_step_outrun_stands_before_a_step_marked(self) -> None:
        outrun = _shown(None, LongerThanUsual.OUTRUN)

        assert (
            project_estimate(
                [_shown(9000), _shown(4000, LongerThanUsual.MARKED), outrun]
            )
            is outrun
        )

    def test_of_the_marked_it_is_the_one_with_the_most_time_left(self) -> None:
        most = _shown(4000, LongerThanUsual.MARKED)

        assert (
            project_estimate(
                [
                    _shown(None, LongerThanUsual.MARKED),
                    _shown(300, LongerThanUsual.MARKED),
                    most,
                    _shown(9000),
                ]
            )
            is most
        )

    def test_a_marked_one_with_no_estimate_stands_where_no_marked_one_has_any(
        self,
    ) -> None:
        alone = _shown(None, LongerThanUsual.MARKED)

        assert project_estimate([_shown(9000), alone]) is alone
