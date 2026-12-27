"""A view's rows (F154.1, F154.3): a threshold on the By's rows and the
outlier rows' chip narrowing the rows and the All row (D5), a condition on
each item, the marks, the quick filters that are on, and a refused measure's
stand-in."""

import re
from dataclasses import replace

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session as DbSession

from app import models
from app.dashboard import assembly
from app.dashboard.rows import RowsService, StandIn
from app.exceptions import QueryRefusedException
from tests.dashboard.rows.support import NOW, _by_key, _round, _rows
from tests.support.dashboard import Labelled, Record, labelled, sent
from tests.support.transcripts import OPUS, STARTED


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
