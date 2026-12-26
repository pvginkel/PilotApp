"""The facts Pilot's code declares, Pilot's own and the collector's, and the
joins their rows reach the record through (F154.3; DB decision 79.42).

- **Call**: a Call, and each Turn whose conversation's Transcript was never
  collected standing in with its own cost, marked an estimate. A stand-in
  has its Turn's tokens by the kinds a Turn counts, and no Call's facts.
- **Turn**: a Turn of Pilot's.
- **Event**: an Event, or an occurrence of a kind another entity records
  (DB 560), each at its own moment on the Call it is held on, with its one
  short detail from the fact behind it: an API error's status, a saved
  output's tool and size, a denial's kind and tool, a hook's command, a
  compaction's trigger, a fallback's model. An event is an item by its key,
  its kind and the id of the row that records it (`event_key`).
- **Work unit**: a Work Unit the labeller recognised, at the start of its
  work, which its Unit Measures' figures are read on.

Every source carries the columns the joins start from, whatever the fact:
`transcript_id` the thread, `session_id` and `turn_seq` Pilot's Session and
Turn, `at` the row's moment; but a Work Unit's, which lies in no thread and
no Session, carries `at` alone of them. A Call's and an Event's also carry
the Call's own facts and its `launch_id`, and every fact that reaches a
Work Unit its `work_unit_id`: a Call's the unit its Launch carried out
(DB 553), the lowest. No join here loses or doubles a row.
"""

import re
from dataclasses import dataclass
from datetime import timedelta
from typing import Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    ColumnElement,
    DateTime,
    Double,
    Integer,
    Numeric,
    Text,
    Uuid,
    and_,
    any_,
    case,
    cast,
    column,
    func,
    or_,
    select,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, aggregate_order_by
from sqlalchemy.orm import InstrumentedAttribute
from sqlalchemy.sql.expression import FromClause
from sqlalchemy.types import TypeEngine

from app.dashboard.catalogue import Fact, Join, Row
from app.models import (
    Chat,
    ClaimAssignment,
    ClarificationRun,
    Compaction,
    Component,
    ComponentVersion,
    Environment,
    Item,
    Launch,
    LaunchComponent,
    Project,
    QuotaWeek,
    Repository,
    ResearchAssignment,
    Segment,
    Session,
    SessionKind,
    StandaloneChat,
    StandaloneChatRun,
    Transcript,
    Turn,
    User,
    Work,
    WorkUnit,
    WorkUnitMeasure,
)
from app.models.call import RECORDED_ELSEWHERE


@dataclass(frozen=True)
class Occurrence:
    """An Event Kind whose occurrences another entity records, which no
    publication names and no row of Event Kind holds: its name, and whether
    it counts as an error."""

    code: str
    name: str
    is_error: bool


OCCURRENCES = (
    Occurrence("compaction", "Compaction", False),
    Occurrence("rewind", "Rewind", False),
    Occurrence("cache_miss", "Cache miss", False),
    Occurrence("past_ttl", "Wait past the cache's lifetime", False),
    Occurrence("model_fallback", "Model fallback", True),
    Occurrence("max_tokens", "Stopped at max tokens", True),
    Occurrence("refusal", "Stopped by a refusal", True),
    Occurrence("output_saved", "Tool output saved to disk", False),
    Occurrence("denied", "Tool use denied", False),
    Occurrence("hook_error", "Hook error", True),
)
"""The kinds of `RECORDED_ELSEWHERE`, in its order."""

_ERROR = {kind.code: str(kind.is_error).lower() for kind in OCCURRENCES}

DETAIL: tuple[tuple[str, TypeEngine[Any]], ...] = (
    ("detail", Text()),
    ("tool_code", Text()),
    ("saved_characters", Integer()),
    ("denial_kind_code", Text()),
    ("hook_command", Text()),
    ("trigger_code", Text()),
    ("fallback_model_code", Text()),
)
"""The Event fact's columns of an event's detail, each its source's: a
stored Event's own qualifier, an API error's status; the tool whose output
was saved or whose use was denied; a saved output's full size in
characters; a denial's kind; a failed hook's command; a compaction's
trigger; the model a fallback's Call was answered by."""

