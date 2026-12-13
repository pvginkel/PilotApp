"""A view's rows (F154.1, F154.3): each measure on every row of the By and on
the All row, with the split by the color, answered from the record at the
query under the engine's bounds (F154.5); a threshold on the By's rows and
the outlier rows' chip narrowing the rows and the All row (D5), a condition
on each item, the marks, the quick filters that are on, and a refused
measure's stand-in.

The record is `tests.support.dashboard.record`'s: on the project Recipe box,
a work item's thread of three Calls, 0.50, 0.25 and 1.00, with its sub-agent's
Call of 0.10, and a chat's Turn of 0.75 standing in, its conversation never
collected; and on no project a thread of one Call of 0.05, a day later.
"""

import re
from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session as DbSession

from app import models
from app.dashboard import assembly
from app.dashboard import rows as rows_module
from app.dashboard.rows import ByRow, ColorValue, Rows, RowsService, StandIn
from app.dashboard.state import Sort
from app.dashboard.things import Baseline
from app.exceptions import QueryRefusedException, StateRefusedException
from app.models import Project, User
from app.services.container import ServiceContainer
from tests.support.dashboard import Labelled, Record, labelled, record, sent
from tests.support.labels import work_unit
from tests.support.transcripts import OPUS, STARTED

NOW = datetime(2026, 11, 20, tzinfo=UTC)


@pytest.fixture
def worked(
    session: DbSession, person: User, project: Project, project_session: models.Session
) -> Record:
    return record(session, person, project, project_session)


@pytest.fixture
def service(container: ServiceContainer) -> RowsService:
    return container.rows_service()


def _rows(service: RowsService, written: str) -> Rows:
    return service.rows(written, now=NOW)


def _by_key(found: Rows) -> dict[object, ByRow]:
    return {row.key: row for row in found.rows}


def _round(values: tuple[float | None, ...]) -> tuple[float | None, ...]:
    return tuple(None if value is None else round(value, 6) for value in values)


@pytest.mark.usefixtures("worked")
class TestMeasures:
    def test_each_on_every_row_and_on_the_all_row(
        self, service: RowsService, worked: Record
    ) -> None:
        found = _rows(service, "t=all&m=cost.sum&m=calls.count&m=ctx.max&m=cost.mean")

        rows = _by_key(found)
        assert _round(rows[worked.project.id].values) == (2.6, 5, 52626, 0.52)
        assert rows[worked.project.id].n == (5, 5, 4, 5)
        assert rows[worked.project.id].label == "Recipe box"
        assert _round(rows[None].values) == (0.05, 1, 52626, 0.05)
        assert rows[None].label == "(No project)"
        assert _round(found.all.values) == (2.65, 6, 52626, 0.441667)
        assert found.all.n == (6, 6, 5, 6)

    def test_one_over_a_parts_items_takes_each_item_whole(
        self, service: RowsService, worked: Record
    ) -> None:
        found = _rows(
            service,
            "t=all&m=cost.sum.conversation&m=cost.max.conversation"
            "&m=calls.count.conversation&m=cost.median.conversation"
            "&m=ctx.sum.conversation",
        )

        recipe = _by_key(found)[worked.project.id]
        assert recipe.label == "Recipe box"
        assert _round(recipe.values) == (1.85, 1.75, 2, 0.925, 105252)
        assert recipe.n == (2, 2, 2, 2, 2)
        assert _round(found.all.values) == (1.9, 1.75, 3, 0.1, 157878)

    def test_a_median_and_a_p90_of_the_facts_own_rows(
        self, service: RowsService, worked: Record
    ) -> None:
        found = _rows(service, "t=all&m=cost.median&m=cost.p90")

        assert _round(_by_key(found)[worked.project.id].values) == (0.5, 0.9)
        assert _round(found.all.values) == (0.375, 0.875)

    def test_one_with_no_item_on_a_row_is_none_there(
        self, service: RowsService, worked: Record
    ) -> None:
        found = _rows(service, "t=all&m=turns.count&m=cost.sum")

        assert _by_key(found)[None].values == (None, 0.05)
        assert _by_key(found)[None].n == (0, 1)
        assert _by_key(found)[worked.project.id].values[0] == 2

    def test_its_own_filters_keep_its_rows(
        self, service: RowsService, worked: Record
    ) -> None:
        found = _rows(service, "t=all&m=cost.sum(source=chat)&m=cost.sum(!miss=1)")

        assert _round(_by_key(found)[worked.project.id].values) == (0.75, 1.6)
        assert _by_key(found)[None].values == (None, 0.05)

    def test_a_ratio_is_its_numerator_over_its_denominator(
        self, service: RowsService, worked: Record
    ) -> None:
        found = _rows(
            service,
            "t=all&m=r:per_call&m=r:Missed:miss_cost.sum/cost.sum"
            "&m=r:Per%20miss:cost.sum/misses.sum",
        )

        recipe, loose = _by_key(found)[worked.project.id], _by_key(found)[None]
        assert _round(recipe.values) == (0.52, 0.384615, 2.6)
        assert recipe.n == (5, 5, 5)
        assert loose.values == (0.05, 0.0, None)
        assert [measure.format for measure in found.measures] == ["usd", "share", "usd"]
        assert [measure.label for measure in found.measures] == [
            "Cost per call",
            "Missed",
            "Per miss",
        ]

    def test_one_whose_fact_has_no_by_is_refused_with_why(
        self, service: RowsService
    ) -> None:
        found = _rows(service, "t=all&by=model&m=cost.sum&m=turns.count")

        assert found.measures[1].refused == (
            "turns is a figure of Pilot turns, which have no model"
        )
        assert [row.values[1] for row in found.rows] == [None, None]
        assert found.all.values[1] is None


