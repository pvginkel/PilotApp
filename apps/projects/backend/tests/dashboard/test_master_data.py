"""The master data a view's state is written from, for a data tool
(F150.21): a part at a call, `keys` narrowing it, the values in a view's
scope, and the answer's cap.

The record is `tests.support.dashboard.record`'s: on the project Recipe box,
Calls and a Turn on 2026-11-12, and on no project a thread of one Call of
0.05 on 2026-11-13.
"""

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import delete
from sqlalchemy.orm import Session as DbSession

from app import models
from app.dashboard.master_data import (
    Defined,
    DimensionData,
    MasterData,
    MasterDataService,
    QuickFilterData,
    QuotaWeekData,
    RatioData,
    capped,
)
from app.exceptions import StateRefusedException, ValidationException
from app.models import Project, QuotaWeek, User, Walk
from app.services.container import ServiceContainer
from tests.support.dashboard import Record, record
from tests.support.transcripts import OPUS, STARTED

NOW = datetime(2026, 11, 20, tzinfo=UTC)
ZONE = ZoneInfo("Europe/Amsterdam")
DAY = timedelta(days=1)


@pytest.fixture
def worked(
    session: DbSession, person: User, project: Project, project_session: models.Session
) -> Record:
    return record(session, person, project, project_session)


@pytest.fixture
def service(container: ServiceContainer) -> MasterDataService:
    return container.master_data_service()


def _part(service: MasterDataService, part: str, **asked: object) -> MasterData:
    return service.part(part, now=NOW, **asked)  # type: ignore[arg-type]


class TestDimensions:
    def test_each_defined_in_its_group_and_the_kinds_of_marker(
        self, service: MasterDataService
    ) -> None:
        found = _part(service, "dimensions")
        dimensions = {one.key: one for one in found.dimensions or ()}

        assert dimensions["project"] == DimensionData(
            key="project",
            label="Project",
            group="part",
            definition=(
                "The project a Session of Pilot's worked, or the adopted one a "
                "thread is of"
            ),
            focus=True,
            closed=False,
            base=None,
            unit=None,
        )
        assert dimensions["model"].closed
        assert dimensions["session_start"].base == "psession"
        assert dimensions["qweek"].unit == "quota_week"
        assert [one.group for one in found.dimensions or ()] == sorted(
            (one.group for one in found.dimensions or ()),
            key=["part", "attribute", "time", "order"].index,
        )
        assert found.markers == (
            Defined(
                "model",
                "Model and effort",
                "Where the model or the effort a role ran with changed",
            ),
        )
        assert found.figures is None and found.values is None
        assert found.notes == () and found.cut == ()

    def test_keys_narrow_them_and_one_that_names_none_is_noted(
        self, service: MasterDataService
    ) -> None:
        found = _part(service, "dimensions", keys=["model", "projekt"])

        assert [one.key for one in found.dimensions or ()] == ["model"]
        assert [one.key for one in found.markers or ()] == ["model"]
        assert found.notes == (
            "keys=projekt: no dimension or kind of marker has that key. Did you "
            'mean "project"?',
        )


