"""The timing's tables (`tools/timing/report.py`), from four timings, two
records each before and after: where a part's time passes two seconds, on
the line through its times at two sizes; whether its answer after is the one
before; each record's plans and its size on disk; one walk, a view's rows
and the quick filters' counts summed against the walk's 30 s; and what an
open filter's pane adds to it; a table with no row not printed."""

import json
from pathlib import Path
from typing import Any

import pytest

from tools.timing.report import (
    answer,
    burst,
    main,
    panes,
    parts,
    passes,
    plans,
    record,
    walk,
)


@pytest.mark.parametrize(
    ("small", "large", "found"),
    [
        pytest.param(
            (630_000, 500.0), (3_000_000, 1_500.0), "4,200,000", id="beyond the larger"
        ),
        pytest.param(
            (630_000, 1_000.0), (3_000_000, 3_000.0), "1,820,000", id="between the two"
        ),
        pytest.param(
            (630_000, 2_500.0),
            (3_000_000, 9_000.0),
            "below 630,000",
            id="past it already",
        ),
        pytest.param((630_000, 40.0), (3_000_000, 38.0), "—", id="not growing"),
        pytest.param(
            (630_000, 40.0), (3_000_000, 41.0), "beyond", id="growing too slowly"
        ),
    ],
)
def test_where_a_part_passes_two_seconds(
    small: tuple[int, float], large: tuple[int, float], found: str
) -> None:
    assert passes(small, large) == found


def _statement(**read: Any) -> dict[str, Any]:
    return {
        "ms": 10.0,
        "spills": [],
        "width": 40,
        "widest": "Sort",
        "workers_planned": 0,
        "workers_launched": 0,
        "subplans": [],
        **read,
    }


def _part(
    ms: float,
    error: str | None = None,
    same: bool | None = True,
    statements: list[dict[str, Any]] | None = None,
    key: str = "attributes",
    range_: str = "all",
) -> dict[str, Any]:
    return {
        "key": key,
        "label": key.capitalize(),
        "range": range_,
        "ms": ms,
        "error": error,
        "same": same,
        "statements": [] if statements is None else statements,
    }


def _four(
    *parts_: tuple[dict[str, Any], dict[str, Any], dict[str, Any], dict[str, Any]],
) -> list[dict[str, Any]]:
    """The four timings, the smaller record's before and after, then the
    larger's, each holding its part of every four given."""
    return [
        {
            "record": {"rows": {"calls": calls}},
            "parts": [one[index] for one in parts_],
        }
        for index, calls in enumerate((740_000, 740_000, 3_000_000, 3_000_000))
    ]


def test_a_refused_part_reads_refused_in_every_cell_it_has_no_figure_for() -> None:
    refused = "a statement needed more temporary disk"
    timings = _four(
        (
            _part(82_984.0, same=None),
            _part(13_567.0),
            _part(0, refused, same=None),
            _part(0, refused, same=None),
        )
    )

    assert parts(timings)[2] == (
        "| Attributes | all | 82,984 | 13,567 | refused | refused | "
        "refused at 3,000,000 | refused → refused | refused | refused |"
    )


def test_a_parts_answer_reads_same_moved_or_none_to_compare_on_each_record() -> None:
    timings = _four(
        (
            _part(1_000.0, key="rows", same=None),
            _part(500.0, key="rows"),
            _part(9_000.0, key="rows", same=None),
            _part(1_500.0, key="rows"),
        ),
        (
            _part(25_000.0, key="lanes", same=None),
            _part(12_000.0, key="lanes", same=False),
            _part(138_000.0, key="lanes", same=None),
            _part(89_000.0, key="lanes", same=False),
        ),
        (
            _part(83_000.0, same=None),
            _part(13_000.0),
            _part(0, "refused", same=None),
            _part(90_000.0, same=None),
        ),
    )

    cells = [line.split(" | ")[6] for line in parts(timings)[2:]]

    assert cells == [
        "same",
        "moved at 740,000; moved at 3,000,000",
        "none before at 3,000,000",
    ]


def test_a_part_new_after_has_no_answer_before_to_compare() -> None:
    after = _part(100.0, same=None)

    assert answer(None, after, 740_000) == "none before at 740,000"


def test_where_a_part_passes_two_seconds_is_read_before_and_after() -> None:
    timings = _four(
        (
            _part(1_000.0, key="rows"),
            _part(500.0, key="rows"),
            _part(3_000.0, key="rows"),
            _part(1_000.0, key="rows"),
        )
    )

    assert parts(timings)[2].split(" | ")[7] == "1,870,000 → 7,500,000"


def test_the_smaller_records_size_on_disk_is_productions_own_where_its_copy_says_it() -> (
    None
):
    timings = [
        {
            "record": {
                "rows": {"calls": calls},
                "database_bytes": 2**30,
                "largest_tables": {"calls": calls * 400},
                "first_call": "2026-01-09T07:44:17+00:00",
            }
        }
        for calls in (740_000, 3_000_000)
    ]
    copy = {"production": {"database_bytes": 2 * 2**30, "bytes_per_call": 994}}

    assert record(timings, copy)[-3:-1] == [
        "| On disk | 2.00 GiB, 20% of 10 Gi, production's own | 1.00 GiB, 10% of 10 Gi |",
        "| A Call's bytes, `calls` with its indexes | 994, production's own | 400 |",
    ]
    assert record(timings)[-3:-1] == [
        "| On disk | 1.00 GiB, 10% of 10 Gi | 1.00 GiB, 10% of 10 Gi |",
        "| A Call's bytes, `calls` with its indexes | 400 | 400 |",
    ]


