"""What Pilot is working on (F28.9, F59.1, F94.5; DB 297 to 299): a Cancel on a document of a run that is the person's, the items `waiting()` leaves out, the works in flight, what Stop and take over stops, which of Pilot's jobs shows on an item, and the reading a read takes of its own."""

from collections.abc import Callable
from typing import Any

import pytest
from sqlalchemy import event, select

from app import models
from app.database import scoped_session
from app.engine.bus import EngineEvent, ProjectChanged
from app.models import Document, Item, ProjectMember, User
from app.models.reference import SessionState, WorkTrigger
from app.schemas.projects import ProjectStatus
from app.services.auth_service import AuthContext
from app.services.timeline_status import Badge
from app.services.working_on import (
    Cancel,
    Doing,
    JobsOn,
    TakenBack,
    cancels,
    flying,
    handed_back_in,
    holding_work,
    holds,
    run_documents,
)
from app.services.working_on_reading import PilotsWork, Reading
from app.utils.after_commit import clear_after_commit_callbacks
from tests.services.working_on.support import (
    CLAIMED,
    CLAIMED_AND_OPEN,
    QUESTION,
    REPORT,
)
from tests.support.working_on import AT, Camp


class TestACancel:
    """A Cancel on an open registered document of a run that is the
    person's (DB 297 to 299): offered while nothing of the run is in flight
    and it holds a Block of another document; once one of its documents is
    closed `cancelled`, the run holds nothing."""

    def _asking(
        self,
        camp: Camp,
        *,
        research: bool = False,
        conversation: str = "conversation-2",
    ) -> tuple[Item, models.Session, Item]:
        """A document whose one block a work item's run holds, a claimed
        action or a researched question, and the open question that run put
        to the person, its pass over."""
        writer = camp.worker()
        held = camp.registered(writer, QUESTION if research else CLAIMED)
        camp.ended(writer)
        camp.ended(camp.job_after(writer))
        doing = camp.worker(conversation=conversation)
        if research:
            camp.research(held, "Q1", doing)
        else:
            camp.claim(held, "A1", doing)
        asked = camp.registered(doing, QUESTION)
        return held, doing, asked

    def _waits(self, camp: Camp, doing: models.Session) -> None:
        camp.ended(doing)
        camp.ended(camp.job_after(doing))

    def _cancel(self, camp: Camp, document: Item, person: User) -> None:
        reading = cancels(Reading(camp.session), [document.id])[document.id]
        camp.container.record_service().cancel(
            camp.project,
            run_documents(camp.session, reading.run_id),
            person,
            "cancel the run",
        )

    def test_it_is_offered_on_each_document_of_a_run_that_waits_on_the_person(
        self, camp: Camp
    ) -> None:
        cut_over, doing, asked = self._asking(camp)
        report = camp.registered(doing, REPORT)
        self._waits(camp, doing)
        taken = (TakenBack(camp.block(cut_over, "A1").id, cut_over.id, False),)

        found = cancels(
            Reading(camp.session), [cut_over.id, asked.id, report.id, doing.id]
        )

        # The held document is Pilot's, and a work item no document.
        assert found == {
            asked.id: Cancel(doing.id, taken, False, False),
            report.id: Cancel(doing.id, taken, False, False),
        }
        assert found[asked.id].offered

    def test_a_cancel_ends_the_run_and_hands_the_claim_back(
        self, camp: Camp, person: User
    ) -> None:
        cut_over, doing, asked = self._asking(camp)
        report = camp.registered(doing, REPORT)
        self._waits(camp, doing)

        self._cancel(camp, asked, person)

        assert (asked.done_cause_code, report.done_cause_code) == (
            "cancelled",
            "cancelled",
        )
        assert camp.of(cut_over) is None
        assert holds(Reading(camp.session), [cut_over.id]).undone == {
            camp.block(cut_over, "A1").id
        }
        assert cancels(Reading(camp.session), [asked.id, report.id]) == {}
        assert handed_back_in(Reading(camp.session), doing.id) == [
            (
                cut_over.id,
                camp.session.get_one(Document, cut_over.id).path,
                "A1",
            )
        ]

    def test_a_close_for_good_ends_the_run_which_holds_nothing_and_offers_no_cancel(
        self, camp: Camp, person: User
    ) -> None:
        """DB 348, 349: the run's latest work item closed for good, the run
        holds no block, a claimed one the person's again, as after a Cancel;
        the document it put to them stays open, with no Cancel."""
        cut_over, doing, asked = self._asking(camp)
        camp.stopped(doing, by=person)

        camp.container.record_service().close_work(
            camp.project, doing.id, person, "close the run"
        )
        camp.session.flush()

        assert (camp.line(doing).done_cause_code, asked.done_at) == ("cancelled", None)
        assert camp.of(cut_over) is None
        assert camp.of(asked) is None
        assert holds(Reading(camp.session), [cut_over.id]).undone == {
            camp.block(cut_over, "A1").id
        }
        found = cancels(Reading(camp.session), [asked.id])
        assert found == {asked.id: Cancel(doing.id, (), False, False)}
        assert not found[asked.id].offered

    def test_a_close_of_the_run_waiting_on_its_documents_holds_through_its_job(
        self, camp: Camp, person: User
    ) -> None:
        """DB 348, 651: the run whose turn ended closed for good holds its
        claim through the job after its turn, the person's once that ends;
        the document it put to them stays open."""
        cut_over, doing, asked = self._asking(camp)
        camp.ended(doing)
        job = camp.job_after(doing)

        camp.container.record_service().close_work(
            camp.project, doing.id, person, "close the run"
        )
        camp.session.flush()

        claim = camp.block(cut_over, "A1").id
        assert camp.of(cut_over) == PilotsWork(Doing.DOING, doing.id, True, None)
        assert holds(Reading(camp.session), [cut_over.id]).held.keys() == {claim}

        camp.ended(job)

        assert (camp.line(doing).done_cause_code, asked.done_at) == ("cancelled", None)
        assert camp.of(cut_over) is None
        assert holds(Reading(camp.session), [cut_over.id]).undone == {claim}

    def test_a_close_of_the_run_waiting_on_its_documents_hands_the_claim_back(
        self, camp: Camp, person: User
    ) -> None:
        """DB 348: the job after its turn over, the run held its claim while
        it waited on the person; the close ends that hold."""
        cut_over, doing, _ = self._asking(camp)
        self._waits(camp, doing)
        claim = camp.block(cut_over, "A1").id
        assert holds(Reading(camp.session), [cut_over.id]).held.keys() == {claim}

        camp.container.record_service().close_work(
            camp.project, doing.id, person, "close the run"
        )
        camp.session.flush()

        assert camp.of(cut_over) is None
        assert holds(Reading(camp.session), [cut_over.id]).undone == {claim}

    def test_a_researched_block_whose_work_asked_first_is_open_again(
        self, camp: Camp, person: User
    ) -> None:
        pitch, doing, asked = self._asking(camp, research=True)
        self._waits(camp, doing)
        assert cancels(Reading(camp.session), [asked.id])[asked.id].takes_back == (
            TakenBack(camp.block(pitch, "Q1").id, pitch.id, True),
        )

        self._cancel(camp, asked, person)

        assert camp.of(pitch) is None
        assert holds(Reading(camp.session), [pitch.id]) == holds(
            Reading(camp.session), []
        )

    def test_it_is_not_offered_while_something_of_the_run_is_in_flight(
        self, camp: Camp
    ) -> None:
        _, doing, asked = self._asking(camp)
        other = camp.registered(doing, QUESTION)
        camp.ended(doing)
        pass_ = camp.job_after(doing)
        camp.ask_writer(pass_, other, "Q1")
        camp.ended(pass_)
        camp.clarification(pass_, doing)

        reading = cancels(Reading(camp.session), [asked.id, other.id])

        # The other is Pilot's while its writer is asked.
        assert reading.keys() == {asked.id}
        assert reading[asked.id].going_on
        assert not reading[asked.id].offered

    def test_it_is_not_offered_while_another_run_holds_a_block_of_the_runs(
        self, camp: Camp
    ) -> None:
        _, doing, asked = self._asking(camp)
        actions = camp.registered(doing, CLAIMED)
        self._waits(camp, doing)
        third = camp.worker(conversation="conversation-3")
        camp.claim(actions, "A1", third)

        reading = cancels(Reading(camp.session), [asked.id])[asked.id]

        assert (reading.going_on, reading.pilots_in_run) == (False, True)
        assert not reading.offered
        self._waits(camp, third)
        assert cancels(Reading(camp.session), [asked.id])[asked.id].offered

    def test_each_runs_cancel_reads_its_own_runs_blocks_alone(self, camp: Camp) -> None:
        # A timeline reads the Cancels of every document it shows at once.
        cut_over, doing, asked = self._asking(camp)
        self._waits(camp, doing)
        other_cut_over, busy, busy_asked = self._asking(
            camp, conversation="conversation-3"
        )
        clarified = camp.registered(busy, QUESTION)
        camp.ended(busy)
        pass_ = camp.job_after(busy)
        camp.ask_writer(pass_, clarified, "Q1")
        camp.ended(pass_)
        camp.clarification(pass_, busy)

        found = cancels(Reading(camp.session), [asked.id, busy_asked.id])

        assert found[asked.id] == Cancel(
            doing.id,
            (TakenBack(camp.block(cut_over, "A1").id, cut_over.id, False),),
            False,
            False,
        )
        assert found[asked.id].offered
        assert found[busy_asked.id].takes_back == (
            TakenBack(camp.block(other_cut_over, "A1").id, other_cut_over.id, False),
        )
        assert found[busy_asked.id].going_on

    def test_it_is_not_offered_on_a_document_of_a_run_that_holds_nothing(
        self, camp: Camp
    ) -> None:
        writer = camp.worker()
        pitch = camp.registered(writer, QUESTION)
        camp.ended(writer)
        camp.ended(camp.job_after(writer))

        reading = cancels(Reading(camp.session), [pitch.id])

        assert reading == {pitch.id: Cancel(writer.id, (), False, False)}
        assert not reading[pitch.id].offered

    def test_the_runs_documents_follow_its_conversation(
        self, camp: Camp, person: User
    ) -> None:
        _, doing, first = self._asking(camp)
        self._waits(camp, doing)
        camp.answered(first, "Q1", "The lake")
        continuation = camp.continuation(doing)
        second = camp.registered(continuation, QUESTION)
        third = camp.registered(continuation, REPORT)
        self._waits(camp, continuation)

        assert run_documents(camp.session, doing.id) == [second.id, third.id]
        assert run_documents(camp.session, continuation.id) == [second.id, third.id]
        assert (
            cancels(Reading(camp.session), [second.id])[second.id].run_id
            == continuation.id
        )


