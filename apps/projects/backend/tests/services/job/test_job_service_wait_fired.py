"""A wait's run, placed by the batcher for its pending firings (F136.4; DB 195, 196; V06), and the
job a member's press of the offer of Pilot's note places (F168.7; DB 629, 630, 632), each with
its Retry (D078; DB 191, 278; V10)."""

import uuid
from datetime import UTC, datetime

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app import models
from app.engine.views import utc_time
from app.exceptions import InvalidOperationException
from app.models import Block, Item, PilotNote, Project, User, WaitFiring, Work
from app.models.reference import (
    SessionState,
    TransitionKind,
    TurnCause,
    UserKind,
    WorkTrigger,
)
from app.services.container import ServiceContainer
from app.services.session_scope import STORE_REPO
from app.services.session_start_service import SessionStartService
from app.services.supervisor import LoopHandle
from app.services.wait_service import ReportedTransition
from app.services.working_on import jobs_on
from tests.services.job.support import (
    AT,
    FOLDER,
    _ada,
    _brief,
    _ended,
    _item_done,
    _jobs,
    _read,
    _release,
    _retry,
    _Sent,
    _transition,
)
from tests.support.fake_sidecar import STORE_ENVIRONMENT_ID
from tests.support.pilot_notes import a_turn, noted

pytestmark = pytest.mark.usefixtures("store")


WAIT_TRANSITION = ReportedTransition(
    card="ANS-312", from_state="In Progress", to_state="Done", at=AT, by="pieter"
)


def _waited(
    db: DbSession, container: ServiceContainer, project: Project, person: User
) -> Item:
    """An open card wait of Pilot's own, fired once by ANS-312's
    transition."""
    chat = models.Session(
        project_id=project.id,
        kind_code="chat",
        cwd=STORE_REPO,
        token_hash=uuid.uuid4().hex,
        state_code=SessionState.RUNNING,
    )
    db.add(chat)
    db.flush()
    waits = container.wait_service()
    wait = waits.add_card_wait(
        project, chat, "Slice 058 completes", ["ANS-312"], ["Done"], None
    )
    assert waits.fire_transition(WAIT_TRANSITION) == 1
    return wait


def _taken_by(db: DbSession, wait: Item) -> list[uuid.UUID | None]:
    return list(
        db.scalars(
            select(WaitFiring.job_id)
            .where(WaitFiring.wait_id == wait.id)
            .order_by(WaitFiring.seq)
            .execution_options(populate_existing=True)
        )
    )


@pytest.mark.usefixtures("placing")
class TestWaitFired:
    """A wait's run, placed by the batcher for its pending firings, its
    trigger item the wait, through the gate and the queue (F136.4; DB 195,
    196; V06)."""

    def test_it_places_a_job_its_trigger_item_the_wait_titled_by_it(
        self,
        container: ServiceContainer,
        session: DbSession,
        starts: SessionStartService,
        opened: Project,
        person: User,
    ) -> None:
        wait = _waited(session, container, opened, person)

        work = _jobs(container, starts).wait_fired(opened, wait)

        line = session.get_one(Item, work.id)
        assert (line.seq, line.kind_code, line.title) == (
            wait.seq + 1,
            "work",
            'Checking "Slice 058 completes"',
        )
        assert (work.trigger_code, work.trigger_item_id) == (
            WorkTrigger.WAIT_FIRED,
            wait.id,
        )
        job = session.get_one(models.Session, work.id)
        assert (job.kind_code, job.cwd, job.state_code) == (
            "job",
            STORE_REPO,
            SessionState.STARTING,
        )
        assert _taken_by(session, wait) == [work.id]
        assert _brief(container, job).message == container.brief_service().job(
            opened, work, job.created_at, job.created_at
        )
        assert _brief(container, job).cause_code is TurnCause.WAIT_RUN

    def test_held_by_the_pause_it_takes_its_firings_at_the_release(
        self,
        container: ServiceContainer,
        session: DbSession,
        starts: SessionStartService,
        opened: Project,
        person: User,
    ) -> None:
        paused_at = datetime.now(UTC)
        _transition(session, opened, person, TransitionKind.PAUSED, paused_at)
        wait = _waited(session, container, opened, person)
        job = session.get_one(
            models.Session, _jobs(container, starts).wait_fired(opened, wait).id
        )
        assert (job.state_code, job.turns) == (SessionState.HELD, 0)
        assert _taken_by(session, wait) == [None]
        assert container.wait_service().fire_transition(WAIT_TRANSITION) == 1
        resumed_at = datetime.now(UTC)
        _transition(session, opened, person, TransitionKind.RESUMED, resumed_at)

        _release(starts)

        job = _read(session, job)
        assert job.state_code is SessionState.STARTING
        assert _taken_by(session, wait) == [job.id, job.id]
        assert f"Paused {utc_time(paused_at)} to {utc_time(resumed_at)}" in (
            _brief(container, job).message
        )


