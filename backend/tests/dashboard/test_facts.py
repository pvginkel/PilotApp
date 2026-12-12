"""The facts Pilot's code declares, read from the record at the query
(F154.3; DB decision 79.42), and the joins their rows reach it through."""

from collections.abc import Generator, Iterator
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

import pytest
from flask import Flask
from sqlalchemy import Select, func, select
from sqlalchemy.orm import Session as DbSession

from app import models
from app.dashboard.catalogue import Catalogue
from app.dashboard.facts import (
    BY_SESSION,
    BY_THREAD,
    CALL,
    DETAIL,
    EVENT,
    FACTS,
    OCCURRENCES,
    TURN,
    WORK_UNIT,
    event_key,
    measure_join,
    own_joins,
    read_event_key,
    unit_join,
)
from app.dashboard.planner import Plan, Window, plan, series_plan
from app.dashboard.reading import read as reading
from app.dashboard.statements import happened, statements, thread_events
from app.extensions import db
from app.models import Environment, Project, QuotaWeek, User
from app.models.call import RECORDED_ELSEWHERE
from app.models.reference import StandaloneChatKind
from app.services.container import ServiceContainer
from app.services.quota_week_service import quota_weeks
from tests.support import transcripts
from tests.support.dashboard import (
    GAP,
    Record,
    catalogue,
    chat_run,
    labelled,
    read,
    record,
)
from tests.support.transcripts import OTHER, STARTED
from tests.support.turns import turn_at
from tests.support.working_on import Camp

_QUESTIONS = (
    "# Where do we pitch?\n\n```question id=Q1\n```\n\n```question id=Q2\n```\n"
)


@pytest.fixture
def held(
    session: DbSession, person: User, project: Project, project_session: models.Session
) -> Record:
    return record(session, person, project, project_session)


class TestCall:
    def test_one_row_is_a_call_or_a_turn_standing_in(
        self, session: DbSession, held: Record
    ) -> None:
        rows = read(
            session,
            catalogue(session),
            "call",
            lambda row: row["call_id"],
            lambda row: row["estimate"],
            lambda row: row["session_id"],
            lambda row: row["turn_seq"],
            by=lambda row: row["at"],
        )

        first, second, explored, third, stand_in, by_hand = rows
        assert [row[0] for row in rows] == [
            held.calls[0].id,
            held.calls[1].id,
            held.calls[3].id,
            held.calls[2].id,
            None,
            held.calls[4].id,
        ]
        assert [row[1] for row in rows] == [False, False, False, False, True, False]
        # A Call is its Launch's Session's and Turn's; a sub-agent's too.
        assert first[2:] == second[2:] == explored[2:] == (held.work.id, 1)
        assert stand_in[2:] == (held.chat.id, 1)
        assert by_hand[2:] == (None, None)

    def test_a_call_carries_its_place_in_its_file_and_a_stand_in_none(
        self, session: DbSession, held: Record
    ) -> None:
        source = CALL.source

        places = session.execute(
            select(source.c.call_id, source.c.position).order_by(source.c.at)
        ).all()

        assert [tuple(row) for row in places] == [
            (held.calls[0].id, 1),
            (held.calls[1].id, 2),
            (held.calls[3].id, 1),
            (held.calls[2].id, 3),
            (None, None),
            (held.calls[4].id, 1),
        ]

    def test_a_turn_whose_thread_is_collected_does_not_stand_in(
        self, session: DbSession, held: Record
    ) -> None:
        stand_ins = read(
            session,
            catalogue(session),
            "call",
            lambda row: row["session_id"],
            lambda row: row["estimate"],
        )

        assert (held.work.id, True) not in stand_ins
        assert (held.chat.id, True) in stand_ins

    def test_a_stand_in_carries_its_turns_cost_and_tokens(
        self, session: DbSession, held: Record
    ) -> None:
        source = CALL.source
        stand_in = session.execute(
            select(
                source.c.cost,
                source.c.input_tokens,
                source.c.cache_write_tokens,
                source.c.cache_read_tokens,
                source.c.output_tokens,
                source.c.context_tokens,
                source.c.transcript_id,
                source.c.model_code,
                source.c.at,
            ).where(source.c.estimate)
        ).one()

        assert tuple(stand_in) == (
            Decimal("0.75"),
            100,
            2_000,
            30_000,
            400,
            None,
            None,
            None,
            held.chat_turn.ended_at,
        )

    def test_a_turn_in_flight_stands_in_at_its_start_with_no_tokens(
        self, session: DbSession, held: Record
    ) -> None:
        held.chat_turn.ended_at = None
        held.chat_turn.cost = None
        session.execute(
            models.TokenCount.__table__.delete().where(
                models.TokenCount.turn_id == held.chat_turn.id
            )
        )
        session.flush()
        source = CALL.source

        stand_in = session.execute(
            select(source.c.at, source.c.cost, source.c.input_tokens).where(
                source.c.estimate
            )
        ).one()

        assert tuple(stand_in) == (held.chat_turn.started_at, None, 0)

    def test_a_call_carries_its_own_facts(
        self, session: DbSession, held: Record
    ) -> None:
        source = CALL.source
        second = session.execute(
            select(
                source.c.transcript_id,
                source.c.launch_id,
                source.c.model_code,
                source.c.stop_reason_code,
                source.c.rewind,
                source.c.cache_miss,
                source.c.past_ttl,
                source.c.waited_seconds,
                source.c.cache_write_tokens,
                source.c.context_tokens,
                source.c.cost,
                source.c.at,
            ).where(source.c.call_id == held.calls[1].id)
        ).one()

        assert tuple(second) == (
            held.thread.id,
            held.calls[1].launch_id,
            transcripts.OPUS,
            "max_tokens",
            True,
            False,
            True,
            30.0,
            3_310,
            1_204 + 3_310 + 48_112,
            Decimal("0.25"),
            held.calls[1].completed_at,
        )

    def test_a_call_with_no_caches_reads_no_rewind_miss_or_wait(
        self, session: DbSession, held: Record
    ) -> None:
        underived = transcripts.call(session, held.loose, 2)
        source = CALL.source

        flags = session.execute(
            select(source.c.rewind, source.c.cache_miss, source.c.past_ttl).where(
                source.c.call_id == underived.id
            )
        ).one()

        assert tuple(flags) == (False, False, False)


