"""The brief a brain session's first Turn carries, per kind, the server's
trailer on a worker's, and the follow-up turn, against invented records
(design 3 §5.1 to §5.4; F46.1, F57.4, F79, F129.5, F5.5; DB assertion 251;
V03, V08, V12, V13, V21)."""

import hashlib
import json
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any, cast

import pytest
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session as DbSession

from app import models
from app.models import (
    Attachment,
    Block,
    Chat,
    ClaimAssignment,
    ClarificationRun,
    DebriefEntry,
    Document,
    Environment,
    Item,
    ItemAttachment,
    PilotNote,
    PlanNote,
    PlanTask,
    Project,
    ProjectMember,
    ProjectTransition,
    ResearchAssignment,
    SaveError,
    Turn,
    User,
    Wait,
    WaitFiring,
    Work,
    WriterQuestion,
)
from app.models.reference import (
    AnswerChannel,
    AttachmentSource,
    BlockKind,
    ChatKind,
    CloseCause,
    DocumentRole,
    ErrorKind,
    FiringCause,
    ProjectState,
    RecordKind,
    SessionState,
    TaskStatus,
    TransitionKind,
    TurnCause,
    UserKind,
    WorkTrigger,
)
from app.schemas.pilot_work import DebriefEntryRequestSchema
from app.services.auth_service import AuthContext
from app.services.brief_service import (
    CONVERSATION_KIND_LINE,
    FOLLOW_UP_END,
    RESTARTED,
    BriefService,
    Call,
    conversation_kind,
    create_refused,
    is_follow_up,
    is_restarted,
    switch_grants,
    topic_branch,
)
from app.services.container import ServiceContainer
from app.services.pilot_work_service import Worker
from app.services.session_record_service import SessionRecordService
from app.services.turn_end_read_service import READ_FAILED
from app.services.wait_service import ReportedTransition
from tests.support.chats import (
    close_chat,
    close_conversation,
    open_chat,
    open_conversation,
)
from tests.support.debriefs import FIGURES
from tests.support.fake_sidecar import STORE_ENVIRONMENT_ID
from tests.support.grants import GRANTS_OFF, GRANTS_ON, granted, grants_file
from tests.support.pilot_notes import a_turn, noted
from tests.support.turns import turn_at

AT = datetime(2026, 10, 26, 9, 30, 15, tzinfo=UTC)
LINK = "The project's link: http://localhost:3500/projects/soup-club/"
"""The line with the project's link of a brief of `opened`, on the suite's
stage."""
HEAD = (
    "/chat\n\n"
    "Pilot's brief · the project's chat · project \"Soup club\" ·"
    " /work/Projects/soup-club · 2026-10-26T09:30:15Z\n"
    f"{LINK}"
)
TASKS = (
    "The plan's tasks not done, in its order, as `pilot.py plan task list` prints them:"
)
ITEMS = "The open items, as `pilot.py items list --open` prints them:"
NOTES = "The open plan notes, whole, as `pilot.py plan note list` prints them:"
HANDBOOK = "The project's handbook, handbook.md, whole:"
DEBRIEFED = "The stage session's debrief, as given:"
ENTRIES = (
    "The debrief's entries, each whole and as given, in the order given, under its"
    " section, round, role and time:"
)
FIGURES_GIVEN = "The loop's figures, as given:"
STAGE_TIMES = (
    "The work items the debrief's notice carries, each with the time its stage"
    " took, its turns summed:"
)
JOURNAL = "The project's journal, journal.md, whole:"
JOURNAL_EMPTY = "The project's journal: journal.md, empty."
HOMELESS = (
    "Deferrals without a home (a note names none of these blocks — write one,"
    " or answer the block anew in a new item):"
)
CHANGED = "What changed in the record since it closed, oldest first:"
QUOTED = "The item the message quotes, as it stands now:"

PLAN = {
    "ticket": None,
    "repo": None,
    "tasks": [
        {
            "id": "fix",
            "title": "Fix the stock",
            "status": "in_progress",
            "notes": [{"id": "n1", "summary": "Ask about salt", "content": "Ask."}],
        },
        {
            "id": "taste",
            "title": "Taste it",
            "status": "pending",
            "notes": [{"id": "n3", "summary": "Two spoons", "content": "Two."}],
        },
        {"id": "serve", "title": "Serve it", "status": "done", "notes": []},
    ],
    "notes": [{"id": "n2", "summary": "Add a sweep task", "content": "Later."}],
}

PLANNED = (
    f"{TASKS}\n"
    "fix · in_progress · Fix the stock · notes n1\n"
    "taste · pending · Taste it · notes n3"
)
"""`PLAN`'s tasks in a brief: its done task left out."""

PLAN_NOTES = (
    f"{NOTES}\n"
    "n1 · fix · Ask about salt\n"
    "    Ask.\n"
    "n3 · taste · Two spoons\n"
    "    Two.\n"
    "n2 · plan · Add a sweep task\n"
    "    Later."
)
"""`PLAN`'s notes in a brief, whole."""

FOR_ADA = """---
title: Which salt?
for: ada
step: taste
urgent: true
---

```question id=Q1
```
"""
"""An open item of Pilot's own for ada, on a task and urgent."""

DEFERRED = """# Soup chores

```decision id=D1
options:
  - Leek
  - Onion
answer: deferred
by: agent
at: 2026-10-12T09:30:00Z
to: fix
```

```question id=Q1
answer: deferred
by: agent
at: 2026-10-12T09:30:00Z
to: plan
```
"""


def _link(draft: Project) -> str:
    """The line with the project's link of a brief of the draft `draft`."""
    return f"The project's link: http://localhost:3500/projects/draft-{draft.number}/"


@pytest.fixture
def briefs(container: ServiceContainer) -> BriefService:
    return container.brief_service()


@pytest.fixture
def opened(session: DbSession, project: Project) -> Project:
    """`project` open, named and with its slug."""
    project.state_code = ProjectState.OPEN
    project.slug, project.name = "soup-club", "Soup club"
    session.flush()
    return project


def _transition(
    db: DbSession, project: Project, person: User, kind: TransitionKind, at: datetime
) -> None:
    db.add(
        ProjectTransition(
            project_id=project.id, kind_code=kind, at=at, by_user_id=person.id
        )
    )
    db.flush()


def _closed_chat(db: DbSession, project: Project, closed_at: datetime) -> None:
    run = models.Session(
        project_id=project.id,
        kind_code="chat",
        cwd="/work/PilotProjects",
        token_hash=closed_at.isoformat(),
        state_code="ended",
    )
    db.add(run)
    db.flush()
    db.add(
        Chat(
            id=run.id,
            project_id=project.id,
            session_kind_code="chat",
            kind_code=ChatKind.PROJECT,
            closed_at=closed_at,
            close_cause_code=CloseCause.TIMEOUT,
        )
    )
    db.flush()


def _dated(db: DbSession, project: Project, moment: datetime) -> None:
    """The project's items and plan notes dated `moment`: each added then,
    and each closed or struck then."""
    for table, made, ended in (
        (Item, Item.created_at, Item.done_at),
        (PlanNote, PlanNote.created_at, PlanNote.deleted_at),
    ):
        db.execute(
            update(table).where(table.project_id == project.id).values({made: moment})
        )
        db.execute(
            update(table)
            .where(table.project_id == project.id, ended.is_not(None))
            .values({ended: moment})
        )
    db.expire_all()


def _seq(db: DbSession, work: Work) -> int:
    """The job's own seq, its Item's."""
    return db.get_one(Item, work.id).seq


def _referring(item_id: uuid.UUID) -> dict[str, Any]:
    """`PLAN` with its note n1 naming the deferred decision D1 of the item
    `item_id`, `DEFERRED`'s."""
    plan = json.loads(json.dumps(PLAN))
    plan["tasks"][0]["notes"][0]["refs"] = [f"{item_id}/D1"]
    return cast(dict[str, Any], plan)


def _job(
    db: DbSession,
    container: ServiceContainer,
    project: Project,
    trigger: WorkTrigger,
    title: str,
    *,
    trigger_item_id: uuid.UUID | None = None,
    trigger_note_id: int | None = None,
) -> Work:
    """A job of `trigger`, placed as the server places one: its own Item of
    kind `work` at the project's next seq, open."""
    job = models.Session(
        project_id=project.id,
        kind_code="job",
        cwd="/work/PilotProjects",
        token_hash=uuid.uuid4().hex,
        state_code=SessionState.STARTING,
    )
    db.add(job)
    db.flush()
    return container.record_service().place_work(
        project,
        job,
        title,
        trigger=trigger,
        trigger_item_id=trigger_item_id,
        trigger_note_id=trigger_note_id,
    )


class TestProjectChat:
    def test_an_open_projects_brief_with_nothing_more_is_the_switch_and_the_message(
        self, briefs: BriefService, opened: Project, person: User
    ) -> None:
        assert briefs.project_chat(opened, person, "What next?", AT) == (
            f"{HEAD}\n\n"
            "Auto pilot: off — the granted column asks for this session"
            " (rules/grants.md).\n\n"
            "The message, from ada (not a member):\n"
            "What next?"
        )

    def test_a_project_that_has_had_only_conversations_names_no_earlier_chat(
        self,
        session: DbSession,
        briefs: BriefService,
        opened: Project,
        person: User,
        caller: Environment,
    ) -> None:
        """`chat.md` holds the conversation, and the line is for what the
        people's chats left there (F150.12)."""
        run = open_conversation(session, opened, caller, caller_session="triage")
        close_conversation(
            session, run, datetime(2026, 10, 25, 17, 10, tzinfo=UTC), CloseCause.ENDED
        )

        assert briefs.project_chat(opened, person, "What next?", AT) == (
            f"{HEAD}\n\n"
            "Auto pilot: off — the granted column asks for this session"
            " (rules/grants.md).\n\n"
            "The message, from ada (not a member):\n"
            "What next?"
        )

    def test_the_latest_closed_is_a_chats_whatever_conversation_closed_after_it(
        self,
        session: DbSession,
        briefs: BriefService,
        opened: Project,
        person: User,
        caller: Environment,
    ) -> None:
        _closed_chat(session, opened, datetime(2026, 10, 25, 17, 10, tzinfo=UTC))
        run = open_conversation(session, opened, caller)
        close_conversation(
            session, run, datetime(2026, 10, 25, 19, tzinfo=UTC), CloseCause.TIMEOUT
        )

        assert (
            "Earlier chats of this project are in chat.md; the latest closed"
            " 2026-10-25T17:10:00Z.\n\n"
        ) in briefs.project_chat(opened, person, "What next?", AT)

    def test_every_line_that_holds_is_in_the_frames_order(
        self,
        session: DbSession,
        container: ServiceContainer,
        briefs: BriefService,
        opened: Project,
        person: User,
        project_session: models.Session,
    ) -> None:
        opened.autopilot = opened.paused = True
        session.add(
            ProjectMember(project_id=opened.id, user_id=person.id, joined_at=AT)
        )
        _transition(
            session,
            opened,
            person,
            TransitionKind.PAUSED,
            datetime(2026, 10, 1, tzinfo=UTC),
        )
        _transition(
            session,
            opened,
            person,
            TransitionKind.RESUMED,
            datetime(2026, 10, 2, tzinfo=UTC),
        )
        _transition(
            session,
            opened,
            person,
            TransitionKind.PAUSED,
            datetime(2026, 10, 26, 8, tzinfo=UTC),
        )
        documents = container.document_service()
        item = documents.bear_item(
            opened, "decision", "Soup chores", project_session, DEFERRED
        )
        container.record_service().done(item, person)
        struck = {"id": "n4", "summary": "Struck", "content": "Gone."}
        plans = container.plan_service()
        assert (
            plans.save(
                opened, json.dumps(PLAN | {"notes": [*PLAN["notes"], struck]}).encode()
            )
            == []
        )
        assert plans.save(opened, json.dumps(_referring(item.id)).encode()) == []
        asked = documents.bear_item(
            opened, "question", "Which salt?", project_session, FOR_ADA
        )
        documents.bear_handbook(opened, "# Handbook\n\n- Salt the stock last.\n")
        _dated(session, opened, datetime(2026, 10, 20, tzinfo=UTC))
        _closed_chat(session, opened, datetime(2026, 10, 24, 12, tzinfo=UTC))
        _closed_chat(session, opened, datetime(2026, 10, 25, 17, 10, tzinfo=UTC))
        words = f'<quoted_item id="{item.id}">Soup chores</quoted_item id="{item.id}"> Leek.'

        brief = briefs.project_chat(opened, person, words, AT, quote_item_id=item.id)

        item_path = session.get_one(models.Document, item.id).path
        path = f"soup-club/{item_path}"
        asked_path = session.get_one(models.Document, asked.id).path
        assert brief == (
            f"{HEAD}\n\n"
            "Auto pilot: on — the granted column holds for this session"
            " (rules/grants.md).\n"
            "The project is paused since 2026-10-26T08:00:00Z: anything you start"
            " is held until it resumes — say so.\n\n"
            f"{PLANNED}\n\n"
            f"{ITEMS}\n"
            f"{asked.seq} · question · Which salt? · open · for ada · step taste ·"
            f" urgent · {asked_path} · {asked.id}\n\n"
            f"{NOTES}\n"
            "n1 · fix · Ask about salt\n"
            "    Ask.\n"
            f"    {item.id}/D1 · Soup chores · answer: deferred → fix by agent\n"
            "n3 · taste · Two spoons\n"
            "    Two.\n"
            "n2 · plan · Add a sweep task\n"
            "    Later.\n"
            f"{HOMELESS}\n"
            f"- {item.id}/Q1 in {path} (Soup chores), to: plan\n\n"
            f"{HANDBOOK}\n"
            "# Handbook\n\n"
            "- Salt the stock last.\n\n"
            "Earlier chats of this project are in chat.md; the latest closed"
            " 2026-10-25T17:10:00Z.\n\n"
            f"{CHANGED}\n"
            "2026-10-26T08:00:00Z · the project paused by ada\n\n"
            f"{QUOTED}\n"
            f"{item.seq} · document · Soup chores · done 2026-10-20T00:00:00Z"
            f" (marked by ada) · {item_path} · {item.id}\n"
            "D1 · decision · answer: deferred → fix by agent\n"
            "Q1 · question · answer: deferred → plan by agent\n\n"
            "The message, from ada (member):\n"
            f"{words}"
        )

    def test_the_deferrals_stand_without_notes(
        self,
        session: DbSession,
        container: ServiceContainer,
        briefs: BriefService,
        opened: Project,
        person: User,
        project_session: models.Session,
    ) -> None:
        item = container.document_service().bear_item(
            opened, "decision", "Soup chores", project_session, DEFERRED
        )
        container.record_service().done(item, person)

        brief = briefs.project_chat(opened, person, "Hi", AT)

        path = f"soup-club/{session.get_one(models.Document, item.id).path}"
        # No plan is saved: D1's `fix` is no task of it, and D1 is not listed.
        assert brief == (
            f"{HEAD}\n\n"
            "Auto pilot: off — the granted column asks for this session"
            " (rules/grants.md).\n\n"
            f"{HOMELESS}\n"
            f"- {item.id}/Q1 in {path} (Soup chores), to: plan\n\n"
            "The message, from ada (not a member):\n"
            "Hi"
        )

    def test_a_project_with_no_name_is_named_by_its_folder_alone(
        self, session: DbSession, briefs: BriefService, opened: Project, person: User
    ) -> None:
        opened.name = None
        session.flush()

        brief = briefs.project_chat(opened, person, "Hi", AT)

        assert brief.startswith(
            "/chat\n\nPilot's brief · the project's chat · /work/Projects/soup-club"
            f" · 2026-10-26T09:30:15Z\n{LINK}\n\n"
        )

    def test_it_carries_the_handbook_whole_before_the_message(
        self,
        container: ServiceContainer,
        briefs: BriefService,
        opened: Project,
        person: User,
    ) -> None:
        """The handbook rides in the brief, so that no read of it comes before
        the brain acts; its trailing blank lines are left off."""
        container.document_service().bear_handbook(
            opened, "# Handbook\n\n- Salt the stock last.\n\n\n"
        )

        brief = briefs.project_chat(opened, person, "Hi", AT)

        assert brief.endswith(
            f"{HANDBOOK}\n# Handbook\n\n- Salt the stock last.\n\n"
            "The message, from ada (not a member):\nHi"
        )

    def test_a_blank_handbook_is_left_out(
        self,
        container: ServiceContainer,
        briefs: BriefService,
        opened: Project,
        person: User,
    ) -> None:
        container.document_service().bear_handbook(opened, "\n  \n")

        assert HANDBOOK not in briefs.project_chat(opened, person, "Hi", AT)

    def test_it_ends_with_the_words_verbatim(
        self, briefs: BriefService, opened: Project, person: User, item: Item
    ) -> None:
        words = f'  <quoted_block id="{item.id}/D1">Which?</quoted_block id="{item.id}/D1">\n\nLeek.\n'

        assert briefs.project_chat(opened, person, words, AT).endswith(
            f"(not a member):\n{words}"
        )


CLOSED = datetime(2026, 10, 25, 17, 10, tzinfo=UTC)
BEFORE = datetime(2026, 10, 20, tzinfo=UTC)

ASKED_SINCE = """# Which stock?

## The base

```decision id=D1
options:
  - Leek
  - Onion
answer: Leek
by: ada
at: 2026-10-26T08:30:00Z
```

## The rest

```question id=Q1
answer: Salt last
by: ada
at: 2026-10-24T10:00:00Z
```

```action id=A1
done: 2026-10-26T09:00:00Z
by: ada
```
"""
"""A document whose D1 was answered and A1 done after `CLOSED`, its Q1
before it; D1 alone has a section of its own."""


def _changed(brief: str) -> list[str]:
    """The lines of the brief's part saying what changed; none without it."""
    for group in brief.split("\n\n"):
        if group.startswith(CHANGED):
            return group.split("\n")[1:]
    return []


class TestChangedSinceTheLastChat:
    """The project chat's opening brief says what changed in the record since
    the project's previous chat closed, from the times the record keeps
    (P-402)."""

    def test_each_change_since_the_close_by_its_time_and_nothing_before_it(
        self,
        session: DbSession,
        container: ServiceContainer,
        briefs: BriefService,
        opened: Project,
        person: User,
        project_session: models.Session,
    ) -> None:
        """An item added and one closed, a block answered and an action done,
        a note added and one struck, a pause and a resume; no task's status,
        which no time dates, and nothing at or before the close."""
        plans = container.plan_service()
        struck = {"id": "n4", "summary": "Struck", "content": "Gone."}
        assert (
            plans.save(
                opened, json.dumps(PLAN | {"notes": [*PLAN["notes"], struck]}).encode()
            )
            == []
        )
        assert plans.save(opened, json.dumps(PLAN).encode()) == []
        documents = container.document_service()
        chore = documents.bear_item(
            opened, "decision", "Soup chores", project_session, DEFERRED
        )
        container.record_service().done(chore, person)
        asked = documents.bear_item(
            opened, "decision", "Which stock?", project_session, ASKED_SINCE
        )
        _dated(session, opened, BEFORE)
        notes = {
            note.note_id: note
            for note in session.scalars(
                select(PlanNote).where(PlanNote.project_id == opened.id)
            )
        }
        notes["n2"].created_at = datetime(2026, 10, 26, 7, tzinfo=UTC)
        notes["n4"].deleted_at = datetime(2026, 10, 26, 7, 30, tzinfo=UTC)
        session.get_one(Item, asked.id).created_at = datetime(
            2026, 10, 26, 8, tzinfo=UTC
        )
        session.get_one(Item, chore.id).done_at = datetime(2026, 10, 26, 10, tzinfo=UTC)
        _transition(session, opened, person, TransitionKind.PAUSED, BEFORE)
        _transition(
            session,
            opened,
            person,
            TransitionKind.PAUSED,
            datetime(2026, 10, 26, 6, tzinfo=UTC),
        )
        _transition(
            session,
            opened,
            person,
            TransitionKind.RESUMED,
            datetime(2026, 10, 26, 11, tzinfo=UTC),
        )
        _transition(session, opened, person, TransitionKind.AUTOPILOT_ON, AT)
        _closed_chat(session, opened, CLOSED)

        brief = briefs.project_chat(opened, person, "What happened?", AT)

        assert _changed(brief) == [
            "2026-10-26T06:00:00Z · the project paused by ada",
            "2026-10-26T07:00:00Z · note n2 added on the plan · Add a sweep task",
            "2026-10-26T07:30:00Z · note n4 struck on the plan · Struck",
            f"2026-10-26T08:00:00Z · item {asked.seq} added · document · Which stock?",
            f"2026-10-26T08:30:00Z · item {asked.seq}'s D1 answered by ada"
            " · document · Which stock?",
            f"2026-10-26T09:00:00Z · item {asked.seq}'s A1 done by ada"
            " · document · Which stock?",
            f"2026-10-26T10:00:00Z · item {chore.seq} closed (marked by ada)"
            " · document · Soup chores",
            "2026-10-26T11:00:00Z · the project resumed by ada",
        ]
        assert (
            "Earlier chats of this project are in chat.md; the latest closed"
            f" 2026-10-25T17:10:00Z.\n\n{CHANGED}\n"
        ) in brief

    def test_a_definition_chats_close_counts_as_the_previous_chat(
        self,
        session: DbSession,
        container: ServiceContainer,
        briefs: BriefService,
        opened: Project,
        person: User,
        project_session: models.Session,
    ) -> None:
        """The close the brief names is the project's latest chat's, its
        definition chat's included, as the earlier-chats line has it."""
        chore = container.document_service().bear_item(
            opened, "action", "Stir the pot", project_session, CHORE
        )
        _dated(session, opened, datetime(2026, 10, 26, 8, tzinfo=UTC))
        _closed_chat(session, opened, CLOSED)
        session.get_one(
            Chat, session.scalars(select(Chat.id)).one()
        ).kind_code = ChatKind.DEFINITION
        session.flush()

        assert _changed(briefs.project_chat(opened, person, "Hi", AT)) == [
            f"2026-10-26T08:00:00Z · item {chore.seq} added · action · Stir the pot"
        ]

    def test_with_no_chat_closed_before_it_the_brief_has_no_such_part(
        self,
        container: ServiceContainer,
        briefs: BriefService,
        opened: Project,
        person: User,
        project_session: models.Session,
    ) -> None:
        container.document_service().bear_item(
            opened, "action", "Stir the pot", project_session, CHORE
        )

        assert CHANGED not in briefs.project_chat(opened, person, "Hi", AT)

    def test_with_nothing_changed_since_the_close_the_part_is_left_out(
        self,
        session: DbSession,
        container: ServiceContainer,
        briefs: BriefService,
        opened: Project,
        person: User,
        project_session: models.Session,
    ) -> None:
        """A change at the close itself is before it."""
        container.document_service().bear_item(
            opened, "action", "Stir the pot", project_session, CHORE
        )
        _dated(session, opened, CLOSED)
        _transition(session, opened, person, TransitionKind.PAUSED, CLOSED)
        _closed_chat(session, opened, CLOSED)

        brief = briefs.project_chat(opened, person, "Hi", AT)

        assert CHANGED not in brief
        assert brief.endswith(
            "Earlier chats of this project are in chat.md; the latest closed"
            " 2026-10-25T17:10:00Z.\n\n"
            "The message, from ada (not a member):\nHi"
        )

    def test_a_change_by_no_one_names_no_one(
        self,
        session: DbSession,
        container: ServiceContainer,
        briefs: BriefService,
        opened: Project,
        person: User,
        project_session: models.Session,
    ) -> None:
        """An item Pilot's own read closed carries no person, and its title
        given by no text is none."""
        work = container.document_service().bear_item(
            opened, "action", "Stir the pot", project_session, CHORE
        )
        _dated(session, opened, BEFORE)
        item = session.get_one(Item, work.id)
        item.title = None
        item.done_at = datetime(2026, 10, 26, 8, tzinfo=UTC)
        item.done_cause_code = "turn_ended"
        _closed_chat(session, opened, CLOSED)

        assert _changed(briefs.project_chat(opened, person, "Hi", AT)) == [
            f"2026-10-26T08:00:00Z · item {item.seq} closed (turn_ended)"
            " · action · (no title)"
        ]

    def test_a_finished_projects_chat_says_what_changed_too(
        self,
        session: DbSession,
        container: ServiceContainer,
        briefs: BriefService,
        opened: Project,
        person: User,
        project_session: models.Session,
    ) -> None:
        chore = container.document_service().bear_item(
            opened, "action", "Stir the pot", project_session, CHORE
        )
        _dated(session, opened, datetime(2026, 10, 26, 8, tzinfo=UTC))
        _transition(session, opened, person, TransitionKind.FINISHED, CLOSED)
        opened.state_code = ProjectState.FINISHED
        _closed_chat(session, opened, CLOSED)

        brief = briefs.project_chat(opened, person, "Hi", AT)

        assert brief.startswith("/chat\n\nPilot's brief · a finished project's chat")
        assert _changed(brief) == [
            f"2026-10-26T08:00:00Z · item {chore.seq} added · action · Stir the pot"
        ]