_EVENT_KEY = re.compile(r"([a-z0-9_]+):([1-9][0-9]*)")


def event_key(kind: str, source_id: int) -> str:
    """An event's key as an item: its kind and the id of the row that
    records it, an Event's, a Call's, a Tool Call's or a Hook Run's, which
    its kind says, `cache_miss:42`."""
    return f"{kind}:{source_id}"


def read_event_key(written: str) -> tuple[str, int] | None:
    """An event's kind and the id of the row that records it, from its key;
    none where the key is not of that form."""
    found = _EVENT_KEY.fullmatch(written)
    if found is None:
        return None
    return found[1], int(found[2])


# A Call's own columns as every fact that reaches one carries them, over
# `c`, a Call, and `l`, its Launch, each expression of the type it declares.
# The stand-ins' half of the Call fact's union takes the same types:
# PostgreSQL merges a union into the statement around it, and computes only
# the columns that statement reads, only where each column's type is one
# across the union's halves.
_OF_A_CALL: tuple[tuple[str, str, TypeEngine[Any]], ...] = (
    ("call_id", "c.id", BigInteger()),
    ("transcript_id", "c.transcript_id", Uuid()),
    ("launch_id", "c.launch_id", BigInteger()),
    ("session_id", "l.session_id", Uuid()),
    ("turn_seq", "l.turn_seq", Integer()),
    ("completed_at", "c.completed_at", DateTime(timezone=True)),
    ("sent_at", "c.sent_at", DateTime(timezone=True)),
    ("model_code", "c.model_code", Text()),
    ("effort", "c.effort", Text()),
    ("stop_reason_code", "c.stop_reason_code", Text()),
    ("miss_cause_code", "c.miss_cause_code", Text()),
    ("compaction_id", "c.compaction_id", BigInteger()),
    ("rewind", "coalesce(c.rewind, false)", Boolean()),
    ("cache_miss", "coalesce(c.cache_miss, false)", Boolean()),
    ("past_ttl", "coalesce(c.past_ttl, false)", Boolean()),
    ("waited_seconds", "c.waited_seconds", Double()),
    ("input_tokens", "CAST(c.input_tokens AS bigint)", BigInteger()),
    (
        "cache_write_tokens",
        "CAST(c.cache_write_5m_tokens + c.cache_write_1h_tokens AS bigint)",
        BigInteger(),
    ),
    ("cache_read_tokens", "CAST(c.cache_read_tokens AS bigint)", BigInteger()),
    ("output_tokens", "CAST(c.output_tokens AS bigint)", BigInteger()),
    ("context_tokens", "c.context_tokens", Integer()),
    ("cost", "c.cost", Numeric()),
    ("position", "c.position", Integer()),
    ("work_unit_id", "l.work_unit_id", BigInteger()),
    ("segment_position", "c.segment_position", Integer()),
    ("wait_cause_code", "c.wait_cause_code", Text()),
    ("call_class_code", "c.call_class_code", Text()),
    ("avoidable_kind_code", "c.avoidable_kind_code", Text()),
)

_OF_ITS_CALL = ", ".join(
    f"{expression} AS {name}" for name, expression, _ in _OF_A_CALL
)

_CALLS = f"SELECT {_OF_ITS_CALL} FROM calls AS c LEFT JOIN launches AS l ON l.id = c.launch_id"

_UNCOLLECTED = """NOT EXISTS (
    SELECT FROM transcripts AS x
    WHERE x.session_id = s.conversation_id AND x.agent_id IS NULL
)"""
"""Whether the conversation of `s`, a Session, has no Transcript."""

