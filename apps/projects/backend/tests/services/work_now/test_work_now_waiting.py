"""A done work item that waits on a person: while a document of its run is
theirs, and since when; and what tells it from one that is done."""

from datetime import datetime, timedelta

import pytest
from sqlalchemy.orm import Session as DbSession

from app import models
from app.models.reference import SessionState, WorkTrigger
from app.services.container import ServiceContainer
from app.services.handing import hand_over, sides
from app.services.work_now import Why, WorkNow, WorkState
from app.services.working_on_reading import Reading
from tests.support.working_on import AT, Camp

ONE_ASK = """# Which tent?

```decision id=D1
options:
  - Dome
  - Tunnel
```
"""

TWO_ASKS = f"{ONE_ASK}\n{ONE_ASK.replace('D1', 'D2').replace('# Which', '## Which')}"

CLAIMED = """# What to pack

```action id=A1
answer: Pilot does it
by: agent
at: 2026-11-01T09:30:00Z
```
"""

NO_ASK = "# The survey\n\nNine of ten want the lake.\n"

CONVERSATION = "conv-1"

LATER = AT + timedelta(hours=1)
"""When a document came to a person after its run's end."""


@pytest.fixture
def camp(container: ServiceContainer, session: DbSession, person: models.User) -> Camp:
    return Camp(container, session)


def _now(camp: Camp, run: models.Session) -> WorkNow:
    service = camp.container.work_now_service()
    return service.of([run.id], Reading(camp.session))[run.id]


def _ended(camp: Camp, *texts: str) -> models.Session:
    """A run whose turn has ended, a document of each of `texts` handed in."""
    run = camp.worker(conversation=CONVERSATION)
    for text in texts:
        camp.registered(run, text)
    camp.ended(run)
    return run


def _handed(camp: Camp, job: models.Session, at: datetime) -> None:
    """The pass `job` ended at `at`, and what it read handed to a person."""
    before = sides(camp.session, camp.project.id)
    camp.ended(job)
    hand_over(camp.session, before, at)


class TestItWaitsOnAPerson:
    @pytest.mark.parametrize("text", [ONE_ASK, NO_ASK])
    def test_from_the_start_it_does_since_its_own_turns_end(
        self, camp: Camp, text: str
    ) -> None:
        """Whatever is left to answer in the document: it is theirs to close."""
        run = _ended(camp, text)

        now = _now(camp, run)

        assert (now.state, now.since, now.why, now.carried_on) == (
            WorkState.WAITING_ON_PERSON,
            AT,
            None,
            False,
        )

    def test_with_every_ask_answered_it_does_until_somebody_closes_the_document(
        self, camp: Camp, person: models.User
    ) -> None:
        run = camp.worker(conversation=CONVERSATION)
        document = camp.registered(run, TWO_ASKS)
        camp.ended(run)
        for ask in ("D1", "D2"):
            camp.answered(document, ask, "Dome")

        now = _now(camp, run)
        assert (now.state, now.since) == (WorkState.WAITING_ON_PERSON, AT)

        camp.container.record_service().done(document, person)

        now = _now(camp, run)
        assert (now.state, now.why) == (WorkState.DONE, Why("turn_ended"))

    def test_after_pilots_pass_it_does_since_its_asks_came_to_them(
        self, camp: Camp
    ) -> None:
        run = _ended(camp, ONE_ASK, NO_ASK)
        job = camp.job_after(run)
        assert _now(camp, run).state is WorkState.DONE

        _handed(camp, job, LATER)

        now = _now(camp, run)
        assert (now.state, now.since) == (WorkState.WAITING_ON_PERSON, LATER)

    def test_never_from_before_its_own_turns_end(self, camp: Camp) -> None:
        """A document of the run before it came to them earlier."""
        before = _ended(camp, ONE_ASK)
        _handed(camp, camp.job_after(before), AT - timedelta(hours=1))
        last = _ended(camp)

        now = _now(camp, last)

        assert (now.state, now.since) == (WorkState.WAITING_ON_PERSON, AT)

    def test_the_first_of_the_documents_that_are_theirs_counts(
        self, camp: Camp
    ) -> None:
        run = camp.worker(conversation=CONVERSATION)
        documents = [camp.registered(run, ONE_ASK) for _ in range(2)]
        camp.ended(run)
        for document, hours in zip(documents, (3, 2), strict=True):
            camp.block(document, "D1").handed_at = AT + timedelta(hours=hours)
        camp.session.flush()

        assert _now(camp, run).since == AT + timedelta(hours=2)


class TestItIsDone:
    """In every other case that its item is."""

    def _is_done(self, now: WorkNow, cause: str = "turn_ended") -> None:
        assert (now.state, now.since) == (WorkState.DONE, now.item.done_at)
        assert now.why is not None and now.why.code == cause

    def test_with_no_document(self, camp: Camp) -> None:
        self._is_done(_now(camp, _ended(camp)))

    def test_while_pilot_has_its_every_document(self, camp: Camp) -> None:
        run = camp.worker(conversation=CONVERSATION)
        document = camp.registered(run, CLAIMED)
        camp.ended(run)
        camp.claim(document, "A1", camp.worker())

        self._is_done(_now(camp, run))

    def test_while_its_documents_are_still_to_be_read(self, camp: Camp) -> None:
        run = camp.worker(conversation=CONVERSATION)
        camp.registered(run, read=False)
        camp.ended(run)

        self._is_done(_now(camp, run))

    def test_once_its_conversation_went_on(self, camp: Camp) -> None:
        run = _ended(camp, ONE_ASK)
        camp.worker(conversation=CONVERSATION)

        self._is_done(_now(camp, run))

    def test_once_it_is_closed_for_good(self, camp: Camp, person: models.User) -> None:
        run = _ended(camp, ONE_ASK)
        camp.container.record_service().close_work(
            camp.project, run.id, person, "close it"
        )

        now = _now(camp, run)

        self._is_done(now, "cancelled")
        assert now.why == Why("cancelled", by="ada")

    def test_a_job_whose_turn_has_ended(self, camp: Camp) -> None:
        job = camp.job_on(None, WorkTrigger.SETUP)
        camp.ended(job)

        self._is_done(_now(camp, job))


def test_an_open_one_is_never_said_to_wait_on_a_person(camp: Camp) -> None:
    """Though the runs before it on its conversation left a document open."""
    _ended(camp, ONE_ASK)
    for state in (SessionState.RUNNING, SessionState.STOPPED):
        run = camp.worker(state, conversation=CONVERSATION)

        assert _now(camp, run).state.value == state.value
