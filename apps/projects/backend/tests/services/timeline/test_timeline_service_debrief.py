"""A done work item's debrief, as its Debrief opens it and the full debrief shows it (F26.9, F26.10; DB 326, 329), and the debrief's notice on the timeline (F26.12, F26.13; DB 611, 612)."""

import uuid
from datetime import timedelta
from typing import Any

import pytest
from sqlalchemy.orm import Session as DbSession

from app import models
from app.exceptions import RecordNotFoundException
from app.models import DebriefEntry, Environment, Item, Project, Work
from app.models.reference import SessionState
from app.schemas.timeline import DebriefEntrySchema, DebriefSchema, DebriefSectionSchema
from app.services.container import ServiceContainer
from tests.services.timeline.support import (
    DEBRIEF,
    REPLIED,
    _debriefed,
    _items,
    _job,
    _make,
    _pass_ended,
    _stamp,
    _work,
)
from tests.support.turns import turn_at


@pytest.mark.usefixtures("person")
class TestDebriefNotice:
    """A debrief's notice on the timeline (F26.12, F26.13; DB 611, 612)."""

    SUBJECT = "Slice 4 · The tent list"
    ENTRY = {"section": "Test", "role": "test-agent"}
    NOTABLE = "The project's **first stop**: the tent list waited on a card."

    def _carried(
        self,
        container: ServiceContainer,
        session: DbSession,
        project: Project,
        environment: Environment,
    ) -> tuple[Item, Item]:
        """A planning and the run that completes its subject, done in turn,
        each with its pass ended, the run's pass's end placing the notice:
        the planning's one turn took 23 minutes, the run's two 40 and 10 with
        half an hour between them, and the run's pass wrote Pilot's lines."""
        records = container.record_service()
        planning = _work(session, project, environment, SessionState.IDLE)
        planning.title = "Planning the tent list"
        turn_at(
            session,
            session.get_one(models.Session, planning.id),
            REPLIED - timedelta(minutes=23),
            REPLIED,
        )
        _debriefed(
            session,
            planning,
            self.ENTRY,
            debrief="The plan took two rounds.",
            subject=self.SUBJECT,
            completes=False,
        )
        records.work_done(planning.id, REPLIED)
        _pass_ended(session, container, project, planning, REPLIED)
        run = _work(session, project, environment, SessionState.IDLE)
        _debriefed(session, run, self.ENTRY, subject=self.SUBJECT, completes=True)
        for started, minutes in ((-80, 40), (-10, 10)):
            turn_at(
                session,
                session.get_one(models.Session, run.id),
                REPLIED + timedelta(minutes=60 + started),
                REPLIED + timedelta(minutes=60 + started + minutes),
            )
        records.work_done(run.id, REPLIED + timedelta(hours=1))
        records.write_notable(run.id, self.NOTABLE)
        _pass_ended(session, container, project, run, REPLIED + timedelta(hours=1))
        return planning, run

    def test_it_shows_the_work_items_it_carries_in_timeline_order(
        self,
        container: ServiceContainer,
        session: DbSession,
        environment: Environment,
    ) -> None:
        """DB 612: each its title, its turn's end and its debrief whole, by
        its id, which its full debrief and session log open by, with the time
        its stage took, its turns summed (DB 637), and Pilot's lines where
        its pass wrote any. The order is
        the timeline's, whatever order the database hands the Works back in:
        the same Works, their places on the timeline exchanged, show the
        other way round."""
        project = _make(container)
        planning, run = self._carried(container, session, project, environment)

        *before, notice = _items(container, project)

        assert {
            key: notice[key]
            for key in (
                "kind",
                "form",
                "title",
                "urgent",
                "for_user",
                "done",
                "body",
                "summary",
                "work",
                "wait",
                "close_starts_work",
                "job",
            )
        } == {
            "kind": "debrief_notice",
            "form": "debrief_notice",
            "title": f"Debrief · {self.SUBJECT}",
            "urgent": False,
            "for_user": None,
            "done": None,
            "body": None,
            "summary": None,
            "work": None,
            "wait": None,
            "close_starts_work": False,
            "job": None,
        }
        assert notice["author"]["kind"] == "agent"
        assert notice["debriefs"] == [
            {
                "id": str(planning.id),
                "title": "Planning the tent list",
                "ended_at": _stamp(REPLIED),
                "debrief": "The plan took two rounds.",
                "stage_time": 23 * 60,
                "notable": None,
            },
            {
                "id": str(run.id),
                "title": "Build the camp",
                "ended_at": _stamp(REPLIED + timedelta(hours=1)),
                "debrief": DEBRIEF,
                "stage_time": 50 * 60,
                "notable": self.NOTABLE,
            },
        ]
        assert [(item["form"], item["debriefs"]) for item in before] == [
            ("prose", None),
            ("work", None),
            ("work", None),
            ("work", None),
            ("work", None),
        ]

        # An item's `seq` is unique in its project at every statement, so the
        # exchange goes through a place no item has.
        first, last = planning.seq, run.seq
        for item, seq in ((planning, last + 100), (run, first), (planning, last)):
            item.seq = seq
            session.flush()

        assert [
            carried["id"] for carried in _items(container, project)[-1]["debriefs"]
        ] == [str(run.id), str(planning.id)]

    def test_its_times_and_pilots_lines_are_read_anew_at_each_read(
        self,
        container: ServiceContainer,
        session: DbSession,
        environment: Environment,
    ) -> None:
        """DB 612, 637: neither is stored on the notice. Lines a Retry's
        pass writes once it is placed, in place of the first or where none
        stood, and a carried work item's turn that ends later show at the
        next read."""
        project = _make(container)
        planning, run = self._carried(container, session, project, environment)
        records = container.record_service()
        records.write_notable(planning.id, "The planning's second round.")
        records.write_notable(run.id, "A second stop.")
        turn_at(
            session,
            session.get_one(models.Session, run.id),
            REPLIED + timedelta(hours=2),
            REPLIED + timedelta(hours=2, minutes=5),
        )

        assert [
            (carried["stage_time"], carried["notable"])
            for carried in _items(container, project)[-1]["debriefs"]
        ] == [
            (23 * 60, "The planning's second round."),
            (55 * 60, "A second stop."),
        ]

    def test_it_has_no_document_to_read_on_its_own(
        self,
        container: ServiceContainer,
        session: DbSession,
        environment: Environment,
    ) -> None:
        project = _make(container)
        self._carried(container, session, project, environment)
        notice = _items(container, project)[-1]["id"]

        with pytest.raises(RecordNotFoundException) as raised:
            container.timeline_service().item_document(uuid.UUID(notice))

        assert raised.value.message == f"Document of item {notice} was not found"

    def test_a_carried_work_items_debrief_still_opens_on_its_own(
        self,
        container: ServiceContainer,
        session: DbSession,
        environment: Environment,
    ) -> None:
        """F26.6: the work items' Debrief stays."""
        project = _make(container)
        planning, run = self._carried(container, session, project, environment)

        assert container.timeline_service().debrief(planning.id).debrief == (
            "The plan took two rounds."
        )
        assert {
            item["id"]: item["work"]["debriefed"]
            for item in _items(container, project)
            if item["form"] == "work" and not item["work"]["pilots_own"]
        } == {str(planning.id): True, str(run.id): True}


