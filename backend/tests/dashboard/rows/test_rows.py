"""A view's rows (F154.1, F154.3): each measure on every row of the By and on
the All row, with the split by the color, answered from the record at the
query under the engine's bounds (F154.5)."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from sqlalchemy.orm import Session as DbSession

from app.dashboard import rows as rows_module
from app.dashboard.rows import ByRow, ColorValue, RowsService
from app.dashboard.state import Sort
from app.dashboard.things import Baseline
from app.exceptions import StateRefusedException
from tests.dashboard.rows.support import _by_key, _round, _rows
from tests.support import transcripts
from tests.support.dashboard import Record, labelled
from tests.support.labels import COURSE, work_unit
from tests.support.transcripts import OPUS, STARTED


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
            ColorValue(worked.thread.id, "Work", 1.75),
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

    @pytest.mark.parametrize("asked", ["m=cost.median", "m=cost.sum&col=model"])
    def test_a_calls_row_says_its_conversation(
        self, service: RowsService, worked: Record, asked: str
    ) -> None:
        calls = _rows(service, f"t=all&by=call&{asked}").rows

        # The chat's Turn stands in for its Calls: no conversation to read.
        assert {row.key: row.conversation for row in calls} == {
            **{call.id: call.transcript_id for call in worked.calls},
            None: None,
        }

    def test_a_calls_row_of_its_events_says_its_conversation(
        self, service: RowsService, worked: Record
    ) -> None:
        calls = _rows(service, "t=all&by=call&m=events.count").rows

        assert {row.key: row.conversation for row in calls} == {
            call.id: worked.thread.id for call in worked.calls[:3]
        }

    def test_a_row_of_another_by_says_no_conversation(
        self, service: RowsService, worked: Record
    ) -> None:
        found = _by_key(_rows(service, "t=all&by=conversation"))

        assert worked.thread.id in found
        assert {row.conversation for row in found.values()} == {None}

    def test_a_conversation_has_one_name_whatever_rows_the_view_keeps(
        self, service: RowsService, session: DbSession, worked: Record
    ) -> None:
        """The first piece of work it carried out, in a view that keeps the
        rows of its second alone too, and as the color's value."""
        kitchen = labelled(session, worked)
        stew = work_unit(
            session, "kitchen|Dinner|Stew", COURSE, part_of=kitchen.menu, role="cook"
        )
        later = transcripts.launch(
            session,
            worked.thread,
            started_at=STARTED + timedelta(hours=3),
            session_id=worked.work.id,
            work_unit_id=stew.id,
        )
        cooked = transcripts.call(
            session,
            worked.thread,
            4,
            launch_id=later.id,
            completed_at=STARTED + timedelta(hours=3, minutes=1),
            cost=Decimal("0.20"),
        )
        among = f"t=all&c=course:{stew.id}"

        whole = _by_key(_rows(service, "t=all&by=conversation"))
        kept = _by_key(_rows(service, f"{among}&by=conversation"))
        calls = _rows(service, f"{among}&by=call&col=conversation")

        assert whole[worked.thread.id].label == "Soup · Dinner"
        assert whole[worked.sub_agent.id].label == "Explore"
        assert whole[worked.loose.id].label == "Main thread"
        assert whole[None].label == "(No transcript)"
        assert {key: row.label for key, row in kept.items()} == {
            worked.thread.id: "Soup · Dinner"
        }
        assert [row.key for row in calls.rows] == [cooked.id]
        assert calls.color is not None
        assert [value.label for value in calls.color.values] == ["Soup · Dinner"]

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

    def test_a_row_holding_the_focus_stands_first_whatever_the_sort(
        self, service: RowsService, worked: Record, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(rows_module, "ROWS", 2)
        focus = f"&f=psession:{worked.chat.id}"

        by_cost = _rows(service, f"t=all&by=psession{focus}")
        by_label = _rows(service, f"t=all&by=psession&o=desc,label{focus}")

        for found in (by_cost, by_label):
            assert [(row.key, row.focus) for row in found.rows] == [
                (worked.chat.id, True),
                (worked.work.id, False),
            ]
        assert by_label.sort == Sort("desc", "label")

    def test_where_every_row_holds_the_focus_none_is_marked_and_the_median_is_theirs(
        self, service: RowsService, worked: Record
    ) -> None:
        drilled = (
            f"t=all&by=model&m=cost.sum&m=calls.count&dr=psession:{worked.work.id}"
        )

        focused = _rows(service, f"{drilled}&f=psession:{worked.work.id}")
        without = _rows(service, drilled)

        assert [row.focus for row in focused.rows] == [False] * len(focused.rows)
        assert focused.rows == without.rows
        assert focused.measures == without.measures
        assert focused.measures[0].baseline is not None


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
class TestWhatARowOpens:
    """The By a click on each row moves to (`opens`), on the rows the view's
    presentation leaves the By's."""

    @pytest.mark.parametrize("shown", ["p=rows", "p=table", "p=time,qweek"])
    def test_a_parts_rows_open_the_level_below_whatever_draws_them(
        self, service: RowsService, worked: Record, shown: str
    ) -> None:
        found = _rows(service, f"t=all&by=project&{shown}")

        assert {row.key: row.next for row in found.rows} == {
            worked.project.id: "psession",
            None: "sitting",
        }

    def test_a_projects_the_widest_kind_where_it_holds_one(
        self, service: RowsService, session: DbSession, worked: Record
    ) -> None:
        labelled(session, worked)

        found = _rows(service, "t=all&by=project")

        assert _by_key(found)[worked.project.id].next == "menu"

    def test_an_attributes_rows_open_the_level_under_the_drill(
        self, service: RowsService, worked: Record
    ) -> None:
        top = _rows(service, "t=all&by=model")
        under = _rows(service, f"t=all&by=model&dr=project:{worked.project.id}@project")
        named = _rows(service, "t=all&by=work_type")

        assert {row.next for row in top.rows} == {"project"}
        assert {row.next for row in under.rows} == {"psession"}
        assert {row.next for row in named.rows} == {"psession"}

    def test_a_calls_row_opens_none(self, service: RowsService) -> None:
        assert {row.next for row in _rows(service, "t=all&by=call").rows} == {None}