class TestMeasures:
    def test_a_figure_with_the_aggregates_and_grains_it_takes(
        self, service: MasterDataService
    ) -> None:
        figures = {one.key: one for one in _part(service, "measures").figures or ()}

        cost = figures["cost"]
        assert (cost.label, cost.unit, cost.of, cost.aggregate) == (
            "Cost",
            "US dollars",
            "calls",
            "sum",
        )
        assert cost.aggregates == ("sum", "median", "mean", "max", "p90")
        assert cost.grains == (
            "project",
            "psession",
            "pturn",
            "sitting",
            "conversation",
            "call",
            "work_unit",
        )
        assert "count" in figures["calls"].aggregates

    def test_the_aggregates_grains_and_ratios_each_defined(
        self, service: MasterDataService
    ) -> None:
        found = _part(service, "measures")

        assert Defined(
            "median",
            "Median",
            next(
                one.definition for one in found.aggregates or () if one.key == "median"
            ),
        ) in (found.aggregates or ())
        assert ("conversation", "conversation", "conversations") in [
            (one.key, one.one, one.many) for one in found.grains or ()
        ]
        assert RatioData(
            key="miss_share",
            label="Miss-cost share",
            definition=(
                "The cost of the cache misses over the cost of all. miss_cost.sum "
                "over cost.sum."
            ),
            unit="a share of 1",
            numerator="miss_cost.sum",
            denominator="cost.sum",
        ) in (found.ratios or ())

    def test_keys_narrow_each_list_to_the_entries_named(
        self, service: MasterDataService
    ) -> None:
        found = _part(service, "measures", keys=["cost", "median", "overhead", "cots"])

        assert [one.key for one in found.figures or ()] == ["cost"]
        assert [one.key for one in found.aggregates or ()] == ["median"]
        assert found.grains == ()
        assert [one.key for one in found.ratios or ()] == ["overhead"]
        assert found.notes == (
            "keys=cots: no figure, aggregate, grain or ratio has that key. Did you "
            'mean "cost"?',
        )


@pytest.mark.usefixtures("worked")
class TestValues:
    def test_in_all_time_where_no_state_is_given_each_as_a_token(
        self, service: MasterDataService, worked: Record
    ) -> None:
        found = _part(service, "values", dimension="project")

        assert found.dimension is not None and found.dimension.key == "project"
        assert found.address == "#dash/t=all&by=project&m=cost.sum&col=none"
        assert [
            (one.token, one.label, one.count, one.cost, one.definition)
            for one in found.values or ()
        ] == [
            (f"project:{worked.project.id}", "Recipe box", 5, 2.6, None),
            ("project:~", "(No project)", 1, 0.05, None),
        ]
        assert found.total == 2

    def test_in_a_states_scope_its_address_with_its_time_fixed(
        self, service: MasterDataService
    ) -> None:
        found = _part(service, "values", dimension="project", state="t=d7")

        assert found.address == (
            "#dash/t=c,2026-11-14,2026-11-20&by=project&m=cost.sum&col=none"
        )
        assert found.values == ()

        one_day = _part(
            service, "values", dimension="project", state="t=c,2026-11-13,2026-11-13"
        )
        assert [one.token for one in one_day.values or ()] == ["project:~"]

    def test_a_closed_list_whole_each_with_its_line(
        self, service: MasterDataService
    ) -> None:
        found = _part(service, "values", dimension="model")
        held = [one.token for one in found.values or ()]
        catalogue = service.catalogue_service.catalogue(service.db)
        codes = [value.code for value in catalogue.dimension("model").values or ()]

        # A Turn that stands in for its Calls has no model.
        assert sorted(held) == sorted(["model:~", *(f"model:{code}" for code in codes)])
        assert held[0] == f"model:{OPUS}"
        assert [one.count > 0 for one in found.values or ()] == sorted(
            (one.count > 0 for one in found.values or ()), reverse=True
        )
        kinds = _part(service, "values", dimension="event_kind")
        lines = {
            f"event_kind:{value.code}": value.line
            for value in catalogue.dimension("event_kind").values or ()
        }
        assert {one.token: one.definition for one in kinds.values or ()} == lines

    def test_searched_by_words_and_narrowed_by_keys(
        self, service: MasterDataService, worked: Record
    ) -> None:
        searched = _part(service, "values", dimension="project", words="recipe")
        assert [one.label for one in searched.values or ()] == ["Recipe box"]
        assert searched.total == 1

        narrowed = _part(service, "values", dimension="project", keys=["~", "8f0c1d2e"])
        assert [one.token for one in narrowed.values or ()] == ["project:~"]
        assert narrowed.notes == ("keys=8f0c1d2e: no value of project has that key.",)

    def test_a_key_as_a_state_writes_it_or_decoded(
        self, service: MasterDataService
    ) -> None:
        written = _part(service, "values", dimension="day", keys=["2026-11-13"])

        assert [one.token for one in written.values or ()] == ["day:2026-11-13"]

    def test_a_part_of_its_state_dropped_is_noted(
        self, service: MasterDataService
    ) -> None:
        found = _part(service, "values", dimension="project", state="t=all&b=gone")

        assert found.notes == (
            'b=gone: no quick filter has the key "gone", so it is dropped.',
        )

    def test_no_dimension_is_refused_with_the_calls_that_list_them(
        self, service: MasterDataService
    ) -> None:
        with pytest.raises(ValidationException) as refused:
            _part(service, "values")

        assert str(refused.value) == (
            "Cannot list values because no dimension is named: "
            'describe_data("values", dimension="model") lists the models, and '
            'describe_data("dimensions") lists the dimensions.'
        )

    def test_no_such_dimension_is_refused_with_the_nearest(
        self, service: MasterDataService
    ) -> None:
        with pytest.raises(ValidationException) as refused:
            _part(service, "values", dimension="projct")

        assert str(refused.value) == (
            'Cannot list the values of "projct" because it is no dimension. Did '
            'you mean "project"? describe_data("dimensions") lists them.'
        )

    def test_a_state_with_faults_is_refused(self, service: MasterDataService) -> None:
        with pytest.raises(StateRefusedException):
            _part(service, "values", dimension="project", state="by=phases")


