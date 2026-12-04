"""The four rules over work units (F154.4): where the prototype coded the
workflow, one rule for every kind, naming none — the units of one parent in
the order of their start, a marker a change in a role's configuration as it
ran, outliers judged among the items of one role, and work done again a
unit with any rework kind.

Each rule is pinned on invented units in the kitchen's words
(`tests.support.labels`), each unit carried out by a thread of its own with
one Call, and on the scenario's units as the stub labeller gives them, its
run records given the roles, the round and the rework kind the scenario's
lack.
"""

import uuid
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

import pytest
from pilot_scenario import SCENARIO
from pilot_scenario import builder as builder_module
from pilot_scenario.builder import Builder
from pilot_scenario.scenario import GEARS
from sqlalchemy import func, select
from sqlalchemy.orm import Session as DbSession

from app.dashboard.assembly import assemble
from app.dashboard.series import (
    Configuration,
    Series,
    SeriesService,
    Shift,
    described,
    rolling,
)
from app.dashboard.state import Roll
from app.models import (
    Call,
    ComponentVersion,
    Model,
    Project,
    ReworkKind,
    Transcript,
    WorkUnit,
    WorkUnitKind,
)
from app.services.container import ServiceContainer
from tests.support import transcripts
from tests.support.dashboard import GAP, ZONE
from tests.support.labels import COURSE, declared, work_unit
from tests.support.transcripts import HAIKU, OPUS, SONNET

NOW = datetime(2026, 11, 20, tzinfo=UTC)
DAY = datetime(2026, 10, 1, 8, tzinfo=UTC)


def _day(number: int) -> datetime:
    return DAY + timedelta(days=number)


@pytest.fixture
def menu(session: DbSession) -> WorkUnit:
    return work_unit(session, "kitchen|Dinner")


@pytest.fixture
def series(container: ServiceContainer) -> Callable[[str], Series]:
    service: SeriesService = container.series_service()
    return lambda written: service.series(written, now=NOW)


def course(
    db: DbSession,
    menu: WorkUnit,
    title: str,
    started_at: datetime | None,
    **facts: Any,
) -> WorkUnit:
    """A course of the menu, started at `started_at`."""
    return work_unit(
        db, f"{menu.key}|{title}", COURSE, part_of=menu, started_at=started_at, **facts
    )


def carried(
    db: DbSession,
    unit: WorkUnit,
    at: datetime,
    cost: str = "1",
    model: str = OPUS,
    effort: str | None = "high",
    agent_id: str | None = None,
) -> Transcript:
    """A thread of its own whose one Launch carried out `unit`, with one Call
    at `at`: a main thread, or a sub-agent's where `agent_id` names one."""
    transcripts.reference(db, Model, model)
    read_under = db.scalar(
        select(ComponentVersion).where(ComponentVersion.component_code == "collector")
    )
    thread = transcripts.transcript(
        db,
        read_under or transcripts.component_version(db),
        session_id=str(uuid.uuid4()),
        agent_id=agent_id,
        first_call_at=at,
        last_call_at=at,
    )
    start = transcripts.launch(db, thread, started_at=at, work_unit_id=unit.id)
    transcripts.call(
        db,
        thread,
        1,
        launch_id=start.id,
        completed_at=at,
        cost=Decimal(cost),
        model_code=model,
        effort=effort,
        rewind=False,
        cache_miss=False,
        past_ttl=False,
    )
    return thread


def later_call(
    db: DbSession, thread: Transcript, at: datetime, model: str, effort: str | None
) -> None:
    """A second Call of the thread, in its first Launch."""
    first = db.scalars(select(Call).where(Call.transcript_id == thread.id)).one()
    transcripts.reference(db, Model, model)
    transcripts.call(
        db,
        thread,
        2,
        launch_id=first.launch_id,
        completed_at=at,
        cost=Decimal("1"),
        model_code=model,
        effort=effort,
        rewind=False,
        cache_miss=False,
        past_ttl=False,
    )