def test_a_records_plans_read_its_widest_union_workers_and_sub_selects() -> None:
    before = {
        "parts": [
            _part(
                9_000.0,
                key="rows",
                statements=[
                    _statement(width=500, widest="Append", subplans=[2_399_477]),
                    _statement(),
                ],
            ),
            _part(
                4_000.0,
                key="strip",
                statements=[_statement(width=261, widest="Nested Loop")],
            ),
        ]
    }
    after = {
        "parts": [
            _part(
                1_600.0,
                key="rows",
                statements=[
                    _statement(union_width=71, workers_planned=2, workers_launched=2),
                    _statement(union_width=0),
                ],
            ),
            _part(
                400.0,
                key="strip",
                statements=[_statement(union_width=0, subplans=[1, 2])],
            ),
        ]
    }

    assert plans(before, after)[2:] == [
        "| Rows | all | 500 → 71 | 0, 0 → 2, 2 | 2,399,477 → — |",
        "| Strip | all | not kept → — | 0, 0 → 0, 0 | — → 2 |",
    ]


def test_a_timing_of_some_parts_alone_has_no_burst_table() -> None:
    timed = {"record": {"rows": {"calls": 740_000}}, "parts": [], "burst": []}

    assert burst([timed] * 4) == []


def _timed(
    calls: int, *parts_: tuple[str, str, float], refused: str | None = None
) -> dict[str, Any]:
    return {
        "record": {"rows": {"calls": calls}},
        "parts": [
            {
                "key": key,
                "label": key.capitalize(),
                "range": range_,
                "ms": ms,
                "error": refused if ms == 0 else None,
            }
            for key, range_, ms in parts_
        ],
    }


def test_one_walk_sums_each_views_rows_and_the_counts_over_its_range() -> None:
    timings = [
        _timed(
            calls,
            ("rows", "all", rows_all),
            ("quick_filters", "all", counts_all),
            ("rows", "lqw", rows_lqw),
            ("quick_filters", "lqw", counts_lqw),
            ("values_call", "all", values),
        )
        for calls, rows_all, counts_all, rows_lqw, counts_lqw, values in (
            (740_063, 1_612.9, 4_561.4, 128.0, 2_315.0, 2_318.0),
            (740_063, 464.0, 3_580.7, 77.8, 1_059.2, 1_502.8),
            (2_982_086, 9_336.0, 24_584.0, 441.0, 14_770.0, 11_102.0),
            (2_982_086, 1_673.0, 25_514.0, 130.0, 17_058.0, 16_565.0),
        )
    ]

    assert walk(timings)[2:] == [
        "| Rows | all | 1,613 + 4,561 = 6,174, 21% | 464 + 3,581 = 4,045, 13% | "
        "9,336 + 24,584 = 33,920, 113% | 1,673 + 25,514 = 27,187, 91% |",
        "| Rows | lqw | 128 + 2,315 = 2,443, 8% | 78 + 1,059 = 1,137, 4% | "
        "441 + 14,770 = 15,211, 51% | 130 + 17,058 = 17,188, 57% |",
    ]
    assert panes(timings)[2:] == [
        "| Values_call | all | 2,318 | 1,503 | 11,102 | 16,565 |"
    ]


def test_a_timing_that_timed_no_views_rows_prints_no_walk_and_no_pane(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    files = []
    for index, calls in enumerate((740_000, 740_000, 3_000_000, 3_000_000)):
        timed = _timed(calls, ("lanes", "all", 2_000.0))
        timed["record"].update(
            database_bytes=2**30,
            largest_tables={"calls": calls * 400},
            first_call="2026-09-18T00:00:00+00:00",
        )
        timed["parts"][0].update(statements=[], same=True)
        timed["burst"] = []
        file = tmp_path / f"{index}.json"
        file.write_text(json.dumps(timed))
        files.append(str(file))

    main(files)

    printed = capsys.readouterr().out
    assert "| Lanes | all |" in printed
    assert "The view" not in printed
    assert "An open filter's pane" not in printed
    assert "At once" not in printed


def test_a_views_rows_timed_without_the_counts_have_no_walk() -> None:
    timings = [
        _timed(calls, ("rows", "all", 464.0), ("values_call", "all", 1_503.0))
        for calls in (740_000, 740_000, 3_000_000, 3_000_000)
    ]

    assert walk(timings)[2:] == []


def test_one_walk_reads_a_refused_part_and_its_sum_as_refused() -> None:
    timings = [
        _timed(
            calls,
            ("rows", "all", rows),
            ("quick_filters", "all", counts),
            refused=refused,
        )
        for calls, rows, counts, refused in (
            (740_000, 1_890.9, 3_531.4, None),
            (740_000, 464.0, 3_580.7, None),
            (3_000_000, 9_106.0, 0, "canceling statement due to statement timeout"),
            (3_000_000, 1_673.0, 25_514.0, None),
        )
    ]

    assert walk(timings)[2:] == [
        "| Rows | all | 1,891 + 3,531 = 5,422, 18% | 464 + 3,581 = 4,045, 13% | "
        "9,106 + refused = refused | 1,673 + 25,514 = 27,187, 91% |",
    ]