class TestWaitFiredRetry:
    """A Retry of a wait's failed or stopped run: fresh, briefed with the
    firings that run took, which stay its own, and those pending at its brief
    (D078; DB 191; V10)."""

    @pytest.mark.usefixtures("placing")
    def test_it_is_fresh_and_briefed_with_the_firings_the_run_took(
        self,
        container: ServiceContainer,
        session: DbSession,
        starts: SessionStartService,
        opened: Project,
        person: User,
    ) -> None:
        wait = _waited(session, container, opened, person)
        work = _jobs(container, starts).wait_fired(opened, wait)
        failed = _ended(session, container, session.get_one(models.Session, work.id))
        failed.conversation_id = "conversation-1"
        assert container.wait_service().fire_transition(WAIT_TRANSITION) == 1
        session.flush()

        retry = _retry(container, starts, failed)

        assert (retry.state_code, retry.conversation_id) == (
            SessionState.STARTING,
            None,
        )
        assert _taken_by(session, wait) == [failed.id, retry.id]
        message = _brief(container, retry).message
        assert message.startswith("/plan\n\n")
        assert message.count("ANS-312: In Progress → Done, by pieter") == 2

    @pytest.mark.usefixtures("placing")
    def test_after_a_later_run_ended_idle_it_is_fresh_with_the_firings_it_took(
        self,
        container: ServiceContainer,
        session: DbSession,
        starts: SessionStartService,
        opened: Project,
        person: User,
    ) -> None:
        """The later run's conversation is not the Retry's: its follow-up
        would carry none of the firings the retried run took."""
        wait = _waited(session, container, opened, person)
        jobs = _jobs(container, starts)
        failed = _ended(
            session,
            container,
            session.get_one(models.Session, jobs.wait_fired(opened, wait).id),
        )
        assert container.wait_service().fire_transition(WAIT_TRANSITION) == 1
        later = session.get_one(models.Session, jobs.wait_fired(opened, wait).id)
        later.state_code = SessionState.IDLE
        later.conversation_id = "conversation-2"
        later.turn_ended_at = datetime.now(UTC)
        container.record_service().work_done(later.id, datetime.now(UTC))
        session.flush()

        retry = _retry(container, starts, failed)

        assert (retry.state_code, retry.conversation_id) == (
            SessionState.STARTING,
            None,
        )
        assert _taken_by(session, wait) == [failed.id, later.id]
        message = _brief(container, retry).message
        assert message.startswith("/plan\n\n")
        assert message.count("ANS-312: In Progress → Done, by pieter") == 1

    @pytest.mark.usefixtures("placing")
    def test_a_run_of_a_wait_that_is_done_is_refused(
        self,
        container: ServiceContainer,
        session: DbSession,
        starts: SessionStartService,
        opened: Project,
        person: User,
    ) -> None:
        wait = _waited(session, container, opened, person)
        work = _jobs(container, starts).wait_fired(opened, wait)
        failed = _ended(session, container, session.get_one(models.Session, work.id))
        container.wait_service().close(
            opened,
            session.get_one(models.Wait, wait.id),
            session.scalars(select(User).where(User.kind_code == UserKind.AGENT)).one(),
            failed.id,
            "ANS-312 read Done at 09:40",
        )

        with pytest.raises(InvalidOperationException) as raised:
            _jobs(container, starts).retry(failed.id, _ada(container.db_session()))

        assert raised.value.message == (
            'Cannot retry Checking "Slice 058 completes" because the wait it'
            " follows is done"
        )

    @pytest.mark.usefixtures("placing")
    def test_a_run_is_refused_while_another_run_of_its_wait_is_in_flight(
        self,
        container: ServiceContainer,
        session: DbSession,
        starts: SessionStartService,
        opened: Project,
        person: User,
    ) -> None:
        """The batcher's rule: a wait has one run in flight. The wait's close
        then withdraws the one held before its brief."""
        wait = _waited(session, container, opened, person)
        jobs = _jobs(container, starts)
        failed = _ended(
            session,
            container,
            session.get_one(models.Session, jobs.wait_fired(opened, wait).id),
        )
        _item_done(session, container, opened, person)
        assert container.wait_service().fire_transition(WAIT_TRANSITION) == 1
        held = session.get_one(models.Session, jobs.wait_fired(opened, wait).id)
        assert (held.state_code, held.turns) == (SessionState.HELD, 0)

        with pytest.raises(InvalidOperationException) as raised:
            jobs.retry(failed.id, _ada(container.db_session()))

        assert raised.value.message == (
            'Cannot retry Checking "Slice 058 completes" because another run of'
            " the wait it follows is in flight"
        )
        container.wait_service().close(
            opened,
            session.get_one(models.Wait, wait.id),
            session.scalars(select(User).where(User.kind_code == UserKind.AGENT)).one(),
            failed.id,
            "ANS-312 read Done at 09:40",
        )
        assert held.state_code is SessionState.STOPPED
        assert session.get_one(Item, held.id).done_cause_code == "withdrawn"


