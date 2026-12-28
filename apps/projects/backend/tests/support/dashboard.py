"""An invented record for the tests of the dashboard's catalogue, and a read
of it through the catalogue's paths.

`record` writes: a work item's Session with one Turn, whose thread is
collected with three Calls under its Launch, a compaction before the third;
a chat's Session with one Turn and no thread, which stands in; and a thread
no Session ran, with one Call. `chat_run` writes a run of Chat's on no
project. `labelled` gives that record an invented labeller's labels: a
menu with a course in it, which the work item's Launch carried out, the
menu's planned dishes, and its first two Calls' labels. `commit_record`
writes the record, committed, to an app's database of its own, where
`locked` keeps a statement of the engine's running and `waiting` and
`ended` watch it.
"""

import time
import uuid
from collections.abc import Callable, Iterator
from contextlib import ExitStack, contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from types import SimpleNamespace
from typing import Any
from unittest.mock import patch

from flask import Flask
from sqlalchemy import Engine, event, select, text
from sqlalchemy.orm import Session as DbSession

from app import models
from app.dashboard import bounds
from app.dashboard.assembly import assemble
from app.dashboard.bounds import Bounds
from app.dashboard.catalogue import Catalogue, Path
from app.database import scoped_session
from app.extensions import db as flask_db
from app.models import (
    AvoidableKind,
    Call,
    CallClass,
    Chat,
    Environment,
    Event,
    EventKind,
    HookRun,
    Launch,
    LaunchComponent,
    MissCause,
    Project,
    Repository,
    ReworkKind,
    Segment,
    SegmentKind,
    StandaloneChat,
    StandaloneChatRun,
    StopReason,
    TokenCount,
    Transcript,
    Turn,
    UnitMeasure,
    UnitOutcome,
    User,
    WaitCause,
    WorkUnit,
    WorkUnitMeasure,
)
from app.models.reference import (
    ChatKind,
    ModelFamily,
    ReasoningEffort,
    SessionState,
    StandaloneChatKind,
    TurnCause,
    UserKind,
)
from tests.support import transcripts
from tests.support.fake_sidecar import STORE_ENVIRONMENT_ID
from tests.support.labels import COURSE, declared, work_unit
from tests.support.supervisor import WAIT_SECONDS
from tests.support.transcripts import CAMP, OTHER, SONNET, STARTED, SUB_AGENT

ZONE = "Europe/Amsterdam"
GAP = timedelta(hours=4)


@dataclass
class Record:
    project: Project
    work: models.Session
    work_turn: Turn
    chat: models.Session
    chat_turn: Turn
    thread: Transcript
    sub_agent: Transcript
    loose: Transcript
    calls: list[Call]


