"""The timing's parts (`tools/timing/parts.py`, F154.9): every part reads
on a day of the history over each of its ranges, its answer digested alike
read twice; a statement is explained where its read sends it, under the
settings the read set, and read for what went to disk, its widest row, its
union's, its workers and its sub-selects; and a timing reads its record at one instant,
keeping figures and digests alone."""

import json
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any

import pytest
from flask import Flask
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session as DbSession

from app.models.call import Call
from app.services.container import ServiceContainer
from tools.timing.history import _Writer, draw
from tools.timing.parts import (
    EACH_ITEM,
    LONG_MS,
    PARTS,
    RUNS,
    Part,
    Timing,
    digest,
    explaining,
    reading,
    timed_runs,
)


def _latest_day_with_work() -> date:
    """The latest day, yesterday or before, whose draw has a unit in a role
    that a collected session of Pilot's carried out: `Timing.words` reads
    the kind most often in a role, and a unit reaches the record only in
    the publication of the conversation that carried it out, which a
    session standing in has none of. The draw gives a Wednesday no session
    of Pilot's, some days none of Pilot's work, and some days only work
    standing in; such a session is also one of the inventory's
    conversations."""
    for back in range(1, 15):
        day = datetime.now(UTC).date() - timedelta(days=back)
        drawn = draw(day, 400)
        carried = {
            s.unit
            for s in drawn.scenario.sessions
            if s.unit is not None and s.name not in drawn.standing
        }
        if any(u.role is not None and u.name in carried for u in drawn.scenario.units):
            return day
    raise AssertionError(
        "no day of the last fortnight draws a unit in a role that a collected"
        " session of Pilot's carried out"
    )


YESTERDAY = _latest_day_with_work()


@pytest.fixture
def written(session: DbSession, container: ServiceContainer) -> str:
    """A day of the history ending on the latest day, yesterday or before,
    whose draw has a unit in a role that a collected session of Pilot's
    carried out, with the each-item quick filter; the transcript with the
    most Calls."""
    _Writer(container, session).write(draw(YESTERDAY, 400))
    container.dashboard_store_service().add_quick_filter(
        "Costly conversations", EACH_ITEM, "cost", None
    )
    container.catalogue_service().drop()
    longest = session.scalars(
        select(Call.transcript_id)
        .group_by(Call.transcript_id)
        .order_by(func.count().desc())
        .limit(1)
    ).one()
    return str(longest)


@pytest.mark.parametrize("part", PARTS, ids=lambda part: part.key)
def test_every_part_reads_alike_twice_over_each_of_its_ranges(
    part: Part, written: str, app: Flask
) -> None:
    timing = Timing(app)
    timing.conversation_id = written
    for range_ in part.ranges:
        state = timing.state(part, range_)
        read = timing._reader(part, state if part.collector else timing.fixed(state))

        first = read()

        assert first
        assert digest(read()) == digest(first)


def test_the_labellers_words_are_read_from_the_records_vocabulary(
    written: str, app: Flask
) -> None:
    assert Timing(app).words == {
        "widest": "errand",
        "in_roles": "leg",
        "measure": "parts",
    }


def test_the_widest_kind_holds_others_and_sits_in_none_whatever_its_place(
    written: str, app: Flask, session: DbSession
) -> None:
    # The history lists errand first, so its place alone would pick it: the
    # kinds reversed, and a kind in no other holding none put first.
    session.execute(text("UPDATE work_unit_kinds SET position = 8 - position"))
    session.execute(
        text(
            "INSERT INTO work_unit_kinds (code, name, description, position) "
            "VALUES ('aside', 'Aside', 'A kind in no other, holding none', 1)"
        )
    )

    assert Timing(app).words["widest"] == "errand"


def test_the_inventory_is_read_under_the_collectors_bearer(
    written: str, app: Flask
) -> None:
    inventory = next(part for part in PARTS if part.key == "inventory")

    found = Timing(app)._reader(inventory, "")()

    assert found["transcripts"] and found["conversations"]


def test_the_parts_have_keys_of_their_own() -> None:
    keys = [part.key for part in PARTS]

    assert len(keys) == len(set(keys))