@pytest.mark.usefixtures("worked")
class TestScope:
    def test_a_drill_level_keeps_its_value(
        self, service: RowsService, worked: Record
    ) -> None:
        found = _rows(
            service, f"t=all&by=psession&dr=project:{worked.project.id}@project"
        )

        assert set(_by_key(found)) == {worked.work.id, worked.chat.id}
        assert _round(found.all.values) == (2.6,)

    def test_a_chip_keeps_its_values_or_all_but_them_none_among_them(
        self, service: RowsService, worked: Record
    ) -> None:
        kept = _rows(service, "t=all&by=psession&c=effort:high")
        unset = _rows(service, "t=all&by=psession&c=effort:~")
        dropped = _rows(service, "t=all&by=psession&c=!source:chat")

        assert _round(kept.all.values) == (0.5,)
        assert _round(unset.all.values) == (2.15,)
        assert set(_by_key(dropped)) == {worked.work.id, None}
        assert _round(dropped.all.values) == (1.9,)

    def test_a_chip_on_what_a_fact_lacks_keeps_its_conversations(
        self, service: RowsService, worked: Record
    ) -> None:
        kept = _rows(service, "t=all&by=conversation&c=event_kind:api_error")
        dropped = _rows(service, "t=all&by=conversation&c=!event_kind:api_error")

        assert set(_by_key(kept)) == {worked.thread.id}
        assert _round(kept.all.values) == (1.75,)
        assert set(_by_key(dropped)) == {worked.sub_agent.id, worked.loose.id, None}

    def test_the_window_keeps_its_time(
        self, service: RowsService, worked: Record
    ) -> None:
        found = _rows(service, "t=c,2026-11-12,2026-11-12")

        assert set(_by_key(found)) == {worked.project.id}
        assert found.window == (
            (
                datetime(2026, 11, 11, 23, tzinfo=UTC),
                datetime(2026, 11, 12, 23, tzinfo=UTC),
            ),
        )
        assert found.zone == "Europe/Amsterdam"

    def test_none_of_the_time_keeps_nothing(self, service: RowsService) -> None:
        found = _rows(service, "t=c,2020-01-01,2020-01-02")

        assert found.rows == ()
        assert found.all.values == (None,)
        assert found.total_rows == 0


@pytest.mark.usefixtures("worked")
class TestColor:
    def test_a_stacked_measure_splits_over_the_colors_values(
        self, service: RowsService, worked: Record
    ) -> None:
        found = _rows(service, "t=all&m=cost.sum&m=calls.count&m=ctx.max&col=model")

        assert found.color is not None
        assert (found.color.key, found.color.label) == ("model", "Model")
        assert [(value.key, value.label) for value in found.color.values] == [
            (OPUS, OPUS),
            (None, "(Estimate: no model)"),
        ]
        assert [round(value.total or 0, 6) for value in found.color.values] == [
            1.9,
            0.75,
        ]
        assert [measure.stacks for measure in found.measures] == [True, True, False]
        recipe = _by_key(found)[worked.project.id]
        assert recipe.split is not None
        assert _round(recipe.split[0] or ()) == (1.85, 0.75)
        assert recipe.split[1] == (4.0, 1.0)
        assert recipe.split[2] is None
        assert found.all.split is not None
        assert _round(found.all.split[0] or ()) == (1.9, 0.75)

    def test_each_on_a_row_rolled_up_from_its_rows_by_the_color(
        self, service: RowsService, worked: Record
    ) -> None:
        found = _rows(
            service, "t=all&m=cost.sum&m=calls.count&m=ctx.max&m=cost.mean&col=model"
        )

        rows = _by_key(found)
        assert _round(rows[worked.project.id].values) == (2.6, 5, 52626, 0.52)
        assert rows[worked.project.id].n == (5, 5, 4, 5)
        assert rows[worked.project.id].label == "Recipe box"
        assert _round(rows[None].values) == (0.05, 1, 52626, 0.05)
        assert _round(found.all.values) == (2.65, 6, 52626, 0.441667)
        assert found.all.n == (6, 6, 5, 6)

    @pytest.mark.parametrize(
        "written",
        [
            "t=all&by=project&m=turns.count&m=cost.sum&col=project",
            "t=all&by=conversation&m=events.count&m=cost.sum&col=model",
        ],
    )
    def test_a_later_measure_splits_over_values_the_first_lacks(
        self, service: RowsService, written: str
    ) -> None:
        found = _rows(service, written)

        assert [measure.stacks for measure in found.measures] == [True, True]
        for line in (found.all, *found.rows):
            assert line.split is not None
            for value, split in zip(line.values, line.split, strict=True):
                assert split is not None
                assert round(sum(split), 6) == round(value or 0, 6)

    def test_a_measure_whose_fact_lacks_the_color_does_not_stack(
        self, service: RowsService
    ) -> None:
        found = _rows(service, "t=all&m=turns.count&m=cost.median&col=model")

        assert [measure.stacks for measure in found.measures] == [False, False]
        assert found.color is not None
        assert found.color.values == ()

    def test_the_token_kinds_split_a_figure_of_tokens(
        self, service: RowsService, worked: Record
    ) -> None:
        found = _rows(service, "t=all&m=tokens.sum&m=cost.sum&col=token_kind")

        assert found.color is not None
        assert [value.key for value in found.color.values] == [
            "input",
            "cache_write",
            "cache_read",
            "output",
        ]
        assert [measure.stacks for measure in found.measures] == [True, False]
        chat = _rows(service, "t=all&by=psession&m=tokens.sum&col=token_kind")
        split = _by_key(chat)[worked.chat.id].split
        assert split is not None
        assert split[0] == (100.0, 2_000.0, 30_000.0, 400.0)

    def test_values_past_the_cap_fold_into_one(
        self, service: RowsService, monkeypatch: pytest.MonkeyPatch, worked: Record
    ) -> None:
        monkeypatch.setattr(rows_module, "COLORS", 2)

        found = _rows(service, "t=all&m=cost.sum&col=conversation")

        assert found.color is not None
        assert found.color.values[:2] == (
            ColorValue(worked.thread.id, "Main thread", 1.75),
            ColorValue(None, "(No transcript)", 0.75),
        )
        folded = found.color.values[2]
        assert (folded.key, folded.label, folded.others) == (None, "2 other values", 2)
        assert round(folded.total or 0, 6) == 0.15
        assert found.all.split is not None
        assert _round(found.all.split[0] or ()) == (1.75, 0.75, 0.15)