# A stand-in reads its own Turn's token counts by their key, a Turn's one
# row of each kind: a lateral sub-select is parallel-restricted, which keeps
# every statement that reads tokens on one process, and a join to every
# Turn's totals, grouped, is read again for each stand-in where the plan
# loops over them.
_CALL = f"""
SELECT calls.*, calls.completed_at AS at, false AS estimate FROM ({_CALLS}) AS calls
UNION ALL
SELECT NULL, NULL, NULL, t.session_id, t.seq, coalesce(t.ended_at, t.started_at),
    NULL, NULL, NULL, NULL, NULL, NULL, false, false, false, NULL,
    coalesce(ki.tokens, 0), coalesce(kw.tokens, 0), coalesce(kr.tokens, 0),
    coalesce(ko.tokens, 0), NULL, t.cost, NULL,
    NULL, NULL, NULL, NULL, NULL, coalesce(t.ended_at, t.started_at), true
FROM turns AS t
JOIN sessions AS s ON s.id = t.session_id
LEFT JOIN token_counts AS ki ON ki.turn_id = t.id AND ki.token_kind_code = 'input'
LEFT JOIN token_counts AS kw
    ON kw.turn_id = t.id AND kw.token_kind_code = 'cache_write'
LEFT JOIN token_counts AS kr
    ON kr.turn_id = t.id AND kr.token_kind_code = 'cache_read'
LEFT JOIN token_counts AS ko ON ko.turn_id = t.id AND ko.token_kind_code = 'output'
WHERE {_UNCOLLECTED}
"""

_TURN = """
SELECT t.id AS turn_id, t.session_id, t.seq AS turn_seq, x.id AS transcript_id,
    t.started_at AS at, t.error IS NOT NULL AS failed, t.cost AS reported_cost,
    CAST(extract(epoch FROM t.ended_at - t.started_at) AS double precision) AS seconds
FROM turns AS t
JOIN sessions AS s ON s.id = t.session_id
LEFT JOIN transcripts AS x ON x.session_id = s.conversation_id AND x.agent_id IS NULL
"""

# A Call's own occurrences, each its kind, whether the Call has one, and the
# model a fallback's Call was answered by; each at the Call's completion.
_OCCURRED = (
    ("rewind", "c.rewind", "NULL"),
    ("cache_miss", "c.cache_miss", "NULL"),
    ("past_ttl", "c.past_ttl", "NULL"),
    ("model_fallback", "c.requested_model_code IS NOT NULL", "c.model_code"),
    ("max_tokens", "c.stop_reason_code = 'max_tokens'", "NULL"),
    ("refusal", "c.stop_reason_code = 'refusal'", "NULL"),
)
_OCCURRENCES = ",\n    ".join(
    f"('{kind}', {occurred}, {_ERROR[kind]}, {model})"
    for kind, occurred, model in _OCCURRED
)
_ANY_OCCURRED = " OR ".join(occurred for _, occurred, _ in _OCCURRED)