class TestWhatWaits:
    """`waiting()` leaves out every item that is Pilot's, so that the badge,
    the project's status and the project's notification follow it, live
    (F94.5, F1.4; DB 225)."""

    ADA = AuthContext(
        subject="subject-ada", email=None, name="Ada Example", roles={"editor"}
    )

    def _waits(
        self, camp: Camp, person: User
    ) -> tuple[Badge | None, ProjectStatus | None, bool]:
        """The badge, the project's status and whether Ada should see a
        notification of the project's."""
        badge = camp.container.timeline_service().badges(
            person, [camp.project.id], Reading(camp.session)
        )
        status = next(
            tab.status
            for tab in camp.container.project_service().tabs(self.ADA, archived=False)
            if tab.project.id == camp.project.id
        )
        membership = camp.session.scalars(
            select(ProjectMember).where(
                ProjectMember.project_id == camp.project.id,
                ProjectMember.user_id == person.id,
            )
        ).one()
        seen = camp.container.standing_notification_service().should_see(
            camp.project, [membership]
        )[membership.id]
        return badge.get(camp.project.id), status, seen != ()

    def test_a_document_under_its_pass_waits_once_the_pass_ends(
        self, camp: Camp, person: User, engine_events: list[EngineEvent]
    ) -> None:
        run = camp.worker()
        camp.registered(run, QUESTION)
        camp.ended(run)
        job = camp.job_after(run, SessionState.HELD)

        assert self._waits(camp, person) == (
            None,
            ProjectStatus.IDLE,
            False,
        )

        clear_after_commit_callbacks()
        with scoped_session(camp.container):
            camp.ended(job)

        assert ProjectChanged(camp.project.id) in engine_events
        assert self._waits(camp, person) == (
            Badge(1, False, 0),
            ProjectStatus.WAITING_ON_YOU,
            True,
        )

    def test_a_document_read_waits_on_no_one_until_its_runs_last_read_and_pass(
        self, camp: Camp, person: User
    ) -> None:
        run = camp.worker()
        first = camp.registered(run, read=False)
        second = camp.registered(run, read=False)
        camp.ended(run)
        documents = camp.container.document_service()
        documents.publish_read(
            camp.session.get_one(Document, first.id), QUESTION, run.id
        )
        idle = (None, ProjectStatus.IDLE, False)

        assert self._waits(camp, person) == idle

        documents.publish_read(
            camp.session.get_one(Document, second.id), REPORT, run.id
        )
        job = camp.job_after(run, SessionState.HELD)

        assert self._waits(camp, person) == idle

        camp.ended(job)

        assert self._waits(camp, person) == (
            Badge(2, False, 0),
            ProjectStatus.WAITING_ON_YOU,
            True,
        )

    def test_a_document_held_by_a_queued_work_item_waits_once_it_fails(
        self, camp: Camp, person: User
    ) -> None:
        writer = camp.worker()
        cut_over = camp.registered(writer, CLAIMED)
        camp.ended(writer)
        camp.ended(camp.job_after(writer))
        doing = camp.worker(SessionState.HELD)
        camp.claim(cut_over, "A1", doing)

        assert self._waits(camp, person) == (
            None,
            ProjectStatus.IDLE,
            False,
        )

        doing.state_code = SessionState.FAILED
        camp.session.flush()

        # The failed work item waits too (F125).
        assert self._waits(camp, person) == (
            Badge(2, False, 0),
            ProjectStatus.WAITING_ON_YOU,
            True,
        )


