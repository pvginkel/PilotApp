"""The record's own writes: a person's answer (design 1 §6.4, F32.4), as the switch's Yes gives it, and the chat's cancel of an ask."""

import uuid
from datetime import UTC, datetime

import pilot_dsl
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app import models
from app.database import scoped_session
from app.engine.bus import EngineEvent, ProjectChanged
from app.engine.paths import tree_path
from app.engine.record import autopilot_may_take
from app.engine.record_close import owes_write_back
from app.exceptions import InvalidOperationException
from app.models import Block, Item, Project, User
from app.models.reference import AnswerChannel, VersionCause
from app.services.container import ServiceContainer
from app.utils.after_commit import clear_after_commit_callbacks
from tests.engine.record.support import (
    ACTION,
    CONTINUED,
    DECISION,
    NOTICE,
    QUESTION_DRAFT,
    REGISTERED_PATH,
    REVIEW,
    TWO_ASKS,
    _agent,
    _bear,
    _block,
    _brain,
    _continuations,
    _done,
    _ended_run,
    _first_message,
    _jobs_after,
    _owed_events,
    _registered,
    _versions,
    _z,
)

PUSH = """---
title: Push the release
---

```decision id=C1
type: confirmation
because: auto-pilot-off
proposal: Push the release.
```
"""


def _pushed_because(because: str) -> str:
    """`PUSH`, asked on `because`."""
    return PUSH.replace("because: auto-pilot-off", f"because: {because}")


CAMP_CHECKS = """---
title: Camp checks
---

```decision id=C1
type: confirmation
because: rider
proposal: Push with the map fix riding along.
```

```decision id=D1
proposal: Cook on the fire.
```

```decision id=C2
type: confirmation
because: standing-grant
proposal: Keep the deploy key past the project.
```

```decision id=C3
type: confirmation
because: auto-pilot-off
proposal: Tag the release.
answer: No
by: agent
at: 2026-10-12T09:30:00Z
note: The tag waits for the map.
```
"""


def _answer(
    block: Block,
) -> tuple[str | None, uuid.UUID | None, AnswerChannel | None]:
    return block.answer, block.answered_by_user_id, block.via_code


class TestAutopilotMayTake:
    """The open confirmations the switch answers, read from `because` (F4.2,
    F4.4; DB decision 58)."""

    def test_the_open_confirmations_whose_reason_the_switch_answers_in_order(
        self,
        session: DbSession,
        container: ServiceContainer,
        opened: Project,
        project_session: models.Session,
    ) -> None:
        checks = _bear(
            session,
            container,
            opened,
            project_session,
            "document",
            "Camp checks",
            CAMP_CHECKS,
        )[1]
        bear = {
            because: _bear(
                session,
                container,
                opened,
                project_session,
                "decision",
                "Push the release",
                _pushed_because(because),
            )[1]
            for because in ("auto-pilot-off", "irreversible", "rider")
        }
        closed = _bear(
            session,
            container,
            opened,
            project_session,
            "decision",
            "Push the release",
            PUSH,
        )[0]
        closed.done_at = datetime.now(UTC)
        closed.done_cause_code = "finished"
        session.flush()

        assert session.execute(autopilot_may_take(opened)).all() == [
            (checks.id, "C1"),
            (bear["auto-pilot-off"].id, "C1"),
            (bear["rider"].id, "C1"),
        ]

    def test_another_projects_are_not_the_projects(
        self,
        session: DbSession,
        container: ServiceContainer,
        opened: Project,
        project_session: models.Session,
        person: User,
    ) -> None:
        _bear(
            session,
            container,
            opened,
            project_session,
            "decision",
            "Push the release",
            PUSH,
        )
        other = Project(created_by_user_id=person.id)
        session.add(other)
        session.flush()

        assert session.execute(autopilot_may_take(other)).all() == []