class TestQuoted:
    """The item a project chat's message quotes, as it stands when the
    message is sent (P-402)."""

    def test_an_item_quoted_is_its_line_then_each_block_as_it_stands(
        self,
        session: DbSession,
        container: ServiceContainer,
        briefs: BriefService,
        opened: Project,
        project_session: models.Session,
    ) -> None:
        """Each block with its own section's heading where it has one, and
        its answer with who gave it."""
        asked = container.document_service().bear_item(
            opened, "decision", "Which stock?", project_session, ASKED_SINCE
        )
        path = session.get_one(models.Document, asked.id).path

        assert briefs.quoted(asked.id, None) == [
            QUOTED,
            f"{asked.seq} · document · Which stock? · open · {path} · {asked.id}",
            "D1 · decision · The base · answer: Leek by ada",
            "Q1 · question · answer: Salt last by ada",
            "A1 · action · done: 2026-10-26T09:00:00Z by ada",
        ]

    def test_a_block_quoted_brings_its_item_naming_the_block(
        self,
        session: DbSession,
        container: ServiceContainer,
        briefs: BriefService,
        opened: Project,
        project_session: models.Session,
    ) -> None:
        assert container.plan_service().save(opened, json.dumps(PLAN).encode()) == []
        asked = container.document_service().bear_item(
            opened, "question", "Which salt?", project_session, FOR_ADA
        )
        block = session.scalars(
            select(Block).where(Block.document_id == asked.id)
        ).one()
        path = session.get_one(models.Document, asked.id).path

        assert briefs.quoted(None, block.id) == [
            "The item whose block Q1 the message quotes, as it stands now:",
            f"{asked.seq} · question · Which salt? · open · for ada · step taste"
            f" · urgent · {path} · {asked.id}",
            "Q1 · question · no answer",
        ]

    def test_a_closed_item_reads_closed_when_and_by_whom(
        self,
        session: DbSession,
        container: ServiceContainer,
        briefs: BriefService,
        opened: Project,
        person: User,
        project_session: models.Session,
    ) -> None:
        chore = container.document_service().bear_item(
            opened, "decision", "Soup chores", project_session, DEFERRED
        )
        container.record_service().done(chore, person)
        _dated(session, opened, BEFORE)
        path = session.get_one(models.Document, chore.id).path

        assert briefs.quoted(chore.id, None)[1] == (
            f"{chore.seq} · document · Soup chores · done 2026-10-20T00:00:00Z"
            f" (marked by ada) · {path} · {chore.id}"
        )

    def test_an_item_with_no_document_is_its_line_alone(
        self, briefs: BriefService, opened: Project, item: Item
    ) -> None:
        assert briefs.quoted(item.id, None) == [
            QUOTED,
            f"1 · decision · Which colour for the badge? · open · no document"
            f" · {item.id}",
        ]

    @pytest.mark.parametrize(
        "state", [SessionState.HELD, SessionState.STOPPED, SessionState.FAILED]
    )
    def test_an_open_work_items_line_carries_its_state_after_open(
        self,
        session: DbSession,
        container: ServiceContainer,
        briefs: BriefService,
        opened: Project,
        state: SessionState,
    ) -> None:
        """F74.1: as `pilot.py items list` prints it, the Session's state as
        the record holds it."""
        run = _worker_run(session, container, opened, None)
        run.state_code = state
        session.flush()
        seq = session.get_one(Item, run.id).seq

        assert briefs.quoted(run.id, None) == [
            QUOTED,
            f"{seq} · work · Fixing the stock · open · {state.value} · no document"
            f" · {run.id}",
        ]

    def test_a_done_work_items_line_carries_no_state(
        self,
        session: DbSession,
        container: ServiceContainer,
        briefs: BriefService,
        opened: Project,
    ) -> None:
        run = _worker_run(session, container, opened, None)
        _turn_ended(session, container, run, "Fixed.")
        seq = session.get_one(Item, run.id).seq

        assert briefs.quoted(run.id, None)[1] == (
            f"{seq} · work · Fixing the stock · done 2026-10-26T09:29:50Z"
            f" (turn_ended) · no document · {run.id}"
        )

    def test_a_closed_wait_has_its_note_and_no_pending_firing(
        self,
        session: DbSession,
        container: ServiceContainer,
        briefs: BriefService,
        opened: Project,
        person: User,
        project_session: models.Session,
    ) -> None:
        """Its line as `pilot.py items list` prints a closed wait's: the
        firings counted, none pending once it is closed, and its note on one
        line."""
        waits = container.wait_service()
        wait = waits.add_card_wait(
            opened, project_session, "Card done", ["ANS-312"], ["Done"], None
        )
        _requested(session, wait, person)
        pilot = session.scalars(
            select(User).where(User.kind_code == UserKind.AGENT)
        ).one()
        waits.close(
            opened,
            session.get_one(Wait, wait.id),
            pilot,
            project_session.id,
            "Seen it\nmove.",
        )
        _dated(session, opened, BEFORE)

        assert briefs.quoted(wait.id, None) == [
            QUOTED,
            f"{wait.seq} · card_wait · Card done · done 2026-10-20T00:00:00Z"
            f" (marked by {pilot.handle}) · on ANS-312 for Done · 1 firing"
            f" · note: Seen it move. · no document · {wait.id}",
        ]

    def test_a_block_of_the_draft_quotes_no_item(
        self,
        session: DbSession,
        briefs: BriefService,
        draft_document: models.Document,
    ) -> None:
        block = Block(
            document_id=draft_document.id,
            local_id="Q1",
            position=0,
            kind_code=BlockKind.QUESTION,
        )
        session.add(block)
        session.flush()

        assert briefs.quoted(None, block.id) == []

    def test_nothing_quoted_is_nothing(self, briefs: BriefService) -> None:
        assert briefs.quoted(None, None) == []

    def test_the_opening_brief_carries_a_blocks_quote_before_the_message(
        self,
        session: DbSession,
        container: ServiceContainer,
        briefs: BriefService,
        opened: Project,
        person: User,
        project_session: models.Session,
    ) -> None:
        assert container.plan_service().save(opened, json.dumps(PLAN).encode()) == []
        asked = container.document_service().bear_item(
            opened, "question", "Which salt?", project_session, FOR_ADA
        )
        block = session.scalars(
            select(Block).where(Block.document_id == asked.id)
        ).one()
        words = f'<quoted_block id="{asked.id}/Q1">Which?</quoted_block id="{asked.id}/Q1"> Sea.'

        brief = briefs.project_chat(opened, person, words, AT, quote_block_id=block.id)

        assert brief.endswith(
            "\n\n".join(
                [
                    "\n".join(briefs.quoted(None, block.id)),
                    f"The message, from ada (not a member):\n{words}",
                ]
            )
        )


@pytest.fixture
def caller(session: DbSession) -> Environment:
    """The environment a conversation is opened from."""
    row = Environment(id="example-recipebox-1a2b3c", name="RecipeBox-2", exempt=False)
    session.add(row)
    session.flush()
    return row


CONVERSATION_HEAD = (
    "/chat\n\n"
    "Pilot's brief · a conversation with a session in RecipeBox-2"
    " (example-recipebox-1a2b3c, session ui-sweep-triage) ·"
    ' project "Soup club" · /work/Projects/soup-club · 2026-10-26T09:30:15Z\n'
    f"{LINK}"
)


class TestConversation:
    """Design 3 §5.3, "A conversation"; F150.12; DB 334, 336."""

    def test_an_open_projects_brief_with_nothing_more_is_the_switch_and_the_message(
        self, briefs: BriefService, opened: Project, caller: Environment
    ) -> None:
        assert briefs.conversation(
            opened, caller, "ui-sweep-triage", "How is the fix going?", AT
        ) == (
            f"{CONVERSATION_HEAD}\n\n"
            "Auto pilot: off — the granted column asks for this session"
            " (rules/grants.md).\n\n"
            "The message, from the session in RecipeBox-2:\n"
            "How is the fix going?"
        )

    def test_it_carries_neither_what_changed_nor_a_quoted_item(
        self,
        session: DbSession,
        container: ServiceContainer,
        briefs: BriefService,
        opened: Project,
        caller: Environment,
        project_session: models.Session,
    ) -> None:
        """A caller reads its own conversations alone: no chat's close is its
        previous, and its words' quote tags are its own."""
        chore = container.document_service().bear_item(
            opened, "action", "Stir the pot", project_session, CHORE
        )
        _dated(session, opened, datetime(2026, 10, 26, 8, tzinfo=UTC))
        _closed_chat(session, opened, datetime(2026, 10, 25, 17, 10, tzinfo=UTC))
        words = f'<quoted_item id="{chore.id}">Old chore</quoted_item id="{chore.id}"> Done?'

        brief = briefs.conversation(opened, caller, "triage", words, AT)

        assert CHANGED not in brief and QUOTED not in brief
        assert brief.endswith(f"The message, from the session in RecipeBox-2:\n{words}")

    def test_a_call_that_named_no_session_names_its_environment_alone(
        self, briefs: BriefService, opened: Project, caller: Environment
    ) -> None:
        brief = briefs.conversation(opened, caller, None, "How is it going?", AT)

        assert brief.splitlines()[2] == (
            "Pilot's brief · a conversation with a session in RecipeBox-2"
            ' (example-recipebox-1a2b3c) · project "Soup club" ·'
            " /work/Projects/soup-club · 2026-10-26T09:30:15Z"
        )

    def test_an_environment_named_by_its_id_is_named_so(
        self, session: DbSession, briefs: BriefService, opened: Project
    ) -> None:
        """One the controller could not report on."""
        unknown = Environment(
            id="example-unknown-9z8y", name="example-unknown-9z8y", exempt=False
        )
        session.add(unknown)
        session.flush()

        brief = briefs.conversation(opened, unknown, "night-run", "Hello", AT)

        assert (
            "a conversation with a session in example-unknown-9z8y"
            " (example-unknown-9z8y, session night-run) ·"
        ) in brief
        assert brief.endswith(
            "The message, from the session in example-unknown-9z8y:\nHello"
        )

    def test_every_line_that_holds_is_in_the_frames_order_and_no_earlier_chat(
        self,
        session: DbSession,
        container: ServiceContainer,
        briefs: BriefService,
        opened: Project,
        person: User,
        caller: Environment,
        project_session: models.Session,
    ) -> None:
        opened.autopilot = opened.paused = True
        _transition(
            session,
            opened,
            person,
            TransitionKind.PAUSED,
            datetime(2026, 10, 26, 8, tzinfo=UTC),
        )
        assert container.plan_service().save(opened, json.dumps(PLAN).encode()) == []
        item = container.document_service().bear_item(
            opened, "decision", "Soup chores", project_session, DEFERRED
        )
        container.record_service().done(item, person)
        _closed_chat(session, opened, datetime(2026, 10, 25, 17, 10, tzinfo=UTC))

        brief = briefs.conversation(
            opened, caller, "ui-sweep-triage", "Start triage here.", AT
        )

        path = f"soup-club/{session.get_one(models.Document, item.id).path}"
        assert brief == (
            f"{CONVERSATION_HEAD}\n\n"
            "Auto pilot: on — the granted column holds for this session"
            " (rules/grants.md).\n"
            "The project is paused since 2026-10-26T08:00:00Z: anything you start"
            " is held until it resumes — say so.\n\n"
            f"{PLANNED}\n\n"
            f"{PLAN_NOTES}\n"
            f"{HOMELESS}\n"
            f"- {item.id}/D1 in {path} (Soup chores), to: fix\n"
            f"- {item.id}/Q1 in {path} (Soup chores), to: plan\n\n"
            "The message, from the session in RecipeBox-2:\n"
            "Start triage here."
        )

    def test_a_finished_projects_has_the_finish_line_and_no_switch_or_deferrals(
        self,
        session: DbSession,
        container: ServiceContainer,
        briefs: BriefService,
        opened: Project,
        person: User,
        caller: Environment,
        project_session: models.Session,
    ) -> None:
        """DB 334: it reads only, as the project's chat does, so it carries
        the state and the handbook but no deferral without a home, whose
        line asks for a write."""
        assert container.plan_service().save(opened, json.dumps(PLAN).encode()) == []
        item = container.document_service().bear_item(
            opened, "decision", "Soup chores", project_session, DEFERRED
        )
        container.record_service().done(item, person)
        container.document_service().bear_handbook(opened, "# Handbook\n")
        _transition(
            session,
            opened,
            person,
            TransitionKind.FINISHED,
            datetime(2026, 10, 25, 18, tzinfo=UTC),
        )
        opened.state_code = ProjectState.FINISHED

        brief = briefs.conversation(
            opened, caller, "ui-sweep-triage", "What was settled?", AT
        )

        assert brief == (
            f"{CONVERSATION_HEAD}\n\n"
            f"{FINISH}\n\n"
            f"{PLANNED}\n\n"
            f"{PLAN_NOTES}\n\n"
            f"{HANDBOOK}\n"
            "# Handbook\n\n"
            "The message, from the session in RecipeBox-2:\n"
            "What was settled?"
        )

    def test_the_kind_line_opens_as_the_stores_map_reads_it(
        self, caller: Environment
    ) -> None:
        assert conversation_kind(caller, "ui-sweep-triage").startswith(
            f"{CONVERSATION_KIND_LINE} RecipeBox-2 ("
        )
        assert CONVERSATION_KIND_LINE == "a conversation with a session in"


class TestMessageFrom:
    def test_it_names_the_person_and_whether_they_are_a_member(
        self, session: DbSession, briefs: BriefService, opened: Project, person: User
    ) -> None:
        stranger = briefs.message_from(opened, person)
        session.add(
            ProjectMember(project_id=opened.id, user_id=person.id, joined_at=AT)
        )
        session.flush()

        assert (stranger, briefs.message_from(opened, person)) == (
            "The message, from ada (not a member):",
            "The message, from ada (member):",
        )

    def test_a_member_who_left_is_not_one(
        self, session: DbSession, briefs: BriefService, opened: Project, person: User
    ) -> None:
        session.add(
            ProjectMember(
                project_id=opened.id, user_id=person.id, joined_at=AT, left_at=AT
            )
        )
        session.flush()

        assert briefs.message_from(opened, person) == (
            "The message, from ada (not a member):"
        )


@pytest.fixture
def draft(
    session: DbSession, container: ServiceContainer, project: Project, person: User
) -> Project:
    """`project`, a draft from the plus: `person` its member, its draft born
    empty."""
    session.add(ProjectMember(project_id=project.id, user_id=person.id, joined_at=AT))
    session.flush()
    container.document_service().bear_draft(project)
    return project


def _attached(
    db: DbSession, project: Project, run: models.Session, filename: str
) -> None:
    content = f"# {filename}\n".encode()
    db.add(
        Attachment(
            project_id=project.id,
            batch=1,
            title=filename,
            filename=filename,
            content_type="text/markdown",
            size=len(content),
            sha256=hashlib.sha256(content).hexdigest(),
            content=content,
            source_code=AttachmentSource.FILE,
            source_environment_id=run.environment_id,
            source_path=f"/work/Notes/{filename}",
            copied_at=AT,
            created_by_session_id=run.id,
        )
    )
    db.flush()


class TestDefinitionChat:
    """The definition chat's first Turn, from the plus (design 3 §5.3)."""

    def test_an_empty_drafts_brief_is_the_draft_its_starter_and_the_message(
        self, briefs: BriefService, draft: Project, person: User
    ) -> None:
        assert briefs.definition_chat(draft, person, "Garden sensors?", AT) == (
            "/create\n\n"
            "Pilot's brief · the definition chat ·"
            f" /work/Projects/draft-{draft.number} · 2026-10-26T09:30:15Z\n"
            f"{_link(draft)}\n\n"
            "The draft: project.md, empty. The person who started it: ada"
            " (member).\n"
            "Attachments so far: none.\n\n"
            "The message:\n"
            "Garden sensors?"
        )

    def test_a_written_draft_names_the_project_and_counts_what_is_attached(
        self,
        session: DbSession,
        container: ServiceContainer,
        briefs: BriefService,
        draft: Project,
        person: User,
        project_session: models.Session,
    ) -> None:
        document = session.scalars(
            select(Document).where(Document.project_id == draft.id)
        ).one()
        container.document_service().publish(document, "# Garden sensors\n\nSoil.\n")
        _attached(session, draft, project_session, "soil.md")

        brief = briefs.definition_chat(draft, person, "Hi", AT)

        assert brief.startswith(
            "/create\n\n"
            'Pilot\'s brief · the definition chat · project "Garden sensors" ·'
            f" /work/Projects/draft-{draft.number} · 2026-10-26T09:30:15Z\n"
            f"{_link(draft)}\n\n"
            "The draft: project.md. The person who started it: ada (member).\n"
            "Attachments so far: 1 file (timeline.json lists it).\n\n"
        )
        _attached(session, draft, project_session, "rain.md")
        assert "\nAttachments so far: 2 files (timeline.json lists them).\n" in (
            briefs.definition_chat(draft, person, "Hi", AT)
        )

    def test_another_persons_first_message_is_named(
        self, container: ServiceContainer, briefs: BriefService, draft: Project
    ) -> None:
        bea = container.test_data_service().person("bea", "Bea Example")

        brief = briefs.definition_chat(draft, bea, "Hi", AT)

        assert brief.endswith(
            "The person who started it: ada (member).\n"
            "Attachments so far: none.\n\n"
            "The message, from bea (not a member):\n"
            "Hi"
        )

    def test_it_ends_with_the_words_verbatim(
        self, briefs: BriefService, draft: Project, person: User
    ) -> None:
        words = '  <quoted_path path="project.md">Soil</quoted_path path="project.md">\n\nWhy?\n'

        assert briefs.definition_chat(draft, person, words, AT).endswith(
            f"The message:\n{words}"
        )


BRIEF = "Sort the inbox.\n\nStart with the oldest card."


