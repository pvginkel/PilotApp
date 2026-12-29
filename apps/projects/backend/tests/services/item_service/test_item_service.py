"""What a person does to an item on the timeline, by the item's id and a
block's local id (F30.7): each the record's own write (F32.4), its refusals
the caller's; and a person's request of a wait (F27.3)."""

import uuid

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app import models
from app.exceptions import InvalidOperationException, RecordNotFoundException
from app.models import Document, Item, Project, ProjectTransition, User, WaitFiring
from app.models.reference import FiringCause, ProjectState, TransitionKind
from app.schemas.testing_record import InventedProjectCreateSchema
from app.services.auth_service import AuthContext
from app.services.container import ServiceContainer
from tests.services.item_service.support import ACTION, ADA, NEWCOMER, NO_HANDLE, _block
from tests.support.people import put_person

DECISION = """---
title: Which tent?
---

```decision id=D1
options:
  - Dome
  - Tunnel
```
"""


RECOMMENDED = """---
title: Camp plan
---

```decision id=D1
options:
  - Dome
  - Tunnel
recommend: Dome
```

```question id=Q1
default: The lake
```
"""


NOTICE = "---\ntitle: The palette\n---\n\nBlue and green.\n"


def _bear(
    container: ServiceContainer,
    project: Project,
    project_session: models.Session,
    kind: str,
    text: str,
) -> Item:
    return container.document_service().bear_item(
        project, kind, "Which tent?", project_session, text
    )


def _ben(container: ServiceContainer) -> AuthContext:
    """A second person, signed in."""
    ben = put_person(container, "ben", "Ben Example")
    return AuthContext(
        subject=ben.subject, email=None, name="Ben Example", roles={"editor"}
    )


def _work(
    session: DbSession, project: Project, project_session: models.Session
) -> Item:
    """An open work item, which has no text."""
    item = Item(
        project_id=project.id,
        seq=1,
        kind_code="work",
        title="Build the camp",
        created_by_session_id=project_session.id,
    )
    session.add(item)
    session.flush()
    return item


@pytest.mark.usefixtures("person")
class TestItemServiceAnswer:
    def test_the_callers_answer_and_note_are_the_records(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
        person: User,
    ) -> None:
        item = _bear(container, project, project_session, "decision", DECISION)

        container.item_service().answer(ADA, item.id, "D1", "Tunnel", "More room.")

        block = _block(session, item, "D1")
        assert (block.answer, block.by, block.note, block.via) == (
            "Tunnel",
            "ada",
            "More room.",
            "app",
        )
        assert (item.done_cause_code, item.done_by_user_id) == ("answered", person.id)

    def test_an_item_for_another_person_is_answered(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
    ) -> None:
        put_person(container, "ben", "Ben Example")
        item = _bear(
            container,
            project,
            project_session,
            "decision",
            DECISION.replace("title: Which tent?", "title: Which tent?\nfor: ben"),
        )

        container.item_service().answer(ADA, item.id, "D1", "Dome", None)

        assert _block(session, item, "D1").by == "ada"

    def test_an_unknown_item_is_not_found(self, container: ServiceContainer) -> None:
        unknown = uuid.uuid4()

        with pytest.raises(RecordNotFoundException) as missing:
            container.item_service().answer(ADA, unknown, "D1", "Dome", None)

        assert missing.value.message == f"Item {unknown} was not found"

    def test_a_block_the_item_lacks_is_not_found(
        self,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
    ) -> None:
        item = _bear(container, project, project_session, "decision", DECISION)

        with pytest.raises(RecordNotFoundException) as missing:
            container.item_service().answer(ADA, item.id, "D9", "Dome", None)

        assert missing.value.message == f"Block {item.id}/D9 was not found"

    def test_a_work_item_has_no_block(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
    ) -> None:
        item = _work(session, project, project_session)

        with pytest.raises(RecordNotFoundException) as missing:
            container.item_service().answer(ADA, item.id, "D1", "Dome", None)

        assert missing.value.message == f"Block {item.id}/D1 was not found"

    def test_the_opening_has_no_block(
        self, container: ServiceContainer, project: Project, person: User
    ) -> None:
        opening = container.document_service().bear_opening(
            project, "Which tent?", person, DECISION
        )

        with pytest.raises(RecordNotFoundException) as missing:
            container.item_service().answer(ADA, opening.id, "D1", "Dome", None)

        assert missing.value.message == f"Block {opening.id}/D1 was not found"

    def test_a_caller_without_a_handle_is_refused(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
    ) -> None:
        item = _bear(container, project, project_session, "decision", DECISION)

        with pytest.raises(InvalidOperationException) as refused:
            container.item_service().answer(NEWCOMER, item.id, "D1", "Dome", None)

        assert refused.value.cause == NO_HANDLE
        assert _block(session, item, "D1").answer is None

    def test_the_records_refusal_reaches_the_caller(
        self,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
    ) -> None:
        item = _bear(container, project, project_session, "decision", DECISION)
        container.item_service().answer(ADA, item.id, "D1", "Dome", None)

        with pytest.raises(InvalidOperationException) as refused:
            container.item_service().answer(ADA, item.id, "D1", "Tunnel", None)

        assert refused.value.cause == "the item is done"

    def test_the_same_answer_sent_again_is_taken_as_done(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
        person: User,
    ) -> None:
        item = _bear(container, project, project_session, "decision", DECISION)
        items = container.item_service()
        items.answer(ADA, item.id, "D1", "Dome", "More room.")
        answered = session.get_one(Document, item.id).published_text
        done = item.done_at

        items.answer(ADA, item.id, "D1", "Dome", "More room.")

        assert session.get_one(Document, item.id).published_text == answered
        assert (item.done_at, item.done_by_user_id) == (done, person.id)

    def test_the_same_answer_by_another_person_is_refused(
        self,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
    ) -> None:
        item = _bear(container, project, project_session, "decision", DECISION)
        container.item_service().answer(ADA, item.id, "D1", "Dome", None)

        with pytest.raises(InvalidOperationException) as refused:
            container.item_service().answer(
                _ben(container), item.id, "D1", "Dome", None
            )

        assert refused.value.cause == "the item is done"