class _OnItsOwnDatabase:
    """A statement's plan, on a database of its own: the planner's pick of a
    join reads the tables' sizes, which the rows a test before rolled back on
    the worker's database leave grown."""

    @pytest.fixture
    def session(self, committed_app: Flask) -> Generator[DbSession]:
        """The test's session, on a clone of the run's template, rolled back
        at teardown."""
        with committed_app.app_context():
            engine = db.engine
        with DbSession(engine, expire_on_commit=False) as fresh:
            yield fresh


class TestCallPlan(_OnItsOwnDatabase):
    """The Call fact in a statement's plan."""

    def test_a_statement_carries_only_the_columns_it_reads(
        self, session: DbSession, held: Record
    ) -> None:
        """Both halves of the union take one type per column, so that the
        union merges into the statement around it: rows by project hand on a
        Call's or a stand-in's Session, thread and cost, not the fact whole."""
        explained = _explained(session, "t=all&by=project&m=cost.sum")

        assert CALL.source.name not in {node.get("Alias") for node in _nodes(explained)}
        (union,) = [node for node in _nodes(explained) if node["Node Type"] == "Append"]
        assert [len(half["Output"]) for half in union["Plans"]] == [3, 3]

    def test_a_stand_in_reads_its_own_turns_token_counts(
        self, session: DbSession, held: Record
    ) -> None:
        """By their key, a Turn's one row of each kind, never grouped from
        every Turn's, which a plan that loops over the stand-ins reads again
        for each."""
        explained = _explained(session, "t=all&by=project&m=tokens.sum")

        reads = [
            node
            for node in _nodes(explained)
            if node.get("Relation Name") == "token_counts"
        ]
        assert len(reads) == 4
        (union,) = [node for node in _nodes(explained) if node["Node Type"] == "Append"]
        assert not [node for node in _nodes(union) if node["Node Type"] == "Aggregate"]

    def test_a_scan_reading_tokens_reads_its_rows_across_the_workers(
        self, session: DbSession, held: Record
    ) -> None:
        """The stand-ins' token counts read by their key: a lateral sub-select
        is parallel-restricted, and keeps the whole statement on one
        process."""
        for setting in (
            "parallel_setup_cost = 0",
            "parallel_tuple_cost = 0",
            "min_parallel_table_scan_size = 0",
            "min_parallel_index_scan_size = 0",
        ):
            session.connection().exec_driver_sql(f"SET LOCAL {setting}")

        explained = _explained(session, "t=all&by=project&m=tokens.sum")

        (union,) = [node for node in _nodes(explained) if node["Node Type"] == "Append"]
        assert union["Parallel Aware"]

    def test_a_statement_reading_no_tokens_joins_no_token_counts(
        self, session: DbSession, held: Record
    ) -> None:
        explained = _explained(session, "t=all&by=project&m=cost.sum")

        assert "token_counts" not in {
            node.get("Relation Name") for node in _nodes(explained)
        }

    @pytest.mark.parametrize(
        "written",
        [
            "t=all&by=work_type&m=cost.sum",
            "t=all&by=source&m=turns.count",
            "t=all&by=project&m=events.count&col=work_type",
        ],
    )
    def test_a_rows_project_work_type_and_source_run_no_sub_select_a_row(
        self, session: DbSession, held: Record, written: str
    ) -> None:
        """They are read from a set of the Sessions and one of the threads,
        each a derived subquery the statement resolves once, never a CTE,
        which PostgreSQL stores and reads in one process."""
        nodes = list(_nodes(_explained(session, written)))

        assert not [
            node
            for node in nodes
            if node.get("Parent Relationship") in ("SubPlan", "InitPlan")
        ]
        assert not [node for node in nodes if node["Node Type"] == "CTE Scan"]
        assert [node.get("Alias") for node in nodes].count("by_session_s") == 1

    def test_a_read_bounded_in_time_reads_the_calls_by_their_completion(
        self, session: DbSession, held: Record
    ) -> None:
        """The window's bounds reach the scan of the Calls, which the index on
        their completion serves where it costs less than reading every
        Call."""
        session.connection().exec_driver_sql("SET LOCAL enable_seqscan = off")
        held_catalogue = catalogue(session)
        found = _found(held_catalogue, "t=all&by=project&m=cost.sum", _AN_HOUR)
        (statement,) = statements(found, held_catalogue)

        calls = [
            node
            for node in _nodes(_plan_of(session, statement.select))
            if node.get("Relation Name") == "calls"
        ]

        assert [node["Index Name"] for node in calls] == ["ix_calls_completed_at"]
        assert "completed_at >=" in calls[0]["Index Cond"]

    def test_a_rows_quota_week_is_found_by_where_the_week_starts(
        self, session: DbSession, held: Record
    ) -> None:
        """An equality on the week's start, which PostgreSQL joins by a hash
        or a merge, never each row tested against every week's bounds: with
        nested loops off, a join that is not an equality is still one."""
        session.connection().exec_driver_sql("SET LOCAL enable_nestloop = off")
        held_catalogue = catalogue(session)
        state = reading(
            "t=all&by=project&p=time,qweek&m=cost.sum", held_catalogue, ()
        ).state
        found = series_plan(
            state,
            held_catalogue,
            quota_weeks(session),
            datetime(2026, 11, 20, tzinfo=UTC),
        )
        (statement,) = statements(found, held_catalogue)

        joined = [
            node
            for node in _nodes(_plan_of(session, statement.select))
            if "width_bucket" in node.get("Hash Cond", "") + node.get("Merge Cond", "")
        ]

        assert len(joined) == 1
        assert "quota_week.starts_at" in joined[0].get(
            "Hash Cond", joined[0].get("Merge Cond")
        )