class TestDefinitionChatByACall:
    """The definition chat's first Turn, by a call (design 3 §5.3; F150.9;
    V20)."""

    @pytest.fixture
    def called(
        self, container: ServiceContainer, service_user: User, person: User
    ) -> Project:
        """A call's draft, for `person`."""
        return container.project_service().create_by_call(service_user, None, "ada")

    def test_the_call_stands_in_place_of_the_person_who_started_it(
        self, briefs: BriefService, called: Project, service_user: User
    ) -> None:
        call = Call(environment="Automation", for_handle="ada")

        assert briefs.definition_chat(called, service_user, BRIEF, AT, call) == (
            "/create\n\n"
            "Pilot's brief · the definition chat ·"
            f" /work/Projects/draft-{called.number} · 2026-10-26T09:30:15Z\n"
            f"{_link(called)}\n\n"
            "The draft: project.md, empty. Started by a call from Automation,"
            " for ada.\n"
            "Attachments so far: none.\n\n"
            "The message:\n"
            f"{BRIEF}"
        )

    @pytest.mark.parametrize(
        ("call", "started"),
        [
            (Call("Automation", None), "Started by a call from Automation."),
            (Call(None, "ada"), "Started by a call, for ada."),
            (Call(None, None), "Started by a call."),
        ],
    )
    def test_what_the_call_did_not_name_is_left_out(
        self,
        briefs: BriefService,
        called: Project,
        service_user: User,
        call: Call,
        started: str,
    ) -> None:
        brief = briefs.definition_chat(called, service_user, BRIEF, AT, call)

        assert f"\nThe draft: project.md, empty. {started}\n" in brief

    def test_a_titled_draft_names_the_project(
        self, container: ServiceContainer, briefs: BriefService, service_user: User
    ) -> None:
        titled = container.project_service().create_by_call(
            service_user, "Sort the inbox", None
        )

        brief = briefs.definition_chat(
            titled, service_user, BRIEF, AT, Call("Automation", None)
        )

        assert brief.startswith(
            "/create\n\n"
            'Pilot\'s brief · the definition chat · project "Sort the inbox" ·'
            f" /work/Projects/draft-{titled.number} · 2026-10-26T09:30:15Z\n"
            f"{_link(titled)}\n\n"
            "The draft: project.md. Started by a call from Automation.\n"
        )

    def test_a_persons_later_message_is_named_under_a_call_that_names_nothing(
        self,
        session: DbSession,
        briefs: BriefService,
        called: Project,
        service_user: User,
        person: User,
    ) -> None:
        """A definition chat started afresh once a Turn of the draft reached
        Pilot has no call: its environment was in the first brief's words
        alone (DB decision 77)."""
        run = _call_chat(session, briefs, called, service_user)
        run.conversation_id = "conversation-1"
        session.flush()

        brief = briefs.definition_chat(called, person, "Go on.", AT)

        assert brief.endswith(
            "The draft: project.md, empty. Started by a call.\n"
            "Attachments so far: none.\n\n"
            "The message, from ada (member):\n"
            "Go on."
        )


AGAIN = AT + timedelta(minutes=30)
"""When a person's message starts a call's draft's chat again."""


def _call_chat(
    db: DbSession,
    briefs: BriefService,
    called: Project,
    service_user: User,
    call: Call | None = None,
    words: str = BRIEF,
) -> models.Session:
    """The definition chat `call` left in its draft `called`, a call from
    Automation for ada by default: its Session, with no conversation, and its
    first Turn, the call's brief, the service user's."""
    run = open_chat(db, called, kind=ChatKind.DEFINITION, opened_at=AT)
    run.state_code = SessionState.FAILED
    db.add(
        Turn(
            session_id=run.id,
            seq=1,
            author_user_id=service_user.id,
            message=briefs.definition_chat(
                called,
                service_user,
                words,
                AT,
                Call("Automation", "ada") if call is None else call,
            ),
            words=words,
            started_at=AT,
            ended_at=AT,
            cause_code=TurnCause.PERSON,
        )
    )
    db.flush()
    return run


class TestACallsBriefAgain:
    """The brief of a call's draft's definition chat that a person's message
    starts while no Turn of the draft has reached Pilot (design 3 §5.3;
    F150.9; DB decision 77; P-286)."""

    @pytest.fixture
    def called(
        self, container: ServiceContainer, service_user: User, person: User
    ) -> Project:
        """A call's draft, for `person`."""
        return container.project_service().create_by_call(service_user, None, "ada")

    def test_it_names_the_call_and_carries_its_brief_before_the_persons_message(
        self,
        session: DbSession,
        briefs: BriefService,
        called: Project,
        service_user: User,
        person: User,
    ) -> None:
        _call_chat(session, briefs, called, service_user)

        assert briefs.definition_chat(called, person, "Go on.", AGAIN) == (
            "/create\n\n"
            "Pilot's brief · the definition chat ·"
            f" /work/Projects/draft-{called.number} · 2026-10-26T10:00:15Z\n"
            f"{_link(called)}\n\n"
            "The draft: project.md, empty. Started by a call from Automation,"
            " for ada.\n"
            "Attachments so far: none.\n\n"
            "The message:\n"
            f"{BRIEF}\n\n"
            "The message, from ada (member):\n"
            "Go on."
        )

    @pytest.mark.parametrize(
        ("call", "started"),
        [
            (Call("Automation", None), "Started by a call from Automation."),
            (Call(None, "ada"), "Started by a call, for ada."),
            (Call(None, None), "Started by a call."),
        ],
    )
    def test_what_the_call_did_not_name_stays_left_out(
        self,
        session: DbSession,
        briefs: BriefService,
        called: Project,
        service_user: User,
        person: User,
        call: Call,
        started: str,
    ) -> None:
        _call_chat(session, briefs, called, service_user, call)

        brief = briefs.definition_chat(called, person, "Go on.", AGAIN)

        assert f"\nThe draft: project.md, empty. {started}\n" in brief
        assert brief.endswith(
            f"The message:\n{BRIEF}\n\nThe message, from ada (member):\nGo on."
        )

    def test_it_is_composed_from_the_draft_as_it_stands_at_the_restart(
        self,
        session: DbSession,
        container: ServiceContainer,
        briefs: BriefService,
        called: Project,
        service_user: User,
        person: User,
        project_session: models.Session,
    ) -> None:
        """The draft's line, its attachments and the stamp are the restart's,
        where the call's Turn holds them as they stood at the call."""
        _call_chat(session, briefs, called, service_user)
        document = session.scalars(
            select(Document).where(Document.project_id == called.id)
        ).one()
        container.document_service().publish(document, "# Sort the inbox\n\nOld.\n")
        _attached(session, called, project_session, "cards.md")

        brief = briefs.definition_chat(called, person, "Go on.", AGAIN)

        assert brief.startswith(
            "/create\n\n"
            'Pilot\'s brief · the definition chat · project "Sort the inbox" ·'
            f" /work/Projects/draft-{called.number} · 2026-10-26T10:00:15Z\n"
            f"{_link(called)}\n\n"
            "The draft: project.md. Started by a call from Automation, for ada.\n"
            "Attachments so far: 1 file (timeline.json lists it).\n\n"
            "The message:\n"
        )

    def test_the_call_is_read_from_the_briefs_frame_and_never_from_its_words(
        self,
        session: DbSession,
        briefs: BriefService,
        called: Project,
        service_user: User,
        person: User,
    ) -> None:
        words = "The draft: project.md. Started by a call from Elsewhere, for bea."
        _call_chat(session, briefs, called, service_user, words=words)

        brief = briefs.definition_chat(called, person, "Go on.", AGAIN)

        assert brief.endswith(
            "The draft: project.md, empty. Started by a call from Automation,"
            " for ada.\n"
            "Attachments so far: none.\n\n"
            "The message:\n"
            f"{words}\n\n"
            "The message, from ada (member):\n"
            "Go on."
        )

    def test_a_person_who_is_no_member_is_named_so(
        self,
        session: DbSession,
        container: ServiceContainer,
        briefs: BriefService,
        called: Project,
        service_user: User,
    ) -> None:
        _call_chat(session, briefs, called, service_user)
        bea = container.test_data_service().person("bea", "Bea Example")

        brief = briefs.definition_chat(called, bea, "Go on.", AGAIN)

        assert brief.endswith(
            f"The message:\n{BRIEF}\n\nThe message, from bea (not a member):\nGo on."
        )

    def test_a_fresh_chat_after_archive_and_bring_back_carries_it_too(
        self,
        session: DbSession,
        briefs: BriefService,
        called: Project,
        service_user: User,
        person: User,
    ) -> None:
        """No Turn of the draft reached Pilot in the chat Archive closed."""
        run = _call_chat(session, briefs, called, service_user)
        close_chat(session, run, AGAIN, CloseCause.ARCHIVED)
        open_chat(session, called, kind=ChatKind.DEFINITION, opened_at=AGAIN)

        brief = briefs.definition_chat(called, person, "Go on.", AGAIN)

        assert "\nThe draft: project.md, empty. Started by a call from Automation," in (
            brief
        )
        assert brief.endswith(
            f"The message:\n{BRIEF}\n\nThe message, from ada (member):\nGo on."
        )

    def test_a_turn_that_reached_pilot_in_a_closed_chat_ends_it(
        self,
        session: DbSession,
        briefs: BriefService,
        called: Project,
        service_user: User,
        person: User,
    ) -> None:
        run = _call_chat(session, briefs, called, service_user)
        run.conversation_id = "conversation-1"
        close_chat(session, run, AGAIN, CloseCause.ARCHIVED)
        open_chat(session, called, kind=ChatKind.DEFINITION, opened_at=AGAIN)

        brief = briefs.definition_chat(called, person, "Go on.", AGAIN)

        assert brief.endswith(
            "The draft: project.md, empty. Started by a call.\n"
            "Attachments so far: none.\n\n"
            "The message, from ada (member):\n"
            "Go on."
        )


class TestUnattendedDefinitionChat:
    """An unattended draft's definition chat's brief says, in the draft's
    group, that the draft is created when the turn ends and that nobody will
    answer an ask in it, the first brief and every later one; an attended
    draft's says nothing of it (design 3 §5.3, under the unattended flag;
    F151.2; V10)."""

    @pytest.fixture
    def called(
        self, container: ServiceContainer, service_user: User, person: User
    ) -> Project:
        """An unattended call's draft, for `person`."""
        return container.project_service().create_by_call(
            service_user, None, "ada", unattended=True
        )

    def test_the_calls_brief_carries_the_line_in_the_drafts_group(
        self, briefs: BriefService, called: Project, service_user: User
    ) -> None:
        call = Call(environment="Automation", for_handle="ada")

        assert briefs.definition_chat(called, service_user, BRIEF, AT, call) == (
            "/create\n\n"
            "Pilot's brief · the definition chat ·"
            f" /work/Projects/draft-{called.number} · 2026-10-26T09:30:15Z\n"
            f"{_link(called)}\n\n"
            "The draft: project.md, empty. Started by a call from Automation,"
            " for ada.\n"
            "Attachments so far: none.\n"
            "Unattended: the draft is created when your turn ends, and nobody"
            " will answer an ask in it.\n\n"
            "The message:\n"
            f"{BRIEF}"
        )

    def test_a_restarts_brief_before_any_turn_reached_pilot_carries_it(
        self,
        session: DbSession,
        briefs: BriefService,
        called: Project,
        service_user: User,
        person: User,
    ) -> None:
        _call_chat(session, briefs, called, service_user)

        brief = briefs.definition_chat(called, person, "Go on.", AGAIN)

        assert brief.endswith(
            "Attachments so far: none.\n"
            "Unattended: the draft is created when your turn ends, and nobody"
            " will answer an ask in it.\n\n"
            f"The message:\n{BRIEF}\n\n"
            "The message, from ada (member):\n"
            "Go on."
        )

    def test_a_restarts_brief_once_a_turn_reached_pilot_carries_it(
        self,
        session: DbSession,
        briefs: BriefService,
        called: Project,
        service_user: User,
        person: User,
    ) -> None:
        run = _call_chat(session, briefs, called, service_user)
        run.conversation_id = "conversation-1"
        session.flush()

        brief = briefs.definition_chat(called, person, "Go on.", AGAIN)

        assert brief.endswith(
            "The draft: project.md, empty. Started by a call.\n"
            "Attachments so far: none.\n"
            "Unattended: the draft is created when your turn ends, and nobody"
            " will answer an ask in it.\n\n"
            "The message, from ada (member):\n"
            "Go on."
        )

    def test_a_draft_taken_over_is_briefed_as_an_attended_one(
        self,
        container: ServiceContainer,
        briefs: BriefService,
        called: Project,
        service_user: User,
    ) -> None:
        ada = AuthContext(
            subject="subject-ada", email=None, name="Ada Example", roles={"editor"}
        )
        container.project_service().transition(
            ada, called.id, TransitionKind.UNATTENDED_OFF
        )
        call = Call(environment="Automation", for_handle="ada")

        brief = briefs.definition_chat(called, service_user, BRIEF, AT, call)

        assert "Unattended" not in brief
        assert "\nAttachments so far: none.\n\nThe message:\n" in brief


class TestCreateRefused:
    """The server's turn carrying Create's refusal to an unattended draft's
    definition chat (F151.2; DB 342; V11)."""

    def test_it_carries_the_refusal_in_creates_words_and_what_to_do(self) -> None:
        refusal = "Cannot create Camp site because the draft names no slug"

        assert create_refused(refusal) == (
            "The server tried to create the project at your turn's end, and"
            " Create was refused:\n"
            "Cannot create Camp site because the draft names no slug\n"
            "Mend the draft and end your turn: the server tries to create it"
            " again then."
        )


def _setup(db: DbSession, container: ServiceContainer, project: Project) -> Work:
    """The setup, placed at Create project."""
    return _job(db, container, project, WorkTrigger.SETUP, "Setting up the project")


LATER = datetime(2026, 10, 26, 11, 5, 40, tzinfo=UTC)
"""When a job held since `AT` leaves the queue or the pause."""


class TestSetup:
    """The setup's first Turn, triggered at Create project (design 3 §5.3;
    F49)."""

    def test_it_names_the_drafts_folder_the_opening_and_the_empty_plan(
        self,
        session: DbSession,
        container: ServiceContainer,
        briefs: BriefService,
        opened: Project,
        person: User,
    ) -> None:
        """Its state is its own seq, its trigger naming no item, and the open
        items; the plan holds nothing and the handbook is born empty."""
        opening = container.document_service().bear_opening(
            opened, "Ada Example started this project", person, "Soup?"
        )
        container.document_service().bear_handbook(opened, "")
        setup = _setup(session, container, opened)

        opening_path = session.get_one(Document, opening.id).path
        assert briefs.job(opened, setup, AT, AT) == (
            "/plan\n\n"
            'Pilot\'s brief · the setup · project "Soup club" ·'
            " /work/Projects/soup-club · 2026-10-26T09:30:15Z\n"
            f"{LINK}\n\n"
            "Auto pilot: off — the granted column asks for this session"
            " (rules/grants.md).\n\n"
            f"The project was created 2026-10-26T09:30:15Z from"
            f" draft-{opened.number}; its folder is now /work/Projects/soup-club.\n"
            f"The draft: project.md (the opening item {opening.id} holds the words"
            " that started it; the draft's copy and what the chat attached hang on"
            " it).\n"
            "The plan: plan.json, empty.\n\n"
            f"This job is seq {_seq(session, setup)} on the timeline.\n\n"
            f"{ITEMS}\n"
            f"{opening.seq} · opening · Ada Example started this project · open ·"
            f" {opening_path} · {opening.id}\n"
            f"{_seq(session, setup)} · work · Setting up the project · open ·"
            f" starting · no document · {setup.id}"
        )

    def test_under_creates_pause_it_says_what_it_adds_is_held(
        self,
        session: DbSession,
        container: ServiceContainer,
        briefs: BriefService,
        opened: Project,
        person: User,
    ) -> None:
        """Paused at Create's instant by Pilot, its trigger's, and still
        paused: the pause holds no setup, but every work item the setup adds
        is held until a person resumes it, and the brief says so under the
        switch (D083)."""
        container.document_service().bear_opening(
            opened, "Ada Example started this project", person, "Soup?"
        )
        pilot = session.scalars(
            select(User).where(User.kind_code == UserKind.AGENT)
        ).one()
        _transition(session, opened, pilot, TransitionKind.PAUSED, AT)
        opened.paused = True
        session.flush()

        assert (
            "Auto pilot: off — the granted column asks for this session"
            " (rules/grants.md).\n"
            "Create project paused the project: every work item you add is held"
            " until a person resumes it.\n\n"
            "The project was created 2026-10-26T09:30:15Z from"
        ) in briefs.job(opened, _setup(session, container, opened), AT, LATER)

    def test_once_a_resume_ended_creates_pause_it_has_no_pause_line(
        self,
        session: DbSession,
        container: ServiceContainer,
        briefs: BriefService,
        opened: Project,
        person: User,
    ) -> None:
        """Resumed, and paused again by a person before a Retry: Create's
        pause is over, and the setup's brief has no pause line, the pause
        holding no setup."""
        container.document_service().bear_opening(
            opened, "Ada Example started this project", person, "Soup?"
        )
        setup = _setup(session, container, opened)
        unpaused = briefs.job(opened, setup, AT, LATER)
        pilot = session.scalars(
            select(User).where(User.kind_code == UserKind.AGENT)
        ).one()
        _transition(session, opened, pilot, TransitionKind.PAUSED, AT)
        _transition(session, opened, person, TransitionKind.RESUMED, RESUMED_AT)
        _transition(session, opened, person, TransitionKind.PAUSED, LATER)
        opened.paused = True
        session.flush()

        assert briefs.job(opened, setup, AT, LATER) == unpaused
        assert "paused" not in unpaused

    def test_composed_later_its_stamp_and_switch_are_then_its_creation_creates(
        self,
        session: DbSession,
        container: ServiceContainer,
        briefs: BriefService,
        opened: Project,
        person: User,
    ) -> None:
        """Held, it is composed as it leaves the queue: the stamp and the
        switch are the record's then, Create's instant stays Create's (F59,
        F54.7)."""
        container.document_service().bear_opening(
            opened, "Ada Example started this project", person, "Soup?"
        )
        opened.autopilot = True
        session.flush()

        brief = briefs.job(opened, _setup(session, container, opened), AT, LATER)

        assert brief.startswith(
            "/plan\n\n"
            'Pilot\'s brief · the setup · project "Soup club" ·'
            " /work/Projects/soup-club · 2026-10-26T11:05:40Z\n"
            f"{LINK}\n\n"
            "Auto pilot: on — the granted column holds for this session"
            " (rules/grants.md).\n\n"
            "The project was created 2026-10-26T09:30:15Z from"
        )

    def test_a_project_with_no_title_is_named_by_its_folder_alone(
        self,
        session: DbSession,
        container: ServiceContainer,
        briefs: BriefService,
        opened: Project,
        person: User,
    ) -> None:
        """A draft with a body and no title names no project (`_frame`)."""
        opened.name = None
        session.flush()
        container.document_service().bear_opening(
            opened, "Ada Example started this project", person, "Soup?"
        )

        assert briefs.job(
            opened, _setup(session, container, opened), AT, AT
        ).startswith(
            "/plan\n\n"
            "Pilot's brief · the setup · /work/Projects/soup-club ·"
            f" 2026-10-26T09:30:15Z\n{LINK}\n\n"
        )


WORKER_ENV = "example-soup-3f2a1c"
ENDED = datetime(2026, 10, 26, 9, 29, 50, tzinfo=UTC)
LAST_WORDS = "Fixed the stock.\n\n  Registered the notes; ending the turn.\n"

DEBRIEF = "It went well, if slowly.\n  The second review was worth it.\n"
"""A stage session's debrief, invented, its words as given: the brief keeps
its indent and leaves off its end."""

ENTRY_WORDS = "The tests held; one flake, not mine."
"""A role's account in the debrief."""
STOCK = "# The stock\n\nLeek, not onion.\n"
CUT_OVER = """# The cut-over

```action id=A1
answer: Pilot does it
by: agent
at: 2026-10-26T09:00:00Z
```

```action id=A2
done: 2026-10-26T09:10:00Z
by: ada
note: Salted it myself
```

```action id=A3
answer: Pilot does it
by: agent
at: 2026-10-26T09:00:00Z
```

```action id=A4
```
"""


OWN_CLAIMED = """```action id=A1
answer: Pilot does it
by: agent
at: 2026-10-26T09:00:00Z
```
"""
"""An item of Pilot's own whose one action Pilot claimed for a worker (D224)."""


HOSTS = """# Plan review for 060

```decision id=D1
options:
  - Rotate now
  - Wait for the window
```

```question id=Q1
answer: Two hosts
by: ada
at: 2026-10-26T09:10:00Z
```

```question id=Q2
```

```action id=A1
answer: Pilot does it
by: agent
at: 2026-10-26T09:00:00Z
```
"""


def _worker_run(
    db: DbSession, container: ServiceContainer, project: Project, task: str | None
) -> models.Session:
    """A worker's run in an environment of Pilot's, placed on `task`."""
    db.add(Environment(id=WORKER_ENV, name="Soup-1", exempt=False))
    run = models.Session(
        project_id=project.id,
        environment_id=WORKER_ENV,
        kind_code="work",
        cwd="/work/Soup",
        controller_session="claude-7",
        token_hash="7" * 64,
        state_code=SessionState.RUNNING,
    )
    db.add(run)
    db.flush()
    container.record_service().place_work(
        project, run, "Fixing the stock", task, repo="example/Soup"
    )
    return run


def _turn_ended(
    db: DbSession, container: ServiceContainer, run: models.Session, words: str
) -> None:
    """The run's turn ended well at `ENDED` with `words`, as the relay ends
    it: its `result` record, the Session idle, its work item done."""
    turn = Turn(
        session_id=run.id,
        seq=1,
        message="Fix the stock.",
        started_at=ENDED,
        cause_code=TurnCause.BRIEF,
    )
    turn.ended_at = ENDED
    db.add(turn)
    db.flush()
    _records(db, container).append(
        run.id,
        RecordKind.RESULT,
        payload={"type": "result", "subtype": "success", "result": words},
        turn_id=turn.id,
        raw_offset=1,
        controller_session="claude-7",
    )
    run.state_code = SessionState.IDLE
    container.record_service().work_done(run.id, ENDED)


def _records(db: DbSession, container: ServiceContainer) -> SessionRecordService:
    return SessionRecordService(
        db,
        container.session_stream_service(),
        container.session_uses(),
    )