def record(
    db: DbSession,
    person: User,
    project: Project,
    work: models.Session,
) -> Record:
    project.name = "Recipe box"
    work.conversation_id = CAMP
    work_turn = Turn(
        session_id=work.id,
        seq=1,
        message="Scale the recipe.",
        started_at=STARTED - timedelta(minutes=1),
        ended_at=STARTED + timedelta(minutes=9),
        cost=Decimal("2.50"),
        cause_code=TurnCause.BRIEF,
    )
    chat = models.Session(
        project_id=project.id,
        kind_code="chat",
        cwd="/work/Store",
        token_hash="2" * 64,
        state_code=SessionState.IDLE,
    )
    db.add_all([work_turn, chat])
    db.flush()
    db.add(
        Chat(
            id=chat.id,
            project_id=project.id,
            session_kind_code="chat",
            kind_code=ChatKind.PROJECT,
        )
    )
    chat_turn = Turn(
        session_id=chat.id,
        seq=1,
        author_user_id=person.id,
        message="How is the scaling going?",
        words="How is the scaling going?",
        started_at=STARTED + timedelta(hours=2),
        ended_at=STARTED + timedelta(hours=2, minutes=3),
        error="The session ended.",
        cost=Decimal("0.75"),
        cause_code=TurnCause.PERSON,
    )
    db.add(chat_turn)
    db.flush()
    db.add_all(
        TokenCount(turn_id=chat_turn.id, token_kind_code=kind, tokens=tokens)
        for kind, tokens in (
            ("input", 100),
            ("cache_write", 2_000),
            ("cache_read", 30_000),
            ("output", 400),
        )
    )

    read_under = transcripts.component_version(db)
    claude_code = transcripts.component_version(db, "claude-code", "2.1.317")
    repository = Repository(name="RecipeBox")
    db.add(repository)
    db.flush()
    thread = transcripts.transcript(
        db,
        read_under,
        repository_id=repository.id,
        environment_id=work.environment_id,
        first_call_at=STARTED + timedelta(minutes=1),
        last_call_at=STARTED + timedelta(minutes=3),
    )
    start = transcripts.launch(db, thread, session_id=work.id, turn_seq=1)
    db.add(
        LaunchComponent(
            launch_id=start.id,
            component_version_id=claude_code.id,
            component_code="claude-code",
        )
    )
    asked = transcripts.prompt(db, start)
    compacted = transcripts.compaction(db, thread)
    transcripts.reference(db, models.Model, SONNET)
    transcripts.reference(db, StopReason, "max_tokens")
    transcripts.reference(db, MissCause, "compaction")
    transcripts.reference(db, EventKind, "api_error", is_error=True)
    first = transcripts.call(
        db,
        thread,
        1,
        prompt_id=asked.id,
        launch_id=start.id,
        cost=Decimal("0.50"),
        rewind=False,
        cache_miss=False,
        past_ttl=False,
        effort="high",
    )
    second = transcripts.call(
        db,
        thread,
        2,
        prompt_id=asked.id,
        launch_id=start.id,
        predecessor_id=first.id,
        sent_at=STARTED + timedelta(minutes=1, seconds=30),
        waited_seconds=30.0,
        cost=Decimal("0.25"),
        rewind=True,
        cache_miss=False,
        past_ttl=True,
        requested_model_code=SONNET,
        stop_reason_code="max_tokens",
    )
    third = transcripts.call(
        db,
        thread,
        3,
        prompt_id=asked.id,
        launch_id=start.id,
        predecessor_id=second.id,
        compaction_id=compacted.id,
        cost=Decimal("1.00"),
        rewind=False,
        cache_miss=True,
        past_ttl=False,
        miss_cause_code="compaction",
    )
    transcripts.tool_call(
        db, first, saved_characters=90_000, returned_at=STARTED + timedelta(minutes=2)
    )
    transcripts.reference(db, models.DenialKind, "rule")
    transcripts.tool_call(
        db, second, tool_use_id="toolu_0002", denial_kind_code="rule", failed=True
    )
    db.add_all(
        [
            Event(
                call_id=first.id,
                kind_code="api_error",
                at=STARTED + timedelta(seconds=90),
                detail="529",
            ),
            HookRun(
                prompt_id=asked.id,
                command="signal_activity.sh",
                duration_ms=151,
                failed=True,
                prevented_end=False,
            ),
        ]
    )

    sub_agent = transcripts.transcript(
        db,
        read_under,
        agent_id=SUB_AGENT,
        main_id=thread.id,
        agent_type="Explore",
        first_call_at=STARTED + timedelta(minutes=2, seconds=30),
        last_call_at=STARTED + timedelta(minutes=2, seconds=30),
    )
    explored = transcripts.call(
        db,
        sub_agent,
        1,
        completed_at=STARTED + timedelta(minutes=2, seconds=30),
        launch_id=start.id,
        cost=Decimal("0.10"),
        rewind=False,
        cache_miss=False,
        past_ttl=False,
    )

    loose = transcripts.transcript(
        db,
        read_under,
        session_id=OTHER,
        first_call_at=STARTED + timedelta(days=1),
        last_call_at=STARTED + timedelta(days=1),
    )
    by_hand = transcripts.call(
        db,
        loose,
        1,
        completed_at=STARTED + timedelta(days=1),
        cost=Decimal("0.05"),
        rewind=False,
        cache_miss=False,
        past_ttl=False,
    )
    db.flush()
    return Record(
        project=project,
        work=work,
        work_turn=work_turn,
        chat=chat,
        chat_turn=chat_turn,
        thread=thread,
        sub_agent=sub_agent,
        loose=loose,
        calls=[first, second, third, explored, by_hand],
    )