_AN_HOUR: Window = ((STARTED - timedelta(minutes=30), STARTED + timedelta(minutes=30)),)
"""A window around the record's Calls and its events."""


class TestEventPlan(_OnItsOwnDatabase):
    """The Event fact in a statement's plan: each kind's rows read only for
    what the statement reads, not every Call and Tool Call first."""

    def test_a_conversations_condition_reaches_each_kinds_rows(
        self, session: DbSession, held: Record
    ) -> None:
        held_catalogue = catalogue(session)
        read = thread_events(
            _found(held_catalogue, "t=all&by=conversation&m=cost.sum"),
            held_catalogue,
            held.thread.id,
        )

        kinds = _kinds(_plan_of(session, read.select))

        assert len(kinds) == 5
        assert [_bounded(kind, f"'{held.thread.id}'::uuid") for kind in kinds] == [
            True
        ] * 5

    def test_a_windows_condition_reaches_each_kinds_rows(
        self, session: DbSession, held: Record
    ) -> None:
        """A Call's own occurrences and a failed hook's by the Call's
        completion, each other kind by its own moment."""
        session.connection().exec_driver_sql("SET LOCAL TimeZone = 'UTC'")
        held_catalogue = catalogue(session)
        read = happened(
            _found(held_catalogue, "t=all&by=project&p=lanes&m=cost.sum", _AN_HOUR),
            held_catalogue,
        )
        ((start, _),) = _AN_HOUR
        assert start is not None

        kinds = _kinds(_plan_of(session, read.select))

        assert len(kinds) == 5
        assert [
            _bounded(kind, f"'{start:%Y-%m-%d %H:%M:%S}+00'") for kind in kinds
        ] == [True] * 5


def _kinds(explained: dict[str, Any]) -> list[dict[str, Any]]:
    """The branches of the Event fact's union, one a kind of source."""
    (union,) = [node for node in _nodes(explained) if node["Node Type"] == "Append"]
    return list(union["Plans"])


def _bounded(branch: dict[str, Any], value: str) -> bool:
    """Whether a scan of a table in `branch` reads only the rows a condition
    on `value` keeps."""
    return any(
        value in node.get(condition, "")
        for node in _nodes(branch)
        if "Relation Name" in node
        for condition in ("Index Cond", "Recheck Cond", "Filter")
    )


def _explained(session: DbSession, written: str) -> dict[str, Any]:
    """The plan of the one statement of a view's rows, as written."""
    held = catalogue(session)
    (statement,) = statements(_found(held, written), held)
    return _plan_of(session, statement.select)


def _found(held: Catalogue, written: str, window: Window = None) -> Plan:
    """The plan of the view as written, over `window` where one is given."""
    found = plan(
        reading(written, held, ()).state, held, (), datetime(2026, 11, 20, tzinfo=UTC)
    )
    return found if window is None else replace(found, window=window)


