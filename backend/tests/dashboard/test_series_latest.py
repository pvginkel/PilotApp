"""A series past what it draws (Ruling D4, F154.1): the latest points and the
latest dots, each with how many there are, the medians, the outliers and the
markers those of what is drawn, the band what it would be with nothing left
out; and the data tools' words of it.

`members` makes work items' Sessions a day apart from 1 October 2026, each
with one Turn standing in for its Calls; a limit is set low on them.
"""

from collections.abc import Callable
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy.orm import Session as DbSession

from app import models
from app.dashboard.series import Dot, Panel, Series, SeriesService, rolling
from app.dashboard.state import Roll
from app.dashboard.words import WordsService
from app.models import Project, User
from app.services.container import ServiceContainer
from tests.dashboard.test_series import (
    FIRST_DAY,
    NOW,
    _a_later_turn,
    _a_later_version,
    members,
)
from tests.support.dashboard import record, sent

COSTS = ["1", "2", "9", "4", "1", "6", "2", "8"]

Limited = Callable[..., None]


@pytest.fixture
def limits(container: ServiceContainer, monkeypatch: pytest.MonkeyPatch) -> Limited:
    """Sets what a series draws at most: its points, its dots."""

    def limited(points: int = 2_000, dots: int = 4_000) -> None:
        held = container.dashboard_limits()
        monkeypatch.setattr(held, "points", points)
        monkeypatch.setattr(held, "dots", dots)

    return limited


@pytest.fixture
def runs(session: DbSession, project: Project) -> list[models.Session]:
    return members(session, project, COSTS)


@pytest.fixture
def service(container: ServiceContainer) -> SeriesService:
    return container.series_service()


@pytest.fixture
def words(container: ServiceContainer) -> WordsService:
    return container.words_service()


def _dots(panel: Panel) -> tuple[Dot, ...]:
    assert panel.dots is not None
    return panel.dots


def _panel(found: Series) -> Panel:
    (panel,) = found.panels
    return panel


class TestThePoints:
    WRITTEN = "t=all&by=psession&p=order&roll=2,3"

    def test_they_are_the_latest_with_the_count_of_all(
        self, service: SeriesService, runs: list[models.Session], limits: Limited
    ) -> None:
        limits(points=3)

        found = service.series(self.WRITTEN, now=NOW)

        assert [point.key for point in found.points] == [run.id for run in runs[-3:]]
        assert found.total_points == 8
        assert found.all.values == (33.0,)

    def test_the_band_is_the_whole_series(
        self, service: SeriesService, runs: list[models.Session], limits: Limited
    ) -> None:
        whole = _panel(service.series(self.WRITTEN, now=NOW))
        limits(points=3)

        panel = _panel(service.series(self.WRITTEN, now=NOW))

        assert whole.band is not None and None not in whole.band[-3:]
        assert panel.band == whole.band[-3:]
        assert (whole.before, panel.before) == (0, 3)

    def test_the_median_and_the_outliers_are_those_drawn(
        self,
        service: SeriesService,
        session: DbSession,
        project: Project,
        limits: Limited,
    ) -> None:
        members(session, project, ["9", "1", "1", "1", "1", "1"])
        limits(points=5)

        panel = _panel(service.series(self.WRITTEN, now=NOW))

        assert panel.outliers == ()
        assert panel.measure.baseline is not None
        assert (panel.measure.baseline.median, panel.measure.baseline.over) == (
            1.0,
            "5 ended Pilot sessions",
        )

    def test_those_left_out_too_few_the_band_reads_on_before_the_range(
        self, service: SeriesService, runs: list[models.Session], limits: Limited
    ) -> None:
        written = "t=c,2026-10-05,2026-10-08&by=psession&p=order&roll=2,4"
        whole = _panel(service.series(written, now=NOW))
        limits(points=3)

        panel = _panel(service.series(written, now=NOW))

        assert whole.before == panel.before == 4
        assert whole.band is not None
        assert panel.band == whole.band[-3:]
        assert panel.band[0] == rolling([6.0], Roll(2, 4), [2.0, 9.0, 4.0, 1.0])[0]

    def test_with_enough_left_out_nothing_is_read_before_the_range(
        self,
        service: SeriesService,
        session: DbSession,
        runs: list[models.Session],
        limits: Limited,
    ) -> None:
        written = "t=c,2026-10-03,2026-10-08&by=psession&p=order&roll=2,3"
        limits(points=3)
        service.series(written, now=NOW)  # the catalogue's own reads

        with sent(session) as ranged:
            panel = _panel(service.series(written, now=NOW))
        with sent(session) as every:
            service.series(self.WRITTEN, now=NOW)

        assert panel.before == 3
        assert len(ranged) == len(every)

    def test_a_measure_short_of_values_among_them_reads_its_own_before_the_range(
        self,
        service: SeriesService,
        session: DbSession,
        runs: list[models.Session],
        limits: Limited,
    ) -> None:
        # The fifth and the sixth cost nothing that was recorded.
        for run in runs[4:6]:
            turn = session.query(models.Turn).filter_by(session_id=run.id).one()
            turn.cost = None
        session.flush()
        written = (
            "t=c,2026-10-04,2026-10-08&by=psession&p=order&roll=2,3"
            "&m=cost.sum&m=turns.count"
        )
        whole = service.series(written, now=NOW)
        limits(points=2)

        found = service.series(written, now=NOW)

        assert [panel.before for panel in found.panels] == [3, 3]
        for every, panel in zip(whole.panels, found.panels, strict=True):
            assert every.band is not None
            assert panel.band == every.band[-2:]

    def test_a_marker_on_those_left_out_is_none(
        self,
        service: SeriesService,
        session: DbSession,
        person: User,
        project: Project,
        project_session: models.Session,
        limits: Limited,
    ) -> None:
        worked = record(session, person, project, project_session)
        _a_later_version(session, worked)
        latest = _a_later_version(
            session, worked, "2.1.319", datetime(2026, 11, 14, 12, tzinfo=UTC)
        )
        limits(points=1)

        found = service.series("t=all&p=time,day", now=NOW)

        assert [marker.at for marker in found.markers] == [latest]