class TestTheUnitsOfOneParentInTheOrderOfTheirStart:
    def test_each_kind_lies_along_its_order(self, session: DbSession) -> None:
        declared(session, WorkUnitKind, "menu")
        declared(session, WorkUnitKind, "menu_start")

        catalogue = assemble(session, ZONE, GAP)

        along = {
            dimension.base: dimension
            for dimension in catalogue.dimensions
            if dimension.group == "order"
        }
        assert along["menu"].key == "menu_start_2"
        assert along["menu_start"].key == "menu_start_start"
        menu = along["menu"]
        assert (menu.label, menu.line) == (
            "Menu, in the order started",
            "Each Menu by when its work began, else by its first moment",
        )
        assert (menu.next, menu.null) == (
            catalogue.dimension("menu").next,
            "(No Menu)",
        )

    def test_a_kinds_units_stand_by_their_start_else_by_their_first_moment(
        self,
        session: DbSession,
        menu: WorkUnit,
        series: Callable[[str], Series],
    ) -> None:
        # The keys, the titles and the ids run against the starts.
        third = course(session, menu, "A soup", _day(2))
        unstarted = course(session, menu, "B salad", None)
        first = course(session, menu, "C bread", _day(0))
        second = course(session, menu, "D fish", _day(1))
        for unit, day in ((third, 2), (first, 0), (second, 1)):
            carried(session, unit, _day(day) + timedelta(hours=1))
        carried(session, unstarted, _day(1) + timedelta(hours=2))

        found = series("t=all&by=course&p=order")

        assert found.by.key == "course_start"
        assert [point.label for point in found.points] == [
            "C bread",
            "D fish",
            "B salad",
            "A soup",
        ]
        assert [point.axis for point in found.points] == [
            _day(0),
            _day(1),
            _day(1) + timedelta(hours=2),
            _day(2),
        ]


