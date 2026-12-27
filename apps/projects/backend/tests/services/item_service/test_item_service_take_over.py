"""What a person does to an item that is Pilot's: Stop and take over hands such a document to the person (F28.9), a Cancel on a document of the run holding a block ends the run and hands the block back (DB 297 to 299), and the taking of the offer of Pilot's note on an action places Pilot's job (F168.7; DB 629)."""

import json
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime

import pytest
from dependency_injector import providers
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app import models
from app.engine.paths import tree_path
from app.exceptions import InvalidOperationException, RecordNotFoundException
from app.models import Document, Item, PilotNote, Project, User, Work
from app.models.reference import ProjectState, SessionState, WorkTrigger
from app.services.container import ServiceContainer
from app.services.item_service import (
    HOLDING_UNREAD,
    HOLDS_NOTHING,
    NOT_A_RUNS,
    NOT_PILOTS,
    PILOTS_ITEM,
    RUN_IN_FLIGHT,
    RUN_PILOTS,
    UNREAD,
    WAITS_ON,
)
from app.services.timeline_status import waiting
from app.services.working_on import holds
from app.services.working_on_reading import Reading
from tests.services.item_service.support import ACTION, ADA, NEWCOMER, NO_HANDLE, _block
from tests.support.pilot_notes import a_turn, noted
from tests.support.starts import configured_starts
from tests.support.supervisor import Supervise
from tests.support.working_on import Camp

CLAIMED = """# The cut-over

```action id=A1
answer: Pilot does it
by: agent
at: 2026-11-02T09:00:00Z
```

```action id=A2
```
"""


"""An action the pass claimed beside one that waits on the person."""


CLAIMED_ALONE = """# The cut-over

```action id=A1
answer: Pilot does it
by: agent
at: 2026-11-02T09:00:00Z
```
"""


PITCH = """# Where do we pitch?

```question id=Q1
```

```decision id=D1
options:
  - Lake
  - Hill
```
"""


"""A question a research checks a fact for, beside a decision."""


QUESTION = "# Which lake?\n\n```question id=Q1\n```\n"


@pytest.fixture
def camp(container: ServiceContainer, session: DbSession, person: User) -> Camp:
    return Camp(container, session)


def _passed(camp: Camp, text: str) -> Item:
    """A document a worker registered and its pass went over."""
    writer = camp.worker()
    document = camp.registered(writer, text)
    camp.ended(writer)
    camp.ended(camp.job_after(writer))
    return document


def _claimed(camp: Camp, text: str = CLAIMED) -> tuple[Item, models.Session]:
    """`text` registered, its pass over, and its action A1 claimed by a work
    item running on a conversation of its own."""
    document = _passed(camp, text)
    doing = camp.worker(conversation="conversation-2")
    camp.claim(document, "A1", doing)
    return document, doing


def _waits(camp: Camp, item: Item) -> bool:
    return (
        camp.session.scalar(
            select(Item.id).where(Item.id == item.id, waiting(Reading(camp.session)))
        )
        is not None
    )