def test_a_part_whose_first_read_is_long_is_timed_once() -> None:
    assert timed_runs(LONG_MS) == RUNS
    assert timed_runs(LONG_MS + 1) == 1


@dataclass(frozen=True)
class _Count:
    label: str
    count: int


class TestDigest:
    def test_a_numbers_last_bits_leave_it_alike(self) -> None:
        assert digest({"values": [0.1 + 0.2]}) == digest({"values": [0.3]})

    def test_a_whole_number_is_alike_whatever_its_type(self) -> None:
        assert digest([5, 5.0, Decimal("5.000")]) == digest([5, 5, 5])

    def test_a_moved_figure_or_order_changes_it(self) -> None:
        assert digest({"values": [1.5, 2]}) != digest({"values": [1.6, 2]})
        assert digest({"values": [1.5, 2]}) != digest({"values": [2, 1.5]})

    def test_a_dataclass_is_read_by_its_fields(self) -> None:
        assert digest((_Count("a", 1),)) == digest([{"label": "a", "count": 1}])


class TestExplaining:
    def test_a_sort_past_the_memory_is_named_as_gone_to_disk(
        self, session: DbSession
    ) -> None:
        session.execute(select(func.set_config("work_mem", "64kB", True)))

        with explaining(session.get_bind()) as found:
            session.execute(
                text("SELECT g FROM generate_series(1, 20000) AS g ORDER BY g DESC")
            )

        assert len(found) == 1
        assert found[0].temp_blocks > 0
        assert [spill.split(",")[0] for spill in found[0].spills] == ["Sort to disk"]

    def test_a_statement_in_memory_names_none(self, session: DbSession) -> None:
        with explaining(session.get_bind()) as found:
            session.execute(
                text("SELECT g FROM generate_series(1, :n) AS g ORDER BY g"),
                {"n": 50},
            )

        assert (found[0].temp_blocks, found[0].spills) == (0, [])

    def test_it_plans_a_statement_under_the_settings_its_read_set(
        self, session: DbSession
    ) -> None:
        session.execute(text("SET LOCAL max_parallel_workers_per_gather = 0"))

        with explaining(session.get_bind()) as found:
            session.execute(text("SELECT count(*) FROM generate_series(1, 10)"))

        assert found[0].settings["max_parallel_workers_per_gather"] == "0"

    def test_the_workers_a_gather_planned_are_read(self, session: DbSession) -> None:
        session.execute(text("SET LOCAL debug_parallel_query = on"))

        with explaining(session.get_bind()) as found:
            session.execute(text("SELECT count(*) FROM generate_series(1, 10)"))

        assert found[0].workers_planned == 1

    def test_a_correlated_sub_select_is_read_with_a_loop_a_row(
        self, session: DbSession
    ) -> None:
        with explaining(session.get_bind()) as found:
            session.execute(
                text(
                    "SELECT g, (SELECT count(*) FROM generate_series(1, g)) "
                    "FROM generate_series(1, 10) AS g"
                )
            )

        assert found[0].subplans == [10]

    def test_the_widest_row_is_read_with_its_node(self, session: DbSession) -> None:
        with explaining(session.get_bind()) as found:
            session.execute(
                text(
                    "SELECT g::bigint AS a, g::bigint AS b FROM generate_series(1, 10) AS g"
                )
            )

        assert (found[0].width, found[0].widest) == (16, "Function Scan")

    def test_a_unions_width_is_read_from_its_append(self, session: DbSession) -> None:
        with explaining(session.get_bind()) as found:
            session.execute(
                text(
                    "SELECT g::bigint FROM generate_series(1, 10) AS g "
                    "UNION ALL SELECT g::bigint FROM generate_series(1, 10) AS g"
                )
            )

        assert found[0].union_width == 8

    def test_a_statement_with_no_union_reads_a_union_width_of_none(
        self, session: DbSession
    ) -> None:
        with explaining(session.get_bind()) as found:
            session.execute(text("SELECT g FROM generate_series(1, 10) AS g"))

        assert found[0].union_width == 0

    def test_a_string_literal_is_blanked_in_its_head(self, session: DbSession) -> None:
        with explaining(session.get_bind()) as found:
            session.execute(text("SELECT 'a name of the record''s' AS name"))

        assert found[0].head == "SELECT '…' AS name"

    def test_a_quoted_identifier_is_blanked_in_its_head(
        self, session: DbSession
    ) -> None:
        with explaining(session.get_bind()) as found:
            session.execute(
                text(
                    """SELECT "version_plugin:a's".v, 'say "hi"' AS said """
                    """FROM (SELECT 1 AS v) AS "version_plugin:a's\""""
                )
            )

        assert found[0].head == (
            """SELECT "…".v, '…' AS said FROM (SELECT 1 AS v) AS "…\""""
        )

    def test_a_write_is_not_explained(self, session: DbSession) -> None:
        with explaining(session.get_bind()) as found:
            session.execute(
                text(
                    "INSERT INTO environments (id, name, exempt) "
                    "VALUES ('gone', 'gone', false)"
                )
            )

        assert found == []
        assert (
            session.execute(
                text("SELECT count(*) FROM environments WHERE id = 'gone'")
            ).scalar_one()
            == 1
        )


