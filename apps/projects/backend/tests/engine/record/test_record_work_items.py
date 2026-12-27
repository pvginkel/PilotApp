"""A work item's place and its done at its turn's end (DB Work, decision 44)."""

import json
from datetime import UTC, datetime, timedelta

import pytest
from flask import Flask
from psycopg.errors import LockNotAvailable
from sqlalchemy import select
from sqlalchemy import text as sql
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session as DbSession

from app import models
from app.database import scoped_session
from app.engine.bus import EngineEvent, ProjectChanged, TreeHashMoved, WriteBackOwed
from app.engine.paths import sha256_hex
from app.exceptions import InvalidOperationException, RecordNotFoundException
from app.extensions import db
from app.models import Document, Environment, Item, Project, User, Work
from app.services.container import ServiceContainer
from tests.engine.record.support import (
    DECISION,
    ENVIRONMENT_ID,
    FINISH,
    NOTICE,
    _agent,
    _bear,
    _committed_items,
    _continuations,
    _done,
    _ended_run,
    _notices,
    _owed_events,
    _pass_ends,
    _registered,
    _stopped_work,
    _task,
    _waiting,
    _work_session,
    _z,
)
from tests.support.debriefs import give_debrief


class TestRecordServicePlaceWork:
    def test_the_item_its_work_and_its_session_are_one_id(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
        environment: Environment,
    ) -> None:
        _bear(session, container, project, project_session, "notice", "Palette", NOTICE)
        run = _work_session(session, project, environment)

        work = container.record_service().place_work(project, run, "Renaming the badge")

        item = session.get_one(Item, run.id)
        assert work.id == item.id == run.id
        assert (item.project_id, item.seq, item.kind_code, item.title) == (
            project.id,
            2,
            "work",
            "Renaming the badge",
        )
        assert item.plan_task_id is None
        # Created by its own Session (DB Work), not the project's.
        assert (item.created_by_session_id, item.created_by_user_id) == (run.id, None)
        assert _done(item) == (None, None, None)
        assert (work.project_id, work.session_kind_code) == (project.id, "work")
        assert (work.trigger_code, work.trigger_item_id) == (None, None)
        assert session.get(Document, item.id) is None

    @pytest.mark.parametrize("autopilot", [True, False])
    def test_the_work_keeps_the_switchs_setting_it_was_placed_under(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        autopilot: bool,
    ) -> None:
        project.autopilot = autopilot
        session.flush()
        run = _work_session(session, project, environment)

        work = container.record_service().place_work(project, run, "Renaming")
        project.autopilot = not autopilot
        session.flush()

        assert session.get_one(Work, work.id, populate_existing=True).autopilot is (
            autopilot
        )

    def test_it_works_on_a_task_of_the_plan(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        _task(session, project, "build")
        run = _work_session(session, project, environment)

        container.record_service().place_work(project, run, "Building", "build")

        assert session.get_one(Item, run.id).plan_task_id == "build"

    @pytest.mark.parametrize("removed", [False, True], ids=["unknown", "removed"])
    def test_a_task_not_in_the_plan_is_not_found(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        removed: bool,
    ) -> None:
        if removed:
            _task(session, project, "build", removed=True)
        run = _work_session(session, project, environment)

        with pytest.raises(RecordNotFoundException) as raised:
            container.record_service().place_work(project, run, "Building", "build")

        assert raised.value.message == (f"Plan task {project.id}/build was not found")
        assert session.get(Item, run.id) is None
        assert session.get(Work, run.id) is None

    def test_its_place_moves_the_timeline(
        self,
        session: DbSession,
        container: ServiceContainer,
        engine_events: list[EngineEvent],
        project: Project,
        environment: Environment,
    ) -> None:
        run = _work_session(session, project, environment)

        with scoped_session(container):
            container.record_service().place_work(project, run, "Renaming")
            assert engine_events == []

        assert engine_events == [
            TreeHashMoved(
                f"draft-{project.number}/timeline.json",
                container.view_service().timeline(project).hash,
            ),
            ProjectChanged(project.id),
        ]
        timeline = json.loads(container.view_service().timeline(project).text)
        assert [(item["kind"], item["title"]) for item in timeline["items"]] == [
            ("work", "Renaming")
        ]

    def test_a_worker_s_run_keeps_its_brief_and_moves_its_file_before_the_timeline(
        self,
        session: DbSession,
        container: ServiceContainer,
        engine_events: list[EngineEvent],
        project: Project,
        environment: Environment,
    ) -> None:
        """The brief as given, its file born with the run (DB 652)."""
        run = _work_session(session, project, environment)
        brief = "Rename the badge.\n\nKeep the colour.\n"

        with scoped_session(container):
            work = container.record_service().place_work(
                project, run, "Renaming the badge", brief=brief
            )

        assert work.brief == brief
        assert engine_events == [
            TreeHashMoved(
                f"draft-{project.number}/briefs/1-renaming-the-badge.md",
                sha256_hex(brief),
            ),
            TreeHashMoved(
                f"draft-{project.number}/timeline.json",
                container.view_service().timeline(project).hash,
            ),
            ProjectChanged(project.id),
        ]

    def test_a_run_placed_with_no_brief_keeps_none_and_has_no_file(
        self,
        session: DbSession,
        container: ServiceContainer,
        engine_events: list[EngineEvent],
        project: Project,
        environment: Environment,
    ) -> None:
        run = _work_session(session, project, environment)

        with scoped_session(container):
            work = container.record_service().place_work(project, run, "Renaming")

        assert work.brief is None
        assert [
            event.path for event in engine_events if isinstance(event, TreeHashMoved)
        ] == [f"draft-{project.number}/timeline.json"]


class TestRecordServiceWorkDone:
    AT = datetime(2026, 10, 23, 9, 30, 0, tzinfo=UTC)

    def test_the_item_is_done_at_its_turns_end_by_no_one(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        run = _work_session(session, project, environment)
        records = container.record_service()
        records.place_work(project, run, "Renaming")

        records.work_done(run.id, self.AT)

        item = session.get_one(Item, run.id)
        assert _done(item) == (self.AT, "turn_ended", None)
        assert not records.offers_undo(item)

    def test_an_item_finish_closed_first_stays_closed(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        person: User,
    ) -> None:
        run = _work_session(session, project, environment)
        records = container.record_service()
        records.place_work(project, run, "Renaming")
        records.close_unanswered(project, person, FINISH)

        records.work_done(run.id, self.AT)

        assert _done(session.get_one(Item, run.id)) == (
            FINISH,
            "finished",
            person.id,
        )

    def test_its_done_moves_the_timeline(
        self,
        session: DbSession,
        container: ServiceContainer,
        engine_events: list[EngineEvent],
        project: Project,
        environment: Environment,
    ) -> None:
        run = _work_session(session, project, environment)
        with scoped_session(container):
            container.record_service().place_work(project, run, "Renaming")
        engine_events.clear()

        with scoped_session(container):
            container.record_service().work_done(run.id, self.AT)

        assert engine_events == [
            TreeHashMoved(
                f"draft-{project.number}/timeline.json",
                container.view_service().timeline(project).hash,
            ),
            ProjectChanged(project.id),
        ]
        (entry,) = json.loads(container.view_service().timeline(project).text)["items"]
        assert entry["done"] == {
            "at": _z(self.AT),
            "cause": "turn_ended",
            "by": None,
            "note": None,
        }

    def test_it_waits_for_the_items_row(self, committed_app: Flask) -> None:
        """What Finish's close holds while it closes the open items."""
        person_id, _, _ = _committed_items(committed_app)
        container = committed_app.container
        with scoped_session(container) as session:
            project = session.scalars(select(Project)).one()
            environment = session.get_one(Environment, ENVIRONMENT_ID)
            run = _work_session(session, project, environment)
            container.record_service().place_work(project, run, "Renaming")
            run_id = run.id
        with committed_app.app_context():
            engine = db.engine

        with engine.connect() as holder:
            holder.execute(
                sql("SELECT id FROM items WHERE id = :id FOR UPDATE"), {"id": run_id}
            )
            with (
                pytest.raises(OperationalError) as raised,
                scoped_session(container) as session,
            ):
                session.execute(sql("SET LOCAL lock_timeout = '200ms'"))
                container.record_service().work_done(run_id, self.AT)
            holder.rollback()

        assert isinstance(raised.value.orig, LockNotAvailable)
        with scoped_session(container) as session:
            assert session.get_one(Item, run_id).done_at is None


class TestRecordServiceCloseWork:
    """A work item's close for good (DB 345 to 350)."""

    REASON = "Replaced by the renaming that takes the badge in"

    def test_a_persons_close_is_done_cancelled_by_them_with_no_note(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        person: User,
    ) -> None:
        run = _stopped_work(session, container, project, environment)
        records = container.record_service()

        records.close_work(project, run.id, person, "close Renaming")

        item = session.get_one(Item, run.id)
        assert item.done_at is not None
        assert _done(item) == (item.done_at, "cancelled", person.id)
        assert session.get_one(Work, run.id).done_note is None
        assert not records.offers_undo(item)

    def test_pilots_close_holds_its_reason_which_the_stores_timeline_carries(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        """DB 346, 350: `timeline.json` carries the Work's `done_note` as it
        carries a Wait's."""
        run = _stopped_work(session, container, project, environment)
        pilot = _agent(session)

        container.record_service().close_work(
            project, run.id, pilot, "close Renaming", note=self.REASON
        )

        item = session.get_one(Item, run.id)
        assert _done(item) == (item.done_at, "cancelled", pilot.id)
        assert session.get_one(Work, run.id).done_note == self.REASON
        (entry,) = json.loads(container.view_service().timeline(project).text)["items"]
        assert entry["done"] == {
            "at": _z(item.done_at),
            "cause": "cancelled",
            "by": pilot.handle,
            "note": self.REASON,
        }

    def test_it_moves_the_timeline(
        self,
        session: DbSession,
        container: ServiceContainer,
        engine_events: list[EngineEvent],
        project: Project,
        environment: Environment,
        person: User,
    ) -> None:
        with scoped_session(container):
            run = _stopped_work(session, container, project, environment)
        engine_events.clear()

        with scoped_session(container):
            container.record_service().close_work(
                project, run.id, person, "close Renaming"
            )

        assert engine_events == [
            TreeHashMoved(
                f"draft-{project.number}/timeline.json",
                container.view_service().timeline(project).hash,
            ),
            ProjectChanged(project.id),
        ]

    def test_a_folded_one_is_closed_unfolded(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        person: User,
    ) -> None:
        """DB 318: the close sets the item's `done_at` and nothing more for
        its fold."""
        run = _stopped_work(session, container, project, environment)
        records = container.record_service()
        item = session.get_one(Item, run.id)
        records.fold(project, item, True)

        records.close_work(project, run.id, person, "close Renaming")
        session.flush()

        session.refresh(item)
        assert (item.done_cause_code, item.folded) == ("cancelled", False)

    def test_it_waits_on_nobody_once_closed(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        person: User,
    ) -> None:
        """DB 225: a stopped Work waits on a person only while it is open."""
        run = _stopped_work(session, container, project, environment)
        assert _waiting(session, project, person) == [run.id]

        container.record_service().close_work(project, run.id, person, "close Renaming")

        assert _waiting(session, project, person) == []

    def test_an_archived_project_refuses_it(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        person: User,
    ) -> None:
        run = _stopped_work(session, container, project, environment)
        project.archived = True

        with pytest.raises(InvalidOperationException) as refused:
            container.record_service().close_work(
                project, run.id, person, "close Renaming"
            )

        assert refused.value.message == (
            "Cannot close Renaming because its project is archived"
        )
        assert _done(session.get_one(Item, run.id)) == (None, None, None)

    @pytest.mark.parametrize(
        ("closed", "reason"),
        [
            ("for good", "it is closed for good"),
            ("at its turn's end", "no document of its conversation is open"),
        ],
    )
    def test_a_done_one_is_refused_and_stays_as_it_was_closed(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        person: User,
        closed: str,
        reason: str,
    ) -> None:
        run = _stopped_work(session, container, project, environment)
        records = container.record_service()
        if closed == "for good":
            records.close_work(project, run.id, person, "close Renaming")
        else:
            records.work_done(run.id, datetime.now(UTC))
        before = _done(session.get_one(Item, run.id))

        with pytest.raises(InvalidOperationException) as refused:
            records.close_work(
                project, run.id, _agent(session), "close Renaming", note=self.REASON
            )

        assert refused.value.message == f"Cannot close Renaming because {reason}"
        assert _done(session.get_one(Item, run.id)) == before
        assert session.get_one(Work, run.id).done_note is None

    def test_it_closes_no_document_and_the_close_of_its_own_continues_nothing(
        self,
        session: DbSession,
        container: ServiceContainer,
        engine_events: list[EngineEvent],
        project: Project,
        environment: Environment,
        person: User,
    ) -> None:
        """DB 348, 349: a document the closed item registered stays open, the
        person's once read; its close owes its write-back and continues
        nothing."""
        run = _stopped_work(session, container, project, environment, "conv-1")
        decision, document = _registered(session, container, project, run, DECISION)
        records = container.record_service()

        records.close_work(project, run.id, person, "close Renaming")

        assert decision.done_at is None

        with scoped_session(container):
            records.answer(document, "D1", person, "Tunnel")

        assert decision.done_cause_code == "answered"
        assert _owed_events(engine_events) == [WriteBackOwed(run.id)]
        assert _continuations(session, project) == []
        assert decision.consumed_at is None

    def test_it_ends_the_run_whose_conversation_it_was_the_latest_of(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
        environment: Environment,
        person: User,
    ) -> None:
        """DB 348: a later run of the conversation, a clarification run among
        them, closed while an earlier one's documents are open: their last
        close continues nothing."""
        run = _ended_run(container, project, project_session)
        decision, document = _registered(session, container, project, run, DECISION)
        later = _stopped_work(session, container, project, environment, "conv-1")
        records = container.record_service()

        records.close_work(project, later.id, person, "close Renaming")
        records.answer(document, "D1", person, "Tunnel")

        assert decision.done_cause_code == "answered"
        assert _continuations(session, project) == []
        assert decision.consumed_at is None

    def test_a_closed_run_of_another_conversation_ends_no_other(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
        environment: Environment,
        person: User,
    ) -> None:
        run = _ended_run(container, project, project_session)
        _, document = _registered(session, container, project, run, DECISION)
        other = _stopped_work(session, container, project, environment, "conv-2")
        records = container.record_service()

        records.close_work(project, other.id, person, "close Renaming")
        records.answer(document, "D1", person, "Tunnel")

        (work,) = _continuations(session, project)
        assert session.get_one(models.Session, work.id).conversation_id == "conv-1"


class TestRecordServiceCloseOfARunWaitingOnItsDocuments:
    """The close for good of a work item done at its turn's end, the latest
    of its conversation, while a document of that conversation is open (DB
    345, 651)."""

    REASON = "Replaced by the refining that takes the hill in"

    def test_its_done_state_is_written_anew_by_its_closer(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
    ) -> None:
        """DB 346, 651: `done_at` the close's time, `cancelled`, by Pilot,
        its reason its note; its document stays open."""
        turned = datetime.now(UTC) - timedelta(hours=1)
        run = _ended_run(container, project, project_session, turned)
        decision, _ = _registered(session, container, project, run, DECISION)
        pilot = _agent(session)

        container.record_service().close_work(
            project, run.id, pilot, "close Refining", note=self.REASON
        )

        item = session.get_one(Item, run.id)
        assert item.done_at is not None
        assert item.done_at > turned
        assert _done(item) == (item.done_at, "cancelled", pilot.id)
        assert session.get_one(Work, run.id).done_note == self.REASON
        assert decision.done_at is None

    def test_its_document_closed_afterwards_continues_nothing(
        self,
        session: DbSession,
        container: ServiceContainer,
        engine_events: list[EngineEvent],
        project: Project,
        project_session: models.Session,
        person: User,
    ) -> None:
        """DB 348, 651: the close is its conversation's end; the document's
        close owes its write-back as any other."""
        run = _ended_run(container, project, project_session)
        decision, document = _registered(session, container, project, run, DECISION)
        records = container.record_service()
        records.close_work(project, run.id, person, "close Refining")

        with scoped_session(container):
            records.answer(document, "D1", person, "Tunnel")

        assert decision.done_cause_code == "answered"
        assert _owed_events(engine_events) == [WriteBackOwed(run.id)]
        assert _continuations(session, project) == []
        assert decision.consumed_at is None

    def test_it_places_no_debrief_notice_its_pass_places_it(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
        person: User,
    ) -> None:
        """DB 609, 651: the notice its turn's end owed is the pass's to place,
        before the close or after it, and the close places none."""
        run = _ended_run(container, project, project_session)
        _registered(session, container, project, run, DECISION)
        give_debrief(session, run)
        records = container.record_service()

        records.close_work(project, run.id, person, "close Refining")

        assert _notices(session, project) == []
        _pass_ends(session, container, project, run, datetime.now(UTC))
        [(_, carried)] = _notices(session, project)
        assert carried == {run.id}

    def test_one_its_conversation_has_gone_on_from_is_refused(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
        environment: Environment,
        person: User,
    ) -> None:
        run = _ended_run(container, project, project_session)
        _registered(session, container, project, run, DECISION)
        later = _stopped_work(session, container, project, environment, "conv-1")
        records = container.record_service()
        records.work_done(later.id, datetime.now(UTC))

        with pytest.raises(InvalidOperationException) as refused:
            records.close_work(project, run.id, person, "close Refining")

        assert refused.value.message == (
            "Cannot close Refining because its conversation has gone on"
        )
        assert _done(session.get_one(Item, run.id))[1:] == ("turn_ended", None)