class TestTheDots:
    WRITTEN = "t=all&p=time,day&m=cost.max.psession&roll=2,3"

    def test_they_are_the_latest_over_time_with_the_count_of_all(
        self, service: SeriesService, runs: list[models.Session], limits: Limited
    ) -> None:
        limits(dots=3)

        found = service.series(self.WRITTEN, now=NOW)

        panel = _panel(found)
        assert [(dot.point, dot.key, dot.value) for dot in _dots(panel)] == [
            (5, runs[5].id, 6),
            (6, runs[6].id, 2),
            (7, runs[7].id, 8),
        ]
        assert panel.total_dots == 8
        assert found.total_points == len(found.points) == 8

    def test_the_band_is_the_whole_series(
        self, service: SeriesService, runs: list[models.Session], limits: Limited
    ) -> None:
        whole = _panel(service.series(self.WRITTEN, now=NOW))
        limits(dots=3)

        panel = _panel(service.series(self.WRITTEN, now=NOW))

        assert whole.band is not None and None not in whole.band[-3:]
        assert panel.band == whole.band[-3:]
        assert (whole.before, panel.before) == (0, 3)

    def test_the_median_and_the_outliers_are_those_drawn(
        self,
        service: SeriesService,
        session: DbSession,
        project: Project,
        limits: Limited,
    ) -> None:
        members(session, project, ["9", "1", "1", "1", "1", "1"])
        limits(dots=5)

        panel = _panel(service.series(self.WRITTEN, now=NOW))

        assert panel.outliers == ()
        assert panel.measure.baseline is not None
        assert panel.measure.baseline.count == 5

    def test_those_left_out_too_few_the_band_reads_on_before_the_range(
        self, service: SeriesService, runs: list[models.Session], limits: Limited
    ) -> None:
        written = "t=c,2026-10-05,2026-10-08&p=time,day&m=cost.max.psession&roll=2,4"
        whole = _panel(service.series(written, now=NOW))
        limits(dots=3)

        panel = _panel(service.series(written, now=NOW))

        assert whole.before == panel.before == 4
        assert whole.band is not None
        assert panel.band == whole.band[-3:]
        assert panel.band[0] == rolling([6.0], Roll(2, 4), [2.0, 9.0, 4.0, 1.0])[0]

    def test_an_item_left_out_that_began_before_the_range_is_read_once(
        self,
        service: SeriesService,
        session: DbSession,
        runs: list[models.Session],
        limits: Limited,
    ) -> None:
        _a_later_turn(session, runs[2], datetime(2026, 10, 5, 12, tzinfo=UTC), "7")
        written = "t=c,2026-10-05,2026-10-08&p=time,day&m=cost.max.psession&roll=5,5"
        whole = _panel(service.series(written, now=NOW))
        limits(dots=3)

        panel = _panel(service.series(written, now=NOW))

        assert (whole.total_dots, whole.before, panel.before) == (5, 3, 5)
        assert whole.band is not None
        assert panel.band == whole.band[-3:]
        assert panel.band[0] == rolling([6.0], Roll(5, 5), [1.0, 2.0, 4.0, 1.0, 7.0])[0]

    def test_a_left_out_points_dots_are_counted_and_the_band_rolls_over_them(
        self,
        service: SeriesService,
        session: DbSession,
        runs: list[models.Session],
        limits: Limited,
    ) -> None:
        for run, cost in ((runs[5], "7"), (runs[7], "3")):
            _a_later_turn(session, run, run.created_at + timedelta(hours=1), cost)
        written = "t=all&by=psession&p=order&m=cost.max.pturn&roll=2,3"
        whole = _panel(service.series(written, now=NOW))
        limits(points=2)

        found = service.series(written, now=NOW)

        panel = _panel(found)
        assert [(dot.point, dot.value) for dot in _dots(panel)] == [
            (0, 2),
            (1, 8),
            (1, 3),
        ]
        assert (whole.total_dots, panel.total_dots) == (10, 10)
        assert whole.band is not None
        assert panel.band == whole.band[-3:]

    def test_a_point_a_threshold_drops_holds_none_of_them(
        self, service: SeriesService, runs: list[models.Session], limits: Limited
    ) -> None:
        limits(dots=2)

        panel = _panel(service.series(f"{self.WRITTEN}&c=@rows,lt,7,cost.sum", now=NOW))

        assert [dot.value for dot in _dots(panel)] == [6, 2]
        assert panel.total_dots == 6

    def test_by_an_hour_they_have_no_band(
        self, service: SeriesService, runs: list[models.Session], limits: Limited
    ) -> None:
        limits(dots=3)

        panel = _panel(
            service.series("t=all&p=time,hod&m=cost.max.psession&roll=2,3", now=NOW)
        )

        assert (panel.band, panel.before, panel.total_dots) == (None, 0, 8)
        assert len(_dots(panel)) == 3


