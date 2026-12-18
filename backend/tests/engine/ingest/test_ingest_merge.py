"""The engine's side of the file put: the merge by ownership (design 1 §5.3, §6), driven as the sidecar drives it."""

import uuid
from datetime import UTC, datetime

import pilot_dsl as dsl
import pytest
from dependency_injector import providers
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app import models
from app.database import scoped_session
from app.engine.bus import DocumentModified, EngineEvent, ProjectChanged
from app.engine.ingest import Ingested, PathKind
from app.engine.paths import sha256_hex, tree_path
from app.engine.tree import TreeDocument
from app.models import (
    Block,
    Document,
    DocumentVersion,
    Environment,
    Project,
    User,
    Work,
)
from app.models.reference import ErrorKind, SessionState, UserKind, VersionCause
from app.services.container import ServiceContainer
from tests.engine.ingest.support import (
    ANSWERED,
    BROKEN,
    DRAFT,
    FROZEN,
    HANDBOOK,
    RETITLED,
    TENT_FRONT_MATTER,
    UNANSWERED,
    _bear_draft,
    _errors,
    _ingest,
    _open,
    _versions,
)
from tests.support.starts import configured_starts
from tests.support.supervisor import Supervise
from tests.support.turns import end_turns, turn_in_flight


class TestIngestServiceMerge:
    def test_a_record_line_the_save_changes_is_reverted(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        draft = _bear_draft(container, project, ANSWERED)
        path = f"draft-{project.number}/project.md"
        save = ANSWERED.replace("answer: Dome", "answer: Tunnel")

        answer = _ingest(container, path, save, environment, base=sha256_hex(ANSWERED))

        message = "block D1: `answer:` is the record's, ada's answer; reverted"
        assert answer == Ingested(
            kind=PathKind.DOCUMENT,
            content=ANSWERED.encode(),
            hash=sha256_hex(ANSWERED),
            stale=False,
            held=False,
            faults=(dsl.Fault(9, message),),
        )
        assert draft.ingested_text == save
        assert draft.published_text == ANSWERED
        assert _errors(session) == [
            (environment.id, path, ErrorKind.REVERTED, 9, message)
        ]

    def test_a_definition_under_a_persons_answer_is_reverted(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        project_session: models.Session,
    ) -> None:
        with scoped_session(container):
            item = container.document_service().bear_item(
                project, "decision", "Which tent?", project_session, ANSWERED
            )
        path = f"draft-{project.number}/items/1-which-tent.md"
        save = ANSWERED.replace("  - Tunnel\n", "  - Tunnel: sleeps two\n")

        answer = _ingest(container, path, save, environment)

        assert answer.content == ANSWERED.encode()
        assert answer.faults == (dsl.Fault(5, FROZEN),)
        assert session.get_one(Document, item.id).published_text == ANSWERED
        assert _errors(session) == [
            (environment.id, path, ErrorKind.REVERTED, 5, FROZEN)
        ]

    def test_undo_unfreezes_the_block(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        project_session: models.Session,
        person: User,
    ) -> None:
        with scoped_session(container):
            item = container.document_service().bear_item(
                project, "decision", "Which tent?", project_session, UNANSWERED
            )
        document = session.get_one(Document, item.id)
        path = f"draft-{project.number}/items/1-which-tent.md"
        save = UNANSWERED.replace("  - Tunnel\n", "  - Tunnel: sleeps two\n")
        with scoped_session(container):
            container.record_service().answer(document, "D1", person, "Dome")
        answered = document.published_text
        assert answered is not None
        frozen = _ingest(container, path, save, environment)
        with scoped_session(container):
            container.record_service().undo(item)

        thawed = _ingest(container, path, save, environment)

        assert frozen.faults == (dsl.Fault(5, FROZEN),)
        assert frozen.content == answered.encode()
        assert thawed.faults == ()
        assert document.published_text == save

    def test_a_registered_documents_prose_is_reverted_once_a_person_answered(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        project_session: models.Session,
    ) -> None:
        published = ANSWERED.replace(
            TENT_FRONT_MATTER, TENT_FRONT_MATTER + "\nRain is due.\n"
        )
        with scoped_session(container):
            item = container.document_service().bear_item(
                project, "decision", "Which tent?", project_session, published
            )
        document = session.get_one(Document, item.id)
        document.source_environment_id = environment.id
        document.source_path = "/work/Example/tents.md"
        session.flush()
        retitled = "title: Which tent for the lake?"
        save = published.replace("Rain is due.", "Sun all week.").replace(
            "title: Which tent?", retitled
        )

        answer = _ingest(
            container,
            f"draft-{project.number}/items/1-which-tent.md",
            save,
            environment,
        )

        merged = published.replace("title: Which tent?", retitled)
        prose = "the body prose reverted: a person has answered in the document"
        assert answer.content == merged.encode()
        assert answer.faults == (dsl.Fault(5, prose),)
        assert document.published_text == merged
        assert item.title == "Which tent for the lake?"

    def test_a_title_moved_into_a_reverted_heading_stays_in_the_front_matter(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        project_session: models.Session,
    ) -> None:
        published = ANSWERED.replace(
            TENT_FRONT_MATTER, TENT_FRONT_MATTER + "\nRain is due.\n"
        )
        with scoped_session(container):
            item = container.document_service().bear_item(
                project, "decision", "Which tent?", project_session, published
            )
        document = session.get_one(Document, item.id)
        document.source_environment_id = environment.id
        document.source_path = "/work/Example/tents.md"
        session.flush()
        save = published.replace(TENT_FRONT_MATTER, "# Which tent?\n")

        answer = _ingest(
            container,
            f"draft-{project.number}/items/1-which-tent.md",
            save,
            environment,
        )

        prose = "the body prose reverted: a person has answered in the document"
        assert answer.content == published.encode()
        assert answer.faults == (dsl.Fault(4, prose),)
        assert document.published_text == published
        assert item.title == "Which tent?"

    @pytest.mark.parametrize("name", ["handbook", "journal"])
    def test_a_block_a_non_draft_drops_is_restored(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        name: str,
    ) -> None:
        """The journal is ingested under the handbook's rules (DB 634)."""
        documents = container.document_service()
        bear = documents.bear_handbook if name == "handbook" else documents.bear_journal
        with scoped_session(container):
            handbook = bear(project, HANDBOOK)

        answer = _ingest(
            container,
            f"draft-{project.number}/{name}.md",
            "Keep it shorter.\n",
            environment,
        )

        restored = HANDBOOK.replace("Keep it short.", "Keep it shorter.")
        assert answer.content == restored.encode()
        assert answer.faults == (
            dsl.Fault(3, "block D1: only the draft's blocks may be removed; restored"),
        )
        assert handbook.published_text == restored

    def test_a_block_the_draft_drops_goes(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        draft = _bear_draft(container, project, ANSWERED)

        answer = _ingest(
            container,
            f"draft-{project.number}/project.md",
            "# Which tent?\n",
            environment,
        )

        assert answer.content is None
        assert answer.faults == ()
        assert draft.published_text == "# Which tent?\n"
        assert list(session.scalars(select(Block))) == []

    @pytest.mark.parametrize(
        ("save", "faults"),
        [
            pytest.param(
                ANSWERED.replace("  - Tunnel\n", "  - Tunnel: sleeps two\n"),
                (dsl.Fault(5, FROZEN),),
                id="answered-frozen",
            ),
            pytest.param(
                "# Which tent?\n",
                (
                    dsl.Fault(
                        3, "block D1: only the draft's blocks may be removed; restored"
                    ),
                ),
                id="dropped-restored",
            ),
        ],
    )
    def test_past_create_the_project_document_is_no_draft(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        save: str,
        faults: tuple[dsl.Fault, ...],
    ) -> None:
        """A person's answered block freezes, and no block goes, from Create
        project on (F47.4, F32.7)."""
        draft = _bear_draft(container, project, ANSWERED)
        _open(session, project, "tents")

        answer = _ingest(container, "tents/project.md", save, environment)

        assert not answer.held
        assert answer.faults == faults
        assert answer.content is not None
        assert draft.published_text == answer.content.decode()
        assert [block.local_id for block in session.scalars(select(Block))] == ["D1"]

    def test_past_create_its_slug_is_read_by_nothing(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        """No later save moves the folder (DB decision 1), nor is its slug a
        fault."""
        draft = _bear_draft(container, project, DRAFT)
        _open(session, project, "badges")
        save = "---\ntitle: Badge palette\nslug: Not A Slug\n---\n"

        answer = _ingest(container, "badges/project.md", save, environment)

        assert (answer.held, answer.faults) == (False, ())
        assert draft.published_text == save
        assert (project.slug, project.name) == ("badges", "Badge palette")
        assert isinstance(
            container.tree_service().resolve("badges/project.md"), TreeDocument
        )

    def test_an_agent_edit_of_the_opening_is_reverted(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        person: User,
        environment: Environment,
    ) -> None:
        with scoped_session(container):
            opening = container.document_service().bear_opening(
                project, "Badges", person, "We need badges.\n"
            )
        path = f"draft-{project.number}/items/1-badges.md"

        answer = _ingest(container, path, "We need badges soon.\n", environment)

        assert answer.content == b"We need badges.\n"
        assert answer.faults == (
            dsl.Fault(1, "the opening is the record's: the save is reverted"),
        )
        assert session.get_one(Document, opening.id).published_text == (
            "We need badges.\n"
        )

    @pytest.mark.parametrize(
        ("save", "line"),
        [
            ("We need badges\n```decision id=D1\noptions:\n  - Dome\n", 1),
            ("We need badges.\n```question id=Q1\nnote: [a]\n```\n", None),
            (b"We need \x00badges.\n", 1),
            ("We need badges.\n```question id=Q1\nby: nobody\n```\n", None),
        ],
    )
    def test_a_faulty_save_of_the_opening_is_reverted_never_held(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        person: User,
        environment: Environment,
        save: str | bytes,
        line: int | None,
    ) -> None:
        with scoped_session(container):
            opening = container.document_service().bear_opening(
                project, "Badges", person, "We need badges.\n"
            )
        path = f"draft-{project.number}/items/1-badges.md"

        answer = _ingest(container, path, save, environment)

        reverted = "the opening is the record's: the save is reverted"
        assert (answer.held, answer.content) == (False, b"We need badges.\n")
        assert answer.faults == (dsl.Fault(line, reverted),)
        assert _errors(session) == [
            (environment.id, path, ErrorKind.REVERTED, line, reverted)
        ]
        assert session.get_one(Document, opening.id).published_text == (
            "We need badges.\n"
        )
        assert list(session.scalars(select(Block))) == []

    def test_an_opening_holding_an_unclosed_fence_saved_as_is_is_kept(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        person: User,
        environment: Environment,
    ) -> None:
        words = "We need badges.\n```decision id=D1\n"
        with scoped_session(container):
            container.document_service().bear_opening(project, "Badges", person, words)
        path = f"draft-{project.number}/items/1-badges.md"

        answer = _ingest(container, path, words, environment)

        assert (answer.held, answer.content, answer.faults) == (False, None, ())
        assert _errors(session) == []

    def test_the_writing_columns_take_the_saves_session(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        project_session: models.Session,
    ) -> None:
        draft = _bear_draft(container, project, DRAFT)
        path = f"draft-{project.number}/project.md"
        turn_in_flight(session, project_session)

        _ingest(container, path, BROKEN, environment, session=project_session)
        since = draft.writing_since
        _ingest(container, path, RETITLED, environment, session=project_session)

        assert draft.ingested_session_id == project_session.id
        assert draft.writing_session_id == project_session.id
        assert since is not None
        assert draft.writing_since == since

    def test_a_save_of_another_session_takes_the_writing_columns(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        project_session: models.Session,
    ) -> None:
        later = models.Session(
            project_id=project.id,
            environment_id=environment.id,
            kind_code="work",
            cwd="/work/Example",
            token_hash="2" * 64,
            state_code=SessionState.RUNNING,
        )
        session.add(later)
        session.flush()
        draft = _bear_draft(container, project, DRAFT)
        path = f"draft-{project.number}/project.md"
        turn_in_flight(session, project_session)
        turn_in_flight(session, later)

        _ingest(container, path, BROKEN, environment, session=project_session)
        since = draft.writing_since
        _ingest(container, path, RETITLED, environment, session=later)

        assert draft.ingested_session_id == later.id
        assert draft.writing_session_id == later.id
        assert since is not None
        assert draft.writing_since is not None
        assert draft.writing_since > since

    def test_a_save_with_no_session_writes_none(
        self, container: ServiceContainer, project: Project, environment: Environment
    ) -> None:
        draft = _bear_draft(container, project, DRAFT)

        _ingest(container, f"draft-{project.number}/project.md", RETITLED, environment)

        assert draft.ingested_session_id is None
        assert draft.writing_session_id is None
        assert draft.writing_since is None


ACTION = """---
title: Put the key into OpenBao
---

```action id=A1
```
"""


DONE = ACTION.replace(
    "```action id=A1\n",
    "```action id=A1\ndone: 2026-11-05T10:30:00Z\nby: agent\n"
    "note: Put in; the deploy read it\n",
)


@pytest.fixture
def placing(container: ServiceContainer, supervise: Supervise) -> None:
    """The container's start on a controller, its loops never run, through
    which a close places the job after it."""
    container.session_start_service.override(
        providers.Object(configured_starts(container, supervise))
    )


def _brain(db: DbSession, project: Project, environment: Environment) -> models.Session:
    """A chat of the project's, a session of Pilot's own."""
    chat = models.Session(
        project_id=project.id,
        environment_id=environment.id,
        kind_code="chat",
        cwd="/work/PilotProjects",
        token_hash="2" * 64,
        state_code=SessionState.RUNNING,
    )
    db.add(chat)
    db.flush()
    return chat


def _jobs_after(db: DbSession, item_id: uuid.UUID) -> list[uuid.UUID]:
    return list(db.scalars(select(Work.id).where(Work.trigger_item_id == item_id)))


@pytest.mark.usefixtures("placing")
class TestIngestServiceOwnItemDone:
    """A save of an item of Pilot's own that writes its last open block's
    `done` closes it, Pilot's, cause `settled`, with no job after it (P-181,
    P-182)."""

    def test_the_save_that_writes_its_last_open_blocks_done_closes_it(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        brain = _brain(session, project, environment)
        with scoped_session(container):
            item = container.document_service().bear_item(
                project, "action", "Put the key into OpenBao", brain, ACTION
            )
        path = tree_path(project, session.get_one(Document, item.id).path)

        answer = _ingest(
            container, path, DONE, environment, base=sha256_hex(ACTION), session=brain
        )

        assert (answer.held, answer.faults) == (False, ())
        assert session.get_one(Document, item.id).published_text == DONE
        agent = session.scalars(
            select(User).where(User.kind_code == UserKind.AGENT)
        ).one()
        assert item.done_at is not None
        assert (item.done_cause_code, item.done_by_user_id) == ("settled", agent.id)
        assert _jobs_after(session, item.id) == []
        # Consumed by the Session the save is credited to: no Undo (D226).
        assert item.consumed_session_id == brain.id

    def test_a_held_save_closes_nothing(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        brain = _brain(session, project, environment)
        with scoped_session(container):
            item = container.document_service().bear_item(
                project, "action", "Put the key into OpenBao", brain, ACTION
            )
        path = tree_path(project, session.get_one(Document, item.id).path)

        answer = _ingest(container, path, DONE + BROKEN, environment, session=brain)

        assert answer.held
        assert item.done_at is None

    def test_an_item_a_workers_session_added_stays_open(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        project_session: models.Session,
    ) -> None:
        with scoped_session(container):
            item = container.document_service().bear_item(
                project, "action", "Put the key into OpenBao", project_session, ACTION
            )
        path = tree_path(project, session.get_one(Document, item.id).path)

        answer = _ingest(container, path, DONE, environment, base=sha256_hex(ACTION))

        assert answer.held is False
        assert item.done_at is None


class TestIngestServiceLateSave:
    """A save credited to a session with no turn in flight, its turn ended
    before the save landed, stays that session's: it cuts the session's
    `turn` Version at once and leaves no session writing the document
    (P-103's ruling; D077)."""

    @pytest.mark.parametrize("turned", ["ended", "none"])
    def test_it_cuts_its_sessions_version_at_once(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        project_session: models.Session,
        turned: str,
    ) -> None:
        draft = _bear_draft(container, project, DRAFT)
        if turned == "ended":
            turn_in_flight(session, project_session)
            end_turns(session, project_session)
        before = datetime.now(UTC)

        _ingest(
            container,
            f"draft-{project.number}/project.md",
            RETITLED,
            environment,
            session=project_session,
        )

        after = datetime.now(UTC)
        assert (
            draft.ingested_session_id,
            draft.writing_session_id,
            draft.writing_since,
        ) == (project_session.id, None, None)
        assert _versions(session, draft) == [
            (1, VersionCause.BORN, DRAFT, None),
            (2, VersionCause.TURN, RETITLED, project_session.id),
        ]
        cut = session.scalars(
            select(DocumentVersion.created_at).where(
                DocumentVersion.document_id == draft.id, DocumentVersion.number == 2
            )
        ).one()
        # The document's Edited time is its latest `turn` Version's (F28.7).
        assert before <= cut <= after

    def test_a_save_that_moves_no_text_cuts_nothing(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        project_session: models.Session,
    ) -> None:
        draft = _bear_draft(container, project, DRAFT)

        _ingest(
            container,
            f"draft-{project.number}/project.md",
            DRAFT,
            environment,
            session=project_session,
        )

        assert (draft.ingested_session_id, draft.writing_session_id) == (
            project_session.id,
            None,
        )
        assert _versions(session, draft) == [(1, VersionCause.BORN, DRAFT, None)]

    def test_a_held_save_cuts_nothing_and_stands_held(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        project_session: models.Session,
    ) -> None:
        """No turn end is left to follow it up (F79): it shows held until a
        session of the project meets its fault."""
        draft = _bear_draft(container, project, DRAFT)
        path = f"draft-{project.number}/project.md"

        answer = _ingest(container, path, BROKEN, environment, session=project_session)

        assert answer.held
        assert (draft.ingested_session_id, draft.writing_session_id) == (
            project_session.id,
            None,
        )
        assert _versions(session, draft) == [(1, VersionCause.BORN, DRAFT, None)]
        assert container.tree_service().held_path(path)

    def test_a_record_write_since_the_last_version_is_in_its_version(
        self,
        session: DbSession,
        container: ServiceContainer,
        engine_events: list[EngineEvent],
        project: Project,
        environment: Environment,
        project_session: models.Session,
        person: User,
    ) -> None:
        """As at a turn's end: its Version is of the published text, moved
        since the last Version whoever moved it; the Edited time it moves is
        told to the browsers."""
        text = "# Badges\n\n```question id=Q1\ndefault: Blue\n```\n"
        draft = _bear_draft(container, project, text)
        with scoped_session(container):
            container.record_service().answer(draft, "Q1", person, "Green")
        answered = draft.published_text
        assert answered is not None
        path = f"draft-{project.number}/project.md"
        engine_events.clear()

        _ingest(container, path, answered, environment, session=project_session)

        assert _versions(session, draft) == [
            (1, VersionCause.BORN, text, None),
            (2, VersionCause.TURN, answered, project_session.id),
        ]
        assert engine_events == [
            DocumentModified(project.id, path),
            ProjectChanged(project.id),
        ]

    def test_a_held_save_after_a_record_write_cuts_nothing(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        project_session: models.Session,
        person: User,
    ) -> None:
        """The published text moved since the last Version, a person's answer:
        a held save cuts no Version of it."""
        text = "# Badges\n\n```question id=Q1\ndefault: Blue\n```\n"
        draft = _bear_draft(container, project, text)
        with scoped_session(container):
            container.record_service().answer(draft, "Q1", person, "Green")
        path = f"draft-{project.number}/project.md"

        answer = _ingest(container, path, BROKEN, environment, session=project_session)

        assert answer.held
        assert _versions(session, draft) == [(1, VersionCause.BORN, text, None)]

    def test_another_sessions_writing_stands(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        project_session: models.Session,
    ) -> None:
        """The late save writes no document, nor lets go of one another
        session's turn is writing."""
        writing = models.Session(
            project_id=project.id,
            environment_id=environment.id,
            kind_code="work",
            cwd="/work/Example",
            token_hash="2" * 64,
            state_code=SessionState.RUNNING,
        )
        session.add(writing)
        session.flush()
        turn_in_flight(session, writing)
        draft = _bear_draft(container, project, DRAFT)
        path = f"draft-{project.number}/project.md"
        _ingest(container, path, BROKEN, environment, session=writing)
        since = draft.writing_since

        _ingest(container, path, RETITLED, environment, session=project_session)

        assert (
            draft.ingested_session_id,
            draft.writing_session_id,
            draft.writing_since,
        ) == (project_session.id, writing.id, since)
        assert _versions(session, draft) == [
            (1, VersionCause.BORN, DRAFT, None),
            (2, VersionCause.TURN, RETITLED, project_session.id),
        ]

    def test_after_its_turns_end_on_a_document_the_turn_saved_its_own_version(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        project_session: models.Session,
    ) -> None:
        """A turn's end that commits before the late save cuts the turn's
        save; the late save then cuts its own, both the session's."""
        draft = _bear_draft(container, project, DRAFT)
        path = f"draft-{project.number}/project.md"
        turn_in_flight(session, project_session)
        _ingest(container, path, RETITLED, environment, session=project_session)
        end_turns(session, project_session)
        with scoped_session(container):
            container.document_service().turn_ended(project_session)
        later = RETITLED.replace("Which colours", "Which two colours")

        _ingest(container, path, later, environment, session=project_session)

        assert draft.writing_session_id is None
        assert _versions(session, draft) == [
            (1, VersionCause.BORN, DRAFT, None),
            (2, VersionCause.TURN, RETITLED, project_session.id),
            (3, VersionCause.TURN, later, project_session.id),
        ]