SUBJECT = "Slice 4 · The stock"
"""What a planning's debrief and its run's are an account of, invented."""

SEQS = "\n\nThis job is seq "
"""Where the project's state begins in a job's brief, after its own lines."""


def _planned(
    db: DbSession,
    container: ServiceContainer,
    project: Project,
    beside: models.Session,
    *,
    minutes: int,
) -> Item:
    """A planning of `SUBJECT` in `beside`'s environment, done: its debrief
    given, not completing the subject, and its one turn, which took
    `minutes`."""
    planning = models.Session(
        project_id=project.id,
        environment_id=beside.environment_id,
        kind_code="work",
        cwd="/work/Soup",
        token_hash=uuid.uuid4().hex,
        state_code=SessionState.IDLE,
    )
    db.add(planning)
    db.flush()
    work = container.record_service().place_work(
        project, planning, "Planning the stock"
    )
    work.debrief = "The plan took two rounds."
    work.debrief_subject, work.debrief_completes = SUBJECT, False
    turn_at(db, planning, ENDED - timedelta(minutes=minutes), ENDED)
    container.record_service().work_done(planning.id, ENDED)
    return db.get_one(Item, planning.id)


def _took(db: DbSession, run: models.Session, *, minutes: int) -> None:
    """The run's one Turn started `minutes` before it ended."""
    turn = db.scalars(select(Turn).where(Turn.session_id == run.id)).one()
    assert turn.ended_at is not None
    turn.started_at = turn.ended_at - timedelta(minutes=minutes)
    db.flush()


def _after(db: DbSession, container: ServiceContainer, run: models.Session) -> Work:
    """The job after the run's turn, placed at its end."""
    return _job(
        db,
        container,
        db.get_one(Project, run.project_id),
        WorkTrigger.WORKER_TURN_ENDED,
        "Deciding what is next",
        trigger_item_id=run.id,
    )


class TestWorkerTurnEnded:
    """The job after a worker's turn, once the turn-end read settled every
    document the run registered (design 3 §5.3, D2; F57.4; V03, V12)."""

    def test_every_line_that_holds_is_in_the_frames_order(
        self,
        session: DbSession,
        container: ServiceContainer,
        briefs: BriefService,
        opened: Project,
        person: User,
        project_session: models.Session,
    ) -> None:
        opened.autopilot = True
        assert container.plan_service().save(opened, json.dumps(PLAN).encode()) == []
        deferring = container.document_service().bear_item(
            opened, "decision", "Soup chores", project_session, DEFERRED
        )
        container.record_service().done(deferring, person)
        run = _worker_run(session, container, opened, "fix")
        documents = container.document_service()
        stock = documents.register(opened, run, "/work/Soup/stock.md").item
        notes = documents.register(opened, run, "/work/Soup/notes.md").item
        _attached(session, opened, run, "stock.txt")
        _attached(session, opened, run, "salt.txt")
        for position, attachment in enumerate(
            session.scalars(select(Attachment).order_by(Attachment.filename)), 1
        ):
            session.add(
                ItemAttachment(
                    item_id=run.id,
                    attachment_id=attachment.id,
                    position=position,
                    attached_at=AT,
                )
            )
        _turn_ended(session, container, run, LAST_WORDS)
        documents.publish_read(session.get_one(Document, stock.id), STOCK, run.id)
        documents.fail_read(session.get_one(Document, notes.id))
        _records(session, container).append(
            run.id,
            RecordKind.SERVER,
            payload={
                "type": READ_FAILED,
                "item": str(notes.id),
                "path": "/work/Soup/notes.md",
                "reason": "the controller answered 404 not-found: no such file",
            },
        )

        job = _after(session, container, run)

        brief = briefs.job(opened, job, AT, LATER)

        stock_path = session.get_one(Document, stock.id).path
        notes_path = session.get_one(Document, notes.id).path
        path = f"soup-club/{session.get_one(Document, deferring.id).path}"
        assert brief == (
            "/pre-rule\n\n"
            "Pilot's brief · a worker's turn ended · project \"Soup club\" ·"
            " /work/Projects/soup-club · 2026-10-26T11:05:40Z\n"
            f"{LINK}\n\n"
            "Auto pilot: on — the granted column holds for this session"
            " (rules/grants.md).\n\n"
            f'The work item: "Fixing the stock" ({run.id}), task fix "Fix the'
            ' stock", repository example/Soup, environment example-soup-3f2a1c,'
            " session claude-7; its turn ended 2026-10-26T09:29:50Z — the item's"
            ' last line: "Registered the notes; ending the turn.".\n'
            "Registered this run, in the order registered:\n"
            f"- {stock_path} ({stock.id}) — published\n"
            f"- {notes_path} ({notes.id}) — read failed: the controller answered"
            " 404 not-found: no such file\n"
            "Attached on the work item: 2 files (timeline.json lists them).\n\n"
            f"This job is seq {_seq(session, job)} on the timeline; the item its"
            f" trigger names, seq {_seq(session, run)}.\n\n"
            f"{PLANNED}\n\n"
            f"{ITEMS}\n"
            f"{stock.seq} · review · The stock · open · {stock_path} · {stock.id}\n"
            f"{notes.seq} · review · (no title) · open · no document · {notes.id}\n"
            f"{_seq(session, job)} · work · Deciding what is next · open ·"
            f" starting · no document · {job.id}\n\n"
            f"{PLAN_NOTES}\n"
            f"{HOMELESS}\n"
            f"- {deferring.id}/D1 in {path} (Soup chores), to: fix\n"
            f"- {deferring.id}/Q1 in {path} (Soup chores), to: plan"
        )

    def test_a_run_that_registered_nothing_says_so_and_no_line_holds_unheld(
        self,
        session: DbSession,
        container: ServiceContainer,
        briefs: BriefService,
        opened: Project,
    ) -> None:
        """No task, no text its turn ended with, nothing attached, no plan, no
        open item but the job and no handbook: each line left out."""
        run = _worker_run(session, container, opened, None)
        _turn_ended(session, container, run, "")
        job = _after(session, container, run)

        assert briefs.job(opened, job, AT, AT).split("\n\n")[3:] == [
            f'The work item: "Fixing the stock" ({run.id}), repository'
            " example/Soup, environment example-soup-3f2a1c, session claude-7;"
            " its turn ended 2026-10-26T09:29:50Z.\n"
            "Registered nothing this run.",
            f"This job is seq {_seq(session, job)} on the timeline; the item its"
            f" trigger names, seq {_seq(session, run)}.",
            f"{ITEMS}\n"
            f"{_seq(session, job)} · work · Deciding what is next · open ·"
            f" starting · no document · {job.id}",
        ]

    def test_a_run_with_nothing_to_pre_rule_opens_on_plan(
        self,
        session: DbSession,
        container: ServiceContainer,
        briefs: BriefService,
        opened: Project,
        project_session: models.Session,
    ) -> None:
        """P-405: no document registered, no debrief and no block researched
        leave the pass nothing, so the job opens on `/plan` under its own
        kind line, its lines as they were; a file attached and a claimed
        action given, which are `/plan`'s, leave it there."""
        documents = container.document_service()
        cut_over = documents.register(
            opened, project_session, "/work/Soup/cut-over.md"
        ).item
        documents.publish_read(
            session.get_one(Document, cut_over.id), CUT_OVER, project_session.id
        )
        run = _worker_run(session, container, opened, None)
        session.add(
            ClaimAssignment(
                work_id=run.id,
                block_id=session.scalars(
                    select(Block.id).where(
                        Block.document_id == cut_over.id, Block.local_id == "A1"
                    )
                ).one(),
            )
        )
        _attached(session, opened, run, "stock.txt")
        session.add(
            ItemAttachment(
                item_id=run.id,
                attachment_id=session.scalars(select(Attachment.id)).one(),
                position=1,
                attached_at=AT,
            )
        )
        session.flush()
        _turn_ended(session, container, run, "")

        brief = briefs.job(opened, _after(session, container, run), AT, LATER)

        path = session.get_one(Document, cut_over.id).path
        assert brief.split("\n\n")[:4] == [
            "/plan",
            "Pilot's brief · a worker's turn ended · project \"Soup club\" ·"
            f" /work/Projects/soup-club · 2026-10-26T11:05:40Z\n{LINK}",
            "Auto pilot: off — the granted column asks for this session"
            " (rules/grants.md).",
            f'The work item: "Fixing the stock" ({run.id}), repository'
            " example/Soup, environment example-soup-3f2a1c, session claude-7;"
            " its turn ended 2026-10-26T09:29:50Z.\n"
            "Registered nothing this run.\n"
            "Attached on the work item: 1 file (timeline.json lists it).\n"
            "The claimed actions given to this work item, as they stand:\n"
            f"- {path} ({cut_over.id}) A1 open, claimed",
        ]

    def test_a_document_whose_read_failed_opens_on_pre_rule(
        self,
        session: DbSession,
        container: ServiceContainer,
        briefs: BriefService,
        opened: Project,
    ) -> None:
        """A document the run registered is the pass's, read or not, as the
        job's title has it."""
        run = _worker_run(session, container, opened, None)
        documents = container.document_service()
        notes = documents.register(opened, run, "/work/Soup/notes.md").item
        _turn_ended(session, container, run, "")
        documents.fail_read(session.get_one(Document, notes.id))
        _records(session, container).append(
            run.id,
            RecordKind.SERVER,
            payload={
                "type": READ_FAILED,
                "item": str(notes.id),
                "path": "/work/Soup/notes.md",
                "reason": "no such file",
            },
        )

        brief = briefs.job(opened, _after(session, container, run), AT, AT)

        assert brief.split("\n\n")[0] == "/pre-rule"
        assert brief.split("\n\n")[3].split("\n")[1:] == [
            "Registered this run, in the order registered:",
            f"- {session.get_one(Document, notes.id).path} ({notes.id}) — read"
            " failed: no such file",
        ]

    def test_a_debrief_alone_opens_on_pre_rule(
        self,
        session: DbSession,
        container: ServiceContainer,
        briefs: BriefService,
        opened: Project,
    ) -> None:
        """The debrief is the pass's to read against the run (F52.4). One
        that gave no entry and no figures has neither heading; its work item
        is the one its notice carries, and a project with no journal saved
        is told it is empty."""
        run = _worker_run(session, container, opened, None)
        container.pilot_work_service().register_debrief(
            Worker(run.id, opened.id, WORKER_ENV, run.id), DEBRIEF, []
        )
        _turn_ended(session, container, run, "")

        brief = briefs.job(opened, _after(session, container, run), AT, AT)

        assert brief.split("\n\n")[0] == "/pre-rule"
        assert brief.split("\n\n")[3].split("\n")[1:] == [
            "Registered nothing this run.",
            DEBRIEFED,
            *DEBRIEF.rstrip().split("\n"),
            STAGE_TIMES,
            f'- "Fixing the stock" ({run.id}) — <1m',
            JOURNAL_EMPTY,
        ]

    def test_a_researched_block_alone_opens_on_pre_rule(
        self,
        session: DbSession,
        container: ServiceContainer,
        briefs: BriefService,
        opened: Project,
        project_session: models.Session,
    ) -> None:
        """A block the run researched is the pass's to route (F52.3)."""
        documents = container.document_service()
        review = documents.register(
            opened, project_session, "/work/Soup/review.md"
        ).item
        documents.publish_read(
            session.get_one(Document, review.id), HOSTS, project_session.id
        )
        run = _worker_run(session, container, opened, None)
        session.add(
            ResearchAssignment(
                work_id=run.id,
                block_id=session.scalars(
                    select(Block.id).where(
                        Block.document_id == review.id, Block.local_id == "D1"
                    )
                ).one(),
                named_at=AT,
            )
        )
        session.flush()
        _turn_ended(session, container, run, "")

        brief = briefs.job(opened, _after(session, container, run), AT, AT)

        path = session.get_one(Document, review.id).path
        assert brief.split("\n\n")[0] == "/pre-rule"
        assert brief.split("\n\n")[3].split("\n")[1:] == [
            "Registered nothing this run.",
            "The blocks this work item researched, as they stand:",
            f"- {path} ({review.id}) D1 open",
        ]

    def test_a_run_that_registered_nothing_carries_its_whole_final_message(
        self,
        session: DbSession,
        container: ServiceContainer,
        briefs: BriefService,
        opened: Project,
    ) -> None:
        """P-291: a finding stated only in the body of a silent turn's final
        message reaches the pass, quoted whole, in place of the last line."""
        run = _worker_run(session, container, opened, None)
        _turn_ended(session, container, run, LAST_WORDS)

        assert briefs.job(opened, _after(session, container, run), AT, AT).split(
            "\n\n"
        )[3] == (
            f'The work item: "Fixing the stock" ({run.id}), repository'
            " example/Soup, environment example-soup-3f2a1c, session claude-7;"
            " its turn ended 2026-10-26T09:29:50Z.\n"
            "Registered nothing this run. Its final message, whole:\n"
            "> Fixed the stock.\n"
            ">\n"
            ">   Registered the notes; ending the turn."
        )

    def test_the_claimed_actions_it_was_given_are_named_as_they_stand(
        self,
        session: DbSession,
        container: ServiceContainer,
        briefs: BriefService,
        opened: Project,
        project_session: models.Session,
    ) -> None:
        """Each action whose latest naming is this run, open while it is
        still claimed, else as its close reads; one a retry named since is
        the retry's (DB 260; design 3 §6.5)."""
        documents = container.document_service()
        cut_over = documents.register(
            opened, project_session, "/work/Soup/cut-over.md"
        ).item
        documents.publish_read(
            session.get_one(Document, cut_over.id), CUT_OVER, project_session.id
        )
        run = _worker_run(session, container, opened, None)
        retry = models.Session(
            project_id=opened.id,
            kind_code="work",
            cwd="/work/Soup",
            token_hash="8" * 64,
            state_code=SessionState.STARTING,
        )
        session.add(retry)
        session.flush()
        container.record_service().place_work(opened, retry, "Salting it again")
        blocks = dict(
            session.execute(
                select(Block.local_id, Block.id).where(Block.document_id == cut_over.id)
            ).all()
        )
        session.add_all(
            [
                *(
                    ClaimAssignment(work_id=run.id, block_id=blocks[local_id])
                    for local_id in ("A1", "A2", "A3", "A4")
                ),
                ClaimAssignment(work_id=retry.id, block_id=blocks["A3"]),
            ]
        )
        session.flush()
        _turn_ended(session, container, run, "")

        path = session.get_one(Document, cut_over.id).path
        assert briefs.job(opened, _after(session, container, run), AT, AT).split(
            "\n\n"
        )[3] == (
            f'The work item: "Fixing the stock" ({run.id}), repository'
            " example/Soup, environment example-soup-3f2a1c, session claude-7;"
            " its turn ended 2026-10-26T09:29:50Z.\n"
            "Registered nothing this run.\n"
            "The claimed actions given to this work item, as they stand:\n"
            f"- {path} ({cut_over.id}) A1 open, claimed\n"
            f'- {path} ({cut_over.id}) A2 done (by ada), pasted back: "Salted it'
            ' myself"\n'
            f"- {path} ({cut_over.id}) A4 open, its claim gone"
        )

    def test_a_claimed_action_of_an_item_of_pilots_own_is_named_by_its_path(
        self,
        session: DbSession,
        container: ServiceContainer,
        briefs: BriefService,
        opened: Project,
    ) -> None:
        """A claim names an action of an item of Pilot's own too (D224), given
        as a worker's document's is, for its `done`."""
        chat = models.Session(
            project_id=opened.id,
            kind_code="chat",
            cwd="/work/PilotProjects",
            token_hash="9" * 64,
            state_code=SessionState.RUNNING,
        )
        session.add(chat)
        session.flush()
        own = container.document_service().bear_item(
            opened, "action", "Salt the stock", chat, OWN_CLAIMED
        )
        run = _worker_run(session, container, opened, None)
        session.add(
            ClaimAssignment(
                work_id=run.id,
                block_id=session.scalars(
                    select(Block.id).where(
                        Block.document_id == own.id, Block.local_id == "A1"
                    )
                ).one(),
            )
        )
        session.flush()
        _turn_ended(session, container, run, "")

        path = session.get_one(Document, own.id).path
        assert briefs.job(opened, _after(session, container, run), AT, AT).split(
            "\n\n"
        )[3].split("\n")[-2:] == [
            "The claimed actions given to this work item, as they stand:",
            f"- {path} ({own.id}) A1 open, claimed",
        ]

    def test_the_stages_full_debrief_follows_what_is_attached_whole(
        self,
        session: DbSession,
        container: ServiceContainer,
        briefs: BriefService,
        opened: Project,
        project_session: models.Session,
    ) -> None:
        """F52.4, DB 328: after the documents registered and the files
        attached, before the claimed actions: the stage session's words as
        given; every entry in the order given, under its section, round, role
        and time, a pass or a fail where it has one, the why of the round it
        opens and its words whole, set in; the loop's figures as given; the
        planning that waits on the run's subject and the run, each with its
        stage's time; and the journal whole (design 3 §5.3)."""
        documents = container.document_service()
        documents.bear_journal(opened, JOURNALLED)
        cut_over = documents.register(
            opened, project_session, "/work/Soup/cut-over.md"
        ).item
        documents.publish_read(
            session.get_one(Document, cut_over.id), CUT_OVER, project_session.id
        )
        planning = _planned(session, container, opened, project_session, minutes=17)
        run = _worker_run(session, container, opened, None)
        session.add(
            ClaimAssignment(
                work_id=run.id,
                block_id=session.scalars(
                    select(Block.id).where(
                        Block.document_id == cut_over.id, Block.local_id == "A1"
                    )
                ).one(),
            )
        )
        _attached(session, opened, run, "stock.txt")
        session.add(
            ItemAttachment(
                item_id=run.id,
                attachment_id=session.scalars(
                    select(Attachment.id).where(Attachment.filename == "stock.txt")
                ).one(),
                position=1,
                attached_at=AT,
            )
        )
        session.flush()
        container.pilot_work_service().register_debrief(
            Worker(run.id, opened.id, WORKER_ENV, run.id),
            DEBRIEF,
            [
                DebriefEntryRequestSchema(
                    section="P1 · The stock",
                    round=1,
                    role="code-writer",
                    duration=6000,
                    words="Leek, not onion.\n\nIt took a while to find.\n",
                ),
                DebriefEntryRequestSchema(
                    section="P1 · The stock", round=1, role="gate", duration=59
                ),
                DebriefEntryRequestSchema(
                    section="P1 · The stock",
                    round=2,
                    role="code-writer",
                    duration=90,
                    words="Salted it.",
                    why="The gate was red:\nthe stock boiled over.",
                ),
                DebriefEntryRequestSchema(
                    section="P1 · The stock",
                    round=2,
                    role="gate",
                    duration=60,
                    passed=False,
                ),
                DebriefEntryRequestSchema(
                    section="Test phase",
                    round=1,
                    role="test-agent",
                    duration=3570,
                    words=ENTRY_WORDS,
                ),
                DebriefEntryRequestSchema(
                    section="Test phase",
                    round=1,
                    role="suite",
                    duration=3600,
                    passed=True,
                ),
            ],
            subject=SUBJECT,
            figures=FIGURES,
        )
        # The first three entries moved off their positions and back: each
        # such UPDATE writes the row anew, at the table's end, so that a read
        # in the table's own order hands the entries back out of position.
        for moved, by in (
            (DebriefEntry.position <= 3, 100),
            (DebriefEntry.position > 100, -100),
        ):
            session.execute(
                update(DebriefEntry)
                .where(DebriefEntry.work_id == run.id, moved)
                .values(position=DebriefEntry.position + by)
                .execution_options(synchronize_session=False)
            )
        _turn_ended(session, container, run, "")
        _took(session, run, minutes=100)

        brief = briefs.job(opened, _after(session, container, run), AT, AT)

        path = session.get_one(Document, cut_over.id).path
        assert brief[brief.index("The work item:") : brief.index(SEQS)] == (
            f'The work item: "Fixing the stock" ({run.id}), repository'
            " example/Soup, environment example-soup-3f2a1c, session claude-7;"
            " its turn ended 2026-10-26T09:29:50Z.\n"
            "Registered nothing this run.\n"
            "Attached on the work item: 1 file (timeline.json lists it).\n"
            f"{DEBRIEFED}\n"
            f"{DEBRIEF.rstrip()}\n"
            f"{ENTRIES}\n"
            "- P1 · The stock · round 1 · code-writer · 1h 40m\n"
            "  Leek, not onion.\n"
            "  \n"
            "  It took a while to find.\n"
            "- P1 · The stock · round 1 · gate · <1m\n"
            "- P1 · The stock · round 2 · code-writer · 2m\n"
            "  Why this round was needed: The gate was red:\n"
            "  the stock boiled over.\n"
            "  Salted it.\n"
            "- P1 · The stock · round 2 · gate · 1m · failed\n"
            "- Test phase · round 1 · test-agent · 1h 00m\n"
            f"  {ENTRY_WORDS}\n"
            "- Test phase · round 1 · suite · 1h 00m · passed\n"
            f"{FIGURES_GIVEN}\n"
            f"{FIGURES}\n"
            f"{STAGE_TIMES}\n"
            f'- "Planning the stock" ({planning.id}) — 17m\n'
            f'- "Fixing the stock" ({run.id}) — 1h 40m\n'
            f"{JOURNAL}\n"
            f"{JOURNALLED.rstrip()}\n"
            "The claimed actions given to this work item, as they stand:\n"
            f"- {path} ({cut_over.id}) A1 open, claimed"
        )

    def test_a_retrys_brief_names_the_work_items_the_notice_carries_already(
        self,
        session: DbSession,
        container: ServiceContainer,
        briefs: BriefService,
        opened: Project,
        project_session: models.Session,
    ) -> None:
        """A pass's stop or failure placed the notice before the Retry that
        writes its lines (DB 609): the brief names the work items it carries,
        not a planning of the subject done since."""
        planning = _planned(session, container, opened, project_session, minutes=17)
        run = _worker_run(session, container, opened, None)
        container.pilot_work_service().register_debrief(
            Worker(run.id, opened.id, WORKER_ENV, run.id), DEBRIEF, [], subject=SUBJECT
        )
        _turn_ended(session, container, run, "")
        container.record_service().place_debrief_notice(
            opened, session.get_one(Item, run.id)
        )
        later = _planned(session, container, opened, project_session, minutes=5)

        brief = briefs.job(opened, _after(session, container, run), AT, AT)

        lines = brief.split("\n")
        at = lines.index(STAGE_TIMES)
        assert lines[at + 1 : at + 4] == [
            f'- "Planning the stock" ({planning.id}) — 17m',
            f'- "Fixing the stock" ({run.id}) — <1m',
            JOURNAL_EMPTY,
        ]
        assert str(later.id) not in brief

    def test_a_continuation_names_the_claimed_actions_of_the_run_it_continues(
        self,
        session: DbSession,
        container: ServiceContainer,
        briefs: BriefService,
        opened: Project,
        project_session: models.Session,
    ) -> None:
        """A continuation, on the run's conversation, names the actions whose
        latest naming is the run as the run's own brief does; one a retry, on
        a conversation of its own, named since is the retry's (D100)."""
        documents = container.document_service()
        cut_over = documents.register(
            opened, project_session, "/work/Soup/cut-over.md"
        ).item
        documents.publish_read(
            session.get_one(Document, cut_over.id), CUT_OVER, project_session.id
        )
        run = _worker_run(session, container, opened, None)
        run.conversation_id = "conversation-1"
        retry = models.Session(
            project_id=opened.id,
            kind_code="work",
            cwd="/work/Soup",
            conversation_id="conversation-2",
            token_hash="8" * 64,
            state_code=SessionState.STARTING,
        )
        session.add(retry)
        session.flush()
        container.record_service().place_work(opened, retry, "Salting it again")
        blocks = dict(
            session.execute(
                select(Block.local_id, Block.id).where(Block.document_id == cut_over.id)
            ).all()
        )
        session.add_all(
            [
                *(
                    ClaimAssignment(work_id=run.id, block_id=blocks[local_id])
                    for local_id in ("A1", "A3")
                ),
                ClaimAssignment(work_id=retry.id, block_id=blocks["A3"]),
            ]
        )
        session.flush()
        continuation = models.Session(
            project_id=opened.id,
            environment_id=WORKER_ENV,
            kind_code="work",
            cwd="/work/Soup",
            controller_session="claude-8",
            conversation_id="conversation-1",
            token_hash="9" * 64,
            state_code=SessionState.RUNNING,
        )
        session.add(continuation)
        session.flush()
        container.record_service().place_work(
            opened, continuation, "Fixing the stock", repo="example/Soup"
        )
        _turn_ended(session, container, continuation, "")

        path = session.get_one(Document, cut_over.id).path
        assert briefs.job(
            opened, _after(session, container, continuation), AT, AT
        ).split("\n\n")[3] == (
            f'The work item: "Fixing the stock" ({continuation.id}), repository'
            " example/Soup, environment example-soup-3f2a1c, session claude-8;"
            " its turn ended 2026-10-26T09:29:50Z.\n"
            "Registered nothing this run.\n"
            "The claimed actions given to this work item, as they stand:\n"
            f"- {path} ({cut_over.id}) A1 open, claimed"
        )

    def test_the_blocks_it_researched_are_named_as_they_stand_on_its_conversation(
        self,
        session: DbSession,
        container: ServiceContainer,
        briefs: BriefService,
        opened: Project,
        project_session: models.Session,
    ) -> None:
        """Each block whose latest research naming is a work item on the
        run's conversation, open while unanswered, a claim since among them,
        else as its answer reads; one a later check, on a conversation of its
        own, named since is that check's (DB 292; F52.3)."""
        documents = container.document_service()
        review = documents.register(
            opened, project_session, "/work/Soup/review.md"
        ).item
        documents.publish_read(
            session.get_one(Document, review.id), HOSTS, project_session.id
        )
        run = _worker_run(session, container, opened, None)
        run.conversation_id = "conversation-1"
        again = models.Session(
            project_id=opened.id,
            kind_code="work",
            cwd="/work/Soup",
            conversation_id="conversation-2",
            token_hash="8" * 64,
            state_code=SessionState.STARTING,
        )
        session.add(again)
        session.flush()
        container.record_service().place_work(opened, again, "Trying one host")
        blocks = dict(
            session.execute(
                select(Block.local_id, Block.id).where(Block.document_id == review.id)
            ).all()
        )
        session.add_all(
            [
                *(
                    ResearchAssignment(
                        work_id=run.id, block_id=blocks[local_id], named_at=AT
                    )
                    for local_id in ("D1", "Q1", "Q2", "A1")
                ),
                ResearchAssignment(
                    work_id=again.id, block_id=blocks["Q2"], named_at=LATER
                ),
            ]
        )
        session.flush()
        continuation = models.Session(
            project_id=opened.id,
            environment_id=WORKER_ENV,
            kind_code="work",
            cwd="/work/Soup",
            controller_session="claude-8",
            conversation_id="conversation-1",
            token_hash="9" * 64,
            state_code=SessionState.RUNNING,
        )
        session.add(continuation)
        session.flush()
        container.record_service().place_work(
            opened, continuation, "Checking the hosts", repo="example/Soup"
        )
        _turn_ended(session, container, continuation, "")

        path = session.get_one(Document, review.id).path
        assert briefs.job(
            opened, _after(session, container, continuation), AT, AT
        ).split("\n\n")[3] == (
            f'The work item: "Checking the hosts" ({continuation.id}), repository'
            " example/Soup, environment example-soup-3f2a1c, session claude-8;"
            " its turn ended 2026-10-26T09:29:50Z.\n"
            "Registered nothing this run.\n"
            "The blocks this work item researched, as they stand:\n"
            f"- {path} ({review.id}) D1 open\n"
            f'- {path} ({review.id}) Q1 "Two hosts" (by ada)\n'
            f"- {path} ({review.id}) A1 open, claimed"
        )

    def test_a_block_the_reading_handed_back_is_left_to_the_operator(
        self,
        session: DbSession,
        container: ServiceContainer,
        briefs: BriefService,
        opened: Project,
        project_session: models.Session,
    ) -> None:
        """A claimed action and a researched block whose run handed them back,
        the job after its first turn failed and not retried, are the
        person's for the rest of the run: the job after a later turn of it
        is told to leave them (held through the run, slice 036)."""
        documents = container.document_service()
        cut_over = documents.register(
            opened, project_session, "/work/Soup/cut-over.md"
        ).item
        review = documents.register(
            opened, project_session, "/work/Soup/review.md"
        ).item
        for item, text in ((cut_over, CUT_OVER), (review, HOSTS)):
            documents.publish_read(
                session.get_one(Document, item.id), text, project_session.id
            )
        run = _worker_run(session, container, opened, None)
        run.conversation_id = "conversation-1"
        session.add_all(
            [
                ClaimAssignment(
                    work_id=run.id,
                    block_id=session.scalars(
                        select(Block.id).where(
                            Block.document_id == cut_over.id, Block.local_id == "A1"
                        )
                    ).one(),
                ),
                ResearchAssignment(
                    work_id=run.id,
                    block_id=session.scalars(
                        select(Block.id).where(
                            Block.document_id == review.id, Block.local_id == "D1"
                        )
                    ).one(),
                    named_at=AT,
                ),
            ]
        )
        session.flush()
        _turn_ended(session, container, run, "")
        failed = models.Session(
            project_id=opened.id,
            kind_code="job",
            cwd="/work/PilotProjects",
            token_hash="6" * 64,
            state_code=SessionState.FAILED,
        )
        session.add(failed)
        session.flush()
        container.record_service().place_work(
            opened,
            failed,
            "Pre-ruling",
            trigger=WorkTrigger.WORKER_TURN_ENDED,
            trigger_item_id=run.id,
        )
        continuation = models.Session(
            project_id=opened.id,
            environment_id=WORKER_ENV,
            kind_code="work",
            cwd="/work/Soup",
            controller_session="claude-8",
            conversation_id="conversation-1",
            token_hash="9" * 64,
            state_code=SessionState.RUNNING,
        )
        session.add(continuation)
        session.flush()
        container.record_service().place_work(
            opened, continuation, "Fixing the stock", repo="example/Soup"
        )
        _turn_ended(session, container, continuation, "")

        cut_over_path = session.get_one(Document, cut_over.id).path
        review_path = session.get_one(Document, review.id).path
        brief = briefs.job(
            opened, _after(session, container, continuation), AT, AT
        ).split("\n\n")[3]
        assert brief.splitlines()[-4:] == [
            "The claimed actions given to this work item, as they stand:",
            f"- {cut_over_path} ({cut_over.id}) A1 open, claimed, handed back to"
            " the operator: leave it to them",
            "The blocks this work item researched, as they stand:",
            f"- {review_path} ({review.id}) D1 open, handed back to the operator:"
            " leave it to them",
        ]

    def test_a_trigger_in_a_pause_carries_it_after_the_switch(
        self,
        session: DbSession,
        container: ServiceContainer,
        briefs: BriefService,
        opened: Project,
        person: User,
    ) -> None:
        run = _worker_run(session, container, opened, None)
        _turn_ended(session, container, run, LAST_WORDS)
        _transition(session, opened, person, TransitionKind.PAUSED, PAUSED_AT)
        _transition(session, opened, person, TransitionKind.RESUMED, RESUMED_AT)

        assert briefs.job(opened, _after(session, container, run), AT, LATER).split(
            "\n\n"
        )[2] == (
            "Auto pilot: off — the granted column asks for this session"
            f" (rules/grants.md).\n{PAUSE_LINE}"
        )


