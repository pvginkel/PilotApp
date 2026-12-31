"""Documents versioned at a turn's end (design 1 §7), and their lock and owner."""

from flask import Flask
from sqlalchemy import text as sql
from sqlalchemy.orm import Session as DbSession

from app import models
from app.database import scoped_session
from app.engine.bus import EngineEvent, ProjectChanged
from app.engine.paths import sha256_hex
from app.extensions import db
from app.models import Document, Environment, Item, Project, User
from app.models.reference import SessionState, UserKind, VersionCause
from app.services.container import ServiceContainer
from tests.engine.documents.support import BROKEN, _versions
from tests.support.environments import environment_rows
from tests.support.turns import turn_in_flight


class TestDocumentServiceLock:
    def test_lock_reads_the_document_and_its_owner_as_committed(
        self, committed_app: Flask
    ) -> None:
        container = committed_app.container
        with scoped_session(container) as session:
            person = User(
                kind_code=UserKind.PERSON,
                subject="subject-ada",
                handle="ada",
                name="Ada Example",
                avatar_slot=1,
            )
            session.add(person)
            session.flush()
            project = Project(created_by_user_id=person.id)
            session.add(project)
            session.add_all(environment_rows("example-env-1", "Example-1"))
            session.flush()
            run = models.Session(
                project_id=project.id,
                environment_id="example-env-1",
                kind_code="work",
                cwd="/work/Example",
                token_hash="1" * 64,
                state_code=SessionState.RUNNING,
            )
            session.add(run)
            session.flush()
            documents = container.document_service()
            draft_id = documents.bear_draft(project, "# Badges\n").id
            item_id = documents.bear_item(project, "notice", "The palette", run).id

        with committed_app.app_context():
            engine = db.engine
        with scoped_session(container) as session:
            draft = session.get_one(Document, draft_id)
            item = session.get_one(Item, item_id)
            owner = session.get_one(Project, draft.project_id)
            with engine.begin() as other:
                other.execute(
                    sql(
                        "UPDATE documents SET published_text = 'x', published_hash = 'x'"
                        " WHERE id = :id"
                    ),
                    {"id": draft_id},
                )
                other.execute(
                    sql("UPDATE projects SET name = 'Palette' WHERE id = :id"),
                    {"id": owner.id},
                )
                other.execute(
                    sql("UPDATE items SET title = 'Colours' WHERE id = :id"),
                    {"id": item_id},
                )
            assert owner.name == "Badges"

            documents = container.document_service()
            documents.lock(draft)
            documents.lock(session.get_one(Document, item_id))

            assert draft.published_text == "x"
            assert owner.name == "Palette"
            assert item.title == "Colours"


class TestDocumentServiceOwner:
    def test_a_project_documents_owner_is_its_project(
        self, container: ServiceContainer, project: Project
    ) -> None:
        draft = container.document_service().bear_draft(project)

        assert container.document_service().owner(draft) == (project, None)

    def test_a_prose_items_owner_is_its_project_and_item(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
    ) -> None:
        documents = container.document_service()
        item = documents.bear_item(project, "notice", "The palette", project_session)

        assert documents.owner(session.get_one(Document, item.id)) == (project, item)


class TestDocumentServiceVersions:
    def test_a_version_is_numbered_after_the_highest(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
    ) -> None:
        documents = container.document_service()
        draft = documents.bear_draft(project, "# Badges\n")
        documents.publish(draft, "# Badge colours\n")

        documents.cut_version(draft, VersionCause.TURN, project_session.id)
        documents.cut_version(draft, VersionCause.DONE)

        assert [
            (version.number, version.cause_code, version.text, version.session_id)
            for version in _versions(session, draft)
        ] == [
            (1, VersionCause.BORN, "# Badges\n", None),
            (2, VersionCause.TURN, "# Badge colours\n", project_session.id),
            (3, VersionCause.DONE, "# Badge colours\n", None),
        ]
        assert _versions(session, draft)[2].hash == sha256_hex("# Badge colours\n")


def _save(
    container: ServiceContainer,
    environment: Environment,
    path: str,
    text: str,
    run: models.Session,
) -> None:
    """`run`'s save of `path` in its turn, which it is then writing."""
    turn_in_flight(container.db_session(), run)
    container.ingest_service().ingest(path, text.encode(), None, environment, run)


class TestDocumentServiceCutTurnVersion:
    def test_a_moved_text_is_cut_of_the_session(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
    ) -> None:
        documents = container.document_service()
        draft = documents.bear_draft(project, "# Badges\n")
        documents.cut_version(draft, VersionCause.DONE)
        documents.publish(draft, "# Badge colours\n")

        assert documents.cut_turn_version(draft, project_session.id)

        assert [
            (version.number, version.cause_code, version.text, version.session_id)
            for version in _versions(session, draft)
        ] == [
            (1, VersionCause.BORN, "# Badges\n", None),
            (2, VersionCause.DONE, "# Badges\n", None),
            (3, VersionCause.TURN, "# Badge colours\n", project_session.id),
        ]

    def test_a_text_its_last_version_holds_is_not_cut(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
    ) -> None:
        """Its last Version's hash, not the first's, whatever its cause."""
        documents = container.document_service()
        draft = documents.bear_draft(project, "# Badges\n")
        documents.publish(draft, "# Badge colours\n")
        documents.cut_version(draft, VersionCause.DONE)

        assert not documents.cut_turn_version(draft, project_session.id)

        assert len(_versions(session, draft)) == 2