class TestFlying:
    def test_it_finds_the_works_in_flight_among_those_named(
        self, camp: Camp, person: User
    ) -> None:
        running = camp.worker()
        owed = camp.worker()
        camp.stopped(owed, by=camp.pilot())
        owed.nudge_owed_at = AT
        stopped = camp.worker()
        camp.stopped(stopped, by=person)
        done = camp.worker()
        camp.ended(done)

        assert flying(camp.session, [running.id, owed.id, stopped.id, done.id]) == {
            running.id,
            owed.id,
        }


class TestHoldingWork:
    """What Stop and take over stops on a document that is Pilot's (F28.9)."""

    def test_the_pass_over_it_a_retry_included(self, camp: Camp) -> None:
        run = camp.worker()
        pitch = camp.registered(run, QUESTION)
        camp.ended(run)
        job = camp.job_after(run)
        job.state_code = SessionState.FAILED
        retry = camp.retried(job, SessionState.HELD)

        assert holding_work(Reading(camp.session), pitch.id) == [retry.id]

    def test_the_clarification_run_asking_its_writer_then_the_job_after_its_reply(
        self, camp: Camp
    ) -> None:
        run = camp.worker(conversation="conversation-1")
        pitch = camp.registered(run, QUESTION)
        camp.ended(run)
        pass_ = camp.job_after(run)
        camp.ask_writer(pass_, pitch, "Q1")
        camp.ended(pass_)
        clarifying = camp.clarification(pass_, run)

        assert holding_work(Reading(camp.session), pitch.id) == [clarifying.id]

        camp.ended(clarifying)
        after = camp.job_after(clarifying)

        assert holding_work(Reading(camp.session), pitch.id) == [after.id]

    def test_what_of_the_run_holding_every_open_block_is_in_flight(
        self, camp: Camp
    ) -> None:
        writer = camp.worker()
        cut_over = camp.registered(writer, CLAIMED)
        camp.ended(writer)
        camp.ended(camp.job_after(writer))
        doing = camp.worker(conversation="conversation-2")
        camp.claim(cut_over, "A1", doing)

        assert holding_work(Reading(camp.session), cut_over.id) == [doing.id]

        camp.ended(doing)
        job = camp.job_after(doing)

        assert holding_work(Reading(camp.session), cut_over.id) == [job.id]

    def test_none_while_the_holding_run_waits_on_the_person(self, camp: Camp) -> None:
        writer = camp.worker()
        cut_over = camp.registered(writer, CLAIMED)
        camp.ended(writer)
        camp.ended(camp.job_after(writer))
        doing = camp.worker(conversation="conversation-2")
        camp.claim(cut_over, "A1", doing)
        camp.registered(doing, QUESTION)
        camp.ended(doing)
        camp.ended(camp.job_after(doing))

        assert camp.of(cut_over) is not None
        assert holding_work(Reading(camp.session), cut_over.id) == []

    def test_none_for_a_held_block_beside_an_open_one(self, camp: Camp) -> None:
        writer = camp.worker()
        cut_over = camp.registered(writer, CLAIMED_AND_OPEN)
        camp.ended(writer)
        camp.ended(camp.job_after(writer))
        camp.claim(cut_over, "A1", camp.worker(conversation="conversation-2"))

        assert holding_work(Reading(camp.session), cut_over.id) == []

    def test_none_while_it_awaits_its_read(self, camp: Camp) -> None:
        run = camp.worker()
        pitch = camp.registered(run, read=False)
        camp.ended(run)

        assert holding_work(Reading(camp.session), pitch.id) == []