CACHE = """# The cut-over

```question id=Q1
```

## Which cache?

```decision id=D2
options:
  - OpenAPI
  - Vite
```

## Keep the shim?

```decision id=D4
options:
  - Keep
  - Drop
```
"""
ASKED = datetime(2026, 10, 26, 9, 31, 0, tzinfo=UTC)
REPLIED = datetime(2026, 10, 26, 9, 40, 0, tzinfo=UTC)
ASKS_NOTHING = (
    "This pass asks nothing: what is still unclear is the operator's, the"
    " clarification beside the ask."
)


class TestWriterAnswered:
    """The job after a clarification run's turn: the run, the questions as
    asked and the writer's answer as each document records it, and that the
    pass asks nothing (design 3 §5.1, §5.3; DB 256, 257; V08)."""

    def _asked(
        self,
        db: DbSession,
        container: ServiceContainer,
        project: Project,
        documents: dict[str, str],
        questions: list[tuple[str, str, str]],
    ) -> tuple[models.Session, dict[str, Item]]:
        """A worker's run on task fix that registered `documents`, by path,
        its turn ended, and the pass after it, which asked `questions`, each
        a path, a local id and the question, in that order."""
        assert container.plan_service().save(project, json.dumps(PLAN).encode()) == []
        run = _worker_run(db, container, project, "fix")
        run.conversation_id = "conv-soup"
        registered = {
            path: container.document_service().register(project, run, path).item
            for path in documents
        }
        _turn_ended(db, container, run, LAST_WORDS)
        for path, text in documents.items():
            container.document_service().publish_read(
                db.get_one(Document, registered[path].id), text, run.id
            )
        asking = models.Session(
            project_id=project.id,
            kind_code="job",
            cwd="/work/PilotProjects",
            token_hash="9" * 64,
            state_code=SessionState.IDLE,
        )
        db.add(asking)
        db.flush()
        turn = Turn(
            session_id=asking.id,
            seq=1,
            message="/pre-rule",
            started_at=ASKED,
            cause_code=TurnCause.BRIEF,
        )
        db.add(turn)
        container.record_service().place_work(
            project,
            asking,
            "Pre-ruling soup-club/2",
            trigger=WorkTrigger.WORKER_TURN_ENDED,
            trigger_item_id=run.id,
        )
        for path, local_id, question in questions:
            db.add(
                WriterQuestion(
                    turn_id=turn.id,
                    block_id=db.scalars(
                        select(Block.id).where(
                            Block.document_id == registered[path].id,
                            Block.local_id == local_id,
                        )
                    ).one(),
                    question=question,
                    asked_at=ASKED,
                )
            )
        db.flush()
        return asking, registered

    def _clarifying(
        self,
        db: DbSession,
        container: ServiceContainer,
        project: Project,
        asking: models.Session,
        reply: str | None,
        title: str,
    ) -> models.Session:
        """The pass's clarification run, its turn ended at `REPLIED` with
        `reply`."""
        clarifying = models.Session(
            project_id=project.id,
            environment_id=WORKER_ENV,
            kind_code="work",
            conversation_id="conv-soup",
            cwd="/work/Soup",
            token_hash="8" * 64,
            state_code=SessionState.IDLE,
        )
        db.add(clarifying)
        db.flush()
        container.record_service().place_work(
            project, clarifying, title, "fix", repo="example/Soup"
        )
        db.add(
            ClarificationRun(
                id=clarifying.id,
                pass_id=asking.id,
                reply=reply,
                replied_at=None if reply is None else REPLIED,
            )
        )
        container.record_service().work_done(clarifying.id, REPLIED)
        return clarifying

    def test_a_split_reply_per_block_and_every_line_in_the_frames_order(
        self,
        session: DbSession,
        container: ServiceContainer,
        briefs: BriefService,
        opened: Project,
    ) -> None:
        asking, registered = self._asked(
            session,
            container,
            opened,
            {"/work/Soup/cut-over.md": CACHE},
            [
                (
                    "/work/Soup/cut-over.md",
                    "D2",
                    'Does "the cache" mean the OpenAPI one?',
                ),
                ("/work/Soup/cut-over.md", "D4", "Which file is the shim?"),
                ("/work/Soup/cut-over.md", "Q1", "How long is the cut-over?"),
            ],
        )
        clarifying = self._clarifying(
            session,
            container,
            opened,
            asking,
            "Answers below.\n\n## D2\nThe OpenAPI cache.\n\n## D4\nThe old loader,"
            "\nkept until the client is regenerated.\n\n## Q1\nAn hour.",
            "Clarify cut-over.md",
        )
        run = session.get_one(Item, session.get_one(Work, asking.id).trigger_item_id)
        cut_over = registered["/work/Soup/cut-over.md"]

        job = _after(session, container, clarifying)

        brief = briefs.job(opened, job, AT, LATER)

        path = session.get_one(Document, cut_over.id).path
        assert brief == (
            "/pre-rule\n\n"
            'Pilot\'s brief · the writer answered · project "Soup club" ·'
            " /work/Projects/soup-club · 2026-10-26T11:05:40Z\n"
            f"{LINK}\n\n"
            "Auto pilot: off — the granted column asks for this session"
            " (rules/grants.md).\n\n"
            'The clarification run: "Clarify cut-over.md"'
            f' ({clarifying.id}), of the work item "Fixing the stock" ({run.id}),'
            " task fix; its turn ended 2026-10-26T09:40:00Z.\n"
            f"Asked 2026-10-26T09:31:00Z on {path} ({cut_over.id}):\n"
            "- Q1: How long is the cut-over?\n"
            '- D2 "Which cache?": Does "the cache" mean the OpenAPI one?\n'
            '- D4 "Keep the shim?": Which file is the shim?\n'
            "The writer's answer, as recorded on the document:\n"
            "- Q1: An hour.\n"
            "- D2: The OpenAPI cache.\n"
            "- D4: The old loader,\n"
            "  kept until the client is regenerated.\n"
            f"Registered this run: nothing. {ASKS_NOTHING}\n\n"
            f"This job is seq {_seq(session, job)} on the timeline; the item its"
            f" trigger names, seq {_seq(session, clarifying)}.\n\n"
            f"{PLANNED}\n\n"
            f"{ITEMS}\n"
            f"{cut_over.seq} · document · The cut-over · open · {path} ·"
            f" {cut_over.id}\n"
            f"{_seq(session, asking)} · work · Pre-ruling soup-club/2 · open ·"
            f" idle · no document · {asking.id}\n"
            f"{_seq(session, job)} · work · Deciding what is next · open ·"
            f" starting · no document · {job.id}\n\n"
            f"{PLAN_NOTES}"
        )

    def test_a_debrief_its_session_gave_follows_what_it_registered(
        self,
        session: DbSession,
        container: ServiceContainer,
        briefs: BriefService,
        opened: Project,
    ) -> None:
        """DB 328: the pass after the clarification run's turn is handed the
        run's own debrief, in full as any run's; the work item's it clarifies
        stays the work item's. Its stage's time is its conversation's up to
        it, the work item's turn with its own (DB 637)."""
        asking, _ = self._asked(
            session,
            container,
            opened,
            {"/work/Soup/cut-over.md": CACHE},
            [("/work/Soup/cut-over.md", "D2", "Which cache?")],
        )
        clarifying = self._clarifying(
            session, container, opened, asking, "The OpenAPI one.", "Clarify it"
        )
        worker_id = session.get_one(Work, asking.id).trigger_item_id
        assert worker_id is not None
        for work_id, debrief, words in (
            (clarifying.id, DEBRIEF, ENTRY_WORDS),
            (worker_id, "Not this.", "Nor this."),
        ):
            session.get_one(Work, work_id).debrief = debrief
            session.add(
                DebriefEntry(
                    work_id=work_id,
                    position=1,
                    section="Test phase",
                    round=1,
                    role="test-agent",
                    duration=60,
                    words=words,
                )
            )
        session.flush()
        _took(session, session.get_one(models.Session, worker_id), minutes=10)
        turn_at(session, clarifying, REPLIED - timedelta(minutes=3), REPLIED)

        brief = briefs.job(opened, _after(session, container, clarifying), AT, AT)

        assert brief[: brief.index(SEQS)].endswith(
            f"Registered this run: nothing. {ASKS_NOTHING}\n"
            f"{DEBRIEFED}\n"
            f"{DEBRIEF.rstrip()}\n"
            f"{ENTRIES}\n"
            "- Test phase · round 1 · test-agent · 1m\n"
            f"  {ENTRY_WORDS}\n"
            f"{STAGE_TIMES}\n"
            f'- "Clarify it" ({clarifying.id}) — 13m\n'
            f"{JOURNAL_EMPTY}"
        )
        assert "Not this." not in brief
        assert "Nor this." not in brief

    def test_a_reply_that_did_not_keep_the_headings_is_quoted_whole(
        self,
        session: DbSession,
        container: ServiceContainer,
        briefs: BriefService,
        opened: Project,
    ) -> None:
        asking, registered = self._asked(
            session,
            container,
            opened,
            {"/work/Soup/cut-over.md": CACHE},
            [
                ("/work/Soup/cut-over.md", "D2", "Which cache?"),
                ("/work/Soup/cut-over.md", "D4", "Which shim?"),
            ],
        )
        clarifying = self._clarifying(
            session,
            container,
            opened,
            asking,
            "## D2\nThe OpenAPI cache.\n\nThe shim is the old loader.",
            "Clarify cut-over.md",
        )

        group = briefs.job(
            opened, _after(session, container, clarifying), AT, LATER
        ).split("\n\n")[3]

        cut_over = registered["/work/Soup/cut-over.md"]
        path = session.get_one(Document, cut_over.id).path
        assert group.split("\n")[1:] == [
            f"Asked 2026-10-26T09:31:00Z on {path} ({cut_over.id}):",
            '- D2 "Which cache?": Which cache?',
            '- D4 "Keep the shim?": Which shim?',
            "The writer's answer, as recorded on the document, whole — the reply"
            " did not keep the asked headings:",
            "> ## D2",
            "> The OpenAPI cache.",
            ">",
            "> The shim is the old loader.",
            f"Registered this run: nothing. {ASKS_NOTHING}",
        ]

    def test_a_turn_that_ended_with_no_text_has_no_answer(
        self,
        session: DbSession,
        container: ServiceContainer,
        briefs: BriefService,
        opened: Project,
    ) -> None:
        asking, _ = self._asked(
            session,
            container,
            opened,
            {"/work/Soup/cut-over.md": CACHE},
            [("/work/Soup/cut-over.md", "Q1", "How long?")],
        )
        clarifying = self._clarifying(
            session, container, opened, asking, None, "Clarify cut-over.md"
        )

        group = briefs.job(
            opened, _after(session, container, clarifying), AT, LATER
        ).split("\n\n")[3]

        assert group.split("\n")[2:] == [
            "- Q1: How long?",
            "The writer's answer: none — the run's turn ended with no text.",
            f"Registered this run: nothing. {ASKS_NOTHING}",
        ]

    def test_each_document_in_timeline_order_and_what_the_run_registered_anyway(
        self,
        session: DbSession,
        container: ServiceContainer,
        briefs: BriefService,
        opened: Project,
    ) -> None:
        """Two documents of one pass, a local id they share named by its
        document's path; the files attached on the run and a document it
        registered anyway listed as any run's."""
        asking, registered = self._asked(
            session,
            container,
            opened,
            {"/work/Soup/cut-over.md": CACHE, "/work/Soup/drain.md": STOCK + CACHE},
            [
                ("/work/Soup/drain.md", "Q1", "Which queue?"),
                ("/work/Soup/cut-over.md", "Q1", "How long?"),
            ],
        )
        clarifying = self._clarifying(
            session,
            container,
            opened,
            asking,
            "## /work/Soup/cut-over.md Q1\nAn hour.\n## /work/Soup/drain.md Q1\n"
            "The v1 broker's.",
            "Clarify cut-over.md and drain.md",
        )
        notes = (
            container.document_service()
            .register(opened, clarifying, "/work/Soup/notes.md")
            .item
        )
        container.document_service().publish_read(
            session.get_one(Document, notes.id), STOCK, clarifying.id
        )
        _attached(session, opened, clarifying, "salt.txt")
        session.add(
            ItemAttachment(
                item_id=clarifying.id,
                attachment_id=session.scalars(select(Attachment.id)).one(),
                position=1,
                attached_at=AT,
            )
        )
        session.flush()

        group = briefs.job(
            opened, _after(session, container, clarifying), AT, LATER
        ).split("\n\n")[3]

        cut_over = session.get_one(Document, registered["/work/Soup/cut-over.md"].id)
        drain = session.get_one(Document, registered["/work/Soup/drain.md"].id)
        assert group.split("\n")[1:] == [
            f"Asked 2026-10-26T09:31:00Z on {cut_over.path} ({cut_over.id}):",
            "- Q1: How long?",
            "The writer's answer, as recorded on the document:",
            "- Q1: An hour.",
            f"Asked 2026-10-26T09:31:00Z on {drain.path} ({drain.id}):",
            "- Q1: Which queue?",
            "The writer's answer, as recorded on the document:",
            "- Q1: The v1 broker's.",
            "Attached on the work item: 1 file (timeline.json lists it).",
            "Registered this run, in the order registered:",
            f"- {session.get_one(Document, notes.id).path} ({notes.id}) — published",
            ASKS_NOTHING,
        ]