class TestTheValuesBeforeTheRange:
    def test_the_band_reads_units_by_their_start_else_by_their_first_moment(
        self,
        session: DbSession,
        menu: WorkUnit,
        series: Callable[[str], Series],
    ) -> None:
        for number, cost in ((0, "1"), (1, "2"), (3, "4"), (5, "6"), (6, "7")):
            unit = course(session, menu, f"Course {number}", _day(number))
            carried(session, unit, _day(number) + timedelta(hours=1), cost=cost)
        unstarted = course(session, menu, "Unstarted", None)
        carried(session, unstarted, _day(2), cost="9")

        found = series("t=c,2026-10-06,2026-10-07&by=course&p=order&roll=2,3")

        assert [point.label for point in found.points] == ["Course 5", "Course 6"]
        panel = found.panels[0]
        assert panel.before == 3
        assert panel.band == rolling([6.0, 7.0], Roll(2, 3), [2.0, 9.0, 4.0])

    def test_those_a_filter_keeps_are_read_past_the_latest_it_drops(
        self,
        session: DbSession,
        menu: WorkUnit,
        series: Callable[[str], Series],
    ) -> None:
        for number in range(6):
            unit = course(
                session,
                menu,
                f"Course {number}",
                _day(number),
                role="cook" if number in (0, 1, 5) else "taster",
            )
            carried(
                session, unit, _day(number) + timedelta(hours=1), cost=str(number + 1)
            )

        found = series(
            "t=c,2026-10-06,2026-10-06&by=course&p=order&roll=2,3&c=role:cook"
        )

        assert [point.label for point in found.points] == ["Course 5"]
        panel = found.panels[0]
        assert panel.before == 2
        assert panel.band == rolling([6.0], Roll(2, 3), [1.0, 2.0])

    def test_a_units_items_stand_at_its_start_else_at_their_first_moment(
        self,
        session: DbSession,
        menu: WorkUnit,
        series: Callable[[str], Series],
    ) -> None:
        for number, cost in ((0, "1"), (1, "2"), (3, "4"), (6, "7")):
            unit = course(session, menu, f"Course {number}", _day(number))
            carried(session, unit, _day(number) + timedelta(hours=1), cost=cost)
        # Started before the range, its one Call after it.
        late = course(session, menu, "Course 4", _day(4))
        carried(session, late, _day(10), cost="5")
        unstarted = course(session, menu, "Unstarted", None)
        carried(session, unstarted, _day(2), cost="9")

        found = series(
            "t=c,2026-10-07,2026-10-07&p=time,day&m=cost.max.work_unit&roll=3,3"
        )

        panel = found.panels[0]
        assert panel.dots is not None
        assert [dot.value for dot in panel.dots] == [7]
        assert panel.before == 3
        assert panel.band == rolling([7.0], Roll(3, 3), [9.0, 4.0, 5.0])

    def test_a_conversation_stands_at_its_first_call_whatever_the_filter_keeps(
        self,
        session: DbSession,
        menu: WorkUnit,
        series: Callable[[str], Series],
    ) -> None:
        # The latest conversation to start before the range keeps one Call
        # under the filter, after the range.
        earlier = course(session, menu, "Course 0", _day(0))
        carried(session, earlier, _day(0), cost="5", model=SONNET)
        straddling = course(session, menu, "Course 1", _day(1))
        thread = carried(session, straddling, _day(1), cost="3")
        later_call(session, thread, _day(10), SONNET, "high")
        shown = course(session, menu, "Course 6", _day(6))
        carried(session, shown, _day(6), cost="7", model=SONNET)

        found = series(
            "t=c,2026-10-07,2026-10-07&by=course&p=order"
            f"&m=cost.max.conversation&roll=1,1&c=model:{SONNET}"
        )

        panel = found.panels[0]
        assert panel.dots is not None
        assert [dot.value for dot in panel.dots] == [7]
        assert panel.before == 1
        assert panel.band == rolling([7.0], Roll(1, 1), [1.0])

    def test_a_conversation_is_found_by_its_first_call_whatever_the_filter_keeps(
        self,
        session: DbSession,
        menu: WorkUnit,
        series: Callable[[str], Series],
    ) -> None:
        # The first conversation's first Call, on Opus, falls before the
        # second's, and its one Call on Sonnet after it.
        first = course(session, menu, "Course 2", _day(2))
        first_thread = carried(session, first, _day(2), cost="3")
        later_call(session, first_thread, _day(4), SONNET, "high")
        second = course(session, menu, "Course 3", _day(3))
        carried(session, second, _day(3), cost="5", model=SONNET)
        shown = course(session, menu, "Course 6", _day(6))
        carried(session, shown, _day(6), cost="7", model=SONNET)

        found = series(
            "t=c,2026-10-07,2026-10-07&by=course&p=order"
            f"&m=cost.max.conversation&roll=1,1&c=model:{SONNET}"
        )

        panel = found.panels[0]
        assert panel.dots is not None
        assert [dot.value for dot in panel.dots] == [7]
        assert panel.before == 1
        assert panel.band == rolling([7.0], Roll(1, 1), [5.0])


