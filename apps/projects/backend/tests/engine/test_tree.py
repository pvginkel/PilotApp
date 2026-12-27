"""The tree hash of every path a project's folder holds (design 1 §5.2), the
manifest of every path the store syncs (§5.5), and the tree of every project
the file reads take (F150.5)."""

import hashlib
from datetime import UTC, datetime

import pytest
from sqlalchemy.orm import Session as DbSession

from app import models
from app.engine.paths import sha256_hex
from app.engine.tree import ManifestEntry, TreeDocument, TreeFile, TreePlan
from app.exceptions import RecordNotFoundException
from app.models import Attachment, Document, Environment, Project, SaveError, User
from app.models.reference import (
    AttachmentSource,
    ErrorKind,
    ProgressState,
    ProjectState,
    SessionState,
    WorkTrigger,
)
from app.schemas.pilot_work import (
    DebriefEntryRequestSchema,
    ProgressStepRequestSchema,
)
from app.services.container import ServiceContainer
from app.services.pilot_work_service import Worker
from tests.support.adoption import adopted_project
from tests.support.statements import sent

_HELD = "```decision id=D1\nproposal: [\n```\n"


def _ingest(document: Document, text: str) -> None:
    document.ingested_text = text
    document.ingested_hash = sha256_hex(text)
    document.ingested_at = datetime.now(UTC)


def _keep(
    container: ServiceContainer,
    project: Project,
    batch: int,
    filename: str,
    content: bytes,
) -> None:
    """A copy of the draft in the batch, kept through the store."""
    container.attachment_store().put(
        Attachment(
            project_id=project.id,
            batch=batch,
            title="Palette",
            filename=filename,
            content_type="text/markdown",
            source_code=AttachmentSource.DRAFT,
            copied_at=datetime.now(UTC),
        ),
        content,
    )


def _error(
    environment: Environment, path: str, kind: ErrorKind = ErrorKind.PARSE
) -> SaveError:
    return SaveError(
        environment_id=environment.id, path=path, kind_code=kind, message="a fault"
    )


