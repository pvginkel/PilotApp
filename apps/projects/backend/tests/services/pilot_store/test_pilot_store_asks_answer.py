"""`pilot-store`'s `answer` (TD §4.5, F86), on the project's asks and a draft's, each call that changed the record writing its Effect (F41)."""

import functools

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app.exceptions import InvalidOperationException, RecordNotFoundException
from app.models import Block, Document, Environment, Project, User
from app.models.reference import AnswerChannel, ChatKind, EffectKind, ProjectState
from app.services.container import ServiceContainer
from app.services.session_record_service import read_records
from tests.services.pilot_store.support import (
    CAMP_PLAN,
    DECISION,
    TOOL_USE_ID,
    _admitted,
    _bear,
    _block,
    _brain,
    _chat,
    _effect_record,
    _effects,
    _jobs_after,
    _opened,
    _other_project,
    _registered,
    _service,
    _work,
)

DRAFT = """---
title: Camp
slug: camp
---

```question id=Q1
default: The lake
```
"""


def _draft_block(db: DbSession, draft: Document, local_id: str) -> Block:
    return db.scalars(
        select(Block).where(Block.document_id == draft.id, Block.local_id == local_id)
    ).one()


class TestPilotStoreServiceAnswer:
    def test_the_answer_is_the_persons_through_the_chat_and_its_effect_the_calls(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        person: User,
    ) -> None:
        run = _brain(session, project, environment)
        item = _bear(container, project, run, "document", "Camp plan", CAMP_PLAN)

        line = _service(container).answer(
            _admitted(run),
            f"{item.id}/D1",
            "Dome",
            "ada",
            note="The dome, it stands up in five minutes.",
            to=None,
            tool_use_id=TOOL_USE_ID,
        )

        block = _block(session, item, "D1")
        assert (
            block.answer,
            block.answered_by_user_id,
            block.via_code,
            block.note,
        ) == (
            "Dome",
            person.id,
            AnswerChannel.CHAT,
            "The dome, it stands up in five minutes.",
        )
        assert item.done_at is None
        assert (line.verb, line.label) == ("Answered", "D1 · Camp plan")
        payload = _effect_record(session, run)
        assert payload == {
            "type": "effect",
            "toolUseId": TOOL_USE_ID,
            "effect": {
                "verb": "Answered",
                "label": "D1 · Camp plan",
                "itemId": str(item.id),
                "blockId": f"{item.id}/D1",
            },
        }
        [effect] = _effects(session)
        assert (effect.kind_code, effect.block_id, effect.item_id) == (
            EffectKind.ANSWERED,
            block.id,
            None,
        )

    @pytest.mark.usefixtures("placing")
    def test_the_answer_to_a_one_ask_item_is_its_done_and_places_no_job(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        person: User,
    ) -> None:
        """A close the chat records on a person's behalf is theirs, and the
        chat's own turn carries it out (P-182), which takes the item: no Undo
        after it (D225)."""
        run = _brain(session, project, environment)
        item = _bear(container, project, run, "decision", "Which tent?", DECISION)

        _service(container).answer(
            _admitted(run),
            f"{item.id}/D1",
            "Tunnel",
            "ada",
            note=None,
            to=None,
            tool_use_id=None,
        )

        assert (item.done_cause_code, item.done_by_user_id) == ("answered", person.id)
        assert _effect_record(session, run)["toolUseId"] is None
        assert _jobs_after(session, item) == []
        assert item.consumed_session_id == run.id
        assert container.record_service().offers_undo(item) is False

    def test_a_deferral_the_person_asks_for_is_recorded_with_its_to(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        run = _brain(session, project, environment)
        item = _bear(container, project, run, "document", "Camp plan", CAMP_PLAN)

        _service(container).answer(
            _admitted(run),
            f"{item.id}/Q1",
            "deferred",
            "ada",
            note="Ask again at the site.",
            to="plan",
            tool_use_id=TOOL_USE_ID,
        )

        block = _block(session, item, "Q1")
        assert (block.answer, block.via_code) == ("deferred", AnswerChannel.CHAT)

    def test_a_registered_document_with_no_title_is_named_by_its_file(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        run = _brain(session, project, environment)
        item = _registered(session, container, project, environment)
        assert item.title is None

        line = _service(container).answer(
            _admitted(run),
            f"{item.id}/Q1",
            "The lake",
            "ada",
            note=None,
            to=None,
            tool_use_id=TOOL_USE_ID,
        )

        assert line.label == "Q1 · survey.md"

    def test_a_block_of_another_projects_item_is_not_found(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        person: User,
    ) -> None:
        other = _other_project(session, person)
        theirs = _bear(
            container,
            other,
            _brain(session, other, environment, token="theirs"),
            "decision",
            "Which tent?",
            DECISION,
        )
        run = _brain(session, project, environment)

        with pytest.raises(RecordNotFoundException) as refused:
            _service(container).answer(
                _admitted(run),
                f"{theirs.id}/D1",
                "Dome",
                "ada",
                note=None,
                to=None,
                tool_use_id=TOOL_USE_ID,
            )

        assert refused.value.message == f"Item {theirs.id} was not found"
        assert _block(session, theirs, "D1").answer is None

    def test_a_block_of_an_item_with_no_text_is_not_found(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        run = _brain(session, project, environment)
        work = _work(session, container, project)

        with pytest.raises(RecordNotFoundException) as refused:
            _service(container).answer(
                _admitted(run),
                f"{work.id}/D1",
                "Dome",
                "ada",
                note=None,
                to=None,
                tool_use_id=TOOL_USE_ID,
            )

        assert refused.value.message == f"Block {work.id}/D1 was not found"

    def test_a_block_its_document_does_not_hold_is_not_found(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        run = _brain(session, project, environment)
        item = _bear(container, project, run, "decision", "Which tent?", DECISION)

        with pytest.raises(RecordNotFoundException) as refused:
            _service(container).answer(
                _admitted(run),
                f"{item.id}/D9",
                "Dome",
                "ada",
                note=None,
                to=None,
                tool_use_id=TOOL_USE_ID,
            )

        assert refused.value.message == f"Block {item.id}/D9 was not found"

    @pytest.mark.parametrize("handle", ["nobody", "agent"])
    def test_a_handle_no_person_has_is_not_found_and_nothing_is_recorded(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        handle: str,
    ) -> None:
        run = _brain(session, project, environment)
        item = _bear(container, project, run, "decision", "Which tent?", DECISION)

        with pytest.raises(RecordNotFoundException) as refused:
            _service(container).answer(
                _admitted(run),
                f"{item.id}/D1",
                "Dome",
                handle,
                note=None,
                to=None,
                tool_use_id=TOOL_USE_ID,
            )

        assert refused.value.message == f"Person {handle} was not found"
        assert _block(session, item, "D1").answer is None
        assert _effects(session) == []

    def test_an_answer_the_record_refuses_records_no_effect(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        run = _brain(session, project, environment)
        item = _bear(container, project, run, "document", "Camp plan", CAMP_PLAN)

        with pytest.raises(InvalidOperationException) as refused:
            _service(container).answer(
                _admitted(run),
                f"{item.id}/D1",
                "deferred",
                "ada",
                note=None,
                to=None,
                tool_use_id=TOOL_USE_ID,
            )

        assert refused.value.message.endswith("because `deferred` names no `to`")
        assert _effects(session) == []
        assert read_records(session, run.id, limit=10) == []


class TestPilotStoreServiceAnswerDraft:
    """In a draft's definition chat, `answer` takes the draft's asks by
    `project.md/<local id>` (F47.4, F42.1); nowhere else."""

    def test_in_its_definition_chat_the_drafts_ask_is_answered_into_project_md(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        person: User,
    ) -> None:
        draft = container.document_service().bear_draft(project, DRAFT)
        run = _chat(session, _brain(session, project, environment))

        line = _service(container).answer(
            _admitted(run),
            "project.md/Q1",
            "The lake",
            "ada",
            note="By the water, for the swim.",
            to=None,
            tool_use_id=TOOL_USE_ID,
        )

        block = _draft_block(session, draft, "Q1")
        assert (
            block.answer,
            block.answered_by_user_id,
            block.via_code,
            block.note,
        ) == ("The lake", person.id, AnswerChannel.CHAT, "By the water, for the swim.")
        assert draft.published_text is not None
        assert "answer: The lake\nby: ada\n" in draft.published_text
        assert project.state_code is ProjectState.DRAFT
        assert (line.verb, line.label) == ("Answered", "Q1 · Camp")
        assert _effect_record(session, run) == {
            "type": "effect",
            "toolUseId": TOOL_USE_ID,
            "effect": {
                "verb": "Answered",
                "label": "Q1 · Camp",
                "blockId": "project.md/Q1",
            },
        }
        [effect] = _effects(session)
        assert (effect.kind_code, effect.block_id, effect.item_id) == (
            EffectKind.ANSWERED,
            block.id,
            None,
        )

    def test_a_draft_with_no_title_is_named_by_its_file(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        container.document_service().bear_draft(project, "```question id=Q1\n```\n")
        run = _chat(session, _brain(session, project, environment))

        line = _service(container).answer(
            _admitted(run),
            "project.md/Q1",
            "The lake",
            "ada",
            note=None,
            to=None,
            tool_use_id=TOOL_USE_ID,
        )

        assert line.label == "Q1 · project.md"

    def test_answering_it_again_replaces_the_answer(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        draft = container.document_service().bear_draft(project, DRAFT)
        run = _chat(session, _brain(session, project, environment))
        answer = functools.partial(
            _service(container).answer,
            _admitted(run),
            "project.md/Q1",
            person="ada",
            note=None,
            to=None,
            tool_use_id=None,
        )

        answer(value="The lake")
        answer(value="The forest")

        assert _draft_block(session, draft, "Q1").answer == "The forest"
        assert len(_effects(session)) == 2

    @pytest.mark.parametrize(
        "kind",
        [
            pytest.param(ChatKind.PROJECT, id="the project's chat"),
            pytest.param(ChatKind.DEFINITION, id="its definition chat past Create"),
        ],
    )
    def test_past_create_no_chat_answers_the_drafts_ask(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        kind: ChatKind,
    ) -> None:
        draft = container.document_service().bear_draft(project, DRAFT)
        run = _chat(session, _brain(session, project, environment), kind)
        _opened(session, project)

        with pytest.raises(InvalidOperationException) as refused:
            _service(container).answer(
                _admitted(run),
                "project.md/Q1",
                "The lake",
                "ada",
                note=None,
                to=None,
                tool_use_id=TOOL_USE_ID,
            )

        assert refused.value.message == (
            "Cannot answer block project.md/Q1 because `project.md` takes answers"
            " in its draft's definition chat alone"
        )
        assert _draft_block(session, draft, "Q1").answer is None
        assert _effects(session) == []

    def test_a_job_answers_no_ask_of_the_draft(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        draft = container.document_service().bear_draft(project, DRAFT)
        run = _brain(session, project, environment, "job")

        with pytest.raises(InvalidOperationException):
            _service(container).answer(
                _admitted(run),
                "project.md/Q1",
                "The lake",
                "ada",
                note=None,
                to=None,
                tool_use_id=TOOL_USE_ID,
            )

        assert _draft_block(session, draft, "Q1").answer is None

    def test_an_ask_the_draft_does_not_hold_is_not_found_by_its_name(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        container.document_service().bear_draft(project, DRAFT)
        run = _chat(session, _brain(session, project, environment))

        with pytest.raises(RecordNotFoundException) as refused:
            _service(container).answer(
                _admitted(run),
                "project.md/Q9",
                "The lake",
                "ada",
                note=None,
                to=None,
                tool_use_id=TOOL_USE_ID,
            )

        assert refused.value.message == "Block project.md/Q9 was not found"
        assert _effects(session) == []

    def test_the_record_refuses_an_answer_of_an_archived_draft(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        draft = container.document_service().bear_draft(project, DRAFT)
        run = _chat(session, _brain(session, project, environment))
        project.archived = True
        session.flush()

        with pytest.raises(InvalidOperationException) as refused:
            _service(container).answer(
                _admitted(run),
                "project.md/Q1",
                "The lake",
                "ada",
                note=None,
                to=None,
                tool_use_id=TOOL_USE_ID,
            )

        assert refused.value.message.endswith("because its project is archived")
        assert _draft_block(session, draft, "Q1").answer is None
        assert _effects(session) == []