# What the other entities record, each under its Event Kind: a Call's own,
# its Compaction's; a Tool Call's; and a failed Hook Run's, held on the
# last Call of the Prompt whose run it ended. `source_id` is the id of the row
# that records it, and the detail's columns are those of its source. Each
# kind joins its own Call, `c` with its Launch `l`, inside its branch, and
# takes its moment from its own row: PostgreSQL pushes a condition on the
# union's columns into each branch, so that a conversation's or a window's
# condition bounds the scan of each kind's own rows, a Call's own
# occurrences' by the Call's completion.
_EVENT = f"""
SELECT e.id AS event_id, e.id AS source_id, e.kind_code, k.is_error, e.at, e.detail,
    NULL AS tool_code, NULL::integer AS saved_characters, NULL AS denial_kind_code,
    NULL AS hook_command, NULL AS trigger_code, NULL AS fallback_model_code,
    {_OF_ITS_CALL}
FROM events AS e
JOIN event_kinds AS k ON k.code = e.kind_code
JOIN calls AS c ON c.id = e.call_id
LEFT JOIN launches AS l ON l.id = c.launch_id
UNION ALL
SELECT NULL, c.id, 'compaction', {_ERROR["compaction"]}, m.at, NULL, NULL, NULL, NULL,
    NULL, m.trigger_code, NULL, {_OF_ITS_CALL}
FROM compactions AS m
JOIN calls AS c ON c.transcript_id = m.transcript_id AND c.compaction_id = m.id
LEFT JOIN launches AS l ON l.id = c.launch_id
UNION ALL
SELECT NULL, c.id, o.kind_code, o.is_error, c.completed_at, NULL, NULL, NULL, NULL, NULL,
    NULL, o.model_code, {_OF_ITS_CALL}
FROM calls AS c
LEFT JOIN launches AS l ON l.id = c.launch_id
CROSS JOIN LATERAL (VALUES
    {_OCCURRENCES}
) AS o (kind_code, occurred, is_error, model_code)
WHERE ({_ANY_OCCURRED}) AND o.occurred
UNION ALL
SELECT NULL, r.id, o.kind_code, o.is_error, coalesce(r.returned_at, r.requested_at), NULL,
    r.tool_code, o.saved_characters, o.denial_kind_code, NULL, NULL, NULL, {_OF_ITS_CALL}
FROM tool_calls AS r
JOIN calls AS c ON c.transcript_id = r.transcript_id AND c.id = r.call_id
LEFT JOIN launches AS l ON l.id = c.launch_id
CROSS JOIN LATERAL (VALUES
    ('output_saved', r.saved_characters IS NOT NULL, {_ERROR["output_saved"]},
        r.saved_characters, NULL),
    ('denied', r.denial_kind_code IS NOT NULL, {_ERROR["denied"]}, NULL,
        r.denial_kind_code)
) AS o (kind_code, occurred, is_error, saved_characters, denial_kind_code)
WHERE (r.saved_characters IS NOT NULL OR r.denial_kind_code IS NOT NULL) AND o.occurred
UNION ALL
SELECT NULL, h.id, 'hook_error', {_ERROR["hook_error"]}, c.completed_at, NULL, NULL, NULL,
    NULL, h.command, NULL, NULL, {_OF_ITS_CALL}
FROM hook_runs AS h
JOIN prompts AS p ON p.id = h.prompt_id
CROSS JOIN LATERAL (
    SELECT last.id FROM calls AS last
    WHERE last.transcript_id = p.transcript_id AND last.prompt_id = p.id
    ORDER BY last.position DESC LIMIT 1
) AS last
JOIN calls AS c
    ON c.transcript_id = p.transcript_id AND c.prompt_id = p.id AND c.id = last.id
LEFT JOIN launches AS l ON l.id = c.launch_id
WHERE h.failed
"""


def _source(name: str, sql: str, *columns: tuple[str, TypeEngine[Any]]) -> FromClause:
    return (
        text(sql)
        .columns(*(column(key, type_) for key, type_ in columns))
        .subquery(name)
    )


_OF_A_CALL_TYPED = tuple((name, type_) for name, _, type_ in _OF_A_CALL)

CALL = Fact(
    key="call",
    label="Calls",
    one="call",
    many="calls",
    source=_source(
        "call",
        _CALL,
        *_OF_A_CALL_TYPED,
        ("at", DateTime(timezone=True)),
        ("estimate", Boolean()),
    ),
    counts="calls",
    part="call",
)

TURN = Fact(
    key="turn",
    label="Pilot turns",
    one="Pilot turn",
    many="Pilot turns",
    source=_source(
        "turn",
        _TURN,
        ("turn_id", BigInteger()),
        ("session_id", Uuid()),
        ("turn_seq", Integer()),
        ("transcript_id", Uuid()),
        ("at", DateTime(timezone=True)),
        ("failed", Boolean()),
        ("reported_cost", Numeric()),
        ("seconds", Double()),
    ),
    counts="turns",
    part="pturn",
)