class TestDocumentServiceTurnEnded:
    def test_a_turn_end_that_lets_a_document_go_changes_its_project(
        self,
        container: ServiceContainer,
        engine_events: list[EngineEvent],
        project: Project,
        environment: Environment,
        project_session: models.Session,
    ) -> None:
        """Pilot's dots go from the open screens at the turn's end, whatever
        the Session's state, a stopped one's included (F35)."""
        documents = container.document_service()
        with scoped_session(container):
            documents.bear_handbook(project, "# Handbook\n")
        folder = f"draft-{project.number}"
        _save(
            container,
            environment,
            f"{folder}/handbook.md",
            "# Handbook\n",
            project_session,
        )
        project_session.state_code = SessionState.STOPPED
        with scoped_session(container):
            pass
        engine_events.clear()

        with scoped_session(container):
            documents.turn_ended(project_session)

        assert engine_events == [ProjectChanged(project.id)]

    def test_a_turn_end_with_no_document_written_changes_nothing(
        self,
        container: ServiceContainer,
        engine_events: list[EngineEvent],
        project: Project,
        project_session: models.Session,
    ) -> None:
        documents = container.document_service()
        with scoped_session(container):
            documents.bear_handbook(project, "# Handbook\n")
        engine_events.clear()

        with scoped_session(container):
            documents.turn_ended(project_session)

        assert engine_events == []

    def test_a_turn_end_clears_the_writing_and_versions_what_moved(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        project_session: models.Session,
    ) -> None:
        documents = container.document_service()
        draft = documents.bear_draft(project, "# Badges\n")
        _save(
            container,
            environment,
            f"draft-{project.number}/project.md",
            "# Badge colours\n",
            project_session,
        )
        assert draft.writing_session_id == project_session.id

        held = documents.turn_ended(project_session)

        assert held == []
        assert (draft.writing_session_id, draft.writing_since) == (None, None)
        assert [
            (version.number, version.cause_code, version.text, version.session_id)
            for version in _versions(session, draft)
        ] == [
            (1, VersionCause.BORN, "# Badges\n", None),
            (2, VersionCause.TURN, "# Badge colours\n", project_session.id),
        ]

    def test_no_version_where_the_published_hash_did_not_move(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        project_session: models.Session,
    ) -> None:
        documents = container.document_service()
        draft = documents.bear_draft(project, "# Badges\n")
        _save(
            container,
            environment,
            f"draft-{project.number}/project.md",
            "# Badges\n",
            project_session,
        )

        assert documents.turn_ended(project_session) == []

        assert draft.writing_session_id is None
        assert len(_versions(session, draft)) == 1

    def test_a_record_write_since_the_last_version_is_versioned(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        project_session: models.Session,
        person: User,
    ) -> None:
        documents = container.document_service()
        text = "# Badges\n\n```question id=Q1\ndefault: Blue\n```\n"
        draft = documents.bear_draft(project, text)
        _save(
            container,
            environment,
            f"draft-{project.number}/project.md",
            text,
            project_session,
        )
        container.record_service().answer(draft, "Q1", person, "Green")

        documents.turn_ended(project_session)

        assert [
            (version.cause_code, version.text) for version in _versions(session, draft)
        ] == [(VersionCause.BORN, text), (VersionCause.TURN, draft.published_text)]

    def test_a_held_path_is_returned_and_not_versioned(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        project_session: models.Session,
    ) -> None:
        documents = container.document_service()
        draft = documents.bear_draft(project, "# Badges\n")
        item = documents.bear_item(project, "notice", "The palette", project_session)
        handbook = documents.bear_handbook(project)
        folder = f"draft-{project.number}"
        _save(container, environment, f"{folder}/project.md", BROKEN, project_session)
        _save(
            container,
            environment,
            f"{folder}/items/1-the-palette.md",
            BROKEN,
            project_session,
        )
        _save(
            container, environment, f"{folder}/handbook.md", "Short.\n", project_session
        )

        held = documents.turn_ended(project_session)

        assert held == [f"{folder}/items/1-the-palette.md", f"{folder}/project.md"]
        assert [len(_versions(session, draft)), len(_versions(session, handbook))] == [
            1,
            2,
        ]
        assert len(_versions(session, session.get_one(Document, item.id))) == 1
        assert {
            document.writing_session_id
            for document in (draft, handbook, session.get_one(Document, item.id))
        } == {None}

    def test_another_sessions_documents_are_left_as_they_are(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        project_session: models.Session,
    ) -> None:
        other = models.Session(
            project_id=project.id,
            environment_id=environment.id,
            kind_code="work",
            cwd="/work/Example",
            token_hash="2" * 64,
            state_code=SessionState.RUNNING,
        )
        session.add(other)
        session.flush()
        documents = container.document_service()
        draft = documents.bear_draft(project, "# Badges\n")
        handbook = documents.bear_handbook(project)
        folder = f"draft-{project.number}"
        _save(
            container,
            environment,
            f"{folder}/project.md",
            "# Palette\n",
            project_session,
        )
        _save(container, environment, f"{folder}/handbook.md", BROKEN, other)
        writing_since = handbook.writing_since

        assert documents.turn_ended(project_session) == []

        assert draft.writing_session_id is None
        assert (handbook.writing_session_id, handbook.writing_since) == (
            other.id,
            writing_since,
        )
        assert len(_versions(session, handbook)) == 1

    def test_a_second_turn_end_finds_nothing(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        project_session: models.Session,
    ) -> None:
        documents = container.document_service()
        draft = documents.bear_draft(project, "# Badges\n")
        _save(
            container,
            environment,
            f"draft-{project.number}/project.md",
            BROKEN,
            project_session,
        )
        assert documents.turn_ended(project_session) == [
            f"draft-{project.number}/project.md"
        ]

        assert documents.turn_ended(project_session) == []
        assert len(_versions(session, draft)) == 1
