"""The job after a clarification run's turn: the run, the questions as asked and the writer's
answer as each document records it, and that the pass asks nothing (design 3 §5.1, §5.3;
DB 256, 257; V08); the job a member's press of the offer of Pilot's note placed (F168.7;
DB 629, 630); and every brief that carries the switch says that the project is unattended
while it is (F151.4; D241; V13)."""

import json
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app import models
from app.models import (
    Attachment,
    Block,
    ClarificationRun,
    DebriefEntry,
    Document,
    Environment,
    Item,
    ItemAttachment,
    PilotNote,
    Project,
    Turn,
    User,
    Work,
    WriterQuestion,
)
from app.models.reference import SessionState, TransitionKind, TurnCause, WorkTrigger
from app.services.brief_service import BriefService
from app.services.container import ServiceContainer
from tests.services.brief.support import (
    AT,
    CHORE,
    CONVERSATION_HEAD,
    DEBRIEF,
    DEBRIEFED,
    ENTRIES,
    ENTRY_WORDS,
    HEAD,
    ITEMS,
    JOURNAL_EMPTY,
    LAST_WORDS,
    LATER,
    LINK,
    PAUSE_LINE,
    PAUSED_AT,
    PLAN,
    PLAN_NOTES,
    PLANNED,
    RESUMED_AT,
    SEQS,
    STAGE_TIMES,
    STOCK,
    TRANSITION,
    WORKER_ENV,
    _after,
    _attached,
    _closing,
    _job,
    _seq,
    _setup,
    _took,
    _transition,
    _turn_ended,
    _wait_run,
    _worker_run,
)
from tests.support.pilot_notes import a_turn, noted
from tests.support.turns import turn_at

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
