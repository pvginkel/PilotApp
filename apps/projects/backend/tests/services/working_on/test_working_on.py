"""What Pilot is working on (F13.7, F21.6, F52.3, F94.5; DB 294 to 296, held
through the run): a registered document Pilot's while its read is awaited,
while its pass or its clarification is in flight, or while every open block
is held, and the person's otherwise; a block held through its run until the
run is done with it, and handed back at once while something of the run
stands failed or stopped."""

import pytest
from sqlalchemy import select

from app import models
from app.models import Document, Item, StoreUpdate, Turn, User
from app.models.reference import SessionState, StoreUpdateAct
from app.services.working_on import Doing, handed_back_in, holds
from app.services.working_on_reading import PilotsWork, Reading
from tests.services.working_on.support import (
    CLAIMED,
    CLAIMED_AND_OPEN,
    QUESTION,
    REPORT,
)
from tests.support.working_on import AT, Camp

_RUNNING_STATES = (SessionState.HELD, SessionState.STARTING, SessionState.RUNNING)


class TestAwaitingItsRead:
    def test_a_registered_document_awaiting_its_read_is_pilots_linking_its_run(
        self, camp: Camp
    ) -> None:
        run = camp.worker()
        awaiting = camp.registered(run, read=False)

        assert camp.of(awaiting) == PilotsWork(Doing.AWAITING_RUN, run.id, False, None)

    def test_once_read_with_nothing_of_pilots_in_flight_it_is_the_persons(
        self, camp: Camp
    ) -> None:
        run = camp.worker()
        read = camp.registered(run, QUESTION)
        failed = camp.registered(run, read=False)
        camp.container.document_service().fail_read(
            camp.session.get_one(Document, failed.id)
        )

        assert camp.reading(read, failed) == {}

    def test_a_read_document_is_pilots_while_another_of_its_run_awaits_its_read(
        self, camp: Camp
    ) -> None:
        run = camp.worker()
        first = camp.registered(run, read=False)
        second = camp.registered(run, read=False)
        camp.ended(run)
        camp.container.document_service().publish_read(
            camp.session.get_one(Document, first.id), QUESTION, run.id
        )

        awaiting = PilotsWork(Doing.AWAITING_RUN, run.id, False, None)
        assert camp.reading(first, second) == {first.id: awaiting, second.id: awaiting}

    def test_a_stopped_work_item_whose_document_awaits_its_read_is_the_persons(
        self, camp: Camp
    ) -> None:
        run = camp.worker()
        awaiting = camp.registered(run, read=False)
        camp.stopped(run, by=camp.pilot())

        assert camp.reading(camp.session.get_one(Item, run.id), awaiting) == {
            awaiting.id: PilotsWork(Doing.AWAITING_RUN, run.id, False, None)
        }