EVENT = Fact(
    key="event",
    label="Events",
    one="event",
    many="events",
    source=_source(
        "event",
        _EVENT,
        ("event_id", BigInteger()),
        ("source_id", BigInteger()),
        ("kind_code", Text()),
        ("is_error", Boolean()),
        ("at", DateTime(timezone=True)),
        *DETAIL,
        *_OF_A_CALL_TYPED,
    ),
    counts="events",
    shows=("event_kind", "event_error"),
)

WORK_UNIT = Fact(
    key="work_unit",
    label="Work units",
    one="work unit",
    many="work units",
    source=_source(
        "work_unit",
        "SELECT u.id AS work_unit_id, u.started_at AS at FROM work_units AS u",
        ("work_unit_id", BigInteger()),
        ("at", DateTime(timezone=True)),
    ),
    counts="units",
    part="work_unit",
)

FACTS = (CALL, TURN, EVENT, WORK_UNIT)

assert tuple(kind.code for kind in OCCURRENCES) == RECORDED_ELSEWHERE

# A main thread on no project (DB 540), a Session's on no project among
# them, with the start of its sitting: the first Call of the earliest such
# thread a chain of gaps under `:gap` seconds links it to, each gap from the
# last Call of the threads before to the next one's first (DB Transcripts,
# Transcript, `sitting_started_at`).
_SITTING = """
SELECT loose.id, max(loose.first_call_at) FILTER (WHERE loose.opens) OVER (
        ORDER BY loose.first_call_at, loose.id ROWS UNBOUNDED PRECEDING
    ) AS started_at
FROM (
    SELECT t.id, t.first_call_at, coalesce(
        t.first_call_at - max(t.last_call_at) OVER (
            ORDER BY t.first_call_at, t.id
            ROWS BETWEEN UNBOUNDED PRECEDING AND 1 PRECEDING
        ) >= make_interval(secs => :gap), true) AS opens
    FROM transcripts AS t
    WHERE t.agent_id IS NULL AND t.adopted_project_id IS NULL
        AND t.first_call_at IS NOT NULL
        AND NOT EXISTS (
            SELECT FROM launches AS l
            JOIN sessions AS s ON s.id = l.session_id
            WHERE l.transcript_id = t.id AND s.project_id IS NOT NULL
        )
) AS loose
"""

BY_SESSION = "by_session"
"""The join to a row's Session's project, work type and source."""

BY_THREAD = "by_thread"
"""The join to a row's thread's main thread and its adopted project."""