class TestItemServiceTakeOver:
    """Stop and take over (F28.9, F26.3): what of Pilot's work holds the
    document, in flight, stopped by the person, the document theirs at
    once."""

    def test_the_pass_is_stopped_and_every_document_it_covers_is_the_persons(
        self, container: ServiceContainer, camp: Camp, person: User
    ) -> None:
        run = camp.worker()
        pitch, lake = camp.registered(run, PITCH), camp.registered(run, QUESTION)
        camp.ended(run)
        job = camp.job_after(run)

        container.item_service().take_over(ADA, pitch.id)

        assert (job.state_code, job.stopped_by_user_id) == (
            SessionState.STOPPED,
            person.id,
        )
        assert camp.reading(pitch, lake) == {}
        # A stopped job shows with Retry, and counts until retried.
        assert _waits(camp, camp.session.get_one(Item, job.id))
        assert _waits(camp, pitch) and _waits(camp, lake)

    def test_the_blocks_the_stopped_pass_leaves_are_handed_at_its_stop(
        self, container: ServiceContainer, camp: Camp
    ) -> None:
        run = camp.worker()
        pitch = camp.registered(run, PITCH)
        camp.ended(run)
        job = camp.job_after(run)

        container.item_service().take_over(ADA, pitch.id)

        assert job.stopped_at is not None
        assert [camp.block(pitch, each).handed_at for each in ("Q1", "D1")] == [
            job.stopped_at,
            job.stopped_at,
        ]

    def test_the_claim_the_stopped_run_hands_back_is_handed_at_its_stop(
        self, container: ServiceContainer, camp: Camp
    ) -> None:
        cut_over, doing = _claimed(camp, CLAIMED_ALONE)

        container.item_service().take_over(ADA, cut_over.id)

        assert doing.stopped_at is not None
        assert camp.block(cut_over, "A1").handed_at == doing.stopped_at

    def test_the_clarification_run_asking_its_writer_is_stopped(
        self, container: ServiceContainer, camp: Camp, person: User
    ) -> None:
        run = camp.worker(conversation="conversation-1")
        pitch = camp.registered(run, PITCH)
        camp.ended(run)
        pass_ = camp.job_after(run)
        camp.ask_writer(pass_, pitch, "Q1")
        camp.ended(pass_)
        clarifying = camp.clarification(pass_, run)

        container.item_service().take_over(ADA, pitch.id)

        assert (clarifying.state_code, clarifying.stopped_by_user_id) == (
            SessionState.STOPPED,
            person.id,
        )
        assert camp.of(pitch) is None

    def test_the_holding_runs_work_item_is_stopped_and_its_claim_handed_back(
        self, container: ServiceContainer, camp: Camp, person: User
    ) -> None:
        cut_over, doing = _claimed(camp, CLAIMED_ALONE)
        items = container.item_service()

        items.take_over(ADA, cut_over.id)

        assert (doing.state_code, doing.stopped_by_user_id) == (
            SessionState.STOPPED,
            person.id,
        )
        assert camp.of(cut_over) is None
        assert holds(Reading(camp.session), [cut_over.id]).undone == {
            camp.block(cut_over, "A1").id
        }
        items.done_action(ADA, cut_over.id, "A1", "Done by hand.")
        assert _block(camp.session, cut_over, "A1").done is not None

    def test_the_job_after_the_holding_runs_turn_is_stopped(
        self, container: ServiceContainer, camp: Camp, person: User
    ) -> None:
        cut_over, doing = _claimed(camp, CLAIMED_ALONE)
        camp.ended(doing)
        job = camp.job_after(doing)

        container.item_service().take_over(ADA, cut_over.id)

        assert (job.state_code, job.stopped_by_user_id) == (
            SessionState.STOPPED,
            person.id,
        )
        assert camp.of(cut_over) is None

    def test_a_document_pilot_is_not_working_on_is_refused(
        self, container: ServiceContainer, camp: Camp
    ) -> None:
        pitch = _passed(camp, PITCH)

        with pytest.raises(InvalidOperationException) as refused:
            container.item_service().take_over(ADA, pitch.id)

        assert refused.value.cause == NOT_PILOTS

    def test_a_document_of_a_run_awaiting_its_read_is_refused(
        self, container: ServiceContainer, camp: Camp
    ) -> None:
        run = camp.worker()
        pitch = camp.registered(run, PITCH)
        camp.registered(run, read=False)
        camp.ended(run)

        with pytest.raises(InvalidOperationException) as refused:
            container.item_service().take_over(ADA, pitch.id)

        assert refused.value.cause == UNREAD

    def test_one_whose_holding_run_waits_on_the_person_is_refused_naming_its_document(
        self, container: ServiceContainer, camp: Camp
    ) -> None:
        cut_over, doing = _claimed(camp, CLAIMED_ALONE)
        asked = camp.registered(doing, QUESTION)
        camp.ended(doing)
        camp.ended(camp.job_after(doing))

        with pytest.raises(InvalidOperationException) as refused:
            container.item_service().take_over(ADA, cut_over.id)

        path = tree_path(camp.project, camp.session.get_one(Document, asked.id).path)
        assert refused.value.cause == WAITS_ON.format(document=path)
        assert camp.of(cut_over) is not None

    @pytest.mark.parametrize(
        "first",
        [CLAIMED_ALONE, CLAIMED],
        ids=["the-first-pilots", "the-first-with-a-block-held"],
    )
    def test_in_an_overlap_of_two_runs_it_names_one_the_person_can_answer(
        self, container: ServiceContainer, camp: Camp, first: str
    ) -> None:
        cut_over, doing = _claimed(camp, CLAIMED_ALONE)
        actions = camp.registered(doing, first)
        asked = camp.registered(doing, QUESTION)
        camp.ended(doing)
        camp.ended(camp.job_after(doing))
        camp.claim(actions, "A1", camp.worker(conversation="conversation-3"))

        with pytest.raises(InvalidOperationException) as refused:
            container.item_service().take_over(ADA, cut_over.id)

        path = tree_path(camp.project, camp.session.get_one(Document, asked.id).path)
        assert refused.value.cause == WAITS_ON.format(document=path)

    def test_with_none_the_person_can_answer_it_names_the_runs_first(
        self, container: ServiceContainer, camp: Camp
    ) -> None:
        cut_over, doing = _claimed(camp, CLAIMED_ALONE)
        actions = camp.registered(doing, CLAIMED_ALONE)
        camp.ended(doing)
        camp.ended(camp.job_after(doing))
        camp.claim(actions, "A1", camp.worker(conversation="conversation-3"))

        with pytest.raises(InvalidOperationException) as refused:
            container.item_service().take_over(ADA, cut_over.id)

        path = tree_path(camp.project, camp.session.get_one(Document, actions.id).path)
        assert refused.value.cause == WAITS_ON.format(document=path)

    def test_one_whose_holding_run_registered_a_document_not_read_yet_is_refused(
        self, container: ServiceContainer, camp: Camp
    ) -> None:
        cut_over, doing = _claimed(camp, CLAIMED_ALONE)
        camp.registered(doing, read=False)
        camp.ended(doing)

        with pytest.raises(InvalidOperationException) as refused:
            container.item_service().take_over(ADA, cut_over.id)

        assert refused.value.cause == HOLDING_UNREAD

    def test_an_item_with_no_document_is_not_found(
        self, container: ServiceContainer, camp: Camp
    ) -> None:
        run = camp.worker()

        with pytest.raises(RecordNotFoundException):
            container.item_service().take_over(ADA, run.id)

    def test_an_unknown_item_is_not_found(self, container: ServiceContainer) -> None:
        with pytest.raises(RecordNotFoundException):
            container.item_service().take_over(ADA, uuid.uuid4())

    def test_a_caller_with_no_handle_is_refused(
        self, container: ServiceContainer, camp: Camp
    ) -> None:
        run = camp.worker()
        pitch = camp.registered(run, PITCH)
        camp.ended(run)
        camp.job_after(run)

        with pytest.raises(InvalidOperationException) as refused:
            container.item_service().take_over(NEWCOMER, pitch.id)

        assert refused.value.cause == NO_HANDLE


