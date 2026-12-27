"""A work item's place (DB Work, decision 44): the claimed actions and the blocks it is named for."""

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app import models
from app.engine.paths import tree_path
from app.exceptions import InvalidOperationException, RecordNotFoundException
from app.models import Project, User
from app.services.container import ServiceContainer
from tests.engine.record.support import (
    ACTION,
    CLAIMED,
    CLAIMED_ACTION,
    DECISION,
    RECOMMENDED,
    SETTLED_ONE_BLOCK,
    SURVEY_PATH,
    TWO_ASKS,
    _bear,
    _block,
    _brain,
    _registered,
    _work_item,
)


class TestRecordServiceClaims:
    """The claimed actions a work item is named for at its `add_item`: open
    actions of registered documents of its project or of its items of
    Pilot's own (DB 261, widened by D224), one Claim Assignment each, never
    changed (DB 260; decision 64)."""

    def test_open_actions_a_claim_among_them_are_given_to_the_work_item(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
    ) -> None:
        claimed, _ = _registered(session, container, project, project_session, CLAIMED)
        unclaimed, _ = _registered(
            session, container, project, project_session, ACTION, SURVEY_PATH
        )
        records = container.record_service()
        blocks = records.claimable(
            project, [f"{unclaimed.id}/A1", f"{claimed.id}/A1"], "add a work item"
        )
        work = _work_item(session, container, project)

        records.give(project, work, blocks)

        assert [(block.document_id, block.local_id) for block in blocks] == [
            (unclaimed.id, "A1"),
            (claimed.id, "A1"),
        ]
        assert sorted(
            session.scalars(
                select(models.ClaimAssignment.block_id).where(
                    models.ClaimAssignment.work_id == work.id
                )
            )
        ) == sorted(block.id for block in blocks)

    def test_with_none_named_nothing_is_given(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
    ) -> None:
        records = container.record_service()
        work = _work_item(session, container, project)

        records.give(project, work, records.claimable(project, [], "add a work item"))

        assert session.scalars(select(models.ClaimAssignment)).all() == []

    @pytest.mark.parametrize(
        ("name", "cause"),
        [
            pytest.param(
                "decision",
                "block D1 of {path} is a decision, not an action",
                id="no-action",
            ),
            pytest.param(
                "done",
                "action A1 of {path} is answered",
                id="action-done",
            ),
            pytest.param(
                "deferred",
                "action A1 of {path} is answered",
                id="action-deferred",
            ),
            pytest.param("twice", "it names action A1 of {path} twice", id="twice"),
        ],
    )
    def test_a_block_that_is_no_open_action_is_refused(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
        name: str,
        cause: str,
    ) -> None:
        texts = {
            "decision": CLAIMED,
            "done": SETTLED_ONE_BLOCK["claimed-and-done"],
            "deferred": (
                "```action id=A1\nanswer: deferred\nby: agent\n"
                "at: 2026-10-12T09:30:00Z\nto: plan\n```\n"
            ),
            "twice": ACTION,
        }
        item, document = _registered(
            session, container, project, project_session, texts[name]
        )
        local_id = "D1" if name == "decision" else "A1"
        named = [f"{item.id}/{local_id}"]
        if name == "twice":
            named.append(f"{str(item.id).upper()}/A1")

        with pytest.raises(InvalidOperationException) as refused:
            container.record_service().claimable(project, named, "add a work item")

        assert refused.value.message == (
            "Cannot add a work item because "
            + cause.format(path=tree_path(project, document.path))
        )

    def test_an_item_neither_registered_nor_pilots_own_done_or_unread_is_refused(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
        person: User,
    ) -> None:
        """A worker's item it did not register is neither."""
        unregistered, _ = _bear(
            session,
            container,
            project,
            project_session,
            "action",
            "Rotate the CI token",
            ACTION,
        )
        done, done_document = _registered(
            session, container, project, project_session, ACTION
        )
        container.record_service().done_action(done_document, "A1", person)
        unread = (
            container.document_service()
            .register(project, project_session, SURVEY_PATH)
            .item
        )
        records = container.record_service()

        refusals = []
        for item in (unregistered, done, unread):
            with pytest.raises(InvalidOperationException) as refused:
                records.claimable(project, [f"{item.id}/A1"], "add a work item")
            refusals.append(refused.value.cause)

        assert refusals == [
            f"item {unregistered.id} is neither a registered document nor an item"
            " of Pilot's own: Pilot claims an action of a worker's document or of"
            " its own item",
            f"{tree_path(project, done_document.path)} is done",
            "its file has not been read yet: it is read at the end of the turn"
            " that registered it",
        ]

    def test_open_actions_of_an_item_of_pilots_own_are_given_to_the_work_item(
        self,
        session: DbSession,
        container: ServiceContainer,
        opened: Project,
    ) -> None:
        brain = _brain(session, opened)
        claimed, claimed_document = _bear(
            session, container, opened, brain, "action", "Rotate", CLAIMED_ACTION
        )
        unclaimed, unclaimed_document = _bear(
            session, container, opened, brain, "action", "Key", ACTION
        )
        records = container.record_service()
        blocks = records.claimable(
            opened, [f"{claimed.id}/A1", f"{unclaimed.id}/A1"], "add a work item"
        )
        work = _work_item(session, container, opened)

        records.give(opened, work, blocks)

        assert [block.id for block in blocks] == [
            _block(session, claimed_document, "A1").id,
            _block(session, unclaimed_document, "A1").id,
        ]
        assert sorted(
            session.scalars(
                select(models.ClaimAssignment.block_id).where(
                    models.ClaimAssignment.work_id == work.id
                )
            )
        ) == sorted(block.id for block in blocks)

    @pytest.mark.usefixtures("placing")
    def test_an_item_of_pilots_own_that_is_done_or_no_open_action_is_refused(
        self,
        session: DbSession,
        container: ServiceContainer,
        opened: Project,
        person: User,
    ) -> None:
        brain = _brain(session, opened)
        done, done_document = _bear(
            session, container, opened, brain, "action", "Key", ACTION
        )
        container.record_service().done_action(done_document, "A1", person)
        decision, decision_document = _bear(
            session, container, opened, brain, "decision", "Tent", DECISION
        )
        records = container.record_service()

        refusals = []
        for item, local_id in ((done, "A1"), (decision, "D1")):
            with pytest.raises(InvalidOperationException) as refused:
                records.claimable(opened, [f"{item.id}/{local_id}"], "add a work item")
            refusals.append(refused.value.cause)

        assert refusals == [
            f"{tree_path(opened, done_document.path)} is done",
            f"block D1 of {tree_path(opened, decision_document.path)} is a"
            " decision, not an action",
        ]

    def test_an_item_of_another_project_or_a_block_it_lacks_is_not_found(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
        person: User,
    ) -> None:
        other = Project(created_by_user_id=person.id)
        session.add(other)
        session.flush()
        mine, _ = _registered(session, container, project, project_session, ACTION)
        records = container.record_service()

        with pytest.raises(RecordNotFoundException) as not_theirs:
            records.claimable(other, [f"{mine.id}/A1"], "add a work item")
        with pytest.raises(RecordNotFoundException) as no_block:
            records.claimable(project, [f"{mine.id}/A9"], "add a work item")

        assert not_theirs.value.message == f"Item {mine.id} was not found"
        assert no_block.value.message == f"Block {mine.id}/A9 was not found"


