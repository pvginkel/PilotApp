"""The timing's tables (F154.9), from the parts' results on two records,
each timed before and after a change to the engine's statements.

    uv run python -m tools.timing.report \\
        results/production/before.json results/production/after.json \\
        results/3000000/before.json results/3000000/after.json \\
        --copy results/production/copy.json

The smaller record first, and each record's timing before its timing after,
the two read at one instant (`parts.py --before`). Each part's time on both
records before and after, whether its answer after is the one before, the
size at which it passes two seconds before and after, and the statements
that went to disk at the larger record after; each record's plans before and
after, read for the widest union a statement handed on, the parallel workers
and the loops of a sub-select; each record's size on disk against
production's 10 Gi volume, the smaller one's production's own where `--copy`
gives the figures read from production at its copy, which a restore writes
dense; the burst, where the timings read one (a timing of some parts alone,
`--only`, reads none); and one walk, what the walk's event has one page read
again: the rows of the view in view and the quick filters' counts, summed,
against the walk's 30 s, and an open filter's pane's values beside them,
where the timing timed them. A table with no row is not printed. A part
passes two seconds where the line through its two times, taken as growing in
step with the Calls, reaches it: "beyond" where it grows by less than it
would need to within ten times the larger size, "—" where it does not grow.
"""

import argparse
import json
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from tools.timing.parts import UNIONS

BOUND_MS = 2_000.0
"""API-2's two seconds."""

VOLUME = 10 * 1024**3
"""Production's volume, 10 Gi, which every database of the cluster shares."""

WALK_MS = 30_000.0
"""The collector's walk, every 30 s on both stages
(`COLLECTOR_WALK_INTERVAL_SECONDS`)."""

VIEWS = ("rows", "projects", "work_types", "medians", "threshold", "each_item")
"""The parts that are a view's rows, each what the view in view reads again
at a walk beside the quick filters' counts."""

COUNTS = "quick_filters"
"""The quick filters' counts, which a walk reads again with every view."""

PANES = ("values_call", "values_conversation")
"""A filter's pane's values, which a walk reads again while the pane is open."""

WHEN = ("before", "after", "before", "after")
"""What each of the four timings is, in the order they are given."""


def passes(small: tuple[int, float], large: tuple[int, float]) -> str:
    """The Calls at which a part's time passes `BOUND_MS`, on the line
    through its times at two sizes."""
    (n1, t1), (n2, t2) = small, large
    if t1 > BOUND_MS:
        return f"below {n1:,}"
    if t2 > BOUND_MS:
        return f"{round(n1 + (BOUND_MS - t1) * (n2 - n1) / (t2 - t1), -4):,.0f}"
    if t2 <= t1:
        return "—"
    at = n1 + (BOUND_MS - t1) * (n2 - n1) / (t2 - t1)
    return "beyond" if at > 10 * n2 else f"{round(at, -5):,.0f}"


def _calls(found: dict[str, Any]) -> int:
    return int(found["record"]["rows"]["calls"])


def _timed(found: dict[str, Any]) -> dict[tuple[str, str], dict[str, Any]]:
    return {(part["key"], part["range"]): part for part in found["parts"]}


def _heads(results: Sequence[dict[str, Any]], unit: str) -> str:
    return " | ".join(
        f"{_calls(r):,} {when}{unit}" for r, when in zip(results, WHEN, strict=True)
    )


def _ms(part: dict[str, Any] | None) -> str:
    if part is None:
        return ""
    if part["error"]:
        return "refused"
    return f"{part['ms']:,.0f}"


def _gib(size: int) -> str:
    return f"{size / 1024**3:.2f} GiB"