class TestRecordServiceAutopilotYes:
    """The switch's Yes answers each open confirmation it would have taken as
    the person's Yes, through `autopilot`, each answer doing what a person's
    does (F4.2; DB decisions 7, 58; V02)."""

    def test_it_answers_each_as_the_persons_yes_through_autopilot(
        self,
        session: DbSession,
        container: ServiceContainer,
        opened: Project,
        project_session: models.Session,
        person: User,
    ) -> None:
        checks_item, checks = _bear(
            session,
            container,
            opened,
            project_session,
            "document",
            "Camp checks",
            CAMP_CHECKS,
        )
        push_item, push = _bear(
            session,
            container,
            opened,
            project_session,
            "decision",
            "Push the release",
            PUSH,
        )
        before = datetime.now(UTC).replace(microsecond=0)

        container.record_service().autopilot_yes(opened, person)

        yes = ("Yes", person.id, AnswerChannel.AUTOPILOT)
        assert _answer(_block(session, push, "C1")) == yes
        assert _answer(_block(session, checks, "C1")) == yes
        answered_at = _block(session, push, "C1").answered_at
        assert answered_at is not None
        assert before <= answered_at <= datetime.now(UTC)
        assert push.published_text == PUSH.replace(
            "proposal: Push the release.\n",
            "proposal: Push the release.\nanswer: Yes\nby: ada\n"
            f"at: {_z(answered_at)}\nvia: autopilot\n",
        )
        assert _done(push_item) == (answered_at, "answered", person.id)
        assert _done(checks_item) == (None, None, None)

    def test_a_kept_reason_another_ask_and_an_answered_one_are_left_as_they_are(
        self,
        session: DbSession,
        container: ServiceContainer,
        opened: Project,
        project_session: models.Session,
        person: User,
    ) -> None:
        _, checks = _bear(
            session,
            container,
            opened,
            project_session,
            "document",
            "Camp checks",
            CAMP_CHECKS,
        )
        kept = {
            because: _bear(
                session,
                container,
                opened,
                project_session,
                "decision",
                "Push the release",
                _pushed_because(because),
            )
            for because in (
                "irreversible",
                "product-hold",
                "self-approval",
                "standing-grant",
            )
        }

        container.record_service().autopilot_yes(opened, person)

        for item, document in kept.values():
            assert _answer(_block(session, document, "C1")) == (None, None, None)
            assert item.done_at is None
        assert _answer(_block(session, checks, "D1")) == (None, None, None)
        assert _answer(_block(session, checks, "C2")) == (None, None, None)
        assert _answer(_block(session, checks, "C3"))[0] == "No"
        assert _block(session, checks, "C3").answered_by_user_id == _agent(session).id

    def test_with_none_open_it_writes_nothing(
        self,
        session: DbSession,
        container: ServiceContainer,
        opened: Project,
        project_session: models.Session,
        person: User,
    ) -> None:
        _, document = _bear(
            session,
            container,
            opened,
            project_session,
            "decision",
            "Push the release",
            _pushed_because("irreversible"),
        )

        container.record_service().autopilot_yes(opened, person)

        assert _versions(session, document) == [
            (1, VersionCause.BORN, _pushed_because("irreversible"))
        ]

    @pytest.mark.usefixtures("placing")
    def test_an_item_of_pilots_own_places_the_job_after_each_yes(
        self,
        session: DbSession,
        container: ServiceContainer,
        opened: Project,
        person: User,
    ) -> None:
        brain = _brain(session, opened)
        pushed = [
            _bear(
                session,
                container,
                opened,
                brain,
                "decision",
                "Push the release",
                _pushed_because(because),
            )[0]
            for because in ("auto-pilot-off", "rider")
        ]

        container.record_service().autopilot_yes(opened, person)

        jobs = [_jobs_after(session, item) for item in pushed]
        assert [len(each) for each in jobs] == [1, 1]
        assert [session.get_one(Item, job.id).seq for (job,) in jobs] == [
            pushed[-1].seq + 1,
            pushed[-1].seq + 2,
        ]

    def test_a_registered_documents_yes_owes_its_write_back_and_continues_its_run(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
        person: User,
    ) -> None:
        run = _ended_run(container, project, project_session)
        item, document = _registered(session, container, project, run, PUSH)

        container.record_service().autopilot_yes(project, person)

        assert _done(item)[1:] == ("answered", person.id)
        assert owes_write_back(item, document)
        (work,) = _continuations(session, project)
        assert item.consumed_session_id == work.id
        assert _first_message(session, work) == CONTINUED.format(paths=REGISTERED_PATH)