REPORT = "# What tagging needs\n\nA signed tag.\n"


"""A document with no block, a report a run registers beside its question."""


def _asked(camp: Camp, *, research: bool = False) -> tuple[Item, Item, Item]:
    """A document whose one block a work item's run holds, a claimed action
    or a researched question, and the question and the report that run
    registered, its turn and the job after it ended: the run waits on the
    person."""
    held = _passed(camp, QUESTION if research else CLAIMED_ALONE)
    doing = camp.worker(conversation="conversation-2")
    if research:
        camp.research(held, "Q1", doing)
    else:
        camp.claim(held, "A1", doing)
    asked, report = camp.registered(doing, QUESTION), camp.registered(doing, REPORT)
    camp.ended(doing)
    camp.ended(camp.job_after(doing))
    return held, asked, report


class TestItemServiceCancel:
    """A Cancel on a document of a run that holds a block of another
    document, while the run waits on the person (F28.9; DB 297 to 299): the
    run ended, every open document of it done `cancelled` by them, the block
    theirs again."""

    def test_it_closes_every_open_document_of_the_run_and_hands_the_claim_back(
        self, container: ServiceContainer, camp: Camp, person: User
    ) -> None:
        cut_over, asked, report = _asked(camp)
        items = container.item_service()
        assert not _waits(camp, cut_over)

        items.cancel(ADA, report.id)

        for each in (asked, report):
            assert (each.done_cause_code, each.done_by_user_id) == (
                "cancelled",
                person.id,
            )
        assert camp.of(cut_over) is None
        assert holds(Reading(camp.session), [cut_over.id]).undone == {
            camp.block(cut_over, "A1").id
        }
        assert _waits(camp, cut_over)
        # No work item continues the run.
        assert camp.session.scalars(
            select(models.Session.id).where(
                models.Session.conversation_id == "conversation-2"
            )
        ).all() == [camp.session.get_one(Item, asked.id).created_by_session_id]
        items.done_action(ADA, cut_over.id, "A1", "Pushed by hand.")
        assert _block(camp.session, cut_over, "A1").done is not None
        with pytest.raises(InvalidOperationException) as refused:
            items.undo(asked.id)
        assert refused.value.cause == "an item done as cancelled offers no undo"

    def test_the_block_the_run_held_is_handed_at_the_cancel(
        self, container: ServiceContainer, camp: Camp
    ) -> None:
        cut_over, asked, report = _asked(camp)
        assert camp.block(cut_over, "A1").handed_at is None
        before = datetime.now(UTC)

        container.item_service().cancel(ADA, report.id)

        handed = camp.block(cut_over, "A1").handed_at
        assert handed is not None and before <= handed <= datetime.now(UTC)
        # A Block of a document the Cancel closed is no one's to answer.
        assert camp.block(asked, "Q1").handed_at is None

    def test_a_researched_block_whose_work_asked_first_is_the_persons_again(
        self, container: ServiceContainer, camp: Camp
    ) -> None:
        lake, asked, _ = _asked(camp, research=True)
        items = container.item_service()

        items.cancel(ADA, asked.id)

        assert camp.of(lake) is None
        items.answer(ADA, lake.id, "Q1", "The north shore", None)
        assert _block(camp.session, lake, "Q1").answer == "The north shore"

    def test_one_whose_run_holds_nothing_is_refused(
        self, container: ServiceContainer, camp: Camp
    ) -> None:
        pitch = _passed(camp, PITCH)

        with pytest.raises(InvalidOperationException) as refused:
            container.item_service().cancel(ADA, pitch.id)

        assert str(refused.value) == (
            f"Cannot cancel item {pitch.id} because {HOLDS_NOTHING}"
        )
        assert pitch.done_at is None

    def test_one_whose_run_has_something_in_flight_is_refused(
        self, container: ServiceContainer, camp: Camp
    ) -> None:
        cut_over, doing = _claimed(camp, CLAIMED_ALONE)
        asked, other = camp.registered(doing, QUESTION), camp.registered(doing, PITCH)
        camp.ended(doing)
        pass_ = camp.job_after(doing)
        camp.ask_writer(pass_, other, "Q1")
        camp.ended(pass_)
        camp.clarification(pass_, doing)

        with pytest.raises(InvalidOperationException) as refused:
            container.item_service().cancel(ADA, asked.id)

        assert refused.value.cause == RUN_IN_FLIGHT
        assert asked.done_at is None
        assert camp.of(cut_over) is not None

    @pytest.mark.parametrize(
        "text", [CLAIMED_ALONE, CLAIMED], ids=["pilots", "the persons"]
    )
    def test_one_whose_run_has_a_document_another_run_holds_is_refused(
        self, container: ServiceContainer, camp: Camp, text: str
    ) -> None:
        # Alone, the run's other document is Pilot's; beside A2, it is the
        # person's, its A1 held all the same.
        cut_over, doing = _claimed(camp, CLAIMED_ALONE)
        asked, actions = camp.registered(doing, QUESTION), camp.registered(doing, text)
        camp.ended(doing)
        camp.ended(camp.job_after(doing))
        third = camp.worker(conversation="conversation-3")
        camp.claim(actions, "A1", third)

        with pytest.raises(InvalidOperationException) as refused:
            container.item_service().cancel(ADA, asked.id)

        assert refused.value.cause == RUN_PILOTS
        assert (asked.done_at, actions.done_at) == (None, None)
        assert camp.of(cut_over) is not None
        assert third.state_code == SessionState.RUNNING

    def test_a_document_that_is_pilots_is_refused(
        self, container: ServiceContainer, camp: Camp
    ) -> None:
        cut_over, doing = _claimed(camp, CLAIMED_ALONE)
        asked = camp.registered(doing, QUESTION)
        camp.ended(doing)
        camp.job_after(doing)

        for each in (asked, cut_over):
            with pytest.raises(InvalidOperationException) as refused:
                container.item_service().cancel(ADA, each.id)
            assert refused.value.cause == PILOTS_ITEM

    def test_a_document_done_is_refused(
        self, container: ServiceContainer, camp: Camp
    ) -> None:
        _, asked, report = _asked(camp)
        items = container.item_service()
        items.reviewed(ADA, report.id)

        with pytest.raises(InvalidOperationException) as refused:
            items.cancel(ADA, report.id)

        assert refused.value.cause == "the item is done"
        assert asked.done_at is None

    def test_a_document_no_work_items_run_registered_is_refused(
        self, container: ServiceContainer, camp: Camp
    ) -> None:
        notice = container.test_data_service().item(
            camp.project.id, "notice", "Pitched", "By the lake.\n", by_pilot=True
        )

        with pytest.raises(InvalidOperationException) as refused:
            container.item_service().cancel(ADA, notice.id)

        assert refused.value.cause == NOT_A_RUNS

    def test_an_archived_projects_document_is_refused(
        self, container: ServiceContainer, camp: Camp
    ) -> None:
        _, asked, _ = _asked(camp)
        camp.project.archived = True
        camp.session.flush()

        with pytest.raises(InvalidOperationException) as refused:
            container.item_service().cancel(ADA, asked.id)

        assert refused.value.cause == "its project is archived"
        assert asked.done_at is None

    def test_an_item_with_no_document_is_not_found(
        self, container: ServiceContainer, camp: Camp
    ) -> None:
        with pytest.raises(RecordNotFoundException):
            container.item_service().cancel(ADA, camp.worker().id)

    def test_an_unknown_item_is_not_found(self, container: ServiceContainer) -> None:
        with pytest.raises(RecordNotFoundException):
            container.item_service().cancel(ADA, uuid.uuid4())

    def test_a_caller_with_no_handle_is_refused(
        self, container: ServiceContainer, camp: Camp
    ) -> None:
        _, asked, _ = _asked(camp)

        with pytest.raises(InvalidOperationException) as refused:
            container.item_service().cancel(NEWCOMER, asked.id)

        assert refused.value.cause == NO_HANDLE
        assert asked.done_at is None