class TestTime:
    @pytest.fixture
    def weeks(self, session: DbSession) -> None:
        session.execute(delete(QuotaWeek))
        session.add_all(
            QuotaWeek(starts_at=start, ends_at=start + 7 * DAY)
            for start in (STARTED - 7 * DAY, STARTED)
        )
        session.flush()

    @pytest.mark.usefixtures("weeks")
    def test_the_ranges_the_quota_weeks_newest_first_and_the_zone(
        self, service: MasterDataService
    ) -> None:
        found = _part(service, "time")

        assert [one.key for one in found.ranges or ()] == [
            "today",
            "d2",
            "d7",
            "qw",
            "lqw",
            "l2",
            "l4",
            "l8",
            "all",
        ]
        assert found.quota_weeks == (
            QuotaWeekData(
                key="2026-11-12T09:30:00Z",
                label="2026-W46",
                starts_at=datetime(2026, 11, 12, 10, 30, tzinfo=ZONE),
                ends_at=datetime(2026, 11, 19, 10, 30, tzinfo=ZONE),
                running=True,
            ),
            QuotaWeekData(
                key="2026-11-05T09:30:00Z",
                label="2026-W45",
                starts_at=datetime(2026, 11, 5, 10, 30, tzinfo=ZONE),
                ends_at=datetime(2026, 11, 12, 10, 30, tzinfo=ZONE),
                running=False,
            ),
        )
        assert found.quota_weeks[0].starts_at.utcoffset() == timedelta(hours=1)
        assert found.zone == "Europe/Amsterdam"

    @pytest.mark.usefixtures("weeks")
    def test_keys_narrow_them_a_week_by_its_key(
        self, service: MasterDataService
    ) -> None:
        found = _part(service, "time", keys=["qw", "2026-11-05T09:30:00Z", "d8"])

        assert [one.key for one in found.ranges or ()] == ["qw"]
        assert [one.label for one in found.quota_weeks or ()] == ["2026-W45"]
        assert found.notes == (
            "keys=d8: no time range or quota week has that key. Did you mean "
            '"d2", "d7" or "l8"?',
        )

    @pytest.mark.usefixtures("weeks", "worked")
    def test_a_values_key_decoded_finds_the_value_its_token_writes_encoded(
        self, service: MasterDataService
    ) -> None:
        found = _part(
            service, "values", dimension="qweek", keys=["2026-11-12T09:30:00Z"]
        )

        assert [one.token for one in found.values or ()] == [
            "qweek:2026-11-12T09%3A30%3A00Z"
        ]
        assert found.notes == ()

    @pytest.mark.usefixtures("weeks")
    def test_a_weeks_key_as_a_state_writes_it_or_decoded(
        self, service: MasterDataService
    ) -> None:
        written = _part(service, "time", keys=["2026-11-12T09%3A30%3A00Z"])

        assert [one.label for one in written.quota_weeks or ()] == ["2026-W46"]
        assert written.notes == ()


