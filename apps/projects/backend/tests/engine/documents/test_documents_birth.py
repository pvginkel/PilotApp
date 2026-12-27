"""Documents born in the record."""

import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session as DbSession

from app import models
from app.database import scoped_session
from app.engine.bus import EngineEvent, ProjectChanged, TreeHashMoved
from app.engine.paths import sha256_hex
from app.exceptions import InvalidOperationException
from app.models import Document, Item, PlanTask, Project, User
from app.models.reference import BlockKind, DocumentRole, VersionCause
from app.services.container import ServiceContainer
from tests.engine.documents.support import (
    BROKEN,
    ONE_DECISION,
    _agent,
    _blocks,
    _options,
    _versions,
)


class TestDocumentServiceBirth:
    def test_a_draft_is_born_empty(
        self, session: DbSession, container: ServiceContainer, project: Project
    ) -> None:
        draft = container.document_service().bear_draft(project)

        assert draft.path == "project.md"
        assert draft.project_id == project.id
        assert draft.role_code is DocumentRole.DRAFT
        assert draft.published_text == ""
        assert draft.published_hash == sha256_hex("")
        assert draft.published_at is not None
        assert draft.ingested_text is None
        [version] = _versions(session, draft)
        assert (version.number, version.cause_code) == (1, VersionCause.BORN)
        assert (version.text, version.hash) == ("", sha256_hex(""))
        assert version.session_id is None
        assert project.name is None

    def test_a_templated_draft_names_the_project(
        self, container: ServiceContainer, project: Project
    ) -> None:
        container.document_service().bear_draft(
            project, "---\ntitle: Badge colours\n---\n"
        )

        assert project.name == "Badge colours"

    def test_a_project_has_one_draft(
        self, container: ServiceContainer, project: Project
    ) -> None:
        documents = container.document_service()
        documents.bear_draft(project)

        with pytest.raises(IntegrityError) as raised:
            documents.bear_draft(project)

        # The second draft's path and role are each the first's.
        assert raised.value.orig.diag.constraint_name in {
            "uq_documents_project_path",
            "uq_documents_project_role",
        }

    def test_the_handbook_names_nothing(
        self, session: DbSession, container: ServiceContainer, project: Project
    ) -> None:
        handbook = container.document_service().bear_handbook(
            project, "# Working here\n\nKeep it short.\n"
        )

        assert handbook.path == "handbook.md"
        assert handbook.role_code is DocumentRole.HANDBOOK
        assert handbook.published_text == "# Working here\n\nKeep it short.\n"
        assert [v.cause_code for v in _versions(session, handbook)] == [
            VersionCause.BORN
        ]
        assert project.name is None

    def test_the_journal_is_born_empty_beside_the_handbook_and_names_nothing(
        self, session: DbSession, container: ServiceContainer, project: Project
    ) -> None:
        """DB 150, 634: a third Project Document, of its own role and path."""
        documents = container.document_service()
        documents.bear_handbook(project)

        journal = documents.bear_journal(project)

        assert journal.path == "journal.md"
        assert journal.role_code is DocumentRole.JOURNAL
        assert journal.published_text == ""
        assert [v.cause_code for v in _versions(session, journal)] == [
            VersionCause.BORN
        ]
        assert project.name is None
        assert container.tree_service().hashes(project)[
            f"draft-{project.number}/journal.md"
        ] == sha256_hex("")

    def test_a_second_journal_is_refused(
        self, container: ServiceContainer, project: Project
    ) -> None:
        documents = container.document_service()
        documents.bear_journal(project)

        with pytest.raises(IntegrityError) as raised:
            documents.bear_journal(project)

        assert raised.value.orig.diag.constraint_name in {
            "uq_documents_project_path",
            "uq_documents_project_role",
        }

    def test_a_prose_item_is_born_with_the_next_seq(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
    ) -> None:
        documents = container.document_service()
        first = documents.bear_item(project, "notice", "The palette", project_session)
        second = documents.bear_item(
            project, "decision", "Which colour?", project_session
        )

        assert (first.seq, second.seq) == (1, 2)
        assert (first.kind_code, first.title) == ("notice", "The palette")
        assert first.created_by_session_id == project_session.id
        assert first.created_by_user_id is None
        document = session.get_one(Document, second.id)
        assert document.path == "items/2-which-colour.md"
        assert document.project_id is None
        assert document.published_text == "---\ntitle: Which colour?\n---\n"
        [version] = _versions(session, document)
        assert version.cause_code is VersionCause.BORN
        assert version.session_id == project_session.id

    def test_an_items_number_is_not_zero_filled(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
    ) -> None:
        session.add(
            Item(
                project_id=project.id,
                seq=9,
                kind_code="notice",
                title="An earlier notice",
                created_by_session_id=project_session.id,
            )
        )
        session.flush()

        item = container.document_service().bear_item(
            project, "notice", "The palette", project_session
        )

        assert item.seq == 10
        assert session.get_one(Document, item.id).path == "items/10-the-palette.md"

    def test_the_next_seq_is_one_past_the_projects_last_item(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
    ) -> None:
        documents = container.document_service()
        assert documents.next_seq(project) == 1
        session.add(
            Item(
                project_id=project.id,
                seq=9,
                kind_code="work",
                title="Renaming",
                created_by_session_id=project_session.id,
            )
        )
        session.flush()

        assert documents.next_seq(project) == 10

    @pytest.mark.parametrize(
        ("title", "path"),
        [
            ("TheTVDB v4 or TVmaze?", "items/1-thetvdb-v4-or-tvmaze.md"),
            ("Crème brûlée — twice", "items/1-creme-brulee-twice.md"),
            ("¿?", "items/1.md"),
            (
                "The quick brown fox jumps over the lazy dog and keeps on running away",
                "items/1-the-quick-brown-fox-jumps-over-the-lazy-dog-and-keeps-on.md",
            ),
            (
                "the quick brown fox jumps over the lazy dog and keeps on runner",
                "items/1-the-quick-brown-fox-jumps-over-the-lazy-dog-and-keeps-on.md",
            ),
            ("x" * 80, f"items/1-{'x' * 60}.md"),
        ],
    )
    def test_an_items_file_is_named_by_its_title(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
        title: str,
        path: str,
    ) -> None:
        item = container.document_service().bear_item(
            project, "notice", title, project_session
        )

        assert session.get_one(Document, item.id).path == path

    @pytest.mark.parametrize(
        "kind", ["work", "card_wait", "opening", "archive_question", "palette"]
    )
    def test_only_a_prose_kind_pilot_adds_is_born(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
        kind: str,
    ) -> None:
        with pytest.raises(InvalidOperationException) as raised:
            container.document_service().bear_item(
                project, kind, "The palette", project_session
            )

        assert raised.value.message == (
            f"Cannot add a {kind} item to project {project.id}"
            f" because {kind} is not a kind of prose item Pilot adds"
        )
        assert session.scalar(select(func.count()).select_from(Item)) == 0

    @pytest.mark.parametrize(
        ("text", "born"),
        [
            pytest.param("", "---\ntitle: The palette\n---\n", id="empty"),
            pytest.param(
                "Blue and green.\n",
                "---\ntitle: The palette\n---\nBlue and green.\n",
                id="prose",
            ),
            pytest.param(
                "# Two colours\n\nBlue and green.\n",
                "---\ntitle: The palette\n---\n# Two colours\n\nBlue and green.\n",
                id="heading",
            ),
            pytest.param(
                "---\nurgent: true\n---\nBlue and green.\n",
                "---\ntitle: The palette\nurgent: true\n---\nBlue and green.\n",
                id="front-matter",
            ),
            pytest.param(
                "---\r\nurgent: true\r\n---\r\nBlue and green.\r\n",
                "---\r\ntitle: The palette\r\nurgent: true\r\n---\r\n"
                "Blue and green.\r\n",
                id="crlf",
            ),
        ],
    )
    def test_pilots_own_item_is_born_with_its_title_in_its_front_matter(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
        text: str,
        born: str,
    ) -> None:
        item = container.document_service().bear_item(
            project, "notice", "The palette", project_session, text
        )

        document = session.get_one(Document, item.id)
        assert document.published_text == born
        assert item.title == "The palette"
        assert _versions(session, document)[0].text == born

    def test_a_title_its_front_matter_gives_is_kept_at_birth(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
    ) -> None:
        text = "---\ntitle: Two colours\n---\nBlue and green.\n"

        item = container.document_service().bear_item(
            project, "notice", "The palette", project_session, text
        )

        document = session.get_one(Document, item.id)
        assert document.published_text == text
        assert item.title == "Two colours"
        assert document.path == "items/1-the-palette.md"

    def test_an_item_born_with_its_text_reads_it(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        person: User,
        project_session: models.Session,
        build_task: PlanTask,
    ) -> None:
        item = container.document_service().bear_item(
            project, "notice", "Tent", project_session, ONE_DECISION
        )

        assert item.kind_code == "decision"
        assert item.title == "Which tent for the trip?"
        assert (item.plan_task_id, item.urgent, item.for_user_id) == (
            "build",
            True,
            person.id,
        )
        assert session.get_one(Document, item.id).summary == "Two nights at the lake."
        assert [b.local_id for b in _blocks(session, item.id)] == ["D1"]

    def test_the_opening_is_a_persons_words_under_its_given_title(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        person: User,
    ) -> None:
        words = "---\ntitle: Something else\n---\n# A heading\n\nWe need a badge.\n"
        opening = container.document_service().bear_opening(
            project, "Badge colours", person, words
        )

        assert (opening.seq, opening.kind_code) == (1, "opening")
        assert opening.title == "Badge colours"
        assert opening.created_by_user_id == person.id
        assert opening.created_by_session_id is None
        document = session.get_one(Document, opening.id)
        assert document.path == "items/1-badge-colours.md"
        assert document.published_text == words
        assert document.summary is None
        [version] = _versions(session, document)
        assert version.session_id is None

    def test_the_archive_question_is_pilots_one_decision_archive_or_keep(
        self, session: DbSession, container: ServiceContainer, project: Project
    ) -> None:
        question = container.document_service().bear_archive_question(project)

        assert (question.seq, question.kind_code) == (1, "archive_question")
        assert question.title == "Archive the project?"
        assert question.created_by_user_id == _agent(session).id
        assert question.created_by_session_id is None
        assert question.done_at is None
        document = session.get_one(Document, question.id)
        assert document.path == "items/1-archive-the-project.md"
        assert document.published_text == (
            "---\ntitle: Archive the project?\n---\n"
            "```decision id=D1\noptions:\n  - Archive\n  - Keep\n```\n"
        )
        [block] = _blocks(session, question.id)
        assert (block.local_id, block.kind_code, block.answer) == (
            "D1",
            BlockKind.DECISION,
            None,
        )
        assert [option.label for option in _options(session, block)] == [
            "Archive",
            "Keep",
        ]
        [version] = _versions(session, document)
        assert (version.cause_code, version.session_id) == (VersionCause.BORN, None)

    @pytest.mark.parametrize("words", [ONE_DECISION, BROKEN])
    def test_the_opening_is_born_unread_with_no_blocks(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        person: User,
        words: str,
    ) -> None:
        opening = container.document_service().bear_opening(
            project, "Badge colours", person, words
        )

        assert (opening.kind_code, opening.title) == ("opening", "Badge colours")
        assert (opening.plan_task_id, opening.urgent, opening.for_user_id) == (
            None,
            False,
            None,
        )
        assert session.get_one(Document, opening.id).published_text == words
        assert _blocks(session, opening.id) == []

    def test_a_born_text_with_a_fault_is_refused(
        self, session: DbSession, container: ServiceContainer, project: Project
    ) -> None:
        with pytest.raises(InvalidOperationException) as raised:
            container.document_service().bear_draft(project, BROKEN)

        assert raised.value.message.startswith(
            f"Cannot publish draft-{project.number}/project.md because its text"
            " holds a fault: line 1: a fence opened with ``` is not closed"
        )
        assert session.scalar(select(func.count()).select_from(Document)) == 0

    def test_an_item_born_with_a_fault_is_not_minted(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
    ) -> None:
        with pytest.raises(InvalidOperationException) as raised:
            container.document_service().bear_item(
                project, "decision", "Which tent?", project_session, BROKEN
            )

        assert raised.value.message.startswith(
            f"Cannot publish draft-{project.number}/items/1-which-tent.md"
        )
        session.flush()
        assert session.scalar(select(func.count()).select_from(Item)) == 0

    def test_a_drafts_birth_moves_its_path_after_the_commit(
        self,
        container: ServiceContainer,
        engine_events: list[EngineEvent],
        project: Project,
    ) -> None:
        with scoped_session(container):
            container.document_service().bear_draft(project)
            assert engine_events == []

        assert engine_events == [
            TreeHashMoved(f"draft-{project.number}/project.md", sha256_hex(""))
        ]

    def test_a_titled_drafts_birth_moves_the_timeline(
        self,
        container: ServiceContainer,
        engine_events: list[EngineEvent],
        project: Project,
    ) -> None:
        text = "---\ntitle: Badge colours\n---\n"
        with scoped_session(container):
            container.document_service().bear_draft(project, text)

        folder = f"draft-{project.number}"
        assert engine_events == [
            TreeHashMoved(f"{folder}/project.md", sha256_hex(text)),
            TreeHashMoved(
                f"{folder}/timeline.json",
                container.view_service().timeline(project).hash,
            ),
            ProjectChanged(project.id),
        ]

    def test_the_handbooks_birth_moves_its_path_alone(
        self,
        container: ServiceContainer,
        engine_events: list[EngineEvent],
        project: Project,
    ) -> None:
        with scoped_session(container):
            container.document_service().bear_handbook(project, "Keep it short.\n")

        assert engine_events == [
            TreeHashMoved(
                f"draft-{project.number}/handbook.md", sha256_hex("Keep it short.\n")
            )
        ]

    def test_an_items_birth_moves_its_path_and_the_timeline(
        self,
        container: ServiceContainer,
        engine_events: list[EngineEvent],
        project: Project,
        project_session: models.Session,
    ) -> None:
        with scoped_session(container):
            container.document_service().bear_item(
                project, "notice", "The palette", project_session
            )

        folder = f"draft-{project.number}"
        assert engine_events == [
            TreeHashMoved(
                f"{folder}/items/1-the-palette.md",
                sha256_hex("---\ntitle: The palette\n---\n"),
            ),
            TreeHashMoved(
                f"{folder}/timeline.json",
                container.view_service().timeline(project).hash,
            ),
            ProjectChanged(project.id),
        ]