def _plan_of(session: DbSession, statement: Select[Any]) -> dict[str, Any]:
    """The plan of `statement`."""
    compiled = statement.compile(
        session.connection(), compile_kwargs={"render_postcompile": True}
    )
    explained: dict[str, Any] = (
        session.connection()
        .exec_driver_sql(
            f"EXPLAIN (VERBOSE, FORMAT JSON) {compiled.string}", compiled.params
        )
        .scalar_one()[0]["Plan"]
    )
    return explained


def _nodes(node: dict[str, Any]) -> Iterator[dict[str, Any]]:
    """`node` of a plan and every node under it."""
    yield node
    for child in node.get("Plans", ()):
        yield from _nodes(child)


class TestTurn:
    def test_one_row_is_a_turn(self, session: DbSession, held: Record) -> None:
        source = TURN.source
        rows = session.execute(
            select(
                source.c.turn_id,
                source.c.session_id,
                source.c.turn_seq,
                source.c.transcript_id,
                source.c.at,
                source.c.failed,
                source.c.reported_cost,
                source.c.seconds,
            ).order_by(source.c.at)
        ).all()

        assert [tuple(row) for row in rows] == [
            (
                held.work_turn.id,
                held.work.id,
                1,
                held.thread.id,
                held.work_turn.started_at,
                False,
                Decimal("2.50"),
                600.0,
            ),
            (
                held.chat_turn.id,
                held.chat.id,
                1,
                None,
                held.chat_turn.started_at,
                True,
                Decimal("0.75"),
                180.0,
            ),
        ]


class TestEvent:
    def test_the_occurrences_are_the_kinds_other_entities_record(self) -> None:
        assert tuple(kind.code for kind in OCCURRENCES) == RECORDED_ELSEWHERE

    def test_one_row_is_an_event_or_an_occurrence_another_entity_records(
        self, session: DbSession, held: Record
    ) -> None:
        source = EVENT.source
        rows = session.execute(
            select(
                source.c.kind_code, source.c.call_id, source.c.is_error, source.c.at
            ).order_by(source.c.kind_code)
        ).all()
        first, second, third = held.calls[:3]

        assert [tuple(row) for row in rows] == [
            ("api_error", first.id, True, STARTED + timedelta(seconds=90)),
            ("cache_miss", third.id, False, third.completed_at),
            ("compaction", third.id, False, STARTED + timedelta(minutes=8)),
            ("denied", second.id, False, second.completed_at),
            # A failed hook is held on the last Call of its Prompt's run.
            ("hook_error", third.id, True, third.completed_at),
            ("max_tokens", second.id, True, second.completed_at),
            ("model_fallback", second.id, True, second.completed_at),
            ("output_saved", first.id, False, STARTED + timedelta(minutes=2)),
            ("past_ttl", second.id, False, second.completed_at),
            ("rewind", second.id, False, second.completed_at),
        ]

    def test_a_stored_event_has_its_id_and_an_occurrence_none(
        self, session: DbSession, held: Record
    ) -> None:
        source = EVENT.source

        stored = session.scalars(
            select(source.c.kind_code).where(source.c.event_id.is_not(None))
        ).all()

        assert stored == ["api_error"]

    def test_a_refusal_is_an_occurrence(self, session: DbSession, held: Record) -> None:
        transcripts.reference(session, models.StopReason, "refusal")
        held.calls[0].stop_reason_code = "refusal"
        session.flush()
        source = EVENT.source

        refused = session.execute(
            select(source.c.call_id, source.c.is_error).where(
                source.c.kind_code == "refusal"
            )
        ).all()

        assert [tuple(row) for row in refused] == [(held.calls[0].id, True)]

    def test_an_event_carries_its_calls_facts(
        self, session: DbSession, held: Record
    ) -> None:
        source = EVENT.source

        error = session.execute(
            select(
                source.c.transcript_id,
                source.c.session_id,
                source.c.turn_seq,
                source.c.model_code,
                source.c.effort,
            ).where(source.c.kind_code == "api_error")
        ).one()

        assert tuple(error) == (
            held.thread.id,
            held.work.id,
            1,
            transcripts.OPUS,
            "high",
        )

    def test_each_carries_the_id_of_the_row_that_records_it(
        self, session: DbSession, held: Record
    ) -> None:
        source = EVENT.source
        first, second, third = held.calls[:3]
        tool_calls = {
            row.call_id: row.id for row in session.scalars(select(models.ToolCall))
        }
        event = session.scalar(select(models.Event.id))
        hook = session.scalar(select(models.HookRun.id))

        found = dict(
            session.execute(select(source.c.kind_code, source.c.source_id)).all()
        )

        assert found == {
            "api_error": event,
            "cache_miss": third.id,
            "compaction": third.id,
            "denied": tool_calls[second.id],
            "hook_error": hook,
            "max_tokens": second.id,
            "model_fallback": second.id,
            "output_saved": tool_calls[first.id],
            "past_ttl": second.id,
            "rewind": second.id,
        }

    def test_each_carries_its_detail_from_the_fact_behind_it(
        self, session: DbSession, held: Record
    ) -> None:
        source = EVENT.source
        details = [source.c[column] for column, _ in DETAIL]

        found = {
            row[0]: tuple(row[1:])
            for row in session.execute(select(source.c.kind_code, *details))
        }

        assert found == {
            "api_error": ("529", None, None, None, None, None, None),
            "cache_miss": (None,) * 7,
            "compaction": (None, None, None, None, None, "auto", None),
            "denied": (None, "Bash", None, "rule", None, None, None),
            "hook_error": (None, None, None, None, "signal_activity.sh", None, None),
            "max_tokens": (None,) * 7,
            "model_fallback": (None, None, None, None, None, None, transcripts.OPUS),
            "output_saved": (None, "Bash", 90_000, None, None, None, None),
            "past_ttl": (None,) * 7,
            "rewind": (None,) * 7,
        }

    def test_an_events_key_reads_back(self) -> None:
        assert read_event_key(event_key("cache_miss", 42)) == ("cache_miss", 42)
        assert [
            read_event_key(written)
            for written in ("cache_miss", "cache_miss:0", "Cache:1", "a:1:2", "a:x")
        ] == [None] * 5

    def test_a_hook_that_did_not_fail_is_no_event(
        self, session: DbSession, held: Record
    ) -> None:
        session.execute(models.HookRun.__table__.update().values(failed=False))
        source = EVENT.source

        hooks = session.scalar(
            select(func.count()).where(source.c.kind_code == "hook_error")
        )

        assert hooks == 0


