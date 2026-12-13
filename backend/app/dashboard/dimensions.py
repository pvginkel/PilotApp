"""The dimensions Pilot's code declares, over Pilot's own record, the
collector's facts and the labeller's labels (F154.4), and those the record's
rows give: a version dimension per Component, with the marker of its
versions, a part per Work Unit Kind the labeller declares, and a
vocabulary's rows as a dimension's values.

A Work Unit Kind's part is a row's unit of that kind: its own Work Unit, or
the nearest one it sits in. The nesting is the drill's order: from a kind's
row to the first kind by its place that sits in it, from one that none sits
in to the conversation, and from a row with none to the Work Unit itself.

Where the prototype coded the workflow, one rule serves every kind and names
none (F154.4): each kind lies along an order, its units by their start, so
that the units of one parent stand in the order of their start; a row is
work done again where its Work Unit has a rework kind, any; and the role a
series' outliers are judged among and whose configuration a marker follows
is the Work Unit's `role`.

A dimension's key is the mockup's where the mockup has the dimension
(`design/mockup/dashboard/state.js`), so that a state written there reads
here. The local time's three are derived in the zone given, and a sitting
ends at the gap the joins were made with (DB decision 80.3).

A Pilot session, a Pilot turn, a conversation and a Call are named from
what Pilot records, each with its time: a Session its work item's or job's
number and title, "#12 Rework the tabs", else its kind's name, a chat's by
the chat's kind, "Project chat", from its start; a Turn its number and why
it was sent, "Turn 3 · brief", from its start; a thread a sub-agent's type
and the task it was given, "code-writer · Review phase 3", or "Main
thread", at its first Call; a Call its place in its thread, "Call 12", at
its end.
"""

import re
from collections.abc import Collection, Sequence
from dataclasses import replace
from typing import Any

from sqlalchemy import (
    ColumnElement,
    Date,
    FromClause,
    Integer,
    Text,
    any_,
    case,
    cast,
    exists,
    extract,
    func,
    literal,
    or_,
    select,
)

from app.dashboard.catalogue import (
    Dimension,
    Marker,
    Narrows,
    Path,
    Row,
    Start,
    Thing,
    Value,
)
from app.dashboard.facts import (
    BY_SESSION,
    CALL,
    EVENT,
    subtree,
    turn_sessions,
    unit_join,
    version_join,
)
from app.models import (
    Chat,
    Component,
    DoneCause,
    Item,
    Project,
    ProjectTransition,
    Session,
    SessionKind,
    Transcript,
    Turn,
    UnitOutcome,
    WorkUnit,
    WorkUnitKind,
)
from app.models.reference import (
    ChatKind,
    ProjectState,
    StandaloneChatKind,
    TransitionKind,
    TurnCause,
    WorkTrigger,
)

_CALL_FIGURES = ("cost", "tokens", "ctx", "waited", "took")
"""What an item that is one Call carries."""

_ITEM_FIGURES = ("calls", "cost", "tokens", "misses", "miss_cost", "ctx")
"""What an item of a part that holds Calls carries."""

_TURN_FIGURES = (*_ITEM_FIGURES, "turn_time", "reported_cost", "failed_turns")

SOURCES = (
    Value("work", "Work items", "A work item's run"),
    Value(
        "pilot",
        "Pilot's jobs and runs",
        "A job, a clarification run or a research run",
    ),
    Value(
        "chat", "Pilot's chats", "A project's chat, a definition chat or a conversation"
    ),
    Value("standalone", "Chat", "A chat in an environment or a chat with Pilot"),
)


def _chat_name(kind: ChatKind) -> str:
    return f"{kind.value.capitalize()} chat"


_STANDALONE_NAMES = {
    StandaloneChatKind.ENVIRONMENT: "Chat in an environment",
    StandaloneChatKind.PILOT: "Chat with Pilot",
}

WORK_TYPES = (
    *(Value(f"chat:{kind.value}", _chat_name(kind)) for kind in ChatKind),
    Value("conversation", "Conversation"),
    *(
        Value(f"standalone:{kind.value}", _STANDALONE_NAMES[kind])
        for kind in StandaloneChatKind
    ),
    *(
        Value(f"job:{trigger.value}", f"Job: {trigger.value.replace('_', ' ')}")
        for trigger in WorkTrigger
    ),
    Value("clarification", "Clarification run"),
    Value("research", "Research run"),
    Value("claimed", "Claimed action"),
    Value("work", "Work item"),
)

_WEEKDAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")

_SESSIONS = Session.__table__
_TURNS = Turn.__table__
_THREADS = Transcript.__table__
_UNITS = WorkUnit.__table__
_PROJECTS = Project.__table__
_ITEMS = Item.__table__
_CHATS = Chat.__table__
_SESSION_KINDS = SessionKind.__table__

_FOLDER = func.coalesce(
    _PROJECTS.c.slug, literal("draft-", Text) + cast(_PROJECTS.c.number, Text)
)
"""A project's folder as `app.engine.paths.folder` names it: its slug, else
`draft-<number>`."""

_PAGES = literal("/projects/", Text) + _FOLDER
"""A project's page in the app, at its folder."""

_PROJECT = Thing(
    key=_PROJECTS.c.id,
    ended=_PROJECTS.c.state_code == ProjectState.FINISHED.value,
    name=func.coalesce(_PROJECTS.c.name, _FOLDER),
    at=_PROJECTS.c.created_at,
    page=_PAGES,
    texts=(_FOLDER,),
    card=_PROJECTS.c.ticket,
    project=_PROJECTS.c.id,
    ended_at=case(
        (
            _PROJECTS.c.state_code == ProjectState.FINISHED.value,
            select(func.max(ProjectTransition.at))
            .where(
                ProjectTransition.project_id == _PROJECTS.c.id,
                ProjectTransition.kind_code == TransitionKind.FINISHED,
            )
            .scalar_subquery(),
        )
    ),
)
"""A project has ended once it is finished, at its latest finish; its page
is its timeline. It is named by its name, its folder where it has none yet,
and found by either or by its card."""


def _session_page(under: str) -> ColumnElement[Any]:
    """A Session's page under its project's, `<project's page>/<under>/<id>`."""
    project = select(_PAGES).where(_PROJECTS.c.id == _SESSIONS.c.project_id)
    return (
        project.scalar_subquery()
        + literal(f"/{under}/", Text)
        + cast(_SESSIONS.c.id, Text)
    )


def _words(first: str, *rest: ColumnElement[Any] | str) -> ColumnElement[Any]:
    """The words one after the other, none where any is none."""
    written: ColumnElement[Any] = literal(first, Text)
    for part in rest:
        written = written + (part if isinstance(part, str) else cast(part, Text))
    return written


def _name_of_session(
    of_an_item: ColumnElement[bool],
    seq: ColumnElement[Any],
    title: ColumnElement[Any],
    chat: ColumnElement[Any],
    kind: ColumnElement[Any],
) -> ColumnElement[Any]:
    """A Session's name: its work item's number and title where it runs
    one, a chat's kind, else its kind's name."""
    return case(
        (of_an_item, func.concat_ws(" ", _words("#", seq), title)),
        *((chat == one.value, _chat_name(one)) for one in ChatKind),
        else_=kind,
    )


def _of_its_item(column: ColumnElement[Any]) -> ColumnElement[Any]:
    """The `column` of the work item a Session runs, which has its id."""
    return select(column).where(_ITEMS.c.id == _SESSIONS.c.id).scalar_subquery()


_SEQ = _of_its_item(_ITEMS.c.seq)

