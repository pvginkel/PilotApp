"""The record's own writes: a person's answer, Done on an action, undo, Done on a document, Read and Reviewed (design 1 §6.4, F32.4), and the events they publish."""

import json

import pytest
from sqlalchemy.orm import Session as DbSession

from app import models
from app.database import scoped_session
from app.engine.bus import EngineEvent, ProjectChanged, TreeHashMoved
from app.engine.paths import sha256_hex
from app.exceptions import InvalidOperationException
from app.models import Document, Project, User
from app.services.container import ServiceContainer
from tests.engine.record.support import (
    DECISION,
    FINISH,
    NOTICE,
    RECOMMENDED,
    TWO_ASKS,
    _bear,
    _done,
    _textless,
    _versions,
    _z,
)
from tests.support.fake_sidecar import FakeSidecar


class TestRecordServiceCloseUnanswered:
    def test_every_open_item_but_the_opening_is_done_unanswered(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
        person: User,
    ) -> None:
        documents = container.document_service()
        opening = documents.bear_opening(project, "Camp", person, "Let's camp.\n")
        decision, _ = _bear(
            session,
            container,
            project,
            project_session,
            "decision",
            "Which tent?",
            DECISION,
        )
        notice, _ = _bear(
            session, container, project, project_session, "notice", "Palette", NOTICE
        )
        work = _textless(session, project, project_session, "work", seq=4)
        wait = _textless(session, project, project_session, "timed_wait", seq=5)
        records = container.record_service()
        records.read(notice, person)
        read = _done(notice)

        records.close_unanswered(project, person, FINISH)

        assert [_done(item) for item in (decision, work, wait)] == [
            (FINISH, "finished", person.id)
        ] * 3
        assert _done(notice) == read
        assert _done(opening) == (None, None, None)

    def test_the_text_is_untouched(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
        person: User,
    ) -> None:
        _, document = _bear(
            session,
            container,
            project,
            project_session,
            "decision",
            "Which tent?",
            DECISION,
        )
        versions = _versions(session, document)

        container.record_service().close_unanswered(project, person, FINISH)

        assert document.published_text == DECISION
        assert _versions(session, document) == versions

    def test_a_closed_item_offers_no_undo(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
        person: User,
    ) -> None:
        item, _ = _bear(
            session, container, project, project_session, "notice", "Palette", NOTICE
        )
        records = container.record_service()
        records.close_unanswered(project, person, FINISH)

        with pytest.raises(InvalidOperationException) as refused:
            records.undo(item)

        assert refused.value.cause == "an item done as finished offers no undo"

    def test_another_projects_items_stay_open(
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
        item, _ = _bear(
            session, container, project, project_session, "notice", "Palette", NOTICE
        )

        container.record_service().close_unanswered(other, person, FINISH)

        assert _done(item) == (None, None, None)

    def test_the_close_moves_the_timeline_once(
        self,
        session: DbSession,
        container: ServiceContainer,
        engine_events: list[EngineEvent],
        project: Project,
        project_session: models.Session,
        person: User,
    ) -> None:
        for title in ("Palette", "Badges"):
            _bear(session, container, project, project_session, "notice", title, NOTICE)
        with scoped_session(container):
            pass
        engine_events.clear()

        with scoped_session(container):
            container.record_service().close_unanswered(project, person, FINISH)

        assert engine_events == [
            TreeHashMoved(
                f"draft-{project.number}/timeline.json",
                container.view_service().timeline(project).hash,
            ),
            ProjectChanged(project.id),
        ]

    def test_with_nothing_open_nothing_moves(
        self,
        container: ServiceContainer,
        engine_events: list[EngineEvent],
        project: Project,
        person: User,
    ) -> None:
        with scoped_session(container):
            container.record_service().close_unanswered(project, person, FINISH)

        assert engine_events == []


class TestRecordServiceEvents:
    def test_an_answer_moves_its_path_and_the_timeline_and_modifies_nothing(
        self,
        session: DbSession,
        container: ServiceContainer,
        engine_events: list[EngineEvent],
        project: Project,
        project_session: models.Session,
        person: User,
    ) -> None:
        item, document = _bear(
            session,
            container,
            project,
            project_session,
            "decision",
            "Which tent?",
            DECISION,
        )
        with scoped_session(container):
            pass
        engine_events.clear()

        with scoped_session(container):
            container.record_service().answer(document, "D1", person, "Tunnel")
            assert engine_events == []

        assert document.published_text is not None
        assert engine_events == [
            TreeHashMoved(
                f"draft-{project.number}/items/1-which-tent.md",
                sha256_hex(document.published_text),
            ),
            ProjectChanged(project.id),
            TreeHashMoved(
                f"draft-{project.number}/timeline.json",
                container.view_service().timeline(project).hash,
            ),
        ]

    def test_an_answer_in_a_document_moves_its_path_and_its_project(
        self,
        session: DbSession,
        container: ServiceContainer,
        engine_events: list[EngineEvent],
        project: Project,
        project_session: models.Session,
        person: User,
    ) -> None:
        item, document = _bear(
            session,
            container,
            project,
            project_session,
            "document",
            "Camp plan",
            TWO_ASKS,
        )
        with scoped_session(container):
            pass
        engine_events.clear()

        with scoped_session(container):
            container.record_service().answer(document, "D1", person, "Dome")

        assert document.published_text is not None
        assert engine_events == [
            TreeHashMoved(
                f"draft-{project.number}/items/1-camp-plan.md",
                sha256_hex(document.published_text),
            ),
            ProjectChanged(project.id),
        ]

    @pytest.mark.parametrize("write", ["read", "undo"])
    def test_a_mark_and_its_undo_move_the_timeline_alone(
        self,
        session: DbSession,
        container: ServiceContainer,
        engine_events: list[EngineEvent],
        project: Project,
        project_session: models.Session,
        person: User,
        write: str,
    ) -> None:
        item, _ = _bear(
            session,
            container,
            project,
            project_session,
            "notice",
            "The palette",
            NOTICE,
        )
        records = container.record_service()
        if write == "undo":
            records.read(item, person)
        with scoped_session(container):
            pass
        engine_events.clear()

        with scoped_session(container):
            if write == "undo":
                records.undo(item)
            else:
                records.read(item, person)

        assert engine_events == [
            TreeHashMoved(
                f"draft-{project.number}/timeline.json",
                container.view_service().timeline(project).hash,
            ),
            ProjectChanged(project.id),
        ]

    def test_done_moves_its_path_and_the_timeline(
        self,
        session: DbSession,
        container: ServiceContainer,
        engine_events: list[EngineEvent],
        project: Project,
        project_session: models.Session,
        person: User,
    ) -> None:
        item, document = _bear(
            session,
            container,
            project,
            project_session,
            "document",
            "Camp plan",
            RECOMMENDED,
        )
        with scoped_session(container):
            pass
        engine_events.clear()

        with scoped_session(container):
            container.record_service().done(item, person)

        assert document.published_text is not None
        assert engine_events == [
            TreeHashMoved(
                f"draft-{project.number}/items/1-camp-plan.md",
                sha256_hex(document.published_text),
            ),
            ProjectChanged(project.id),
            TreeHashMoved(
                f"draft-{project.number}/timeline.json",
                container.view_service().timeline(project).hash,
            ),
        ]

    def test_the_timeline_shows_the_done(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
        person: User,
    ) -> None:
        item, document = _bear(
            session,
            container,
            project,
            project_session,
            "decision",
            "Which tent?",
            DECISION,
        )

        container.record_service().answer(document, "D1", person, "Tunnel")

        shown = json.loads(container.view_service().timeline(project).text)
        assert shown["items"][0]["done"] == {
            "at": _z(item.done_at),
            "cause": "answered",
            "by": "ada",
        }


class TestRecordServiceSequences:
    """Design 1 §5.8's second sequence and the held case of §5.2, through the
    fake sidecar."""

    def test_a_record_write_reaches_the_file(
        self,
        session: DbSession,
        container: ServiceContainer,
        fake_sidecar: FakeSidecar,
        project: Project,
        project_session: models.Session,
        person: User,
    ) -> None:
        with scoped_session(container):
            item = container.document_service().bear_item(
                project, "decision", "Which tent?", project_session, DECISION
            )
        fake_sidecar.drain()
        path = f"draft-{project.number}/items/1-which-tent.md"
        document = session.get_one(Document, item.id)

        with scoped_session(container):
            container.record_service().answer(document, "D1", person, "Tunnel")

        assert fake_sidecar.drain() == [path, f"draft-{project.number}/timeline.json"]
        assert fake_sidecar.text(path) == document.published_text

        with scoped_session(container):
            container.record_service().undo(item)

        assert fake_sidecar.drain() == [path, f"draft-{project.number}/timeline.json"]
        assert fake_sidecar.text(path) == DECISION

    def test_a_write_while_held_rides_the_next_clean_save(
        self,
        session: DbSession,
        container: ServiceContainer,
        fake_sidecar: FakeSidecar,
        project: Project,
        project_session: models.Session,
        person: User,
    ) -> None:
        with scoped_session(container):
            item = container.document_service().bear_item(
                project, "document", "Camp plan", project_session, TWO_ASKS
            )
        fake_sidecar.drain()
        path = f"draft-{project.number}/items/1-camp-plan.md"
        broken = TWO_ASKS + "\n```question id=Q2\n"
        fake_sidecar.save(path, broken)
        assert container.tree_service().held_path(path)
        document = session.get_one(Document, item.id)

        with scoped_session(container):
            container.record_service().answer(document, "D1", person, "Dome")

        answered = document.published_text
        assert answered is not None
        assert "answer: Dome\nby: ada\n" in answered
        assert fake_sidecar.drain() == []
        assert container.tree_service().read(path).content == broken.encode()

        fixed = TWO_ASKS.replace("# Camp plan\n", "# Camp plan\n\nRain is due.\n")
        answer = fake_sidecar.save(path, fixed)

        merged = answered.replace("# Camp plan\n", "# Camp plan\n\nRain is due.\n")
        assert not container.tree_service().held_path(path)
        assert answer.content == merged.encode()
        assert fake_sidecar.text(path) == merged
        assert document.published_text == merged