class TestSources:
    def test_every_fact_carries_the_columns_the_joins_start_from(self) -> None:
        for fact in FACTS:
            if fact is WORK_UNIT:
                continue
            assert {"transcript_id", "session_id", "turn_seq", "at"} <= set(
                fact.source.c.keys()
            ), fact.key

    def test_a_work_unit_lies_in_no_thread_and_no_session(self) -> None:
        assert set(WORK_UNIT.source.c.keys()) == {"work_unit_id", "at"}


_REACHED = {"call": 13, "turn": 13, "event": 13, "work_unit": 5}
"""The fewest joins each fact's rows start: a Work Unit's reach only its
units, its measures and its quota week."""


class TestJoins:
    def test_no_join_loses_or_doubles_a_row(
        self, session: DbSession, held: Record
    ) -> None:
        labelled(session, held)
        index = catalogue(session)
        for fact in index.facts:
            alone = session.scalar(select(func.count()).select_from(fact.source))
            row = index.row(fact)
            for join in index.joins:
                if _starts(index, fact.key, join.key):
                    row.to(join.key)
            joined = session.scalar(select(func.count()).select_from(row.source()))

            assert joined == alone, fact.key
            assert len(row.taken) >= _REACHED[fact.key], fact.key

    def test_a_row_reaches_pilots_record(
        self, session: DbSession, held: Record
    ) -> None:
        index = catalogue(session)

        rows = read(
            session,
            index,
            "call",
            lambda row: row.to("session").c.kind_code,
            lambda row: row.to("turn").c.id,
            lambda row: row.to("author").c.handle,
            lambda row: row.to("work").c.id,
            lambda row: row.to("chat").c.id,
            lambda row: row.to("project").c.id,
            by=lambda row: row["at"],
        )

        assert rows[0] == ("work", held.work_turn.id, None, None, None, held.project.id)
        assert rows[4] == (
            "chat",
            held.chat_turn.id,
            "ada",
            None,
            held.chat.id,
            held.project.id,
        )
        assert rows[5] == (None, None, None, None, None, None)

    def test_a_row_reaches_its_thread_and_the_main_thread(
        self, session: DbSession, held: Record
    ) -> None:
        rows = read(
            session,
            catalogue(session),
            "call",
            lambda row: row.to("thread").c.id,
            lambda row: row.to("main").c.id,
            lambda row: row.to("repository").c.name,
            lambda row: row.to("environment").c.id,
            by=lambda row: row["at"],
        )

        environment = held.work.environment_id
        assert rows[0] == (held.thread.id, held.thread.id, "RecipeBox", environment)
        # A sub-agent's thread works in no repository of its own here, and
        # runs where its main thread does.
        assert rows[2] == (held.sub_agent.id, held.thread.id, None, environment)
        assert rows[4] == (None, None, None, None)

    def test_an_adopted_threads_project_is_the_one_that_adopted_it(
        self, session: DbSession, held: Record, person: User
    ) -> None:
        adopted = Project(created_by_user_id=person.id, name="Before Pilot")
        session.add(adopted)
        session.flush()
        held.loose.adopted_project_id = adopted.id
        session.flush()

        projects = read(
            session,
            catalogue(session),
            "call",
            lambda row: row.to("project").c.name,
            by=lambda row: row["at"],
        )

        assert projects[-1] == ("Before Pilot",)

    def test_a_rows_session_gives_its_project_work_type_and_source(
        self, session: DbSession, held: Record
    ) -> None:
        """A Call's are its Launch's Session's, a stand-in's its own Turn's,
        from one set of the Sessions; the Call run by hand has none."""
        rows = read(
            session,
            catalogue(session),
            "call",
            lambda row: row.to(BY_SESSION).c.project_id,
            lambda row: row.to(BY_SESSION).c.work_type,
            lambda row: row.to(BY_SESSION).c.source,
            by=lambda row: row["at"],
        )

        assert rows[:4] == [(held.project.id, "work", "work")] * 4
        assert rows[4] == (held.project.id, "chat:project", "chat")
        assert rows[5] == (None, None, None)

    def test_a_run_of_chats_is_on_no_project_and_chats_by_its_chats_kind(
        self, session: DbSession, held: Record, environment: Environment
    ) -> None:
        """A chat in an environment and a chat with Pilot: Chat's source,
        never Pilot's chats, nor outside Pilot."""
        runs = [
            chat_run(session, kind, environment.id)
            for kind in (StandaloneChatKind.ENVIRONMENT, StandaloneChatKind.PILOT)
        ]
        for hours, run in enumerate(runs, start=3):
            turn_at(session, run, STARTED + timedelta(hours=hours))

        rows = read(
            session,
            catalogue(session),
            "turn",
            lambda row: row["session_id"],
            lambda row: row.to(BY_SESSION).c.project_id,
            lambda row: row.to(BY_SESSION).c.work_type,
            lambda row: row.to(BY_SESSION).c.source,
            by=lambda row: row["at"],
        )

        assert rows[2:] == [
            (runs[0].id, None, "standalone:environment", "standalone"),
            (runs[1].id, None, "standalone:pilot", "standalone"),
        ]

    @pytest.mark.usefixtures("person")
    def test_a_session_assigned_several_blocks_is_one_row_of_the_sessions_set(
        self, session: DbSession, container: ServiceContainer
    ) -> None:
        """A Work researching two blocks of a document, and one claiming
        both, each give their Turn once."""
        camp = Camp(container, session)
        question = camp.registered(camp.worker(), _QUESTIONS)
        researching = camp.worker()
        doing = camp.worker()
        for local_id in ("Q1", "Q2"):
            camp.research(question, local_id, researching)
            camp.claim(question, local_id, doing)
        turn_at(session, researching, STARTED)
        turn_at(session, doing, STARTED + timedelta(minutes=1))

        rows = read(
            session,
            catalogue(session),
            "turn",
            lambda row: row["session_id"],
            lambda row: row.to(BY_SESSION).c.work_type,
            lambda row: row.to(BY_SESSION).c.source,
            by=lambda row: row["at"],
        )

        assert rows == [
            (researching.id, "research", "pilot"),
            (doing.id, "claimed", "work"),
        ]

    def test_a_call_with_no_launch_is_of_its_main_threads_adopted_project(
        self, session: DbSession, held: Record, person: User
    ) -> None:
        """Through one set of the threads, each with its main thread and the
        project that thread is adopted on: a sub-agent's thread its main
        thread's."""
        adopted = Project(created_by_user_id=person.id, name="Before Pilot")
        session.add(adopted)
        session.flush()
        held.loose.adopted_project_id = adopted.id
        read_under = session.get(models.ComponentVersion, held.loose.read_under_id)
        assert read_under is not None
        later = STARTED + timedelta(days=2)
        sub_agent = transcripts.transcript(
            session,
            read_under,
            session_id=OTHER,
            agent_id="b5e2d10f3c8e4f697",
            main_id=held.loose.id,
            first_call_at=later,
            last_call_at=later,
        )
        transcripts.call(session, sub_agent, 1, completed_at=later)
        session.flush()

        rows = read(
            session,
            catalogue(session),
            "call",
            lambda row: row["launch_id"],
            lambda row: row.to(BY_THREAD).c.main_id,
            lambda row: row.to(BY_THREAD).c.adopted_project_id,
            lambda row: row.to("project").c.name,
            by=lambda row: row["at"],
        )

        explored, by_hand, spawned = rows[2], rows[5], rows[6]
        assert explored[1:] == (held.thread.id, None, "Recipe box")
        assert by_hand == (None, held.loose.id, adopted.id, "Before Pilot")
        assert spawned == (None, held.loose.id, adopted.id, "Before Pilot")

    def test_a_row_falls_in_the_quota_week_that_holds_its_moment(
        self, session: DbSession, held: Record
    ) -> None:
        weeks = read(
            session,
            catalogue(session),
            "call",
            lambda row: row.to("quota_week").c.id,
            by=lambda row: row["at"],
        )
        holding = session.scalar(
            select(QuotaWeek.id).where(
                QuotaWeek.starts_at <= STARTED, STARTED < QuotaWeek.ends_at
            )
        )

        assert holding is not None
        assert weeks[0] == (holding,)

    def test_a_row_before_the_first_quota_week_keeps_its_row(
        self, session: DbSession, held: Record
    ) -> None:
        held.calls[4].completed_at = STARTED.replace(year=2024)
        session.flush()

        weeks = read(
            session,
            catalogue(session),
            "call",
            lambda row: row.to("quota_week").c.id,
            by=lambda row: row["at"],
        )

        assert weeks[0] == (None,)
        assert len(weeks) == 6

    def test_a_row_falls_in_the_week_that_last_started_at_or_before_it(
        self, session: DbSession, held: Record
    ) -> None:
        holding = session.execute(
            select(QuotaWeek).where(
                QuotaWeek.starts_at <= STARTED, STARTED < QuotaWeek.ends_at
            )
        ).scalar_one()
        moments = (
            holding.starts_at,
            holding.ends_at - timedelta(microseconds=1),
            holding.ends_at,
        )
        for call, at in zip(held.calls, moments, strict=False):
            call.completed_at = at
        session.flush()

        weeks = dict(
            read(
                session,
                catalogue(session),
                "call",
                lambda row: row["at"],
                lambda row: row.to("quota_week").c.starts_at,
            )
        )

        assert [weeks[at] for at in moments] == [
            holding.starts_at,
            holding.starts_at,
            holding.ends_at,
        ]

    def test_a_row_in_no_week_has_none_though_a_week_starts_before_it(
        self, session: DbSession, held: Record
    ) -> None:
        """A week that ends before the row's moment does not hold it: one
        between two weeks, past the last week's end."""
        last = session.scalar(select(func.max(QuotaWeek.ends_at)))
        holding = session.execute(
            select(QuotaWeek).where(
                QuotaWeek.starts_at <= STARTED, STARTED < QuotaWeek.ends_at
            )
        ).scalar_one()
        session.delete(holding)
        held.calls[1].completed_at = last + timedelta(days=1)
        session.flush()

        weeks = dict(
            read(
                session,
                catalogue(session),
                "call",
                lambda row: row["at"],
                lambda row: row.to("quota_week").c.starts_at,
            )
        )

        assert weeks[held.calls[0].completed_at] is None
        assert weeks[held.calls[1].completed_at] is None

    def test_a_row_reaches_the_compaction_it_follows(
        self, session: DbSession, held: Record
    ) -> None:
        triggers = read(
            session,
            catalogue(session),
            "call",
            lambda row: row.to("compaction").c.trigger_code,
            by=lambda row: row["at"],
        )

        assert [trigger for (trigger,) in triggers] == [
            None,
            None,
            None,
            "auto",
            None,
            None,
        ]

    def test_a_turn_reaches_no_compaction(self, session: DbSession) -> None:
        index = catalogue(session)

        assert not _starts(index, "turn", "compaction")
        assert _starts(index, "event", "compaction")


