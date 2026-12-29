"""The timing's parts (F154.9): each part of the engine, read over all time
and over a quota week, timed on the record as it stands, its answer
digested and its statements' plans read.

    DATABASE_URL=… uv run python -m tools.timing.parts --out results/before.json
    DATABASE_URL=… uv run python -m tools.timing.parts --out results/after.json \\
        --before results/before.json

Each part is read through the app as the page reads it, its route through
the app's own client and a count's task by the service the task runs, under
the engine's bounds with a timeout long enough that nothing is refused: once
to warm the process and the database's cache, then `RUNS` times, or once
where that first read took longer than `LONG_MS`, its time the median. It
is then read once more with each statement it sends explained where it is
sent (`explaining`): under `EXPLAIN (ANALYZE, BUFFERS, SETTINGS)`, on the
read's own connection and in its own transaction, so that the plan is made
under whatever the read set as it opened. Of each plan the timing keeps a
sort, a hashed grouping, a hash or a window that went to disk at the
cluster's `work_mem`, the widest row a node handed on, the widest a union
handed on, the parallel workers planned and launched, and the loops of each
sub-select run inside an expression, which a correlated one runs once a row.

Every read of a part is digested (`digest`), and the part keeps the first
read's digest and whether every read gave it. A record is read at one
instant, `at`: each part's time range is fixed as it stands then, and each
count's task is given it as its `now`. It is the record's last Call unless
`--at` names another. With `--before`, a timing of the same record before,
the instant and the thresholds are that timing's, and each part says whether
its answer is the one before. `--answers` keeps each part's answer in a
folder, to be read against the one before where it moved: an answer is the
record's own, and goes into no commit.

The results hold figures and digests alone, nothing of the record's own,
no id, name or text, so that a timing of production's copy can be committed
(`production.py`): a statement is kept by its head, its string literals
and its quoted identifiers blanked, an alias the catalogue builds from the
record's own codes among them. With them go the settings the database was read at that bear on a
plan or a time (`production.SETTINGS`). A burst reads the Projects view over
all time from one to `BURST` clients at once. The record's size on disk is
the database's, with its largest tables. A collector's call, Pilot's
inventory, is read under the collector's bearer, its token drawn for the
timing where none is set. The reader is read with no collector to ask, so
that its time is that of the record's reads, a conversation's reading left
out.

The each-item quick filter of R24 is added first where the record has none:
a conversation's cost over five dollars, coarser than the call. The
labeller's parts name its kinds and a unit's measure as the record declares
them (`Timing.words`), the history's invented words and production's
labeller's alike.
"""

import argparse
import hashlib
import json
import os
import re
import secrets
import statistics
import threading
import time
from collections.abc import Callable, Iterator, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import asdict, dataclass, field, fields, is_dataclass
from datetime import UTC, datetime
from decimal import Decimal
from functools import cached_property
from pathlib import Path
from typing import Any

from flask import Flask
from sqlalchemy import event, text
from sqlalchemy.engine import Connection, Engine

from app.exceptions import QueryRefusedException
from app.services.publication_service import COLLECTOR_PROTOCOL_MAX
from tools.timing.production import SETTINGS_SQL

RUNS = 3
"""The timed reads of a part; its time is their median."""

LONG_MS = 20_000
"""A part whose first read takes longer is timed once, not `RUNS` times."""

BURST = 4
"""The most reads of one view at once the burst times."""

TIMEOUT_SECONDS = 600
"""The engine's timeout while timing: no part is refused for its time."""

RANGES = ("all", "lqw")
"""Over all time, and over the quota week before the running one, the last
whole one."""

EACH_ITEM = "@items,gt,5,cost.sum.conversation"
"""R24's quick filter: an each-item one coarser than the call."""

EACH_ITEM_LABEL = "Costly conversations"

DIGITS = 10
"""The significant digits each number of an answer is digested at: a sum's
last bits hang on the order its rows were added in, which a parallel plan
does not fix."""

EXPLAIN = "EXPLAIN (ANALYZE, BUFFERS, SETTINGS, FORMAT JSON) "