class TestAMarkerWhereARolesConfigurationChanged:
    @pytest.fixture
    def cooked(self, session: DbSession, menu: WorkUnit) -> list[WorkUnit]:
        """Five courses, a day apart, of the role cook but the fourth's, a
        taster's; the first two on Opus at high, the third on Sonnet at
        high, its sub-agent on Haiku, the fourth on Haiku, the fifth on
        Sonnet with no effort, the second turning to Sonnet in its second
        Call; and a sixth cook's, carried out by a sub-agent alone, on
        Haiku."""
        units = [
            course(
                session,
                menu,
                f"Course {number}",
                _day(number),
                role="taster" if number == 3 else "cook",
            )
            for number in range(5)
        ]
        configurations = [
            (OPUS, "high"),
            (OPUS, "high"),
            (SONNET, "high"),
            (HAIKU, "high"),
            (SONNET, None),
        ]
        threads = [
            carried(session, unit, _day(number), model=model, effort=effort)
            for number, (unit, (model, effort)) in enumerate(
                zip(units, configurations, strict=True)
            )
        ]
        later_call(session, threads[1], _day(1) + timedelta(hours=1), SONNET, "high")
        carried(
            session,
            units[2],
            _day(2) + timedelta(minutes=1),
            model=HAIKU,
            agent_id="a1b2c3d4e5f60718",
        )
        alone = course(session, menu, "Course 5", _day(5), role="cook")
        carried(session, alone, _day(5), model=HAIKU, agent_id="b2c3d4e5f6071829")
        return units

    def test_each_change_with_the_configuration_before_it(
        self, cooked: list[WorkUnit], series: Callable[[str], Series]
    ) -> None:
        found = series("t=all&by=course&p=order")

        assert [marker for marker in found.markers if isinstance(marker, Shift)] == [
            Shift(
                "model",
                "cook",
                Configuration(SONNET, "high"),
                Configuration(OPUS, "high"),
                _day(2),
            ),
            Shift(
                "model",
                "cook",
                Configuration(SONNET, None),
                Configuration(SONNET, "high"),
                _day(4),
            ),
        ]

    def test_the_configuration_before_the_axis_is_read_and_a_change_off_it_left_out(
        self, cooked: list[WorkUnit], series: Callable[[str], Series]
    ) -> None:
        found = series("t=c,2026-10-04,2026-10-05&by=course&p=order")

        assert [point.label for point in found.points] == ["Course 3", "Course 4"]
        assert found.markers == (
            Shift(
                "model",
                "cook",
                Configuration(SONNET, None),
                Configuration(SONNET, "high"),
                _day(4),
            ),
        )

    def test_a_unit_with_no_start_changes_at_its_first_call(
        self, session: DbSession, menu: WorkUnit, series: Callable[[str], Series]
    ) -> None:
        # Read at a missing start, the unstarted course would follow the
        # third, and the change fall on the third's start.
        first = course(session, menu, "Course 0", _day(0), role="cook")
        unstarted = course(session, menu, "Course 1", None, role="cook")
        third = course(session, menu, "Course 2", _day(2), role="cook")
        carried(session, first, _day(0))
        carried(session, unstarted, _day(1) + timedelta(hours=3), model=SONNET)
        carried(session, third, _day(2), model=SONNET)

        found = series("t=all&by=course&p=order")

        assert found.markers == (
            Shift(
                "model",
                "cook",
                Configuration(SONNET, "high"),
                Configuration(OPUS, "high"),
                _day(1) + timedelta(hours=3),
            ),
        )

    def test_a_series_states_list_it_among_the_kinds_its_one_statement_reads(
        self, container: ServiceContainer, cooked: list[WorkUnit]
    ) -> None:
        view = container.address_service().view("t=all&by=course&p=order")
        entry = described(view, NOW)

        assert entry is not None
        assert "model" in entry["markers"]["kinds"]
        assert entry["markers"]["fact"] == "call"