OFFERED = """---
title: Put the key into OpenBao
---

## Store the key

Put the camp key into OpenBao before Friday.

```action id=A1
```
"""


def _offered(
    db: DbSession, container: ServiceContainer, project: Project
) -> tuple[models.Document, PilotNote]:
    """An action the project's chat added, with Pilot's note on it offering
    work."""
    chat = models.Session(
        project_id=project.id,
        kind_code="chat",
        cwd=STORE_REPO,
        token_hash=uuid.uuid4().hex,
        state_code=SessionState.RUNNING,
    )
    db.add(chat)
    db.flush()
    item = container.document_service().bear_item(
        project, "action", "Put the key into OpenBao", chat, OFFERED
    )
    note = noted(
        db,
        item,
        "A1",
        a_turn(db, chat),
        text="The key is in the camp's vault already.",
        offer="I can store the key in OpenBao myself.",
    )
    return db.get_one(models.Document, item.id), note


def _taken(
    container: ServiceContainer, document: models.Document, note: PilotNote, by: User
) -> models.Session:
    """`by`'s press of the note's offer; the job it placed."""
    work = container.record_service().take_offer(document, "A1", note.id, by)
    return container.db_session().get_one(models.Session, work.id)


@pytest.mark.usefixtures("placing")
class TestOfferTaken:
    """The job a member's press of the offer of Pilot's note places, at the
    taking's instant, naming the note and no trigger item; the action stays
    the person's (F168.7; DB 629, 630, 632)."""

    def test_the_press_places_a_job_naming_the_note(
        self,
        container: ServiceContainer,
        session: DbSession,
        opened: Project,
        person: User,
    ) -> None:
        document, note = _offered(session, container, opened)
        text = document.published_text
        item = session.get_one(Item, document.id)

        job = _taken(container, document, note, person)

        work = session.get_one(Work, job.id)
        line = session.get_one(Item, job.id)
        assert (
            work.trigger_code,
            work.trigger_note_id,
            work.trigger_item_id,
            work.repo,
        ) == (WorkTrigger.OFFER_TAKEN, note.id, None, None)
        assert (line.title, line.seq) == (
            "Starting the work offered on A1",
            item.seq + 1,
        )
        assert (job.kind_code, job.cwd) == ("job", STORE_REPO)
        assert (note.offer_taken_by_user_id, note.offer_taken_at) == (
            person.id,
            job.created_at,
        )
        assert (document.published_text, item.done_at) == (text, None)
        block = session.scalars(
            select(Block).where(Block.document_id == document.id)
        ).one()
        assert (block.answer, block.done_at) == (None, None)

    def test_going_at_once_it_is_briefed_under_plan(
        self,
        container: ServiceContainer,
        session: DbSession,
        opened: Project,
        person: User,
    ) -> None:
        document, note = _offered(session, container, opened)

        job = _taken(container, document, note, person)

        turn = _brief(container, job)
        assert job.state_code is SessionState.STARTING
        assert turn.message.startswith(
            "/plan\n\nPilot's brief · an offer of yours was taken"
        )
        assert turn.message == container.brief_service().job(
            opened, session.get_one(Work, job.id), job.created_at, turn.started_at
        )

    def test_it_starts_in_the_store_on_the_five_minute_prompt_cache(
        self,
        container: ServiceContainer,
        session: DbSession,
        starts: SessionStartService,
        fake: _Sent,
        opened: Project,
        person: User,
    ) -> None:
        fake.put_file(STORE_ENVIRONMENT_ID, f"{FOLDER}/plan.json", b"{}")
        document, note = _offered(session, container, opened)
        job = _taken(container, document, note, person)
        brief = _brief(container, job).message

        starts.run(job.id, LoopHandle(f"start:{job.id}"))

        job = _read(session, job)
        assert (job.environment_id, job.state_code) == (
            STORE_ENVIRONMENT_ID,
            SessionState.RUNNING,
        )
        (body,) = fake.create_bodies
        assert body["env"][:3] == [
            f"PILOT_PROJECT={FOLDER}",
            f"PILOT_SESSION={job.id}",
            "CLAUDE_CODE_PROMPT_CACHE_TTL=5m",
        ]
        assert fake.sent == [brief]

    def test_it_shows_on_the_notes_item_and_its_retry_after_it(
        self,
        container: ServiceContainer,
        session: DbSession,
        starts: SessionStartService,
        opened: Project,
        person: User,
    ) -> None:
        """No trigger item names it: it follows from its note's item, which
        shows it whatever its state, a Retry's job then (F59.1; DB 630)."""
        document, note = _offered(session, container, opened)
        job = _taken(container, document, note, person)
        assert jobs_on(session, [document.id]).shown == {document.id: job.id}
        failed = _ended(session, container, job)
        assert jobs_on(session, [document.id]).shown == {document.id: failed.id}

        retry = _retry(container, starts, failed)

        assert jobs_on(session, [document.id]).shown == {document.id: retry.id}