PAUSED_AT = datetime(2026, 10, 26, 9, 0, 0, tzinfo=UTC)
RESUMED_AT = datetime(2026, 10, 26, 11, 5, 0, tzinfo=UTC)
PAUSE_LINE = (
    "Paused 2026-10-26T09:00:00Z to 2026-10-26T11:05:00Z: this job's trigger"
    " happened while the project was paused; the record moved on meanwhile."
)


class TestJobPause:
    """A job whose trigger came while its project was paused carries the
    pause it came in, its interval and that the record moved on (design 3
    §5.2; F141.4; V11). The setup carries none: the pause holds it not; it
    says Create's pause instead (D083, `TestSetup`)."""

    @pytest.fixture
    def job(
        self, session: DbSession, container: ServiceContainer, opened: Project
    ) -> Work:
        """The job after a worker's turn, as the brief reads it."""
        run = _worker_run(session, container, opened, None)
        _turn_ended(session, container, run, LAST_WORDS)
        return _after(session, container, run)

    def test_a_trigger_in_a_pause_carries_it_after_the_switch(
        self,
        session: DbSession,
        briefs: BriefService,
        opened: Project,
        person: User,
        job: Work,
    ) -> None:
        _transition(session, opened, person, TransitionKind.PAUSED, PAUSED_AT)
        _transition(session, opened, person, TransitionKind.RESUMED, RESUMED_AT)

        assert briefs.job(opened, job, AT, LATER).split("\n\n")[2] == (
            "Auto pilot: off — the granted column asks for this session"
            f" (rules/grants.md).\n{PAUSE_LINE}"
        )

    def test_of_two_pauses_it_names_the_one_its_trigger_came_in(
        self,
        session: DbSession,
        briefs: BriefService,
        opened: Project,
        person: User,
        job: Work,
    ) -> None:
        early = datetime(2026, 10, 26, 8, 0, 0, tzinfo=UTC)
        _transition(session, opened, person, TransitionKind.PAUSED, early)
        _transition(
            session, opened, person, TransitionKind.RESUMED, early.replace(minute=30)
        )
        _transition(session, opened, person, TransitionKind.PAUSED, PAUSED_AT)
        _transition(session, opened, person, TransitionKind.RESUMED, RESUMED_AT)
        _transition(
            session, opened, person, TransitionKind.PAUSED, RESUMED_AT.replace(minute=6)
        )
        _transition(
            session,
            opened,
            person,
            TransitionKind.RESUMED,
            RESUMED_AT.replace(minute=7),
        )

        assert PAUSE_LINE in briefs.job(opened, job, AT, LATER)

    @pytest.mark.parametrize(
        ("paused", "resumed"),
        [
            # Over before the trigger came.
            (PAUSED_AT, PAUSED_AT.replace(minute=30)),
            # Begun after it, while the job waited its turn.
            (AT.replace(minute=45), RESUMED_AT),
        ],
    )
    def test_a_trigger_outside_a_pause_carries_none(
        self,
        session: DbSession,
        briefs: BriefService,
        opened: Project,
        person: User,
        paused: datetime,
        resumed: datetime,
        job: Work,
    ) -> None:
        _transition(session, opened, person, TransitionKind.PAUSED, paused)
        _transition(session, opened, person, TransitionKind.RESUMED, resumed)

        assert "Paused" not in briefs.job(opened, job, AT, LATER)


CONFIRM = """---
title: Push the stock
step: fix
---

```decision id=C1
type: confirmation
because: rider
proposal: Push the three commits.
```
"""

CHOICE = """---
title: Leek or onion
---

```decision id=D1
options:
  - Leek
  - Onion
```
"""

AGREE = """---
title: Salt it
---

```decision id=D1
proposal: Salt it.
```
"""

ASK = """---
title: When to taste
---

```question id=Q1
```
"""

CHORE = """---
title: Stir the pot
---

```action id=A1
```
"""

PLAN_DONE = """---
title: Soup plan
step: fix
---

```decision id=D1
options:
  - Leek
  - Onion
answer: Leek
by: agent
at: 2026-10-12T09:30:00Z
```

```question id=Q1
default: Tomorrow
```

```decision id=D2
proposal: Salt it.
answer: deferred
by: agent
at: 2026-10-12T09:30:00Z
to: fix
note: At the stove.
```

```action id=A1
done: 2026-10-12T11:00:00Z
by: ada
note: Stirred twice.
```
"""


def _closing(db: DbSession, container: ServiceContainer, item: Item) -> Work:
    """The job after the item's close, placed at it."""
    return _job(
        db,
        container,
        db.get_one(Project, item.project_id),
        WorkTrigger.ITEM_DONE,
        "Deciding what is next",
        trigger_item_id=item.id,
    )


def _item_line(db: DbSession, item: Item, closed: str) -> str:
    """The item's line before its close, read from the record."""
    head = f"The item: {db.get_one(Document, item.id).path} ({item.id})"
    return f'{head}, {item.kind_code} "{item.title}"{closed}'


class TestItemDone:
    """The job after a person's close of an item of Pilot's own: the item and
    what was done to it, as the record holds it, then the project's state,
    its return list the notes of the task it names and the plan's own (design
    3 §5.3; DB decision 45; F57.4; V03, V12)."""

    @pytest.fixture
    def planned(self, container: ServiceContainer, opened: Project) -> Project:
        assert container.plan_service().save(opened, json.dumps(PLAN).encode()) == []
        return opened

    def _bear(
        self,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
        kind: str,
        text: str,
    ) -> tuple[Item, Document]:
        item = container.document_service().bear_item(
            project, kind, kind.title(), project_session, text
        )
        return item, container.db_session().get_one(Document, item.id)

    def test_a_confirmations_yes_and_every_line_in_the_frames_order(
        self,
        session: DbSession,
        container: ServiceContainer,
        briefs: BriefService,
        planned: Project,
        person: User,
        project_session: models.Session,
    ) -> None:
        deferring = container.document_service().bear_item(
            planned, "decision", "Soup chores", project_session, DEFERRED
        )
        container.record_service().done(deferring, person)
        item, document = self._bear(
            container, planned, project_session, "confirmation", CONFIRM
        )
        container.record_service().answer(document, "C1", person, "Yes")

        job = _closing(session, container, item)

        brief = briefs.job(planned, job, AT, LATER)

        assert item.done_at is not None
        head, switch, closed, seqs, tasks, items, notes = brief.split("\n\n")[1:]
        assert head == (
            'Pilot\'s brief · an item of yours is done · project "Soup club" ·'
            f" /work/Projects/soup-club · 2026-10-26T11:05:40Z\n{LINK}"
        )
        assert brief.startswith("/plan\n\n")
        assert switch == (
            "Auto pilot: off — the granted column asks for this session"
            " (rules/grants.md)."
        )
        assert closed == _item_line(
            session,
            item,
            f", task fix — answered Yes by ada at {_z(item.done_at)}.",
        )
        assert seqs == (
            f"This job is seq {_seq(session, job)} on the timeline; the item its"
            f" trigger names, seq {item.seq}."
        )
        assert tasks == PLANNED
        assert items == (
            f"{ITEMS}\n"
            f"{_seq(session, job)} · work · Deciding what is next · open ·"
            f" starting · no document · {job.id}"
        )
        path = f"soup-club/{session.get_one(Document, deferring.id).path}"
        assert notes == (
            f"{PLAN_NOTES}\n"
            "Your return list, the open notes of task fix and the plan's own:"
            " n1, n2.\n"
            f"{HOMELESS}\n"
            f"- {deferring.id}/D1 in {path} (Soup chores), to: fix\n"
            f"- {deferring.id}/Q1 in {path} (Soup chores), to: plan"
        )

    def test_a_no_carries_its_reason(
        self,
        session: DbSession,
        container: ServiceContainer,
        briefs: BriefService,
        planned: Project,
        person: User,
        project_session: models.Session,
    ) -> None:
        item, document = self._bear(
            container, planned, project_session, "confirmation", CONFIRM
        )
        container.record_service().answer(
            document, "C1", person, "No", via=AnswerChannel.CHAT, note="Not today"
        )

        assert briefs.job(planned, _closing(session, container, item), AT, LATER).split(
            "\n\n"
        )[3] == (
            _item_line(
                session,
                item,
                f", task fix — answered No by ada at {_z(item.done_at)}"
                ' (via chat), its reason: "Not today".',
            )
        )

    def test_a_deferral_carries_where_it_was_deferred_to(
        self,
        session: DbSession,
        container: ServiceContainer,
        briefs: BriefService,
        planned: Project,
        person: User,
        project_session: models.Session,
    ) -> None:
        item, document = self._bear(
            container, planned, project_session, "confirmation", CONFIRM
        )
        container.record_service().answer(
            document, "C1", person, "deferred", via=AnswerChannel.CHAT, to="plan"
        )

        assert briefs.job(planned, _closing(session, container, item), AT, LATER).split(
            "\n\n"
        )[3] == (
            _item_line(
                session,
                item,
                f", task fix — answered deferred to plan by ada at"
                f" {_z(item.done_at)} (via chat).",
            )
        )

    @pytest.mark.parametrize(
        ("kind", "text", "local_id", "answer", "note", "said"),
        [
            pytest.param(
                "decision",
                CHOICE,
                "D1",
                "Leek",
                "Sweeter",
                'D1 answered Leek by ada at {at}, note: "Sweeter".',
                id="an-option",
            ),
            pytest.param(
                "decision",
                CHOICE,
                "D1",
                "Both, halved",
                None,
                'D1 answered "Both, halved" (Other) by ada at {at}.',
                id="free-words",
            ),
            pytest.param(
                "decision",
                AGREE,
                "D1",
                "Agree",
                None,
                "D1 answered Agree by ada at {at}.",
                id="a-proposals-agree",
            ),
            pytest.param(
                "question",
                ASK,
                "Q1",
                "After lunch",
                None,
                'Q1 answered "After lunch" by ada at {at}.',
                id="a-question",
            ),
            pytest.param(
                "decision",
                CHOICE,
                "D1",
                "deferred",
                None,
                "D1 answered deferred to fix by ada at {at}.",
                id="deferred",
            ),
        ],
    )
    def test_a_one_ask_items_answer_is_its_block_as_answered(
        self,
        session: DbSession,
        container: ServiceContainer,
        briefs: BriefService,
        planned: Project,
        person: User,
        project_session: models.Session,
        kind: str,
        text: str,
        local_id: str,
        answer: str,
        note: str | None,
        said: str,
    ) -> None:
        item, document = self._bear(container, planned, project_session, kind, text)
        container.record_service().answer(
            document,
            local_id,
            person,
            answer,
            note=note,
            to="fix" if answer == "deferred" else None,
        )

        assert briefs.job(planned, _closing(session, container, item), AT, LATER).split(
            "\n\n"
        )[3] == (_item_line(session, item, f" — {said.format(at=_z(item.done_at))}"))

    def test_an_actions_done_carries_what_was_pasted_back(
        self,
        session: DbSession,
        container: ServiceContainer,
        briefs: BriefService,
        planned: Project,
        person: User,
        project_session: models.Session,
    ) -> None:
        item, document = self._bear(
            container, planned, project_session, "action", CHORE
        )
        container.record_service().done_action(document, "A1", person, note="Twice")

        assert briefs.job(planned, _closing(session, container, item), AT, LATER).split(
            "\n\n"
        )[3] == (
            _item_line(
                session,
                item,
                f' — A1 done by ada at {_z(item.done_at)}, pasted back: "Twice".',
            )
        )

    def test_a_documents_done_reads_one_line_per_block_as_closed(
        self,
        session: DbSession,
        container: ServiceContainer,
        briefs: BriefService,
        planned: Project,
        person: User,
        project_session: models.Session,
    ) -> None:
        item, _ = self._bear(container, planned, project_session, "document", PLAN_DONE)
        container.record_service().done(item, person)

        assert briefs.job(planned, _closing(session, container, item), AT, LATER).split(
            "\n\n"
        )[3] == (
            _item_line(
                session, item, f", task fix — Done by ada at {_z(item.done_at)};"
            )
            + " its blocks:\n"
            "- D1 Leek (by agent)\n"
            '- Q1 "Tomorrow" (via recommended)\n'
            '- D2 deferred to fix (by agent), note: "At the stove."\n'
            '- A1 done, pasted back: "Stirred twice."'
        )

    def test_a_reviews_reviewed_is_who_and_when(
        self,
        session: DbSession,
        container: ServiceContainer,
        briefs: BriefService,
        planned: Project,
        person: User,
        project_session: models.Session,
    ) -> None:
        item, _ = self._bear(
            container, planned, project_session, "review", "# The tasting\n"
        )
        container.record_service().reviewed(item, person)

        assert briefs.job(planned, _closing(session, container, item), AT, LATER).split(
            "\n\n"
        )[3] == (
            _item_line(session, item, f" — Reviewed by ada at {_z(item.done_at)}.")
        )

    def test_an_item_naming_no_task_returns_to_the_plans_own_notes_alone(
        self,
        session: DbSession,
        container: ServiceContainer,
        briefs: BriefService,
        planned: Project,
        person: User,
        project_session: models.Session,
    ) -> None:
        """Every open note rides in the brief; the return list names the
        plan's own alone (F57.4)."""
        item, document = self._bear(
            container, planned, project_session, "question", ASK
        )
        container.record_service().answer(document, "Q1", person, "Now")

        brief = briefs.job(planned, _closing(session, container, item), AT, LATER)

        assert brief.split("\n\n")[7] == (
            f"{PLAN_NOTES}\nYour return list, the plan's own open notes: n2."
        )

    def test_with_no_note_to_return_to_no_return_list(
        self,
        session: DbSession,
        container: ServiceContainer,
        briefs: BriefService,
        opened: Project,
        person: User,
        project_session: models.Session,
    ) -> None:
        """Only another task's note is open: the line does not hold."""
        plan = {
            "tasks": [
                {"id": "fix", "title": "Fix the stock", "status": "pending"},
                {
                    "id": "taste",
                    "title": "Taste it",
                    "status": "pending",
                    "notes": [{"id": "n3", "summary": "Two spoons", "content": "Two."}],
                },
            ]
        }
        assert container.plan_service().save(opened, json.dumps(plan).encode()) == []
        item, document = self._bear(
            container, opened, project_session, "confirmation", CONFIRM
        )
        container.record_service().answer(document, "C1", person, "Yes")

        brief = briefs.job(opened, _closing(session, container, item), AT, LATER)

        assert brief.split("\n\n")[7] == f"{NOTES}\nn3 · taste · Two spoons\n    Two."

    def test_a_trigger_in_a_pause_carries_it_after_the_switch(
        self,
        session: DbSession,
        container: ServiceContainer,
        briefs: BriefService,
        opened: Project,
        person: User,
        project_session: models.Session,
    ) -> None:
        item, document = self._bear(container, opened, project_session, "question", ASK)
        container.record_service().answer(document, "Q1", person, "Now")
        _transition(session, opened, person, TransitionKind.PAUSED, PAUSED_AT)
        _transition(session, opened, person, TransitionKind.RESUMED, RESUMED_AT)

        assert briefs.job(opened, _closing(session, container, item), AT, LATER).split(
            "\n\n"
        )[2] == (
            "Auto pilot: off — the granted column asks for this session"
            f" (rules/grants.md).\n{PAUSE_LINE}"
        )


def _z(moment: datetime | None) -> str:
    assert moment is not None
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


FINISH = (
    "This project is finished (2026-10-25T18:00:00Z): you read only — no"
    " `pilot-store`, nothing under `/work` you can write. Answer from the tree,"
    " the records and the fleet tools; what you would change, say so and name"
    " who can."
)


NAMED = """# Soup questions

```decision id=D1
options:
  - Leek
  - Onion
answer: Leek
by: ada
at: 2026-10-12T09:30:00Z
via: chat
```

```action id=A1
done: 2026-10-12T11:00:00Z
by: ada
```

```question id=Q1
```
"""
"""An item whose blocks a note names, each read as it stands: answered by a
person through the chat, done, and open."""


class TestState:
    """The project's state in a brain brief, each part as `pilot.py` prints
    its listing: the tasks not done, the open items, every open note whole
    with the blocks it names as they stand, and the handbook (design 3 §5.2;
    F57.4, F129.3)."""

    def test_a_removed_task_and_a_done_one_are_left_out(
        self,
        container: ServiceContainer,
        briefs: BriefService,
        opened: Project,
        person: User,
    ) -> None:
        plans = container.plan_service()
        gone = {"id": "skim", "title": "Skim it", "status": "pending"}
        assert (
            plans.save(
                opened, json.dumps(PLAN | {"tasks": [gone, *PLAN["tasks"]]}).encode()
            )
            == []
        )
        assert plans.save(opened, json.dumps(PLAN).encode()) == []

        assert PLANNED in briefs.project_chat(opened, person, "Hi", AT).split("\n\n")

    def test_a_notes_content_and_blocks_read_whole_as_they_stand(
        self,
        session: DbSession,
        container: ServiceContainer,
        briefs: BriefService,
        opened: Project,
        project_session: models.Session,
        person: User,
    ) -> None:
        """Its content line by line, a blank one indented as the others; each
        block its item's title, else its document's, and its answer line: a
        person's with its `via`, a Done, none; in the order of the blocks'
        rows, as `plan.json` lists them."""
        item = container.document_service().bear_item(
            opened, "decision", "Soup questions", project_session, NAMED
        )
        item.title = None
        session.flush()
        note = {
            "id": "n1",
            "summary": "Settle the soup",
            "content": "Leek it is.\n\nStir once more.",
            "refs": [f"{item.id}/Q1", f"{item.id}/D1", f"{item.id}/A1"],
        }
        assert (
            container.plan_service().save(
                opened, json.dumps({"notes": [note]}).encode()
            )
            == []
        )

        brief = briefs.project_chat(opened, person, "Hi", AT).split("\n\n")

        assert (
            f"{NOTES}\n"
            "n1 · plan · Settle the soup\n"
            "    Leek it is.\n"
            "    \n"
            "    Stir once more.\n"
            f"    {item.id}/D1 · Soup questions · answer: Leek by ada via chat\n"
            f"    {item.id}/A1 · Soup questions · done: 2026-10-12T11:00:00Z by ada\n"
            f"    {item.id}/Q1 · Soup questions · no answer"
        ) in brief

    def test_a_jobs_brief_ends_with_the_handbook(
        self,
        session: DbSession,
        container: ServiceContainer,
        briefs: BriefService,
        opened: Project,
        project_session: models.Session,
        person: User,
    ) -> None:
        item = container.document_service().bear_item(
            opened, "question", "When to taste", project_session, ASK
        )
        container.record_service().answer(
            session.get_one(Document, item.id), "Q1", person, "Now"
        )
        container.document_service().bear_handbook(opened, "# Handbook\n\n- Taste.\n")

        brief = briefs.job(opened, _closing(session, container, item), AT, LATER)

        assert brief.endswith(f"\n\n{HANDBOOK}\n# Handbook\n\n- Taste.")


class TestFinishedProjectChat:
    def test_the_finish_line_stands_in_place_of_the_switch_and_no_deferrals(
        self,
        session: DbSession,
        container: ServiceContainer,
        briefs: BriefService,
        opened: Project,
        person: User,
        project_session: models.Session,
    ) -> None:
        session.add(
            ProjectMember(project_id=opened.id, user_id=person.id, joined_at=AT)
        )
        assert container.plan_service().save(opened, json.dumps(PLAN).encode()) == []
        item = container.document_service().bear_item(
            opened, "decision", "Soup chores", project_session, DEFERRED
        )
        container.record_service().done(item, person)
        container.document_service().bear_handbook(
            opened, "# Handbook\n\n- Salt the stock last.\n"
        )
        for kind, at in (
            (TransitionKind.FINISHED, datetime(2026, 10, 20, tzinfo=UTC)),
            (TransitionKind.REOPENED, datetime(2026, 10, 21, tzinfo=UTC)),
            (TransitionKind.FINISHED, datetime(2026, 10, 25, 18, tzinfo=UTC)),
        ):
            _transition(session, opened, person, kind, at)
        _dated(session, opened, datetime(2026, 10, 19, tzinfo=UTC))
        opened.state_code = ProjectState.FINISHED
        _closed_chat(session, opened, datetime(2026, 10, 25, 18, tzinfo=UTC))

        brief = briefs.project_chat(opened, person, "What was settled?", AT)

        assert brief == (
            "/chat\n\n"
            "Pilot's brief · a finished project's chat · project \"Soup club\" ·"
            " /work/Projects/soup-club · 2026-10-26T09:30:15Z\n"
            f"{LINK}\n\n"
            f"{FINISH}\n\n"
            f"{PLANNED}\n\n"
            f"{PLAN_NOTES}\n\n"
            f"{HANDBOOK}\n"
            "# Handbook\n\n"
            "- Salt the stock last.\n\n"
            "Earlier chats of this project are in chat.md; the latest closed"
            " 2026-10-25T18:00:00Z.\n\n"
            "The message, from ada (member):\n"
            "What was settled?"
        )