def chat_run(
    db: DbSession,
    kind: StandaloneChatKind,
    environment_id: str,
    conversation: str | None = None,
) -> models.Session:
    """A run of a chat of Chat's of `kind`, on no project, its Session in
    `environment_id` on `conversation`: a chat in an environment is bound to
    that one, in its folder, a chat with Pilot to none."""
    in_one = kind is StandaloneChatKind.ENVIRONMENT
    cwd = "/work/RecipeBox" if in_one else "/work/PilotProjects"
    chat = StandaloneChat(
        kind_code=kind,
        environment_id=environment_id if in_one else None,
        cwd=cwd if in_one else None,
        model_code=ModelFamily.OPUS,
        reasoning_effort_code=ReasoningEffort.XHIGH,
        conversation_id=conversation,
        title="Why the scaling rounds down",
        last_message_at=STARTED,
    )
    run = models.Session(
        environment_id=environment_id,
        kind_code="standalone",
        cwd=cwd,
        conversation_id=conversation,
        token_hash=uuid.uuid4().hex * 2,
        state_code=SessionState.IDLE,
    )
    db.add_all([chat, run])
    db.flush()
    db.add(
        StandaloneChatRun(
            id=run.id, session_kind_code="standalone", standalone_chat_id=chat.id
        )
    )
    db.flush()
    return run


@dataclass
class Labelled:
    menu: WorkUnit
    course: WorkUnit


def labelled(db: DbSession, held: Record) -> Labelled:
    """The record's labels: the menu `kitchen|Dinner`, with three planned
    dishes, and its course `kitchen|Dinner|Soup`, cooked in a second round
    as a clear soup and served, which the work item's Launch carried out; the
    thread's first Segment, of prep, which its first two Calls fall in, the
    first chopping while it waited on the oven, the second a spill."""
    menu = work_unit(db, "kitchen|Dinner")
    course = work_unit(
        db,
        "kitchen|Dinner|Soup",
        COURSE,
        part_of=menu,
        role="cook",
        round=2,
        variant="clear",
        outcome_code=declared(db, UnitOutcome, "served").code,
        rework_kind_code=declared(db, ReworkKind, "recooked").code,
    )
    planned = declared(db, UnitMeasure, "planned_dishes", unit="dishes")
    db.add(WorkUnitMeasure(work_unit_id=menu.id, measure_code=planned.code, amount=3))
    launch = db.get(Launch, held.calls[0].launch_id)
    assert launch is not None
    launch.work_unit_id = course.id
    db.add(
        Segment(
            transcript_id=held.thread.id,
            position=1,
            kind_code=declared(db, SegmentKind, "prep").code,
        )
    )
    db.flush()
    first, second = held.calls[:2]
    first.segment_position = second.segment_position = 1
    first.call_class_code = declared(db, CallClass, "chop").code
    first.wait_cause_code = declared(db, WaitCause, "oven").code
    second.call_class_code = declared(db, CallClass, "spill").code
    second.avoidable_kind_code = declared(db, AvoidableKind, "spilt").code
    db.flush()
    return Labelled(menu=menu, course=course)


def catalogue(db: DbSession, zone: str = ZONE, gap: timedelta = GAP) -> Catalogue:
    return assemble(db, zone, gap)


def read(
    db: DbSession, held: Catalogue, fact: str, *paths: Path, by: Path | None = None
) -> list[tuple[Any, ...]]:
    """What each path reads on every row of the fact, in the order of `by`,
    else of the paths."""
    row = held.row(held.fact(fact))
    columns = [path(row) for path in paths]
    order = [by(row)] if by is not None else columns
    return [
        tuple(found)
        for found in db.execute(
            select(*columns).select_from(row.source()).order_by(*order)
        )
    ]


def named(held: Catalogue, *dimensions: str) -> list[Path]:
    return [held.dimension(key).path for key in dimensions]


@contextmanager
def sent(db: DbSession) -> Iterator[list[str]]:
    """The statements sent on the test's connection while the block runs,
    each as sent."""
    bind = db.get_bind()
    statements: list[str] = []

    def kept(*args: Any) -> None:
        statements.append(args[2])

    event.listen(bind, "before_cursor_execute", kept)
    try:
        yield statements
    finally:
        event.remove(bind, "before_cursor_execute", kept)