class TestItemServiceWhilePilotWorks:
    """A document that is Pilot's and a held block take no answer, Done or
    paste-back from the app's controls (DB 295)."""

    def test_a_document_under_its_pass_takes_no_answer_done_or_paste_back(
        self, container: ServiceContainer, camp: Camp
    ) -> None:
        run = camp.worker()
        pitch = camp.registered(run, PITCH)
        camp.ended(run)
        camp.job_after(run)
        items = container.item_service()

        for act in (
            lambda: items.answer(ADA, pitch.id, "D1", "Lake", None),
            lambda: items.done(ADA, pitch.id),
        ):
            with pytest.raises(InvalidOperationException) as refused:
                act()
            assert refused.value.cause == PILOTS_ITEM

    def test_a_held_block_takes_no_answer_its_neighbour_does(
        self, container: ServiceContainer, camp: Camp
    ) -> None:
        pitch = _passed(camp, PITCH)
        camp.research(pitch, "Q1", camp.worker(conversation="conversation-2"))
        items = container.item_service()

        with pytest.raises(InvalidOperationException) as refused:
            items.answer(ADA, pitch.id, "Q1", "The lake", None)

        assert str(refused.value) == (
            f"Cannot answer block Q1 of item {pitch.id} because Pilot is working"
            " on block Q1"
        )
        items.answer(ADA, pitch.id, "D1", "Lake", None)
        assert _block(camp.session, pitch, "D1").answer == "Lake"

    def test_a_held_action_takes_no_done_until_its_work_fails(
        self, container: ServiceContainer, camp: Camp
    ) -> None:
        cut_over, doing = _claimed(camp)
        items = container.item_service()

        with pytest.raises(InvalidOperationException) as refused:
            items.done_action(ADA, cut_over.id, "A1", "Rotated by hand.")
        assert refused.value.cause == "Pilot is working on block A1"

        doing.state_code = SessionState.FAILED
        camp.session.flush()
        items.done_action(ADA, cut_over.id, "A1", "Rotated by hand.")

        assert _block(camp.session, cut_over, "A1").note == "Rotated by hand."

    def test_a_document_with_a_held_block_takes_no_done(
        self, container: ServiceContainer, camp: Camp
    ) -> None:
        cut_over, _ = _claimed(camp)

        with pytest.raises(InvalidOperationException) as refused:
            container.item_service().done(ADA, cut_over.id)

        assert refused.value.cause == "Pilot is working on block A1"