def record(
    results: Sequence[dict[str, Any]], copy: dict[str, Any] | None = None
) -> list[str]:
    """Each record's rows, its size on disk and a Call's bytes, the `calls`
    table's with its indexes; the first record's size and bytes
    production's own where `copy`, the figures read from production at its
    copy, is given."""
    head = "| | " + " | ".join(f"{_calls(r):,} calls" for r in results) + " |"
    lines = [head, "|---|" + "---:|" * len(results)]
    rows = results[0]["record"]["rows"]
    for table in rows:
        lines.append(
            f"| {table} | "
            + " | ".join(f"{r['record']['rows'][table]:,}" for r in results)
            + " |"
        )
    sizes, per_call = [], []
    for index, r in enumerate(results):
        if index == 0 and copy is not None:
            own = copy["production"]
            sizes.append((own["database_bytes"], ", production's own"))
            per_call.append(f"{own['bytes_per_call']:,}, production's own")
        else:
            sizes.append((r["record"]["database_bytes"], ""))
            calls_bytes = r["record"]["largest_tables"]["calls"]
            per_call.append(f"{round(calls_bytes / _calls(r)):,}")
    lines.append(
        "| On disk | "
        + " | ".join(
            f"{_gib(size)}, {size / VOLUME:.0%} of 10 Gi{whose}"
            for size, whose in sizes
        )
        + " |"
    )
    lines.append(
        "| A Call's bytes, `calls` with its indexes | " + " | ".join(per_call) + " |"
    )
    lines.append(
        "| Calls from | "
        + " | ".join(r["record"]["first_call"][:10] for r in results)
        + " |"
    )
    return lines


def _passing(n1: int, n2: int, small: dict[str, Any], large: dict[str, Any]) -> str:
    if small["error"] or large["error"]:
        return "refused"
    return passes((n1, small["ms"]), (n2, large["ms"]))


def answer(before: dict[str, Any] | None, after: dict[str, Any], calls: int) -> str:
    """Whether a part's answer after is the one before on a record of
    `calls`: none to compare where either timing was refused it."""
    if after["error"]:
        return f"refused at {calls:,}"
    if before is None or before["error"]:
        return f"none before at {calls:,}"
    return "same" if after["same"] else f"moved at {calls:,}"


def parts(results: Sequence[dict[str, Any]]) -> list[str]:
    n1, n2 = _calls(results[0]), _calls(results[2])
    found = [_timed(r) for r in results]
    lines = [
        f"| Part | Range | {_heads(results, ', ms')} | Answer after | "
        f"Passes 2 s at, before → after | Slowest statement after at {n2:,}, ms | "
        f"Gone to disk after at {n2:,} |",
        "|---|---|---:|---:|---:|---:|---|---|---:|---|",
    ]
    for key, range_ in found[3]:
        small_before, large_before = (found[i].get((key, range_)) for i in (0, 2))
        small_after, large_after = (found[i][(key, range_)] for i in (1, 3))
        timed = [small_before, small_after, large_before, large_after]
        compared = [
            answer(small_before, small_after, n1),
            answer(large_before, large_after, n2),
        ]
        was = (
            _passing(n1, n2, small_before, large_before)
            if small_before and large_before
            else ""
        )
        crossing = f"{was} → {_passing(n1, n2, small_after, large_after)}"
        if large_after["error"]:
            slowest, gone = "refused", "refused"
        else:
            slowest = (
                f"{max((s['ms'] for s in large_after['statements']), default=0):,.0f}"
            )
            gone = "; ".join(
                sorted(
                    {
                        s.split(",")[0]
                        for st in large_after["statements"]
                        for s in st["spills"]
                    }
                )
            )
        lines.append(
            f"| {large_after['label']} | {range_} | "
            + " | ".join(_ms(one) for one in timed)
            + f" | {'; '.join(c for c in compared if c != 'same') or 'same'} | "
            f"{crossing} | {slowest} | {gone or 'none'} |"
        )
    return lines


def _union(statements: Sequence[dict[str, Any]]) -> str:
    """The widest union the statements handed on, "—" where they hold none:
    their `union_width`, or, in a timing that kept none, the width of each
    statement's widest node that is a union, "not kept" where none is."""
    if all("union_width" in s for s in statements):
        widest = max((s["union_width"] for s in statements), default=0)
        return f"{widest:,}" if widest else "—"
    found = [s["width"] for s in statements if s["widest"] in UNIONS]
    return f"{max(found):,}" if found else "not kept"


def _read(part: dict[str, Any] | None) -> tuple[str, str, str]:
    """A part's widest union, its workers planned and launched, and the most
    loops of any sub-select, over its statements."""
    if part is None:
        return "", "", ""
    if part["error"]:
        return "refused", "refused", "refused"
    statements = part["statements"]
    planned = sum(s["workers_planned"] for s in statements)
    launched = sum(s["workers_launched"] for s in statements)
    loops = max((max(s["subplans"], default=0) for s in statements), default=0)
    return (
        _union(statements),
        f"{planned}, {launched}",
        f"{loops:,}" if loops else "—",
    )