# A row's project, work type and source are read from two sets each
# statement resolves, one row per Session and one per thread, and nothing
# stored (D299): a Call reaches its Session through its Launch, a stand-in
# and a Turn their own, and a Call with no Launch its project through its
# thread. Each is a derived subquery and none a sub-select run for each row,
# which keeps a plan from going parallel; never a CTE read twice, which
# PostgreSQL stores and reads in one process.
def _by_session() -> FromClause:
    """Each Session's project, the work type it is for and whose work it is:
    a chat by its kind, a run of Chat's by its chat's kind, a job by its
    trigger, a clarification or research run, a claimed action, or a work
    item's run."""
    session = Session.__table__.alias("by_session_s")
    chat = Chat.__table__.alias("by_session_chat")
    run = StandaloneChatRun.__table__.alias("by_session_run")
    standalone = StandaloneChat.__table__.alias("by_session_standalone")
    work = Work.__table__.alias("by_session_work")
    clarification = ClarificationRun.__table__.alias("by_session_clarification")
    research = _assigned(ResearchAssignment.work_id, "by_session_research")
    claim = _assigned(ClaimAssignment.work_id, "by_session_claim")
    kind = session.c.kind_code
    clarifying = clarification.c.id.is_not(None)
    researching = research.c.work_id.is_not(None)
    work_type = case(
        (kind == "chat", "chat:" + cast(chat.c.kind_code, Text)),
        (kind == "conversation", "conversation"),
        (kind == "standalone", "standalone:" + cast(standalone.c.kind_code, Text)),
        (kind == "job", "job:" + cast(work.c.trigger_code, Text)),
        (clarifying, "clarification"),
        (researching, "research"),
        (claim.c.work_id.is_not(None), "claimed"),
        (kind == "work", "work"),
    )
    source = case(
        (kind.in_(("chat", "conversation")), "chat"),
        (kind == "standalone", "standalone"),
        (kind == "job", "pilot"),
        (clarifying, "pilot"),
        (researching, "pilot"),
        (kind == "work", "work"),
    )
    return (
        select(
            session.c.id,
            session.c.project_id,
            work_type.label("work_type"),
            source.label("source"),
        )
        .select_from(
            session.outerjoin(chat, chat.c.id == session.c.id)
            .outerjoin(run, run.c.id == session.c.id)
            .outerjoin(standalone, standalone.c.id == run.c.standalone_chat_id)
            .outerjoin(work, work.c.id == session.c.id)
            .outerjoin(clarification, clarification.c.id == session.c.id)
            .outerjoin(research, research.c.work_id == session.c.id)
            .outerjoin(claim, claim.c.work_id == session.c.id)
        )
        .subquery(BY_SESSION)
    )


def _assigned(work_id: InstrumentedAttribute[Any], name: str) -> FromClause:
    """Each Work an assignment names, once."""
    return select(work_id).group_by(work_id).subquery(name)


def _by_thread() -> FromClause:
    """Each thread's main thread, itself where it is one or is held with no
    main thread yet, and the project the main thread is adopted on."""
    thread = Transcript.__table__.alias("by_thread_t")
    main = Transcript.__table__.alias("by_thread_main")
    main_id = func.coalesce(thread.c.main_id, thread.c.id)
    return (
        select(thread.c.id, main_id.label("main_id"), main.c.adopted_project_id)
        .select_from(thread.outerjoin(main, main.c.id == main_id))
        .subquery(BY_THREAD)
    )


def _own_thread() -> Join:
    thread = Transcript.__table__.alias("own_thread")
    own = select(
        thread.c.id, thread.c.id.label("main_id"), thread.c.adopted_project_id
    ).subquery(BY_THREAD)
    return Join(BY_THREAD, own, lambda row: own.c.id == row["transcript_id"])


OWN_THREAD = _own_thread()
"""The join `BY_THREAD` of rows whose thread is a main thread, as a Launch's
is (DB 536): the thread itself, which needs no other found."""


_session = Session.__table__.alias("session")
_session_kind = SessionKind.__table__.alias("session_kind")
_turn = Turn.__table__.alias("pturn")
_author = User.__table__.alias("author")
_work = Work.__table__.alias("work")
_item = Item.__table__.alias("item")
_chat = Chat.__table__.alias("chat")
_by_session_set = _by_session()
_by_thread_set = _by_thread()
_thread = Transcript.__table__.alias("thread")
_main = Transcript.__table__.alias("main")
_project = Project.__table__.alias("project")
_environment = Environment.__table__.alias("environment")
_repository = Repository.__table__.alias("repository")
_quota_week = QuotaWeek.__table__.alias("quota_week")
_compaction = Compaction.__table__.alias("compaction")
_segment = Segment.__table__.alias("segment")