UNIONS = ("Append", "Merge Append")
"""The kinds of node a `UNION ALL` is planned as."""

READS = ("SELECT", "WITH")
"""The first words of a statement `explaining` explains: a read, which
running twice changes nothing."""

_QUOTED = re.compile(r"'(?:[^']|'')*'|\"(?:[^\"]|\"\")*\"")
"""A string literal or a quoted identifier, read from the left: either may
hold the other's quote."""


@dataclass(frozen=True)
class Part:
    """A part as the page asks it: a route and its query, or a task's
    count (`attributes`, `quick_filters`), on `state`, whose `{t}` is the
    range read, `{x}` the threshold that keeps fewer rows than all, and
    `{widest}`, `{in_roles}` and `{measure}` the labeller's words
    (`Timing.words`); or,
    where `collector`, a collector's call of the route. A part with no
    state asks its route with none. In its route `{conversation}` is the
    longest thread, in its query `{unit}` the unit in a role that the most
    conversations carried out, as a thing (`Timing.unit`)."""

    key: str
    label: str
    state: str
    route: str | None = None
    query: tuple[tuple[str, str], ...] = ()
    ranges: tuple[str, ...] = RANGES
    collector: bool = False


PARTS = (
    Part(
        "rows",
        "Rows by project, five measures",
        "t={t}&by=project&m=cost.sum&m=tokens.sum&m=calls.count&m=r:overhead"
        "&m=r:per_call",
        "/api/projects/ui/dashboard/rows",
    ),
    Part(
        "projects",
        "The Projects view: four measures, colored by work type",
        "t={t}&by=project&m=cost.sum&m=tokens.sum&m=misses.sum&m=ctx.max&col=work_type",
        "/api/projects/ui/dashboard/rows",
    ),
    Part(
        "work_types",
        "The Work types view: four measures, colored by model",
        "t={t}&by=work_type&m=cost.sum&m=tokens.sum&m=misses.sum&m=ctx.max&col=model",
        "/api/projects/ui/dashboard/rows",
    ),
    Part(
        "medians",
        "Median, mean and P90 per conversation, by project",
        "t={t}&by=project&m=cost.median.conversation&m=cost.mean.conversation"
        "&m=cost.p90.conversation",
        "/api/projects/ui/dashboard/rows",
    ),
    Part(
        "threshold",
        "Rows by project under a threshold on the By's rows",
        "t={t}&by=project&m=cost.sum&m=calls.count&c=@rows,gt,{x},cost.sum",
        "/api/projects/ui/dashboard/rows",
    ),
    Part(
        "each_item",
        "Rows by project under a condition on each conversation",
        "t={t}&by=project&m=cost.sum&c=@items,gt,1,cost.sum.conversation",
        "/api/projects/ui/dashboard/rows",
    ),
    Part(
        "attributes",
        "The attributes' counts (By's panel), a task",
        "t={t}&by=project&m=cost.sum",
    ),
    Part(
        "quick_filters",
        "The quick filters' counts and amounts, an each-item one among them, a task",
        "t={t}&by=project&m=cost.sum",
    ),
    Part(
        "values_call",
        "An attribute's values for a filter's pane: the calls",
        "t={t}&by=project&m=cost.sum",
        "/api/projects/ui/dashboard/values",
        (("dimension", "call"),),
    ),
    Part(
        "values_conversation",
        "An attribute's values for a filter's pane: the conversations",
        "t={t}&by=project&m=cost.sum",
        "/api/projects/ui/dashboard/values",
        (("dimension", "conversation"),),
    ),
    Part(
        "day",
        "Over time by local day, colored by model",
        "t={t}&by=project&p=time,day&m=cost.sum&col=model",
        "/api/projects/ui/dashboard/series",
    ),
    Part(
        "weekday",
        "Over time by local weekday, colored by model",
        "t={t}&by=project&p=time,weekday&m=cost.sum&col=model",
        "/api/projects/ui/dashboard/series",
    ),
    Part(
        "hour",
        "Over time by local hour, colored by model",
        "t={t}&by=project&p=time,hod&m=cost.sum&col=model",
        "/api/projects/ui/dashboard/series",
    ),
    Part(
        "weeks",
        "Where the week went: by quota week, with the overhead, colored by source",
        "t={t}&by=project&p=time,qweek&m=cost.sum&m=r:overhead&col=source",
        "/api/projects/ui/dashboard/series",
        ranges=("all", "l8"),
    ),
    Part(
        "order",
        "In order: each Pilot session's cost by its start, with its band",
        "t={t}&by=psession&p=order&m=cost.sum",
        "/api/projects/ui/dashboard/series",
    ),
    Part(
        "strip",
        "The events strip of the series by day",
        "t={t}&by=project&p=time,day&m=cost.sum",
        "/api/projects/ui/dashboard/series/events",
    ),
    Part(
        "lanes",
        "The lanes by project",
        "t={t}&by=project&p=lanes&m=cost.sum",
        "/api/projects/ui/dashboard/lanes",
    ),
    Part(
        "lanes_conversation",
        "The lanes by conversation",
        "t={t}&by=conversation&p=lanes&m=cost.sum",
        "/api/projects/ui/dashboard/lanes",
    ),
    Part(
        "items",
        "The items: the conversations of the rows a threshold keeps",
        "t={t}&by=project&m=cost.sum&c=@rows,gt,{x},cost.sum&ig=conversation",
        "/api/projects/ui/dashboard/items",
    ),
    Part(
        "calls",
        "A conversation's calls: the longest thread's",
        "t={t}&by=conversation&m=cost.sum",
        "/api/projects/ui/dashboard/conversations/{conversation}/calls",
    ),
    Part(
        "kind_rows",
        "Rows by the widest kind of work: its units, their measure and the cost",
        "t={t}&by={widest}&m=cost.sum&m=units.count&m={measure}.sum",
        "/api/projects/ui/dashboard/rows",
    ),
    Part(
        "kind_color",
        "Rows by project, colored by the widest kind of work",
        "t={t}&by=project&m=cost.sum&col={widest}",
        "/api/projects/ui/dashboard/rows",
    ),
    Part(
        "roles",
        "Rows by a unit's role, with the share of work done again",
        "t={t}&by=role&m=cost.sum&m=units.count&m=r:rework_share",
        "/api/projects/ui/dashboard/rows",
    ),
    Part(
        "kind_order",
        "In order: each unit of the kind most often in a role, by its start,"
        " its outliers judged among its role, with the marker of a role's"
        " configuration",
        "t={t}&by={in_roles}&p=order&m=cost.sum",
        "/api/projects/ui/dashboard/series",
    ),
    Part(
        "kind_dots",
        "In order: each unit of the widest kind of work by its start, its"
        " conversations as dots, each with its role",
        "t={t}&by={widest}&p=order&m=cost.median.conversation",
        "/api/projects/ui/dashboard/series",
    ),
    Part(
        "lanes_model",
        "The lanes by conversation, their runs colored by model",
        "t={t}&by=conversation&p=lanes&m=cost.sum&col=model",
        "/api/projects/ui/dashboard/lanes",
    ),
    Part(
        "inventory",
        "Pilot's inventory with what it hands the labeller, a collector's call",
        "",
        "/api/projects/collector/inventory",
        ranges=("all",),
        collector=True,
    ),
    Part(
        "rows_conversation",
        "Rows by conversation, each with its name",
        "t={t}&by=conversation&m=cost.sum",
        "/api/projects/ui/dashboard/rows",
    ),
    Part(
        "rows_call",
        "Rows by call, each with its conversation",
        "t={t}&by=call&m=cost.sum",
        "/api/projects/ui/dashboard/rows",
    ),
    Part(
        "conversation_color",
        "Rows by project, colored by conversation",
        "t={t}&by=project&m=cost.sum&col=conversation",
        "/api/projects/ui/dashboard/rows",
    ),
    Part(
        "values_searched",
        "An attribute's values for a filter's pane: the conversations, searched"
        " by their names",
        "t={t}&by=project&m=cost.sum",
        "/api/projects/ui/dashboard/values",
        (("dimension", "conversation"), ("search", "an")),
    ),
    Part(
        "items_call",
        "The items: the calls of the rows a threshold keeps",
        "t={t}&by=project&m=cost.sum&c=@rows,gt,{x},cost.sum&ig=call",
        "/api/projects/ui/dashboard/items",
    ),
    Part(
        "project_dots",
        "Over time by local day, each project's cost as a dot",
        "t={t}&by=project&p=time,day&m=cost.median.project",
        "/api/projects/ui/dashboard/series",
    ),
    Part(
        "turn_color",
        "Over time by local day, the turns' time, which reads no call,"
        " colored by model",
        "t={t}&by=project&p=time,day&m=turn_time.median&col=model",
        "/api/projects/ui/dashboard/series",
    ),
    Part(
        "digest",
        "The digest of a unit in a role, its parts its conversations: the one"
        " with the most",
        "",
        "/api/projects/dashboard/digest",
        (("thing", "{unit}"),),
        ranges=("all",),
    ),
    Part(
        "reader",
        "A conversation in the reader, its reading left out: the longest thread's",
        "t={t}&by=conversation&m=cost.sum",
        "/api/projects/ui/dashboard/conversations/{conversation}/reading",
        ranges=("all",),
    ),
)