_SESSION = Thing(
    key=_SESSIONS.c.id,
    ended=or_(
        _SESSIONS.c.ended_at.is_not(None),
        exists(
            select(_ITEMS.c.id).where(
                _ITEMS.c.id == _SESSIONS.c.id, _ITEMS.c.done_at.is_not(None)
            )
        ),
    ),
    page=case(
        (
            exists(select(_ITEMS.c.id).where(_ITEMS.c.id == _SESSIONS.c.id)),
            _session_page("sessions"),
        ),
        (_SESSIONS.c.kind_code == "conversation", _session_page("conversations")),
    ),
    name=_name_of_session(
        _SEQ.is_not(None),
        _SEQ,
        _of_its_item(_ITEMS.c.title),
        select(cast(_CHATS.c.kind_code, Text))
        .where(_CHATS.c.id == _SESSIONS.c.id)
        .scalar_subquery(),
        select(_SESSION_KINDS.c.name)
        .where(_SESSION_KINDS.c.code == _SESSIONS.c.kind_code)
        .scalar_subquery(),
    ),
    at=_SESSIONS.c.created_at,
    number=_SEQ,
    project=_SESSIONS.c.project_id,
    ended_at=func.coalesce(_of_its_item(_ITEMS.c.done_at), _SESSIONS.c.ended_at),
    outcome=func.coalesce(
        select(DoneCause.name)
        .join(_ITEMS, _ITEMS.c.done_cause_code == DoneCause.code)
        .where(_ITEMS.c.id == _SESSIONS.c.id)
        .scalar_subquery(),
        case((_SESSIONS.c.ended_at.is_not(None), cast(_SESSIONS.c.state_code, Text))),
    ),
)
"""A Session of Pilot's has ended once it is closed, or once the work item
it runs, which has its id, is done: then, and as its item's done cause
names it, else as its Session's state does. A work item's has its session
log for its page, and a conversation's its transcript; a chat's has none. A
work item's is found by its title or by its number among its project's
items."""

_SESSION_START = Start(
    path=lambda row: row.to("session").c.created_at,
    key=_SESSIONS.c.id,
    at=_SESSIONS.c.created_at,
)
"""A Session of Pilot's starts where it was created."""

_TURN_START = Start(
    path=lambda row: row.to("turn").c.started_at,
    key=_TURNS.c.id,
    at=_TURNS.c.started_at,
)

_THREAD_START = Start(
    path=lambda row: row.to("thread").c.first_call_at,
    key=_THREADS.c.id,
    at=_THREADS.c.first_call_at,
    whole=(CALL.key, EVENT.key),
)
"""A conversation starts at its first Call: a Call's and an Event's thread
has one, a Turn's conversation may have none."""


def _of_sessions(row: Row, sessions: ColumnElement[Any]) -> ColumnElement[bool]:
    return row["session_id"] == any_(sessions)


def _of_turns(row: Row, turns: ColumnElement[Any]) -> ColumnElement[bool]:
    return row["session_id"] == any_(turn_sessions(turns))


def _of_threads(row: Row, threads: ColumnElement[Any]) -> ColumnElement[bool]:
    return row["transcript_id"] == any_(threads)


def _of_units(row: Row, units: ColumnElement[Any]) -> ColumnElement[bool]:
    return row["work_unit_id"] == any_(units)


ROLE = "role"
"""The dimension of the role a Work Unit was carried out in: a series'
outliers are judged among the items of one value of it, and the marker of a
role's configuration follows each value's."""

CONFIGURATION = "model"
"""The key of the marker of a role's configuration, the mockup's."""

SEGMENT_KIND = "segment_kind"
"""The dimension a lane's runs are colored by where the view names no color
the Calls carry."""


def _flag(path: Path) -> Path:
    """A two-valued dimension's key, 1 or 0, none read as 0."""
    return lambda row: cast(func.coalesce(path(row), False), Integer)


def _two(yes: str, no: str) -> tuple[Value, Value]:
    return (Value("1", yes), Value("0", no))


def _session_name(row: Row) -> ColumnElement[Any]:
    item = row.to("item")
    return _name_of_session(
        item.c.id.is_not(None),
        item.c.seq,
        item.c.title,
        cast(row.to("chat").c.kind_code, Text),
        row.to("session_kind").c.name,
    )


def _turn_name(row: Row) -> ColumnElement[Any]:
    turn = row.to("turn")
    cause = func.replace(cast(turn.c.cause_code, Text), "_", " ")
    return _words("Turn ", turn.c.seq, " · ", cause)


def _conversation_name(row: Row) -> ColumnElement[Any]:
    return conversation_name(row.to("thread"))


def conversation_name(thread: FromClause) -> ColumnElement[Any]:
    """A thread's name: a sub-agent's type and its task, or "Main thread"."""
    given = func.concat_ws(" · ", thread.c.agent_type, thread.c.description)
    return case(
        (
            thread.c.agent_id.is_not(None),
            func.coalesce(func.nullif(given, ""), "Sub-agent"),
        ),
        (thread.c.id.is_not(None), "Main thread"),
    )