@pytest.mark.usefixtures("person")
class TestItemServiceDoneAction:
    def test_done_with_the_paste_back_is_the_records(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
        person: User,
    ) -> None:
        item = _bear(container, project, project_session, "action", ACTION)

        container.item_service().done_action(ADA, item.id, "A1", "Stored at kv/camp")

        block = _block(session, item, "A1")
        assert (block.by, block.note) == ("ada", "Stored at kv/camp")
        assert block.done is not None
        assert (item.done_cause_code, item.done_by_user_id) == ("answered", person.id)

    def test_an_unknown_item_is_not_found(self, container: ServiceContainer) -> None:
        unknown = uuid.uuid4()

        with pytest.raises(RecordNotFoundException) as missing:
            container.item_service().done_action(ADA, unknown, "A1", None)

        assert missing.value.message == f"Item {unknown} was not found"

    def test_a_work_item_has_no_block(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
    ) -> None:
        item = _work(session, project, project_session)

        with pytest.raises(RecordNotFoundException) as missing:
            container.item_service().done_action(ADA, item.id, "A1", None)

        assert missing.value.message == f"Block {item.id}/A1 was not found"

    def test_a_caller_without_a_handle_is_refused(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
    ) -> None:
        item = _bear(container, project, project_session, "action", ACTION)

        with pytest.raises(InvalidOperationException) as refused:
            container.item_service().done_action(NEWCOMER, item.id, "A1", None)

        assert refused.value.cause == NO_HANDLE
        assert _block(session, item, "A1").done is None

    def test_the_records_refusal_reaches_the_caller(
        self,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
    ) -> None:
        item = _bear(container, project, project_session, "decision", DECISION)

        with pytest.raises(InvalidOperationException) as refused:
            container.item_service().done_action(ADA, item.id, "D1", None)

        assert refused.value.cause == "block D1 is a decision, not an action"