def plans(before: dict[str, Any], after: dict[str, Any]) -> list[str]:
    """A record's plans before and after, part by part: the widest union a
    statement handed on, the workers its gathers planned and launched, and
    the most loops a sub-select ran."""
    first, second = _timed(before), _timed(after)
    lines = [
        "| Part | Range | Widest union, bytes, before → after | "
        "Workers planned, launched, before → after | "
        "Most loops of a sub-select, before → after |",
        "|---|---|---|---|---|",
    ]
    for key, range_ in second:
        was, now = _read(first.get((key, range_))), _read(second[(key, range_)])
        lines.append(
            f"| {second[(key, range_)]['label']} | {range_} | "
            + " | ".join(
                f"{one} → {other}" for one, other in zip(was, now, strict=True)
            )
            + " |"
        )
    return lines


def burst(results: Sequence[dict[str, Any]]) -> list[str]:
    if not all(r["burst"] for r in results):
        return []
    lines = [f"| At once | {_heads(results, ', ms')} |"]
    lines.append("|---:|" + "---|" * len(results))
    for index, one in enumerate(results[0]["burst"]):
        cells = []
        for r in results:
            reads = r["burst"][index]["reads_ms"]
            cells.append(
                f"each {min(reads):,.0f} to {max(reads):,.0f}, all {r['burst'][index]['wall_ms']:,.0f}"
            )
        lines.append(f"| {one['at_once']} | " + " | ".join(cells) + " |")
    return lines


def _summed(rows: dict[str, Any], counts: dict[str, Any]) -> str:
    """A view's rows and the counts, summed, with the sum's share of the
    walk's 30 s; a sum with a refused part reads refused, with no share."""
    if rows["error"] or counts["error"]:
        return f"{_ms(rows)} + {_ms(counts)} = refused"
    ms = [round(rows["ms"]), round(counts["ms"])]
    return f"{ms[0]:,} + {ms[1]:,} = {sum(ms):,}, {sum(ms) / WALK_MS:.0%}"


def walk(results: Sequence[dict[str, Any]]) -> list[str]:
    """One walk for one page, in each timing: each view's rows and the quick
    filters' counts over the same range, each to the millisecond, their sum,
    and the sum's share of the walk's 30 s; a refused part reads refused, as
    `parts` has it, and so does its sum. A view's rows timed without the
    counts have no row."""
    found = [_timed(r) for r in results]
    lines = [
        f"| The view | Range | {_heads(results, ': rows + counts, ms, of 30 s')} |",
        "|---|---|---|---|---|---|",
    ]
    for key, range_ in found[3]:
        if key not in VIEWS or (COUNTS, range_) not in found[3]:
            continue
        lines.append(
            f"| {found[3][(key, range_)]['label']} | {range_} | "
            + " | ".join(
                _summed(one[(key, range_)], one[(COUNTS, range_)]) for one in found
            )
            + " |"
        )
    return lines


def panes(results: Sequence[dict[str, Any]]) -> list[str]:
    """What an open filter's pane adds to one walk, in each timing: its
    values' time."""
    found = [_timed(r) for r in results]
    lines = [
        f"| An open filter's pane | Range | {_heads(results, ', ms')} |",
        "|---|---|---:|---:|---:|---:|",
    ]
    for key, range_ in found[3]:
        if key in PANES:
            lines.append(
                f"| {found[3][(key, range_)]['label']} | {range_} | "
                + " | ".join(_ms(one.get((key, range_))) for one in found)
                + " |"
            )
    return lines


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("small_before", type=Path)
    parser.add_argument("small_after", type=Path)
    parser.add_argument("large_before", type=Path)
    parser.add_argument("large_after", type=Path)
    parser.add_argument(
        "--copy",
        type=Path,
        help="the figures read from production at its copy (`production.py`), "
        "the smaller record's size on disk",
    )
    args = parser.parse_args(argv)
    results = [
        json.loads(path.read_text())
        for path in (
            args.small_before,
            args.small_after,
            args.large_before,
            args.large_after,
        )
    ]
    copy = json.loads(args.copy.read_text()) if args.copy else None
    for table in (
        record([results[1], results[3]], copy),
        parts(results),
        plans(results[0], results[1]),
        plans(results[2], results[3]),
        burst(results),
        walk(results),
        panes(results),
    ):
        if table[2:]:
            print("\n".join(table), end="\n\n")


if __name__ == "__main__":
    main()