class TestJobsOn:
    """Which of Pilot's jobs shows on an item, whatever its state, and the
    job after a worker's run's turn (F59.1)."""

    @pytest.mark.parametrize("ending", ["queued", "running", "ended", "failed"])
    def test_a_pass_shows_on_every_document_its_run_registered_not_on_the_run(
        self, camp: Camp, ending: str
    ) -> None:
        run = camp.worker()
        survey, pitch = camp.registered(run, REPORT), camp.registered(run, QUESTION)
        camp.ended(run)
        job = camp.job_after(run, SessionState.HELD)

        if ending == "running":
            job.state_code = SessionState.RUNNING
        elif ending == "ended":
            camp.ended(job)
        elif ending == "failed":
            job.state_code = SessionState.FAILED
        camp.session.flush()

        assert camp.jobs(camp.line(run), survey, pitch, camp.line(job)) == JobsOn(
            {survey.id: job.id, pitch.id: job.id}, {run.id: job.id}
        )

    def test_the_job_after_a_turn_that_registered_nothing_shows_on_the_run(
        self, camp: Camp
    ) -> None:
        run = camp.worker()
        camp.ended(run)
        job = camp.job_after(run)

        assert camp.jobs(camp.line(run)) == JobsOn({run.id: job.id}, {run.id: job.id})

    def test_a_pass_shows_on_a_document_read_alone(self, camp: Camp) -> None:
        run = camp.worker()
        pitch = camp.registered(run, QUESTION)
        camp.ended(run)
        job = camp.job_after(run)

        assert camp.jobs(pitch) == JobsOn({pitch.id: job.id}, {})

    def test_a_retry_stands_on_the_same_items_the_latest_showing(
        self, camp: Camp, person: User
    ) -> None:
        writer = camp.worker()
        pitch = camp.registered(writer, QUESTION)
        camp.ended(writer)
        failed = camp.job_after(writer, SessionState.FAILED)
        quiet = camp.worker()
        camp.ended(quiet)
        stopped = camp.job_after(quiet)
        camp.stopped(stopped, by=person)

        pitch_retry = camp.retried(failed, SessionState.HELD)
        quiet_retry = camp.retried(stopped, SessionState.HELD)

        assert camp.jobs(camp.line(writer), pitch, camp.line(quiet)) == JobsOn(
            {pitch.id: pitch_retry.id, quiet.id: quiet_retry.id},
            {writer.id: pitch_retry.id, quiet.id: quiet_retry.id},
        )

    def test_the_pass_after_the_writers_reply_shows_on_the_documents_it_pre_rules(
        self, camp: Camp
    ) -> None:
        run = camp.worker(conversation="conversation-1")
        pitch, survey = camp.registered(run, QUESTION), camp.registered(run, REPORT)
        camp.ended(run)
        pass_ = camp.job_after(run)
        camp.ask_writer(pass_, pitch, "Q1")
        camp.ended(pass_)
        asking = camp.clarification(pass_, run)
        lines = (camp.line(run), pitch, survey, camp.line(asking))

        assert camp.jobs(*lines) == JobsOn(
            {pitch.id: pass_.id, survey.id: pass_.id}, {run.id: pass_.id}
        )

        camp.ended(asking)
        after = camp.job_after(asking)

        assert camp.jobs(*lines) == JobsOn(
            {pitch.id: after.id, survey.id: pass_.id},
            {run.id: pass_.id, asking.id: after.id},
        )

    def test_the_job_after_a_close_shows_on_the_item_closed_a_withdrawn_one_nowhere(
        self, camp: Camp
    ) -> None:
        notice = camp.registered(camp.worker(), REPORT)
        first = camp.job_on(notice, WorkTrigger.ITEM_DONE, SessionState.HELD)

        assert camp.jobs(notice) == JobsOn({notice.id: first.id}, {})

        camp.container.job_service().withdraw(first, AT)

        assert camp.jobs(notice) == JobsOn({}, {})

    def test_a_wait_shows_its_latest_run_a_withdrawn_one_never(
        self, camp: Camp
    ) -> None:
        wait = camp.wait(camp.worker())
        first = camp.job_on(wait, WorkTrigger.WAIT_FIRED)
        camp.ended(first)
        second = camp.job_on(wait, WorkTrigger.WAIT_FIRED, SessionState.HELD)

        assert camp.jobs(wait) == JobsOn({wait.id: second.id}, {})

        camp.container.job_service().withdraw(second, AT)

        assert camp.jobs(wait) == JobsOn({wait.id: first.id}, {})

    def test_the_setup_shows_on_no_item(self, camp: Camp) -> None:
        setup = camp.job_on(None, WorkTrigger.SETUP, SessionState.IDLE)
        opening = camp.session.scalars(
            select(Item).where(Item.project_id == camp.project.id, Item.seq == 1)
        ).one()

        assert camp.jobs(opening, camp.line(setup)) == JobsOn({}, {})

    def test_a_run_that_continues_a_conversation_is_no_job_on_what_released_it(
        self, camp: Camp
    ) -> None:
        # A run that continues a conversation after Done names the item whose
        # close released it (DB decision 44), and is a worker's run.
        run = camp.worker(SessionState.IDLE, conversation="conversation-1")
        pitch = camp.registered(run, QUESTION)
        camp.ended(run)
        pass_ = camp.job_after(run)
        camp.ended(pass_)
        continuing = camp.worker(conversation="conversation-1")
        camp.session.get_one(models.Work, continuing.id).trigger_item_id = pitch.id
        camp.session.flush()

        assert camp.jobs(pitch, camp.line(continuing)) == JobsOn(
            {pitch.id: pass_.id}, {}
        )


