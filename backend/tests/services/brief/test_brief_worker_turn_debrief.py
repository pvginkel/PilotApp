"""The job after a worker's turn: the stage's full debrief, and the claimed actions and the
researched blocks it was given; and the brief of the pass after a worker's turn that gave a
debrief carries the project's journal whole (F169.3; DB 634)."""

import uuid
from datetime import timedelta

import pytest
from sqlalchemy import select, update
from sqlalchemy.orm import Session as DbSession

from app import models
from app.models import (
    Attachment,
    Block,
    ClaimAssignment,
    DebriefEntry,
    Document,
    Environment,
    Item,
    ItemAttachment,
    Project,
    ResearchAssignment,
    User,
)
from app.models.reference import DocumentRole, SessionState, TransitionKind, WorkTrigger
from app.schemas.pilot_work import DebriefEntryRequestSchema
from app.services.brief_service import BriefService
from app.services.container import ServiceContainer
from app.services.pilot_work_service import Worker
from tests.services.brief.support import (
    ASK,
    AT,
    CUT_OVER,
    DEBRIEF,
    DEBRIEFED,
    ENDED,
    ENTRIES,
    ENTRY_WORDS,
    HANDBOOK,
    HOSTS,
    JOURNAL,
    JOURNAL_EMPTY,
    LAST_WORDS,
    LATER,
    PAUSE_LINE,
    PAUSED_AT,
    RESUMED_AT,
    SEQS,
    STAGE_TIMES,
    WORKER_ENV,
    _after,
    _attached,
    _closing,
    _setup,
    _task,
    _took,
    _transition,
    _turn_ended,
    _worker_run,
)
from tests.support.debriefs import FIGURES
from tests.support.grants import GRANTS_OFF
from tests.support.turns import turn_at

FIGURES_GIVEN = "The loop's figures, as given:"


SUBJECT = "Slice 4 · The stock"


"""What a planning's debrief and its run's are an account of, invented."""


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


class TestWorkerTurnEnded:
    """The job after a worker's turn, once the turn-end read settled every
    document the run registered (design 3 §5.3, D2; F57.4; V03, V12)."""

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