def own_dimensions(zone: str) -> tuple[Dimension, ...]:
    """Pilot's own dimensions and the collector's, the local time's derived
    in `zone`."""

    def local(row: Row) -> ColumnElement[Any]:
        return func.timezone(literal(zone, literal_execute=True), row["at"])

    return (
        # The parts: a project, a Session of Pilot's, its Turn, a thread, a
        # Call; off every project a sitting, a thread, a Call; and the Work
        # Unit a Call's Launch carried out.
        Dimension(
            key="project",
            label="Project",
            group="part",
            line="The project a Session of Pilot's worked, or the adopted one a thread is of",
            path=lambda row: row.to("project").c.id,
            name=lambda row: row.to("project").c.name,
            null="(No project)",
            one="project",
            many="projects",
            next="psession",
            next_null="sitting",
            figures=_ITEM_FIGURES,
            thing=_PROJECT,
        ),
        Dimension(
            key="psession",
            label="Pilot session",
            group="part",
            line="A Session Pilot ran: a chat, a conversation, a job or a work item's run",
            path=lambda row: row["session_id"],
            name=_session_name,
            at=lambda row: row.to("session").c.started_at,
            start=_SESSION_START,
            narrows=_of_sessions,
            null="(No Pilot session)",
            one="Pilot session",
            many="Pilot sessions",
            next="pturn",
            next_null="conversation",
            figures=_ITEM_FIGURES,
            thing=_SESSION,
        ),
        Dimension(
            key="pturn",
            label="Pilot turn",
            group="part",
            line="A Turn of a Session of Pilot's: one message sent and what it set off",
            path=lambda row: row.to("turn").c.id,
            name=_turn_name,
            at=lambda row: row.to("turn").c.started_at,
            start=_TURN_START,
            narrows=_of_turns,
            null="(No Pilot turn)",
            one="Pilot turn",
            many="Pilot turns",
            next="conversation",
            figures=_TURN_FIGURES,
        ),
        Dimension(
            key="sitting",
            label="Sitting",
            group="part",
            line=(
                "The threads on no project that follow each other within the "
                "sitting's gap, by the first one's first Call"
            ),
            path=lambda row: row.to("sitting").c.started_at,
            null="(No sitting)",
            one="sitting",
            many="sittings",
            next="conversation",
            figures=_ITEM_FIGURES,
        ),
        Dimension(
            key="conversation",
            label="Conversation",
            group="part",
            line="One transcript: a main thread, or one sub-agent's",
            path=lambda row: row["transcript_id"],
            name=_conversation_name,
            at=lambda row: row.to("thread").c.first_call_at,
            start=_THREAD_START,
            narrows=_of_threads,
            null="(No transcript)",
            one="conversation",
            many="conversations",
            next="call",
            figures=_ITEM_FIGURES,
        ),
        Dimension(
            key="call",
            label="Call",
            group="part",
            line="One billed call to the model",
            path=lambda row: row["call_id"],
            name=lambda row: _words("Call ", row["position"]),
            at=lambda row: row["completed_at"],
            null="(Estimate: no transcript)",
            one="call",
            many="calls",
            figures=_CALL_FIGURES,
            shows=(
                "model",
                "effort",
                "miss",
                "miss_cause",
                "rewind",
                "compaction",
                "estimate",
            ),
        ),
        Dimension(
            key="work_unit",
            label="Work unit",
            group="part",
            line=(
                "A piece of work the labeller recognised: a Call's the lowest "
                "one its Launch carried out"
            ),
            path=lambda row: row["work_unit_id"],
            name=lambda row: row.to("unit").c.title,
            start=Start(
                path=lambda row: row.to("unit").c.started_at,
                key=_UNITS.c.id,
                at=_UNITS.c.started_at,
                whole=(),
            ),
            narrows=_of_units,
            null="(No work unit)",
            one="work unit",
            many="work units",
            next="conversation",
            next_null="psession",
            figures=_ITEM_FIGURES,
        ),
        # Pilot's own attributes.
        Dimension(
            key="source",
            label="Source",
            group="attribute",
            line=(
                "Whose work a Session of Pilot's is: a work item's run, "
                "Pilot's own jobs and runs, Pilot's chats, or a chat of Chat's"
            ),
            path=lambda row: row.to(BY_SESSION).c.source,
            null="(Outside Pilot)",
            values=SOURCES,
        ),
        Dimension(
            key="work_type",
            label="Work type",
            group="attribute",
            line=(
                "What a Session of Pilot's is for: a chat by its kind, a job by "
                "its trigger, a clarification or research run, a claimed "
                "action, or a work item's run"
            ),
            path=lambda row: row.to(BY_SESSION).c.work_type,
            null="(Outside Pilot)",
            values=WORK_TYPES,
            next="psession",
        ),
        Dimension(
            key="session_kind",
            label="Session kind",
            group="attribute",
            line="The kind of the Session of Pilot's",
            path=lambda row: row.to("session").c.kind_code,
            null="(Outside Pilot)",
            next="psession",
        ),
        Dimension(
            key="turn_cause",
            label="Turn cause",
            group="attribute",
            line="Why Pilot sent the Turn",
            path=lambda row: cast(row.to("turn").c.cause_code, Text),
            null="(No Pilot turn)",
            values=tuple(
                Value(cause.value, cause.value.replace("_", " ").capitalize())
                for cause in TurnCause
            ),
        ),
        Dimension(
            key="person",
            label="Person",
            group="attribute",
            line="Whose message the Turn was",
            path=lambda row: row.to("author").c.id,
            name=lambda row: row.to("author").c.name,
            null="(Pilot's own turn)",
        ),
        Dimension(
            key="failed",
            label="Failed turn",
            group="attribute",
            line="Whether the Turn ended on an error",
            path=_flag(lambda row: row.to("turn").c.error.is_not(None)),
            values=_two("Failed turn", "Turn OK"),
        ),
        Dimension(
            key="environment",
            label="Environment",
            group="attribute",
            line="The environment the thread ran in, else the Session's",
            path=lambda row: row.to("environment").c.id,
            name=lambda row: row.to("environment").c.name,
            null="(No environment)",
        ),
        Dimension(
            key="repository",
            label="Repository",
            group="attribute",
            line="The repository the thread worked in",
            path=lambda row: row.to("repository").c.id,
            name=lambda row: row.to("repository").c.name,
            null="(No repository)",
        ),
        # The collector's facts of a thread and of a Call.
        Dimension(
            key="agent_type",
            label="Agent type",
            group="attribute",
            line="A sub-agent's type, as Claude Code names it",
            path=lambda row: row.to("thread").c.agent_type,
            null="(Main thread)",
        ),
        Dimension(
            key="sub",
            label="Sub-agent",
            group="attribute",
            line="Whether the thread is a sub-agent's",
            path=_flag(lambda row: row.to("thread").c.agent_id.is_not(None)),
            values=_two("Sub-agent", "Main thread"),
        ),
        Dimension(
            key="model",
            label="Model",
            group="attribute",
            line="The model that answered the Call",
            path=lambda row: row["model_code"],
            null="(Estimate: no model)",
        ),
        Dimension(
            key="effort",
            label="Effort",
            group="attribute",
            line="The Call's reasoning effort, as Claude Code wrote it",
            path=lambda row: row["effort"],
            null="(No effort)",
        ),
        Dimension(
            key="stop_reason",
            label="Stop reason",
            group="attribute",
            line="Why the response ended, where it was not the ordinary end",
            path=lambda row: row["stop_reason_code"],
            null="(Ordinary end)",
        ),
        Dimension(
            key="miss",
            label="Cache miss",
            group="attribute",
            line="The Call wrote again what its predecessor left cached",
            path=_flag(lambda row: row["cache_miss"]),
            values=_two("Cache miss", "No miss"),
        ),
        Dimension(
            key="miss_cause",
            label="Miss cause",
            group="attribute",
            line="Why the Call's cache was missed, as the collector reads it",
            path=lambda row: row["miss_cause_code"],
            null="(No cause)",
        ),
        Dimension(
            key="past_ttl",
            label="Wait past the cache's lifetime",
            group="attribute",
            line=("The Call waited longer than the cache its predecessor wrote lives"),
            path=_flag(lambda row: row["past_ttl"]),
            values=_two("Past the lifetime", "Within it"),
        ),
        Dimension(
            key="rewind",
            label="Rewind",
            group="attribute",
            line=(
                "The Call's predecessor is an older Call than the one before "
                "it in its thread"
            ),
            path=_flag(lambda row: row["rewind"]),
            values=_two("Rewind", "No rewind"),
        ),
        Dimension(
            key="compaction",
            label="Compaction",
            group="attribute",
            line="The Call follows a compaction of its thread's context",
            path=_flag(lambda row: row["compaction_id"].is_not(None)),
            values=_two("Compaction", "No compaction"),
        ),
        Dimension(
            key="compact_trigger",
            label="Compaction trigger",
            group="attribute",
            line="The occasion of the compaction the Call follows",
            path=lambda row: row.to("compaction").c.trigger_code,
            null="(No compaction)",
        ),
        Dimension(
            key="estimate",
            label="Estimate",
            group="attribute",
            line=(
                "A Turn standing in for the Calls of a conversation never "
                "collected, with the Turn's own reported cost and tokens"
            ),
            path=_flag(lambda row: row["estimate"]),
            values=_two("Estimate", "Measured"),
        ),
        Dimension(
            key="event_kind",
            label="Event kind",
            group="attribute",
            line="The kind of the event",
            path=lambda row: row["kind_code"],
        ),
        Dimension(
            key="event_error",
            label="Error event",
            group="attribute",
            line="Whether the event's kind counts as an error",
            path=_flag(lambda row: row["is_error"]),
            values=_two("Error", "Not an error"),
        ),
        # The labeller's labels of a Call, and of its Work Unit.
        Dimension(
            key="call_class",
            label="Call class",
            group="attribute",
            line="What the Call did, as the labeller classes it",
            path=lambda row: row["call_class_code"],
            null="(Not classed)",
        ),
        Dimension(
            key="avoidable_kind",
            label="Avoidable kind",
            group="attribute",
            line="Why the Call need not have been made, as the labeller reads it",
            path=lambda row: row["avoidable_kind_code"],
            null="(Not avoidable)",
        ),
        Dimension(
            key="wait_cause",
            label="Wait cause",
            group="attribute",
            line="What the thread waited on before the Call, as the labeller reads it",
            path=lambda row: row["wait_cause_code"],
            null="(No wait cause)",
        ),
        Dimension(
            key=SEGMENT_KIND,
            label="Segment kind",
            group="attribute",
            line=(
                "What the thread was doing in the stretch the Call falls in, "
                "as the labeller reads it"
            ),
            path=lambda row: row.to("segment").c.kind_code,
            null="(No segment)",
        ),
        Dimension(
            key="role",
            label="Role",
            group="attribute",
            line="The role the Work Unit was carried out in, as the labeller names it",
            path=lambda row: row.to("unit").c.role,
            null="(No role)",
        ),
        Dimension(
            key="round",
            label="Round",
            group="attribute",
            line="The Work Unit's round among the units that repeat it, from 1",
            path=lambda row: row.to("unit").c.round,
            null="(No round)",
        ),
        Dimension(
            key="variant",
            label="Variant",
            group="attribute",
            line="The labeller's finer name of the Work Unit within its kind",
            path=lambda row: row.to("unit").c.variant,
            null="(No variant)",
        ),
        Dimension(
            key="outcome",
            label="Outcome",
            group="attribute",
            line="How the Work Unit ended",
            path=lambda row: row.to("unit").c.outcome_code,
            null="(No outcome)",
        ),
        Dimension(
            key="rework_kind",
            label="Rework kind",
            group="attribute",
            line="Of which sort the Work Unit is work done again, where it is",
            path=lambda row: row.to("unit").c.rework_kind_code,
            null="(Not rework)",
        ),
        Dimension(
            key="rework",
            label="Rework",
            group="attribute",
            line="Whether the Work Unit is work done again, of any rework kind",
            path=_flag(lambda row: row.to("unit").c.rework_kind_code.is_not(None)),
            values=_two("Rework", "Not rework"),
        ),
        # Time, the local ones in the zone.
        Dimension(
            key="qweek",
            label="Quota week",
            group="time",
            line="The subscription's seven-day window the moment falls in, by its start",
            path=lambda row: row.to("quota_week").c.starts_at,
            null="(No quota week)",
            next="day",
            unit="quota_week",
        ),
        Dimension(
            key="day",
            label="Day",
            group="time",
            line=f"The day in {zone}",
            path=lambda row: cast(local(row), Date),
            unit="day",
        ),
        Dimension(
            key="weekday",
            label="Weekday",
            group="time",
            line=f"The day of the week in {zone}",
            path=lambda row: cast(extract("isodow", local(row)), Integer),
            values=tuple(
                Value(str(day), name, position=day)
                for day, name in enumerate(_WEEKDAYS, start=1)
            ),
        ),
        Dimension(
            key="hod",
            label="Hour of day",
            group="time",
            line=f"The hour of the day in {zone}",
            path=lambda row: cast(extract("hour", local(row)), Integer),
        ),
        # A part along its own axis.
        Dimension(
            key="session_start",
            label="Pilot session, in the order created",
            group="order",
            line="The Sessions of Pilot's by when each was created",
            path=lambda row: row["session_id"],
            null="(No Pilot session)",
            base="psession",
            axis=lambda row: row.to("session").c.created_at,
            start=_SESSION_START,
            narrows=_of_sessions,
            next="pturn",
        ),
        Dimension(
            key="turn_seq",
            label="Pilot turn, in the order sent",
            group="order",
            line="The Turns of Pilot's by when each was sent",
            path=lambda row: row.to("turn").c.id,
            null="(No Pilot turn)",
            base="pturn",
            axis=lambda row: row.to("turn").c.started_at,
            start=_TURN_START,
            narrows=_of_turns,
            next="conversation",
        ),
    )


