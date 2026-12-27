"""What a timeline reads once for all its items: the statements of a read, the work item Pilot's claims are given to (F21.6; DB 260), what Pilot does on an item that is Pilot's (F13.7, F21.6, F31.7; DB 295, 296), and whether a close starts Pilot's work (F59.3)."""

import re
from datetime import UTC, datetime
from pathlib import PurePosixPath
from typing import Any

import pytest
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import psycopg
from sqlalchemy.orm import Session as DbSession

from app import models
from app.models import (
    Block,
    ClaimAssignment,
    ClarificationRun,
    Document,
    Environment,
    Item,
    Project,
    Turn,
    User,
    WriterQuestion,
)
from app.models.reference import SessionState, TurnCause, VersionCause, WorkTrigger
from app.services.container import ServiceContainer
from tests.services.timeline.support import (
    _SURVEY,
    ACTION,
    ADA,
    ADA_USER,
    ASKED,
    CLAIM,
    CLAIMED_AND_OPEN,
    CONFIRMATION,
    DECISION,
    NOTICE,
    NOTICE_LATER,
    QUESTION,
    REPLIED,
    _bear,
    _blocks,
    _document,
    _entry,
    _items,
    _make,
    _read,
    _registered,
    _run,
    _save,
    _versions,
    _work,
)
from tests.support.parses import parses
from tests.support.pilot_notes import a_turn, alerted, noted
from tests.support.statements import sent
from tests.support.working_on import Camp

DONE_BY_PILOT = f"""```action id=A1
{CLAIM}```

```action id=A2
done: 2026-10-12T10:30:00Z
by: agent
note: Rotated
```
"""


_ALIAS = re.compile(r"\b(?:FROM|JOIN) (\w+) AS \1_\d+\b")


"""A table read through an alias in a compiled statement: `work AS work_1`."""


def _through_aliases(built: list[Any]) -> list[Any]:
    """The statements of `built` that read a table through an alias."""
    return [
        each
        for each in built
        if _ALIAS.search(str(each.compile(dialect=psycopg.dialect())))
    ]


