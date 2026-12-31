"""The engine's side of the file put (design 1 §5.3, §6), driven as the sidecar drives it: its events and sequences, a save of `plan.json` among them."""

import json
from datetime import UTC, datetime

import pilot_dsl as dsl
import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session as DbSession

from app import models
from app.database import scoped_session
from app.engine.bus import (
    DocumentModified,
    EngineEvent,
    ErrorsRaised,
    ErrorsResolved,
    ProjectChanged,
    TreeHashMoved,
)
from app.engine.ingest import Ingested, PathKind
from app.engine.paths import sha256_hex
from app.engine.tree import TreeFile
from app.exceptions import RecordNotFoundException
from app.models import Document, Environment, PlanTask, Project, SaveError
from app.models.reference import ErrorKind, TaskStatus
from app.services.container import ServiceContainer
from tests.engine.ingest.support import (
    ANSWERED,
    BROKEN,
    DRAFT,
    FROZEN,
    MISSPELT_PLAN,
    PLAN,
    RETITLED,
    TENT_FRONT_MATTER,
    UNANSWERED,
    _bear_draft,
    _errors,
    _ingest,
)
from tests.support.environments import add_environment
from tests.support.fake_sidecar import FakeSidecar, Put
from tests.support.turns import turn_in_flight

ANSWERED_AT = datetime(2026, 10, 12, 9, 40, tzinfo=UTC)


COMPACT_PLAN = json.dumps(json.loads(PLAN))


MISSPELT = dsl.Fault(None, "`tickets` is not a key of the plan")


NOT_TEXT = dsl.Fault(
    None, "the plan is not text: a string holds `\\u0000` or an unpaired surrogate"
)


class TestIngestServiceEvents:
    def test_a_clean_save_moves_its_path_and_what_the_timeline_shows(
        self,
        container: ServiceContainer,
        engine_events: list[EngineEvent],
        project: Project,
        environment: Environment,
    ) -> None:
        _bear_draft(container, project, DRAFT)
        engine_events.clear()
        path = f"draft-{project.number}/project.md"

        _ingest(container, path, RETITLED, environment)

        assert engine_events == [
            TreeHashMoved(path, sha256_hex(RETITLED)),
            TreeHashMoved(
                f"draft-{project.number}/timeline.json",
                container.view_service().timeline(project).hash,
            ),
            ProjectChanged(project.id),
            DocumentModified(project.id, path),
        ]

    def test_a_held_save_moves_its_path_to_the_ingest(
        self,
        container: ServiceContainer,
        engine_events: list[EngineEvent],
        project: Project,
        environment: Environment,
    ) -> None:
        _bear_draft(container, project, DRAFT)
        engine_events.clear()
        path = f"draft-{project.number}/project.md"

        _ingest(container, path, BROKEN, environment)
        first = list(engine_events)
        engine_events.clear()
        _ingest(container, path, BROKEN, environment)

        assert first == [
            TreeHashMoved(path, sha256_hex(BROKEN)),
            DocumentModified(project.id, path),
            ErrorsRaised(project.id, path),
        ]
        assert engine_events == [
            DocumentModified(project.id, path),
            ErrorsRaised(project.id, path),
        ]

    def test_a_clean_save_after_a_held_one_resolves_its_errors(
        self,
        container: ServiceContainer,
        engine_events: list[EngineEvent],
        project: Project,
        environment: Environment,
    ) -> None:
        _bear_draft(container, project, DRAFT)
        path = f"draft-{project.number}/project.md"
        _ingest(container, path, BROKEN, environment)
        engine_events.clear()

        _ingest(container, path, DRAFT, environment)

        assert engine_events == [
            TreeHashMoved(path, sha256_hex(DRAFT)),
            DocumentModified(project.id, path),
            ErrorsResolved(project.id, path),
        ]

    def test_a_save_that_changes_nothing_is_modified_alone(
        self,
        container: ServiceContainer,
        engine_events: list[EngineEvent],
        project: Project,
        environment: Environment,
    ) -> None:
        _bear_draft(container, project, DRAFT)
        engine_events.clear()
        path = f"draft-{project.number}/project.md"

        _ingest(container, path, DRAFT, environment)

        assert engine_events == [DocumentModified(project.id, path)]

    def test_the_save_that_takes_a_document_changes_its_project(
        self,
        session: DbSession,
        container: ServiceContainer,
        engine_events: list[EngineEvent],
        project: Project,
        environment: Environment,
        project_session: models.Session,
    ) -> None:
        """Pilot's dots show from the save that makes its session the
        document's writer, whatever the save changed (F35)."""
        _bear_draft(container, project, DRAFT)
        turn_in_flight(session, project_session)
        engine_events.clear()
        path = f"draft-{project.number}/project.md"

        _ingest(container, path, DRAFT, environment, session=project_session)
        taken = list(engine_events)
        engine_events.clear()
        _ingest(container, path, DRAFT, environment, session=project_session)

        assert taken == [DocumentModified(project.id, path), ProjectChanged(project.id)]
        assert engine_events == [DocumentModified(project.id, path)]

    def test_a_read_only_save_raises_nothing(
        self,
        container: ServiceContainer,
        engine_events: list[EngineEvent],
        project: Project,
        environment: Environment,
    ) -> None:
        _ingest(container, f"draft-{project.number}/timeline.json", "{}\n", environment)

        assert engine_events == []

    def test_an_items_held_save_and_its_resolve_change_its_project(
        self,
        container: ServiceContainer,
        engine_events: list[EngineEvent],
        project: Project,
        environment: Environment,
        project_session: models.Session,
    ) -> None:
        with scoped_session(container):
            container.document_service().bear_item(
                project, "decision", "Which tent?", project_session, UNANSWERED
            )
        path = f"draft-{project.number}/items/1-which-tent.md"
        engine_events.clear()

        _ingest(container, path, BROKEN, environment)
        held = list(engine_events)
        engine_events.clear()
        _ingest(container, path, BROKEN, environment)
        held_again = list(engine_events)
        engine_events.clear()
        _ingest(container, path, UNANSWERED, environment)

        assert held == [
            TreeHashMoved(path, sha256_hex(BROKEN)),
            DocumentModified(project.id, path),
            ErrorsRaised(project.id, path),
            ProjectChanged(project.id),
        ]
        assert held_again == [
            DocumentModified(project.id, path),
            ErrorsRaised(project.id, path),
        ]
        assert engine_events == [
            TreeHashMoved(path, sha256_hex(UNANSWERED)),
            DocumentModified(project.id, path),
            ErrorsResolved(project.id, path),
            ProjectChanged(project.id),
        ]

    def test_an_items_clean_save_changes_its_project(
        self,
        container: ServiceContainer,
        engine_events: list[EngineEvent],
        project: Project,
        environment: Environment,
        project_session: models.Session,
    ) -> None:
        with scoped_session(container):
            container.document_service().bear_item(
                project, "decision", "Which tent?", project_session, UNANSWERED
            )
        path = f"draft-{project.number}/items/1-which-tent.md"
        saved = UNANSWERED + "\nTwo nights at the lake.\n"
        engine_events.clear()

        _ingest(container, path, saved, environment)

        assert engine_events == [
            TreeHashMoved(path, sha256_hex(saved)),
            ProjectChanged(project.id),
            DocumentModified(project.id, path),
        ]


