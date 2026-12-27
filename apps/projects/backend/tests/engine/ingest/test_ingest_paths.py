"""The engine's side of the file put (design 1 §5.3, §6): the paths it takes, driven as the sidecar drives it."""

import hashlib
from datetime import UTC, datetime

import pilot_dsl as dsl
import pytest
from sqlalchemy.orm import Session as DbSession

from app import models
from app.engine.ingest import Ingested, PathKind, WorkerVersion
from app.engine.paths import sha256_hex
from app.exceptions import RecordNotFoundException
from app.models import Attachment, Environment, Project, Work
from app.models.reference import AttachmentSource
from app.services.container import ServiceContainer
from tests.engine.ingest.support import (
    DRAFT,
    RETITLED,
    _bear_draft,
    _errors,
    _ingest,
    _open,
    _task,
)


class TestIngestServiceWorkerVersion:
    """A registered document's file read as its worker's turn left it."""

    def test_a_clean_text_has_no_fault_and_needs_no_title(
        self, container: ServiceContainer, project: Project
    ) -> None:
        text = "Two options for the camp.\n\n```question id=Q1\n```\n"

        version = container.ingest_service().worker_version(project, text.encode())

        assert version == WorkerVersion(text, ())

    def test_every_fault_in_line_order_its_bytes_its_own_and_the_records(
        self, session: DbSession, container: ServiceContainer, project: Project
    ) -> None:
        _task(session, project, "build")
        content = (
            b"---\nfor: nobody\nstep: build\n---\n\nCamp \xff notes.\n\n"
            b"```decision id=D1\nproposal: [\n```\n"
        )

        version = container.ingest_service().worker_version(project, content)

        text = content.decode(errors="replace")
        assert version.text == text
        own = list(dsl.parse(text).faults)
        assert own
        assert list(version.faults) == sorted(
            [
                dsl.Fault(2, "front matter: `for: nobody` names no handle"),
                dsl.Fault(
                    6,
                    "the file is not UTF-8 text: each sequence that is not, and"
                    " each NUL, is replaced by U+FFFD",
                ),
                *own,
            ],
            key=lambda fault: (fault.line is None, fault.line or 0),
        )

    def test_a_step_of_another_project_is_a_fault(
        self, container: ServiceContainer, project: Project
    ) -> None:
        content = b"---\nstep: build\n---\n\nCamp notes.\n"

        version = container.ingest_service().worker_version(project, content)

        assert version.faults == (
            dsl.Fault(2, "front matter: `step: build` names no task of the project"),
        )


class TestIngestServiceBornFaults:
    """The text an item of Pilot's own is to be born with, read as a save of
    it is."""

    def test_a_titled_clean_text_has_no_fault(
        self, session: DbSession, container: ServiceContainer, project: Project
    ) -> None:
        _task(session, project, "build")
        text = "---\ntitle: Camp notes\nstep: build\nfor: ada\n---\n\nNotes.\n"

        assert container.ingest_service().born_faults(project, text) == ()

    def test_every_fault_its_own_the_records_and_the_title_rules(
        self, container: ServiceContainer, project: Project
    ) -> None:
        text = "---\nfor: nobody\nstep: build\n---\n\n```decision id=D1\nproposal: [\n```\n"

        faults = container.ingest_service().born_faults(project, text)

        own = list(dsl.parse(text).faults)
        assert own
        assert list(faults) == sorted(
            [
                dsl.Fault(2, "front matter: `for: nobody` names no handle"),
                dsl.Fault(
                    3, "front matter: `step: build` names no task of the project"
                ),
                *own,
                dsl.Fault(
                    None,
                    "the item has no title: give it `title` in the front matter or"
                    " a first heading",
                ),
            ],
            key=lambda fault: (fault.line is None, fault.line or 0),
        )

    def test_a_first_heading_is_a_title(
        self, container: ServiceContainer, project: Project
    ) -> None:
        assert container.ingest_service().born_faults(project, "# Camp notes\n") == ()

    def test_a_persons_answer_is_a_fault_the_agents_is_not(
        self, container: ServiceContainer, project: Project
    ) -> None:
        text = (
            "# Camp\n\n"
            "```question id=Q1\nanswer: The lake\nby: agent\n```\n\n"
            "```question id=Q2\nanswer: The forest\nby: ada\n```\n"
        )

        faults = container.ingest_service().born_faults(project, text)

        assert faults == (
            dsl.Fault(
                10,
                "block Q2: `by: ada` is ada's answer, which the record does not hold",
            ),
        )