class TestNamesAndTimes:
    def test_a_part_of_pilots_work_names_each_row_with_its_time(
        self, service: RowsService, session: DbSession, worked: Record
    ) -> None:
        worked.work.started_at = STARTED - timedelta(minutes=2)
        session.flush()

        sessions = _by_key(_rows(service, "t=all&by=psession"))
        calls = _by_key(_rows(service, "t=all&by=call"))

        assert (sessions[worked.work.id].label, sessions[worked.work.id].at) == (
            "Work",
            worked.work.started_at,
        )
        assert sessions[worked.chat.id].label == "Project chat"
        assert (sessions[None].label, sessions[None].at) == ("(No Pilot session)", None)
        second = worked.calls[1]
        assert (calls[second.id].label, calls[second.id].at) == (
            "Call 2",
            second.completed_at,
        )
        assert (calls[None].label, calls[None].at) == (
            "(Estimate: no transcript)",
            None,
        )

    def test_a_by_whose_values_have_no_time_has_none(
        self, service: RowsService, worked: Record
    ) -> None:
        found = _rows(service, "t=all&by=project")

        assert {row.at for row in found.rows} == {None}


@pytest.mark.usefixtures("worked")
class TestRowsOrder:
    def test_by_the_first_measure_the_largest_first(
        self, service: RowsService, worked: Record
    ) -> None:
        found = _rows(service, "t=all&by=conversation")

        assert [row.key for row in found.rows] == [
            worked.thread.id,
            None,
            worked.sub_agent.id,
            worked.loose.id,
        ]
        assert found.sort == Sort("desc", "cost.sum")

    def test_by_the_sort_named_none_in_its_column_last(
        self, service: RowsService, worked: Record
    ) -> None:
        ascending = _rows(service, "t=all&by=conversation&o=asc,cost.sum")
        missed = [
            _rows(
                service,
                f"t=all&by=conversation&m=cost.sum&m=miss_cost.sum&o={direction},miss_cost.sum",
            )
            for direction in ("asc", "desc")
        ]

        assert [row.key for row in ascending.rows] == [
            worked.loose.id,
            worked.sub_agent.id,
            None,
            worked.thread.id,
        ]
        for found in missed:
            assert found.rows[0].key == worked.thread.id
            assert [row.values[1] for row in found.rows[1:]] == [None, None, None]

    def test_by_the_label(self, service: RowsService, worked: Record) -> None:
        ascending = _rows(service, "t=all&o=asc,label")
        descending = _rows(service, "t=all&o=desc,label")

        assert [row.key for row in ascending.rows] == [None, worked.project.id]
        assert [row.key for row in descending.rows] == [worked.project.id, None]

    def test_by_the_label_its_numbers_read_as_numbers(self) -> None:
        rows = [
            ByRow(values=(1.0,), n=(1,), split=None, key=key, label=label)
            for key, label in (
                (1, "Call 10"),
                (2, "call 2"),
                (3, "Call 1"),
                (4, "Call"),
            )
        ]

        ascending = rows_module._sorted(rows, Sort("asc", "label"), [], {})
        descending = rows_module._sorted(rows, Sort("desc", "label"), [], {})

        assert [row.label for row in ascending] == [
            "Call",
            "Call 1",
            "call 2",
            "Call 10",
        ]
        assert [row.label for row in descending] == [
            "Call 10",
            "call 2",
            "Call 1",
            "Call",
        ]

    def test_at_most_the_cap_with_the_count_of_all(
        self, service: RowsService, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(rows_module, "ROWS", 1)

        found = _rows(service, "t=all")

        assert len(found.rows) == 1
        assert found.total_rows == 2


@pytest.mark.usefixtures("worked")
class TestAnswer:
    def test_a_row_of_a_measure_over_items_alone_has_its_label_and_focus(
        self, service: RowsService, worked: Record
    ) -> None:
        found = _rows(
            service, f"t=all&m=cost.median.conversation&f=project:{worked.project.id}"
        )

        recipe = _by_key(found)[worked.project.id]
        assert (recipe.label, recipe.focus) == ("Recipe box", True)

    def test_a_row_holding_the_focus_is_marked_and_no_peer(
        self, service: RowsService, session: DbSession, worked: Record
    ) -> None:
        worked.chat.ended_at = worked.work.ended_at = STARTED + timedelta(days=2)
        session.flush()

        found = _rows(service, f"t=all&by=psession&f=psession:{worked.work.id}")

        rows = _by_key(found)
        assert rows[worked.work.id].focus is True
        assert rows[worked.chat.id].focus is False
        assert found.measures[0].baseline == Baseline(
            0.75, 0.75, 0.75, 1, "1 ended Pilot session"
        )


@pytest.mark.usefixtures("worked")
class TestPeers:
    def test_the_median_is_over_the_ended_things_with_their_quartiles(
        self, service: RowsService, session: DbSession, worked: Record
    ) -> None:
        worked.chat.ended_at = worked.work.ended_at = STARTED + timedelta(days=2)
        session.flush()

        found = _rows(service, "t=all&by=psession")

        assert found.measures[0].baseline == Baseline(
            pytest.approx((1.85 + 0.75) / 2),
            pytest.approx(0.75 + (1.85 - 0.75) / 4),
            pytest.approx(0.75 + (1.85 - 0.75) * 3 / 4),
            2,
            "2 ended Pilot sessions",
        )

    def test_a_thing_still_running_and_the_row_of_none_are_no_peers(
        self, service: RowsService, session: DbSession, worked: Record
    ) -> None:
        worked.chat.ended_at = STARTED + timedelta(days=2)
        session.flush()

        found = _rows(service, "t=all&by=psession")

        assert {row.key for row in found.rows} == {
            worked.work.id,
            worked.chat.id,
            None,
        }
        assert found.measures[0].baseline == Baseline(
            0.75, 0.75, 0.75, 1, "1 ended Pilot session"
        )

    def test_none_where_no_thing_has_ended(self, service: RowsService) -> None:
        assert _rows(service, "t=all").measures[0].baseline is None

    def test_a_dimension_of_no_things_has_every_value_but_none(
        self, service: RowsService
    ) -> None:
        found = _rows(service, "t=all&by=sitting")

        assert found.measures[0].baseline is not None
        assert found.measures[0].baseline.count == len(
            [row for row in found.rows if row.key is not None]
        )

    def test_a_focus_of_the_by_takes_its_roles_peers(
        self, service: RowsService, session: DbSession, worked: Record
    ) -> None:
        units = labelled(session, worked)
        other = work_unit(
            session,
            "kitchen|Dinner|Salad",
            "course",
            part_of=units.menu,
            role="waiter",
            ended_at=STARTED + timedelta(days=2),
        )
        units.course.ended_at = STARTED + timedelta(days=2)
        session.flush()

        every = _rows(service, "t=all&by=course")
        focused = _rows(service, f"t=all&by=course&f=course:{other.id}")

        assert every.measures[0].baseline is not None
        assert every.measures[0].baseline.over == "1 ended Course"
        assert focused.measures[0].baseline is None

    def test_a_time_key_is_an_instant(
        self, service: RowsService, worked: Record
    ) -> None:
        found = _rows(service, "t=all&by=sitting")

        assert STARTED + timedelta(days=1) in _by_key(found)

    def test_it_carries_the_address_its_look_and_its_notes(
        self, service: RowsService
    ) -> None:
        found = _rows(service, "t=all&m=r:gone&rel=1")

        assert (
            found.address.address == "#dash/t=all&by=project&m=cost.sum&col=none&rel=1"
        )
        assert found.address.look == ("rel=1",)
        assert len(found.address.notes) == 2

    def test_an_entry_is_answered_as_filled_in(
        self, service: RowsService, worked: Record
    ) -> None:
        found = _rows(service, f"f=project:{worked.project.id}")

        assert found.by.key == "psession"
        assert [measure.key for measure in found.measures] == ["cost.sum", "misses.sum"]

    def test_a_state_with_a_fault_is_refused(self, service: RowsService) -> None:
        with pytest.raises(StateRefusedException):
            _rows(service, "by=nothing")

    def test_with_no_chip_that_marks_no_row_is_marked_and_no_part_is(
        self, service: RowsService
    ) -> None:
        found = _rows(service, "t=all&by=psession")

        assert not any(row.marked for row in found.rows)
        assert all(line.marks is None for line in (found.all, *found.rows))


@pytest.mark.usefixtures("worked")
class TestThreshold:
    def test_it_keeps_the_rows_that_pass_and_the_all_row_counts_them(
        self, service: RowsService, worked: Record
    ) -> None:
        found = _rows(service, "t=all&by=conversation&c=@rows,gt,0.5,cost.sum")

        assert set(_by_key(found)) == {worked.thread.id, None}
        assert found.total_rows == 2
        assert _round(found.all.values) == (2.5,)
        assert found.all.n == (4,)
        assert not any(row.marked for row in found.rows)

    def test_its_measure_need_not_be_the_views(
        self, service: RowsService, worked: Record
    ) -> None:
        found = _rows(
            service, "t=all&by=conversation&m=calls.count&c=@rows,gt,0.5,cost.sum"
        )

        assert {key: row.values for key, row in _by_key(found).items()} == {
            worked.thread.id: (3,),
            None: (1,),
        }
        assert found.all.values == (4,)
        assert [measure.key for measure in found.measures] == ["calls.count"]

    def test_the_all_row_is_answered_again_from_the_rows_kept(
        self, service: RowsService
    ) -> None:
        kept = _rows(
            service, "t=all&by=conversation&m=cost.median&c=@rows,gt,0.5,cost.sum"
        )
        every = _rows(service, "t=all&by=conversation&m=cost.median")

        assert _round(kept.all.values) == (0.625,)
        assert _round(every.all.values) == (0.375,)

    def test_the_all_row_of_what_rolls_up_is_summed_from_the_rows_kept(
        self, service: RowsService, session: DbSession
    ) -> None:
        with sent(session) as statements:
            found = _rows(
                service,
                "t=all&by=conversation&m=cost.sum&m=calls.count&m=ctx.max"
                "&m=cost.mean&c=@rows,gt,0.5,cost.sum",
            )

        assert _round(found.all.values) == (2.5, 4, 52626, 0.625)
        assert found.all.n == (4, 4, 3, 4)
        read = statements[statements.index("SET TRANSACTION READ ONLY") :]
        assert len([one for one in read if one.startswith("SELECT")]) == 1

    def test_a_median_and_a_measure_over_items_alone_run_again(
        self, service: RowsService, session: DbSession
    ) -> None:
        with sent(session) as statements:
            found = _rows(
                service,
                "t=all&by=conversation&m=cost.sum&m=cost.median"
                "&m=cost.max.conversation&c=@rows,gt,0.5,cost.sum",
            )

        assert _round(found.all.values) == (2.5, 0.625, 1.75)
        read = statements[statements.index("SET TRANSACTION READ ONLY") :]
        selects = [one for one in read if one.startswith("SELECT")]
        assert len(selects) == 5
        assert all("GROUPING SETS" in one for one in selects[3:])

    def test_the_token_kinds_of_the_rows_kept(
        self, service: RowsService, worked: Record
    ) -> None:
        found = _rows(
            service,
            "t=all&by=conversation&m=tokens.sum&col=token_kind&c=@rows,gt,0.5,cost.sum",
        )

        assert set(_by_key(found)) == {worked.thread.id, None}
        assert found.color is not None
        kept = (3_712.0, 11_930.0, 174_336.0, 9_010.0)
        assert tuple(value.total for value in found.color.values) == kept
        assert found.all.split is not None
        assert found.all.split[0] == kept
        assert found.all.values == (198_988.0,)

    def test_on_a_ratio(self, service: RowsService, worked: Record) -> None:
        found = _rows(service, "t=all&by=psession&c=@rows,lt,0.5,r:per_call")

        assert set(_by_key(found)) == {worked.work.id, None}
        assert _round(found.all.values) == (1.9,)

    def test_a_row_with_no_value_of_its_measure_fails_it(
        self, service: RowsService
    ) -> None:
        found = _rows(service, "t=all&by=model&c=@rows,ge,0,turns.count")

        assert found.rows == ()
        assert found.all.values == (None,)
        assert found.total_rows == 0

    def test_one_no_row_passes_keeps_none_and_reads_nothing_again(
        self, service: RowsService, session: DbSession
    ) -> None:
        with sent(session) as statements:
            found = _rows(service, "t=all&c=@rows,gt,100,cost.sum")

        read = statements[statements.index("SET TRANSACTION READ ONLY") :]
        assert found.rows == ()
        assert found.all.values == (None,)
        assert len([one for one in read if one.startswith("SELECT")]) == 1

    def test_a_color_splits_the_rows_kept_alone(
        self, service: RowsService, worked: Record
    ) -> None:
        found = _rows(
            service, "t=all&by=conversation&col=model&c=@rows,gt,0.5,cost.sum"
        )

        assert found.color is not None
        assert [round(value.total or 0, 6) for value in found.color.values] == [
            1.75,
            0.75,
        ]
        assert found.all.split is not None
        assert _round(found.all.split[0] or ()) == (1.75, 0.75)

    def test_one_that_marks_keeps_every_row_and_marks_those_that_pass(
        self, service: RowsService, worked: Record
    ) -> None:
        found = _rows(service, "t=all&by=psession&c=~@rows,gt,0.5,cost.sum")

        rows = _by_key(found)
        assert set(rows) == {worked.work.id, worked.chat.id, None}
        assert {key: row.marked for key, row in rows.items()} == {
            worked.work.id: True,
            worked.chat.id: True,
            None: False,
        }
        assert _round(found.all.values) == (2.65,)
        assert found.all.marks is None


@pytest.mark.usefixtures("worked")
class TestEachItem:
    def test_on_its_facts_own_rows_the_rows_that_pass(
        self, service: RowsService, worked: Record
    ) -> None:
        found = _rows(service, "t=all&by=psession&c=@items,gt,0.4,cost.sum")

        assert {key: _round(row.values) for key, row in _by_key(found).items()} == {
            worked.work.id: (1.5,),
            worked.chat.id: (0.75,),
        }
        assert _round(found.all.values) == (2.25,)

    def test_negated_the_rows_that_fail(
        self, service: RowsService, worked: Record
    ) -> None:
        found = _rows(service, "t=all&by=psession&c=!@items,gt,0.4,cost.sum")

        assert {key: _round(row.values) for key, row in _by_key(found).items()} == {
            worked.work.id: (0.35,),
            None: (0.05,),
        }

    def test_on_a_part_the_items_whose_figure_passes(
        self, service: RowsService, worked: Record
    ) -> None:
        found = _rows(
            service, "t=all&by=conversation&c=@items,gt,1,cost.sum.conversation"
        )

        assert set(_by_key(found)) == {worked.thread.id}
        assert _round(found.all.values) == (1.75,)

    def test_an_items_figure_is_over_all_its_rows_not_the_windows(
        self, service: RowsService, worked: Record
    ) -> None:
        found = _rows(
            service,
            "t=c,2026-11-12T00%3A00,2026-11-12T11%3A00&by=project"
            "&c=@items,gt,2,cost.sum.project",
        )

        assert {key: _round(row.values) for key, row in _by_key(found).items()} == {
            worked.project.id: (1.85,)
        }

    def test_its_own_filters_keep_the_items_rows(
        self, service: RowsService, worked: Record
    ) -> None:
        found = _rows(
            service, "t=all&by=psession&c=@items,gt,1,cost.sum.psession(!miss=1)"
        )

        assert set(_by_key(found)) == set()
        kept = _rows(
            service, "t=all&by=psession&c=@items,gt,0.8,cost.sum.psession(!miss=1)"
        )
        assert set(_by_key(kept)) == {worked.work.id}

    def test_on_a_fact_that_lacks_its_part_through_its_conversations(
        self, service: RowsService, worked: Record
    ) -> None:
        own = _rows(service, "t=all&by=psession&m=turns.count&c=@items,gt,0.6,cost.sum")
        part = _rows(
            service, "t=all&by=psession&m=turns.count&c=@items,gt,1,cost.sum.psession"
        )

        assert {key: row.values for key, row in _by_key(own).items()} == {
            worked.work.id: (1,)
        }
        assert {key: row.values for key, row in _by_key(part).items()} == {
            worked.work.id: (1,)
        }


@pytest.mark.usefixtures("worked")
class TestMarks:
    def test_a_marked_chip_marks_the_rows_that_hold_what_it_names(
        self, service: RowsService, worked: Record
    ) -> None:
        found = _rows(
            service,
            "t=all&by=psession&m=cost.sum&m=calls.count&m=cost.median&c=~miss:1",
        )

        rows = _by_key(found)
        assert set(rows) == {worked.work.id, worked.chat.id, None}
        assert {key: row.marked for key, row in rows.items()} == {
            worked.work.id: True,
            worked.chat.id: False,
            None: False,
        }
        assert rows[worked.work.id].marks == (1.0, 1.0, None)
        assert rows[worked.chat.id].marks == (0.0, 0.0, None)
        assert _round(rows[worked.work.id].values) == (1.85, 4, 0.375)
        assert found.all.marks == (1.0, 1.0, None)

    def test_negated_the_rows_it_does_not_name(
        self, service: RowsService, worked: Record
    ) -> None:
        found = _rows(service, "t=all&by=psession&c=~!miss:1")

        rows = _by_key(found)
        assert all(row.marked for row in rows.values())
        assert {key: _round(row.marks or ()) for key, row in rows.items()} == {
            worked.work.id: (0.85,),
            worked.chat.id: (0.75,),
            None: (0.05,),
        }
        assert _round(found.all.marks or ()) == (1.65,)

    def test_on_each_item(self, service: RowsService, worked: Record) -> None:
        found = _rows(service, "t=all&by=psession&c=~@items,gt,0.4,cost.sum")

        rows = _by_key(found)
        assert {key: _round(row.marks or ()) for key, row in rows.items()} == {
            worked.work.id: (1.5,),
            worked.chat.id: (0.75,),
            None: (0.0,),
        }
        assert not rows[None].marked

    def test_a_ratio_and_a_measure_over_items_have_no_part(
        self, service: RowsService, worked: Record
    ) -> None:
        found = _rows(
            service,
            "t=all&by=psession&m=r:per_call&m=cost.sum.conversation"
            "&m=calls.count.conversation&c=~miss:1",
        )

        assert _by_key(found)[worked.work.id].marks == (None, 1.0, None)

    def test_a_row_is_marked_where_every_mark_holds(self, service: RowsService) -> None:
        found = _rows(service, "t=all&by=psession&c=~miss:1&c=~@rows,lt,1,cost.sum")

        assert not any(row.marked for row in found.rows)
        assert found.all.marks == (0.0,)

    def test_under_a_threshold_the_all_rows_part_is_the_rows_kept(
        self, service: RowsService, worked: Record
    ) -> None:
        found = _rows(service, "t=all&by=psession&c=~!miss:1&c=@rows,gt,0.5,cost.sum")

        assert set(_by_key(found)) == {worked.work.id, worked.chat.id}
        assert _round(found.all.marks or ()) == (1.6,)
        assert _round(found.all.values) == (2.6,)


@pytest.fixture
def spread(session: DbSession, worked: Record) -> None:
    """Five more Calls of the work item's thread, each of a cent, so that by
    the Call the third of the thread's first Calls, of $1.00, is the one
    outlier among eleven."""
    session.execute(
        text(
            """
            INSERT INTO calls (transcript_id, message_id, position, completed_at,
                model_code, input_tokens, cache_write_5m_tokens,
                cache_write_1h_tokens, cache_read_tokens, output_tokens, cost)
            SELECT :thread, 'msg_spread_' || n, 100 + n,
                :at + make_interval(secs => n), :model, 1, 0, 0, 0, 1, 0.01
            FROM generate_series(1, 5) AS n
            """
        ),
        {"thread": worked.thread.id, "at": STARTED, "model": OPUS},
    )


@pytest.mark.usefixtures("spread")
class TestOutlierRows:
    def test_the_chip_keeps_the_rows_whose_first_measure_is_an_outlier(
        self, service: RowsService, worked: Record
    ) -> None:
        found = _rows(service, "t=all&by=call&m=cost.sum&m=calls.count&c=@outliers")

        assert [row.key for row in found.rows] == [worked.calls[2].id]
        assert found.all.values == (1.0, 1)

    def test_marked_it_keeps_every_row_and_marks_the_outliers(
        self, service: RowsService, worked: Record
    ) -> None:
        found = _rows(service, "t=all&by=call&c=~@outliers")

        assert found.total_rows == 11
        assert [row.key for row in found.rows if row.marked] == [worked.calls[2].id]

    def test_its_outliers_are_judged_before_a_threshold_drops_a_row(
        self, service: RowsService, worked: Record
    ) -> None:
        found = _rows(service, "t=all&by=call&c=~@outliers&c=@rows,gt,0.2,cost.sum")

        assert found.total_rows == 4
        assert [row.key for row in found.rows if row.marked] == [worked.calls[2].id]

    def test_as_a_quick_filter(self, service: RowsService, worked: Record) -> None:
        found = _rows(service, "t=all&by=call&b=outliers")

        assert [row.key for row in found.rows] == [worked.calls[2].id]


@pytest.mark.usefixtures("worked")
class TestQuickFilters:
    def test_one_that_is_on_filters_as_its_row_says(
        self, service: RowsService, worked: Record
    ) -> None:
        found = _rows(service, "t=all&by=psession&b=misses")

        assert {key: _round(row.values) for key, row in _by_key(found).items()} == {
            worked.work.id: (1.0,)
        }

    def test_one_that_marks_marks(
        self, service: RowsService, session: DbSession, worked: Record
    ) -> None:
        session.add(
            models.QuickFilter(
                code="marked_misses",
                label="Marked misses",
                condition="miss:1",
                marks=True,
                saved_at=NOW,
            )
        )
        session.flush()

        found = _rows(service, "t=all&by=psession&b=marked_misses")

        rows = _by_key(found)
        assert set(rows) == {worked.work.id, worked.chat.id, None}
        assert [key for key, row in rows.items() if row.marked] == [worked.work.id]

    def test_those_on_together_each_keep_their_rows(self, service: RowsService) -> None:
        found = _rows(service, "t=all&by=psession&b=misses,expensive")

        assert found.rows == ()


@pytest.fixture
def standing(monkeypatch: pytest.MonkeyPatch) -> None:
    """The catalogue with the computed cost standing for Pilot's reported
    cost under a By its Turns have not."""
    monkeypatch.setattr(
        assembly,
        "FIGURES",
        tuple(
            replace(figure, stands_for="reported_cost")
            if figure.key == "cost"
            else figure
            for figure in assembly.FIGURES
        ),
    )


@pytest.mark.usefixtures("worked", "standing")
class TestStandIn:
    def test_a_refused_measure_carries_its_stand_ins_values(
        self, service: RowsService
    ) -> None:
        found = _rows(service, "t=all&by=model&m=cost.sum&m=reported_cost.sum")

        stood = found.measures[1]
        assert stood.key == "reported_cost.sum"
        assert stood.label == "Pilot's reported cost"
        assert stood.refused == (
            "reported_cost is a figure of Pilot turns, which have no model"
        )
        assert stood.stand_in == StandIn("cost.sum", "Cost")
        assert stood.format == "usd"
        for line in (found.all, *found.rows):
            assert line.values[1] == line.values[0]

    def test_a_ratio_with_a_side_stood_in_for(self, service: RowsService) -> None:
        found = _rows(
            service, "t=all&by=model&m=r:Reported:reported_cost.sum/calls.count"
        )

        assert found.measures[0].stand_in == StandIn(
            "r:Reported:cost.sum/calls.count", "Reported"
        )
        assert _round(found.all.values) == (round(2.65 / 6, 6),)

    def test_none_stands_in_where_no_figure_stands_for_it(
        self, service: RowsService
    ) -> None:
        found = _rows(service, "t=all&by=model&m=turns.count")

        assert found.measures[0].stand_in is None
        assert found.all.values == (None,)


@pytest.fixture
def many(session: DbSession, worked: Record) -> None:
    """Five thousand more Calls of the work item's thread, written at once."""
    session.execute(
        text(
            """
            INSERT INTO calls (transcript_id, message_id, position, completed_at,
                model_code, input_tokens, cache_write_5m_tokens,
                cache_write_1h_tokens, cache_read_tokens, output_tokens, cost)
            SELECT :thread, 'msg_many_' || n, 100 + n,
                :at + make_interval(secs => n), :model, 1, 0, 0, 0, 1, n * 0.001
            FROM generate_series(1, 5000) AS n
            """
        ),
        {"thread": worked.thread.id, "at": STARTED, "model": OPUS},
    )


@pytest.mark.usefixtures("many")
class TestNarrowedToMany:
    def test_the_all_row_of_thousands_of_rows_kept_binds_them_once(
        self, service: RowsService, session: DbSession
    ) -> None:
        with sent(session) as statements:
            found = _rows(
                service,
                "t=all&by=call&m=cost.sum&m=cost.median&c=@rows,gt,0.5,cost.sum",
            )

        assert found.total_rows == 4_502
        assert _round(found.all.values) == (12_379.0, 2.7495)
        read = statements[statements.index("SET TRANSACTION READ ONLY") :]
        assert len([one for one in read if one.startswith("SELECT")]) == 3
        assert max(len(one) for one in read) < 10_000


@pytest.mark.usefixtures("worked")
class TestBounded:
    def test_its_statements_run_in_one_read_of_the_engines_bounds(
        self, service: RowsService, session: DbSession
    ) -> None:
        with sent(session) as statements:
            _rows(service, "t=all&m=cost.sum&m=cost.median.conversation")

        at = statements.index("SET TRANSACTION READ ONLY")
        ended = statements.index(
            next(one for one in statements[at:] if one.startswith("ROLLBACK"))
        )
        read = statements[at + 1 : ended]
        assert len(read) == 3
        assert all(one.startswith("SELECT") for one in read)
        assert re.search(
            r"WHERE projects\.id = ANY \(%\(param_\d+\)s::UUID\[\]\)$", read[-1]
        )

    @pytest.mark.usefixtures("many")
    def test_one_past_the_limit_on_temporary_files_is_refused(
        self, service: RowsService, session: DbSession
    ) -> None:
        session.execute(text("SET LOCAL work_mem = '64kB'"))
        session.execute(text("SET LOCAL temp_file_limit = '64kB'"))

        with pytest.raises(QueryRefusedException) as refused:
            _rows(service, "t=all&by=call&m=cost.median")

        assert refused.value.reason == "temp_file_limit"


@pytest.mark.usefixtures("worked")
class TestAWorkUnitKind:
    """By a Work Unit Kind of the invented labeller's, the Calls its units'
    Launches made and the units' own figures (F154.4)."""

    @pytest.fixture
    def units(self, session: DbSession, worked: Record) -> Labelled:
        return labelled(session, worked)

    def test_its_rows_hold_its_units_calls_and_their_figures(
        self, service: RowsService, units: Labelled
    ) -> None:
        found = _rows(
            service, "t=all&by=menu&m=cost.sum&m=planned_dishes.sum&m=units.count"
        )

        rows = _by_key(found)
        assert rows[units.menu.id].label == "Dinner"
        assert _round(rows[units.menu.id].values) == (1.85, 3, 2)
        assert _round(rows[None].values)[0] == 0.8
        assert rows[None].label == "(No Menu)"
        assert [measure.label for measure in found.measures][1] == "Planned dishes"

    def test_a_ratio_of_a_calls_figure_over_a_units_reads_per_unit(
        self, service: RowsService, units: Labelled
    ) -> None:
        found = _rows(service, "t=all&by=menu&m=r:per_dish:cost.sum/planned_dishes.sum")

        assert _round(_by_key(found)[units.menu.id].values) == (round(1.85 / 3, 6),)

    def test_a_units_figure_is_refused_by_a_part_no_unit_lies_in(
        self, service: RowsService, units: Labelled
    ) -> None:
        found = _rows(service, "t=all&by=project&m=cost.sum&m=planned_dishes.sum")

        assert found.measures[1].refused == (
            "planned_dishes is a figure of work units, which have no project"
        )

    def test_a_filter_on_a_calls_dimension_keeps_no_unit(
        self, service: RowsService, units: Labelled
    ) -> None:
        found = _rows(service, f"t=all&by=menu&m=cost.sum&m=units.count&c=model:{OPUS}")

        menu = _by_key(found)[units.menu.id]
        assert _round(menu.values)[0] == 1.85
        assert menu.values[1] is None

    def test_a_chip_on_each_items_cost_keeps_no_unit(
        self, service: RowsService, units: Labelled
    ) -> None:
        """A Work Unit row lies in no thread, so a chip on each item of a
        Call's figure keeps none, as a filter on a Call's dimension keeps
        none."""
        found = _rows(
            service, "t=all&by=menu&m=cost.sum&m=units.count&c=@items,gt,0,cost"
        )

        menu = _by_key(found)[units.menu.id]
        assert menu.values[0] is not None
        assert menu.values[1] is None