class TestThePass:
    @pytest.mark.parametrize(
        ("state", "pulse"),
        [
            (SessionState.HELD, True),
            (SessionState.STARTING, True),
            (SessionState.RUNNING, True),
            (SessionState.IDLE, False),
        ],
    )
    def test_a_pass_in_flight_makes_every_document_its_run_registered_pilots(
        self, camp: Camp, state: SessionState, pulse: bool
    ) -> None:
        run = camp.worker()
        survey, pitch = camp.registered(run, REPORT), camp.registered(run, QUESTION)
        camp.ended(run)
        job = camp.job_after(run, state)

        assert camp.reading(survey, pitch) == {
            survey.id: PilotsWork(Doing.PRE_RULING, job.id, pulse, None),
            pitch.id: PilotsWork(Doing.PRE_RULING, job.id, pulse, None),
        }

    def test_a_pass_in_flight_leaves_the_work_item_whose_turn_it_follows_alone(
        self, camp: Camp
    ) -> None:
        # Its own Session created the work item's Item, as it registered the
        # documents: the pass is over the documents alone.
        run = camp.worker(SessionState.IDLE)
        survey = camp.registered(run, REPORT)
        job = camp.job_after(run)

        assert camp.reading(camp.session.get_one(Item, run.id), survey) == {
            survey.id: PilotsWork(Doing.PRE_RULING, job.id, True, None),
        }

    def test_a_pass_owed_its_nudge_is_in_flight_without_a_pulse(
        self, camp: Camp
    ) -> None:
        run = camp.worker()
        pitch = camp.registered(run, QUESTION)
        camp.ended(run)
        job = camp.job_after(run)
        camp.stopped(job, by=camp.pilot())
        job.nudge_owed_at = AT
        camp.session.flush()

        assert camp.of(pitch) == PilotsWork(Doing.PRE_RULING, job.id, False, None)

    def test_a_pass_the_store_update_stopped_is_in_flight_until_its_lift(
        self, camp: Camp
    ) -> None:
        run = camp.worker()
        pitch = camp.registered(run, QUESTION)
        camp.ended(run)
        job = camp.job_after(run)
        update = StoreUpdate(act_code=StoreUpdateAct.RESET, made_at=AT)
        camp.session.add(update)
        camp.stopped(job, by=camp.pilot())

        assert camp.of(pitch) == PilotsWork(Doing.PRE_RULING, job.id, False, None)

        update.lifted_at = AT
        camp.session.flush()

        assert camp.of(pitch) is None

    @pytest.mark.parametrize("ending", ["failed", "stopped", "ended"])
    def test_a_pass_that_fails_is_stopped_or_ends_hands_its_documents_over(
        self, camp: Camp, person: User, ending: str
    ) -> None:
        run = camp.worker()
        pitch = camp.registered(run, QUESTION)
        camp.ended(run)
        job = camp.job_after(run)

        if ending == "failed":
            job.state_code = SessionState.FAILED
        elif ending == "stopped":
            camp.stopped(job, by=person)
        else:
            camp.ended(job)
        camp.session.flush()

        assert camp.of(pitch) is None

    def test_a_retry_of_a_failed_pass_makes_its_documents_pilots_again(
        self, camp: Camp
    ) -> None:
        run = camp.worker()
        pitch = camp.registered(run, QUESTION)
        camp.ended(run)
        job = camp.job_after(run, SessionState.FAILED)
        assert camp.of(pitch) is None

        retry = camp.retried(job, SessionState.HELD)

        assert camp.of(pitch) == PilotsWork(Doing.PRE_RULING, retry.id, True, None)


class TestTheClarification:
    def test_the_clarification_run_asking_its_writer_makes_the_asked_document_pilots(
        self, camp: Camp
    ) -> None:
        run = camp.worker(conversation="conversation-1")
        pitch, survey = camp.registered(run, QUESTION), camp.registered(run, REPORT)
        camp.ended(run)
        job = camp.job_after(run)
        camp.ask_writer(job, pitch, "Q1")
        camp.ended(job)
        asking = camp.clarification(job, run, SessionState.HELD)

        assert camp.reading(pitch, survey) == {
            pitch.id: PilotsWork(Doing.ASKING_WRITER, None, True, None)
        }

        camp.ended(asking)
        after = camp.job_after(asking)

        assert camp.reading(pitch, survey) == {
            pitch.id: PilotsWork(Doing.PRE_RULING, after.id, True, None)
        }

        camp.ended(after)

        assert camp.reading(pitch, survey) == {}

    def test_a_clarification_run_that_fails_hands_the_document_over(
        self, camp: Camp
    ) -> None:
        run = camp.worker(conversation="conversation-1")
        pitch = camp.registered(run, QUESTION)
        camp.ended(run)
        job = camp.job_after(run)
        camp.ask_writer(job, pitch, "Q1")
        camp.ended(job)
        camp.clarification(job, run, SessionState.FAILED)

        assert camp.of(pitch) is None