@dataclass
class Statement:
    """A statement of a part's read as `EXPLAIN (ANALYZE, BUFFERS, SETTINGS)`
    ran it where it was sent: its head, its string literals and its quoted
    identifiers blanked; its time; the temporary blocks it wrote and the
    nodes that went to disk; the
    widest row a node handed on, in bytes, and that node's kind; the widest
    row an `Append` or a `Merge Append`, a union, handed on, 0 where it has
    none: a half of the Call fact's union is planned with the columns the
    statement does not read as `NULL` constants, and counts them in its
    width, which the union's own leaves out; the parallel workers its
    gathers planned and launched; the loops of each
    sub-select run inside an expression, once a row where it is correlated;
    and the settings it was planned under that differ from PostgreSQL's
    own."""

    head: str
    ms: float
    temp_blocks: int
    spills: list[str]
    width: int
    widest: str
    union_width: int
    workers_planned: int
    workers_launched: int
    subplans: list[int]
    settings: dict[str, str]


class Refused(Exception):
    """A route's refusal at the engine's bounds, a finding of the timing's."""


@dataclass
class Timed:
    """A part's time over a range, with its statements; the digest of its
    first read's answer, whether every read gave it, and, against a timing
    before, whether it is the one before: none where either was refused."""

    key: str
    label: str
    range: str
    state: str
    ms: float
    runs: list[float]
    temp_bytes: int
    statements: list[Statement] = field(default_factory=list)
    error: str | None = None
    digest: str | None = None
    steady: bool | None = None
    same: bool | None = None


