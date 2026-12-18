"""`pilot-store`'s `mark` and `cancel_ask` (TD §4.5, F86), on an ask and on a wait, each call that changed the record writing its Effect (F41)."""

from typing import Any

import pytest
from sqlalchemy.orm import Session as DbSession

from app import models
from app.exceptions import InvalidOperationException, RecordNotFoundException
from app.models import Environment, Item, Project, User, Wait
from app.models.reference import EffectKind
from app.services.container import ServiceContainer
from app.utils.after_commit import clear_after_commit_callbacks
from tests.services.pilot_store.support import (
    CAMP_PLAN,
    DECISION,
    NOTICE,
    SETTLED_PLAN,
    TOOL_USE_ID,
    _admitted,
    _bear,
    _block,
    _brain,
    _effect_record,
    _effects,
    _jobs_after,
    _other_project,
    _pilot,
    _registered,
    _service,
    _work,
)
from tests.support.debriefs import placed_notice

REVIEW = """---
title: Camp survey
---

The lake and the forest compared.
"""


ONE_BLOCK_SETTLED = """```question id=Q1
answer: deferred
by: agent
at: 2026-10-12T09:30:00Z
to: plan
```
"""


ONE_BLOCK_CLAIMED = """```action id=A1
answer: Pilot does it
by: agent
at: 2026-10-12T09:30:00Z
```
"""