def _fault(
    db: DbSession,
    path: str,
    line: int | None,
    message: str,
    kind: ErrorKind = ErrorKind.PARSE,
) -> None:
    db.add(
        SaveError(
            environment_id=STORE_ENVIRONMENT_ID,
            path=path,
            kind_code=kind,
            line=line,
            message=message,
        )
    )
    db.flush()


class TestFollowUp:
    def test_each_held_path_is_named_with_its_faults_as_the_check_prints_them(
        self, session: DbSession, briefs: BriefService, environment: Environment
    ) -> None:
        item = "soup-club/items/7-soup.md"
        handbook = "soup-club/handbook.md"
        _fault(session, item, 12, "block D1: recommend: Rack names no option")
        _fault(session, handbook, None, "front matter: not YAML")
        _fault(session, item, None, "the text has no title")
        _fault(session, item, 3, "a reverted save", ErrorKind.REVERTED)
        _fault(session, "soup-club/items/8-other.md", 1, "not held by this turn")

        follow_up = briefs.follow_up([handbook, item])

        assert follow_up == (
            f"Your save of `{handbook}` is held:"
            f" `{handbook}: front matter: not YAML`.\n"
            f"Your save of `{item}` is held:"
            f" `{item}:12: block D1: recommend: Rack names no option`,"
            f" `{item}: the text has no title`.\n"
            "Fix it and end your turn."
        )

    def test_it_is_known_by_its_last_line_on_a_turn_with_no_author(
        self, person: User, project_session: models.Session
    ) -> None:
        def turn(message: str, author: User | None = None) -> Turn:
            return Turn(
                session_id=project_session.id,
                seq=2,
                message=message,
                author_user_id=None if author is None else author.id,
                cause_code=TurnCause.FOLLOW_UP if author is None else TurnCause.PERSON,
            )

        assert is_follow_up(
            turn(f"Your save of `a.md` is held: `a.md: x`.\n{FOLLOW_UP_END}")
        )
        assert not is_follow_up(turn("continue"))
        assert not is_follow_up(turn(f"Quoting you: {FOLLOW_UP_END}", person))


RUN_BRIEF = (
    "/dev:plan-slice 012\n\nPlan the stock's slice.\n\nFrom Pilot:\n"
    "- Auto pilot is off, and these grants hold for this session:\n"
    f"{granted(GRANTS_OFF, 'pilot/soup-club/t3')}"
)
"""A worker's brief as its first Turn carries it, its stage's command first."""
SOUP = "5b0e7c2a-9d41-4f36-8a1e-3c7d6f2b9e10"
"""The worker's run's conversation."""


def _briefed(db: DbSession, run: models.Session, message: str) -> None:
    """The run's first Turn, `message`, on the run's conversation."""
    run.conversation_id = SOUP
    db.add(
        Turn(
            session_id=run.id,
            seq=1,
            message=message,
            started_at=ENDED,
            cause_code=TurnCause.BRIEF,
        )
    )
    db.flush()


def _registered(
    db: DbSession, container: ServiceContainer, project: Project, run: models.Session
) -> tuple[Document, Document, Document, Document]:
    """Four documents the run registered: one not read yet, one whose read
    failed, one published and open, and one closed with its answers written
    back."""
    documents = container.document_service()
    unread, failed, published, closed = (
        db.get_one(
            Document, documents.register(project, run, f"/work/Soup/{name}.md").item.id
        )
        for name in ("stock", "suppliers", "prices", "rota")
    )
    documents.fail_read(failed)
    documents.publish_read(published, "# Prices\n\nThey hold.\n", run.id)
    documents.publish_read(closed, "# Rota\n\nTwo cooks.\n", run.id)
    item = db.get_one(Item, closed.id)
    item.done_at = ENDED
    item.done_cause_code = "marked"
    documents.wrote_back(closed)
    return unread, failed, published, closed


class TestRestarted:
    """The server's turn that carries on a work item its environment's
    restart cut (§9.6; F71)."""

    def test_it_names_each_document_where_it_stands_then_gives_the_brief_whole(
        self,
        session: DbSession,
        container: ServiceContainer,
        briefs: BriefService,
        project: Project,
    ) -> None:
        run = _worker_run(session, container, project, None)
        _briefed(session, run, RUN_BRIEF)
        unread, failed, published, closed = _registered(
            session, container, project, run
        )

        restarted = briefs.restarted(run)

        line, brief = restarted.split("\n\n", 1)
        assert line == (
            f"{RESTARTED} The documents you registered:"
            f" {unread.path} ({unread.id}) — registered, not read yet;"
            f" {failed.path} ({failed.id}) — open, its read failed;"
            f" {published.path} ({published.id}) — published, open;"
            f" {closed.path} ({closed.id}) — closed and written back in place."
            " Your brief again, whole:"
        )
        assert brief == RUN_BRIEF

    def test_a_run_that_registered_nothing_says_so(
        self,
        session: DbSession,
        container: ServiceContainer,
        briefs: BriefService,
        project: Project,
    ) -> None:
        run = _worker_run(session, container, project, None)
        _briefed(session, run, RUN_BRIEF)

        assert briefs.restarted(run) == (
            f"{RESTARTED} You registered no documents. Your brief again, whole:"
            f"\n\n{RUN_BRIEF}"
        )

    def test_a_continuation_gives_its_runs_brief_and_names_the_runs_documents(
        self,
        session: DbSession,
        container: ServiceContainer,
        briefs: BriefService,
        project: Project,
    ) -> None:
        """A continuation's own first Turn is no brief: the one its run's
        first work item was sent is, and the documents of every work item on
        the conversation are named, in the order registered."""
        run = _worker_run(session, container, project, None)
        _briefed(session, run, RUN_BRIEF)
        documents = container.document_service()
        answered = session.get_one(
            Document, documents.register(project, run, "/work/Soup/stock.md").item.id
        )
        documents.publish_read(answered, "# Stock\n\nLow.\n", run.id)
        item = session.get_one(Item, answered.id)
        item.done_at = ENDED
        item.done_cause_code = "marked"
        container.record_service().work_done(run.id, ENDED)
        continuation = models.Session(
            project_id=project.id,
            environment_id=WORKER_ENV,
            kind_code="work",
            cwd="/work/Soup",
            controller_session="claude-8",
            token_hash="8" * 64,
            state_code=SessionState.RUNNING,
        )
        session.add(continuation)
        session.flush()
        container.record_service().place_work(
            project, continuation, "Fixing the stock", repo="example/Soup"
        )
        _briefed(
            session,
            continuation,
            f"Your documents were answered and written back in place: {answered.path}.",
        )
        unread = session.get_one(
            Document,
            documents.register(project, continuation, "/work/Soup/order.md").item.id,
        )

        line, brief = briefs.restarted(continuation).split("\n\n", 1)

        assert line == (
            f"{RESTARTED} The documents you registered:"
            f" {answered.path} ({answered.id}) — closed;"
            f" {unread.path} ({unread.id}) — registered, not read yet."
            " Your brief again, whole:"
        )
        assert brief == RUN_BRIEF

    def test_a_clarification_run_gives_its_own_questions_as_its_brief(
        self,
        session: DbSession,
        container: ServiceContainer,
        briefs: BriefService,
        project: Project,
    ) -> None:
        """A clarification run's first Turn is the questions its pass asked,
        the brief it was placed with (DB 254); its run's documents are named
        as any work item's."""
        run = _worker_run(session, container, project, None)
        _briefed(session, run, RUN_BRIEF)
        documents = container.document_service()
        asked = session.get_one(
            Document, documents.register(project, run, "/work/Soup/stock.md").item.id
        )
        documents.publish_read(asked, "# Stock\n\nLow.\n", run.id)
        container.record_service().work_done(run.id, ENDED)
        job = models.Session(
            project_id=project.id,
            environment_id=STORE_ENVIRONMENT_ID,
            kind_code="job",
            cwd="/work/PilotProjects",
            token_hash="9" * 64,
            state_code=SessionState.IDLE,
        )
        session.add_all(
            [Environment(id=STORE_ENVIRONMENT_ID, name="Store-1", exempt=False), job]
        )
        session.flush()
        container.record_service().place_work(
            project,
            job,
            "Pre-ruling stock.md",
            trigger=WorkTrigger.WORKER_TURN_ENDED,
            trigger_item_id=run.id,
        )
        clarifying = models.Session(
            project_id=project.id,
            environment_id=WORKER_ENV,
            kind_code="work",
            cwd="/work/Soup",
            controller_session="claude-8",
            token_hash="8" * 64,
            state_code=SessionState.RUNNING,
        )
        session.add(clarifying)
        session.flush()
        container.record_service().place_work(
            project, clarifying, "Clarify stock.md", repo="example/Soup"
        )
        session.add(ClarificationRun(id=clarifying.id, pass_id=job.id))
        questions = "Pilot asks about stock.md:\n- Q1: Low by how much?"
        _briefed(session, clarifying, questions)

        assert briefs.restarted(clarifying) == (
            f"{RESTARTED} The documents you registered:"
            f" {asked.path} ({asked.id}) — published, open."
            f" Your brief again, whole:\n\n{questions}"
        )

    def test_it_is_known_by_its_first_words_on_a_turn_with_no_author(
        self, person: User, project_session: models.Session
    ) -> None:
        def turn(message: str, author: User | None = None) -> Turn:
            return Turn(
                session_id=project_session.id,
                seq=2,
                message=message,
                author_user_id=None if author is None else author.id,
                cause_code=TurnCause.CARRY_ON if author is None else TurnCause.PERSON,
            )

        assert is_restarted(turn(f"{RESTARTED} You registered no documents."))
        assert not is_restarted(turn("continue"))
        assert not is_restarted(turn(RUN_BRIEF))
        assert not is_restarted(turn(RESTARTED, person))


JOURNALLED = "# Journal\n\nWatching: the stock boils over (slices 003, 007).\n"


class TestTheJournal:
    """The brief of the pass after a worker's turn that gave a debrief
    carries the project's journal whole, and no other brief carries it
    (F169.3; DB 634): the state block names the handbook alone, and a
    worker's trailer too."""

    @pytest.fixture
    def journalled(self, container: ServiceContainer, opened: Project) -> Project:
        documents = container.document_service()
        documents.bear_handbook(opened, "# Handbook\n\n- Taste.\n")
        documents.bear_journal(opened, JOURNALLED)
        return opened

    def test_the_brief_of_the_pass_after_a_debrief_carries_it_whole(
        self,
        session: DbSession,
        container: ServiceContainer,
        briefs: BriefService,
        journalled: Project,
    ) -> None:
        """After the debrief and the stages' times, under its path, as
        published, the space it ends in left off; one born and never saved
        is said to be empty."""
        run = _worker_run(session, container, journalled, None)
        container.pilot_work_service().register_debrief(
            Worker(run.id, journalled.id, WORKER_ENV, run.id), DEBRIEF, []
        )
        _turn_ended(session, container, run, "")
        job = _after(session, container, run)

        brief = briefs.job(journalled, job, AT, AT)

        assert brief[: brief.index(SEQS)].endswith(
            f'- "Fixing the stock" ({run.id}) — <1m\n'
            f"{JOURNAL}\n"
            "# Journal\n\n"
            "Watching: the stock boils over (slices 003, 007)."
        )
        assert brief.count("Watching") == 1

        journal = session.scalars(
            select(Document).where(
                Document.project_id == journalled.id,
                Document.role_code == DocumentRole.JOURNAL,
            )
        ).one()
        journal.published_text = "\n"
        session.flush()

        assert (
            briefs.job(journalled, job, AT, AT)
            .split(SEQS)[0]
            .endswith(f'- "Fixing the stock" ({run.id}) — <1m\n{JOURNAL_EMPTY}')
        )

    def test_a_chats_and_a_conversations_brief_carry_none_of_it(
        self,
        briefs: BriefService,
        journalled: Project,
        person: User,
        caller: Environment,
    ) -> None:
        chat = briefs.project_chat(journalled, person, "How do the runs go?", AT)
        conversation = briefs.conversation(
            journalled, caller, "ui-sweep-triage", "How do the runs go?", AT
        )

        for brief in (chat, conversation):
            assert brief.endswith("How do the runs go?")
            assert f"{HANDBOOK}\n# Handbook\n\n- Taste." in brief
            assert "Watching" not in brief
            assert "journal" not in brief.lower()

    def test_a_jobs_brief_carries_none_of_it(
        self,
        session: DbSession,
        container: ServiceContainer,
        briefs: BriefService,
        journalled: Project,
        project_session: models.Session,
        person: User,
    ) -> None:
        """The setup's, the job's after a worker's turn that gave no debrief,
        and the job's after an item's close."""
        container.document_service().bear_opening(
            journalled, "Ada Example started this project", person, "Soup?"
        )
        item = container.document_service().bear_item(
            journalled, "question", "When to taste", project_session, ASK
        )
        container.record_service().answer(
            session.get_one(Document, item.id), "Q1", person, "Now"
        )
        run = _worker_run(session, container, journalled, None)
        _turn_ended(session, container, run, "The stock is fixed.")

        jobs = [
            _setup(session, container, journalled),
            _after(session, container, run),
            _closing(session, container, item),
        ]

        for job in jobs:
            brief = briefs.job(journalled, job, AT, LATER)
            assert brief.endswith(f"\n\n{HANDBOOK}\n# Handbook\n\n- Taste.")
            assert "Watching" not in brief
            assert "journal" not in brief.lower()

    def test_a_workers_brief_carries_none_of_it(
        self, session: DbSession, briefs: BriefService, journalled: Project
    ) -> None:
        brief = briefs.work_item(
            journalled,
            "Plan the stock.",
            _task(session, journalled),
            GRANTS_OFF,
            "pilot/soup-club/t3",
        )

        assert brief.endswith("- The project's handbook:\n# Handbook\n\n- Taste.\n")
        assert "Watching" not in brief
        assert "journal" not in brief.lower()


def _task(db: DbSession, project: Project) -> PlanTask:
    task = PlanTask(
        project_id=project.id,
        task_id="t3",
        position=1,
        title="Plan slice 003",
        status_code=TaskStatus.PENDING,
    )
    db.add(task)
    db.flush()
    return task


class TestWorkItem:
    def test_the_brief_is_followed_by_the_trailer_every_line_that_holds(
        self,
        session: DbSession,
        container: ServiceContainer,
        briefs: BriefService,
        opened: Project,
    ) -> None:
        opened.autopilot = True
        container.document_service().bear_handbook(
            opened, "# Soup club\n\nThe stock is the club's own.\n"
        )

        assert briefs.work_item(
            opened,
            "Plan the stock.\n\n",
            _task(session, opened),
            GRANTS_ON,
            "pilot/soup-club/t3",
        ) == (
            "Plan the stock.\n\n"
            "From Pilot:\n"
            '- This work item serves plan task t3 "Plan slice 003": write `step: t3`'
            " into the front matter of every document you register.\n"
            "- Auto pilot is on, and these grants hold for this session:\n"
            "Yours without asking: reads, commits, a push to this work's topic"
            " branch,\n"
            "`pilot/soup-club/t3`, and a push that deploys.\n"
            "Never on your own say: emptying the pantry.\n"
            f"- {LINK}\n"
            "- The project's handbook:\n"
            "# Soup club\n\nThe stock is the club's own.\n"
        )

    def test_with_no_task_and_auto_pilot_off_the_switch_and_its_grants_stand_alone(
        self, briefs: BriefService, opened: Project
    ) -> None:
        assert briefs.work_item(
            opened, "Rename the badge.", None, GRANTS_OFF, "pilot/soup-club/the-badge"
        ) == (
            "Rename the badge.\n\n"
            "From Pilot:\n"
            "- Auto pilot is off, and these grants hold for this session:\n"
            "Yours without asking: reads, commits, a push to this work's topic"
            " branch,\n"
            "`pilot/soup-club/the-badge`.\n"
            "Asked first: a push that deploys. Never on your own say: emptying the"
            " pantry.\n"
            f"- {LINK}"
        )

    def test_the_branch_is_written_wherever_the_text_names_it(
        self, briefs: BriefService, opened: Project
    ) -> None:
        text = "Push to `pilot/<project>/<task>`.\nName pilot/<project>/<task> last."

        assert briefs.work_item(
            opened, "Rename the badge.", None, text, "pilot/soup-club/t3"
        ).endswith(
            f"\nPush to `pilot/soup-club/t3`.\nName pilot/soup-club/t3 last.\n- {LINK}"
        )

    @pytest.mark.parametrize("handbook", ["", "\n  \n"])
    def test_a_blank_handbook_is_left_out(
        self,
        container: ServiceContainer,
        briefs: BriefService,
        opened: Project,
        handbook: str,
    ) -> None:
        container.document_service().bear_handbook(opened, handbook)

        assert briefs.work_item(
            opened, "Rename the badge.", None, GRANTS_OFF, "pilot/soup-club/t3"
        ).endswith(f"{granted(GRANTS_OFF, 'pilot/soup-club/t3')}\n- {LINK}")


class TestSwitchGrants:
    def test_each_positions_block_is_read_from_the_workers_section(self) -> None:
        assert switch_grants(grants_file()) == {True: GRANTS_ON, False: GRANTS_OFF}

    def test_a_file_without_the_section_has_none(self) -> None:
        assert switch_grants("# The grants\n\n## The table\n\n- reads\n") is None
        assert switch_grants("") is None

    def test_a_block_outside_the_section_is_not_the_workers(self) -> None:
        before = "## The table\n\nAuto pilot on:\n\n```text\nThe table's own.\n```\n\n"
        after = "\n## After it\n\nAuto pilot off:\n\n```text\nA later one.\n```\n"
        section = "## In a worker's brief\n\nNothing yet.\n"

        assert switch_grants(f"{before}{section}{after}") == {}

    def test_a_longer_heading_is_not_the_section(self) -> None:
        assert (
            switch_grants(
                "## In a worker's brief, once\n\nAuto pilot on:\n\n```text\nOn.\n```\n"
            )
            is None
        )

    @pytest.mark.parametrize(
        ("on", "off", "held"),
        [
            (GRANTS_ON, None, {True: GRANTS_ON}),
            (None, GRANTS_OFF, {False: GRANTS_OFF}),
            (None, None, {}),
        ],
    )
    def test_a_position_with_no_block_is_left_out(
        self, on: str | None, off: str | None, held: dict[bool, str]
    ) -> None:
        assert switch_grants(grants_file(on, off)) == held

    def test_an_empty_block_is_no_block_and_takes_nothing_of_the_next(self) -> None:
        source = (
            "## In a worker's brief\n\n"
            "Auto pilot on:\n\n```text\n```\n\n"
            "Auto pilot off:\n\n```text\nOff.\n```\n"
        )

        assert switch_grants(source) == {False: "Off."}

    def test_a_label_with_no_block_right_under_it_has_none(self) -> None:
        source = (
            "## In a worker's brief\n\n"
            "Auto pilot on:\n\nAs the table has it.\n\n```text\nOn.\n```\n"
        )

        assert switch_grants(source) == {}

    def test_the_section_runs_to_the_files_end_and_a_block_keeps_its_lines(
        self,
    ) -> None:
        source = (
            "## In a worker's brief\n"
            "Auto pilot on:\n```\nOne.\n\n  Two.\n```\n"
            "### A part of it\n\n"
            "Auto pilot off:\n\n\n```text\nOff.\n```"
        )

        assert switch_grants(source) == {True: "One.\n\n  Two.", False: "Off."}

    def test_the_first_block_of_a_position_is_the_one(self) -> None:
        source = (
            "## In a worker's brief\n\n"
            "Auto pilot on:\n\n```text\nFirst.\n```\n\n"
            "Auto pilot on:\n\n```text\nSecond.\n```\n"
        )

        assert switch_grants(source) == {True: "First."}


class TestTopicBranch:
    def test_a_work_item_that_serves_a_task_is_named_by_the_tasks_id(
        self, session: DbSession, opened: Project
    ) -> None:
        assert (
            topic_branch(opened, _task(session, opened), "Planning the stock")
            == "pilot/soup-club/t3"
        )

    @pytest.mark.parametrize(
        ("title", "name"),
        [
            ("Renaming the badge", "renaming-the-badge"),
            (
                "  Fix: the CI_token's 2nd rotation (v4)!  ",
                "fix-the-ci-token-s-2nd-rotation-v4",
            ),
            ("Crème brûlée", "crème-brûlée"),
        ],
    )
    def test_one_that_serves_none_is_named_by_its_title_in_kebab_case(
        self, opened: Project, title: str, name: str
    ) -> None:
        assert topic_branch(opened, None, title) == f"pilot/soup-club/{name}"

    @pytest.mark.parametrize("title", ["?!", "— _ —"])
    def test_a_title_with_no_letter_or_digit_names_no_branch(
        self, opened: Project, title: str
    ) -> None:
        assert topic_branch(opened, None, title) is None

    def test_a_task_names_the_branch_whatever_the_title(
        self, session: DbSession, opened: Project
    ) -> None:
        assert (
            topic_branch(opened, _task(session, opened), "?!") == "pilot/soup-club/t3"
        )


TRANSITION = ReportedTransition(
    card="ANS-312", from_state="In Progress", to_state="Done", at=AT, by="pieter"
)