class TestIngestServiceSequences:
    """Design 1 §5.8's sequences, through the fake sidecar."""

    def test_the_agent_writes_a_file(
        self,
        container: ServiceContainer,
        fake_sidecar: FakeSidecar,
        project: Project,
        project_session: models.Session,
    ) -> None:
        with scoped_session(container):
            container.document_service().bear_item(
                project, "decision", "Which tent?", project_session, ANSWERED
            )
        path = f"draft-{project.number}/items/1-which-tent.md"
        timeline = f"draft-{project.number}/timeline.json"
        assert fake_sidecar.drain() == [path, timeline]
        edited = ANSWERED.replace(
            "title: Which tent?", "title: Which tent for the lake?"
        )

        answer = fake_sidecar.save(path, edited)

        assert answer == Put(
            status=204, content=None, hash=sha256_hex(edited), stale=False, faults=0
        )
        assert fake_sidecar.drain() == [timeline]
        assert fake_sidecar.text(path) == edited
        assert fake_sidecar.text(timeline) == (
            container.view_service().timeline(project).text
        )

    def test_a_reverted_line_is_written_back(
        self,
        session: DbSession,
        container: ServiceContainer,
        fake_sidecar: FakeSidecar,
        project: Project,
        environment: Environment,
        project_session: models.Session,
    ) -> None:
        with scoped_session(container):
            container.document_service().bear_item(
                project, "decision", "Which tent?", project_session, ANSWERED
            )
        fake_sidecar.drain()
        path = f"draft-{project.number}/items/1-which-tent.md"

        answer = fake_sidecar.save(path, ANSWERED.replace("by: ada", "by: agent"))

        assert answer.content == ANSWERED.encode()
        assert fake_sidecar.text(path) == ANSWERED
        assert fake_sidecar.shadow[path] == sha256_hex(ANSWERED)
        assert _errors(session) == [
            (environment.id, path, ErrorKind.REVERTED, 5, FROZEN)
        ]
        assert fake_sidecar.drain() == []

    def test_the_records_write_reaches_the_file(
        self,
        session: DbSession,
        container: ServiceContainer,
        fake_sidecar: FakeSidecar,
        project: Project,
        project_session: models.Session,
    ) -> None:
        with scoped_session(container):
            item = container.document_service().bear_item(
                project, "decision", "Which tent?", project_session, UNANSWERED
            )
        fake_sidecar.drain()
        path = f"draft-{project.number}/items/1-which-tent.md"

        _write_answer(container, session.get_one(Document, item.id))

        assert fake_sidecar.drain() == [path]
        assert fake_sidecar.text(path) == ANSWERED

    def test_a_record_write_while_held_rides_the_next_clean_save(
        self,
        session: DbSession,
        container: ServiceContainer,
        fake_sidecar: FakeSidecar,
        project: Project,
        project_session: models.Session,
    ) -> None:
        with scoped_session(container):
            item = container.document_service().bear_item(
                project, "decision", "Which tent?", project_session, UNANSWERED
            )
        fake_sidecar.drain()
        path = f"draft-{project.number}/items/1-which-tent.md"
        broken = UNANSWERED + "\n```question id=Q1\n"
        fake_sidecar.save(path, broken)
        assert container.tree_service().held_path(path)

        _write_answer(container, session.get_one(Document, item.id))
        assert fake_sidecar.drain() == []
        assert fake_sidecar.text(path) == broken
        fixed = UNANSWERED.replace(
            TENT_FRONT_MATTER, TENT_FRONT_MATTER + "\nRain is due.\n"
        )
        answer = fake_sidecar.save(path, fixed)

        merged = ANSWERED.replace(
            TENT_FRONT_MATTER, TENT_FRONT_MATTER + "\nRain is due.\n"
        )
        assert answer.stale is False
        assert not container.tree_service().held_path(path)
        assert answer.content == merged.encode()
        assert fake_sidecar.text(path) == merged
        assert answer.faults == 1
        assert [
            (kind, line, message) for _, _, kind, line, message in _errors(session)
        ] == [(ErrorKind.REVERTED, 7, FROZEN)]

    def test_a_save_behind_a_projection_in_flight_is_stale_and_merged(
        self,
        session: DbSession,
        container: ServiceContainer,
        fake_sidecar: FakeSidecar,
        project: Project,
        project_session: models.Session,
    ) -> None:
        with scoped_session(container):
            item = container.document_service().bear_item(
                project, "decision", "Which tent?", project_session, UNANSWERED
            )
        fake_sidecar.drain()
        path = f"draft-{project.number}/items/1-which-tent.md"
        _write_answer(container, session.get_one(Document, item.id))

        edited = UNANSWERED.replace(
            TENT_FRONT_MATTER, TENT_FRONT_MATTER + "\nRain is due.\n"
        )
        answer = fake_sidecar.save(path, edited)
        fake_sidecar.drain()

        merged = ANSWERED.replace(
            TENT_FRONT_MATTER, TENT_FRONT_MATTER + "\nRain is due.\n"
        )
        assert answer.stale is True
        assert answer.content == merged.encode()
        assert fake_sidecar.text(path) == merged