@pytest.mark.usefixtures("person")
class TestTimeline:
    def test_a_second_read_builds_no_statement_through_an_alias_again(
        self, container: ServiceContainer, session: DbSession
    ) -> None:
        # Building a statement through aliases costs more than PostgreSQL's
        # run of it (`working_on`): the timeline's read and a document's send
        # each such statement as the first read built it.
        camp = Camp(container, session)
        writer = camp.worker()
        held = camp.registered(writer, CLAIMED_AND_OPEN)
        camp.ended(writer)
        camp.ended(camp.job_after(writer))
        doing = camp.worker(conversation="conversation-2")
        camp.claim(held, "A1", doing)
        asked = camp.registered(doing, QUESTION)
        camp.ended(doing)
        camp.ended(camp.job_after(doing))
        queue = camp.worker()
        camp.ended(queue)
        camp.job_after(queue, SessionState.HELD)
        camp.worker(SessionState.HELD)
        camp.wait(queue)
        turn = a_turn(session, queue)
        noted(session, asked, "Q1", turn, suggested_answer="On the hill")
        noted(session, asked, None, turn, text="The lake froze over.")
        alerted(session, asked, held, "A2", turn, "Do the second chore first.")

        def reads() -> list[Any]:
            with sent(session) as each:
                container.timeline_service().timeline(camp.project.id)
                container.timeline_service().item_document(asked.id)
            return _through_aliases(each.built)

        first, second = reads(), reads()

        assert len(second) == len(first) > 0
        assert [
            again for again in second if not any(again is built for built in first)
        ] == []

    def test_a_read_parses_each_text_once_and_a_second_read_none(
        self,
        container: ServiceContainer,
        session: DbSession,
        environment: Environment,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        project = _make(container)
        run = _run(session, project, environment)
        _bear(container, project, run, "decision", "Book the site", CONFIRMATION)
        item = _bear(container, project, run, "notice", "Opens in May", "")
        documents = container.document_service()
        _save(container, session, project, item, environment, run, NOTICE)
        documents.turn_ended(run)
        _save(container, session, project, item, environment, run, NOTICE_LATER)
        documents.turn_ended(run)
        (born,) = _versions(session, item, VersionCause.BORN)
        parsed = parses(monkeypatch)

        def reads() -> None:
            container.timeline_service().timeline(project.id)
            container.timeline_service().item_document(item.id)

        reads()
        first = list(parsed)
        parsed.clear()
        reads()

        # The notice's first version, born with no body, is `_edited`'s.
        assert born.text in first
        assert len(first) == len(set(first)) >= 3
        assert parsed == []

    def test_a_second_read_reads_no_reference_row(
        self,
        container: ServiceContainer,
        session: DbSession,
        environment: Environment,
        person: User,
    ) -> None:
        project = _make(
            container,
            tasks=[{"id": "build", "title": "Build the camp", "status": "pending"}],
        )
        run = _run(session, project, environment)
        _bear(container, project, run, "decision", "Book the site", CONFIRMATION)
        decision = _bear(container, project, run, "decision", "Which tent?", DECISION)
        container.record_service().answer(
            _document(session, decision), "D1", person, "Tunnel"
        )
        project_id = project.id
        container.references.reset()

        def read() -> list[str]:
            # A row the session holds loaded is read from no statement.
            session.expunge_all()
            with sent(session) as each:
                container.timeline_service().timeline(project_id)
            return [
                looked_up[1]
                for text in each.texts
                if (
                    looked_up := re.match(
                        r"SELECT (item_kinds|done_causes|confirmation_reasons)\.", text
                    )
                )
            ]

        first, second = read(), read()

        assert sorted(first) == ["confirmation_reasons", "done_causes", "item_kinds"]
        assert second == []

    def _questioned(
        self, container: ServiceContainer, db: DbSession, environment: Environment
    ) -> tuple[Project, Item, models.Session]:
        """A registered document whose writer a pass asked about Q3 and then
        Q1, Q2 left unasked."""
        project = _make(container)
        run = _run(db, project, environment)
        container.record_service().place_work(project, run, "Writing the refinement")
        documents = container.document_service()
        item = documents.register(project, run, "/work/Camp/docs/refinement.md").item
        documents.publish_read(
            db.get_one(Document, item.id),
            "```question id=Q1\n```\n\n```question id=Q2\n```\n\n"
            "```question id=Q3\n```\n",
            run.id,
        )
        job = models.Session(
            project_id=project.id,
            kind_code="job",
            cwd="/work/PilotProjects",
            token_hash="9" * 64,
            state_code=SessionState.IDLE,
        )
        db.add(job)
        db.flush()
        container.record_service().place_work(
            project,
            job,
            "Pre-ruling docs/2",
            trigger=WorkTrigger.WORKER_TURN_ENDED,
            trigger_item_id=run.id,
        )
        turn = Turn(
            session_id=job.id,
            seq=1,
            message="Pre-rule.",
            started_at=ASKED,
            cause_code=TurnCause.BRIEF,
        )
        db.add(turn)
        db.flush()
        for local_id, question, at in (
            ("Q3", "Which lake?", ASKED),
            ("Q1", "Which site?", datetime(2026, 9, 24, 14, 3, tzinfo=UTC)),
        ):
            db.add(
                WriterQuestion(
                    turn_id=turn.id,
                    block_id=db.scalars(
                        select(Block.id).where(
                            Block.document_id == item.id, Block.local_id == local_id
                        )
                    ).one(),
                    question=question,
                    asked_at=at,
                )
            )
        db.flush()
        return project, item, job

    def _replied(
        self,
        container: ServiceContainer,
        db: DbSession,
        project: Project,
        environment: Environment,
        job: models.Session,
        reply: str,
    ) -> None:
        clarifying = _run(db, project, environment)
        container.record_service().place_work(
            project, clarifying, "Clarify refinement.md"
        )
        db.add(
            ClarificationRun(
                id=clarifying.id, pass_id=job.id, reply=reply, replied_at=REPLIED
            )
        )
        db.flush()


@pytest.mark.usefixtures("person")
class TestClaims:
    """An action Pilot claimed and has not done, and the work item its latest
    naming gives it to, by its title and its address (F21.6; DB 260)."""

    def test_a_claimed_action_names_the_work_item_of_its_latest_naming(
        self,
        container: ServiceContainer,
        session: DbSession,
        environment: Environment,
    ) -> None:
        project = _make(container)
        run = _run(session, project, environment)
        document = _registered(
            container, session, project, run, "cut-over", DONE_BY_PILOT
        )
        first = _work(session, project, environment, SessionState.FAILED)
        retry = _work(session, project, environment, SessionState.RUNNING)
        retry.title = "Rotating the CI token"
        blocks = {
            block.local_id: block.id
            for block in session.scalars(
                select(Block).where(Block.document_id == document.id)
            )
        }
        session.add_all(
            [
                ClaimAssignment(work_id=first.id, block_id=blocks["A1"]),
                ClaimAssignment(work_id=first.id, block_id=blocks["A2"]),
                ClaimAssignment(work_id=retry.id, block_id=blocks["A1"]),
            ]
        )
        session.flush()

        line = next(
            entry
            for entry in _items(container, project)
            if entry["id"] == str(document.id)
        )

        for read in (_blocks(line), _blocks(_read(container, document))):
            assert read["A1"]["claim"] == {
                "work": {"id": str(retry.id), "title": "Rotating the CI token"},
                "undone": False,
            }
            assert read["A1"]["answer"] == "Pilot does it"
            assert read["A2"]["claim"] is None

    def test_a_claim_no_work_item_is_named_for_names_none(
        self,
        container: ServiceContainer,
        session: DbSession,
        environment: Environment,
    ) -> None:
        project = _make(container)
        run = _run(session, project, environment)
        document = _registered(
            container, session, project, run, "cut-over", CLAIMED_AND_OPEN
        )

        blocks = _blocks(_read(container, document))

        assert blocks["A1"]["claim"] == {"work": None, "undone": False}
        assert blocks["A2"]["claim"] is None


_PITCH = "# Where do we pitch?\n\n```question id=Q1\n```\n"


"""A question, the document's one block: what a research checks a fact for,
or what a run asks the person."""


_CUT_OVER = """# The cut-over

```action id=A1
answer: Pilot does it
by: agent
at: 2026-11-02T09:00:00Z
```
"""


"""An action the pass claimed, the document's one block."""


_TWO_QUESTIONS = """# The trip

```question id=Q1
```

```question id=Q2
```
"""


"""Two questions: a research checks a fact for one of them."""


_CHECKLIST = """# Release checklist

## Push the tag

```action id=A1
answer: Pilot does it
by: agent
at: 2026-11-02T09:00:00Z
```

## Announce it

```action id=A2
```
"""


"""An action the pass claimed in its own section, beside one that waits on the
person."""


def _link(item: Item | models.Session, title: str) -> dict[str, Any]:
    return {"id": str(item.id), "title": title}


def _pilots(
    doing: str,
    work: dict[str, Any] | None,
    pulse: bool,
    asked_in: dict[str, Any] | None = None,
) -> dict[str, Any]:
    return {"doing": doing, "work": work, "pulse": pulse, "asked_in": asked_in}


class TestPilotsWork:
    """What Pilot does on an item that is Pilot's, the work its line goes to
    and whether it pulses, and per block what holds it and whether the
    hand-back left a claim undone (F13.7, F21.6, F31.7; DB 295, 296), as the
    reading reads them (`working_on`)."""

    @pytest.fixture
    def camp(
        self, container: ServiceContainer, session: DbSession, person: User
    ) -> Camp:
        return Camp(container, session)

    def test_a_registered_document_carries_its_read_awaited_then_its_pass(
        self, camp: Camp
    ) -> None:
        run = camp.worker()
        survey = camp.registered(run, read=False)
        building = _link(run, "Building the camp")

        assert _entry(camp, survey)["pilots_work"] == _pilots(
            "awaiting_run", building, False
        )

        camp.container.document_service().publish_read(
            camp.session.get_one(Document, survey.id), _SURVEY, run.id
        )
        camp.ended(run)
        job = camp.job_after(run, SessionState.HELD)

        assert _entry(camp, survey)["pilots_work"] == _pilots(
            "pre_ruling", _link(job, "Pre-ruling"), True
        )

        camp.ended(job)

        assert _entry(camp, survey)["pilots_work"] is None

    def test_while_its_pass_asks_the_writer_it_links_no_work(self, camp: Camp) -> None:
        run = camp.worker(conversation="conversation-1")
        pitch = camp.registered(run, _PITCH)
        camp.ended(run)
        job = camp.job_after(run)
        camp.ask_writer(job, pitch, "Q1")
        camp.ended(job)
        camp.clarification(job, run, SessionState.RUNNING)

        assert _entry(camp, pitch)["pilots_work"] == _pilots(
            "asking_writer", None, True
        )

    def test_a_held_claim_carries_its_hold_until_its_work_hands_it_back_undone(
        self, camp: Camp, person: User
    ) -> None:
        writer = camp.worker()
        cut_over = camp.registered(writer, _CUT_OVER)
        camp.ended(writer)
        camp.ended(camp.job_after(writer))
        doing = camp.worker(conversation="conversation-2")
        camp.claim(cut_over, "A1", doing)
        building = _link(doing, "Building the camp")

        for read in (_entry(camp, cut_over), _read(camp.container, cut_over)):
            assert read["pilots_work"] == _pilots("doing", building, True)
            assert _blocks(read)["A1"]["held"] == {
                "doing": "doing",
                "work": building,
                "pulse": True,
                "asked_in": None,
            }
            assert _blocks(read)["A1"]["claim"] == {"work": building, "undone": False}

        camp.stopped(doing, by=person)

        for read in (_entry(camp, cut_over), _read(camp.container, cut_over)):
            assert read["pilots_work"] is None
            assert _blocks(read)["A1"]["held"] is None
            assert _blocks(read)["A1"]["claim"] == {"work": building, "undone": True}

    def test_while_the_run_waits_on_the_person_it_carries_the_document_they_answer(
        self, camp: Camp
    ) -> None:
        writer = camp.worker()
        cut_over = camp.registered(writer, _CUT_OVER)
        camp.ended(writer)
        camp.ended(camp.job_after(writer))
        doing = camp.worker(conversation="conversation-2")
        camp.claim(cut_over, "A1", doing)
        question = camp.registered(doing, _PITCH)
        camp.ended(doing)
        camp.ended(camp.job_after(doing))
        building = _link(doing, "Building the camp")
        asked_in = _link(question, "Where do we pitch?")

        entry = _entry(camp, cut_over)

        assert entry["pilots_work"] == _pilots(
            "waiting_on_answer", building, False, asked_in
        )
        assert _blocks(entry)["A1"]["held"] == {
            "doing": "waiting_on_answer",
            "work": building,
            "pulse": False,
            "asked_in": asked_in,
        }
        assert _entry(camp, question)["pilots_work"] is None

    def test_in_an_overlap_of_two_runs_it_carries_one_they_can_answer(
        self, camp: Camp
    ) -> None:
        writer = camp.worker()
        cut_over = camp.registered(writer, _CUT_OVER)
        camp.ended(writer)
        camp.ended(camp.job_after(writer))
        doing = camp.worker(conversation="conversation-2")
        camp.claim(cut_over, "A1", doing)
        actions = camp.registered(doing, _CUT_OVER)
        question = camp.registered(doing, _PITCH)
        camp.ended(doing)
        camp.ended(camp.job_after(doing))
        other = camp.worker(conversation="conversation-3")
        camp.claim(actions, "A1", other)
        building = _link(doing, "Building the camp")
        asked_in = _link(question, "Where do we pitch?")

        entry = _entry(camp, cut_over)

        assert entry["pilots_work"] == _pilots(
            "waiting_on_answer", building, False, asked_in
        )
        assert _blocks(entry)["A1"]["held"]["asked_in"] == asked_in
        assert _entry(camp, actions)["pilots_work"] == _pilots(
            "doing", _link(other, "Building the camp"), True
        )

    def test_the_document_it_carries_untitled_is_named_by_its_file(
        self, camp: Camp
    ) -> None:
        # A document whose read failed keeps no title (`fail_read`), and is
        # the run's first open document when the same turn registered one
        # with a block after it.
        writer = camp.worker()
        cut_over = camp.registered(writer, _CUT_OVER)
        camp.ended(writer)
        camp.ended(camp.job_after(writer))
        doing = camp.worker(conversation="conversation-2")
        camp.claim(cut_over, "A1", doing)
        unread = camp.registered(doing, read=False)
        camp.container.document_service().fail_read(
            camp.session.get_one(Document, unread.id)
        )
        camp.registered(doing, _PITCH)
        camp.ended(doing)
        camp.ended(camp.job_after(doing))
        source_path = camp.session.get_one(Document, unread.id).source_path
        assert source_path is not None

        assert _entry(camp, cut_over)["pilots_work"] == _pilots(
            "waiting_on_answer",
            _link(doing, "Building the camp"),
            False,
            _link(unread, PurePosixPath(source_path).name),
        )

    def test_a_researched_block_is_held_in_a_document_that_is_the_persons(
        self, camp: Camp
    ) -> None:
        writer = camp.worker()
        trip = camp.registered(writer, _TWO_QUESTIONS)
        camp.ended(writer)
        camp.ended(camp.job_after(writer))
        checking = camp.worker(SessionState.IDLE, conversation="conversation-2")
        camp.research(trip, "Q1", checking)

        entry = _entry(camp, trip)

        assert entry["pilots_work"] is None
        assert {
            local_id: block["held"] for local_id, block in _blocks(entry).items()
        } == {
            "Q1": {
                "doing": "researching",
                "work": _link(checking, "Building the camp"),
                "pulse": False,
                "asked_in": None,
            },
            "Q2": None,
        }

    def test_a_document_of_a_run_that_waits_on_the_person_offers_its_cancel(
        self, camp: Camp
    ) -> None:
        writer = camp.worker()
        checklist = camp.registered(writer, _CHECKLIST)
        trip = camp.registered(writer, _TWO_QUESTIONS)
        camp.ended(writer)
        camp.ended(camp.job_after(writer))
        doing = camp.worker(conversation="conversation-2")
        camp.claim(checklist, "A1", doing)
        camp.research(trip, "Q2", doing)
        question = camp.registered(doing, _PITCH)
        survey = camp.registered(doing, _SURVEY)
        camp.ended(doing)
        camp.ended(camp.job_after(doing))
        takes_back = [
            {
                "document": _link(checklist, "Release checklist"),
                "block": "A1",
                "heading": "Push the tag",
                "kind": "action",
                "research": False,
            },
            {
                "document": _link(trip, "The trip"),
                "block": "Q2",
                "heading": None,
                "kind": "question",
                "research": True,
            },
        ]
        # Each names the run's other open document, which it closes too.
        on_question = {
            "takes_back": takes_back,
            "also_closes": [_link(survey, "The survey")],
        }
        on_survey = {
            "takes_back": takes_back,
            "also_closes": [_link(question, "Where do we pitch?")],
        }

        for read in (_entry(camp, question), _read(camp.container, question)):
            assert read["cancel"] == on_question
        assert _entry(camp, survey)["cancel"] == on_survey
        assert _entry(camp, checklist)["cancel"] is None

        camp.container.item_service().cancel(ADA, survey.id)

        for each in (question, survey):
            entry = _entry(camp, each)
            assert entry["cancel"] is None
            assert entry["done"] == {
                "at": entry["done"]["at"],
                "cause": "cancelled",
                "by": ADA_USER,
                "undo": False,
            }
        blocks = _blocks(_entry(camp, checklist))
        assert blocks["A1"]["held"] is None
        assert blocks["A1"]["claim"] == {
            "work": _link(doing, "Building the camp"),
            "undone": True,
        }
        assert _blocks(_entry(camp, trip))["Q2"]["held"] is None

    def test_a_claimed_action_of_an_item_of_pilots_own_is_held_and_handed_back(
        self, camp: Camp
    ) -> None:
        """A claim names an action of an item of Pilot's own too (D224): its
        hold, its claim and a Cancel's hand-back read as a worker's
        document's do, the item linked by its title."""
        own = camp.own("action", "The cut-over", _CUT_OVER)
        doing = camp.worker(conversation="conversation-2")
        camp.claim(own, "A1", doing)
        question = camp.registered(doing, _PITCH)
        camp.ended(doing)
        camp.ended(camp.job_after(doing))
        building = _link(doing, "Building the camp")
        asked_in = _link(question, "Where do we pitch?")

        entry = _entry(camp, own)

        assert entry["pilots_work"] == _pilots(
            "waiting_on_answer", building, False, asked_in
        )
        assert _blocks(entry)["A1"]["held"] == {
            "doing": "waiting_on_answer",
            "work": building,
            "pulse": False,
            "asked_in": asked_in,
        }
        assert _blocks(entry)["A1"]["claim"] == {"work": building, "undone": False}
        assert _entry(camp, question)["cancel"] == {
            "takes_back": [
                {
                    "document": _link(own, "The cut-over"),
                    "block": "A1",
                    "heading": None,
                    "kind": "action",
                    "research": False,
                }
            ],
            "also_closes": [],
        }

        camp.container.item_service().cancel(ADA, question.id)

        blocks = _blocks(_entry(camp, own))
        assert blocks["A1"]["held"] is None
        assert blocks["A1"]["claim"] == {"work": building, "undone": True}

    def test_no_cancel_is_offered_while_the_run_goes_on(self, camp: Camp) -> None:
        writer = camp.worker()
        cut_over = camp.registered(writer, _CUT_OVER)
        camp.ended(writer)
        camp.ended(camp.job_after(writer))
        doing = camp.worker(conversation="conversation-2")
        camp.claim(cut_over, "A1", doing)
        question = camp.registered(doing, _PITCH)
        survey = camp.registered(doing, _SURVEY)
        camp.ended(doing)
        pass_ = camp.job_after(doing)
        camp.ask_writer(pass_, question, "Q1")
        camp.ended(pass_)
        camp.clarification(pass_, doing)

        assert _entry(camp, survey)["pilots_work"] is None
        assert _entry(camp, survey)["cancel"] is None


@pytest.mark.usefixtures("person")
class TestCloseStartsWork:
    """Each entry says whether a person's close of it starts Pilot's work
    (F59.3), as `close_starts_work` reads it."""

    def test_an_entry_and_an_items_document_say_whether_its_close_starts_work(
        self, container: ServiceContainer, environment: Environment
    ) -> None:
        project = _make(container, environment_id=environment.id)
        data = container.test_data_service()
        pilots = data.item(project.id, "question", "Where?", QUESTION, by_pilot=True)
        notice = data.item(project.id, "notice", "Opens in May", NOTICE, by_pilot=True)
        workers = data.item(project.id, "action", "Pack", ACTION)

        starts = {
            entry["id"]: entry["close_starts_work"]
            for entry in _items(container, project)
        }

        assert [starts[str(each.id)] for each in (pilots, notice, workers)] == [
            True,
            False,
            False,
        ]
        assert _read(container, pilots)["close_starts_work"] is True
        assert _read(container, workers)["close_starts_work"] is False