@pytest.mark.usefixtures("person")
class TestItemServiceDone:
    def test_done_records_the_recommendations(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
        person: User,
    ) -> None:
        item = _bear(container, project, project_session, "document", RECOMMENDED)

        container.item_service().done(ADA, item.id)

        assert [
            (block.answer, block.by, block.via)
            for block in (_block(session, item, "D1"), _block(session, item, "Q1"))
        ] == [("Dome", "ada", "recommended"), ("The lake", "ada", "recommended")]
        assert (item.done_cause_code, item.done_by_user_id) == ("marked", person.id)

    def test_an_unknown_item_is_not_found(self, container: ServiceContainer) -> None:
        unknown = uuid.uuid4()

        with pytest.raises(RecordNotFoundException) as missing:
            container.item_service().done(ADA, unknown)

        assert missing.value.message == f"Item {unknown} was not found"

    def test_a_caller_without_a_handle_is_refused(
        self,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
    ) -> None:
        item = _bear(container, project, project_session, "document", RECOMMENDED)

        with pytest.raises(InvalidOperationException) as refused:
            container.item_service().done(NEWCOMER, item.id)

        assert refused.value.cause == NO_HANDLE
        assert item.done_at is None

    def test_the_records_refusal_reaches_the_caller(
        self,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
    ) -> None:
        item = _bear(container, project, project_session, "decision", DECISION)

        with pytest.raises(InvalidOperationException) as refused:
            container.item_service().done(ADA, item.id)

        assert refused.value.cause == "a decision item is not done by Done"


@pytest.mark.usefixtures("person")
class TestItemServiceMarks:
    @pytest.mark.parametrize(
        ("kind", "mark"), [("notice", "read"), ("review", "reviewed")]
    )
    def test_a_mark_is_the_records(
        self,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
        person: User,
        kind: str,
        mark: str,
    ) -> None:
        item = _bear(container, project, project_session, kind, NOTICE)

        getattr(container.item_service(), mark)(ADA, item.id)

        assert (item.done_cause_code, item.done_by_user_id) == ("marked", person.id)

    @pytest.mark.parametrize("mark", ["read", "reviewed"])
    def test_an_unknown_item_is_not_found(
        self, container: ServiceContainer, mark: str
    ) -> None:
        unknown = uuid.uuid4()

        with pytest.raises(RecordNotFoundException) as missing:
            getattr(container.item_service(), mark)(ADA, unknown)

        assert missing.value.message == f"Item {unknown} was not found"

    @pytest.mark.parametrize(
        ("kind", "mark"), [("notice", "read"), ("review", "reviewed")]
    )
    def test_a_caller_without_a_handle_is_refused(
        self,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
        kind: str,
        mark: str,
    ) -> None:
        item = _bear(container, project, project_session, kind, NOTICE)

        with pytest.raises(InvalidOperationException) as refused:
            getattr(container.item_service(), mark)(NEWCOMER, item.id)

        assert refused.value.cause == NO_HANDLE
        assert item.done_at is None

    @pytest.mark.parametrize(
        ("kind", "mark", "cause"),
        [
            ("review", "read", "a review item is not marked Read"),
            ("notice", "reviewed", "a notice item is not marked Reviewed"),
        ],
    )
    def test_the_records_refusal_reaches_the_caller(
        self,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
        kind: str,
        mark: str,
        cause: str,
    ) -> None:
        item = _bear(container, project, project_session, kind, NOTICE)

        with pytest.raises(InvalidOperationException) as refused:
            getattr(container.item_service(), mark)(ADA, item.id)

        assert refused.value.cause == cause


@pytest.mark.usefixtures("person")
class TestItemServiceUndo:
    def test_undo_opens_the_item_and_clears_its_answer(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
    ) -> None:
        item = _bear(container, project, project_session, "decision", DECISION)
        container.item_service().answer(ADA, item.id, "D1", "Dome", None)

        container.item_service().undo(item.id)

        assert (item.done_at, item.done_cause_code, item.done_by_user_id) == (
            None,
            None,
            None,
        )
        assert _block(session, item, "D1").answer is None

    def test_an_unknown_item_is_not_found(self, container: ServiceContainer) -> None:
        unknown = uuid.uuid4()

        with pytest.raises(RecordNotFoundException) as missing:
            container.item_service().undo(unknown)

        assert missing.value.message == f"Item {unknown} was not found"

    def test_the_records_refusal_reaches_the_caller(
        self,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
    ) -> None:
        item = _bear(container, project, project_session, "decision", DECISION)

        with pytest.raises(InvalidOperationException) as refused:
            container.item_service().undo(item.id)

        assert refused.value.cause == "the item is not done"