def _wait_run(
    db: DbSession, container: ServiceContainer, project: Project, wait: Item
) -> Work:
    """A run of `wait`, as the batcher places it, having taken its wait's
    pending firings at its brief."""
    work = _job(
        db,
        container,
        project,
        WorkTrigger.WAIT_FIRED,
        "Checking the wait",
        trigger_item_id=wait.id,
    )
    container.wait_service().take(project, work)
    return work


def _requested(db: DbSession, wait: Item, person: User) -> None:
    """A person's request on the wait, its next firing."""
    last = db.scalar(
        select(func.max(WaitFiring.seq)).where(WaitFiring.wait_id == wait.id)
    )
    db.add(
        WaitFiring(
            wait_id=wait.id,
            wait_kind_code=wait.kind_code,
            seq=(last or 0) + 1,
            cause_code=FiringCause.REQUESTED,
            requested_by_user_id=person.id,
            fired_at=datetime.now(UTC),
        )
    )
    db.flush()


def _fired_at(db: DbSession, wait: Item) -> list[str]:
    return [
        _z(fired)
        for fired in db.scalars(
            select(WaitFiring.fired_at)
            .where(WaitFiring.wait_id == wait.id)
            .order_by(WaitFiring.seq)
        )
    ]


class TestWaitFired:
    """A wait's run: the wait, the firings it took, oldest first, and the
    project's state, its return list the notes of its task and the plan's
    own; resumed, the follow-up alone
    (design 3 §5.3, *A wait's firings*; F136.5; DB 191, 196; V10)."""

    @pytest.fixture
    def planned(self, container: ServiceContainer, opened: Project) -> Project:
        assert container.plan_service().save(opened, json.dumps(PLAN).encode()) == []
        return opened

    def test_a_card_waits_brief_names_each_firing_and_every_line_in_the_frames_order(
        self,
        session: DbSession,
        container: ServiceContainer,
        briefs: BriefService,
        planned: Project,
        person: User,
        project_session: models.Session,
    ) -> None:
        waits = container.wait_service()
        wait = waits.add_card_wait(
            planned,
            project_session,
            "Slice 058 completes",
            ["ANS-312", "ANS-313"],
            ["Done", "Won't fix"],
            "fix",
        )
        assert waits.fire_transition(TRANSITION) == 1
        _requested(session, wait, person)
        work = _wait_run(session, container, planned, wait)
        # A firing after the run took its own: the wait's line counts it
        # pending, and the run's firings leave it out.
        _requested(session, wait, person)

        brief = briefs.job(planned, work, AT, LATER)

        assert brief.startswith("/plan\n\n")
        head, switch, payload, seqs, tasks, items, notes = brief.split("\n\n")[1:]
        assert head == (
            'Pilot\'s brief · a wait fired · project "Soup club" ·'
            f" /work/Projects/soup-club · 2026-10-26T11:05:40Z\n{LINK}"
        )
        assert switch == (
            "Auto pilot: off — the granted column asks for this session"
            " (rules/grants.md)."
        )
        transition, request, _ = _fired_at(session, wait)
        assert payload == (
            f'The wait: "Slice 058 completes" ({wait.id}), a card wait on ANS-312,'
            f" ANS-313 for Done, Won't fix; waiting since {_z(wait.created_at)};"
            " task fix.\n"
            "Firings pending, oldest first:\n"
            f"- {transition} · ANS-312: In Progress → Done, by pieter\n"
            f"- {request} · the operator's request (Check now), by ada"
        )
        assert seqs == (
            f"This job is seq {_seq(session, work)} on the timeline; the item its"
            f" trigger names, seq {wait.seq}."
        )
        assert tasks == PLANNED
        assert items == (
            f"{ITEMS}\n"
            f"{wait.seq} · card_wait · Slice 058 completes · open · step fix ·"
            " on ANS-312, ANS-313 for Done, Won't fix · 3 firings, 1 pending ·"
            f" no document · {wait.id}\n"
            f"{_seq(session, work)} · work · Checking the wait · open ·"
            f" starting · no document · {work.id}"
        )
        assert notes == (
            f"{PLAN_NOTES}\n"
            "Your return list, the open notes of task fix and the plan's own:"
            " n1, n2."
        )

    def test_a_timed_waits_brief_names_its_due_time_and_a_request_to_skip_it(
        self,
        session: DbSession,
        container: ServiceContainer,
        briefs: BriefService,
        opened: Project,
        person: User,
        project_session: models.Session,
    ) -> None:
        wait = container.wait_service().add_timed_wait(
            opened,
            project_session,
            "ESO refreshes",
            datetime.now(UTC) + timedelta(hours=1),
            None,
        )
        due = datetime.now(UTC).replace(microsecond=0) - timedelta(minutes=1)
        session.get_one(Wait, wait.id).due_at = due
        session.flush()
        assert container.wait_service().fire_due() == 1
        _requested(session, wait, person)
        work = _wait_run(session, container, opened, wait)

        brief = briefs.job(opened, work, AT, LATER).split("\n\n")

        fired, request = _fired_at(session, wait)
        assert brief[3] == (
            f'The wait: "ESO refreshes" ({wait.id}), a timed wait due {_z(due)};'
            f" waiting since {_z(wait.created_at)}.\n"
            "Firings pending, oldest first:\n"
            f"- {fired} · due {_z(due)} — fired at its due time\n"
            f"- {request} · the operator's request (Skip wait), by ada"
        )
        assert brief[5].split("\n")[1] == (
            f"{wait.seq} · timed_wait · ESO refreshes · open · due {_z(due)} ·"
            f" 2 firings · no document · {wait.id}"
        )

    def test_a_transition_with_no_state_left_and_no_one_named_reads_so(
        self,
        session: DbSession,
        container: ServiceContainer,
        briefs: BriefService,
        opened: Project,
        project_session: models.Session,
    ) -> None:
        waits = container.wait_service()
        wait = waits.add_card_wait(
            opened, project_session, "Slice 058 completes", ["ANS-312"], ["Done"], None
        )
        assert (
            waits.fire_transition(
                ReportedTransition(
                    card="ANS-312", from_state=None, to_state="done", at=AT, by=None
                )
            )
            == 1
        )
        work = _wait_run(session, container, opened, wait)

        (fired,) = _fired_at(session, wait)
        assert (
            briefs.job(opened, work, AT, LATER)
            .split("\n\n")[3]
            .endswith(f"- {fired} · ANS-312 → done")
        )

    def test_a_trigger_in_a_pause_carries_it_after_the_switch(
        self,
        session: DbSession,
        container: ServiceContainer,
        briefs: BriefService,
        opened: Project,
        person: User,
        project_session: models.Session,
    ) -> None:
        waits = container.wait_service()
        wait = waits.add_card_wait(
            opened, project_session, "Slice 058 completes", ["ANS-312"], ["Done"], None
        )
        assert waits.fire_transition(TRANSITION) == 1
        work = _wait_run(session, container, opened, wait)
        _transition(session, opened, person, TransitionKind.PAUSED, PAUSED_AT)
        _transition(session, opened, person, TransitionKind.RESUMED, RESUMED_AT)

        assert briefs.job(opened, work, AT, LATER).split("\n\n")[2] == (
            "Auto pilot: off — the granted column asks for this session"
            f" (rules/grants.md).\n{PAUSE_LINE}"
        )

    def test_a_retrys_brief_carries_the_firings_the_runs_it_retries_took(
        self,
        session: DbSession,
        container: ServiceContainer,
        briefs: BriefService,
        opened: Project,
        project_session: models.Session,
    ) -> None:
        """They stay theirs (DB 191); the Retry takes those pending at its
        brief."""
        waits = container.wait_service()
        wait = waits.add_card_wait(
            opened, project_session, "Slice 058 completes", ["ANS-312"], ["Done"], None
        )
        assert waits.fire_transition(TRANSITION) == 1
        first = _wait_run(session, container, opened, wait)
        assert waits.fire_transition(TRANSITION) == 1
        second = _wait_run(session, container, opened, wait)
        assert waits.fire_transition(TRANSITION) == 1
        retry = _wait_run(session, container, opened, wait)
        first.retried_by_id = second.id
        second.retried_by_id = retry.id
        session.flush()

        payload = briefs.job(opened, retry, AT, LATER).split("\n\n")[3]

        assert payload.split("\n")[2:] == [
            f"- {fired} · ANS-312: In Progress → Done, by pieter"
            for fired in _fired_at(session, wait)
        ]
        assert [
            firing.job_id
            for firing in session.scalars(
                select(WaitFiring)
                .where(WaitFiring.wait_id == wait.id)
                .order_by(WaitFiring.seq)
            )
        ] == [first.id, second.id, retry.id]

    def test_another_waits_firings_and_another_runs_are_not_its(
        self,
        session: DbSession,
        container: ServiceContainer,
        briefs: BriefService,
        opened: Project,
        project_session: models.Session,
    ) -> None:
        waits = container.wait_service()
        wait = waits.add_card_wait(
            opened, project_session, "Slice 058 completes", ["ANS-312"], ["Done"], None
        )
        waits.add_card_wait(
            opened, project_session, "Slice 059 completes", ["ANS-312"], ["Done"], None
        )
        assert waits.fire_transition(TRANSITION) == 2
        _wait_run(session, container, opened, wait)
        assert waits.fire_transition(TRANSITION) == 2
        work = _wait_run(session, container, opened, wait)

        (_, fired) = _fired_at(session, wait)
        assert briefs.job(opened, work, AT, LATER).split("\n\n")[3].split("\n")[1:] == [
            "Firings pending, oldest first:",
            f"- {fired} · ANS-312: In Progress → Done, by pieter",
        ]

    def test_resumed_its_turn_is_the_follow_up_alone(
        self,
        session: DbSession,
        container: ServiceContainer,
        briefs: BriefService,
        opened: Project,
        person: User,
        project_session: models.Session,
    ) -> None:
        waits = container.wait_service()
        wait = waits.add_card_wait(
            opened, project_session, "Slice 058 completes", ["ANS-312"], ["Done"], None
        )
        assert waits.fire_transition(TRANSITION) == 1
        _wait_run(session, container, opened, wait)
        assert waits.fire_transition(TRANSITION) == 1
        _requested(session, wait, person)
        work = _wait_run(session, container, opened, wait)

        follow_up = briefs.wait_follow_up(work)

        _, transition, request = _fired_at(session, wait)
        assert follow_up == (
            'Another firing of "Slice 058 completes" since your last run:\n'
            f"- {transition} · ANS-312: In Progress → Done, by pieter\n"
            f"- {request} · the operator's request (Check now), by ada"
        )


OFFERED = """---
title: Store the stock
step: fix
---

```action id=A2
```

## The cellar

Put the stock in the cellar before Friday.

```action id=A1
```
"""


def _offered(db: DbSession, container: ServiceContainer, note: PilotNote) -> Work:
    """The job the offer's taking placed, naming its note."""
    return _job(
        db,
        container,
        db.get_one(Project, db.get_one(Item, note.item_id).project_id),
        WorkTrigger.OFFER_TAKEN,
        "Starting the work offered on A1",
        trigger_note_id=note.id,
    )


class TestOfferTaken:
    """The job a member's press of the offer of Pilot's note placed: `/plan`,
    its own kind line, the note with its place and its taking, then the
    project's state, its return list the notes of the task its item names
    and the plan's own (F168.7; DB 629, 630)."""

    @pytest.fixture
    def planned(self, container: ServiceContainer, opened: Project) -> Project:
        assert container.plan_service().save(opened, json.dumps(PLAN).encode()) == []
        return opened

    def _taken(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
        person: User,
        local_id: str,
        document_text: str = OFFERED,
        **fields: str,
    ) -> tuple[Item, PilotNote]:
        item = container.document_service().bear_item(
            project, "action", "Store the stock", project_session, document_text
        )
        note = noted(
            session, item, local_id, a_turn(session, project_session), **fields
        )
        note.offer_taken_at = datetime(2026, 10, 26, 9, 31, 2, tzinfo=UTC)
        note.offer_taken_by_user_id = person.id
        session.flush()
        return item, note

    def test_its_note_its_place_and_its_taking_in_the_frames_order(
        self,
        session: DbSession,
        container: ServiceContainer,
        briefs: BriefService,
        planned: Project,
        person: User,
        project_session: models.Session,
    ) -> None:
        item, note = self._taken(
            session,
            container,
            planned,
            project_session,
            person,
            "A1",
            text="The cellar is full.",
            suggested_note="Stored in the shed",
            offer="I can make room in the cellar.",
        )

        job = _offered(session, container, note)

        brief = briefs.job(planned, job, AT, LATER)

        path = session.get_one(Document, item.id).path
        assert brief == (
            "/plan\n\n"
            'Pilot\'s brief · an offer of yours was taken · project "Soup club" ·'
            " /work/Projects/soup-club · 2026-10-26T11:05:40Z\n"
            f"{LINK}\n\n"
            "Auto pilot: off — the granted column asks for this session"
            " (rules/grants.md).\n\n"
            f'The offer, on action A1 of {path} ({item.id}), document "Store the stock",'
            " task fix:\n"
            "> ## The cellar\n"
            ">\n"
            "> Put the stock in the cellar before Friday.\n"
            'Your note: "The cellar is full."\n'
            'Your suggested note: "Stored in the shed"\n'
            'Your offer: "I can make room in the cellar."\n'
            "Taken by ada at 2026-10-26T09:31:02Z.\n\n"
            f"This job is seq {_seq(session, job)} on the timeline; the item its"
            f" trigger names, seq {item.seq}.\n\n"
            f"{PLANNED}\n\n"
            f"{ITEMS}\n"
            f"{item.seq} · document · Store the stock · open · step fix · {path} ·"
            f" {item.id}\n"
            f"{_seq(session, job)} · work · Starting the work offered on A1 · open ·"
            f" starting · no document · {job.id}\n\n"
            f"{PLAN_NOTES}\n"
            "Your return list, the open notes of task fix and the plan's own:"
            " n1, n2."
        )

    def test_an_action_of_no_section_of_its_own_has_its_place_alone(
        self,
        session: DbSession,
        container: ServiceContainer,
        briefs: BriefService,
        opened: Project,
        person: User,
        project_session: models.Session,
    ) -> None:
        """The line that does not hold is left out: no words of its own, no
        note's text, no task in a plan that has none."""
        item, note = self._taken(
            session,
            container,
            opened,
            project_session,
            person,
            "A2",
            OFFERED.replace("step: fix\n", ""),
            offer="I can make room in the cellar.",
        )

        brief = briefs.job(opened, _offered(session, container, note), AT, LATER)

        path = session.get_one(Document, item.id).path
        assert brief.split("\n\n")[3] == (
            f'The offer, on action A2 of {path} ({item.id}), document "Store the stock":'
            '\nYour offer: "I can make room in the cellar."'
            "\nTaken by ada at 2026-10-26T09:31:02Z."
        )


UNATTENDED_SWITCH = (
    "Auto pilot: off — the granted column asks for this session"
    " (rules/grants.md).\n"
    "Unattended: Pilot finishes and archives this project itself; nobody is"
    " asked whether to finish it."
)
"""The switch's group of an unattended project's brief, auto pilot off."""


class TestUnattendedProject:
    """Every brief that carries the switch says, on the line after it, that
    the project is unattended while it is: every job's kind, the project
    chat's and a conversation's (design 3 §5.3, the plan skill under the
    unattended flag; F151.4; D241; V13). An attended project's says nothing of
    it, as every other test of this module pins."""

    @pytest.fixture
    def unattended(self, session: DbSession, opened: Project) -> Project:
        opened.unattended = True
        session.flush()
        return opened

    def test_the_project_chats_says_it(
        self, briefs: BriefService, unattended: Project, person: User
    ) -> None:
        assert briefs.project_chat(unattended, person, "What next?", AT) == (
            f"{HEAD}\n\n"
            f"{UNATTENDED_SWITCH}\n\n"
            "The message, from ada (not a member):\n"
            "What next?"
        )

    def test_a_conversations_says_it(
        self, briefs: BriefService, unattended: Project, caller: Environment
    ) -> None:
        assert briefs.conversation(
            unattended, caller, "ui-sweep-triage", "How is the fix going?", AT
        ) == (
            f"{CONVERSATION_HEAD}\n\n"
            f"{UNATTENDED_SWITCH}\n\n"
            "The message, from the session in RecipeBox-2:\n"
            "How is the fix going?"
        )

    def test_the_setups_says_it(
        self,
        session: DbSession,
        container: ServiceContainer,
        briefs: BriefService,
        unattended: Project,
        person: User,
    ) -> None:
        container.document_service().bear_opening(
            unattended, "Ada Example started this project", person, "Soup?"
        )
        setup = _setup(session, container, unattended)

        assert briefs.job(unattended, setup, AT, AT).split("\n\n")[2] == (
            UNATTENDED_SWITCH
        )

    def test_the_job_after_a_workers_turn_says_it_before_the_pause(
        self,
        session: DbSession,
        container: ServiceContainer,
        briefs: BriefService,
        unattended: Project,
        person: User,
    ) -> None:
        run = _worker_run(session, container, unattended, None)
        _turn_ended(session, container, run, LAST_WORDS)
        job = _after(session, container, run)
        _transition(session, unattended, person, TransitionKind.PAUSED, PAUSED_AT)
        _transition(session, unattended, person, TransitionKind.RESUMED, RESUMED_AT)

        assert briefs.job(unattended, job, AT, LATER).split("\n\n")[2] == (
            f"{UNATTENDED_SWITCH}\n{PAUSE_LINE}"
        )

    def test_the_job_after_the_writer_answered_says_it(
        self,
        session: DbSession,
        container: ServiceContainer,
        briefs: BriefService,
        unattended: Project,
    ) -> None:
        answered = TestWriterAnswered()
        asking, _ = answered._asked(session, container, unattended, {}, [])
        clarifying = answered._clarifying(
            session, container, unattended, asking, None, "Clarify cut-over.md"
        )
        job = _after(session, container, clarifying)

        assert briefs.job(unattended, job, AT, LATER).split("\n\n")[2] == (
            UNATTENDED_SWITCH
        )

    def test_the_job_after_an_items_close_says_it(
        self,
        session: DbSession,
        container: ServiceContainer,
        briefs: BriefService,
        unattended: Project,
        person: User,
        project_session: models.Session,
    ) -> None:
        item = container.document_service().bear_item(
            unattended, "action", "Stir the pot", project_session, CHORE
        )
        container.record_service().done_action(
            session.get_one(Document, item.id), "A1", person, note="Twice"
        )
        job = _closing(session, container, item)

        assert briefs.job(unattended, job, AT, LATER).split("\n\n")[2] == (
            UNATTENDED_SWITCH
        )

    def test_a_waits_run_says_it(
        self,
        session: DbSession,
        container: ServiceContainer,
        briefs: BriefService,
        unattended: Project,
        project_session: models.Session,
    ) -> None:
        waits = container.wait_service()
        wait = waits.add_card_wait(
            unattended,
            project_session,
            "Slice 058 completes",
            ["ANS-312"],
            ["Done"],
            None,
        )
        assert waits.fire_transition(TRANSITION) == 1
        job = _wait_run(session, container, unattended, wait)

        assert briefs.job(unattended, job, AT, LATER).split("\n\n")[2] == (
            UNATTENDED_SWITCH
        )

    def test_the_job_an_offers_taking_placed_says_it(
        self,
        session: DbSession,
        container: ServiceContainer,
        briefs: BriefService,
        unattended: Project,
        person: User,
        project_session: models.Session,
    ) -> None:
        _, note = TestOfferTaken()._taken(
            session,
            container,
            unattended,
            project_session,
            person,
            "A2",
            OFFERED.replace("step: fix\n", ""),
            offer="I can make room in the cellar.",
        )
        job = _offered(session, container, note)

        assert briefs.job(unattended, job, AT, LATER).split("\n\n")[2] == (
            UNATTENDED_SWITCH
        )


class TestTheProjectsLink:
    """Every brief's frame and a worker's trailer carry the project's link, on
    the deployment's stage, and a brief on no project the stage's address
    (design 3 §5.2, §5.4; F185.4, F181.3)."""

    @pytest.fixture
    def staged(self, session: DbSession, container: ServiceContainer) -> BriefService:
        """The briefs of a stage at another address than the suite's."""
        return BriefService(
            session, container.plan_service(), "https://pilot.example.com"
        )

    def test_it_stands_under_the_kind_line_on_the_stages_address(
        self, staged: BriefService, opened: Project, person: User
    ) -> None:
        assert staged.project_chat(opened, person, "Hi", AT).split("\n")[2:4] == [
            "Pilot's brief · the project's chat · project \"Soup club\" ·"
            " /work/Projects/soup-club · 2026-10-26T09:30:15Z",
            "The project's link: https://pilot.example.com/projects/soup-club/",
        ]

    def test_a_drafts_names_its_draft_folder(
        self, staged: BriefService, project: Project, person: User
    ) -> None:
        assert staged.definition_chat(project, person, "Hi", AT).split("\n")[3] == (
            "The project's link:"
            f" https://pilot.example.com/projects/draft-{project.number}/"
        )

    def test_a_workers_trailer_carries_it_before_the_handbook(
        self,
        container: ServiceContainer,
        staged: BriefService,
        opened: Project,
    ) -> None:
        container.document_service().bear_handbook(opened, "# Soup club\n")

        assert staged.work_item(
            opened, "Rename the badge.", None, "Ask first.", "pilot/soup-club/t3"
        ).endswith(
            "Ask first.\n"
            "- The project's link: https://pilot.example.com/projects/soup-club/\n"
            "- The project's handbook:\n# Soup club\n"
        )

    def test_a_pilot_chats_carries_the_stages_address(
        self, staged: BriefService
    ) -> None:
        assert staged.pilot_chat("Which projects wait?", AT).split("\n\n")[:2] == [
            "/chat",
            "Pilot's brief · a chat with Pilot · 2026-10-26T09:30:15Z\n"
            "The stage's address: https://pilot.example.com/projects/",
        ]