def _slug(code: str) -> str:
    """A code in the letters a state's part takes."""
    return re.sub(r"[^a-z0-9]+", "_", code.lower()).strip("_")


def version_keys(components: Sequence[Component]) -> dict[str, str]:
    """The key of each Component's version dimension, by its code: the code
    in the letters a state's part takes, and a number after it where two
    codes read alike."""
    keys: dict[str, str] = {}
    for component in sorted(components, key=lambda component: component.code):
        key = f"{_slug(component.code)}_version"
        alike = sum(
            1 for taken in keys.values() if re.fullmatch(rf"{key}(_\d+)?", taken)
        )
        keys[component.code] = key if not alike else f"{key}_{alike + 1}"
    return keys


def version_dimension(component: Component, key: str) -> Dimension:
    """The version of `component` a row's Launch ran with (DB 541). Its path
    holds the Component's code, never the row, which the session that read
    it lets go while the process keeps the catalogue."""
    join = version_join(component.code)
    return Dimension(
        key=key,
        label=f"{component.name} version",
        group="attribute",
        line=f"The version of {component.name} the Call's Launch ran with",
        path=lambda row: row.to(join).c.version,
        null="(No version)",
    )


def version_marker(component: Component, key: str) -> Marker:
    """Where a version of `component` was first seen, its version
    dimension's `key`."""
    return Marker(
        key=key,
        label=f"{component.name} version",
        line=f"Where a version of {component.name} was first seen",
        dimension=key,
    )