class TestIngestServicePaths:
    @pytest.mark.parametrize(
        "path",
        [
            "draft-999999/project.md",
            "badge-colours/project.md",
            "project.md",
            "",
            "{folder}",
            "{folder}/",
            "{folder}/notes.md",
            "{folder}/attachments/1/missing.png",
            "{folder}/items/1-which-tent.md",
        ],
    )
    def test_a_path_the_store_does_not_sync_stores_nothing(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        path: str,
    ) -> None:
        draft = _bear_draft(container, project, DRAFT)
        path = path.format(folder=f"draft-{project.number}")

        with pytest.raises(RecordNotFoundException) as raised:
            _ingest(container, path, "Some prose.\n", environment)

        assert raised.value.message == f"Path {path} was not found"
        assert draft.ingested_text is None
        assert _errors(session) == []

    def test_an_archived_projects_folder_is_not_synced(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        _bear_draft(container, project, DRAFT)
        project.archived = True
        session.flush()

        with pytest.raises(RecordNotFoundException):
            _ingest(container, f"draft-{project.number}/project.md", DRAFT, environment)

    def test_an_open_projects_folder_is_its_slug(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        draft = _bear_draft(container, project, DRAFT)
        _open(session, project, "badge-colours")

        _ingest(container, "badge-colours/project.md", RETITLED, environment)
        assert draft.published_text == RETITLED
        with pytest.raises(RecordNotFoundException):
            _ingest(
                container, f"draft-{project.number}/project.md", RETITLED, environment
            )

    def test_the_timeline_is_answered_with_its_projection(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        draft = _bear_draft(container, project, DRAFT)
        timeline = container.view_service().timeline(project)

        answer = _ingest(
            container,
            f"draft-{project.number}/timeline.json",
            '{"edited": true}\n',
            environment,
            base=timeline.hash,
        )

        assert answer == Ingested(
            kind=PathKind.VIEW,
            content=timeline.text.encode(),
            hash=timeline.hash,
            stale=False,
            held=False,
            faults=(),
        )
        assert draft.ingested_text is None
        assert _errors(session) == []

    def test_reference_json_is_answered_with_its_projection(
        self, session: DbSession, container: ServiceContainer, environment: Environment
    ) -> None:
        reference = container.view_service().reference()

        answer = _ingest(container, "reference.json", "{}\n", environment)

        assert answer == Ingested(
            kind=PathKind.VIEW,
            content=reference.text.encode(),
            hash=reference.hash,
            stale=True,
            held=False,
            faults=(),
        )
        assert _errors(session) == []

    def test_a_brief_is_answered_with_its_file(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        project_session: models.Session,
    ) -> None:
        """A worker's run's brief is read-only, as the views are (DB 652)."""
        brief = "Rename the badge.\n"
        container.record_service().place_work(
            project, project_session, "Renaming the badge", brief=brief
        )

        answer = _ingest(
            container,
            f"draft-{project.number}/briefs/1-renaming-the-badge.md",
            "Rename it all.\n",
            environment,
            base=sha256_hex(brief),
        )

        assert answer == Ingested(
            kind=PathKind.VIEW,
            content=brief.encode(),
            hash=sha256_hex(brief),
            stale=False,
            held=False,
            faults=(),
        )
        assert session.get_one(Work, project_session.id).brief == brief
        assert _errors(session) == []

    def test_an_attachment_is_answered_with_its_copy(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        content = b"# Palette\n"
        session.add(
            Attachment(
                project_id=project.id,
                batch=2,
                title="Palette",
                filename="palette.md",
                content_type="text/markdown",
                size=len(content),
                sha256=hashlib.sha256(content).hexdigest(),
                content=content,
                source_code=AttachmentSource.DRAFT,
                copied_at=datetime.now(UTC),
            )
        )
        session.flush()

        answer = _ingest(
            container,
            f"draft-{project.number}/attachments/2/palette.md",
            "# Palette, edited\n",
            environment,
        )

        assert answer.content == content
        assert answer.hash == hashlib.sha256(content).hexdigest()
        assert _errors(session) == []

    def test_a_read_only_save_of_its_projection_needs_no_write(
        self, container: ServiceContainer, project: Project, environment: Environment
    ) -> None:
        timeline = container.view_service().timeline(project)

        answer = _ingest(
            container,
            f"draft-{project.number}/timeline.json",
            timeline.text,
            environment,
            base=timeline.hash,
        )

        assert answer.content is None