class TestPilotStoreServiceMark:
    @pytest.mark.usefixtures("placing")
    def test_done_for_a_person_takes_the_recommendations_and_is_their_mark(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        person: User,
    ) -> None:
        run = _brain(session, project, environment)
        item = _bear(container, project, run, "document", "Camp plan", CAMP_PLAN)

        line = _service(container).mark(
            _admitted(run), item.id, "done", "ada", TOOL_USE_ID
        )

        assert (item.done_cause_code, item.done_by_user_id) == ("marked", person.id)
        assert item.consumed_session_id == run.id
        assert _block(session, item, "D1").answer == "Dome"
        assert (line.verb, line.label) == ("Marked done", "Camp plan")
        assert _effect_record(session, run)["effect"] == {
            "verb": "Marked done",
            "label": "Camp plan",
            "itemId": str(item.id),
        }
        [effect] = _effects(session)
        assert (effect.kind_code, effect.item_id) == (EffectKind.MARKED, item.id)
        assert _jobs_after(session, item) == []

    def test_done_for_a_person_takes_no_recommendation_pilots_note_differs_on(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        person: User,
    ) -> None:
        run = _brain(session, project, environment)
        item = _bear(container, project, run, "document", "Camp plan", CAMP_PLAN)
        service = _service(container)
        service.note(
            _admitted(run),
            item.id,
            f"{item.id}/D1",
            text=None,
            suggested_answer="Tunnel",
            suggested_note=None,
            offer=None,
        )

        with pytest.raises(InvalidOperationException) as refused:
            service.mark(_admitted(run), item.id, "done", "ada", TOOL_USE_ID)

        assert refused.value.cause == (
            "these blocks have neither an answer nor a recommendation: D1 (Pilot's"
            " note on D1 suggests another answer than its recommendation)"
        )
        assert item.done_at is None
        assert _block(session, item, "D1").answer is None
        assert _effects(session) == []

    @pytest.mark.parametrize(
        ("kind", "title", "text", "mark", "verb", "undo"),
        [
            ("notice", "The lake is open", NOTICE, "read", "Marked read", True),
            ("review", "Camp survey", REVIEW, "reviewed", "Marked reviewed", False),
        ],
    )
    @pytest.mark.usefixtures("placing")
    def test_read_and_reviewed_are_the_persons_mark_and_start_no_job(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        person: User,
        kind: str,
        title: str,
        text: str,
        mark: Any,
        verb: str,
        undo: bool,
    ) -> None:
        """A notice's Read keeps its Undo; a review's Reviewed is carried out
        by the chat's turn, which takes it (D225)."""
        run = _brain(session, project, environment)
        item = _bear(container, project, run, kind, title, text)

        line = _service(container).mark(_admitted(run), item.id, mark, "ada", None)

        assert (item.done_cause_code, item.done_by_user_id) == ("marked", person.id)
        assert (line.verb, line.label) == (verb, title)
        assert _jobs_after(session, item) == []
        assert container.record_service().offers_undo(item) is undo

    def test_without_for_done_is_pilots_on_a_document_it_settled_whole(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        run = _brain(session, project, environment)
        item = _bear(container, project, run, "document", "Camp plan", SETTLED_PLAN)

        line = _service(container).mark(
            _admitted(run), item.id, "done", None, TOOL_USE_ID
        )

        assert (item.done_cause_code, item.done_by_user_id) == (
            "settled",
            _pilot(session).id,
        )
        assert (line.verb, line.label) == ("Marked done", "Camp plan")
        assert _jobs_after(session, item) == []

    def test_without_for_a_document_not_settled_whole_is_refused(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        run = _brain(session, project, environment)
        item = _bear(container, project, run, "document", "Camp plan", CAMP_PLAN)

        with pytest.raises(InvalidOperationException) as refused:
            _service(container).mark(_admitted(run), item.id, "done", None, None)

        assert refused.value.message.endswith(
            "Pilot marks done only a document it settled whole, and these blocks"
            " are unanswered: D1, Q1"
        )
        assert _effects(session) == []

    @pytest.mark.parametrize("mark", ["read", "reviewed"])
    def test_without_for_read_and_reviewed_are_refused(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        mark: Any,
    ) -> None:
        run = _brain(session, project, environment)
        item = _bear(container, project, run, "notice", "The lake is open", NOTICE)

        with pytest.raises(InvalidOperationException) as refused:
            _service(container).mark(_admitted(run), item.id, mark, None, None)

        assert refused.value.message == (
            f"Cannot mark item {item.id} {mark} because Pilot's own mark is Done, on"
            " a document it settled whole: Read and Reviewed are a person's, named"
            " by `for`"
        )
        assert item.done_at is None

    @pytest.mark.usefixtures("placing")
    def test_read_for_a_member_marks_a_debrief_notice_theirs_with_undo(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        person: User,
    ) -> None:
        """DB 613: on a member's word, as a notice's Read: no job, and no
        Session consumes it."""
        run = _brain(session, project, environment)
        notice = placed_notice(
            session, container, project, _work(session, container, project)
        )

        line = _service(container).mark(
            _admitted(run), notice.id, "read", "ada", TOOL_USE_ID
        )

        assert (notice.done_cause_code, notice.done_by_user_id) == (
            "marked",
            person.id,
        )
        assert notice.consumed_session_id is None
        assert (line.verb, line.label) == ("Marked read", "Debrief · Pitching the tent")
        assert _jobs_after(session, notice) == []
        assert container.record_service().offers_undo(notice) is True

    @pytest.mark.parametrize(
        ("mark", "cause"),
        [
            (
                "read",
                "Pilot's own mark is Done, on a document it settled whole: Read and"
                " Reviewed are a person's, named by `for`",
            ),
            ("done", "a debrief_notice item is not done by Done"),
        ],
    )
    def test_without_for_a_debrief_notice_is_refused(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        mark: Any,
        cause: str,
    ) -> None:
        """DB 613: Pilot never closes one on its own word."""
        run = _brain(session, project, environment)
        notice = placed_notice(
            session, container, project, _work(session, container, project)
        )

        with pytest.raises(InvalidOperationException) as refused:
            _service(container).mark(_admitted(run), notice.id, mark, None, None)

        assert refused.value.cause == cause
        assert notice.done_at is None
        assert _effects(session) == []

    def test_a_mark_its_kind_does_not_take_is_the_records_refusal(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        run = _brain(session, project, environment)
        item = _bear(container, project, run, "decision", "Which tent?", DECISION)

        with pytest.raises(InvalidOperationException) as refused:
            _service(container).mark(_admitted(run), item.id, "read", "ada", None)

        assert refused.value.message.endswith("a decision item is not marked Read")
        assert _effects(session) == []

    def test_an_item_of_another_project_and_a_handle_no_person_has_are_not_found(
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
            "notice",
            "The lake is open",
            NOTICE,
        )
        run = _brain(session, project, environment)
        mine = _bear(container, project, run, "notice", "The lake is open", NOTICE)
        service = _service(container)

        with pytest.raises(RecordNotFoundException) as not_mine:
            service.mark(_admitted(run), theirs.id, "read", "ada", None)
        with pytest.raises(RecordNotFoundException) as no_person:
            service.mark(_admitted(run), mine.id, "read", "nobody", None)

        assert not_mine.value.message == f"Item {theirs.id} was not found"
        assert no_person.value.message == "Person nobody was not found"

    def test_without_for_done_takes_a_registered_document_of_one_block_settled(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        run = _brain(session, project, environment, "job")
        item = _registered(session, container, project, environment, ONE_BLOCK_SETTLED)
        assert item.kind_code == "question"

        line = _service(container).mark(
            _admitted(run), item.id, "done", None, TOOL_USE_ID
        )

        assert (item.done_cause_code, item.done_by_user_id) == (
            "settled",
            _pilot(session).id,
        )
        assert (line.verb, line.label) == ("Marked done", "survey.md")

    def test_without_for_an_action_claimed_and_not_yet_done_is_refused(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        run = _brain(session, project, environment, "job")
        item = _registered(session, container, project, environment, ONE_BLOCK_CLAIMED)

        with pytest.raises(InvalidOperationException) as refused:
            _service(container).mark(_admitted(run), item.id, "done", None, None)

        assert refused.value.message.endswith(
            "Pilot marks done only a document it settled whole, and these blocks"
            " are unanswered: A1"
        )
        assert item.done_at is None
        assert _effects(session) == []


class TestPilotStoreServiceCancelAsk:
    @pytest.mark.usefixtures("placing")
    def test_the_ask_is_called_off_for_the_person_its_effect_a_mark(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        person: User,
    ) -> None:
        run = _brain(session, project, environment)
        item = _bear(container, project, run, "decision", "Which tent?", DECISION)

        line = _service(container).cancel_ask(
            _admitted(run), item.id, "ada", TOOL_USE_ID
        )

        assert (item.done_cause_code, item.done_by_user_id) == ("cancelled", person.id)
        assert _block(session, item, "D1").answer is None
        assert (line.verb, line.label, line.item_id) == (
            "Cancelled",
            "Which tent?",
            item.id,
        )
        assert _effect_record(session, run)["effect"] == {
            "verb": "Cancelled",
            "label": "Which tent?",
            "itemId": str(item.id),
        }
        [effect] = _effects(session)
        assert (effect.kind_code, effect.item_id) == (EffectKind.MARKED, item.id)
        assert _jobs_after(session, item) == []

    def test_a_registered_document_is_the_records_refusal_and_writes_no_effect(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        person: User,
    ) -> None:
        run = _brain(session, project, environment)
        item = _registered(session, container, project, environment)

        with pytest.raises(InvalidOperationException) as refused:
            _service(container).cancel_ask(_admitted(run), item.id, "ada", TOOL_USE_ID)

        assert refused.value.cause == (
            "a document a work item's run registered is called off by the Cancel"
            " on its page, which ends that run"
        )
        assert item.done_at is None
        assert _effects(session) == []

    def test_a_debrief_notice_is_the_records_refusal_and_writes_no_effect(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        person: User,
    ) -> None:
        """DB 613: the chat's cancel is refused on it, as on every item DB
        297 does not name."""
        run = _brain(session, project, environment)
        notice = placed_notice(
            session, container, project, _work(session, container, project)
        )

        with pytest.raises(InvalidOperationException) as refused:
            _service(container).cancel_ask(
                _admitted(run), notice.id, "ada", TOOL_USE_ID
            )

        assert refused.value.cause == "a debrief_notice item is no ask"
        assert notice.done_at is None
        assert _effects(session) == []

    def test_an_item_of_another_project_and_an_unknown_person_are_not_found(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        person: User,
    ) -> None:
        run = _brain(session, project, environment)
        item = _bear(container, project, run, "decision", "Which tent?", DECISION)
        other = _other_project(session, person)
        theirs = _bear(
            container,
            other,
            _brain(session, other, environment, token="other-token"),
            "decision",
            "Which tent?",
            DECISION,
        )
        service = _service(container)

        with pytest.raises(RecordNotFoundException) as not_ours:
            service.cancel_ask(_admitted(run), theirs.id, "ada", TOOL_USE_ID)
        with pytest.raises(RecordNotFoundException) as nobody:
            service.cancel_ask(_admitted(run), item.id, "zed", TOOL_USE_ID)

        assert not_ours.value.message == f"Item {theirs.id} was not found"
        assert nobody.value.message == "Person zed was not found"
        assert (item.done_at, theirs.done_at) == (None, None)


NOTE = "SR-4 read Done at 01:14; the card pass goes on"


def _wait(container: ServiceContainer, project: Project, run: models.Session) -> Item:
    return container.wait_service().add_card_wait(
        project, run, "SR-4 lands", ["SR-4"], ["Done"], None
    )


class TestPilotStoreServiceMarkWait:
    @pytest.mark.usefixtures("placing")
    def test_done_with_a_note_closes_it_pilots_consumed_by_the_marking_session(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        run = _brain(session, project, environment, "job")
        item = _wait(container, project, run)

        line = _service(container).mark(
            _admitted(run), item.id, "done", None, TOOL_USE_ID, note=NOTE
        )
        clear_after_commit_callbacks()

        assert (
            item.done_cause_code,
            item.done_by_user_id,
            item.consumed_session_id,
        ) == ("marked", _pilot(session).id, run.id)
        assert item.consumed_at == item.done_at
        assert session.get_one(Wait, item.id).done_note == NOTE
        assert (line.verb, line.label) == ("Marked done", "SR-4 lands")
        [effect] = _effects(session)
        assert (effect.kind_code, effect.item_id) == (EffectKind.MARKED, item.id)
        assert _jobs_after(session, item) == []

    @pytest.mark.parametrize(
        ("mark", "handle", "note", "cause"),
        [
            pytest.param(
                "done",
                "ada",
                NOTE,
                "a wait is closed by Pilot's own `done`, with no `for`",
                id="for",
            ),
            pytest.param(
                "read",
                None,
                NOTE,
                "a wait is closed by Pilot's own `done`, with no `for`",
                id="read",
            ),
            pytest.param(
                "done",
                None,
                None,
                "a wait's `done` takes a `note`: what was read and when, and the"
                " action after it started",
                id="no-note",
            ),
        ],
    )
    def test_any_other_mark_of_a_wait_is_refused(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        person: User,
        mark: Any,
        handle: str | None,
        note: str | None,
        cause: str,
    ) -> None:
        run = _brain(session, project, environment, "job")
        item = _wait(container, project, run)

        with pytest.raises(InvalidOperationException) as refused:
            _service(container).mark(
                _admitted(run), item.id, mark, handle, None, note=note
            )

        assert refused.value.message == (
            f"Cannot mark item {item.id} {mark} because {cause}"
        )
        assert item.done_at is None
        assert session.get_one(Wait, item.id).done_note is None
        assert _effects(session) == []

    def test_a_note_on_any_other_item_is_refused(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        run = _brain(session, project, environment)
        item = _bear(container, project, run, "document", "Camp plan", SETTLED_PLAN)

        with pytest.raises(InvalidOperationException) as refused:
            _service(container).mark(
                _admitted(run), item.id, "done", None, None, note=NOTE
            )

        assert refused.value.message == (
            f"Cannot mark item {item.id} done because a `note` is a wait's, at its"
            " `done`"
        )
        assert item.done_at is None
        assert _effects(session) == []