def own_joins(sitting_gap: timedelta) -> tuple[Join, ...]:
    """The joins of Pilot's own record and the collector's facts; a sitting
    ends at a gap of `sitting_gap` or more."""
    sitting = (
        text(_SITTING)
        .bindparams(gap=sitting_gap.total_seconds())
        .columns(column("id", Uuid()), column("started_at", DateTime(timezone=True)))
        .subquery("sitting")
    )
    return (
        Join("session", _session, lambda row: _session.c.id == row["session_id"]),
        Join(
            "session_kind",
            _session_kind,
            lambda row: _session_kind.c.code == row.to("session").c.kind_code,
        ),
        Join(
            "turn",
            _turn,
            lambda row: and_(
                _turn.c.session_id == row["session_id"],
                _turn.c.seq == row["turn_seq"],
            ),
        ),
        Join(
            "author",
            _author,
            lambda row: _author.c.id == row.to("turn").c.author_user_id,
        ),
        Join("work", _work, lambda row: _work.c.id == row["session_id"]),
        # A Work is its Item, by its id.
        Join("item", _item, lambda row: _item.c.id == row.to("work").c.id),
        Join("chat", _chat, lambda row: _chat.c.id == row["session_id"]),
        Join(
            BY_SESSION,
            _by_session_set,
            lambda row: _by_session_set.c.id == row["session_id"],
        ),
        Join("thread", _thread, lambda row: _thread.c.id == row["transcript_id"]),
        Join(
            BY_THREAD,
            _by_thread_set,
            lambda row: _by_thread_set.c.id == row["transcript_id"],
        ),
        Join("main", _main, lambda row: _main.c.id == _main_id(row)),
        Join(
            "project",
            _project,
            lambda row: (
                _project.c.id
                == func.coalesce(
                    row.to(BY_SESSION).c.project_id,
                    row.to(BY_THREAD).c.adopted_project_id,
                )
            ),
        ),
        Join(
            "environment",
            _environment,
            lambda row: (
                _environment.c.id
                == func.coalesce(
                    row.to("main").c.environment_id, row.to("session").c.environment_id
                )
            ),
        ),
        Join(
            "repository",
            _repository,
            lambda row: _repository.c.id == row.to("thread").c.repository_id,
        ),
        Join(
            "quota_week",
            _quota_week,
            lambda row: and_(
                _quota_week.c.starts_at == _week_start(row["at"]),
                row["at"] < _quota_week.c.ends_at,
            ),
        ),
        Join("sitting", sitting, lambda row: sitting.c.id == _main_id(row)),
        Join(
            "compaction",
            _compaction,
            lambda row: _compaction.c.id == row["compaction_id"],
        ),
        Join(
            "segment",
            _segment,
            lambda row: and_(
                _segment.c.transcript_id == row["transcript_id"],
                _segment.c.position == row["segment_position"],
            ),
        ),
    )


def _main_id(row: Row) -> ColumnElement[Any]:
    return row.to(BY_THREAD).c.main_id


_week_starts = QuotaWeek.__table__.alias("week_starts")
_WEEK_STARTS = select(
    func.array_agg(
        aggregate_order_by(_week_starts.c.starts_at, _week_starts.c.starts_at)
    )
).scalar_subquery()
"""The quota weeks' starts, in order: a read the statement runs once, not
once a row."""


def _week_start(at: ColumnElement[Any]) -> ColumnElement[Any]:
    """The latest start of a quota week at or before `at`, found by a binary
    search of the weeks' starts, none before the first; the week holds `at`
    where `at` is before its end. An equality, which PostgreSQL joins by a
    hash or a merge, where a test of the moment against each week's bounds
    compares every row with every week."""
    return _WEEK_STARTS[func.width_bucket(at, _WEEK_STARTS)]


def version_joins(component: Component) -> tuple[Join, Join]:
    """The joins from a row's Launch to the version of `component` it ran
    with, one at most (DB 541): its Launch Component, then the version. The
    joins hold the Component's code, never the row, which the session that
    read it lets go while the process keeps the catalogue."""
    code = component.code
    used = LaunchComponent.__table__.alias(f"used_{code}")
    version = ComponentVersion.__table__.alias(version_join(code))
    return (
        Join(
            used.name,
            used,
            lambda row: and_(
                used.c.launch_id == row["launch_id"],
                used.c.component_code == code,
            ),
        ),
        Join(
            version.name,
            version,
            lambda row: version.c.id == row.to(used.name).c.component_version_id,
        ),
    )