class TestInWords:
    def test_its_rows_are_the_points_drawn_by_their_rank_among_all(
        self, words: WordsService, runs: list[models.Session], limits: Limited
    ) -> None:
        limits(points=3)

        found = words.view("t=all&by=psession&p=order", rows=2, now=NOW)

        assert [(row.token, row.rank, row.starts_at) for row in found.rows] == [
            (f"psession:{run.id}", rank, run.created_at)
            for rank, run in ((6, runs[5]), (7, runs[6]))
        ]
        assert found.total_rows == 8
        assert (
            "p=order: the view draws the latest 3 of its 8 points, and its medians "
            "are over those." in found.notes
        )

    def test_a_thing_among_the_points_left_out_is_a_note(
        self, words: WordsService, runs: list[models.Session], limits: Limited
    ) -> None:
        limits(points=3)
        gone, drawn = (f"psession:{run.id}" for run in (runs[0], runs[7]))

        found = words.view(
            "t=all&by=psession&p=order", things=[gone, drawn], rows=0, now=NOW
        )

        assert [(row.token, row.rank) for row in found.rows] == [(drawn, 8)]
        assert (
            f"things={gone}: no row of the view holds it among the latest 3 it draws."
            in found.notes
        )

    def test_the_dots_left_out_are_a_note(
        self, words: WordsService, runs: list[models.Session], limits: Limited
    ) -> None:
        limits(dots=5)

        found = words.view("t=all&p=time,day&m=cost.max.psession", now=NOW)

        assert (
            "m=cost.max.psession: the view draws the latest 5 of its 8 dots, and its "
            "median is over those." in found.notes
        )
        assert found.measures[0].baseline is not None
        assert found.measures[0].baseline.count == 5

    def test_a_series_drawn_whole_has_no_such_note(
        self, words: WordsService, runs: list[models.Session]
    ) -> None:
        found = words.view(
            "t=all&by=psession&p=order&m=cost.sum&m=cost.max.pturn", now=NOW
        )

        assert found.rows[0].starts_at == FIRST_DAY
        assert found.notes == ()