class TestAClaimHeldThroughItsRun:
    """A claimed action held through the run doing it (slice 036's rulings
    on 262 and 295), and the run done with it once a turn that asked the
    person nothing has had its job."""

    def _claimed(
        self, camp: Camp, conversation: str = "conversation-2"
    ) -> tuple[Item, models.Session]:
        writer = camp.worker()
        cut_over = camp.registered(writer, CLAIMED)
        camp.ended(writer)
        camp.ended(camp.job_after(writer))
        doing = camp.worker(SessionState.HELD, conversation=conversation)
        camp.claim(cut_over, "A1", doing)
        return cut_over, doing

    def test_its_work_item_queued_running_and_its_job_hold_it(self, camp: Camp) -> None:
        cut_over, doing = self._claimed(camp)
        assert camp.of(cut_over) == PilotsWork(Doing.DOING, doing.id, True, None)

        doing.state_code = SessionState.RUNNING
        camp.registered(doing, REPORT, read=False)
        camp.session.flush()
        assert camp.of(cut_over) == PilotsWork(Doing.DOING, doing.id, True, None)

        camp.ended(doing)
        # Its turn ended, its document awaiting its read: inside the hold.
        assert camp.of(cut_over) == PilotsWork(Doing.DOING, doing.id, False, None)

        report = camp.session.scalars(
            select(Item).where(
                Item.created_by_session_id == doing.id, Item.id != doing.id
            )
        ).one()
        camp.container.document_service().publish_read(
            camp.session.get_one(Document, report.id), REPORT, doing.id
        )
        job = camp.job_after(doing, SessionState.HELD)
        assert camp.of(cut_over) == PilotsWork(Doing.DOING, doing.id, True, None)
        assert holds(Reading(camp.session), [cut_over.id]).held.keys() == {
            camp.block(cut_over, "A1").id
        }

        camp.ended(job)

        assert camp.of(cut_over) is None
        assert holds(Reading(camp.session), [cut_over.id]).undone == {
            camp.block(cut_over, "A1").id
        }

    def test_a_question_the_run_puts_to_the_person_holds_it_until_the_continuations_job_ends(
        self, camp: Camp
    ) -> None:
        cut_over, doing = self._claimed(camp)
        doing.state_code = SessionState.RUNNING
        question = camp.registered(doing, QUESTION)
        camp.ended(doing)
        camp.ended(camp.job_after(doing))

        assert camp.reading(cut_over, question) == {
            cut_over.id: PilotsWork(
                Doing.WAITING_ON_ANSWER, doing.id, False, question.id
            )
        }

        camp.answered(question, "Q1", "The lake")
        continuation = camp.continuation(doing)
        continuation.state_code = SessionState.RUNNING
        camp.session.flush()

        assert camp.of(cut_over) == PilotsWork(Doing.DOING, doing.id, True, None)

        camp.ended(continuation)
        job = camp.job_after(continuation)
        assert camp.of(cut_over) == PilotsWork(Doing.DOING, doing.id, True, None)

        camp.ended(job)

        assert camp.of(cut_over) is None
        assert holds(Reading(camp.session), [cut_over.id]).undone == {
            camp.block(cut_over, "A1").id
        }

    def test_a_clarification_runs_turn_never_makes_the_run_done(
        self, camp: Camp
    ) -> None:
        cut_over, doing = self._claimed(camp)
        doing.state_code = SessionState.RUNNING
        question = camp.registered(doing, QUESTION)
        camp.ended(doing)
        job = camp.job_after(doing)
        camp.ask_writer(job, question, "Q1")
        camp.ended(job)
        asking = camp.clarification(job, doing)
        camp.ended(asking)
        camp.ended(camp.job_after(asking))

        assert camp.of(cut_over) == PilotsWork(
            Doing.WAITING_ON_ANSWER, doing.id, False, question.id
        )

    @pytest.mark.parametrize("down", ["failed", "stopped"])
    def test_its_work_item_failed_or_stopped_hands_it_back_until_a_resume(
        self, camp: Camp, person: User, down: str
    ) -> None:
        cut_over, doing = self._claimed(camp)
        if down == "failed":
            doing.state_code = SessionState.FAILED
        else:
            camp.stopped(doing, by=person)
        camp.session.flush()

        assert camp.of(cut_over) is None
        assert holds(Reading(camp.session), [cut_over.id]).undone == {
            camp.block(cut_over, "A1").id
        }

        doing.state_code = SessionState.RUNNING
        camp.session.flush()

        assert camp.of(cut_over) == PilotsWork(Doing.DOING, doing.id, True, None)

    def test_a_hard_stop_owed_its_nudge_keeps_it_held(self, camp: Camp) -> None:
        cut_over, doing = self._claimed(camp)
        camp.stopped(doing, by=camp.pilot())
        doing.nudge_owed_at = AT
        camp.session.flush()

        assert camp.of(cut_over) == PilotsWork(Doing.DOING, doing.id, False, None)

    def test_the_job_after_its_turn_failed_hands_it_back_for_the_rest_of_the_run_until_retried(
        self, camp: Camp
    ) -> None:
        cut_over, doing = self._claimed(camp)
        doing.state_code = SessionState.RUNNING
        question = camp.registered(doing, QUESTION)
        camp.ended(doing)
        job = camp.job_after(doing, SessionState.FAILED)
        assert camp.of(cut_over) is None

        camp.answered(question, "Q1", "The lake")
        continuation = camp.continuation(doing)

        assert camp.of(cut_over) is None
        path = camp.session.get_one(Document, cut_over.id).path
        assert handed_back_in(Reading(camp.session), continuation.id) == [
            (cut_over.id, path, "A1")
        ]
        first = camp.session.scalars(
            select(Turn.message).where(Turn.session_id == continuation.id)
        ).one()
        assert first.splitlines()[-1] == (
            f"Handed back to the operator, so leave these to them: A1 of {path}"
            f" ({cut_over.id})."
        )

        camp.retried(job)

        assert camp.of(cut_over) == PilotsWork(Doing.DOING, doing.id, True, None)
        assert handed_back_in(Reading(camp.session), continuation.id) == []

    def test_a_continuation_is_handed_back_its_own_runs_blocks_alone(
        self, camp: Camp
    ) -> None:
        cut_over, doing = self._claimed(camp)
        other_cut_over, other = self._claimed(camp, conversation="conversation-3")
        other.state_code = SessionState.FAILED
        doing.state_code = SessionState.RUNNING
        question = camp.registered(doing, QUESTION)
        camp.ended(doing)
        camp.job_after(doing, SessionState.FAILED)
        assert camp.of(other_cut_over) is None

        camp.answered(question, "Q1", "The lake")
        continuation = camp.continuation(doing)

        path = camp.session.get_one(Document, cut_over.id).path
        assert handed_back_in(Reading(camp.session), continuation.id) == [
            (cut_over.id, path, "A1")
        ]
        first = camp.session.scalars(
            select(Turn.message).where(Turn.session_id == continuation.id)
        ).one()
        assert first.splitlines()[-1] == (
            f"Handed back to the operator, so leave these to them: A1 of {path}"
            f" ({cut_over.id})."
        )

    def test_a_later_naming_stands(self, camp: Camp) -> None:
        cut_over, doing = self._claimed(camp)
        doing.state_code = SessionState.FAILED
        again = camp.worker(conversation="conversation-3")
        camp.claim(cut_over, "A1", again)

        assert camp.of(cut_over) == PilotsWork(Doing.DOING, again.id, True, None)

    def test_a_document_with_an_open_block_besides_is_the_persons_its_claim_held(
        self, camp: Camp
    ) -> None:
        writer = camp.worker()
        cut_over = camp.registered(writer, CLAIMED_AND_OPEN)
        camp.ended(writer)
        camp.ended(camp.job_after(writer))
        doing = camp.worker()
        camp.claim(cut_over, "A1", doing)

        assert camp.of(cut_over) is None
        reading = holds(Reading(camp.session), [cut_over.id])
        assert reading.held == {
            camp.block(cut_over, "A1").id: reading.held[camp.block(cut_over, "A1").id]
        }
        assert reading.held[camp.block(cut_over, "A1").id].work_id == doing.id

    def test_a_claim_no_work_item_is_named_for_is_the_persons(self, camp: Camp) -> None:
        writer = camp.worker()
        cut_over = camp.registered(writer, CLAIMED)
        camp.ended(writer)
        camp.ended(camp.job_after(writer))

        assert camp.of(cut_over) is None
        assert holds(Reading(camp.session), [cut_over.id]) == holds(
            Reading(camp.session), []
        )