class TestSitting:
    def _loose(
        self, session: DbSession, conversation: str, first: timedelta, last: timedelta
    ) -> models.Transcript:
        read_under = session.scalars(select(models.ComponentVersion)).first()
        assert read_under is not None
        return transcripts.transcript(
            session,
            read_under,
            session_id=conversation,
            first_call_at=STARTED + first,
            last_call_at=STARTED + last,
        )

    def _sittings(
        self, session: DbSession, gap: timedelta = GAP
    ) -> dict[object, object]:
        sitting = {join.key: join for join in own_joins(gap)}["sitting"].table
        return dict(session.execute(select(sitting.c.id, sitting.c.started_at)).all())

    def test_only_a_main_thread_on_no_project_has_a_sitting(
        self, session: DbSession, held: Record
    ) -> None:
        assert self._sittings(session) == {held.loose.id: held.loose.first_call_at}

    def test_threads_within_the_gap_are_one_sitting_by_its_first_call(
        self, session: DbSession, held: Record
    ) -> None:
        day = timedelta(days=1)
        near = self._loose(
            session, "near", day + timedelta(hours=3), day + timedelta(hours=5)
        )
        # Within the gap of the sitting's latest last Call, not of the
        # thread before it by its first.
        short = self._loose(
            session, "short", day + timedelta(hours=4), day + timedelta(hours=4)
        )
        chained = self._loose(
            session, "chained", day + timedelta(hours=8), day + timedelta(hours=8)
        )
        apart = self._loose(
            session, "apart", day + timedelta(hours=12), day + timedelta(hours=13)
        )

        sittings = self._sittings(session)

        opened = held.loose.first_call_at
        assert sittings == {
            held.loose.id: opened,
            near.id: opened,
            short.id: opened,
            chained.id: opened,
            apart.id: apart.first_call_at,
        }

    def test_a_gap_of_the_settings_length_ends_a_sitting(
        self, session: DbSession, held: Record
    ) -> None:
        later = self._loose(
            session,
            "later",
            timedelta(days=1, hours=1),
            timedelta(days=1, hours=1),
        )

        assert (
            self._sittings(session, timedelta(hours=1))[later.id] == later.first_call_at
        )
        assert (
            self._sittings(session, timedelta(hours=1, seconds=1))[later.id]
            == held.loose.first_call_at
        )

    def test_a_thread_a_session_ran_or_a_project_adopted_has_none(
        self, session: DbSession, held: Record, person: User
    ) -> None:
        adopted = Project(created_by_user_id=person.id)
        session.add(adopted)
        session.flush()
        held.loose.adopted_project_id = adopted.id
        session.flush()

        assert self._sittings(session) == {}

    def test_a_thread_a_run_of_chats_launched_falls_in_its_sitting(
        self, session: DbSession, held: Record, environment: Environment
    ) -> None:
        """A Session on no project leaves the thread it launched on no
        project (DB 540), where a Session that works one, the work item's,
        keeps its thread out of every sitting."""
        run = chat_run(
            session, StandaloneChatKind.ENVIRONMENT, environment.id, "chatting"
        )
        turn_at(session, run, STARTED + timedelta(days=1, hours=1))
        chatting = self._loose(
            session, "chatting", timedelta(days=1, hours=1), timedelta(days=1, hours=2)
        )
        transcripts.launch(session, chatting, session_id=run.id, turn_seq=1)

        assert self._sittings(session) == {
            held.loose.id: held.loose.first_call_at,
            chatting.id: held.loose.first_call_at,
        }

    def test_a_thread_with_no_call_has_none(
        self, session: DbSession, held: Record
    ) -> None:
        read_under = session.scalars(select(models.ComponentVersion)).first()
        assert read_under is not None
        transcripts.transcript(session, read_under, session_id="empty")

        assert set(self._sittings(session)) == {held.loose.id}

    def test_a_row_reaches_its_main_threads_sitting(
        self, session: DbSession, held: Record
    ) -> None:
        started = read(
            session,
            catalogue(session),
            "call",
            lambda row: row.to("sitting").c.started_at,
            by=lambda row: row["at"],
        )

        assert [at for (at,) in started] == [None] * 5 + [held.loose.first_call_at]
        assert held.loose.session_id == OTHER