@pytest.mark.usefixtures("placing")
class TestRecordServiceCallOff:
    """The chat's cancel of an ask Pilot added, on a person's word (DB 297,
    299): the item done `cancelled`, by them, its blocks as they stood, with
    no undo and no job after it; refused on every other item."""

    @pytest.mark.parametrize(
        ("kind", "text"),
        [
            pytest.param("decision", DECISION, id="decision"),
            pytest.param("confirmation", PUSH, id="confirmation"),
            pytest.param("question", QUESTION_DRAFT, id="question"),
            pytest.param("action", ACTION, id="action"),
            pytest.param("document", TWO_ASKS, id="document"),
        ],
    )
    def test_an_ask_pilot_added_is_done_cancelled_by_the_person_its_blocks_as_they_stood(
        self,
        session: DbSession,
        container: ServiceContainer,
        opened: Project,
        person: User,
        engine_events: list[EngineEvent],
        kind: str,
        text: str,
    ) -> None:
        item, document = _bear(
            session, container, opened, _brain(session, opened), kind, "Camp", text
        )
        versions = _versions(session, document)
        records = container.record_service()
        clear_after_commit_callbacks()

        with scoped_session(container):
            records.call_off(item, person)

        assert (item.done_cause_code, item.done_by_user_id) == ("cancelled", person.id)
        assert item.done_at is not None
        assert document.published_text == text
        assert _versions(session, document) == versions
        assert [
            (block.answer, block.done_at)
            for block in session.scalars(
                select(Block).where(Block.document_id == document.id)
            )
        ] == [(None, None)] * len(pilot_dsl.parse(text).blocks)
        assert _jobs_after(session, item) == []
        assert _owed_events(engine_events) == []
        assert ProjectChanged(opened.id) in engine_events
        assert not records.offers_undo(item)
        with pytest.raises(InvalidOperationException) as refused:
            records.undo(item)
        assert refused.value.cause == "an item done as cancelled offers no undo"

    def test_an_answer_given_before_it_stands(
        self,
        session: DbSession,
        container: ServiceContainer,
        opened: Project,
        person: User,
    ) -> None:
        item, document = _bear(
            session,
            container,
            opened,
            _brain(session, opened),
            "document",
            "Camp",
            TWO_ASKS,
        )
        records = container.record_service()
        records.answer(document, "D1", person, "Dome")
        text = document.published_text

        records.call_off(item, person)

        assert item.done_cause_code == "cancelled"
        assert document.published_text == text
        assert _block(session, document, "D1").answer == "Dome"

    def test_it_clears_the_items_fold(
        self,
        session: DbSession,
        container: ServiceContainer,
        opened: Project,
        person: User,
    ) -> None:
        item, _ = _bear(
            session,
            container,
            opened,
            _brain(session, opened),
            "decision",
            "Camp",
            DECISION,
        )
        records = container.record_service()
        records.fold(opened, item, True)

        records.call_off(item, person)

        session.refresh(item)
        assert (item.done_cause_code, item.folded) == ("cancelled", False)

    def test_a_registered_document_is_refused_naming_its_pages_cancel(
        self,
        session: DbSession,
        container: ServiceContainer,
        opened: Project,
        project_session: models.Session,
        person: User,
    ) -> None:
        run = _ended_run(container, opened, project_session)
        asked, document = _registered(session, container, opened, run, TWO_ASKS)

        with pytest.raises(InvalidOperationException) as refused:
            container.record_service().call_off(asked, person)

        assert refused.value.operation == (f"cancel {tree_path(opened, document.path)}")
        assert refused.value.cause == (
            "a document a work item's run registered is called off by the Cancel"
            " on its page, which ends that run"
        )
        assert _done(asked) == (None, None, None)
        assert _done(session.get_one(Item, run.id))[1] == "turn_ended"

    @pytest.mark.parametrize(
        ("kind", "text", "cause"),
        [
            pytest.param(
                "notice",
                NOTICE,
                "a notice asks nothing, and takes its Read",
                id="notice",
            ),
            pytest.param("review", REVIEW, "it is no ask Pilot added", id="review"),
        ],
    )
    def test_a_notice_and_a_review_of_pilots_own_are_refused(
        self,
        session: DbSession,
        container: ServiceContainer,
        opened: Project,
        person: User,
        kind: str,
        text: str,
        cause: str,
    ) -> None:
        item, _ = _bear(
            session, container, opened, _brain(session, opened), kind, "Camp", text
        )

        with pytest.raises(InvalidOperationException) as refused:
            container.record_service().call_off(item, person)

        assert refused.value.cause == cause
        assert _done(item) == (None, None, None)

    def test_an_ask_no_session_of_pilots_own_added_is_refused(
        self,
        session: DbSession,
        container: ServiceContainer,
        opened: Project,
        project_session: models.Session,
        person: User,
    ) -> None:
        item, _ = _bear(
            session, container, opened, project_session, "decision", "Camp", DECISION
        )

        with pytest.raises(InvalidOperationException) as refused:
            container.record_service().call_off(item, person)

        assert refused.value.cause == "it is no ask Pilot added"
        assert _done(item) == (None, None, None)

    def test_pilot_calls_none_off_on_its_own_word(
        self,
        session: DbSession,
        container: ServiceContainer,
        opened: Project,
    ) -> None:
        item, _ = _bear(
            session,
            container,
            opened,
            _brain(session, opened),
            "decision",
            "Camp",
            DECISION,
        )

        with pytest.raises(InvalidOperationException) as refused:
            container.record_service().call_off(item, _agent(session))

        assert refused.value.cause == "Pilot calls off no ask on its own word"
        assert _done(item) == (None, None, None)

    def test_a_done_ask_and_an_archived_projects_are_refused(
        self,
        session: DbSession,
        container: ServiceContainer,
        opened: Project,
        person: User,
    ) -> None:
        brain = _brain(session, opened)
        answered, document = _bear(
            session, container, opened, brain, "decision", "Camp", DECISION
        )
        standing, _ = _bear(session, container, opened, brain, "action", "Key", ACTION)
        records = container.record_service()
        records.answer(
            document,
            "D1",
            person,
            "Tunnel",
            via=AnswerChannel.CHAT,
            session_id=brain.id,
        )

        with pytest.raises(InvalidOperationException) as done:
            records.call_off(answered, person)
        opened.archived = True
        session.flush()
        with pytest.raises(InvalidOperationException) as archived:
            records.call_off(standing, person)

        assert done.value.cause == "the item is done"
        assert answered.done_cause_code == "answered"
        assert archived.value.cause == "its project is archived"
        assert _done(standing) == (None, None, None)

    def test_a_work_item_is_no_ask(
        self,
        session: DbSession,
        container: ServiceContainer,
        opened: Project,
        project_session: models.Session,
        person: User,
    ) -> None:
        run = _ended_run(container, opened, project_session)
        work = session.get_one(Item, run.id)

        with pytest.raises(InvalidOperationException) as refused:
            container.record_service().call_off(work, person)

        assert refused.value.operation == f"cancel item {work.id}"
        assert refused.value.cause == "a work item is no ask"