class TestReading:
    """A read takes a reading of its own, which reads every hold from the
    rows once, however much of what Pilot is working on the read shows (DB
    decision 71)."""

    ADA = AuthContext(
        subject="subject-ada", email=None, name="Ada Example", roles={"editor"}
    )

    def _holds_read(self, camp: Camp, read: Callable[[], object]) -> int:
        """How often `read` sends the holds query, the statement that
        carries its own length's bound."""
        sent: list[str] = []

        def count(
            _conn: Any,
            _cursor: Any,
            statement: str,
            _parameters: Any,
            context: Any,
            _many: bool,
        ) -> None:
            if "max_statement_length" in context.execution_options:
                sent.append(statement)

        connection = camp.session.connection()
        event.listen(connection, "before_cursor_execute", count)
        try:
            read()
        finally:
            event.remove(connection, "before_cursor_execute", count)
        return len(sent)

    def test_the_timeline_and_the_project_list_read_the_holds_once_each(
        self, camp: Camp
    ) -> None:
        writer = camp.worker()
        held = camp.registered(writer, CLAIMED)
        camp.ended(writer)
        camp.ended(camp.job_after(writer))
        doing = camp.worker(conversation="conversation-2")
        camp.claim(held, "A1", doing)
        asked = camp.registered(doing, QUESTION)
        camp.ended(doing)
        camp.ended(camp.job_after(doing))
        shown: dict[Any, Any] = {}

        def timeline() -> None:
            for item in (
                camp.container.timeline_service().timeline(camp.project.id).items
            ):
                shown[item.id] = item

        assert self._holds_read(camp, timeline) == 1
        assert shown[held.id].pilots_work.doing is Doing.WAITING_ON_ANSWER
        assert shown[asked.id].cancel is not None
        assert (
            self._holds_read(
                camp,
                lambda: camp.container.project_service().tabs(self.ADA, archived=False),
            )
            == 1
        )