def _starts(index: object, fact: str, join: str) -> bool:
    from app.dashboard.catalogue import Catalogue, Unreachable

    assert isinstance(index, Catalogue)
    try:
        index.row(index.fact(fact)).to(join)
    except Unreachable:
        return False
    return True


class TestWorkUnit:
    def test_one_row_is_a_work_unit_at_the_start_of_its_work(
        self, session: DbSession, held: Record
    ) -> None:
        units = labelled(session, held)

        rows = read(
            session,
            catalogue(session),
            "work_unit",
            lambda row: row["work_unit_id"],
            lambda row: row["at"],
        )

        assert rows == [(units.menu.id, STARTED), (units.course.id, STARTED)]

    def test_a_measures_join_reaches_its_units_figure_of_it(
        self, session: DbSession, held: Record
    ) -> None:
        units = labelled(session, held)

        rows = read(
            session,
            catalogue(session),
            "work_unit",
            lambda row: row["work_unit_id"],
            lambda row: row.to(measure_join("planned_dishes")).c.amount,
        )

        assert rows == [(units.menu.id, Decimal(3)), (units.course.id, None)]

    def test_a_unit_steps_up_to_the_one_it_sits_in(
        self, session: DbSession, held: Record
    ) -> None:
        units = labelled(session, held)

        rows = read(
            session,
            catalogue(session),
            "work_unit",
            lambda row: row.to(unit_join(0)).c.title,
            lambda row: row.to(unit_join(1)).c.title,
            lambda row: row.to(unit_join(2)).c.title,
            by=lambda row: row["work_unit_id"],
        )

        assert units.menu.title == "Dinner"
        assert rows == [("Dinner", None, None), ("Soup", "Dinner", None)]


class TestTheCallsLabels:
    def test_a_call_carries_its_launchs_unit_and_its_labels_a_stand_in_none(
        self, session: DbSession, held: Record
    ) -> None:
        units = labelled(session, held)

        rows = read(
            session,
            catalogue(session),
            "call",
            *(
                (lambda row, name=name: row[name])
                for name in (
                    "work_unit_id",
                    "segment_position",
                    "call_class_code",
                    "wait_cause_code",
                    "avoidable_kind_code",
                    "estimate",
                )
            ),
            by=lambda row: row["at"],
        )

        course = units.course.id
        assert rows == [
            (course, 1, "chop", "oven", None, False),
            (course, 1, "spill", None, "spilt", False),
            (course, None, None, None, None, False),
            (course, None, None, None, None, False),
            (None, None, None, None, None, True),
            (None, None, None, None, None, False),
        ]

    def test_an_event_carries_its_calls(self, session: DbSession, held: Record) -> None:
        labelled(session, held)

        rows = read(
            session,
            catalogue(session),
            "event",
            lambda row: row["kind_code"],
            lambda row: row["call_class_code"],
            lambda row: row.to("segment").c.kind_code,
        )

        assert ("api_error", "chop", "prep") in rows