def _finished(session: DbSession, container: ServiceContainer) -> tuple[Project, Item]:
    """An open project of ada's finished by her, and its archive question."""
    made = container.test_data_service().project(
        InventedProjectCreateSchema.model_validate({"name": "Camp", "members": ["ada"]})
    )
    container.project_service().transition(ADA, made.id, TransitionKind.FINISHED)
    question = session.scalars(
        select(Item).where(
            Item.project_id == made.id, Item.kind_code == "archive_question"
        )
    ).one()
    return made, question


def _transitions(session: DbSession, project: Project) -> list[tuple[str, object]]:
    return [
        (transition.kind_code, transition.by_user_id)
        for transition in session.scalars(
            select(ProjectTransition)
            .where(ProjectTransition.project_id == project.id)
            .order_by(ProjectTransition.at, ProjectTransition.id)
        )
    ]


@pytest.mark.usefixtures("person")
class TestItemServiceArchiveQuestion:
    """The archive question's Archive archives the project by the person who
    answered, in the same act; its Keep keeps it finished (DB 265)."""

    def test_archive_answers_it_and_archives_the_project_by_the_caller(
        self, session: DbSession, container: ServiceContainer, person: User
    ) -> None:
        made, question = _finished(session, container)

        container.item_service().answer(ADA, question.id, "D1", "Archive", None)

        assert (question.done_cause_code, question.done_by_user_id) == (
            "answered",
            person.id,
        )
        assert _block(session, question, "D1").answer == "Archive"
        assert (made.state_code, made.archived) == (ProjectState.FINISHED, True)
        assert _transitions(session, made)[-1] == (
            TransitionKind.ARCHIVED,
            person.id,
        )

    def test_keep_answers_it_and_the_project_stays_finished(
        self, session: DbSession, container: ServiceContainer, person: User
    ) -> None:
        made, question = _finished(session, container)
        before = _transitions(session, made)

        container.item_service().answer(ADA, question.id, "D1", "Keep", None)

        assert (question.done_cause_code, question.done_by_user_id) == (
            "answered",
            person.id,
        )
        assert (made.state_code, made.archived) == (ProjectState.FINISHED, False)
        assert _transitions(session, made) == before

    def test_archive_on_an_answered_question_is_refused_and_archives_nothing(
        self, session: DbSession, container: ServiceContainer
    ) -> None:
        made, question = _finished(session, container)
        container.item_service().answer(ADA, question.id, "D1", "Keep", None)
        before = _transitions(session, made)

        with pytest.raises(InvalidOperationException) as refused:
            container.item_service().answer(ADA, question.id, "D1", "Archive", None)

        assert refused.value.cause == "the item is done"
        assert made.archived is False
        assert _transitions(session, made) == before

    def test_archive_sent_again_by_who_answered_is_taken_as_done(
        self, session: DbSession, container: ServiceContainer, person: User
    ) -> None:
        made, question = _finished(session, container)
        items = container.item_service()
        items.answer(ADA, question.id, "D1", "Archive", None)
        before = _transitions(session, made)
        answered = session.get_one(Document, question.id).published_text
        done = question.done_at

        items.answer(ADA, question.id, "D1", "Archive", None)

        assert (made.state_code, made.archived) == (ProjectState.FINISHED, True)
        assert _transitions(session, made) == before
        assert session.get_one(Document, question.id).published_text == answered
        assert (question.done_at, question.done_by_user_id) == (done, person.id)

    def test_archive_sent_again_by_another_person_is_refused(
        self, session: DbSession, container: ServiceContainer
    ) -> None:
        made, question = _finished(session, container)
        container.item_service().answer(ADA, question.id, "D1", "Archive", None)
        before = _transitions(session, made)

        with pytest.raises(InvalidOperationException) as refused:
            container.item_service().answer(
                _ben(container), question.id, "D1", "Archive", None
            )

        assert refused.value.cause == "the item is done"
        assert _transitions(session, made) == before

    def test_archive_with_another_note_on_an_archived_question_is_refused(
        self, session: DbSession, container: ServiceContainer
    ) -> None:
        made, question = _finished(session, container)
        container.item_service().answer(ADA, question.id, "D1", "Archive", None)
        before = _transitions(session, made)

        with pytest.raises(InvalidOperationException) as refused:
            container.item_service().answer(
                ADA, question.id, "D1", "Archive", "For good."
            )

        assert refused.value.cause == "the item is done"
        assert _transitions(session, made) == before

    def test_keep_sent_again_by_who_answered_is_taken_as_done(
        self, session: DbSession, container: ServiceContainer, person: User
    ) -> None:
        made, question = _finished(session, container)
        items = container.item_service()
        items.answer(ADA, question.id, "D1", "Keep", None)
        before = _transitions(session, made)
        done = question.done_at

        items.answer(ADA, question.id, "D1", "Keep", None)

        assert (made.state_code, made.archived) == (ProjectState.FINISHED, False)
        assert _transitions(session, made) == before
        assert (question.done_at, question.done_by_user_id) == (done, person.id)

    def test_archive_on_a_block_the_question_lacks_is_not_found(
        self, session: DbSession, container: ServiceContainer
    ) -> None:
        made, question = _finished(session, container)

        with pytest.raises(RecordNotFoundException) as missing:
            container.item_service().answer(ADA, question.id, "D9", "Archive", None)

        assert missing.value.message == f"Block {question.id}/D9 was not found"
        assert (question.done_at, made.archived) == (None, False)

    def test_archive_keeps_its_note(
        self, session: DbSession, container: ServiceContainer
    ) -> None:
        _made, question = _finished(session, container)

        container.item_service().answer(
            ADA, question.id, "D1", "Archive", "Done with it."
        )

        block = _block(session, question, "D1")
        assert (block.answer, block.by, block.note, block.via) == (
            "Archive",
            "ada",
            "Done with it.",
            "app",
        )