class TestRecordServiceResearches:
    """The blocks a work item is named for at its `add_item` as checking a
    fact their answers rest on: blocks with neither an answer nor a `done` of
    open registered documents of its project (DB 293), one Research
    Assignment each, never changed (DB 292; decision 71)."""

    def test_unanswered_blocks_of_any_kind_are_researched_by_the_work_item(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
    ) -> None:
        asks, _ = _registered(session, container, project, project_session, TWO_ASKS)
        action, _ = _registered(
            session, container, project, project_session, ACTION, SURVEY_PATH
        )
        records = container.record_service()
        blocks = records.researchable(
            project,
            [f"{asks.id}/Q1", f"{action.id}/A1", f"{asks.id}/D1"],
            "add a work item",
        )
        work = _work_item(session, container, project, "Checking the hosts")

        records.research(project, work, blocks)

        assert [(block.document_id, block.local_id) for block in blocks] == [
            (asks.id, "Q1"),
            (action.id, "A1"),
            (asks.id, "D1"),
        ]
        assert sorted(
            session.scalars(
                select(models.ResearchAssignment.block_id).where(
                    models.ResearchAssignment.work_id == work.id
                )
            )
        ) == sorted(block.id for block in blocks)
        assert session.scalars(select(models.ClaimAssignment)).all() == []

    def test_with_none_named_nothing_is_researched(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
    ) -> None:
        records = container.record_service()
        work = _work_item(session, container, project)

        records.research(
            project, work, records.researchable(project, [], "add a work item")
        )

        assert session.scalars(select(models.ResearchAssignment)).all() == []

    @pytest.mark.parametrize(
        ("name", "local_id", "cause"),
        [
            pytest.param(
                "answered", "D1", "block D1 of {path} is answered", id="answered"
            ),
            pytest.param(
                "claimed", "A1", "block A1 of {path} is answered", id="claimed"
            ),
            pytest.param(
                "deferred", "Q1", "block Q1 of {path} is answered", id="deferred"
            ),
            pytest.param("done", "A1", "block A1 of {path} is done", id="done"),
            pytest.param(
                "twice", "Q1", "it names block Q1 of {path} twice", id="twice"
            ),
        ],
    )
    def test_a_block_that_is_answered_or_done_is_refused(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
        name: str,
        local_id: str,
        cause: str,
    ) -> None:
        texts = {
            "answered": SETTLED_ONE_BLOCK["answered"],
            "claimed": CLAIMED_ACTION,
            "deferred": SETTLED_ONE_BLOCK["deferred"],
            "done": SETTLED_ONE_BLOCK["claimed-and-done"],
            "twice": TWO_ASKS,
        }
        item, document = _registered(
            session, container, project, project_session, texts[name]
        )
        named = [f"{item.id}/{local_id}"]
        if name == "twice":
            named.append(f"{str(item.id).upper()}/{local_id}")

        with pytest.raises(InvalidOperationException) as refused:
            container.record_service().researchable(project, named, "add a work item")

        assert refused.value.message == (
            "Cannot add a work item because "
            + cause.format(path=tree_path(project, document.path))
        )

    def test_an_item_no_registered_document_done_or_unread_is_refused(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
        person: User,
    ) -> None:
        pilots, _ = _bear(
            session,
            container,
            project,
            project_session,
            "decision",
            "Which tent?",
            DECISION,
        )
        done, done_document = _registered(
            session, container, project, project_session, RECOMMENDED
        )
        container.record_service().done(done, person)
        unread = (
            container.document_service()
            .register(project, project_session, SURVEY_PATH)
            .item
        )
        records = container.record_service()

        refusals = []
        for item in (pilots, done, unread):
            with pytest.raises(InvalidOperationException) as refused:
                records.researchable(project, [f"{item.id}/D1"], "add a work item")
            refusals.append(refused.value.cause)

        assert refusals == [
            f"item {pilots.id} is no registered document: Pilot researches a block"
            " of a worker's document",
            f"{tree_path(project, done_document.path)} is done",
            "its file has not been read yet: it is read at the end of the turn"
            " that registered it",
        ]

    def test_an_item_of_pilots_own_is_refused(
        self,
        session: DbSession,
        container: ServiceContainer,
        opened: Project,
    ) -> None:
        """Researches stay on registered documents (D224)."""
        item, _ = _bear(
            session,
            container,
            opened,
            _brain(session, opened),
            "decision",
            "Tent",
            DECISION,
        )

        with pytest.raises(InvalidOperationException) as refused:
            container.record_service().researchable(
                opened, [f"{item.id}/D1"], "add a work item"
            )

        assert refused.value.cause == (
            f"item {item.id} is no registered document: Pilot researches a block"
            " of a worker's document"
        )

    def test_an_item_of_another_project_or_a_block_it_lacks_is_not_found(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
        person: User,
    ) -> None:
        other = Project(created_by_user_id=person.id)
        session.add(other)
        session.flush()
        mine, _ = _registered(session, container, project, project_session, TWO_ASKS)
        records = container.record_service()

        with pytest.raises(RecordNotFoundException) as not_theirs:
            records.researchable(other, [f"{mine.id}/D1"], "add a work item")
        with pytest.raises(RecordNotFoundException) as no_block:
            records.researchable(project, [f"{mine.id}/Q9"], "add a work item")

        assert not_theirs.value.message == f"Item {mine.id} was not found"
        assert no_block.value.message == f"Block {mine.id}/Q9 was not found"