def configuration_marker() -> Marker:
    """Where a role's configuration changed as it ran: its model or its
    effort (F154.4)."""
    return Marker(
        key=CONFIGURATION,
        label="Model and effort",
        line="Where the model or the effort a role ran with changed",
    )


def declared_keys(codes: Sequence[str], taken: Collection[str]) -> dict[str, str]:
    """The key of each of the labeller's codes in a catalogue's namespace,
    by its code: the code in the letters a state's part takes, and a number
    after it where a key `taken`, or an earlier code's, reads the same."""
    keys: dict[str, str] = {}
    used = set(taken)
    for code in codes:
        slug = key = _slug(code)
        number = 1
        while key in used:
            number += 1
            key = f"{slug}_{number}"
        keys[code] = key
        used.add(key)
    return keys


def reaches(nestings: Sequence[tuple[str, str]]) -> dict[str, int]:
    """The most steps up from a row's own Work Unit to one of each kind the
    nestings name, inner and outer: the longest chain of kinds, each sitting
    in the next and none twice, that ends at it."""
    inners: dict[str, list[str]] = {}
    for inner, outer in nestings:
        inners.setdefault(outer, []).append(inner)

    def longest(kind: str, seen: frozenset[str]) -> int:
        return max(
            (
                1 + longest(inner, seen | {inner})
                for inner in inners.get(kind, ())
                if inner not in seen
            ),
            default=0,
        )

    kinds = {kind for pair in nestings for kind in pair}
    return {kind: longest(kind, frozenset({kind})) for kind in kinds}