class TestAResearch:
    def _researched(self, camp: Camp) -> tuple[Item, models.Session]:
        writer = camp.worker()
        pitch = camp.registered(writer, QUESTION)
        camp.ended(writer)
        camp.ended(camp.job_after(writer))
        checking = camp.worker(conversation="conversation-2")
        camp.research(pitch, "Q1", checking)
        return pitch, checking

    def test_its_run_holds_the_block_until_the_pass_after_its_answer_ends(
        self, camp: Camp
    ) -> None:
        pitch, checking = self._researched(camp)
        assert camp.of(pitch) == PilotsWork(Doing.RESEARCHING, checking.id, True, None)

        answer = camp.registered(checking, REPORT)
        camp.ended(checking)
        job = camp.job_after(checking)
        assert camp.reading(pitch, answer) == {
            pitch.id: PilotsWork(Doing.RESEARCHING, checking.id, True, None),
            answer.id: PilotsWork(Doing.PRE_RULING, job.id, True, None),
        }

        camp.ended(job)

        assert camp.reading(pitch, answer) == {}
        assert holds(Reading(camp.session), [pitch.id]) == holds(
            Reading(camp.session), []
        )

    def test_one_that_asks_the_person_first_holds_it_until_answered(
        self, camp: Camp
    ) -> None:
        pitch, checking = self._researched(camp)
        asked = camp.registered(checking, QUESTION)
        camp.ended(checking)
        camp.ended(camp.job_after(checking))

        assert camp.of(pitch) == PilotsWork(
            Doing.WAITING_ON_ANSWER, checking.id, False, asked.id
        )

    def test_a_researched_block_answered_is_no_longer_held(self, camp: Camp) -> None:
        pitch, _ = self._researched(camp)
        camp.container.record_service().answer(
            camp.session.get_one(Document, pitch.id),
            "Q1",
            camp.session.scalars(select(User).where(User.handle == "ada")).one(),
            "The lake",
        )

        assert holds(Reading(camp.session), [pitch.id]) == holds(
            Reading(camp.session), []
        )