def _card_wait(
    session: DbSession,
    container: ServiceContainer,
    project: Project,
    project_session: models.Session,
) -> Item:
    """An open card wait of `project`'s, opened."""
    project.state_code = ProjectState.OPEN
    project.slug = "camp"
    project.name = "Camp"
    session.flush()
    return container.wait_service().add_card_wait(
        project, project_session, "SR-4 is done", ["SR-4"], ["Done"], None
    )


@pytest.mark.usefixtures("person")
class TestItemServiceRequest:
    """A person's request of a wait, its head's button (F27.3)."""

    def test_the_request_fires_the_wait_by_the_caller(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
        person: User,
    ) -> None:
        wait = _card_wait(session, container, project, project_session)

        container.item_service().request(ADA, wait.id)

        assert [
            (firing.cause_code, firing.requested_by_user_id)
            for firing in session.scalars(
                select(WaitFiring).where(WaitFiring.wait_id == wait.id)
            )
        ] == [(FiringCause.REQUESTED, person.id)]

    def test_an_unknown_item_is_not_found(self, container: ServiceContainer) -> None:
        unknown = uuid.uuid4()

        with pytest.raises(RecordNotFoundException) as missing:
            container.item_service().request(ADA, unknown)

        assert missing.value.message == f"Item {unknown} was not found"

    def test_a_caller_without_a_handle_is_refused(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
    ) -> None:
        wait = _card_wait(session, container, project, project_session)

        with pytest.raises(InvalidOperationException) as refused:
            container.item_service().request(NEWCOMER, wait.id)

        assert refused.value.cause == NO_HANDLE
        assert session.scalars(select(WaitFiring)).all() == []

    def test_the_wait_s_refusal_reaches_the_caller(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
    ) -> None:
        wait = _card_wait(session, container, project, project_session)
        container.item_service().request(ADA, wait.id)

        with pytest.raises(InvalidOperationException) as refused:
            container.item_service().request(ADA, wait.id)

        assert refused.value.cause == "Pilot is checking"