def kind_dimension(kind: WorkUnitKind, key: str, below: str, hops: int) -> Dimension:
    """The Work Unit Kind `kind` as a part, under `key`: a row's unit of the
    kind, its own or the nearest it sits in, up to `hops` steps up; `below`
    the part a click on one of its rows moves to. Its paths hold the kind's
    code, never the row, which the session that read it lets go while the
    process keeps the catalogue."""
    return Dimension(
        key=key,
        label=kind.name,
        group="part",
        line=kind.description,
        path=_level(kind.code, hops, "id"),
        name=_level(kind.code, hops, "title"),
        start=_kind_start(kind.code, hops),
        narrows=_within(hops),
        null=f"(No {kind.name})",
        one=kind.name,
        many=kind.name,
        next=below,
        next_null="work_unit",
        figures=_ITEM_FIGURES,
        thing=Thing(
            key=_UNITS.c.id,
            ended=_UNITS.c.ended_at.is_not(None),
            name=_UNITS.c.title,
            at=_UNITS.c.started_at,
            kept=_UNITS.c.kind_code == kind.code,
            role=_UNITS.c.role,
            texts=(_UNITS.c.key,),
            card=_UNITS.c.card,
            ended_at=_UNITS.c.ended_at,
            outcome=select(UnitOutcome.name)
            .where(UnitOutcome.code == _UNITS.c.outcome_code)
            .scalar_subquery(),
            round=_UNITS.c.round,
        ),
    )