class TestTreeService:
    def test_a_documents_tree_hash_is_its_published_hash(
        self, container: ServiceContainer, project: Project
    ) -> None:
        draft = container.document_service().bear_draft(project, "# Badges\n")

        assert container.tree_service().hash(project, draft) == sha256_hex("# Badges\n")

    def test_a_held_path_holds_its_ingest(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        draft = container.document_service().bear_draft(project)
        _ingest(draft, _HELD)
        session.add(_error(environment, f"draft-{project.number}/project.md"))
        session.flush()

        assert container.tree_service().hash(project, draft) == sha256_hex(_HELD)

    def test_a_reverted_error_holds_nothing(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        draft = container.document_service().bear_draft(project)
        _ingest(draft, "# Badges\n")
        session.add(
            _error(
                environment, f"draft-{project.number}/project.md", ErrorKind.REVERTED
            )
        )
        session.flush()

        assert container.tree_service().hash(project, draft) == sha256_hex("")

    def test_another_paths_error_holds_nothing(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        draft = container.document_service().bear_draft(project)
        _ingest(draft, _HELD)
        session.add(_error(environment, f"draft-{project.number}/handbook.md"))
        session.flush()

        assert container.tree_service().hash(project, draft) == sha256_hex("")

    def test_a_drafts_folder_holds_its_draft_plan_and_timeline(
        self, container: ServiceContainer, project: Project
    ) -> None:
        container.document_service().bear_draft(project)
        folder = f"draft-{project.number}"

        assert container.tree_service().hashes(project) == {
            f"{folder}/chat.md": container.view_service().chat(project).hash,
            f"{folder}/plan.json": container.plan_service().render(project).hash,
            f"{folder}/project.md": sha256_hex(""),
            f"{folder}/timeline.json": container.view_service().timeline(project).hash,
        }

    def test_a_work_items_steps_move_no_path_of_its_folder(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        """F145.4, DB 289: a work item's list of steps is not projected, the
        brain reading its line alone (D054)."""
        container.document_service().bear_draft(project)
        run = models.Session(
            project_id=project.id,
            environment_id=environment.id,
            kind_code="work",
            cwd="/work/Example",
            token_hash="3" * 64,
            state_code=SessionState.RUNNING,
        )
        session.add(run)
        session.flush()
        container.record_service().place_work(project, run, "Refining the camp")
        tree = container.tree_service()
        unlisted = tree.hashes(project)

        container.pilot_work_service().set_progress(
            Worker(run.id, project.id, environment.id, run.id),
            [
                ProgressStepRequestSchema(
                    code="test", label="Test", state=ProgressState.ACTIVE
                ),
                ProgressStepRequestSchema(code="docs", label="Docs", state=None),
            ],
        )

        assert tree.hashes(project) == unlisted

    def test_a_work_items_debrief_and_a_steps_why_move_no_path_of_its_folder(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        """DB 328: the store's tree carries no debrief, no Debrief Entry and
        no step's why."""
        container.document_service().bear_draft(project)
        run = models.Session(
            project_id=project.id,
            environment_id=environment.id,
            kind_code="work",
            cwd="/work/Example",
            token_hash="3" * 64,
            state_code=SessionState.RUNNING,
        )
        session.add(run)
        session.flush()
        container.record_service().place_work(project, run, "Refining the camp")
        worker = Worker(run.id, project.id, environment.id, run.id)
        pilot_work = container.pilot_work_service()
        pilot_work.set_progress(
            worker, [ProgressStepRequestSchema(code="P1.code", label="P1 · code")]
        )
        tree = container.tree_service()
        before = tree.hashes(project)

        pilot_work.set_progress(
            worker,
            [
                ProgressStepRequestSchema(
                    code="P1.code", label="P1 · code", why="The review found a gap"
                )
            ],
        )
        pilot_work.register_debrief(
            worker,
            "It went well.",
            [
                DebriefEntryRequestSchema(
                    section="P1 · code",
                    round=1,
                    role="code-writer",
                    duration=60,
                    words="Fine.",
                )
            ],
        )

        assert tree.hashes(project) == before

    def test_an_open_projects_folder_holds_every_path(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        project_session: models.Session,
    ) -> None:
        documents = container.document_service()
        documents.bear_draft(project, "# Badges\n")
        project.slug = "badge-colours"
        project.state_code = ProjectState.OPEN
        documents.bear_handbook(project, "Keep it short.\n")
        held = documents.bear_item(project, "notice", "The palette", project_session)
        documents.bear_item(project, "decision", "Which colour?", project_session)
        _ingest(session.get_one(Document, held.id), _HELD)
        session.add(_error(environment, "badge-colours/items/1-the-palette.md"))
        content = b"# Palette\n"
        _keep(container, project, 1, "project.md", content)
        session.flush()
        container.plan_service().save(project, b'{"ticket": "MD-8"}')

        hashes = container.tree_service().hashes(project)

        assert hashes == {
            "badge-colours/attachments/1/project.md": hashlib.sha256(
                content
            ).hexdigest(),
            "badge-colours/chat.md": container.view_service().chat(project).hash,
            "badge-colours/handbook.md": sha256_hex("Keep it short.\n"),
            "badge-colours/items/1-the-palette.md": sha256_hex(_HELD),
            "badge-colours/items/2-which-colour.md": sha256_hex(
                "---\ntitle: Which colour?\n---\n"
            ),
            "badge-colours/plan.json": container.plan_service().render(project).hash,
            "badge-colours/project.md": sha256_hex("# Badges\n"),
            "badge-colours/timeline.json": container.view_service()
            .timeline(project)
            .hash,
        }
        assert list(hashes) == sorted(hashes)

    def test_another_projects_paths_are_not_in_the_folder(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
    ) -> None:
        other = Project(created_by_user_id=project.created_by_user_id)
        session.add(other)
        session.flush()
        documents = container.document_service()
        documents.bear_draft(other)
        documents.bear_item(project, "notice", "The palette", project_session)

        assert set(container.tree_service().hashes(other)) == {
            f"draft-{other.number}/chat.md",
            f"draft-{other.number}/plan.json",
            f"draft-{other.number}/project.md",
            f"draft-{other.number}/timeline.json",
        }

    def test_a_registered_document_has_no_file_until_its_text_arrives(
        self,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
    ) -> None:
        documents = container.document_service()
        documents.bear_draft(project, "# Badges\n")
        documents.register(project, project_session, "/work/Example/refinement.md")
        folder = f"draft-{project.number}"
        tree = container.tree_service()

        assert sorted(tree.hashes(project)) == [
            f"{folder}/chat.md",
            f"{folder}/plan.json",
            f"{folder}/project.md",
            f"{folder}/timeline.json",
        ]
        assert f"{folder}/inbox/1-refinement.md" not in {
            entry.path for entry in tree.manifest()
        }
        with pytest.raises(RecordNotFoundException):
            tree.resolve(f"{folder}/inbox/1-refinement.md")


class TestTreeServiceManifest:
    def test_the_manifest_is_every_syncing_folder_and_the_reference(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        project_session: models.Session,
    ) -> None:
        documents = container.document_service()
        documents.bear_draft(project, "# Badges\n")
        held = documents.bear_item(project, "notice", "The palette", project_session)
        _ingest(session.get_one(Document, held.id), _HELD)
        folder = f"draft-{project.number}"
        session.add(_error(environment, f"{folder}/items/1-the-palette.md"))
        content = b"# Palette\n"
        _keep(container, project, 1, "palette.md", content)
        opened = Project(created_by_user_id=project.created_by_user_id)
        archived = Project(created_by_user_id=project.created_by_user_id)
        session.add_all([opened, archived])
        session.flush()
        documents.bear_draft(opened, "# Recipes\n")
        opened.slug = "recipe-box"
        opened.state_code = ProjectState.OPEN
        documents.bear_draft(archived, "# Old\n")
        archived.archived = True
        session.flush()
        views = container.view_service()
        plans = container.plan_service()

        manifest = container.tree_service().manifest()

        assert manifest == [
            ManifestEntry(
                f"{folder}/attachments/1/palette.md",
                hashlib.sha256(content).hexdigest(),
                True,
            ),
            ManifestEntry(f"{folder}/chat.md", views.chat(project).hash, True),
            ManifestEntry(f"{folder}/items/1-the-palette.md", sha256_hex(_HELD), False),
            ManifestEntry(f"{folder}/plan.json", plans.render(project).hash, False),
            ManifestEntry(f"{folder}/project.md", sha256_hex("# Badges\n"), False),
            ManifestEntry(
                f"{folder}/timeline.json", views.timeline(project).hash, True
            ),
            ManifestEntry("recipe-box/chat.md", views.chat(opened).hash, True),
            ManifestEntry("recipe-box/plan.json", plans.render(opened).hash, False),
            ManifestEntry("recipe-box/project.md", sha256_hex("# Recipes\n"), False),
            ManifestEntry(
                "recipe-box/timeline.json", views.timeline(opened).hash, True
            ),
            ManifestEntry("reference.json", views.reference().hash, True),
        ]

    def test_the_paths_are_the_manifests_without_a_hash(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
        service_user: User,
    ) -> None:
        documents = container.document_service()
        documents.bear_draft(project, "# Badges\n")
        documents.bear_item(project, "notice", "The palette", project_session)
        container.record_service().place_work(project, project_session, "Refine")
        _keep(container, project, 1, "survey/palette.md", b"# Palette\n")
        opened = Project(created_by_user_id=project.created_by_user_id)
        archived = Project(created_by_user_id=project.created_by_user_id)
        session.add_all([opened, archived])
        session.flush()
        documents.bear_draft(opened, "# Recipes\n")
        opened.slug = "recipe-box"
        opened.state_code = ProjectState.OPEN
        documents.bear_handbook(opened, "Keep it short.\n")
        documents.bear_journal(opened)
        documents.bear_draft(archived, "# Old\n")
        archived.slug = "old-camp"
        archived.state_code = ProjectState.OPEN
        archived.archived = True
        adopted = f"draft-{adopted_project(session, service_user).number}"
        session.flush()
        folder = f"draft-{project.number}"
        store, every = container.tree_service(), container.every_tree_service()
        syncing = [
            f"{folder}/attachments/1/survey/palette.md",
            f"{folder}/chat.md",
            f"{folder}/items/1-the-palette.md",
            f"{folder}/plan.json",
            f"{folder}/project.md",
            f"{folder}/timeline.json",
            "recipe-box/chat.md",
            "recipe-box/handbook.md",
            "recipe-box/journal.md",
            "recipe-box/plan.json",
            "recipe-box/project.md",
            "recipe-box/timeline.json",
            "reference.json",
        ]

        assert store.paths() == syncing
        assert every.paths() == sorted(
            [
                *syncing,
                f"{adopted}/chat.md",
                f"{adopted}/plan.json",
                f"{adopted}/timeline.json",
                "old-camp/chat.md",
                "old-camp/plan.json",
                "old-camp/project.md",
                "old-camp/timeline.json",
            ]
        )
        assert store.paths() == [entry.path for entry in store.manifest()]
        assert every.paths() == [entry.path for entry in every.manifest()]

    def test_the_paths_are_read_in_statements_as_many_whatever_the_projects(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
        environment: Environment,
        service_user: User,
    ) -> None:
        documents = container.document_service()
        documents.bear_draft(project, "# Badges\n")
        session.flush()
        tree = container.every_tree_service()
        with sent(session) as one:
            tree.paths()
        for number in range(3):
            other = Project(created_by_user_id=project.created_by_user_id)
            session.add(other)
            session.flush()
            documents.bear_draft(other, f"# Camp {number}\n")
            documents.bear_item(other, "notice", "The palette", project_session)
            _keep(container, other, 1, "palette.md", b"# Palette\n")
            _worker(
                session,
                container,
                other,
                environment,
                f"Renaming {number}",
                brief=BRIEF,
            )
            other.archived = True
        adopted_project(session, service_user)
        session.flush()

        with sent(session) as five:
            paths = tree.paths()

        assert len(paths) == 5 + 3 * 7 + 3
        assert len(five.texts) == len(one.texts) == 4

    def test_a_registered_document_without_its_text_is_no_path(
        self,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
    ) -> None:
        documents = container.document_service()
        documents.bear_draft(project, "# Badges\n")
        documents.register(project, project_session, "/work/Example/refinement.md")
        folder = f"draft-{project.number}"

        assert container.tree_service().paths() == [
            f"{folder}/chat.md",
            f"{folder}/plan.json",
            f"{folder}/project.md",
            f"{folder}/timeline.json",
            "reference.json",
        ]

    def test_with_no_project_the_paths_are_the_reference(
        self, container: ServiceContainer
    ) -> None:
        assert container.tree_service().paths() == ["reference.json"]

    def test_with_no_project_the_manifest_is_the_reference(
        self, container: ServiceContainer
    ) -> None:
        reference = container.view_service().reference()

        assert container.tree_service().manifest() == [
            ManifestEntry("reference.json", reference.hash, True)
        ]

    def test_a_folders_hashes_are_its_manifest_entries(
        self, container: ServiceContainer, project: Project
    ) -> None:
        container.document_service().bear_draft(project, "# Badges\n")
        tree = container.tree_service()

        assert tree.hashes(project) == {
            entry.path: entry.hash
            for entry in tree.manifest()
            if entry.path != "reference.json"
        }


BRIEF = "Rename the badge.\n\nKeep its colour.\n"


def _worker(
    session: DbSession,
    container: ServiceContainer,
    project: Project,
    environment: Environment,
    title: str,
    *,
    brief: str | None = None,
    conversation: str | None = None,
    kind_code: str = "work",
) -> models.Session:
    """A run of `kind_code` placed as `title`, on `conversation`, keeping
    `brief`."""
    run = models.Session(
        project_id=project.id,
        environment_id=environment.id,
        kind_code=kind_code,
        conversation_id=conversation,
        cwd="/work/Example",
        token_hash=sha256_hex(title),
        state_code=SessionState.IDLE,
    )
    session.add(run)
    session.flush()
    container.record_service().place_work(
        project,
        run,
        title,
        trigger=WorkTrigger.SETUP if kind_code == "job" else None,
        brief=brief,
    )
    return run


class TestTreeServiceBriefs:
    """A worker's run's brief, a read-only file of its project's folder named
    as the run's item's file is (F74; DB 652)."""

    def test_a_workers_brief_is_a_read_only_file_of_its_folder(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        _worker(
            session, container, project, environment, "Renaming the badge", brief=BRIEF
        )
        path = f"draft-{project.number}/briefs/1-renaming-the-badge.md"
        tree = container.tree_service()

        assert ManifestEntry(path, sha256_hex(BRIEF), True) in tree.manifest()
        assert path in tree.paths()
        assert tree.hashes(project)[path] == sha256_hex(BRIEF)
        assert tree.resolve(path) == TreeFile(BRIEF.encode(), sha256_hex(BRIEF))
        assert tree.read(path) == TreeFile(BRIEF.encode(), sha256_hex(BRIEF))

    def test_a_later_run_and_a_job_have_no_file_of_their_own(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        _worker(
            session,
            container,
            project,
            environment,
            "Renaming the badge",
            brief=BRIEF,
            conversation="c-1",
        )
        _worker(
            session,
            container,
            project,
            environment,
            "Its follow-up",
            conversation="c-1",
        )
        _worker(session, container, project, environment, "Setting up", kind_code="job")
        folder = f"draft-{project.number}"
        tree = container.tree_service()

        assert [path for path in tree.paths() if "/briefs/" in path] == [
            f"{folder}/briefs/1-renaming-the-badge.md"
        ]
        assert [
            entry.path for entry in tree.manifest() if "/briefs/" in entry.path
        ] == [f"{folder}/briefs/1-renaming-the-badge.md"]

    def test_a_title_with_no_letter_names_the_file_by_its_seq(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        _worker(session, container, project, environment, "…", brief=BRIEF)
        path = f"draft-{project.number}/briefs/1.md"

        assert container.tree_service().paths()[0] == path
        assert container.tree_service().resolve(path) == TreeFile(
            BRIEF.encode(), sha256_hex(BRIEF)
        )

    @pytest.mark.parametrize(
        "path",
        [
            "briefs/1-renaming.md",
            "briefs/2-its-follow-up.md",
            "briefs/3-setting-up.md",
            "briefs/4-renaming-the-badge.md",
            "briefs/99999999999-renaming-the-badge.md",
            "briefs/renaming-the-badge.md",
        ],
    )
    def test_a_brief_path_no_worker_s_brief_has_is_not_found(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        path: str,
    ) -> None:
        _worker(
            session,
            container,
            project,
            environment,
            "Renaming the badge",
            brief=BRIEF,
            conversation="c-1",
        )
        _worker(
            session,
            container,
            project,
            environment,
            "Its follow-up",
            conversation="c-1",
        )
        _worker(session, container, project, environment, "Setting up", kind_code="job")

        with pytest.raises(RecordNotFoundException):
            container.tree_service().resolve(f"draft-{project.number}/{path}")

    def test_an_archived_projects_brief_is_a_path_of_every_projects_tree_alone(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        _worker(
            session, container, project, environment, "Renaming the badge", brief=BRIEF
        )
        project.archived = True
        session.flush()
        path = f"draft-{project.number}/briefs/1-renaming-the-badge.md"
        store, every = container.tree_service(), container.every_tree_service()

        assert store.paths() == ["reference.json"]
        with pytest.raises(RecordNotFoundException):
            store.resolve(path)
        assert path in every.paths()
        assert every.read(path) == TreeFile(BRIEF.encode(), sha256_hex(BRIEF))


class TestTreeServicePaths:
    def test_a_project_documents_path_names_it(
        self, container: ServiceContainer, project: Project
    ) -> None:
        draft = container.document_service().bear_draft(project, "# Badges\n")

        assert container.tree_service().resolve(
            f"draft-{project.number}/project.md"
        ) == TreeDocument(project, draft, None)

    def test_an_items_path_names_its_document_and_item(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
    ) -> None:
        item = container.document_service().bear_item(
            project, "notice", "The palette", project_session
        )
        project.slug = "badge-colours"
        project.state_code = ProjectState.OPEN
        session.flush()

        assert container.tree_service().resolve(
            "badge-colours/items/1-the-palette.md"
        ) == TreeDocument(project, session.get_one(Document, item.id), item)

    def test_the_plan_names_its_project(
        self, container: ServiceContainer, project: Project
    ) -> None:
        assert container.tree_service().resolve(
            f"draft-{project.number}/plan.json"
        ) == TreePlan(project)

    def test_the_views_name_their_renderings(
        self, container: ServiceContainer, project: Project
    ) -> None:
        tree, views = container.tree_service(), container.view_service()
        timeline, reference = views.timeline(project), views.reference()
        chat = views.chat(project)

        assert tree.resolve(f"draft-{project.number}/timeline.json") == TreeFile(
            timeline.text.encode(), timeline.hash
        )
        assert tree.resolve(f"draft-{project.number}/chat.md") == TreeFile(
            chat.text.encode(), chat.hash
        )
        assert tree.resolve("reference.json") == TreeFile(
            reference.text.encode(), reference.hash
        )

    def test_an_attachments_path_names_its_copy(
        self, session: DbSession, container: ServiceContainer, project: Project
    ) -> None:
        content = b"# Palette\n"
        _keep(container, project, 3, "palette.md", content)
        session.flush()

        assert container.tree_service().resolve(
            f"draft-{project.number}/attachments/3/palette.md"
        ) == TreeFile(content, hashlib.sha256(content).hexdigest())

    def test_a_folders_attachment_path_keeps_its_slashes(
        self, session: DbSession, container: ServiceContainer, project: Project
    ) -> None:
        content = b"# Palette\n"
        _keep(container, project, 3, "survey/colours/palette.md", content)
        session.flush()

        assert container.tree_service().resolve(
            f"draft-{project.number}/attachments/3/survey/colours/palette.md"
        ) == TreeFile(content, hashlib.sha256(content).hexdigest())

    @pytest.mark.parametrize(
        "path",
        [
            "",
            "project.md",
            "draft-999999/project.md",
            pytest.param("draft-3000000000/project.md", id="draft-past-every-number"),
            "draft-0{number}/project.md",
            "{folder}",
            "{folder}/handbook.md",
            "{folder}/notes.md",
            "{folder}/attachments/3/palette.md",
            "{folder}/attachments/x/palette.md",
        ],
    )
    def test_a_path_the_store_does_not_sync_is_refused(
        self, container: ServiceContainer, project: Project, path: str
    ) -> None:
        container.document_service().bear_draft(project)
        path = path.format(folder=f"draft-{project.number}", number=project.number)

        with pytest.raises(RecordNotFoundException) as raised:
            container.tree_service().resolve(path)

        assert raised.value.message == f"Path {path} was not found"

    def test_an_archived_or_opened_projects_draft_folder_is_refused(
        self, session: DbSession, container: ServiceContainer, project: Project
    ) -> None:
        container.document_service().bear_draft(project)
        tree = container.tree_service()
        project.slug = "badge-colours"
        project.state_code = ProjectState.OPEN
        session.flush()

        with pytest.raises(RecordNotFoundException):
            tree.resolve(f"draft-{project.number}/project.md")
        project.archived = True
        session.flush()
        with pytest.raises(RecordNotFoundException):
            tree.resolve("badge-colours/project.md")

    def test_every_projects_tree_names_an_archived_or_adopted_projects_paths(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        service_user: User,
    ) -> None:
        draft = container.document_service().bear_draft(project, "# Badges\n")
        project.slug = "badge-colours"
        project.state_code = ProjectState.OPEN
        project.archived = True
        adopted = adopted_project(session, service_user)
        session.flush()
        every = container.every_tree_service()
        timeline = container.view_service().timeline(adopted)

        assert every.resolve("badge-colours/project.md") == TreeDocument(
            project, draft, None
        )
        assert every.read(f"draft-{adopted.number}/timeline.json") == TreeFile(
            timeline.text.encode(), timeline.hash
        )
        assert every.project_of(f"draft-{adopted.number}/plan.json") == adopted
        with pytest.raises(RecordNotFoundException):
            every.resolve(f"draft-{project.number}/project.md")

    def test_a_paths_project_is_the_syncing_one_whose_folder_holds_it(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        person: User,
    ) -> None:
        opened = Project(created_by_user_id=person.id)
        session.add(opened)
        session.flush()
        opened.slug = "badge-colours"
        opened.state_code = ProjectState.OPEN
        session.flush()
        draft = f"draft-{project.number}"

        assert [
            container.tree_service().project_of(path)
            for path in (
                f"{draft}/project.md",
                f"{draft}/notes.md",
                f"{draft}/attachments/3/palette.md",
                "badge-colours/items/1-the-palette.md",
                "badge-colours/plan.json",
            )
        ] == [project, project, project, opened, opened]

    @pytest.mark.parametrize(
        "path",
        [
            "reference.json",
            "{folder}",
            "notes.md",
            "camp/project.md",
            "draft-999999/project.md",
            pytest.param("draft-3000000000/project.md", id="draft-past-every-number"),
            pytest.param("draft-" + "9" * 5000 + "/project.md", id="draft-past-int"),
            "draft-0{number}/project.md",
        ],
    )
    def test_a_path_under_no_projects_folder_has_no_project(
        self, container: ServiceContainer, project: Project, path: str
    ) -> None:
        path = path.format(folder=f"draft-{project.number}", number=project.number)

        assert container.tree_service().project_of(path) is None

    def test_an_archived_or_opened_projects_draft_folder_has_no_project(
        self, session: DbSession, container: ServiceContainer, project: Project
    ) -> None:
        tree = container.tree_service()
        project.slug = "badge-colours"
        project.state_code = ProjectState.OPEN
        session.flush()

        assert tree.project_of(f"draft-{project.number}/project.md") is None
        assert tree.project_of("badge-colours/project.md") == project
        project.archived = True
        session.flush()
        assert tree.project_of("badge-colours/project.md") is None

    def test_read_gives_the_published_text_or_the_held_ingest(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        draft = container.document_service().bear_draft(project, "# Badges\n")
        path = f"draft-{project.number}/project.md"
        tree = container.tree_service()

        assert tree.read(path) == TreeFile(b"# Badges\n", sha256_hex("# Badges\n"))
        assert not tree.held(project, draft)
        _ingest(draft, _HELD)
        session.add(_error(environment, path))
        session.flush()
        assert tree.read(path) == TreeFile(_HELD.encode(), sha256_hex(_HELD))
        assert tree.held(project, draft)

    def test_read_gives_the_plans_rendering(
        self, container: ServiceContainer, project: Project
    ) -> None:
        container.plan_service().save(project, b'{"ticket": "MD-8"}')
        plan = container.plan_service().render(project)

        assert container.tree_service().read(
            f"draft-{project.number}/plan.json"
        ) == TreeFile(plan.text.encode(), plan.hash)

    def test_held_path_is_a_parse_error_standing_on_the_path(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        path = f"draft-{project.number}/plan.json"
        tree = container.tree_service()
        session.add(_error(environment, path, ErrorKind.REVERTED))
        session.add(_error(environment, f"draft-{project.number}/project.md"))
        session.flush()

        assert not tree.held_path(path)
        session.add(_error(environment, path))
        session.flush()
        assert tree.held_path(path)

    def test_read_gives_a_read_only_paths_projection(
        self, container: ServiceContainer, project: Project
    ) -> None:
        timeline = container.view_service().timeline(project)

        assert container.tree_service().read(
            f"draft-{project.number}/timeline.json"
        ) == TreeFile(timeline.text.encode(), timeline.hash)