class TestTheDocumentItWaitsOn:
    """While a run holding a Block waits on the person, the document it
    waits on (`asked_in`): the first open document of the run that is theirs
    with no Block held, so that in an overlap of two runs, the other holding
    a Block of an earlier one, it is one they can answer; else the run's
    first."""

    def _overlapping(
        self, camp: Camp, *texts: str
    ) -> tuple[Item, models.Session, list[Item], models.Session]:
        """A claimed action whose run registered `texts` and waits on the
        person, and another run, running, that claims the action A1 of the
        first of them."""
        writer = camp.worker()
        cut_over = camp.registered(writer, CLAIMED)
        camp.ended(writer)
        camp.ended(camp.job_after(writer))
        doing = camp.worker(conversation="conversation-2")
        camp.claim(cut_over, "A1", doing)
        registered = [camp.registered(doing, text) for text in texts]
        camp.ended(doing)
        camp.ended(camp.job_after(doing))
        other = camp.worker(conversation="conversation-3")
        camp.claim(registered[0], "A1", other)
        return cut_over, doing, registered, other

    @pytest.mark.parametrize(
        "first",
        [CLAIMED, CLAIMED_AND_OPEN],
        ids=["the-first-pilots", "the-first-with-a-block-held"],
    )
    def test_another_runs_hold_on_its_first_document_points_at_the_next(
        self, camp: Camp, first: str
    ) -> None:
        cut_over, doing, (actions, asked), other = self._overlapping(
            camp, first, QUESTION
        )

        assert camp.reading(cut_over, actions, asked) == {
            cut_over.id: PilotsWork(Doing.WAITING_ON_ANSWER, doing.id, False, asked.id),
            **(
                {actions.id: PilotsWork(Doing.DOING, other.id, True, None)}
                if first == CLAIMED
                else {}
            ),
        }
        assert (
            holds(Reading(camp.session), [cut_over.id])
            .held[camp.block(cut_over, "A1").id]
            .asked_in
            == asked.id
        )

        camp.ended(other)
        camp.ended(camp.job_after(other))

        # The other run done with its Block, the first is the person's again.
        assert camp.of(cut_over) == PilotsWork(
            Doing.WAITING_ON_ANSWER, doing.id, False, actions.id
        )

    def test_with_none_the_person_can_answer_it_points_at_the_runs_first(
        self, camp: Camp
    ) -> None:
        cut_over, doing, (actions, second), _ = self._overlapping(
            camp, CLAIMED_AND_OPEN, CLAIMED
        )
        camp.claim(second, "A1", camp.worker(conversation="conversation-4"))

        assert camp.of(cut_over) == PilotsWork(
            Doing.WAITING_ON_ANSWER, doing.id, False, actions.id
        )