def kind_order(kind: WorkUnitKind, key: str, part: Dimension, hops: int) -> Dimension:
    """The Work Unit Kind `kind`'s part `part` along its order, under `key`:
    each unit by when its work began, else by its first row's moment, so
    that the units of one parent stand in the order of their start."""
    started = _level(kind.code, hops, "started_at")
    return Dimension(
        key=key,
        label=f"{kind.name}, in the order started",
        group="order",
        line=f"Each {kind.name} by when its work began, else by its first moment",
        path=part.path,
        name=part.name,
        null=part.null,
        base=part.key,
        axis=lambda row: func.coalesce(started(row), row["at"]),
        start=part.start,
        narrows=part.narrows,
        next=part.next,
    )


def _kind_start(code: str, hops: int) -> Start:
    """A unit of the kind `code` starts where its work began; one with no
    start is placed by its first moment."""
    return Start(
        path=_level(code, hops, "started_at"),
        key=_UNITS.c.id,
        at=_UNITS.c.started_at,
        kept=_UNITS.c.kind_code == code,
        whole=(),
    )


def _within(hops: int) -> Narrows:
    """The rows of the units given, of a kind up to `hops` steps up from a
    row's own: those whose own Work Unit is one of them or sits in one."""

    def narrows(row: Row, units: ColumnElement[Any]) -> ColumnElement[bool]:
        return row["work_unit_id"] == any_(subtree(units, hops))

    return narrows


def _level(code: str, hops: int, column: str) -> Path:
    """The `column` of a row's Work Unit of the kind `code`: its own, else
    the nearest it sits in, up to `hops` steps up."""

    def path(row: Row) -> ColumnElement[Any]:
        steps = [row.to(unit_join(hop)) for hop in range(hops + 1)]
        return case(*((step.c.kind_code == code, step.c[column]) for step in steps))

    return path


def with_values(dimension: Dimension, values: Sequence[Value]) -> Dimension:
    """The dimension with a vocabulary's rows as its closed list."""
    return replace(dimension, values=tuple(values))
