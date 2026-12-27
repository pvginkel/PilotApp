"""`pilot-store`'s `add_item` of a prose item and of a wait (TD §4.5, F86), each call that changed the record writing its Effect (F41)."""

from datetime import UTC, datetime
from typing import Any

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app.exceptions import InvalidOperationException, RecordNotFoundException
from app.models import Document, Environment, Item, Project, User, Wait
from app.models.reference import EffectKind
from app.services.container import ServiceContainer
from app.utils.after_commit import clear_after_commit_callbacks
from tests.services.pilot_store.support import (
    BRIEF,
    CARD_WAIT,
    DECISION,
    DUE,
    NOTICE,
    REPO,
    SETTLED_PLAN,
    TIMED_WAIT,
    TOOL_USE_ID,
    _added,
    _admitted,
    _brain,
    _effect_record,
    _effects,
    _plan_task,
    _service,
)


def _document_text(db: DbSession, item: Item) -> str | None:
    return db.get_one(Document, item.id).published_text


class TestPilotStoreServiceAddProse:
    def test_a_prose_item_is_born_with_its_title_and_facts_its_path_answered(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        person: User,
    ) -> None:
        session.add(_plan_task(project, "keys"))
        run = _brain(session, project, environment)

        added = _service(container).add_item(
            _admitted(run),
            _added(
                kind="action",
                title="Put the v4 key into OpenBao",
                step="keys",
                urgent=True,
                summary="The importer needs it.",
                **{"for": "ada"},
            ),
            TOOL_USE_ID,
        )
        clear_after_commit_callbacks()

        item = added.item
        assert added.path == (
            f"/work/Projects/draft-{project.number}/items/1-put-the-v4-key-into-openbao.md"
        )
        assert (added.state, added.held) == (None, None)
        assert _document_text(session, item) == (
            "---\n"
            "title: Put the v4 key into OpenBao\n"
            "step: keys\n"
            "urgent: true\n"
            "for: ada\n"
            "summary: The importer needs it.\n"
            "---\n"
        )
        assert (
            item.kind_code,
            item.title,
            item.plan_task_id,
            item.urgent,
            item.for_user_id,
            item.created_by_session_id,
        ) == ("action", "Put the v4 key into OpenBao", "keys", True, person.id, run.id)
        assert (added.line.verb, added.line.label) == (
            "Added",
            "Action · Put the v4 key into OpenBao",
        )
        assert _effect_record(session, run) == {
            "type": "effect",
            "toolUseId": TOOL_USE_ID,
            "effect": {
                "verb": "Added",
                "label": "Action · Put the v4 key into OpenBao",
                "itemId": str(item.id),
            },
        }
        [effect] = _effects(session)
        assert (effect.kind_code, effect.item_id) == (EffectKind.ADDED, item.id)

    def test_its_markdowns_own_title_stands_and_its_blocks_give_its_kind(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        run = _brain(session, project, environment)

        added = _service(container).add_item(
            _admitted(run),
            _added(kind="document", title="Tent", markdown=DECISION),
            TOOL_USE_ID,
        )
        clear_after_commit_callbacks()

        assert _document_text(session, added.item) == DECISION
        assert (added.item.kind_code, added.item.title) == ("decision", "Which tent?")
        assert added.path is not None and added.path.endswith("/items/1-tent.md")
        assert added.line.label == "Decision · Which tent?"

    def test_markdown_with_no_front_matter_title_takes_the_calls(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        run = _brain(session, project, environment)

        added = _service(container).add_item(
            _admitted(run),
            _added(kind="notice", title="The lake", markdown="It is open.\n"),
            TOOL_USE_ID,
        )
        clear_after_commit_callbacks()

        assert _document_text(session, added.item) == (
            "---\ntitle: The lake\n---\nIt is open.\n"
        )

    def test_markdown_titled_by_its_first_heading_alone_is_born_with_it(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        run = _brain(session, project, environment)

        added = _service(container).add_item(
            _admitted(run), _added(kind="notice", markdown=NOTICE), TOOL_USE_ID
        )
        clear_after_commit_callbacks()

        assert _document_text(session, added.item) == (
            "---\ntitle: The lake is open\n---\n# The lake is open\n"
        )
        assert added.item.title == "The lake is open"

    @pytest.mark.parametrize(
        ("fields", "faults"),
        [
            pytest.param(
                {"markdown": "It is open.\n"},
                "the item has no title: give it `title` in the front matter or a"
                " first heading",
                id="no-title",
            ),
            pytest.param(
                {"title": "Camp", "markdown": "```decision id=D1\noptions: [\n```\n"},
                "line 5: block D1: the body is not a YAML mapping: while parsing a"
                " flow node, expected the node content, but found '<stream end>'",
                id="does-not-parse",
            ),
            pytest.param(
                {"title": "Camp", "step": "nowhere", "for": "zed"},
                "line 3: front matter: `step: nowhere` names no task of the"
                " project; line 4: front matter: `for: zed` names no handle",
                id="against-the-record",
            ),
        ],
    )
    def test_a_text_with_a_fault_is_refused_with_each_and_nothing_minted(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        fields: dict[str, str],
        faults: str,
    ) -> None:
        run = _brain(session, project, environment)

        with pytest.raises(InvalidOperationException) as refused:
            _service(container).add_item(
                _admitted(run), _added(kind="notice", **fields), TOOL_USE_ID
            )

        assert refused.value.message == (
            f"Cannot add a notice item because its text holds faults: {faults}"
        )
        assert session.scalars(select(Item)).all() == []
        assert _effects(session) == []

    @pytest.mark.parametrize(
        ("kind", "markdown", "fault"),
        [
            pytest.param(
                "decision",
                DECISION.replace(
                    "recommend: Dome\n",
                    "answer: Tunnel\nby: ada\nat: 2026-10-26T10:00:00Z\n",
                ),
                "line 10: block D1: `by: ada` is ada's answer, which the record"
                " does not hold",
                id="answered",
            ),
            pytest.param(
                "action",
                "# Pitch the tent\n\n```action id=A1\nby: ada\n"
                "done: 2026-10-26T10:00:00Z\n```\n",
                "line 4: block A1: `by: ada` is ada's answer, which the record"
                " does not hold",
                id="done",
            ),
        ],
    )
    def test_a_persons_answer_in_the_text_is_refused_and_nothing_minted(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        person: User,
        kind: str,
        markdown: str,
        fault: str,
    ) -> None:
        run = _brain(session, project, environment)

        with pytest.raises(InvalidOperationException) as refused:
            _service(container).add_item(
                _admitted(run), _added(kind=kind, markdown=markdown), TOOL_USE_ID
            )

        assert refused.value.message == (
            f"Cannot add a {kind} item because its text holds faults: {fault}"
        )
        assert session.scalars(select(Item)).all() == []
        assert _effects(session) == []

    def test_the_agents_own_answer_in_the_text_is_born(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        run = _brain(session, project, environment)

        added = _service(container).add_item(
            _admitted(run),
            _added(kind="document", markdown=SETTLED_PLAN),
            TOOL_USE_ID,
        )
        clear_after_commit_callbacks()

        assert _document_text(session, added.item) == SETTLED_PLAN

    @pytest.mark.parametrize(
        ("fields", "cause"),
        [
            pytest.param(
                {"kind": "question"},
                "it has no title: give `title`, or `markdown` that gives one",
                id="no-title-or-markdown",
            ),
            pytest.param(
                {
                    "kind": "question",
                    "title": "Which lake?",
                    "repo": REPO,
                    "brief": BRIEF,
                },
                "a question item takes no `repo`, `brief`",
                id="work-fields",
            ),
            pytest.param(
                {"kind": "notice", "title": "The lake", "cards": ["SR-4"]},
                "a notice item takes no `cards`",
                id="wait-fields",
            ),
            pytest.param(
                {**CARD_WAIT, "markdown": "SR-4 lands.\n", "urgent": True},
                "a card_wait item takes no `markdown`, `urgent`",
                id="card-wait-prose-fields",
            ),
            pytest.param(
                {**TIMED_WAIT, "repo": REPO, "cards": ["SR-4"]},
                "a timed_wait item takes no `repo`, `cards`",
                id="timed-wait-other-fields",
            ),
            pytest.param(
                {**CARD_WAIT, "due_at": DUE},
                "a card_wait item takes no `due_at`",
                id="card-wait-due-at",
            ),
            pytest.param(
                {"kind": "card_wait", "cards": ["SR-4"]},
                "a card_wait item needs `title`, `states`",
                id="card-wait-short",
            ),
            pytest.param(
                {"kind": "timed_wait", "title": "Tomorrow"},
                "a timed_wait item needs `due_at`",
                id="timed-wait-short",
            ),
        ],
    )
    def test_an_item_its_kind_does_not_take_is_refused(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        fields: dict[str, str],
        cause: str,
    ) -> None:
        run = _brain(session, project, environment)

        with pytest.raises(InvalidOperationException) as refused:
            _service(container).add_item(_admitted(run), _added(**fields), TOOL_USE_ID)

        assert refused.value.message == (
            f"Cannot add a {fields['kind']} item because {cause}"
        )
        assert session.scalars(select(Item)).all() == []


class TestPilotStoreServiceAddWait:
    def test_a_card_wait_is_added_with_its_lists_and_its_effect(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        session.add(_plan_task(project, "night"))
        run = _brain(session, project, environment, "job")

        added = _service(container).add_item(
            _admitted(run), _added(**CARD_WAIT, step="night"), TOOL_USE_ID
        )
        clear_after_commit_callbacks()

        item = added.item
        assert (added.path, added.state, added.held) == (None, None, None)
        assert (
            item.kind_code,
            item.title,
            item.plan_task_id,
            item.created_by_session_id,
        ) == ("card_wait", "The night shift takes SR-1 and SR-4", "night", run.id)
        wait = session.get_one(Wait, item.id)
        assert (wait.cards, wait.states, wait.due_at) == (
            ["SR-1", "SR-4"],
            ["Done", "Won't fix"],
            None,
        )
        assert (added.line.verb, added.line.label) == (
            "Added",
            "Card wait · The night shift takes SR-1 and SR-4",
        )
        assert _effect_record(session, run)["effect"] == {
            "verb": "Added",
            "label": "Card wait · The night shift takes SR-1 and SR-4",
            "itemId": str(item.id),
        }
        [effect] = _effects(session)
        assert (effect.kind_code, effect.item_id) == (EffectKind.ADDED, item.id)

    def test_a_timed_wait_is_added_with_its_due_time(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        run = _brain(session, project, environment)

        added = _service(container).add_item(
            _admitted(run), _added(**TIMED_WAIT), TOOL_USE_ID
        )
        clear_after_commit_callbacks()

        assert (added.item.kind_code, added.item.plan_task_id) == ("timed_wait", None)
        assert session.get_one(Wait, added.item.id).due_at == datetime(
            2099, 10, 25, 18, 30, tzinfo=UTC
        )
        assert (added.line.verb, added.line.label) == (
            "Added",
            "Timed wait · ESO refreshes",
        )

    @pytest.mark.parametrize(
        ("fields", "cause"),
        [
            pytest.param(
                {**CARD_WAIT, "states": []}, "its `states` list is empty", id="empty"
            ),
            pytest.param(
                {**CARD_WAIT, "cards": ["SR-4", "sr-1"]},
                "`sr-1` is no ticket id, `[A-Z][A-Z0-9_]*-[1-9][0-9]*`",
                id="no-ticket-id",
            ),
            pytest.param(
                {**TIMED_WAIT, "due_at": "2026-10-25T18:30:00+02:00"},
                "its due time, 2026-10-25T16:30:00+00:00, is not ahead",
                id="not-ahead",
            ),
        ],
    )
    def test_a_wait_the_record_refuses_adds_nothing(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        fields: dict[str, Any],
        cause: str,
    ) -> None:
        run = _brain(session, project, environment)

        with pytest.raises(InvalidOperationException) as refused:
            _service(container).add_item(_admitted(run), _added(**fields), TOOL_USE_ID)

        assert refused.value.message == (
            f"Cannot add a {fields['kind']} item because {cause}"
        )
        assert session.scalars(select(Item)).all() == []
        assert _effects(session) == []

    def test_a_task_not_in_the_plan_is_not_found_and_nothing_added(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        run = _brain(session, project, environment)

        with pytest.raises(RecordNotFoundException) as not_found:
            _service(container).add_item(
                _admitted(run), _added(**TIMED_WAIT, step="nowhere"), TOOL_USE_ID
            )

        assert not_found.value.message == (
            f"Plan task {project.id}/nowhere was not found"
        )
        assert session.scalars(select(Item)).all() == []