def version_join(component_code: str) -> str:
    """The key of the join that reaches the version of the Component a
    row's Launch ran with."""
    return f"version_{component_code}"


def unit_join(hop: int) -> str:
    """The key of the join that reaches the Work Unit `hop` steps up from a
    row's own, 0 being its own."""
    return "unit" if hop == 0 else f"unit_{hop}"


def unit_joins(hops: int) -> tuple[Join, ...]:
    """The joins from a row to its Work Unit and to each unit that sits
    above it, up to `hops` steps up, one each: a step reaches the unit the
    one below it sits in."""
    return tuple(_up(hop) for hop in range(hops + 1))


def _up(hop: int) -> Join:
    table = WorkUnit.__table__.alias(unit_join(hop))
    if hop == 0:
        return Join(table.name, table, lambda row: table.c.id == row["work_unit_id"])
    below = unit_join(hop - 1)
    return Join(table.name, table, lambda row: table.c.id == row.to(below).c.part_of_id)


def subtree(units: ColumnElement[Any], hops: int) -> ColumnElement[Any]:
    """The Work Units that are one of `units`, one array, or sit in one up to
    `hops` steps up, one array: a read the statement runs once, so that a
    condition on a row's own Work Unit among them is read by an index."""
    steps = [WorkUnit.__table__.alias(f"within_{hop}") for hop in range(hops + 1)]
    source: FromClause = steps[0]
    for below, above in zip(steps, steps[1:], strict=False):
        source = source.outerjoin(above, above.c.id == below.c.part_of_id)
    return _array(
        select(func.array_agg(steps[0].c.id))
        .select_from(source)
        .where(or_(*(step.c.id == any_(units) for step in steps)))
        .scalar_subquery(),
        steps[0].c.id.type,
    )


def turn_sessions(turns: ColumnElement[Any]) -> ColumnElement[Any]:
    """The Sessions of the Turns `turns`, one array: a read the statement
    runs once, so that a condition on a row's Session among them is read by
    an index."""
    table = Turn.__table__.alias("turned")
    return _array(
        select(func.array_agg(table.c.session_id))
        .where(table.c.id == any_(turns))
        .scalar_subquery(),
        table.c.session_id.type,
    )


def _array(read: ColumnElement[Any], of: TypeEngine[Any]) -> ColumnElement[Any]:
    """`read`, a sub-select of one array, as an expression: `ANY` over a
    bare sub-select compares with each of its rows, not each element."""
    return cast(read, ARRAY(of))


def launched(rows: FromClause, name: str) -> FromClause:
    """`rows`, each holding a Call's `launch_id`, with its Launch's
    `work_unit_id`: the Launch read once a row of `rows`, not once a Call."""
    launches = Launch.__table__.alias("launched")
    return (
        select(*rows.c, launches.c.work_unit_id)
        .select_from(rows.join(launches, launches.c.id == rows.c.launch_id))
        .subquery(name)
    )


def measure_join(measure_code: str) -> str:
    """The key of the join that reaches a row's Work Unit's figure of the
    Unit Measure."""
    return f"measure_{measure_code}"


def unit_measure_join(measure_code: str) -> Join:
    """The join from a row's Work Unit to its figure of the Unit Measure,
    one at most (its key). It holds the measure's code, never its row,
    which the session that read it lets go while the process keeps the
    catalogue."""
    table = WorkUnitMeasure.__table__.alias(measure_join(measure_code))
    return Join(
        table.name,
        table,
        lambda row: and_(
            table.c.work_unit_id == row["work_unit_id"],
            table.c.measure_code == measure_code,
        ),
    )