OFFERED = """---
title: Put the key into OpenBao
---

```action id=A1
```

```action id=A2
```
"""


"""Two actions, the first of which Pilot's note offers work on."""


OFFER = "I can store the key in OpenBao myself."


@pytest.fixture
def placing(container: ServiceContainer, supervise: Supervise) -> Iterator[None]:
    """The container's start configured, through which the press places
    Pilot's job."""
    container.session_start_service.override(
        providers.Object(configured_starts(container, supervise))
    )
    try:
        yield
    finally:
        container.session_start_service.reset_last_overriding()


def _offered(
    session: DbSession,
    container: ServiceContainer,
    project: Project,
    writer: models.Session,
    text: str = OFFERED,
    **fields: str,
) -> tuple[Item, PilotNote]:
    """An item of `text` with Pilot's note on its action A1, offering work
    unless `fields` say otherwise."""
    item = container.document_service().bear_item(
        project, "document", "Put the key into OpenBao", writer, text
    )
    return item, noted(
        session, item, "A1", a_turn(session, writer), **({"offer": OFFER} | fields)
    )


def _taken(session: DbSession, note: PilotNote) -> tuple[object, object]:
    session.refresh(note)
    return note.offer_taken_at, note.offer_taken_by_user_id


@pytest.mark.usefixtures("person")
class TestItemServiceTakeOffer:
    """A member's press of the offer of Pilot's note on an action: who took
    it and when, once, and Pilot's job placed; refused, each with its
    reason, on a note withdrawn or replaced, on an action done or held, and
    on an item that is Pilot's or done (F168.7; DB 629, 632)."""

    @pytest.mark.usefixtures("placing")
    def test_the_press_records_the_taking_and_places_the_job(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
        person: User,
    ) -> None:
        project.state_code, project.slug = ProjectState.OPEN, "camp"
        item, note = _offered(session, container, project, project_session)
        before = container.view_service().timeline(project).hash

        container.item_service().take_offer(ADA, item.id, "A1", note.id)

        taken_at, taken_by = _taken(session, note)
        assert taken_by == person.id
        job = session.scalars(select(Work).where(Work.trigger_note_id == note.id)).one()
        assert job.trigger_code is WorkTrigger.OFFER_TAKEN
        assert session.get_one(models.Session, job.id).created_at == taken_at
        timeline = container.view_service().timeline(project)
        assert timeline.hash != before
        (row,) = (
            row
            for row in json.loads(timeline.text)["items"]
            if row["id"] == str(item.id)
        )
        assert [note["offer_taken"] for note in row["notes"]] == [True]
        assert (_block(session, item, "A1").answer, item.done_at) == (None, None)

    def test_a_caller_without_a_handle_is_refused(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
    ) -> None:
        item, note = _offered(session, container, project, project_session)

        with pytest.raises(InvalidOperationException) as refused:
            container.item_service().take_offer(NEWCOMER, item.id, "A1", note.id)

        assert refused.value.cause == NO_HANDLE
        assert _taken(session, note) == (None, None)

    def test_a_note_on_another_block_is_not_found(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
    ) -> None:
        item, note = _offered(session, container, project, project_session)

        with pytest.raises(RecordNotFoundException) as missing:
            container.item_service().take_offer(ADA, item.id, "A2", note.id)

        assert missing.value.message == (
            f"Pilot Note {item.id}/A2/{note.id} was not found"
        )

    @pytest.mark.parametrize(
        ("case", "cause"),
        [
            ("a second press", "the offer on A1 was taken already"),
            ("taken off", "Pilot's note on A1 was taken off"),
            ("replaced", "Pilot's note on A1 was replaced"),
            ("no offer", "Pilot's note on A1 offers no work"),
        ],
    )
    def test_a_note_that_takes_no_press_is_refused(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
        person: User,
        case: str,
        cause: str,
    ) -> None:
        item = container.document_service().bear_item(
            project, "document", "Put the key into OpenBao", project_session, OFFERED
        )
        turn = a_turn(session, project_session)
        if case == "no offer":
            note = noted(session, item, "A1", turn, text="The key is in the vault.")
        else:
            note = noted(
                session, item, "A1", turn, withdrawn=case == "taken off", offer=OFFER
            )
        if case == "a second press":
            note.offer_taken_at = datetime.now(UTC)
            note.offer_taken_by_user_id = person.id
        if case == "replaced":
            noted(session, item, "A1", turn, offer=OFFER)
        session.flush()
        taken = (note.offer_taken_at, note.offer_taken_by_user_id)

        with pytest.raises(InvalidOperationException) as refused:
            container.item_service().take_offer(ADA, item.id, "A1", note.id)

        assert refused.value.cause == cause
        assert _taken(session, note) == taken

    def test_an_action_done_is_refused(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
    ) -> None:
        item, note = _offered(session, container, project, project_session)
        container.item_service().done_action(ADA, item.id, "A1", None)

        with pytest.raises(InvalidOperationException) as refused:
            container.item_service().take_offer(ADA, item.id, "A1", note.id)

        assert refused.value.cause == "action A1 is done"
        assert _taken(session, note) == (None, None)

    def test_an_item_done_is_refused(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
    ) -> None:
        item, note = _offered(session, container, project, project_session, ACTION)
        container.item_service().done_action(ADA, item.id, "A1", None)

        with pytest.raises(InvalidOperationException) as refused:
            container.item_service().take_offer(ADA, item.id, "A1", note.id)

        assert refused.value.cause == "the item is done"

    def test_a_held_action_is_refused(
        self, container: ServiceContainer, camp: Camp
    ) -> None:
        cut_over, doing = _claimed(camp)
        note = noted(
            camp.session, cut_over, "A1", a_turn(camp.session, doing), offer=OFFER
        )

        with pytest.raises(InvalidOperationException) as refused:
            container.item_service().take_offer(ADA, cut_over.id, "A1", note.id)

        assert refused.value.cause == "Pilot is working on block A1"
        assert _taken(camp.session, note) == (None, None)

    def test_a_document_that_is_pilots_is_refused(
        self, container: ServiceContainer, camp: Camp
    ) -> None:
        run = camp.worker()
        registered = camp.registered(run, OFFERED)
        camp.ended(run)
        camp.job_after(run)
        note = noted(
            camp.session, registered, "A1", a_turn(camp.session, run), offer=OFFER
        )

        with pytest.raises(InvalidOperationException) as refused:
            container.item_service().take_offer(ADA, registered.id, "A1", note.id)

        assert refused.value.cause == PILOTS_ITEM
        assert _taken(camp.session, note) == (None, None)

    def test_an_archived_projects_item_is_refused(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
    ) -> None:
        item, note = _offered(session, container, project, project_session)
        project.archived = True
        session.flush()

        with pytest.raises(InvalidOperationException) as refused:
            container.item_service().take_offer(ADA, item.id, "A1", note.id)

        assert refused.value.cause == "its project is archived"