def test_the_workers_of_every_gather_are_summed() -> None:
    plan: dict[str, Any] = {
        "Execution Time": 1.0,
        "Plan": {
            "Node Type": "Gather",
            "Plan Width": 8,
            "Workers Planned": 2,
            "Workers Launched": 1,
            "Plans": [
                {
                    "Node Type": "Gather Merge",
                    "Parent Relationship": "InitPlan",
                    "Plan Width": 8,
                    "Workers Planned": 2,
                    "Workers Launched": 2,
                }
            ],
        },
    }

    found = reading("SELECT 1", plan)

    assert (found.workers_planned, found.workers_launched, found.subplans) == (4, 3, [])


def test_a_unions_width_is_its_widest_appends_not_its_widest_halfs() -> None:
    plan: dict[str, Any] = {
        "Execution Time": 1.0,
        "Plan": {
            "Node Type": "Aggregate",
            "Plan Width": 40,
            "Plans": [
                {
                    "Node Type": "Append",
                    "Plan Width": 79,
                    "Plans": [
                        {"Node Type": "Hash Join", "Plan Width": 380},
                        {"Node Type": "Nested Loop", "Plan Width": 120},
                    ],
                },
                {"Node Type": "Merge Append", "Plan Width": 24},
            ],
        },
    }

    found = reading("SELECT 1", plan)

    assert (found.width, found.widest, found.union_width) == (380, "Hash Join", 79)


class TestTiming:
    def test_it_reads_the_record_at_its_last_call_keeping_figures_alone(
        self, written: str, app: Flask, session: DbSession
    ) -> None:
        found = Timing(app).run({"attributes", "calls"})

        last = session.scalars(select(func.max(Call.completed_at))).one()
        assert found["at"] == last.isoformat()
        assert [(p["key"], p["range"]) for p in found["parts"]] == [
            ("attributes", "all"),
            ("attributes", "lqw"),
            ("calls", "all"),
            ("calls", "lqw"),
        ]
        for part in found["parts"]:
            assert (part["error"], part["steady"], part["same"]) == (None, True, None)
            assert part["digest"] and part["statements"]
        assert {"work_mem", "max_parallel_workers_per_gather"} <= found[
            "settings"
        ].keys()
        assert written not in json.dumps(found, default=str)

    def test_a_timing_after_reads_at_the_one_before_and_compares_each_answer(
        self, written: str, app: Flask
    ) -> None:
        before = Timing(app).run({"rows"}, at=datetime(2026, 1, 5, tzinfo=UTC))
        before["parts"][1]["digest"] = "moved"
        before["thresholds"] = {"all": "1.00", "lqw": "2.00"}

        after = Timing(app).run({"rows", "threshold"}, before=before)

        assert (after["at"], after["thresholds"]) == (
            before["at"],
            before["thresholds"],
        )
        assert [p["same"] for p in after["parts"]] == [True, False, None, None]
        assert "gt,1.00" in after["parts"][2]["state"]
