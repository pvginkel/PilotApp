"""Documents published with their derived caches."""

from datetime import UTC, datetime

import pilot_dsl as dsl
import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session as DbSession

from app import models
from app.database import scoped_session
from app.engine.bus import EngineEvent, ProjectChanged, TreeHashMoved
from app.engine.paths import sha256_hex
from app.exceptions import InvalidOperationException
from app.models import (
    Block,
    BlockOption,
    Document,
    Environment,
    ItemSighting,
    PlanTask,
    Project,
    ProjectMember,
    SaveError,
    User,
)
from app.models.reference import AnswerChannel, BlockKind, ErrorKind, UserKind
from app.services.container import ServiceContainer
from tests.engine.documents.support import (
    BROKEN,
    ONE_DECISION,
    QUESTION,
    _agent,
    _blocks,
    _options,
    _versions,
)

ANSWERED = """# Which tent for the trip?

```decision id=D1
options:
  - Dome: sleeps four
  - Tunnel: sleeps six
recommend: Dome
answer: Tunnel
by: ada
at: 2026-10-12T09:40:00Z
note: The cousins are coming.
```

```question id=Q1
default: The lake car park
answer: deferred
by: agent
at: 2026-10-12T10:00:00Z
to: build
note: Ask once the route is fixed.
```

```action id=A1
answer: deferred
by: agent
to: plan
```
"""


CONFIRMATION = """# Ship the order form on Friday?

```decision id=C1
type: confirmation
because: irreversible
proposal: Ship the order form on Friday
check: the form loads at /order
```
"""


ACTION_DONE = """# Put the tent in the car

```action id=A1
options: [Works, "Doesn't"]
done: 2026-10-12T11:00:00Z
by: ada
via: chat
```
"""


TENT = "# Which tent?\n\n```decision id=D1\noptions:\n  - Dome\n  - Tunnel\n```\n"


URGENT_TENT = f"---\nurgent: true\n---\n{TENT}"


def _sightings(session: DbSession) -> set[tuple[int, object]]:
    return {
        (sighting.member_id, sighting.item_id)
        for sighting in session.scalars(select(ItemSighting))
    }


