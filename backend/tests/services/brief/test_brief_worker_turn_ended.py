"""The job after a worker's turn, once the turn-end read settled every document the run
registered (design 3 §5.3, D2; F57.4; V03, V12)."""

import json

from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app import models
from app.models import (
    Attachment,
    Block,
    ClaimAssignment,
    Document,
    ItemAttachment,
    Project,
    ResearchAssignment,
    User,
)
from app.models.reference import RecordKind, SessionState
from app.services.brief_service import BriefService
from app.services.container import ServiceContainer
from app.services.pilot_work_service import Worker
from app.services.turn_end_read_service import READ_FAILED
from tests.services.brief.support import (
    AT,
    CUT_OVER,
    DEBRIEF,
    DEBRIEFED,
    DEFERRED,
    HOMELESS,
    HOSTS,
    ITEMS,
    JOURNAL_EMPTY,
    LAST_WORDS,
    LATER,
    LINK,
    PLAN,
    PLAN_NOTES,
    PLANNED,
    STAGE_TIMES,
    STOCK,
    WORKER_ENV,
    _after,
    _attached,
    _records,
    _seq,
    _turn_ended,
    _worker_run,
)

OWN_CLAIMED = """```action id=A1
answer: Pilot does it
by: agent
at: 2026-10-26T09:00:00Z
```
"""


"""An item of Pilot's own whose one action Pilot claimed for a worker (D224)."""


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