def _write_answer(container: ServiceContainer, document: Document) -> None:
    """The record's write of ada's answer to D1, as P7's answer write splices
    it."""
    assert document.published_text is not None
    with scoped_session(container):
        container.document_service().publish(
            document,
            dsl.write_answer(
                document.published_text,
                "D1",
                answer="Dome",
                by="ada",
                at=ANSWERED_AT,
                via=dsl.AnswerChannel.APP,
            ),
        )


class TestIngestServicePlan:
    """Design 1 §5.3 step 3: a save of `plan.json` writes the rows, or holds
    and changes nothing; no text of it is stored."""

    def test_a_canonical_save_writes_the_rows_and_needs_no_write(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        base = container.plan_service().render(project).hash

        answer = _ingest(container, _plan_path(project), PLAN, environment, base=base)

        assert answer == Ingested(
            kind=PathKind.PLAN,
            content=None,
            hash=sha256_hex(PLAN),
            stale=False,
            held=False,
            faults=(),
        )
        assert project.ticket == "MD-8"
        fix = session.get_one(PlanTask, (project.id, "fix"))
        assert (fix.position, fix.status_code) == (1, TaskStatus.IN_PROGRESS)
        assert _errors(session) == []

    def test_a_save_in_another_formatting_is_answered_canonical(
        self, container: ServiceContainer, project: Project, environment: Environment
    ) -> None:
        base = container.plan_service().render(project).hash

        answer = _ingest(
            container, _plan_path(project), COMPACT_PLAN, environment, base=base
        )

        assert answer == Ingested(
            kind=PathKind.PLAN,
            content=PLAN.encode(),
            hash=sha256_hex(PLAN),
            stale=False,
            held=False,
            faults=(),
        )

    def test_a_held_save_changes_nothing_and_acknowledges_its_hash(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        path = _plan_path(project)
        _ingest(container, path, PLAN, environment)
        documents = session.scalar(select(func.count()).select_from(Document))

        answer = _ingest(
            container, path, MISSPELT_PLAN, environment, base=sha256_hex(PLAN)
        )

        assert answer == Ingested(
            kind=PathKind.PLAN,
            content=None,
            hash=sha256_hex(MISSPELT_PLAN),
            stale=False,
            held=True,
            faults=(MISSPELT,),
        )
        assert _errors(session) == [
            (environment.id, path, ErrorKind.PARSE, None, MISSPELT.message)
        ]
        assert project.ticket == "MD-8"
        assert session.get_one(PlanTask, (project.id, "fix")).removed_at is None
        assert container.tree_service().read(path) == TreeFile(
            PLAN.encode(), sha256_hex(PLAN)
        )
        assert session.scalar(select(func.count()).select_from(Document)) == documents

    def test_each_save_replaces_the_paths_parse_errors(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        path = _plan_path(project)
        draft = f"draft-{project.number}/project.md"
        other = add_environment(session, "example-env-2", "Example-2")
        session.add(other)
        session.add_all(
            SaveError(
                environment_id=other.id,
                path=error_path,
                kind_code=ErrorKind.PARSE,
                message="an old fault",
            )
            for error_path in (path, draft)
        )
        session.flush()

        _ingest(container, path, '{"tasks": 1, "notes": 2}', environment)
        _ingest(container, path, MISSPELT_PLAN, environment)
        assert _errors(session) == [
            (other.id, draft, ErrorKind.PARSE, None, "an old fault"),
            (environment.id, path, ErrorKind.PARSE, None, MISSPELT.message),
        ]
        _ingest(container, path, PLAN, environment)
        assert _errors(session) == [
            (other.id, draft, ErrorKind.PARSE, None, "an old fault")
        ]

    def test_a_save_of_text_no_row_can_hold_is_held(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        path = _plan_path(project)
        save = '{"\\u0000": "Fi\\ud800x"}\n'

        answer = _ingest(container, path, save, environment)

        assert answer == Ingested(
            kind=PathKind.PLAN,
            content=None,
            hash=sha256_hex(save),
            stale=True,
            held=True,
            faults=(NOT_TEXT,),
        )
        assert _errors(session) == [
            (environment.id, path, ErrorKind.PARSE, None, NOT_TEXT.message)
        ]

    def test_a_base_other_than_the_rendering_is_stale(
        self, container: ServiceContainer, project: Project, environment: Environment
    ) -> None:
        path = _plan_path(project)

        assert _ingest(container, path, PLAN, environment).stale
        _ingest(container, path, MISSPELT_PLAN, environment, base=sha256_hex(PLAN))
        # No text of a plan save is stored, so the tree hash stays the
        # rendering's while the save is held: a fix-up's base is stale.
        fix_up = _ingest(
            container, path, PLAN, environment, base=sha256_hex(MISSPELT_PLAN)
        )
        assert fix_up == Ingested(
            kind=PathKind.PLAN,
            content=None,
            hash=sha256_hex(PLAN),
            stale=True,
            held=False,
            faults=(),
        )

    def test_an_archived_projects_plan_is_not_synced(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        project.archived = True
        session.flush()

        with pytest.raises(RecordNotFoundException):
            _ingest(container, _plan_path(project), PLAN, environment)
        assert session.scalars(select(PlanTask)).all() == []


class TestIngestServicePlanEvents:
    def test_a_save_moves_the_plans_tree_hash_and_its_project(
        self,
        container: ServiceContainer,
        engine_events: list[EngineEvent],
        project: Project,
        environment: Environment,
    ) -> None:
        path = _plan_path(project)

        _ingest(container, path, PLAN, environment)

        # timeline.json shows nothing a plan save writes, and the plan is no
        # document: no *modified*. The screens show its steps.
        assert engine_events == [
            TreeHashMoved(path, sha256_hex(PLAN)),
            ProjectChanged(project.id),
        ]

    def test_a_held_save_raises_its_errors(
        self,
        container: ServiceContainer,
        engine_events: list[EngineEvent],
        project: Project,
        environment: Environment,
    ) -> None:
        path = _plan_path(project)

        _ingest(container, path, MISSPELT_PLAN, environment)

        assert engine_events == [ErrorsRaised(project.id, path)]

    def test_a_clean_save_after_a_held_one_resolves_its_errors(
        self,
        container: ServiceContainer,
        engine_events: list[EngineEvent],
        project: Project,
        environment: Environment,
    ) -> None:
        path = _plan_path(project)
        _ingest(container, path, PLAN, environment)
        _ingest(container, path, MISSPELT_PLAN, environment)
        engine_events.clear()

        _ingest(container, path, COMPACT_PLAN, environment)

        assert engine_events == [ErrorsResolved(project.id, path)]

    def test_a_save_that_changes_nothing_raises_nothing(
        self,
        container: ServiceContainer,
        engine_events: list[EngineEvent],
        project: Project,
        environment: Environment,
    ) -> None:
        path = _plan_path(project)
        _ingest(container, path, PLAN, environment)
        engine_events.clear()

        _ingest(container, path, COMPACT_PLAN, environment)

        assert engine_events == []


class TestIngestServicePlanSequences:
    """The agent writes `plan.json`, through the fake sidecar."""

    def test_a_save_in_another_formatting_comes_back_canonical(
        self, fake_sidecar: FakeSidecar, project: Project
    ) -> None:
        path = _plan_path(project)

        fake_sidecar.save(path, COMPACT_PLAN)

        assert fake_sidecar.text(path) == PLAN
        assert fake_sidecar.shadow[path] == sha256_hex(PLAN)
        assert fake_sidecar.drain() == []

    def test_a_held_save_stays_on_disk_as_written(
        self,
        container: ServiceContainer,
        fake_sidecar: FakeSidecar,
        project: Project,
    ) -> None:
        path = _plan_path(project)
        fake_sidecar.save(path, PLAN)
        fake_sidecar.drain()

        answer = fake_sidecar.save(path, MISSPELT_PLAN)

        assert (answer.status, answer.faults) == (204, 1)
        assert container.tree_service().held_path(path)
        assert fake_sidecar.text(path) == MISSPELT_PLAN
        assert fake_sidecar.shadow[path] == sha256_hex(MISSPELT_PLAN)
        assert fake_sidecar.drain() == []


class TestIngestServiceWriteDown:
    """What the reconcile's write-down does to the record (design 1 §5.5 step
    2)."""

    def test_a_held_plan_written_down_resolves_its_errors(
        self,
        session: DbSession,
        container: ServiceContainer,
        engine_events: list[EngineEvent],
        project: Project,
        environment: Environment,
    ) -> None:
        path = _plan_path(project)
        _ingest(container, path, MISSPELT_PLAN, environment)
        engine_events.clear()

        with scoped_session(container):
            container.ingest_service().write_down([path])

        assert _errors(session) == []
        assert engine_events == [ErrorsResolved(project.id, path)]

    def test_a_held_document_written_down_keeps_its_errors(
        self,
        session: DbSession,
        container: ServiceContainer,
        engine_events: list[EngineEvent],
        project: Project,
        environment: Environment,
    ) -> None:
        _bear_draft(container, project, DRAFT)
        path = f"draft-{project.number}/project.md"
        _ingest(container, path, BROKEN, environment)
        errors = _errors(session)
        engine_events.clear()

        with scoped_session(container):
            container.ingest_service().write_down([path])

        assert errors
        assert _errors(session) == errors
        assert engine_events == []

    def test_a_plan_not_held_or_not_written_down_is_left_as_it_is(
        self,
        session: DbSession,
        container: ServiceContainer,
        engine_events: list[EngineEvent],
        project: Project,
        environment: Environment,
    ) -> None:
        held = Project(created_by_user_id=project.created_by_user_id)
        session.add(held)
        session.flush()
        _ingest(container, _plan_path(held), MISSPELT_PLAN, environment)
        errors = _errors(session)
        engine_events.clear()

        with scoped_session(container):
            container.ingest_service().write_down([_plan_path(project)])

        assert errors
        assert _errors(session) == errors
        assert engine_events == []


def _plan_path(project: Project) -> str:
    return f"draft-{project.number}/plan.json"