class TestDocumentServicePublish:
    def test_publish_sets_the_published_text_and_cuts_no_version(
        self, session: DbSession, container: ServiceContainer, project: Project
    ) -> None:
        documents = container.document_service()
        draft = documents.bear_draft(project)
        born_at = draft.published_at

        documents.publish(draft, "Some prose.\n")

        assert draft.published_text == "Some prose.\n"
        assert draft.published_hash == sha256_hex("Some prose.\n")
        assert born_at is not None and draft.published_at is not None
        assert draft.published_at > born_at
        assert draft.ingested_text is None
        assert len(_versions(session, draft)) == 1

    def test_a_publish_moves_the_documents_tree_hash(
        self,
        container: ServiceContainer,
        engine_events: list[EngineEvent],
        project: Project,
    ) -> None:
        documents = container.document_service()
        draft = documents.bear_draft(project)
        with scoped_session(container):
            pass
        engine_events.clear()

        with scoped_session(container):
            documents.publish(draft, "Some prose.\n")
            assert engine_events == []

        assert engine_events == [
            TreeHashMoved(
                f"draft-{project.number}/project.md", sha256_hex("Some prose.\n")
            ),
            ProjectChanged(project.id),
        ]

    def test_the_handbooks_changed_text_changes_its_project(
        self,
        container: ServiceContainer,
        engine_events: list[EngineEvent],
        project: Project,
    ) -> None:
        """An open handbook shows Pilot's new text with no reload, as an
        item's overlay does."""
        documents = container.document_service()
        handbook = documents.bear_handbook(project, "# Handbook\n")
        with scoped_session(container):
            pass
        engine_events.clear()

        with scoped_session(container):
            documents.publish(handbook, "# Handbook\n\n- Salt last.\n")
        changed = list(engine_events)
        engine_events.clear()
        with scoped_session(container):
            documents.publish(handbook, "# Handbook\n\n- Salt last.\n")

        assert changed == [
            TreeHashMoved(
                f"draft-{project.number}/handbook.md",
                sha256_hex("# Handbook\n\n- Salt last.\n"),
            ),
            ProjectChanged(project.id),
        ]
        assert engine_events == []

    def test_a_publish_of_the_same_text_moves_nothing(
        self,
        container: ServiceContainer,
        engine_events: list[EngineEvent],
        project: Project,
    ) -> None:
        documents = container.document_service()
        draft = documents.bear_draft(project, "Some prose.\n")
        with scoped_session(container):
            pass
        engine_events.clear()

        with scoped_session(container):
            documents.publish(draft, "Some prose.\n")

        assert engine_events == []

    def test_a_held_path_keeps_its_tree_hash(
        self,
        session: DbSession,
        container: ServiceContainer,
        engine_events: list[EngineEvent],
        project: Project,
        environment: Environment,
    ) -> None:
        documents = container.document_service()
        draft = documents.bear_draft(project)
        draft.ingested_text = BROKEN
        draft.ingested_hash = sha256_hex(BROKEN)
        draft.ingested_at = datetime.now(UTC)
        session.add(
            SaveError(
                environment_id=environment.id,
                path=f"draft-{project.number}/project.md",
                kind_code=ErrorKind.PARSE,
                line=1,
                message="a fence opened with ``` is not closed",
            )
        )
        with scoped_session(container):
            pass
        engine_events.clear()

        with scoped_session(container):
            documents.publish(draft, "Some prose.\n")

        assert draft.published_text == "Some prose.\n"
        assert engine_events == [ProjectChanged(project.id)]

    def test_a_held_items_publish_changes_its_project_alone(
        self,
        session: DbSession,
        container: ServiceContainer,
        engine_events: list[EngineEvent],
        project: Project,
        environment: Environment,
        project_session: models.Session,
    ) -> None:
        documents = container.document_service()
        item = documents.bear_item(project, "notice", "The palette", project_session)
        document = session.get_one(Document, item.id)
        document.ingested_text = BROKEN
        document.ingested_hash = sha256_hex(BROKEN)
        document.ingested_at = datetime.now(UTC)
        session.add(
            SaveError(
                environment_id=environment.id,
                path=f"draft-{project.number}/items/1-the-palette.md",
                kind_code=ErrorKind.PARSE,
                line=1,
                message="a fence opened with ``` is not closed",
            )
        )
        with scoped_session(container):
            pass
        engine_events.clear()

        with scoped_session(container):
            documents.publish(document, "---\ntitle: The palette\n---\n\nBlue.\n")

        assert engine_events == [ProjectChanged(project.id)]

    def test_an_items_publish_of_the_same_text_changes_nothing(
        self,
        session: DbSession,
        container: ServiceContainer,
        engine_events: list[EngineEvent],
        project: Project,
        project_session: models.Session,
    ) -> None:
        documents = container.document_service()
        item = documents.bear_item(project, "notice", "The palette", project_session)
        document = session.get_one(Document, item.id)
        with scoped_session(container):
            pass
        engine_events.clear()

        with scoped_session(container):
            documents.publish(document, "---\ntitle: The palette\n---\n")

        assert engine_events == []

    def test_a_text_with_a_fault_is_not_published(
        self, container: ServiceContainer, project: Project
    ) -> None:
        documents = container.document_service()
        draft = documents.bear_draft(project, "Some prose.\n")

        with pytest.raises(InvalidOperationException):
            documents.publish(draft, BROKEN)

        assert draft.published_text == "Some prose.\n"

    def test_the_drafts_title_names_the_project(
        self,
        container: ServiceContainer,
        engine_events: list[EngineEvent],
        project: Project,
    ) -> None:
        documents = container.document_service()
        draft = documents.bear_draft(project)
        folder = f"draft-{project.number}"

        def published(text: str) -> list[str]:
            with scoped_session(container):
                pass
            engine_events.clear()
            with scoped_session(container):
                documents.publish(draft, text)
            return [e.path for e in engine_events if isinstance(e, TreeHashMoved)]

        assert published("---\ntitle: Badge colours\n---\nProse.\n") == [
            f"{folder}/project.md",
            f"{folder}/timeline.json",
        ]
        assert project.name == "Badge colours"
        assert published("# Badges\n\nProse.\n") == [
            f"{folder}/project.md",
            f"{folder}/timeline.json",
        ]
        assert project.name == "Badges"
        assert published("# Badges\n\nMore prose.\n") == [f"{folder}/project.md"]
        assert published("Prose.\n") == [
            f"{folder}/project.md",
            f"{folder}/timeline.json",
        ]
        assert project.name is None

    def test_an_items_caches_follow_its_front_matter(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        person: User,
        project_session: models.Session,
        build_task: PlanTask,
    ) -> None:
        documents = container.document_service()
        item = documents.bear_item(project, "notice", "Tent", project_session)
        document = session.get_one(Document, item.id)

        documents.publish(document, ONE_DECISION)

        assert item.title == "Which tent for the trip?"
        assert item.plan_task_id == "build"
        assert item.urgent is True
        assert item.for_user_id == person.id
        assert document.summary == "Two nights at the lake."

        documents.publish(document, ONE_DECISION.split("---\n", 2)[2])

        assert item.plan_task_id is None
        assert item.urgent is False
        assert item.for_user_id is None
        assert document.summary is None

    def test_an_item_turned_urgent_loses_its_sightings(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        person: User,
        project_session: models.Session,
    ) -> None:
        """DB 633: the publish that turns an item's `urgent` from false to
        true deletes every member's Item Sighting of it; one that keeps it
        urgent or turns it off deletes none, and another item's stand."""
        ben = User(
            kind_code=UserKind.PERSON,
            subject="subject-ben",
            handle="ben",
            name="Ben Example",
            avatar_slot=2,
        )
        session.add(ben)
        session.flush()
        members = [
            ProjectMember(
                project_id=project.id, user_id=user.id, joined_at=datetime.now(UTC)
            )
            for user in (person, ben)
        ]
        session.add_all(members)
        documents = container.document_service()
        tent = documents.bear_item(project, "decision", "Tent", project_session, TENT)
        site = documents.bear_item(project, "decision", "Site", project_session, TENT)
        session.add_all(
            ItemSighting(member_id=member.id, item_id=item.id)
            for member in members
            for item in (tent, site)
        )
        session.flush()
        document = session.get_one(Document, tent.id)

        documents.publish(document, URGENT_TENT)

        assert tent.urgent is True
        assert _sightings(session) == {(member.id, site.id) for member in members}

        session.add_all(
            ItemSighting(member_id=member.id, item_id=tent.id) for member in members
        )
        session.flush()
        sighted = _sightings(session)
        documents.publish(document, URGENT_TENT.replace("Tunnel", "Tipi"))
        documents.publish(document, TENT)

        assert tent.urgent is False
        assert _sightings(session) == sighted

    def test_an_items_title_is_its_texts_alone(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
    ) -> None:
        documents = container.document_service()
        item = documents.bear_item(project, "notice", "The palette", project_session)
        document = session.get_one(Document, item.id)

        documents.publish(document, "---\ntitle: Two colours\n---\n# Blue\n")
        assert item.title == "Two colours"

        documents.publish(document, "# Blue and green\n")
        assert item.title == "Blue and green"

    def test_a_registered_documents_title_is_none_while_its_text_gives_none(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        project_session: models.Session,
    ) -> None:
        documents = container.document_service()
        item = documents.bear_item(project, "notice", "The palette", project_session)
        document = session.get_one(Document, item.id)
        document.source_environment_id = environment.id
        document.source_path = "/work/Example/palette.md"

        documents.publish(document, "Blue and green.\n")
        session.flush()
        assert item.title is None

        documents.publish(document, "# Two colours\n\nBlue and green.\n")
        assert item.title == "Two colours"

        documents.publish(document, "Blue and green.\n")
        session.flush()
        assert item.title is None

    @pytest.mark.parametrize(
        ("text", "kind"),
        [
            ("Blue and green.\n", "notice"),
            (ONE_DECISION.split("---\n", 2)[2], "decision"),
            (QUESTION, "question"),
            (ACTION_DONE, "action"),
            (CONFIRMATION, "confirmation"),
            (ANSWERED, "document"),
        ],
    )
    def test_an_items_kind_follows_its_blocks(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        person: User,
        project_session: models.Session,
        build_task: PlanTask,
        text: str,
        kind: str,
    ) -> None:
        documents = container.document_service()
        item = documents.bear_item(project, "notice", "The palette", project_session)

        documents.publish(session.get_one(Document, item.id), text)

        assert item.kind_code == kind

    @pytest.mark.parametrize(
        "text",
        [
            "---\ntitle: Archive the project?\n---\n"
            "```decision id=D1\noptions:\n  - Archive\n  - Keep\n"
            "answer: Keep\nby: ada\nat: 2026-10-12T09:40:00Z\n```\n",
            CONFIRMATION,
            ANSWERED,
            "# Archive the project?\n",
        ],
    )
    def test_an_archive_question_keeps_its_kind_on_every_publish(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        person: User,
        build_task: PlanTask,
        text: str,
    ) -> None:
        documents = container.document_service()
        question = documents.bear_archive_question(project)
        document = session.get_one(Document, question.id)

        documents.publish(document, text)

        assert question.kind_code == "archive_question"
        assert question.title == dsl.parse(text).title
        assert [block.local_id for block in _blocks(session, question.id)] == [
            block.local_id for block in dsl.parse(text).blocks
        ]

    @pytest.mark.parametrize("text", [ONE_DECISION, BROKEN])
    def test_the_openings_text_is_published_unread(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        person: User,
        build_task: PlanTask,
        text: str,
    ) -> None:
        documents = container.document_service()
        opening = documents.bear_opening(
            project, "Badge colours", person, "We need a badge.\n"
        )
        document = session.get_one(Document, opening.id)

        documents.publish(document, text)

        assert document.published_text == text
        assert (opening.kind_code, opening.title) == ("opening", "Badge colours")
        assert (opening.plan_task_id, opening.urgent, opening.for_user_id) == (
            None,
            False,
            None,
        )
        assert document.summary is None
        assert _blocks(session, opening.id) == []

    def test_the_timeline_moves_with_what_it_shows(
        self,
        session: DbSession,
        container: ServiceContainer,
        engine_events: list[EngineEvent],
        project: Project,
        project_session: models.Session,
    ) -> None:
        documents = container.document_service()
        item = documents.bear_item(project, "notice", "The palette", project_session)
        document = session.get_one(Document, item.id)
        path = f"draft-{project.number}/items/1-the-palette.md"
        with scoped_session(container):
            pass
        engine_events.clear()

        with scoped_session(container):
            documents.publish(document, "# Two colours\n")
        assert engine_events == [
            TreeHashMoved(path, sha256_hex("# Two colours\n")),
            TreeHashMoved(
                f"draft-{project.number}/timeline.json",
                container.view_service().timeline(project).hash,
            ),
            ProjectChanged(project.id),
        ]

        engine_events.clear()
        with scoped_session(container):
            documents.publish(document, "# Two colours\n\nBlue and green.\n")
        assert engine_events == [
            TreeHashMoved(path, sha256_hex("# Two colours\n\nBlue and green.\n")),
            ProjectChanged(project.id),
        ]

    @pytest.mark.parametrize(
        "text",
        [
            pytest.param(
                "# The palette\n\n```question id=Q1\ndefault: Blue\n```\n", id="kind"
            ),
            pytest.param("# Two colours\n\nBlue and green.\n", id="title"),
            pytest.param(
                "---\nstep: build\n---\n# The palette\n\nBlue and green.\n", id="step"
            ),
            pytest.param(
                "---\nurgent: true\n---\n# The palette\n\nBlue and green.\n",
                id="urgent",
            ),
            pytest.param(
                "---\nfor: ada\n---\n# The palette\n\nBlue and green.\n", id="for"
            ),
            pytest.param(
                "---\nsummary: Two colours.\n---\n# The palette\n\nBlue and green.\n",
                id="summary",
            ),
        ],
    )
    def test_each_cache_the_timeline_shows_moves_it(
        self,
        session: DbSession,
        container: ServiceContainer,
        engine_events: list[EngineEvent],
        project: Project,
        project_session: models.Session,
        build_task: PlanTask,
        text: str,
    ) -> None:
        documents = container.document_service()
        item = documents.bear_item(
            project,
            "notice",
            "The palette",
            project_session,
            "# The palette\n\nBlue and green.\n",
        )
        document = session.get_one(Document, item.id)
        with scoped_session(container):
            pass
        engine_events.clear()

        with scoped_session(container):
            documents.publish(document, text)

        folder = f"draft-{project.number}"
        assert engine_events == [
            TreeHashMoved(f"{folder}/items/1-the-palette.md", sha256_hex(text)),
            TreeHashMoved(
                f"{folder}/timeline.json",
                container.view_service().timeline(project).hash,
            ),
            ProjectChanged(project.id),
        ]