def canonical(answer: Any) -> Any:
    """`answer` in the form its digest is taken of: a dataclass as its
    fields, a sequence as a list, a set sorted, a mapping's keys as text, a
    number at `DIGITS` significant digits, written whole where it is whole,
    and any other value as its text."""
    if answer is None or isinstance(answer, bool | str):
        return answer
    if isinstance(answer, int | float | Decimal):
        rounded = float(f"{float(answer):.{DIGITS}g}")
        return int(rounded) if rounded.is_integer() else rounded
    if is_dataclass(answer) and not isinstance(answer, type):
        return {
            one.name: canonical(getattr(answer, one.name)) for one in fields(answer)
        }
    if isinstance(answer, Mapping):
        return {str(key): canonical(value) for key, value in answer.items()}
    if isinstance(answer, list | tuple):
        return [canonical(one) for one in answer]
    if isinstance(answer, set | frozenset):
        return sorted((canonical(one) for one in answer), key=json.dumps)
    return str(answer)


def digest(answer: Any) -> str:
    """The digest of `answer`'s canonical form: the same for two answers
    alike in every number to `DIGITS` significant digits, and in all else."""
    written = json.dumps(canonical(answer), sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(written.encode()).hexdigest()[:16]


def _spills(node: dict[str, Any], found: list[str]) -> None:
    kind = node.get("Node Type", "")
    if node.get("Sort Space Type") == "Disk":
        found.append(f"{kind} to disk, {node.get('Sort Space Used')} kB")
    if node.get("HashAgg Batches", 1) > 1 or node.get("Disk Usage", 0) > 0:
        found.append(
            f"{kind} ({node.get('Strategy')}) to disk, "
            f"{node.get('HashAgg Batches')} batches, {node.get('Disk Usage')} kB"
        )
    if node.get("Hash Batches", 1) > 1:
        found.append(f"{kind} in {node.get('Hash Batches')} batches")
    if node.get("Storage") == "Disk":
        found.append(f"{kind} stored on disk, {node.get('Maximum Storage')} kB")
    for worker in node.get("Workers", []):
        if worker.get("Sort Space Type") == "Disk":
            found.append(
                f"{kind} to disk in a worker, {worker.get('Sort Space Used')} kB"
            )
    for child in node.get("Plans", []):
        _spills(child, found)


def _nodes(node: dict[str, Any]) -> Iterator[dict[str, Any]]:
    yield node
    for child in node.get("Plans", []):
        yield from _nodes(child)


def _blank(quoted: re.Match[str]) -> str:
    """A string literal or a quoted identifier, its text blanked."""
    mark = quoted.group()[0]
    return f"{mark}…{mark}"


def reading(statement: str, plan: dict[str, Any]) -> Statement:
    """What the timing keeps of `statement`'s plan, `EXPLAIN`'s JSON."""
    nodes = list(_nodes(plan["Plan"]))
    widest = max(nodes, key=lambda node: node.get("Plan Width", 0))
    spilled: list[str] = []
    _spills(plan["Plan"], spilled)
    return Statement(
        head=_QUOTED.sub(_blank, " ".join(statement.split()))[:160],
        ms=round(plan["Execution Time"], 1),
        temp_blocks=plan["Plan"].get("Temp Written Blocks", 0),
        spills=spilled,
        width=widest.get("Plan Width", 0),
        widest=widest["Node Type"],
        union_width=max(
            (
                node.get("Plan Width", 0)
                for node in nodes
                if node["Node Type"] in UNIONS
            ),
            default=0,
        ),
        workers_planned=sum(node.get("Workers Planned", 0) for node in nodes),
        workers_launched=sum(node.get("Workers Launched", 0) for node in nodes),
        subplans=[
            node.get("Actual Loops", 0)
            for node in nodes
            if node.get("Parent Relationship") == "SubPlan"
        ],
        settings=plan.get("Settings", {}),
    )


@contextmanager
def explaining(bind: Engine | Connection) -> Iterator[list[Statement]]:
    """Each read `bind` sends within, explained just before it runs, where
    it is sent: on its own connection and in its own transaction, so that
    its plan is made under the settings its read set as it opened."""
    found: list[Statement] = []
    lock = threading.Lock()

    def sent(
        connection: Connection,
        cursor: Any,
        statement: str,
        parameters: Any,
        context: Any,
        executemany: bool,
    ) -> None:
        first = statement.lstrip(" \t\n(").split(None, 1)[0].upper()
        if executemany or first not in READS:
            return
        with cursor.connection.cursor() as explain:
            explain.execute(EXPLAIN + statement, parameters)
            plan = explain.fetchone()[0][0]
        with lock:
            found.append(reading(statement, plan))

    event.listen(bind, "before_cursor_execute", sent)
    try:
        yield found
    finally:
        event.remove(bind, "before_cursor_execute", sent)


def timed_runs(first_ms: float) -> int:
    """The timed reads of a part whose first read took `first_ms`."""
    return RUNS if first_ms <= LONG_MS else 1


class Timing:
    """The parts read on `app`'s record, each answer kept in `answers`
    where it is given."""

    def __init__(self, app: Flask, answers: Path | None = None) -> None:
        self.app = app
        self.container = app.container  # type: ignore[attr-defined]
        with app.app_context():
            self.bind: Engine | Connection = self.container.db_session().get_bind()
        self.client = app.test_client()
        self.answers = answers
        self.at = datetime.now(UTC)
        self.thresholds: dict[str, str] = {}
        self.before: dict[tuple[str, str], dict[str, Any]] = {}
        token = self.container.app_config().collector_token
        self.collector = {
            "Authorization": f"Bearer {token}",
            "X-Pilot-Collector-Protocol": str(COLLECTOR_PROTOCOL_MAX),
        }

    def _read(self, sql: str) -> list[Any]:
        """`sql`'s rows, read through the app's session and its transaction
        ended."""
        with self.app.app_context():
            db = self.container.db_session()
            found = list(db.execute(text(sql)).all())
            db.commit()
        return found

    def _scalar(self, sql: str) -> Any:
        return self._read(sql)[0][0]

    def temp_bytes(self) -> int:
        return int(
            self._scalar(
                "SELECT temp_bytes FROM pg_stat_database WHERE datname = current_database()"
            )
        )

    def settings(self) -> dict[str, str]:
        """The settings the database is read at that bear on a plan or a
        time."""
        return {row[0]: row[1] for row in self._read(SETTINGS_SQL)}

    def last_call(self) -> datetime:
        return self._scalar("SELECT max(completed_at) FROM calls")  # type: ignore[no-any-return]

    def each_item_filter(self) -> None:
        with self.app.app_context():
            store = self.container.dashboard_store_service()
            if not any(q.condition == EACH_ITEM for q in store.quick_filters()):
                store.add_quick_filter(EACH_ITEM_LABEL, EACH_ITEM, "cost", None)
                self.container.db_session().commit()
            self.container.catalogue_service().drop()

    def facts(self) -> dict[str, Any]:
        """The record's size: its rows and its bytes on disk."""
        counts = {
            table: self._scalar(f"SELECT count(*) FROM {table}")
            for table in (
                "calls",
                "transcripts",
                "launches",
                "tool_calls",
                "events",
                "compactions",
                "sessions",
                "turns",
                "work_units",
                "segments",
            )
        }
        first, last = self._read(
            "SELECT min(completed_at), max(completed_at) FROM calls"
        )[0]
        tables = self._read(
            "SELECT relname, pg_total_relation_size(c.oid) FROM pg_class AS c "
            "JOIN pg_namespace AS n ON n.oid = c.relnamespace "
            "WHERE n.nspname = 'public' AND c.relkind = 'r' "
            "ORDER BY 2 DESC LIMIT 12"
        )
        return {
            "rows": counts,
            "first_call": first.isoformat(),
            "last_call": last.isoformat(),
            "database_bytes": self._scalar(
                "SELECT pg_database_size(current_database())"
            ),
            "largest_tables": dict(tables),
        }

    @cached_property
    def words(self) -> dict[str, str]:
        """The labeller's words the parts name, as the record declares them:
        `widest`, the kind that holds others and sits in none; `in_roles`,
        the kind whose units most often carry a role; `measure`, a unit's
        first measure."""
        return {
            "widest": self._scalar(
                "SELECT code FROM work_unit_kinds "
                "WHERE code IN (SELECT outer_code FROM work_unit_kind_nestings) "
                "AND code NOT IN (SELECT inner_code FROM work_unit_kind_nestings) "
                "ORDER BY position NULLS LAST, code LIMIT 1"
            ),
            "in_roles": self._scalar(
                "SELECT kind_code FROM work_units WHERE role IS NOT NULL "
                "GROUP BY kind_code ORDER BY count(*) DESC, kind_code LIMIT 1"
            ),
            "measure": self._scalar(
                "SELECT code FROM unit_measures "
                "ORDER BY position NULLS LAST, code LIMIT 1"
            ),
        }

    def state(self, part: Part, range_: str) -> str:
        """`part`'s state over `range_`, at the timing's threshold for it,
        in the record's words."""
        return part.state.format(
            t=range_, x=self.thresholds.get(range_, "0"), **self.words
        )

    @cached_property
    def unit(self) -> str:
        """The unit of the kind `words` calls `in_roles` whose Calls lie in
        the most conversations, as a thing."""
        kind = self.words["in_roles"]
        found = self._scalar(
            "SELECT u.id FROM work_units AS u "
            "JOIN launches AS l ON l.work_unit_id = u.id "
            "JOIN calls AS c ON c.launch_id = l.id "
            f"WHERE u.kind_code = '{kind}' "
            "GROUP BY u.id ORDER BY count(DISTINCT c.transcript_id) DESC, u.id "
            "LIMIT 1"
        )
        return f"{kind}:{found}"

    def fixed(self, state: str) -> str:
        """`state` with its time range fixed as it stands at the timing's
        instant; a part's with none stays so."""
        if not state:
            return state
        with self.app.app_context():
            found = self.container.address_service().address(
                state, fix_time=True, now=self.at
            )
            self.container.db_session().commit()
        return str(found.address)

    def _get(self, route: str, state: str, query: Sequence[tuple[str, str]]) -> Any:
        asked = [("state", state)] if state else []
        answer = self.client.get(route, query_string=[*asked, *query])
        if answer.status_code == 409:
            raise Refused(answer.get_json()["error"])
        if answer.status_code != 200:
            raise RuntimeError(f"{answer.status_code}: {answer.get_json()}")
        return answer.get_json()

    def threshold(self, range_: str) -> str:
        """A threshold on the projects' cost that keeps the two costliest."""
        rows = self._get(
            "/api/projects/ui/dashboard/rows",
            self.fixed(f"t={range_}&by=project&m=cost.sum"),
            (),
        )["rows"]
        values = sorted((row["values"][0] or 0 for row in rows), reverse=True)
        return f"{values[2]:.2f}" if len(values) > 2 else "0"

    def conversation(self) -> str:
        return str(
            self._scalar(
                "SELECT transcript_id FROM calls GROUP BY transcript_id "
                "ORDER BY count(*) DESC, max(completed_at) DESC, transcript_id "
                "LIMIT 1"
            )
        )

    def _collector(self, route: str) -> Any:
        answer = self.client.get(route, headers=self.collector)
        if answer.status_code != 200:
            raise RuntimeError(f"{answer.status_code}: {answer.get_json()}")
        return answer.get_json()

    def _reader(self, part: Part, state: str) -> Callable[[], Any]:
        if part.collector:
            assert part.route is not None
            route = part.route
            return lambda: self._collector(route)
        if part.route is not None:
            route = part.route.format(conversation=self.conversation_id)
            query = [
                (name, self.unit if value == "{unit}" else value)
                for name, value in part.query
            ]
            return lambda: self._get(route, state, query)

        def counted() -> Any:
            with self.app.app_context():
                view = self.container.address_service().view(state)
                counts = self.container.counts_service()
                if part.key == "attributes":
                    return counts.attributes(view, self.at)
                return counts.quick_filters(view, self.at)

        return counted

    def _kept(self, part: Part, range_: str, answer: Any) -> None:
        if self.answers is None:
            return
        self.answers.mkdir(parents=True, exist_ok=True)
        (self.answers / f"{part.key}.{range_}.json").write_text(
            json.dumps(canonical(answer), sort_keys=True, indent=1) + "\n"
        )

    def _same(self, part: Part, range_: str, found: str) -> bool | None:
        before = self.before.get((part.key, range_))
        if before is None or before.get("digest") is None:
            return None
        return bool(before["digest"] == found)

    def time(self, part: Part, range_: str) -> Timed:
        state = self.state(part, range_)
        read = self._reader(part, self.fixed(state))
        try:
            began = time.perf_counter()
            answer = read()
            first = (time.perf_counter() - began) * 1000
            digests = [digest(answer)]
            self._kept(part, range_, answer)
            runs = []
            before = self.temp_bytes()
            for _ in range(timed_runs(first)):
                began = time.perf_counter()
                answer = read()
                runs.append(round((time.perf_counter() - began) * 1000, 1))
                digests.append(digest(answer))
            spilled = self.temp_bytes() - before
            with explaining(self.bind) as statements:
                digests.append(digest(read()))
        except (Refused, QueryRefusedException) as refused:
            return Timed(
                part.key, part.label, range_, state, 0, [], 0, error=str(refused)
            )
        return Timed(
            part.key,
            part.label,
            range_,
            state,
            statistics.median(runs),
            runs,
            spilled // len(runs),
            statements,
            digest=digests[0],
            steady=len(set(digests)) == 1,
            same=self._same(part, range_, digests[0]),
        )

    def burst(self) -> list[dict[str, Any]]:
        """The Projects view over all time, read by one to `BURST` clients
        at once: each read's time."""
        state = PARTS[1].state.format(t="all")
        found = []
        for at_once in range(1, BURST + 1):

            def read() -> float:
                client = self.app.test_client()
                began = time.perf_counter()
                answer = client.get(
                    "/api/projects/ui/dashboard/rows", query_string={"state": state}
                )
                assert answer.status_code == 200, answer.get_json()
                return round((time.perf_counter() - began) * 1000, 1)

            with ThreadPoolExecutor(at_once) as pool:
                pool.submit(read).result()
                began = time.perf_counter()
                times = list(pool.map(lambda _: read(), range(at_once)))
                wall = round((time.perf_counter() - began) * 1000, 1)
            found.append({"at_once": at_once, "reads_ms": times, "wall_ms": wall})
        return found

    def run(
        self,
        only: set[str] | None,
        at: datetime | None = None,
        before: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Each part, or those `only` names, timed at `at`, the record's
        last Call where none is given; against `before`, a timing of the same
        record, at its instant and its thresholds."""
        self.each_item_filter()
        self.conversation_id = self.conversation()
        if before is not None:
            self.at = datetime.fromisoformat(before["at"])
            self.thresholds = dict(before["thresholds"])
            self.before = {(p["key"], p["range"]): p for p in before["parts"]}
        else:
            self.at = at or self.last_call()
            self.thresholds = {range_: self.threshold(range_) for range_ in RANGES}
        timed = []
        for part in PARTS:
            if only and part.key not in only:
                continue
            for range_ in part.ranges:
                one = self.time(part, range_)
                compared = {True: "same", False: "MOVED", None: ""}[one.same]
                print(
                    f"{part.key:20} {range_:4} {one.ms:9.1f} ms  {compared:5}"
                    + ("" if one.steady is not False else "  unsteady")
                    + (f"  {one.error}" if one.error else ""),
                    flush=True,
                )
                timed.append(asdict(one))
        return {
            "taken_at": datetime.now(UTC).isoformat(),
            "at": self.at.isoformat(),
            "record": self.facts(),
            "settings": self.settings(),
            "thresholds": self.thresholds,
            "parts": timed,
            "burst": [] if only else self.burst(),
        }


def _instant(written: str) -> datetime:
    found = datetime.fromisoformat(written)
    return found if found.tzinfo else found.replace(tzinfo=UTC)


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--only", nargs="*", help="the parts to time, by key")
    instant = parser.add_mutually_exclusive_group()
    instant.add_argument(
        "--at",
        type=_instant,
        help="the instant the record is read at; its last Call where none is given",
    )
    instant.add_argument(
        "--before",
        type=Path,
        help="a timing of the same record before: its instant and thresholds "
        "are read at again, and each part's answer compared with its",
    )
    parser.add_argument(
        "--answers",
        type=Path,
        help="a folder each part's answer is kept in, out of any commit",
    )
    args = parser.parse_args(argv)

    os.environ["DASHBOARD_STATEMENT_TIMEOUT_SECONDS"] = str(TIMEOUT_SECONDS)
    os.environ["OIDC_ENABLED"] = "false"
    os.environ.setdefault("COLLECTOR_TOKEN", secrets.token_hex(16))
    os.environ["COLLECTOR_URL"] = ""
    from app import create_app

    timing = Timing(create_app(skip_background_services=True), args.answers)
    before = json.loads(args.before.read_text()) if args.before else None
    found = timing.run(set(args.only) if args.only else None, args.at, before)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(found, indent=1, default=str) + "\n")


if __name__ == "__main__":
    main()