class TestOutliersAmongTheItemsOfOneRole:
    @pytest.fixture
    def costed(self, session: DbSession, menu: WorkUnit) -> list[WorkUnit]:
        """Six cooks' courses costing 1 but the last, 9, and five tasters'
        costing 10, a day apart, the tasters' between the cooks'."""
        costs = [("cook", "1")] * 5 + [("cook", "9")] + [("taster", "10")] * 5
        order = [0, 6, 1, 7, 2, 8, 3, 9, 4, 10, 5]
        units = []
        for day, at in enumerate(order):
            role, cost = costs[at]
            unit = course(session, menu, f"Course {day}", _day(day), role=role)
            carried(session, unit, _day(day), cost=cost)
            units.append(unit)
        return units

    def test_a_points_are_judged_among_their_roles(
        self, costed: list[WorkUnit], series: Callable[[str], Series]
    ) -> None:
        found = series("t=all&by=course&p=order&m=cost.sum")

        # Among all eleven together the cooks' 9 lies inside the fence.
        assert [point.label for point in found.points][10] == "Course 10"
        assert found.panels[0].outliers == (10,)

    def test_a_panels_dots_are_judged_among_their_roles(
        self, costed: list[WorkUnit], series: Callable[[str], Series]
    ) -> None:
        found = series("t=all&p=time,day&m=cost.median.course")

        panel = found.panels[0]
        assert panel.kind == "items"
        assert panel.dots is not None
        assert [panel.dots[place].label for place in panel.outliers] == ["Course 10"]

    def test_items_that_share_no_role_are_judged_together(
        self, session: DbSession, menu: WorkUnit, series: Callable[[str], Series]
    ) -> None:
        costs = ["1", "10", "1", "10", "1", "10", "1", "10", "1", "10", "9"]
        for day, cost in enumerate(costs):
            unit = course(session, menu, f"Course {day}", _day(day))
            carried(session, unit, _day(day), cost=cost)

        found = series("t=all&by=course&p=order&m=cost.sum")

        assert found.panels[0].outliers == ()

    def test_items_whose_rows_carry_two_roles_or_one_and_none_are_the_rest(
        self, session: DbSession, series: Callable[[str], Series]
    ) -> None:
        # Five menus of a cook's course alone at 10; six of a cook's course
        # and a taster's, or a cook's and the menu's own Call, at 1 but the
        # last, at 9. Read as a cook's, the six would sit among the 10s.
        for day in range(11):
            menu = work_unit(session, f"kitchen|Menu {day}", started_at=_day(day))
            cooks = course(session, menu, f"Cook {day}", _day(day), role="cook")
            if day < 5:
                carried(session, cooks, _day(day), cost="10")
                continue
            half = "4.5" if day == 10 else "0.5"
            carried(session, cooks, _day(day), cost=half)
            if day % 2:
                carried(session, menu, _day(day), cost=half)
            else:
                tasters = course(
                    session, menu, f"Taster {day}", _day(day), role="taster"
                )
                carried(session, tasters, _day(day), cost=half)

        found = series("t=all&by=menu&p=order&m=cost.sum")

        assert [point.label for point in found.points][10] == "Menu 10"
        assert found.panels[0].outliers == (10,)

    def test_a_time_series_spans_are_judged_together(
        self, costed: list[WorkUnit], series: Callable[[str], Series]
    ) -> None:
        # Each day holds one course alone: a day is no item of its role.
        found = series("t=all&p=time,day&m=cost.sum")

        assert len(found.points) == 11
        assert found.panels[0].outliers == ()

    def test_a_spike_day_is_ringed_whatever_roles_its_rows_carry(
        self, session: DbSession, menu: WorkUnit, series: Callable[[str], Series]
    ) -> None:
        # Eight days of a cook's course and a taster's at 0.5 each, two of a
        # cook's alone at 1, and a last of a cook's at 1 beside a course of
        # no role at 99.
        for day in range(8):
            for role in ("cook", "taster"):
                unit = course(session, menu, f"{role} {day}", _day(day), role=role)
                carried(session, unit, _day(day), cost="0.5")
        for day in (8, 9, 10):
            unit = course(session, menu, f"cook {day}", _day(day), role="cook")
            carried(session, unit, _day(day))
        spent = course(session, menu, "Course 10", _day(10))
        carried(session, spent, _day(10), cost="99")

        found = series("t=all&p=time,day&m=cost.sum")

        assert [point.values[0] for point in found.points] == [1.0] * 10 + [100.0]
        assert found.panels[0].outliers == (10,)