@pytest.mark.usefixtures("placing")
class TestOfferTakenRetry:
    """A Retry of an offer's failed or stopped job: a fresh job naming the
    same note, which no refusal of its own holds back, a taking being final
    (DB 278, 630)."""

    @pytest.mark.parametrize("state", [SessionState.FAILED, SessionState.STOPPED])
    def test_it_names_the_same_note(
        self,
        container: ServiceContainer,
        session: DbSession,
        starts: SessionStartService,
        opened: Project,
        person: User,
        state: SessionState,
    ) -> None:
        document, note = _offered(session, container, opened)
        ended = _ended(
            session, container, _taken(container, document, note, person), state
        )

        retry = _retry(container, starts, ended)

        work = session.get_one(Work, retry.id)
        assert (
            work.trigger_code,
            work.trigger_note_id,
            work.trigger_item_id,
        ) == (WorkTrigger.OFFER_TAKEN, note.id, None)
        assert session.get_one(Item, retry.id).title == (
            "Starting the work offered on A1"
        )
        assert session.get_one(Work, ended.id).retried_by_id == retry.id
        assert _brief(container, retry).message.startswith(
            "/plan\n\nPilot's brief · an offer of yours was taken"
        )

    def test_its_note_taken_off_since_refuses_it_nothing(
        self,
        container: ServiceContainer,
        session: DbSession,
        starts: SessionStartService,
        opened: Project,
        person: User,
    ) -> None:
        """The taking stands on the record whatever the note's place holds
        since: nothing of the offer's own refuses the Retry."""
        document, note = _offered(session, container, opened)
        failed = _ended(session, container, _taken(container, document, note, person))
        note.withdrawn_at = datetime.now(UTC)
        session.flush()

        retry = _retry(container, starts, failed)

        assert session.get_one(Work, retry.id).trigger_note_id == note.id