@pytest.mark.usefixtures("person")
class TestDebrief:
    """A done work item's debrief, as its Debrief opens it and the full
    debrief shows it (F26.9, F26.10; DB 326, 329)."""

    def test_an_unknown_item_has_none(self, container: ServiceContainer) -> None:
        item_id = uuid.uuid4()

        with pytest.raises(RecordNotFoundException) as raised:
            container.timeline_service().debrief(item_id)

        assert raised.value.message == f"Debrief of work item {item_id} was not found"

    def test_an_open_one_a_done_one_without_and_a_job_have_none(
        self,
        container: ServiceContainer,
        session: DbSession,
        environment: Environment,
    ) -> None:
        project = _make(container)
        running = _work(session, project, environment, SessionState.RUNNING)
        _debriefed(session, running, {"section": "Test", "role": "test-agent"})
        quiet = _work(session, project, environment, SessionState.IDLE)
        job = _job(session, project, environment, SessionState.IDLE)
        for each in (quiet, job):
            container.record_service().work_done(each.id, REPLIED)

        for item in (running, quiet, job):
            with pytest.raises(RecordNotFoundException) as raised:
                container.timeline_service().debrief(item.id)
            assert (
                raised.value.message == f"Debrief of work item {item.id} was not found"
            )

    def test_it_reads_whole_with_its_entries_in_their_sections(
        self,
        container: ServiceContainer,
        session: DbSession,
        environment: Environment,
    ) -> None:
        """Each run of one section's name is a section, the same name further
        on one of its own; its rounds the distinct ones, its time the sum;
        each entry as given, in the order given."""
        project = _make(container)
        work = _work(session, project, environment, SessionState.IDLE)
        container.record_service().work_done(work.id, REPLIED)
        why = "The reviewer found the downgrade left the column"
        _debriefed(
            session,
            work,
            {"section": "P1 · The client", "role": "code-writer", "words": "Fine."},
            {"section": "P1 · The client", "role": "code-reviewer", "duration": 120},
            {
                "section": "P1 · The client",
                "round": 2,
                "role": "code-writer",
                "words": "Fixed it.",
                "why": why,
            },
            {"section": "Completion check", "role": "sweep", "passed": False},
            {"section": "Completion check", "role": "consult", "words": "A flake."},
            {"section": "P2 · The server", "role": "code-writer", "duration": 0},
            {
                "section": "Completion check",
                "round": 3,
                "role": "sweep",
                "duration": 900,
                "passed": True,
            },
        )

        def entry(**given: Any) -> DebriefEntrySchema:
            return DebriefEntrySchema(
                **{
                    "round": 1,
                    "duration": 60,
                    "words": None,
                    "passed": None,
                    "why": None,
                }
                | given
            )

        assert container.timeline_service().debrief(work.id) == DebriefSchema(
            debrief=DEBRIEF,
            sections=[
                DebriefSectionSchema(
                    name="P1 · The client",
                    rounds=2,
                    duration=240,
                    entries=[
                        entry(role="code-writer", words="Fine."),
                        entry(role="code-reviewer", duration=120),
                        entry(round=2, role="code-writer", words="Fixed it.", why=why),
                    ],
                ),
                DebriefSectionSchema(
                    name="Completion check",
                    rounds=1,
                    duration=120,
                    entries=[
                        entry(role="sweep", passed=False),
                        entry(role="consult", words="A flake."),
                    ],
                ),
                DebriefSectionSchema(
                    name="P2 · The server",
                    rounds=1,
                    duration=0,
                    entries=[entry(role="code-writer", duration=0)],
                ),
                DebriefSectionSchema(
                    name="Completion check",
                    rounds=1,
                    duration=900,
                    entries=[entry(round=3, role="sweep", duration=900, passed=True)],
                ),
            ],
        )

    def test_names_are_grouped_as_given_and_never_read(
        self,
        container: ServiceContainer,
        session: DbSession,
        environment: Environment,
    ) -> None:
        """D159: a name differing only in its case or its space is a section
        of its own; Pilot reads no code, role or round out of it."""
        project = _make(container)
        work = _work(session, project, environment, SessionState.IDLE)
        container.record_service().work_done(work.id, REPLIED)
        _debriefed(
            session,
            work,
            {"section": "P1.code", "role": "a"},
            {"section": "p1.code", "role": "b"},
            {"section": "P1.code ", "role": "c", "round": 7},
            {"section": "P1.code ", "role": "c", "round": 7},
        )

        sections = container.timeline_service().debrief(work.id).sections

        assert [(each.name, each.rounds, each.duration) for each in sections] == [
            ("P1.code", 1, 60),
            ("p1.code", 1, 60),
            ("P1.code ", 1, 120),
        ]

    def test_entries_read_in_their_positions_not_as_stored(
        self,
        container: ServiceContainer,
        session: DbSession,
        environment: Environment,
    ) -> None:
        """DB 326: the sections are the runs of names in the entries'
        positions, whatever order their rows were stored in."""
        project = _make(container)
        work = _work(session, project, environment, SessionState.IDLE)
        container.record_service().work_done(work.id, REPLIED)
        session.get_one(Work, work.id).debrief = DEBRIEF
        for position, section, role in (
            (3, "P2 · The server", "code-reviewer"),
            (2, "P2 · The server", "code-writer"),
            (1, "P1 · The client", "code-writer"),
        ):
            session.add(
                DebriefEntry(
                    work_id=work.id,
                    position=position,
                    section=section,
                    role=role,
                    round=1,
                    duration=60,
                )
            )
            session.flush()

        sections = container.timeline_service().debrief(work.id).sections

        assert [
            (each.name, [entry.role for entry in each.entries]) for each in sections
        ] == [
            ("P1 · The client", ["code-writer"]),
            ("P2 · The server", ["code-writer", "code-reviewer"]),
        ]
