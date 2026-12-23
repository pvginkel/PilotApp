"""What Pilot's own dimensions read of its record (`dimensions`): its tables;
a project and a Pilot session as things, each with its page, its name and
its end; where a session, a turn and a conversation start; the rows of the
sessions, turns, threads and units given; a session's, a turn's and a
conversation's names; and the sources and the work types."""

from typing import Any

from sqlalchemy import (
    ColumnElement,
    FromClause,
    Select,
    Text,
    any_,
    case,
    cast,
    exists,
    func,
    literal,
    or_,
    select,
)
from sqlalchemy.dialects.postgresql import distinct_on

from app.dashboard.catalogue import Naming, Row, Start, Thing, Value
from app.dashboard.facts import CALL, EVENT, turn_sessions
from app.models import (
    Chat,
    DoneCause,
    Item,
    Launch,
    Project,
    ProjectTransition,
    Session,
    SessionKind,
    Transcript,
    Turn,
    WorkUnit,
)
from app.models.reference import (
    ChatKind,
    ProjectState,
    StandaloneChatKind,
    TransitionKind,
    WorkTrigger,
)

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

_SESSIONS = Session.__table__
_TURNS = Turn.__table__
_THREADS = Transcript.__table__
_UNITS = WorkUnit.__table__
_LAUNCHES = Launch.__table__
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


def _of_calls(row: Row, calls: ColumnElement[Any]) -> ColumnElement[bool]:
    return row["call_id"] == any_(calls)


def _of_units(row: Row, units: ColumnElement[Any]) -> ColumnElement[bool]:
    return row["work_unit_id"] == any_(units)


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


def conversation_name(hops: int) -> Naming:
    """A conversation's name, the same whatever rows a view keeps: a
    sub-agent's its type and the task it was given; a main thread's the work
    it carried out (`_work_titles`), else the name of the first Session of
    Pilot's that ran it, else "Main thread"."""

    def naming(key: ColumnElement[Any]) -> ColumnElement[Any]:
        thread = _THREADS.alias("named")
        launch, titles, source = _work_titles(hops)
        worked = _of_the_first(launch, thread, titles, source)
        return (
            select(_conversation(thread, worked, _session_run(thread)))
            .where(thread.c.id == key)
            .scalar_subquery()
        )

    return naming


def conversation_names(hops: int) -> Select[Any]:
    """Every conversation as `key` with its `name`, `conversation_name`'s:
    the first unit and the first Session of each found in one read of the
    Launches, in place of one a conversation."""
    thread = _THREADS.alias("named")
    launch, titles, source = _work_titles(hops)
    worked = _first_of_each(launch, titles.label("titles"), source)
    run = _LAUNCHES.alias("named_run")
    ran = _first_of_each(
        run,
        run.c.session_id,
        run.join(_SESSIONS, _SESSIONS.c.id == run.c.session_id),
    )
    name = _conversation(
        thread,
        worked.c.titles,
        case((_SESSIONS.c.id.is_not(None), _SESSION.name)),
    )
    return select(thread.c.id.label("key"), name.label("name")).select_from(
        thread.outerjoin(worked, worked.c.transcript_id == thread.c.id)
        .outerjoin(ran, ran.c.transcript_id == thread.c.id)
        .outerjoin(_SESSIONS, _SESSIONS.c.id == ran.c.session_id)
    )


def _conversation(
    thread: FromClause, worked: ColumnElement[Any], ran: ColumnElement[Any]
) -> ColumnElement[Any]:
    """The name of `thread`: `worked` the work it carried out, `ran` the name
    of the first Session of Pilot's that ran it."""
    given = func.concat_ws(" · ", thread.c.agent_type, thread.c.description)
    return case(
        (
            thread.c.agent_id.is_not(None),
            func.coalesce(func.nullif(given, ""), "Sub-agent"),
        ),
        else_=func.coalesce(worked, ran, "Main thread"),
    )


def _first_of_each(
    launch: FromClause, value: ColumnElement[Any], source: FromClause
) -> FromClause:
    """`value` on the first Launch of each thread that `source` holds, beside
    the thread."""
    return (
        select(launch.c.transcript_id, value)
        .select_from(source)
        .ext(distinct_on(launch.c.transcript_id))
        .order_by(launch.c.transcript_id, launch.c.started_at, launch.c.id)
        .subquery()
    )


def _work_titles(hops: int) -> tuple[FromClause, ColumnElement[Any], FromClause]:
    """A Launch that carried out a Work Unit, the title of that unit, then of
    the nearest unit it sits in and of the widest, up to `hops` steps up, each
    unit once, "code-writer 1 · P9 · Chat in the top bar", and the source both
    are read from."""
    launch = _LAUNCHES.alias("named_launch")
    units = [_UNITS.alias(f"named_unit_{hop}") for hop in range(hops + 1)]
    source = launch.join(units[0], units[0].c.id == launch.c.work_unit_id)
    for below, above in zip(units, units[1:], strict=False):
        source = source.outerjoin(above, above.c.id == below.c.part_of_id)
    titles = [unit.c.title for unit in units[:2]]
    if hops > 1:
        titles.append(func.coalesce(*(unit.c.title for unit in units[:1:-1])))
    return launch, func.concat_ws(" · ", *titles), source


def _session_run(thread: FromClause) -> ColumnElement[Any]:
    """The name of the Session that ran the first Launch of the thread's
    that one ran."""
    launch = _LAUNCHES.alias("named_run")
    source = launch.join(_SESSIONS, _SESSIONS.c.id == launch.c.session_id)
    return _of_the_first(launch, thread, _SESSION.name, source)


def _of_the_first(
    launch: FromClause,
    thread: FromClause,
    value: ColumnElement[Any],
    source: FromClause,
) -> ColumnElement[Any]:
    """`value` on the first Launch of the thread's that `source` holds."""
    return (
        select(value)
        .select_from(source)
        .where(launch.c.transcript_id == thread.c.id)
        .order_by(launch.c.started_at, launch.c.id)
        .limit(1)
        .scalar_subquery()
    )
