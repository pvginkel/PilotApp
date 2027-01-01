"""The color of a series' points (F164.1): each point's largest value of the
view's color, by its cost, and the color's values where no measure stacks.

The record is `tests.support.dashboard.record`'s: on 12 November 2026 in
Amsterdam the work item's Calls and the chat's Turn, which stands in for its
own, and on the 13th the loose thread's Call. `modelled` puts the third Call,
of 1.00, on another model.
"""

from datetime import date, timedelta

import pytest
from sqlalchemy.orm import Session as DbSession

from app import models
from app.dashboard import rows as rows_module
from app.dashboard.point_colors import ColoredBy
from app.dashboard.series import Series, SeriesService
from app.dashboard.state import Value
from app.models import Project, User
from app.services.container import ServiceContainer
from tests.dashboard.test_series import NOW
from tests.support.dashboard import Record, record
from tests.support.transcripts import OPUS, SONNET

COST = ColoredBy("cost.sum", "Cost", "usd")


@pytest.fixture
def worked(
    session: DbSession, person: User, project: Project, project_session: models.Session
) -> Record:
    return record(session, person, project, project_session)


@pytest.fixture
def modelled(session: DbSession, worked: Record) -> Record:
    worked.calls[2].model_code = SONNET
    session.flush()
    return worked


@pytest.fixture
def service(container: ServiceContainer) -> SeriesService:
    return container.series_service()


def _series(service: SeriesService, written: str) -> Series:
    return service.series(written, now=NOW)


def _values(found: Series) -> list[tuple[Value, float | None]]:
    assert found.color is not None
    return [
        (value.key, None if value.total is None else round(value.total, 6))
        for value in found.color.values
    ]


def _points(found: Series) -> list[tuple[Value, Value]]:
    """Each point's key with its largest value of the color."""
    assert found.color is not None
    return [
        (
            point.key,
            None if point.color is None else found.color.values[point.color].key,
        )
        for point in found.points
    ]


@pytest.mark.usefixtures("modelled")
class TestWhereNothingStacks:
    def test_the_colors_values_are_the_points_own_by_their_cost(
        self, service: SeriesService
    ) -> None:
        found = _series(service, "t=all&p=time,day&m=r:overhead&col=model")

        assert not found.panels[0].measure.stacks
        assert found.colored_by == COST
        assert _values(found) == [(SONNET, 1.0), (OPUS, 0.9), (None, 0.75)]
        assert _points(found) == [
            (date(2026, 11, 12), SONNET),
            (date(2026, 11, 13), OPUS),
        ]

    def test_a_threshold_drops_its_points_from_them(
        self, service: SeriesService
    ) -> None:
        found = _series(
            service,
            "t=all&p=time,day&m=cost.median&col=model&c=@rows,lt,1,cost.sum",
        )

        assert _values(found) == [(OPUS, 0.05)]
        assert _points(found) == [(date(2026, 11, 13), OPUS)]

    def test_a_value_folded_is_the_folded_ones_place(
        self, service: SeriesService, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(rows_module, "COLORS", 1)

        found = _series(service, "t=all&p=time,day&m=cost.median&col=model")

        assert found.color is not None
        assert [(value.key, value.others) for value in found.color.values] == [
            (SONNET, 0),
            (None, 2),
        ]
        assert [point.color for point in found.points] == [0, 1]

    def test_a_fact_no_measure_reads_adds_no_point(
        self, service: SeriesService
    ) -> None:
        # The loose thread's Call, on the 13th, ran in no Turn.
        found = _series(service, "t=all&p=time,day&m=turn_time.median&col=model")

        assert found.colored_by == COST
        assert _points(found) == [(date(2026, 11, 12), SONNET)]
        assert _values(found) == [(SONNET, 1.0), (OPUS, 0.85), (None, 0.75)]

    def test_a_color_the_calls_lack_is_by_the_count_of_its_fact(
        self, service: SeriesService
    ) -> None:
        found = _series(service, "t=all&p=time,day&m=cost.median&col=event_kind")

        assert found.colored_by == ColoredBy("events.count", "Events", "count")
        assert found.color is not None and found.color.values
        counted = _series(service, "t=all&p=time,day&m=events.count&col=event_kind")
        assert _values(found) == _values(counted)
        assert [point.color for point in found.points][0] == 0

    def test_the_points_of_a_view_with_no_color_have_none(
        self, service: SeriesService
    ) -> None:
        found = _series(service, "t=all&p=time,day&m=cost.median")

        assert (found.color, found.colored_by) == (None, None)
        assert {point.color for point in found.points} == {None}

    def test_the_token_kinds_color_no_point(self, service: SeriesService) -> None:
        found = _series(service, "t=all&p=time,day&m=cost.median&col=token_kind")

        assert found.color is not None
        assert (found.color.values, found.colored_by) == ((), None)
        assert {point.color for point in found.points} == {None}

    def test_the_items_dots_take_none(self, service: SeriesService) -> None:
        found = _series(service, "t=all&p=time,day&m=cost.max.conversation&col=model")

        assert found.color is not None
        assert (found.color.values, found.colored_by) == ((), None)
        assert {point.color for point in found.points} == {None}


@pytest.mark.usefixtures("modelled")
class TestWhereAMeasureStacks:
    def test_a_points_is_by_its_cost_among_that_measures_values(
        self, service: SeriesService
    ) -> None:
        found = _series(
            service, "t=all&p=time,day&m=calls.count&m=r:overhead&col=model"
        )

        assert _values(found) == [(OPUS, 4.0), (SONNET, 1.0), (None, 1.0)]
        assert found.colored_by == COST
        assert _points(found) == [
            (date(2026, 11, 12), SONNET),
            (date(2026, 11, 13), OPUS),
        ]

    def test_a_value_that_measure_does_not_hold_is_none(
        self, service: SeriesService
    ) -> None:
        # No Turn carries a project the Calls' threads do not, so the 13th's
        # largest project, none, is no value of the Turns'.
        found = _series(
            service,
            "t=all&p=time,day&m=turns.count&m=cost.median&col=project",
        )

        assert None not in [key for key, _ in _values(found)]
        assert found.points[1].key == date(2026, 11, 13)
        assert found.points[1].color is None

    def test_in_order_each_member_has_its_own(
        self, service: SeriesService, worked: Record
    ) -> None:
        worked.chat.created_at = worked.work.created_at + timedelta(days=365)

        found = _series(service, "t=all&by=psession&p=order&m=cost.sum&col=model")

        assert _points(found) == [(worked.work.id, SONNET), (worked.chat.id, None)]
        assert found.points[1].color is not None