class TestViews:
    def test_the_saved_views_and_the_quick_filters_each_with_its_address(
        self, service: MasterDataService
    ) -> None:
        found = _part(service, "views")
        saved = {one.name: one for one in found.saved_views or ()}

        assert saved["Projects"].key == "projects"
        assert saved["Projects"].origin == "pilot"
        assert saved["Projects"].address.startswith("#dash/t=all&by=project&")
        assert QuickFilterData(
            key="misses",
            label="Cache misses",
            note=(
                "The Calls that wrote again what their predecessor left cached; the "
                "amount is their cost"
            ),
            condition="miss:1",
            marks=False,
            amount="miss_cost",
            address="#dash/t=qw&by=project&m=cost.sum&b=misses&col=none",
        ) in (found.quick_filters or ())

    def test_keys_narrow_them_a_saved_view_by_its_name_too(
        self, service: MasterDataService
    ) -> None:
        found = _part(service, "views", keys=["Projects", "work_types", "mises"])

        assert [one.key for one in found.saved_views or ()] == [
            "projects",
            "work_types",
        ]
        assert found.quick_filters == ()
        assert found.notes == (
            "keys=mises: no saved view or quick filter has that key. Did you mean "
            '"misses"?',
        )


class TestEveryPart:
    @pytest.mark.parametrize("part", ["dimensions", "measures", "time", "views"])
    def test_as_of_is_the_collectors_last_walk_in_the_zone(
        self, service: MasterDataService, session: DbSession, part: str
    ) -> None:
        assert _part(service, part).as_of is None

        session.add(Walk(ended_at=STARTED))
        session.flush()

        as_of = _part(service, part).as_of
        assert as_of == STARTED and as_of is not None
        assert as_of.utcoffset() == timedelta(hours=1)

    @pytest.mark.parametrize(
        ("asked", "names"),
        [
            ({"words": "opus"}, "words narrows"),
            ({"dimension": "model", "state": "t=qw"}, "dimension and state narrow"),
        ],
    )
    def test_another_part_narrowed_as_the_values_are_is_refused(
        self, service: MasterDataService, asked: dict[str, str], names: str
    ) -> None:
        with pytest.raises(ValidationException) as refused:
            _part(service, "measures", **asked)

        assert str(refused.value) == (
            f"Cannot describe the measures because {names} the values alone, as in "
            'describe_data("values", dimension="model", words="opus").'
        )


class TestCapped:
    """`capped` on a measure of an answer by its lists: a hundred bytes a
    quota week, ten a range."""

    @staticmethod
    def _size(found: MasterData) -> int:
        return 100 * len(found.quota_weeks or ()) + 10 * len(found.ranges or ())

    @pytest.fixture
    def found(self) -> MasterData:
        week = QuotaWeekData("k", "2026-W46", NOW, NOW, running=False)
        return MasterData(
            "time",
            None,
            ranges=tuple(Defined(f"r{n}", "R", "A range") for n in range(3)),
            quota_weeks=tuple(replace(week, key=f"w{n}") for n in range(3)),
        )

    def test_an_answer_within_its_budget_is_whole(self, found: MasterData) -> None:
        assert capped(found, 330, self._size) == found

    def test_the_parts_lists_are_cut_in_order_each_from_its_last(
        self, found: MasterData
    ) -> None:
        cut = capped(found, 130, self._size)

        assert [one.key for one in cut.quota_weeks or ()] == ["w0"]
        assert cut.ranges == found.ranges
        assert cut.cut == ("quota_weeks: the last 2 of 3, past the answer's 130 bytes",)

        cut = capped(found, 10, self._size)
        assert cut.quota_weeks == ()
        assert [one.key for one in cut.ranges or ()] == ["r0"]
        assert cut.cut == (
            "quota_weeks: the last 3 of 3, past the answer's 10 bytes",
            "ranges: the last 2 of 3, past the answer's 10 bytes",
        )
