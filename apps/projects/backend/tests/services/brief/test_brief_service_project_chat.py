"""The brief of a project chat: what changed in the record since the last message of the chat
before (F38.5), and the item a project chat's message quotes, as it stands when the message is sent
(P-402)."""

import json
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any, cast

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app import models
from app.models import (
    Block,
    Environment,
    Item,
    PlanNote,
    Project,
    ProjectMember,
    User,
    Wait,
)
from app.models.reference import (
    BlockKind,
    ChatKind,
    CloseCause,
    ProjectState,
    SessionState,
    TransitionKind,
    UserKind,
)
from app.services.brief_service import BriefService
from app.services.container import ServiceContainer
from tests.services.brief.support import (
    AT,
    CHANGED,
    CHORE,
    DEFERRED,
    HANDBOOK,
    HEAD,
    HOMELESS,
    ITEMS,
    LINK,
    NOTES,
    PLAN,
    PLANNED,
    QUOTED,
    _closed_chat,
    _dated,
    _requested,
    _talked,
    _transition,
    _turn_ended,
    _worker_run,
)
from tests.support.chats import close_conversation, open_conversation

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


def _referring(item_id: uuid.UUID) -> dict[str, Any]:
    """`PLAN` with its note n1 naming the deferred decision D1 of the item
    `item_id`, `DEFERRED`'s."""
    plan = json.loads(json.dumps(PLAN))
    plan["tasks"][0]["notes"][0]["refs"] = [f"{item_id}/D1"]
    return cast(dict[str, Any], plan)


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
        _talked(session, container, opened, person, SAID, CLOSED)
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


SAID = datetime(2026, 10, 25, 16, 15, tzinfo=UTC)


"""When the previous chat's last message was sent."""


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


"""A document whose D1 was answered and A1 done after `SAID`, its Q1
before it; D1 alone has a section of its own."""


def _changed(brief: str) -> list[str]:
    """The lines of the brief's part saying what changed; none without it."""
    for group in brief.split("\n\n"):
        if group.startswith(CHANGED):
            return group.split("\n")[1:]
    return []


class TestChangedSinceTheLastChat:
    """The project chat's opening brief says what changed in the record since
    the last message of the project's chat before it, from the times the
    record keeps (P-402, F38.5). What it counts from and what it leaves out
    are `test_what_changed.py`'s."""

    def test_each_change_since_the_last_message_by_its_time_and_nothing_before_it(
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
        which no time dates, and nothing before the message."""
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
        _talked(session, container, opened, person, SAID, CLOSED)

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

    def test_a_change_between_the_last_message_and_the_close_is_in_it(
        self,
        session: DbSession,
        container: ServiceContainer,
        briefs: BriefService,
        opened: Project,
        person: User,
        project_session: models.Session,
    ) -> None:
        """The chat closes 55 minutes after its last turn: what changed in
        them reached no message of it (V06)."""
        chore = container.document_service().bear_item(
            opened, "action", "Stir the pot", project_session, CHORE
        )
        _dated(session, opened, datetime(2026, 10, 25, 16, 40, tzinfo=UTC))
        _talked(session, container, opened, person, SAID, CLOSED)

        brief = briefs.project_chat(opened, person, "Hi", AT)

        assert brief.endswith(
            "Earlier chats of this project are in chat.md; the latest closed"
            f" 2026-10-25T17:10:00Z.\n\n{CHANGED}\n"
            f"2026-10-25T16:40:00Z · item {chore.seq} added · action · Stir the pot"
            "\n\nThe message, from ada (not a member):\nHi"
        )

    def test_a_definition_chats_message_counts_as_the_previous_one(
        self,
        session: DbSession,
        container: ServiceContainer,
        briefs: BriefService,
        opened: Project,
        person: User,
        project_session: models.Session,
    ) -> None:
        """The previous message is the latest of any chat of the project, its
        definition chat's included, as the earlier-chats line has it."""
        chore = container.document_service().bear_item(
            opened, "action", "Stir the pot", project_session, CHORE
        )
        _dated(session, opened, datetime(2026, 10, 25, 16, 40, tzinfo=UTC))
        _talked(session, container, opened, person, SAID, CLOSED, ChatKind.DEFINITION)

        assert _changed(briefs.project_chat(opened, person, "Hi", AT)) == [
            f"2026-10-25T16:40:00Z · item {chore.seq} added · action · Stir the pot"
        ]

    def test_with_no_chat_before_it_the_brief_has_no_such_part(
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

    def test_with_nothing_changed_since_the_last_message_the_part_is_left_out(
        self,
        session: DbSession,
        container: ServiceContainer,
        briefs: BriefService,
        opened: Project,
        person: User,
        project_session: models.Session,
    ) -> None:
        """The brief of the project's first message carried what was before
        it."""
        container.document_service().bear_item(
            opened, "action", "Stir the pot", project_session, CHORE
        )
        before = SAID - timedelta(seconds=1)
        _dated(session, opened, before)
        _transition(session, opened, person, TransitionKind.PAUSED, before)
        _talked(session, container, opened, person, SAID, CLOSED)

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
        _talked(session, container, opened, person, SAID, CLOSED)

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
        _talked(session, container, opened, person, SAID, CLOSED)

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