@contextmanager
def clock_stopped() -> Iterator[Callable[[float], None]]:
    """The dashboard engine's bounds on a clock standing still while the
    block runs, but for the seconds the block moves it on by: what is left of
    a read's deadline, at its wait for a slot, at a hold and at each
    statement, is its whole timeout less those, however long a loaded run
    took to get there. Only `app.dashboard.bounds`' own name `time` is
    replaced: its waits, a slot's and a hold's, still take their timeout on
    threading's clock, and PostgreSQL still ends a statement at its
    `statement_timeout`. After `WAIT_SECONDS` the clock runs, so that a read
    nothing lets go ends all the same."""
    stopped = now = time.monotonic()

    def move_on(seconds: float) -> None:
        nonlocal now
        now += seconds

    def monotonic() -> float:
        return now + max(time.monotonic() - stopped - WAIT_SECONDS, 0)

    with patch.object(bounds, "time", SimpleNamespace(monotonic=monotonic)):
        yield move_on


@contextmanager
def held(
    bounds: Bounds, db: DbSession, reads: int | None = None, count: bool = False
) -> Iterator[None]:
    """`reads` reads of `bounds` held while the block runs, every one of its
    statements at once where none is given, each a count task's with
    `count`, and each on a connection of its own beside `db`'s."""
    bind = db.get_bind()
    engine = bind if isinstance(bind, Engine) else bind.engine
    with ExitStack() as holding:
        for _ in range(bounds.at_once if reads is None else reads):
            other = DbSession(bind=engine)
            holding.callback(other.close)
            holding.enter_context(bounds.read(other, count=count))
        yield


def commit_record(app: Flask) -> None:
    """`record`'s record written to `app`'s database, a database of its own,
    and committed, so that a task's thread or a server's reads it on a
    session of its own: ada's work item's, on a project of hers."""
    with scoped_session(app.container) as db:
        person = User(
            kind_code=UserKind.PERSON,
            subject="subject-ada",
            handle="ada",
            name="Ada Example",
            avatar_slot=1,
        )
        db.add(person)
        db.flush()
        project = Project(created_by_user_id=person.id)
        environment = Environment(
            id=STORE_ENVIRONMENT_ID,
            name="Example-1",
            exempt=False,
            last_seen_at=datetime.now(UTC),
        )
        db.add_all([project, environment])
        db.flush()
        work = models.Session(
            project_id=project.id,
            environment_id=environment.id,
            kind_code="work",
            cwd="/work/Example",
            token_hash="1" * 64,
            state_code=SessionState.RUNNING,
        )
        db.add(work)
        db.flush()
        record(db, person, project, work)


def engine_of(app: Flask) -> Engine:
    with app.app_context():
        return flask_db.engine


WATCHED = 10.0
"""How long, in seconds, a test waits for a statement to start or end."""


@contextmanager
def locked(engine: Engine, table: str) -> Iterator[None]:
    """`table` locked against every read while the block runs, on a
    connection of its own: a statement that reads it waits, running, for
    the block's end."""
    with engine.connect() as connection, connection.begin():
        connection.execute(text(f"LOCK TABLE {table} IN ACCESS EXCLUSIVE MODE"))
        yield


def waiting(engine: Engine) -> int:
    """The backend whose statement waits for a lock in `engine`'s database,
    once one does."""
    with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as polled:
        until = time.monotonic() + WATCHED
        while time.monotonic() < until:
            pid = polled.execute(
                text(
                    "SELECT pid FROM pg_stat_activity WHERE datname = "
                    "current_database() AND state = 'active' AND "
                    "wait_event_type = 'Lock'"
                )
            ).scalar()
            if pid is not None:
                return int(pid)
            time.sleep(0.05)
    raise AssertionError(f"no statement waited for a lock within {WATCHED} s")


def ended(engine: Engine, pid: int) -> bool:
    """Whether the statement the backend `pid` runs ends within `WATCHED`."""
    with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as polled:
        until = time.monotonic() + WATCHED
        while time.monotonic() < until:
            state = polled.execute(
                text("SELECT state FROM pg_stat_activity WHERE pid = :pid"),
                {"pid": pid},
            ).scalar()
            if state != "active":
                return True
            time.sleep(0.05)
    return False