class TestDocumentServiceBlocks:
    def test_blocks_are_read_from_the_text(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        person: User,
        build_task: PlanTask,
    ) -> None:
        draft = container.document_service().bear_draft(project, ANSWERED)

        decision, question, action = _blocks(session, draft.id)
        assert (decision.local_id, decision.position, decision.kind_code) == (
            "D1",
            1,
            BlockKind.DECISION,
        )
        assert decision.answer == "Tunnel"
        assert decision.answered_by_user_id == person.id
        assert decision.answered_at == datetime(2026, 10, 12, 9, 40, tzinfo=UTC)
        assert decision.note == "The cousins are coming."
        assert decision.via_code is AnswerChannel.APP
        assert decision.deferred_to_task_id is None
        assert [
            (o.label, o.text, o.recommended) for o in _options(session, decision)
        ] == [
            ("Dome", "sleeps four", True),
            ("Tunnel", "sleeps six", False),
        ]
        assert (question.kind_code, question.default_value) == (
            BlockKind.QUESTION,
            "The lake car park",
        )
        assert question.answer == "deferred"
        assert question.answered_by_user_id == _agent(session).id
        assert question.via_code is None
        assert question.deferred_to_task_id == "build"
        assert (action.position, action.answer) == (3, "deferred")
        assert action.deferred_to_task_id is None
        assert _options(session, action) == []

    def test_a_confirmation_keeps_its_reason_and_its_check(
        self, session: DbSession, container: ServiceContainer, project: Project
    ) -> None:
        draft = container.document_service().bear_draft(project, CONFIRMATION)

        [block] = _blocks(session, draft.id)
        assert block.confirmation is True
        assert block.because_code == "irreversible"
        assert block.proposal == "Ship the order form on Friday"
        # F30.8 is Later: `check` is kept and nothing acts on it.
        assert block.check_text == "the form loads at /order"
        assert block.answer is None

    def test_an_actions_done_is_read(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        person: User,
    ) -> None:
        draft = container.document_service().bear_draft(project, ACTION_DONE)

        [block] = _blocks(session, draft.id)
        assert block.done_at == datetime(2026, 10, 12, 11, 0, tzinfo=UTC)
        assert block.answered_by_user_id == person.id
        assert block.via_code is AnswerChannel.CHAT
        assert [(o.label, o.text) for o in _options(session, block)] == [
            ("Works", None),
            ("Doesn't", None),
        ]

    def test_blocks_are_rewritten_in_place(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        person: User,
        build_task: PlanTask,
    ) -> None:
        documents = container.document_service()
        draft = documents.bear_draft(project, ANSWERED)
        ids = {b.local_id: b.id for b in _blocks(session, draft.id)}
        question = ANSWERED.split("```question", 1)[1].split("```\n", 1)[0]
        decision = ANSWERED.split("```decision", 1)[1].split("```\n", 1)[0]
        reordered = (
            f"```question{question}```\n\n"
            f"```decision{decision.replace('answer: Tunnel', 'answer: Dome')}```\n"
        )

        documents.publish(draft, reordered)

        rows = _blocks(session, draft.id)
        assert [(b.local_id, b.position) for b in rows] == [("Q1", 1), ("D1", 2)]
        assert [b.id for b in rows] == [ids["Q1"], ids["D1"]]
        assert rows[1].answer == "Dome"
        assert session.get(Block, ids["A1"]) is None

    def test_a_dropped_block_goes_with_its_options(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        person: User,
        build_task: PlanTask,
    ) -> None:
        documents = container.document_service()
        draft = documents.bear_draft(project, ANSWERED)
        decision = _blocks(session, draft.id)[0]

        documents.publish(draft, QUESTION)

        assert [b.local_id for b in _blocks(session, draft.id)] == ["Q1"]
        assert (
            session.scalar(
                select(func.count())
                .select_from(BlockOption)
                .where(BlockOption.block_id == decision.id)
            )
            == 0
        )

    def test_options_are_rewritten_only_when_they_change(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        person: User,
        build_task: PlanTask,
    ) -> None:
        documents = container.document_service()
        draft = documents.bear_draft(project, ANSWERED)
        decision = _blocks(session, draft.id)[0]
        kept = [o.id for o in _options(session, decision)]

        documents.publish(draft, ANSWERED.replace("by: ada", "by: ada\nvia: chat"))
        assert [o.id for o in _options(session, decision)] == kept

        documents.publish(
            draft, ANSWERED.replace("recommend: Dome", "recommend: Tunnel")
        )
        options = _options(session, decision)
        assert [(o.label, o.recommended) for o in options] == [
            ("Dome", False),
            ("Tunnel", True),
        ]
        assert not set(kept) & {o.id for o in options}