class TestWorkDoneAgain:
    @pytest.fixture
    def recooked(self, session: DbSession, menu: WorkUnit) -> tuple[WorkUnit, WorkUnit]:
        """A course cooked again at a cost of 3, and one cooked once at 1."""
        again = course(
            session,
            menu,
            "Soup",
            _day(0),
            rework_kind_code=declared(session, ReworkKind, "recooked").code,
        )
        once = course(session, menu, "Bread", _day(1))
        carried(session, again, _day(0), cost="3")
        carried(session, once, _day(1), cost="1")
        return again, once

    def test_a_unit_with_any_rework_kind_is_rework(
        self,
        container: ServiceContainer,
        recooked: tuple[WorkUnit, WorkUnit],
    ) -> None:
        found = container.rows_service().rows(
            "t=all&by=rework&m=cost.sum&m=units.count", now=NOW
        )

        assert {row.key: row.values for row in found.rows} == {
            1: (3.0, 1.0),
            0: (1.0, 2.0),
        }

    def test_the_rework_share_is_its_cost_over_all(
        self,
        container: ServiceContainer,
        recooked: tuple[WorkUnit, WorkUnit],
    ) -> None:
        found = container.rows_service().rows(
            "t=all&by=menu&m=cost.sum&m=r:rework_share", now=NOW
        )

        assert [(row.label, row.values) for row in found.rows] == [
            ("Dinner", (4.0, 0.75))
        ]


@pytest.mark.usefixtures("service_user")
class TestTheScenariosUnits:
    """The scenario's run records with the roles they lack: both legs of
    the errand a cook's, the dumplings' cooked again in a second round, and
    carried out by the gears' conversation, which starts after the
    halving's."""

    @pytest.fixture
    def loaded(
        self,
        container: ServiceContainer,
        project: Project,
        monkeypatch: pytest.MonkeyPatch,
    ) -> Transcript:
        records = Builder.records

        def given(built: Builder) -> dict[str, Any]:
            written = records(built)
            for unit in written["units"]:
                if unit["kind"] == "leg":
                    unit["role"] = "cook"
                if unit["title"] == "Halve the dumplings":
                    unit |= {
                        "round": 2,
                        "rework_kind": "recooked",
                        "started_at": built.time(300),
                    }
                    written["ran"][built.conversation(GEARS)] = unit["key"]
            return written

        monkeypatch.setattr(builder_module.Builder, "records", given)
        _, _, gears = container.scenario_service().load(
            SCENARIO, {"recipe-box": project.id}
        )
        assert gears.agent_id is None
        return gears

    def test_the_errands_legs_stand_in_the_order_of_their_start(
        self, loaded: Transcript, container: ServiceContainer
    ) -> None:
        found = container.series_service().series("t=all&by=leg&p=order")

        assert found.by.key == "leg_start"
        assert [point.label for point in found.points] == [
            "Halve the stew",
            "Halve the dumplings",
        ]

    def test_the_cooks_configuration_changed_with_the_dumplings(
        self, session: DbSession, loaded: Transcript, container: ServiceContainer
    ) -> None:
        started = session.scalar(
            select(WorkUnit.started_at).where(WorkUnit.title == "Halve the dumplings")
        )
        assert started is not None

        found = container.series_service().series("t=all&by=leg&p=order")

        assert [marker for marker in found.markers if isinstance(marker, Shift)] == [
            Shift(
                "model",
                "cook",
                Configuration(OPUS, None),
                Configuration(OPUS, "high"),
                started,
            )
        ]

    def test_the_dumplings_are_the_errands_rework(
        self, session: DbSession, loaded: Transcript, container: ServiceContainer
    ) -> None:
        again = session.scalar(
            select(func.sum(Call.cost)).where(Call.transcript_id == loaded.id)
        )

        found = container.rows_service().rows(
            "t=all&by=errand&m=cost.sum&m=r:rework_share", now=datetime.now(UTC)
        )

        errand = next(row for row in found.rows if row.label == "Scale the recipes")
        cost, share = errand.values
        assert again is not None and cost is not None
        assert share == pytest.approx(float(again) / cost)
